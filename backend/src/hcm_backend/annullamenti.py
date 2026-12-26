"""Annullamento di UNA visita confermata o di UNA occorrenza in attesa (W-HUB-008, W-REQ-009; REQ-HUB-008; CA-HUB-008-01,
CA-REQ-009-01; PER-025; HCM-08:182; BR-ADM-007, BR-REC-004; DEC-106; DoR M06 §10).

- `POST S/visits/{id}/cancel` e `POST S/requests/{id}/occurrences/{oid}/cancel`: motivo obbligatorio da un elenco chiuso,
  `If-Match` = versione. La visita, la sua occorrenza e le risorse si liberano nella stessa transazione; i conflitti ancora
  aperti si chiudono con `annullamento`.
- Definitivo: nessuna riattivazione. Le altre occorrenze e la regola della ricorrenza non cambiano.
- Nessuna ricerca, proposta o riesame nasce da qui (CA-HUB-008-01): si incrementano solo i contatori dei giorni toccati,
  cosi una proposta gia calcolata si rivalida.
- Se la visita stava in un giro con altre, le altre restano confermate com'erano (orario, persone, mezzo) e il loro giro
  si ricompone nella stessa transazione, senza occupare tempo in piu (`giri.ricomponi`, DEC-119 p.8).
- Con il giro gia partito si annulla finche la visita non e cominciata: chi resta conserva partenza e orari, e la squadra
  resta occupata finche non rientra davvero (`giri.resta_fuori`, DEC-154).

`applica` e la parte comune, usata anche dal termine e dalla modifica di una ricorrenza (`serie.py`). Il cambio di stato lo
fa il database, inserendo una riga di `occurrence_cancellation` (migrazione 0051). Solo UUID, codici e istanti.
"""

# ruff: noqa: E501 (testo lungo; SQL)
from __future__ import annotations

import json
import uuid
from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal, get_args
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict
from sqlalchemy import Date, bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import (
    account,
    ambito,
    caricamento,
    conferma,
    contesto,
    giri,
    identita,
    modifiche,
    occupazioni,
    passaggi,
    percorso,
    permessi,
    previsioni,
    richieste,
    rivalutazione,
    sedi,
    slot,
    storico,
)
from hcm_backend.pianificazione import Verifica

CH_ANNULLA = "operativo.visita.annullare"  # PER-025 (D `A*`, A configurabile, O `-`)
A_VISITA = "visite.annulla"
A_OCCORRENZA = "richieste.occorrenza_annulla"
M_OCCORRENZA = "occorrenza_non_disponibile"
EVENTO_VISITA = "visita.annullata"

AnnMotivo = Literal["richiesta_paziente", "errore_inserimento", "decisione_aziendale", "altro"]
MOTIVI: tuple[str, ...] = get_args(AnnMotivo)  # PROVVISORI (DEC-106); copia congelata nella migrazione 0051
MOTIVO_MODIFICA = "ricorrenza_modificata"  # scritto solo da `serie.py`
Ampiezza = Literal["singola", "termine", "modifica"]


class OccorrenzaNonAnnullabile(account.ConflittoRisorsa):
    voce = ("occorrenza_non_annullabile", "L'occorrenza e gia annullata")


# --- Modelli (nomi unici nel contratto) ------------------------------------------------------------------------


class AnnRichiesta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason_code: AnnMotivo


class AnnEsito(BaseModel):
    occurrence_id: uuid.UUID
    visit_id: uuid.UUID | None
    request_id: uuid.UUID
    state: Literal["annullata"]
    reason_code: AnnMotivo
    request_state: richieste.StatoRichiesta


# --- SQL ---------------------------------------------------------------------------------------------------------

_IDS = ARRAY(PGUUID(as_uuid=True))
_VISITA = text(
    "SELECT v.occurrence_id, o.request_id, v.lifecycle_state, v.version FROM visit v "
    "JOIN occurrence o ON o.tenant_id = v.tenant_id AND o.id = v.occurrence_id "
    "WHERE v.tenant_id = :t AND v.site_id = :s AND v.id = :i"
)
_OCCORRENZA = text(
    "SELECT o.planning_state, o.version, o.intended_date FROM occurrence o "
    "WHERE o.tenant_id = :t AND o.site_id = :s AND o.request_id = :r AND o.id = :i"
)
_RICHIESTA_BLOCCO = text(
    "SELECT r.state, EXISTS (SELECT 1 FROM request_transfer x WHERE x.tenant_id = r.tenant_id AND x.request_id = r.id "
    "AND x.state = 'in_attesa') FROM service_request r WHERE r.tenant_id = :t AND r.site_id = :s AND r.id = :r FOR UPDATE OF r"
)
_VISITE_BLOCCO = text(
    "SELECT id FROM visit WHERE tenant_id = :t AND site_id = :s AND id = ANY(:ids) ORDER BY id FOR NO KEY UPDATE"
).bindparams(bindparam("ids", type_=_IDS))
# le risorse dei giri che si ricompongono, nello stesso ordine e modo di `caricamento` (operatori, poi veicoli)
_OPERATORI_BLOCCO = text(
    "SELECT id FROM operator WHERE tenant_id = :t AND id = ANY(:ids) ORDER BY id FOR SHARE"
).bindparams(bindparam("ids", type_=_IDS))
_VEICOLI_BLOCCO = text(
    "SELECT id FROM vehicle WHERE tenant_id = :t AND id = ANY(:ids) ORDER BY id FOR SHARE"
).bindparams(bindparam("ids", type_=_IDS))
_FATTIBILITA_BLOCCO = text(
    "SELECT visit_id FROM visit_feasibility_current WHERE tenant_id = :t AND visit_id = ANY(:ids) ORDER BY visit_id FOR UPDATE"
).bindparams(bindparam("ids", type_=_IDS))
_USCITE = text(
    "SELECT v.id, min(b.planned_departure), max(b.planned_return), array_agg(DISTINCT b.id), v.current_schedule_revision_id FROM visit v "
    "JOIN visit_role_assignment a ON a.tenant_id = v.tenant_id AND a.visit_schedule_revision_id = v.current_schedule_revision_id "
    "JOIN route_block b ON b.tenant_id = a.tenant_id AND b.id = a.route_block_id "
    "WHERE v.tenant_id = :t AND v.site_id = :s AND v.id = ANY(:ids) GROUP BY v.id, v.current_schedule_revision_id"
).bindparams(bindparam("ids", type_=_IDS))
_FUSO = text("SELECT timezone FROM site WHERE tenant_id = :t AND id = :s")
_ANNULLA = text(
    "INSERT INTO occurrence_cancellation (tenant_id, site_id, occurrence_id, visit_id, scope, reason_code, cancelled_by) "
    "SELECT :t, :s, o, v, :ambito, :motivo, :by FROM unnest(CAST(:occ AS uuid[]), CAST(:visite AS uuid[])) AS u(o, v)"
)
_CONFLITTI = text(
    "SELECT id FROM operational_conflict WHERE tenant_id = :t AND site_id = :s AND state = 'aperto' "
    "AND (visit_id = ANY(:visite) OR occurrence_id = ANY(:occ))"
).bindparams(bindparam("visite", type_=_IDS), bindparam("occ", type_=_IDS))
_SCOPE_RIGHE = text(
    "INSERT INTO planning_scope_revision (tenant_id, site_id, service_date) SELECT :t, :s, g "
    "FROM unnest(CAST(:g AS date[])) AS u(g) ORDER BY g ON CONFLICT (tenant_id, site_id, service_date) DO NOTHING"
).bindparams(bindparam("g", type_=ARRAY(Date())))
_OUTBOX = text(
    "INSERT INTO tec_outbox (tenant_id, tipo, aggregato_id, payload, ambito) "
    "VALUES (:t, 'visita_annullata', :agg, CAST(:payload AS jsonb), :ambito)"
)
_STATO_RICHIESTA = text("SELECT state FROM service_request WHERE tenant_id = :t AND id = :r")


# --- Parte comune ----------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Uscita:
    partenza: datetime
    rientro: datetime
    blocchi: tuple[uuid.UUID, ...]
    revisione: uuid.UUID


async def fuso_di(conn: AsyncConnection, t: uuid.UUID, s: uuid.UUID) -> str:
    return str((await conn.execute(_FUSO, {"t": t, "s": s})).scalar_one())


async def uscite(
    conn: AsyncConnection, t: uuid.UUID, s: uuid.UUID, visite: Sequence[uuid.UUID]
) -> dict[uuid.UUID, Uscita]:
    """Partenza, rientro e blocchi della revisione CORRENTE di ogni visita."""
    if not visite:
        return {}
    righe = await conn.execute(_USCITE, {"t": t, "s": s, "ids": list(visite)})
    return {r[0]: Uscita(r[1], r[2], tuple(r[3]), r[4]) for r in righe}


def giorni_di(uscite_: Iterable[Uscita], fuso: str) -> set[date]:
    return {g for u in uscite_ for g in ambito.giorni_toccati(u.partenza, u.rientro, fuso)}


async def blocca_giorni(conn: AsyncConnection, t: uuid.UUID, s: uuid.UUID, giorni: Iterable[date]) -> None:
    """Primo lock di ogni scrittura (stesso ordine della conferma): ambiti, poi la richiesta, poi le visite."""
    await ambito.blocca(conn, ambito.chiavi_ambito(t, [(s, g) for g in giorni]))


async def incrementa_giorni(
    conn: AsyncConnection, t: uuid.UUID, s: uuid.UUID, giorni: Iterable[date]
) -> None:
    """Una proposta calcolata prima si rivalida alla conferma. Nessun riesame viene chiesto (CA-HUB-008-01)."""
    elenco = sorted(set(giorni))
    if elenco:
        await conn.execute(_SCOPE_RIGHE, {"t": t, "s": s, "g": elenco})
        await conn.execute(conferma._INCREMENTA, {"t": t, "s": s, "g": elenco})


async def blocca_richiesta(
    conn: AsyncConnection, t: uuid.UUID, s: uuid.UUID, richiesta: uuid.UUID, permesso: str
) -> str:
    """La richiesta bloccata, della sede e senza un trasferimento da prendere in carico. Restituisce lo stato."""
    r = (await conn.execute(_RICHIESTA_BLOCCO, {"t": t, "s": s, "r": richiesta})).one_or_none()
    if r is None:  # altra sede, altra azienda o inesistente: la stessa risposta
        raise account.NonTrovato(richieste.M_NON_TROVATA, None, {s}, permesso)
    if r[1]:
        raise richieste.TrasferimentoInAttesa("trasferimento_in_attesa", richiesta, {s}, permesso)
    return str(r[0])


def _resto(
    g: giri.GiroAttivo, rimaste: Sequence[giri.Fermata], sede: slot.SedeDati, adesso: datetime
) -> list[giri.Percorso]:
    if g.partenza > adesso:
        return giri.ricomponi(rimaste, sede, g.intervallo)
    fuori = giri.resta_fuori(g, {f.visita for f in rimaste if f.visita is not None}, sede, adesso)
    return [fuori] if fuori is not None else []


async def applica(
    conn: AsyncConnection,
    attore: identita.Attore,
    s: uuid.UUID,
    ampiezza: Ampiezza,
    motivo: str,
    occorrenze: Sequence[tuple[uuid.UUID, uuid.UUID | None]],
    adesso: datetime,
) -> None:
    """Annulla (occorrenza, visita o None) gia verificate, con ambiti e richiesta gia bloccati dal chiamante: risorse
    libere, conflitti chiusi, storico e outbox di ogni visita."""
    if not occorrenze:
        return
    t, by = attore.tenant_id, attore.account_id
    visite = [v for _, v in occorrenze if v is not None]
    blocchi = {b for u in (await uscite(conn, t, s, visite)).values() for b in u.blocchi}
    lasciati = await caricamento.carica_giri(conn, t, s, ids=list(blocchi)) if blocchi else ()
    rimaste = {
        g.id: [f for f in g.fermate if f.visita is not None and f.visita not in set(visite)] for g in lasciati
    }
    altre = [f.visita for r in rimaste.values() for f in r if f.visita is not None]
    if altre:  # prima le risorse: chi ferma un mezzo o un operatore le blocca prima delle fattibilita (niente stallo)
        restano = [g for g in lasciati if rimaste[g.id]]
        operatori = sorted({o for g in restano for o in g.equipaggio}, key=lambda u: u.int)
        veicoli = sorted({g.veicolo for g in restano}, key=lambda u: u.int)
        await conn.execute(_OPERATORI_BLOCCO, {"t": t, "ids": operatori})
        await conn.execute(_VEICOLI_BLOCCO, {"t": t, "ids": veicoli})
    if visite:  # visite, poi fattibilita: chi le sta rivalutando finisce prima, e i conflitti nuovi si chiudono qui sotto
        toccate = [*visite, *altre]
        await conn.execute(_VISITE_BLOCCO, {"t": t, "s": s, "ids": toccate})
        await conn.execute(_FATTIBILITA_BLOCCO, {"t": t, "ids": toccate})
        # con le visite bloccate nessuno registra piu: si rilegge che cosa e gia cominciato
        lasciati = await caricamento.carica_giri(conn, t, s, ids=list(blocchi))
        rimaste = {
            g.id: [f for f in g.fermate if f.visita is not None and f.visita not in set(visite)]
            for g in lasciati
        }
    await conn.execute(
        _ANNULLA,
        {
            "t": t,
            "s": s,
            "ambito": ampiezza,
            "motivo": motivo,
            "by": by,
            "occ": [o for o, _ in occorrenze],
            "visite": [v for _, v in occorrenze],
        },
    )
    if blocchi:
        vecchie = await percorso.occupazioni_dei_blocchi(conn, t, blocchi)
        nuove: list[occupazioni.NuovaOccupazione] = []
        if altre or any(g.partenza <= adesso for g in lasciati):
            sede = await caricamento.con_tempi(
                conn,
                t,
                await caricamento.carica_sede(conn, t, s, blocca=True),
                min(g.partenza for g in lasciati),
                # chi e in ritardo torna piu tardi del previsto: servono anche i tempi di strada di quelle ore
                max(*(g.impegno_reale[1] for g in lasciati), adesso) + timedelta(days=1),
                lasciati,
            )
            resto = [(g, _resto(g, rimaste[g.id], sede, adesso)) for g in lasciati]
            nuove = await percorso.scrivi_resto(conn, t, s, by, resto)
        await occupazioni.conferma(conn, t, by, nuove, vecchie)
    aperti = await conn.execute(
        _CONFLITTI, {"t": t, "s": s, "visite": visite, "occ": [o for o, _ in occorrenze]}
    )
    await rivalutazione.risolvi_conflitti(conn, t, s, list(aperti.scalars()), "annullamento")
    for v in visite:
        await storico.registra(
            conn,
            tenant_id=t,
            site_id=s,
            aggregate_type="visita",
            aggregate_id=v,
            event_type=EVENTO_VISITA,
            actor_account_id=by,
            before={"stato": "confermata"},
            after={"stato": "annullata", "ampiezza": ampiezza},
            reason_code=motivo,
        )
        await conn.execute(
            _OUTBOX,
            {"t": t, "agg": v, "payload": json.dumps({"motivo": motivo}), "ambito": f"site:{s}"},
        )
    # chi aveva ricevuto una visita annullata lo deve sapere, ma non c'e niente da tenere fermo
    correnti = {v: u.revisione for v, u in (await uscite(conn, t, s, visite)).items()}
    await passaggi.squadra_cambiata(conn, t, s, correnti, adesso, by, annullate=True)
    if altre:  # confermate come prima: si aggiorna solo la fattibilita del loro giro nuovo
        await rivalutazione.applica(conn, t, s, sorted(altre, key=str), "conferma", None, by)
        if any(g.partenza <= adesso for g in lasciati):
            await previsioni.aggiorna_e_accoda(conn, t, s, altre, adesso, by)


async def stato_richiesta(
    conn: AsyncConnection, t: uuid.UUID, richiesta: uuid.UUID
) -> richieste.StatoRichiesta:
    stato: richieste.StatoRichiesta = (
        await conn.execute(_STATO_RICHIESTA, {"t": t, "r": richiesta})
    ).scalar_one()
    return stato


type Corpo[T] = Callable[[AsyncConnection, identita.Attore, datetime], Awaitable[T]]


async def in_transazione[T](
    servizio: conferma.ServizioConferma,
    sede: sedi.SedeAttiva,
    azione: str,
    tipo: str,
    permesso: str,
    bersaglio: uuid.UUID,
    verifica: Verifica,
    corpo: Corpo[T],
) -> T:
    """Una scrittura della sede: attore riletto, permesso, corpo e audit nella stessa transazione, ripetuta su stallo.
    Ogni errore del database diventa un 409 o un 503 con codice, mai un 500."""
    s = sede.site_id
    sessione = sede.sessione

    async def tentativo() -> T:
        try:
            async with contesto.transazione_async(servizio.engine, sessione) as conn:
                await conn.execute(text(f"SET LOCAL lock_timeout = '{conferma.LOCK_TIMEOUT}'"))
                attore = await verifica(conn)
                if not permessi.consentito(attore, permesso, s):
                    raise account.NonConsentito("permesso_negato", None, {s}, permesso)
                esito = await corpo(conn, attore, servizio.orologio())
                evento = account.evento_audit(
                    attore, azione, "consentito", bersaglio, [s], "", oggetto=permesso, tipo=tipo
                )
                if evento is not None:
                    await servizio.registro.registra(evento, conn)
            return esito
        except account.ErroreAccount:
            raise
        except (
            occupazioni.NonConfermabile,
            occupazioni.RisorsaNonValida,
            occupazioni.OccupazioneNonAttiva,
        ) as exc:
            # il giro rimasto non si e potuto ricomporre (cambiato nel frattempo): nulla e scritto, si ricarica e si riprova
            raise conferma.ConflittoConcorrente("conflitto_concorrente", bersaglio, {s}, permesso) from exc
        except IntegrityError as exc:
            raise servizio._mappa(exc, s) from exc
        except DBAPIError as exc:
            if getattr(exc.orig, "sqlstate", None) == ambito.STALLO:
                raise
            raise servizio._mappa(exc, s) from exc

    async with account.registra_negazioni(servizio.registro, sessione, azione, tipo):
        try:
            return await servizio.base.stime.con_stime(
                sessione.tenant_id, s, lambda: ambito.ripeti_su_stallo(tentativo)
            )
        except ambito.ConflittoConcorrente as exc:
            raise conferma.ConflittoConcorrente("conflitto_concorrente", bersaglio, {s}, permesso) from exc


# --- Servizio ----------------------------------------------------------------------------------------------------------


class ServizioAnnullamenti:
    def __init__(self, servizio: conferma.ServizioConferma) -> None:
        self.servizio = servizio

    async def visita(
        self, sede: sedi.SedeAttiva, visita: uuid.UUID, versione: int, motivo: AnnMotivo, verifica: Verifica
    ) -> AnnEsito:
        s = sede.site_id

        async def leggi(conn: AsyncConnection, t: uuid.UUID) -> tuple[uuid.UUID, uuid.UUID, str, int]:
            r = (await conn.execute(_VISITA, {"t": t, "s": s, "i": visita})).one_or_none()
            if r is None:
                raise account.NonTrovato(modifiche.M_VISITA, None, {s}, CH_ANNULLA)
            if r[2] != "confermata":
                raise self._non_modificabile(visita, s)
            return r[0], r[1], r[2], int(r[3])

        async def corpo(conn: AsyncConnection, attore: identita.Attore, adesso: datetime) -> AnnEsito:
            t = attore.tenant_id
            _, richiesta, _, _ = await leggi(conn, t)
            fuso = await fuso_di(conn, t, s)
            giorni = giorni_di((await uscite(conn, t, s, [visita])).values(), fuso)
            await blocca_giorni(conn, t, s, giorni)
            await blocca_richiesta(conn, t, s, richiesta, CH_ANNULLA)
            await conn.execute(_VISITE_BLOCCO, {"t": t, "s": s, "ids": [visita]})
            occ, _, _, attuale = await leggi(conn, t)  # riletta sotto lock
            if attuale != versione:
                raise account.VersioneDiversa("versione_diversa", visita, {s}, CH_ANNULLA)
            # la squadra nuova non puo cominciare: anche passata l'ora l'ufficio deve poterla annullare (DEC-159)
            if await previsioni.cominciata(conn, t, s, visita, adesso) and not await passaggi.ferma(conn, t, visita):  # fmt: skip
                raise self._non_modificabile(visita, s)
            await applica(conn, attore, s, "singola", motivo, [(occ, visita)], adesso)
            await incrementa_giorni(conn, t, s, giorni)
            return await self._esito(conn, attore, s, richiesta, occ, visita, motivo, "visita_annullata")

        return await in_transazione(
            self.servizio, sede, A_VISITA, "visit", CH_ANNULLA, visita, verifica, corpo
        )

    async def occorrenza(
        self,
        sede: sedi.SedeAttiva,
        richiesta: uuid.UUID,
        occorrenza: uuid.UUID,
        versione: int,
        motivo: AnnMotivo,
        verifica: Verifica,
    ) -> AnnEsito:
        s = sede.site_id

        async def leggi(conn: AsyncConnection, t: uuid.UUID) -> tuple[int, date]:
            r = (
                await conn.execute(_OCCORRENZA, {"t": t, "s": s, "r": richiesta, "i": occorrenza})
            ).one_or_none()
            if r is None:
                raise account.NonTrovato(M_OCCORRENZA, None, {s}, CH_ANNULLA)
            if r[0] == "confermata":
                raise conferma.OccorrenzaGiaConfermata(
                    "occorrenza_gia_confermata", occorrenza, {s}, CH_ANNULLA
                )
            if r[0] == "annullata":
                raise OccorrenzaNonAnnullabile("occorrenza_non_annullabile", occorrenza, {s}, CH_ANNULLA)
            return int(r[1]), r[2]

        async def corpo(conn: AsyncConnection, attore: identita.Attore, adesso: datetime) -> AnnEsito:
            t = attore.tenant_id
            _, giorno = await leggi(conn, t)
            await blocca_giorni(conn, t, s, [giorno])
            await blocca_richiesta(conn, t, s, richiesta, CH_ANNULLA)
            attuale, giorno = await leggi(conn, t)  # riletta sotto lock
            if attuale != versione:
                raise account.VersioneDiversa("versione_diversa", occorrenza, {s}, CH_ANNULLA)
            await applica(conn, attore, s, "singola", motivo, [(occorrenza, None)], adesso)
            await incrementa_giorni(conn, t, s, [giorno])
            return await self._esito(
                conn, attore, s, richiesta, occorrenza, None, motivo, "occorrenza_annullata"
            )

        return await in_transazione(
            self.servizio, sede, A_OCCORRENZA, "occurrence", CH_ANNULLA, occorrenza, verifica, corpo
        )

    @staticmethod
    def _non_modificabile(visita: uuid.UUID, s: uuid.UUID) -> modifiche.VisitaNonModificabile:
        return modifiche.VisitaNonModificabile("visita_non_modificabile", visita, {s}, CH_ANNULLA)

    @staticmethod
    async def _esito(
        conn: AsyncConnection,
        attore: identita.Attore,
        s: uuid.UUID,
        richiesta: uuid.UUID,
        occorrenza: uuid.UUID,
        visita: uuid.UUID | None,
        motivo: AnnMotivo,
        azione: str,
    ) -> AnnEsito:
        stato = await stato_richiesta(conn, attore.tenant_id, richiesta)
        await richieste.registra_evento(
            conn, attore, s, richiesta, azione, None, {"occorrenza": str(occorrenza), "motivo": motivo, "state": stato}
        )  # fmt: skip
        return AnnEsito(
            occurrence_id=occorrenza,
            visit_id=visita,
            request_id=richiesta,
            state="annullata",
            reason_code=motivo,
            request_state=stato,
        )


def oggi_locale(adesso: datetime, fuso: str) -> date:
    return adesso.astimezone(ZoneInfo(fuso)).date()
