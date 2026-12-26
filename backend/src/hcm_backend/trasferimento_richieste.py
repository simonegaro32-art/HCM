"""Trasferimento di una richiesta fra due sedi della stessa azienda e presa in carico (W-HUB-032; REQ-HUB-032;
CA-HUB-032-01; PER-038 sull'origine, PER-022 sulla destinazione; HCM-07:114; HCM-08:158-159; DEC-89, DEC-108; DoR M06 §10).

- `POST S/requests/{id}/transfer` (`If-Match` = versione): solo una richiesta intera in `bozza` o `da_pianificare`, senza
  visite confermate. Passa SUBITO alla destinazione con la stessa identita (occorrenze comprese, stesse finestre).
- `GET S/request-transfers?direction=in|out`: arrivi e partenze della sede, SENZA il nome del paziente.
- `POST S/request-transfers/{id}/claim`: la destinazione la prende in carico, una volta sola. Fino ad allora la richiesta
  non si pianifica ne si modifica, ma le sue scadenze restano segnalate.
- Paziente (DEC-89): la destinazione lo vede dal trasferimento; l'origine perde l'accesso solo se lo aveva ricevuto da un
  trasferimento o da una richiesta e non ha altre richieste di quel paziente.

Azienda dall'identita, mai dall'input: una sede di un'altra azienda e un 404 uniforme. Solo UUID, codici e istanti.
"""

# ruff: noqa: E501 (testo lungo; SQL)
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import (
    account,
    annullamenti,
    conferma,
    correzioni_domicilio,
    identita,
    permessi,
    richieste,
    rivalutazione,
    sedi,
    storico,
    trasferimenti,
)
from hcm_backend.pianificazione import Verifica

CH_TRASFERISCI = "operativo.richieste.trasferire"  # PER-038 (D `A*`, A configurabile, O `-`)
CH_RICHIESTE = richieste.CH_RICHIESTE  # PER-022
A_TRASFERISCI = "richieste.trasferisci"
A_ELENCO = "richieste.trasferimenti_elenco"
A_PRENDI = "richieste.prendi_in_carico"
TIPO = "request_transfer"
M_NON_TROVATO = "trasferimento_non_disponibile"
LIMITE_PAGINA = 100

TrsMotivo = Literal["competenza_territoriale", "carico_di_lavoro", "errore_di_sede", "altro"]
MOTIVI: tuple[str, ...] = get_args(TrsMotivo)  # PROVVISORI (DEC-108); copia congelata nella migrazione 0051
TrsStato = Literal["in_attesa", "presa_in_carico"]


class RichiestaNonTrasferibile(account.ConflittoRisorsa):
    voce = (
        "richiesta_non_trasferibile",
        "Si trasferisce solo una richiesta in bozza o da pianificare, senza visite confermate",
    )


class TrasferimentoGiaPreso(account.ConflittoRisorsa):
    voce = ("trasferimento_gia_preso", "La richiesta e gia stata presa in carico")


# --- Modelli (nomi unici nel contratto) ------------------------------------------------------------------------


class TrsRichiesta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    to_site_id: uuid.UUID
    reason_code: TrsMotivo


class TrsEsito(BaseModel):
    id: uuid.UUID
    request_id: uuid.UUID
    from_site_id: uuid.UUID
    to_site_id: uuid.UUID
    reason_code: TrsMotivo
    state: TrsStato
    transferred_at: datetime
    claimed_at: datetime | None


class TrsRiga(TrsEsito):
    from_site_name: str
    to_site_name: str
    priority: richieste.Priorita | None = Field(
        description="Solo negli arrivi: la richiesta e di questa sede."
    )
    deadline: datetime | None = Field(description="Solo negli arrivi.")


class TrsElenco(BaseModel):
    items: list[TrsRiga]
    next_cursor: uuid.UUID | None
    as_of: datetime


# --- SQL ---------------------------------------------------------------------------------------------------------

_RICHIESTA = text(
    "SELECT r.patient_id, r.state, r.version, (SELECT count(*) FROM occurrence o WHERE o.tenant_id = r.tenant_id "
    "AND o.request_id = r.id AND o.planning_state = 'confermata') FROM service_request r "
    "WHERE r.tenant_id = :t AND r.site_id = :s AND r.id = :r"
)
_PENDENTI = text(
    "SELECT id, intended_date FROM occurrence WHERE tenant_id = :t AND request_id = :r "
    "AND planning_state IN ('da_pianificare', 'non_pianificabile') ORDER BY id"
)
_INSERISCI = text(
    "INSERT INTO request_transfer (id, tenant_id, request_id, from_site_id, to_site_id, reason_code, transferred_by) "
    "VALUES (:i, :t, :r, :da, :a, :m, :by)"
)
_COLONNE = (
    "x.id, x.request_id, x.from_site_id, x.to_site_id, x.reason_code, x.state, x.transferred_at, x.claimed_at"
)
_PER_ID = f"SELECT {_COLONNE} FROM request_transfer x WHERE x.tenant_id = :t AND x.id = :i"  # noqa: S608
_ELENCO = {
    verso: text(
        f"SELECT {_COLONNE}, f.name, d.name, r.priority, r.deadline FROM request_transfer x "  # noqa: S608
        "JOIN site f ON f.tenant_id = x.tenant_id AND f.id = x.from_site_id "
        "JOIN site d ON d.tenant_id = x.tenant_id AND d.id = x.to_site_id "
        # negli arrivi priorita e scadenza solo finche la richiesta e ancora di questa sede
        "LEFT JOIN service_request r ON r.tenant_id = x.tenant_id AND r.id = x.request_id AND r.site_id = :s "
        f"AND x.to_site_id = :s WHERE x.tenant_id = :t AND x.{lato} = :s "
        "AND (CAST(:stato AS text) IS NULL OR x.state = CAST(:stato AS text)) "
        "AND (CAST(:cursore AS uuid) IS NULL OR (x.transferred_at, x.id) < (SELECT c.transferred_at, c.id "
        f"FROM request_transfer c WHERE c.tenant_id = :t AND c.{lato} = :s AND c.id = CAST(:cursore AS uuid))) "
        "ORDER BY x.transferred_at DESC, x.id DESC LIMIT :lim"
    )
    for verso, lato in (("in", "to_site_id"), ("out", "from_site_id"))
}
_PRENDI = text(
    "UPDATE request_transfer SET state = 'presa_in_carico', claimed_by = :by WHERE tenant_id = :t AND id = :i"
)
_ACCESSO_CONCEDI = text(
    "INSERT INTO patient_site_access (tenant_id, patient_id, site_id, access_basis, granted_by) "
    "VALUES (:t, :p, :s, 'trasferimento', :by) "
    "ON CONFLICT (tenant_id, patient_id, site_id) WHERE revoked_at IS NULL DO NOTHING"
)
# prima il lock (chi sta creando una richiesta qui tiene la riga in FOR SHARE), poi il controllo sulle altre richieste
_ACCESSO_ORIGINE = text(
    "SELECT id FROM patient_site_access WHERE tenant_id = :t AND patient_id = :p AND site_id = :s "
    "AND revoked_at IS NULL AND access_basis IN ('trasferimento', 'richiesta') FOR UPDATE"
)
_ALTRE_RICHIESTE = text(
    "SELECT EXISTS (SELECT 1 FROM service_request WHERE tenant_id = :t AND patient_id = :p AND site_id = :s)"
)
_ACCESSO_REVOCA = text("UPDATE patient_site_access SET revoked_by = :by WHERE tenant_id = :t AND id = :i")


def _esito(r: tuple[object, ...]) -> dict[str, object]:
    campi = (
        "id",
        "request_id",
        "from_site_id",
        "to_site_id",
        "reason_code",
        "state",
        "transferred_at",
        "claimed_at",
    )
    return dict(zip(campi, r, strict=False))


class ServizioTrasferimentoRichieste:
    def __init__(self, servizio: conferma.ServizioConferma) -> None:
        self.servizio = servizio

    async def trasferisci(
        self,
        sede: sedi.SedeAttiva,
        richiesta: uuid.UUID,
        versione: int,
        dati: TrsRichiesta,
        verifica: Verifica,
    ) -> TrsEsito:
        s, destinazione = sede.site_id, dati.to_site_id

        async def corpo(conn: AsyncConnection, attore: identita.Attore, adesso: datetime) -> TrsEsito:
            t, by = attore.tenant_id, attore.account_id
            if destinazione == s:
                raise account.RichiestaNonValida(
                    trasferimenti.M_SEDE_NON_VALIDA, richiesta, {s}, CH_TRASFERISCI, "to_site_id"
                )
            qui = await trasferimenti.ServizioTrasferimenti._fuso(conn, attore, s)
            # inesistente o di un'altra azienda: 404 uniforme
            la = await trasferimenti.ServizioTrasferimenti._fuso(conn, attore, destinazione)
            if (
                qui.key != la.key
            ):  # le finestre restano gli stessi istanti: con un altro fuso cambierebbero ora
                raise account.RichiestaNonValida(
                    trasferimenti.M_SEDE_NON_VALIDA, richiesta, {s}, CH_TRASFERISCI, "to_site_id"
                )
            giorni = {r[1] for r in await conn.execute(_PENDENTI, {"t": t, "r": richiesta})}
            await annullamenti.blocca_giorni(conn, t, s, giorni)
            await annullamenti.blocca_richiesta(conn, t, s, richiesta, CH_TRASFERISCI)
            r = (await conn.execute(_RICHIESTA, {"t": t, "s": s, "r": richiesta})).one()
            if int(r[2]) != versione:
                raise account.VersioneDiversa("versione_diversa", richiesta, {s}, CH_TRASFERISCI)
            if r[1] not in ("bozza", "da_pianificare") or r[3]:
                raise RichiestaNonTrasferibile("richiesta_non_trasferibile", richiesta, {s}, CH_TRASFERISCI)
            pendenti = [x[0] for x in await conn.execute(_PENDENTI, {"t": t, "r": richiesta})]
            await rivalutazione.chiudi_scadenze(conn, t, s, pendenti, "annullamento")
            nuovo = uuid.uuid4()
            # l'evento nasce nella sede che la cede, PRIMA che la richiesta passi all'altra
            await richieste.registra_evento(
                conn, attore, s, richiesta, "trasferita", {"sede": str(s)},
                {"sede": str(destinazione), "motivo": dati.reason_code},
            )  # fmt: skip
            await conn.execute(
                _INSERISCI,
                {
                    "i": nuovo,
                    "t": t,
                    "r": richiesta,
                    "da": s,
                    "a": destinazione,
                    "m": dati.reason_code,
                    "by": by,
                },
            )
            await storico.registra(
                conn,
                tenant_id=t,
                site_id=destinazione,
                aggregate_type=richieste.TIPO_STORICO,
                aggregate_id=richiesta,
                event_type="richiesta.arrivata",
                actor_account_id=by,
                before={"sede": str(s)},
                after={"sede": str(destinazione), "motivo": dati.reason_code},
            )
            await conn.execute(_ACCESSO_CONCEDI, {"t": t, "p": r[0], "s": destinazione, "by": by})
            accesso = (await conn.execute(_ACCESSO_ORIGINE, {"t": t, "p": r[0], "s": s})).scalar_one_or_none()
            if accesso is not None:
                altre = (await conn.execute(_ALTRE_RICHIESTE, {"t": t, "p": r[0], "s": s})).scalar_one()
                if not altre:
                    await conn.execute(_ACCESSO_REVOCA, {"t": t, "i": accesso, "by": by})
                    await conn.execute(correzioni_domicilio.CHIUDI_SENZA_ACCESSO, {"t": t, "s": s, "p": r[0]})
            await annullamenti.incrementa_giorni(conn, t, s, giorni)
            return await self._leggi(conn, t, nuovo)

        return await annullamenti.in_transazione(
            self.servizio, sede, A_TRASFERISCI, "service_request", CH_TRASFERISCI, richiesta, verifica, corpo
        )

    @staticmethod
    async def _leggi(conn: AsyncConnection, t: uuid.UUID, trasferimento: uuid.UUID) -> TrsEsito:
        r = (await conn.execute(text(_PER_ID), {"t": t, "i": trasferimento})).one()
        return TrsEsito.model_validate(_esito(tuple(r)))

    async def elenco(
        self,
        sede: sedi.SedeAttiva,
        verso: Literal["in", "out"],
        stato: TrsStato | None,
        cursore: uuid.UUID | None,
        limite: int,
        verifica: Verifica,
    ) -> TrsElenco:
        s = sede.site_id
        limite = max(1, min(limite, LIMITE_PAGINA))
        async with self.servizio.base.scrittura(sede.sessione, A_ELENCO) as conn:
            attore = await verifica(conn)
            if not permessi.consentito(attore, CH_RICHIESTE, s):
                raise account.NonConsentito("permesso_negato", None, {s}, CH_RICHIESTE)
            righe = (
                await conn.execute(
                    _ELENCO[verso],
                    {"t": attore.tenant_id, "s": s, "stato": stato, "cursore": cursore, "lim": limite + 1},
                )
            ).all()
        pagina = righe[:limite]
        return TrsElenco(
            items=[
                TrsRiga.model_validate(
                    {
                        **_esito(tuple(r)),
                        "from_site_name": r[8],
                        "to_site_name": r[9],
                        "priority": r[10],
                        "deadline": r[11],
                    }
                )
                for r in pagina
            ],
            next_cursor=pagina[-1][0] if len(righe) > limite else None,
            as_of=self.servizio.orologio(),
        )

    async def prendi(self, sede: sedi.SedeAttiva, trasferimento: uuid.UUID, verifica: Verifica) -> TrsEsito:
        s = sede.site_id

        async def corpo(conn: AsyncConnection, attore: identita.Attore, adesso: datetime) -> TrsEsito:
            t = attore.tenant_id
            r = (
                await conn.execute(
                    text(_PER_ID + " AND x.to_site_id = :s FOR UPDATE OF x"),
                    {"t": t, "i": trasferimento, "s": s},
                )
            ).one_or_none()
            if r is None:  # di un'altra destinazione, di un'altra azienda o inesistente: la stessa risposta
                raise account.NonTrovato(M_NON_TROVATO, None, {s}, CH_RICHIESTE)
            if r[5] != "in_attesa":
                raise TrasferimentoGiaPreso("trasferimento_gia_preso", trasferimento, {s}, CH_RICHIESTE)
            await conn.execute(_PRENDI, {"t": t, "i": trasferimento, "by": attore.account_id})
            await richieste.registra_evento(conn, attore, s, r[1], "presa_in_carico", None, {"sede": str(s)})
            return await self._leggi(conn, t, trasferimento)

        return await annullamenti.in_transazione(
            self.servizio, sede, A_PRENDI, TIPO, CH_RICHIESTE, trasferimento, verifica, corpo
        )
