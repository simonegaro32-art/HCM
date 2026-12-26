"""Correzione dell'indirizzo proposta dall'operatore e decisa dall'ufficio (W-OPS-012; CA-OPS-012-01; PER-036, PER-037, PER-021;
BR-REQ-012, BR-EXE-008; HCM-07 `address_correction_proposal`; DEC-167; DoR M08 §9).

- `address.correction_proposed` arriva dallo stesso invio di ogni altra registrazione, con o senza rete, una volta sola per
  `client_event_id`: indirizzo, segno sulla mappa o posizione del telefono, nota. Solo su una visita che e, o e stata, sua. Come le
  segnalazioni si accetta anche tardi: non cambia niente. Una seconda proposta della stessa persona sulla stessa visita prende il posto
  della prima, se l'ufficio non l'ha ancora decisa; se arriva in ritardo ed e piu vecchia, anche di una gia decisa, nasce sostituita.
- L'app usa subito la proposta per la navigazione di quella visita (`agenda.AgeVisita.address_proposal`).
- L'anagrafica cambia solo con `approve`, e solo se nel frattempo nessuno l'ha cambiata (`If-Match` = versione del paziente). Rifiutata:
  tutto resta com'era. Il testo nuovo senza coordinate non basta: `coordinate_mancanti`, l'ufficio le aggiunge.
- Le visite future gia concordate non cambiano da sole (REQ-HUB-030): la risposta dice quali hanno ancora l'indirizzo di prima.

Indirizzo, coordinate e nota sono dati personali: stanno solo nella proposta e nell'anagrafica, mai in audit, storico, avvisi o log.
"""

# ruff: noqa: E501, S608 (testo lungo; SQL composto solo da frammenti costanti)
from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import account, esecuzione, identita, pazienti, permessi, sedi, segnalazioni, viaggi, visite

A_PROPONI = "domicilio.proposta_ricevuta"
A_ELENCO = "domicilio.proposte_elenco"
A_APPROVA = "domicilio.proposta_approvata"
A_RIFIUTA = "domicilio.proposta_rifiutata"
TIPO = "address_correction_proposal"
CH_PROPONI = segnalazioni.CH_SEGNALA  # PER-036
CH_APPROVA = "operativo.domicilio.approvare"  # PER-037
T_CORREZIONE = "address.correction_proposed"
M_PROPOSTA = "proposta_non_disponibile"
M_DECISA = "proposta_gia_decisa"
M_COORDINATE = "coordinate_mancanti"
LIMITE_PAGINA = 100

Origine = Literal["segno", "telefono"]
StatoProposta = Literal["in_attesa", "approvata", "rifiutata", "sostituita"]


class PropostaDecisa(account.ConflittoRisorsa):
    voce = (M_DECISA, "La correzione e gia stata decisa o sostituita da una piu recente")


class Correzione(segnalazioni._ConNota):
    """Contenuto del comando: un indirizzo intero, un punto, o tutti e due."""

    street: str | None = None
    civic: str | None = None
    city: str | None = None
    postal_code: str | None = None
    east: float | None = None
    north: float | None = None
    source: Origine | None = None

    @model_validator(mode="after")
    def _completa(self) -> Correzione:
        if any(v is not None for v in (self.street, self.civic, self.city, self.postal_code)):
            # le stesse regole dell'anagrafica
            d = pazienti.Domicilio.model_validate(
                {
                    "street": self.street,
                    "civic": self.civic,
                    "city": self.city,
                    "postal_code": self.postal_code,
                }
            )
            self.street, self.civic, self.city, self.postal_code = d.street, d.civic, d.city, d.postal_code
        elif self.east is None:
            raise ValueError("proposta vuota")
        if len({v is None for v in (self.east, self.north, self.source)}) != 1:
            raise ValueError("punto incompleto")
        if self.east is not None and self.north is not None:
            c = pazienti.Coordinate(east=self.east, north=self.north)
            self.east, self.north = round(c.east, 6), round(c.north, 6)
        return self


class CorIndirizzo(BaseModel):
    street: str
    civic: str
    city: str
    postal_code: str | None
    coordinates: pazienti.Coordinate | None


class CorVisitaFutura(BaseModel):
    visit_id: uuid.UUID
    starts_at: datetime


class CorProposta(BaseModel):
    """`proposed`: l'indirizzo come diventerebbe approvando. `future_visits`: visite gia concordate, ancora da fare, che hanno un
    indirizzo diverso da quello di adesso in anagrafica. Nullo cio che chi chiede non puo piu vedere."""

    id: uuid.UUID
    visit_id: uuid.UUID
    agreed_start: datetime
    patient_id: uuid.UUID
    patient_name: str | None
    patient_version: int | None
    operator_name: str
    current: CorIndirizzo | None
    proposed: CorIndirizzo
    address_changed: bool
    visit_address: str | None = Field(
        description="Solo se la proposta e un punto e l'indirizzo della visita non e quello di adesso: il punto puo riguardare quello"
    )
    coordinates_origin: Origine | None
    distance_m: int | None = Field(description="Fra il punto di adesso e quello proposto")
    note: str | None
    proposed_at: datetime
    received_at: datetime
    state: StatoProposta
    resolved_at: datetime | None
    future_visits: list[CorVisitaFutura]


class CorProposte(BaseModel):
    """Al piu 100, dalla piu recente; `open_count`: quante restano da decidere nella sede."""

    items: list[CorProposta]
    open_count: int
    as_of: datetime


class CorApprova(BaseModel):
    """Il punto scelto dall'ufficio, se la proposta non ne ha uno o e sbagliato."""

    model_config = ConfigDict(extra="forbid")

    coordinates: pazienti.Coordinate | None = None
    geocode_quality: pazienti.Qualita | None = None

    @model_validator(mode="after")
    def _insieme(self) -> CorApprova:
        if self.coordinates is None and self.geocode_quality is not None:
            raise ValueError("qualita senza coordinate")
        return self


# --- SQL -------------------------------------------------------------------------------------------------------------

_PER_CLIENTE = text(
    "SELECT visit_id, operator_id, street, civic, city, postal_code, coordinates[0], coordinates[1], coordinates_origin, note "
    f"FROM {TIPO} WHERE tenant_id = :t AND client_event_id = :cid"
)
_PAZIENTE = text(
    "SELECT q.patient_id FROM visit v JOIN occurrence o ON o.tenant_id = v.tenant_id AND o.id = v.occurrence_id "
    "JOIN service_request q ON q.tenant_id = o.tenant_id AND q.id = o.request_id WHERE v.tenant_id = :t AND v.id = :v"
)
# prima il paziente e poi la proposta, come `decidi`: mai in attesa l'uno dell'altro
_FERMO = text("SELECT 1 FROM patient WHERE tenant_id = :t AND id = :p FOR KEY SHARE")
# il trasferimento della richiesta toglie l'accesso con la riga bloccata: qui o e gia tolto, o aspetta
_ACCESSO = text(
    "SELECT 1 FROM patient_site_access WHERE tenant_id = :t AND site_id = :s AND patient_id = :p AND revoked_at IS NULL FOR SHARE"
)
# la sede ha ceduto il paziente: nessuno li potrebbe piu decidere, e l'avviso resterebbe aperto
CHIUDI_SENZA_ACCESSO = text(
    f"UPDATE {TIPO} SET state = 'sostituita', resolved_at = clock_timestamp() WHERE tenant_id = :t AND site_id = :s "
    "AND patient_id = :p AND state = 'in_attesa'"
)
_PIU_RECENTE = text(
    f"SELECT EXISTS (SELECT 1 FROM {TIPO} WHERE tenant_id = :t AND visit_id = :v AND operator_id = :op AND state <> 'sostituita' "
    "AND proposed_at > :ora)"
)
_SOSTITUISCI = text(
    f"UPDATE {TIPO} SET state = 'sostituita', resolved_at = :ora WHERE tenant_id = :t AND visit_id = :v AND operator_id = :op "
    "AND state = 'in_attesa'"
)
_CREA = text(
    f"INSERT INTO {TIPO} (id, tenant_id, site_id, visit_id, patient_id, operator_id, device_id, client_event_id, street, civic, city, "
    "postal_code, coordinates, coordinates_origin, note, proposed_at, received_at, state, resolved_at) VALUES (:id, :t, :s, :v, :p, :op, :d, :cid, :street, "
    ":civic, :city, :cap, CAST(:punto AS point), :origine, :nota, :ora, :ricevuta, :stato, :risolta)"
)
_BASE = (
    "SELECT x.id, x.visit_id, g.agreed_start, x.patient_id, CASE WHEN z.patient_id IS NOT NULL THEN p.last_name || ' ' || p.first_name END, "
    "CASE WHEN z.patient_id IS NOT NULL THEN p.version END, w.last_name || ' ' || w.first_name, z.patient_id IS NOT NULL, "
    "d.street, d.civic, d.city, d.postal_code, d.coordinates[0], d.coordinates[1], x.street, x.civic, x.city, x.postal_code, "
    "x.coordinates[0], x.coordinates[1], x.coordinates_origin, x.note, x.proposed_at, x.received_at, x.state, x.resolved_at, "
    # il punto e stato segnalato per un indirizzo che non e piu quello del paziente
    "CASE WHEN x.street IS NULL AND (n.street, n.civic, n.city) IS DISTINCT FROM (d.street, d.civic, d.city) "
    "THEN n.street || ' ' || n.civic || ', ' || n.city END "
    f"FROM {TIPO} x JOIN visit v ON v.tenant_id = x.tenant_id AND v.id = x.visit_id "
    "JOIN visit_agreement_revision g ON g.tenant_id = v.tenant_id AND g.id = v.current_agreement_id "
    "JOIN visit_address_snapshot n ON n.tenant_id = g.tenant_id AND n.id = g.address_snapshot_id "
    "JOIN patient p ON p.tenant_id = x.tenant_id AND p.id = x.patient_id "
    "JOIN operator w ON w.tenant_id = x.tenant_id AND w.id = x.operator_id "
    "LEFT JOIN patient_site_access z ON z.tenant_id = x.tenant_id AND z.site_id = x.site_id AND z.patient_id = x.patient_id "
    "AND z.revoked_at IS NULL "
    "LEFT JOIN patient_address d ON d.tenant_id = x.tenant_id AND d.patient_id = x.patient_id AND d.superseded_at IS NULL "
    "WHERE x.tenant_id = :t AND x.site_id = :s "
)
# chi non vede piu quel paziente non ne riceve nemmeno il testo proposto
_ELENCO = text(
    _BASE + "AND z.patient_id IS NOT NULL AND x.state = :stato ORDER BY x.received_at DESC, x.id LIMIT :lim"
)
_UNA = text(_BASE + "AND x.id = :i")
_APERTE = text(
    f"SELECT count(*) FROM {TIPO} x WHERE x.tenant_id = :t AND x.site_id = :s AND x.state = 'in_attesa' "
    "AND EXISTS (SELECT 1 FROM patient_site_access z WHERE z.tenant_id = x.tenant_id AND z.site_id = x.site_id "
    "AND z.patient_id = x.patient_id AND z.revoked_at IS NULL)"
)
_BLOCCA = text(
    f"SELECT state, patient_id FROM {TIPO} WHERE tenant_id = :t AND site_id = :s AND id = :i FOR UPDATE"
)
_DECIDI = text(
    f"UPDATE {TIPO} SET state = :stato, resolved_at = clock_timestamp(), resolved_by = :a, created_address_id = :d "
    "WHERE tenant_id = :t AND id = :i"
)
_FUTURE = text(
    "SELECT q.patient_id, v.id, g.agreed_start FROM visit v JOIN occurrence o ON o.tenant_id = v.tenant_id AND o.id = v.occurrence_id "
    "JOIN service_request q ON q.tenant_id = o.tenant_id AND q.id = o.request_id "
    "JOIN visit_agreement_revision g ON g.tenant_id = v.tenant_id AND g.id = v.current_agreement_id "
    f"WHERE v.tenant_id = :t AND v.site_id = :s AND q.patient_id = ANY(:ids) AND v.lifecycle_state = 'confermata' AND {visite.DOMICILIO_CAMBIATO} "
    f"AND {esecuzione.NON_CHIUSA_SQL} ORDER BY g.agreed_start, v.id"
)


async def registra(
    conn: AsyncConnection,
    servizio: visite.ServizioVisite,
    attore: identita.Attore,
    op: uuid.UUID,
    dispositivo: uuid.UUID,
    cliente: uuid.UUID,
    visita: uuid.UUID,
    dati: Correzione,
    accaduto: datetime,
    ricevuta: datetime,
) -> Literal["applied", "duplicate"]:
    t = attore.tenant_id
    await conn.execute(segnalazioni._FILA, {"chiave": f"segnalazione:{t}:{op}"})
    gia = (await conn.execute(_PER_CLIENTE, {"t": t, "cid": cliente})).one_or_none()
    if gia is not None:
        uguale = (
            visita, op, dati.street, dati.civic, dati.city, dati.postal_code, dati.east, dati.north, dati.source, dati.note,
        )  # fmt: skip
        if tuple(gia) != uguale:
            raise segnalazioni.SegnalazioneDuplicata(segnalazioni.M_DUPLICATO, None, None, CH_PROPONI)
        return "duplicate"
    if not permessi.sedi_abilitate(attore, CH_PROPONI):
        raise account.NonConsentito("permesso_negato", None, attore.site_ids, CH_PROPONI)
    sede = (
        await conn.execute(segnalazioni._SUA_VISITA, {"t": t, "v": visita, "op": op})
    ).scalar_one_or_none()
    if sede is None:  # mai stata sua, di un'altra azienda o inesistente: la stessa risposta
        raise account.NonTrovato(visite.M_NON_TROVATA, visita, attore.site_ids, CH_PROPONI)
    paziente = (await conn.execute(_PAZIENTE, {"t": t, "v": visita})).scalar_one()
    if (await conn.execute(_ACCESSO, {"t": t, "s": sede, "p": paziente})).first() is None:
        raise account.NonTrovato(visite.M_NON_TROVATA, visita, attore.site_ids, CH_PROPONI)
    proposta_il = min(accaduto.astimezone(UTC), ricevuta)
    await conn.execute(_FERMO, {"t": t, "p": paziente})
    chiave = {"t": t, "v": visita, "op": op}
    superata = (await conn.execute(_PIU_RECENTE, {**chiave, "ora": proposta_il})).scalar_one()
    if not superata:
        await conn.execute(_SOSTITUISCI, {**chiave, "ora": ricevuta})
    nuova = uuid.uuid4()
    await conn.execute(
        _CREA,
        {
            "id": nuova, "t": t, "s": sede, "v": visita, "p": paziente, "op": op, "d": dispositivo, "cid": cliente,
            "street": dati.street, "civic": dati.civic, "city": dati.city, "cap": dati.postal_code,
            "punto": None if dati.east is None else f"({dati.east!r},{dati.north!r})", "origine": dati.source, "nota": dati.note,
            "ora": proposta_il, "ricevuta": ricevuta, "stato": "sostituita" if superata else "in_attesa", "risolta": ricevuta if superata else None,
        },
    )  # fmt: skip
    voce = account.evento_audit(attore, A_PROPONI, "consentito", nuova, [sede], oggetto=CH_PROPONI, tipo=TIPO)
    if voce is not None:
        await servizio.registro.registra(voce, conn)
    return "applied"


def _luogo(r: Any, da: int) -> CorIndirizzo | None:
    if r[da] is None:
        return None
    punto = None if r[da + 4] is None else pazienti.Coordinate(east=r[da + 4], north=r[da + 5])
    return CorIndirizzo(
        street=r[da], civic=r[da + 1], city=r[da + 2], postal_code=r[da + 3], coordinates=punto
    )


def _unisci(r: Any) -> tuple[CorIndirizzo | None, CorIndirizzo, bool]:
    """L'indirizzo di adesso, quello che diventerebbe, e se cambia il testo. Il CAP non detto resta se la citta e la stessa."""
    ora = _luogo(r, 8)
    punto = None if r[18] is None else pazienti.Coordinate(east=r[18], north=r[19])
    if r[14] is None:
        base = ora or CorIndirizzo(street="", civic="", city="", postal_code=None, coordinates=None)
        return ora, base.model_copy(update={"coordinates": punto}), False
    stessa = ora is not None and ora.city.casefold() == str(r[16]).casefold()
    cap = r[17] or (ora.postal_code if ora is not None and stessa else None)
    nuovo = CorIndirizzo(street=r[14], civic=r[15], city=r[16], postal_code=cap, coordinates=punto)
    cambia = ora is None or (ora.street, ora.civic, ora.city, ora.postal_code) != (r[14], r[15], r[16], cap)
    if not cambia and punto is None and ora is not None:
        nuovo.coordinates = ora.coordinates
    return ora, nuovo, cambia


class ServizioCorrezioni:
    def __init__(self, servizio: visite.ServizioVisite, anagrafica: pazienti.ServizioPazienti) -> None:
        self.visite, self.pazienti = servizio, anagrafica
        self.registro, self.orologio = servizio.registro, servizio.orologio

    @staticmethod
    def _consentito(attore: identita.Attore, s: uuid.UUID, bersaglio: uuid.UUID | None = None) -> None:
        # si vedono nome e indirizzo: serve anche il permesso sull'anagrafica
        for ch in (visite.CH_PAZIENTE, CH_APPROVA):
            if not permessi.consentito(attore, ch, s):
                raise account.NonConsentito("permesso_negato", bersaglio, {s}, ch)

    async def _pubblica(
        self, conn: AsyncConnection, t: uuid.UUID, s: uuid.UUID, righe: list[Any]
    ) -> list[CorProposta]:
        future: dict[uuid.UUID, list[CorVisitaFutura]] = {}
        visibili = sorted({r[3] for r in righe if r[7]}, key=str)
        valori = {"t": t, "s": s, "ids": visibili, "ora": self.orologio()}
        for paziente, visita, inizio in await conn.execute(_FUTURE, valori):
            future.setdefault(paziente, []).append(CorVisitaFutura(visit_id=visita, starts_at=inizio))
        voci = []
        for r in righe:
            ora, nuovo, cambia = _unisci(r)
            distanza = None
            if ora is not None and ora.coordinates is not None and nuovo.coordinates is not None:
                a, b = (viaggi.Punto(c.east, c.north) for c in (ora.coordinates, nuovo.coordinates))
                distanza = round(viaggi.distanza_km(a, b) * 1000)
            voci.append(
                CorProposta(
                    id=r[0], visit_id=r[1], agreed_start=r[2], patient_id=r[3], patient_name=r[4], patient_version=r[5],
                    operator_name=r[6], current=ora if r[7] else None, proposed=nuovo, address_changed=cambia, visit_address=r[26],
                    coordinates_origin=r[20], distance_m=distanza if r[7] else None, note=r[21], proposed_at=r[22],
                    received_at=r[23], state=r[24], resolved_at=r[25], future_visits=future.get(r[3], []),
                )
            )  # fmt: skip
        return voci

    async def elenco(self, sede: sedi.SedeAttiva, stato: StatoProposta) -> CorProposte:
        async with self.visite.scrittura(sede.sessione, A_ELENCO) as conn:
            ora, s = self.orologio(), sede.site_id
            attore = await sedi.verifica_in(conn, sede, ora)
            self._consentito(attore, s)
            p = {"t": attore.tenant_id, "s": s}
            righe = list((await conn.execute(_ELENCO, {**p, "stato": stato, "lim": LIMITE_PAGINA})).all())
            return CorProposte(
                items=await self._pubblica(conn, attore.tenant_id, s, righe),
                open_count=(await conn.execute(_APERTE, p)).scalar_one(),
                as_of=ora,
            )

    async def decidi(
        self,
        sede: sedi.SedeAttiva,
        proposta: uuid.UUID,
        versione: int | None,
        dati: CorApprova | None,
        verifica: Callable[[AsyncConnection], Awaitable[identita.Attore]],
    ) -> CorProposta:
        """Con `versione` (del paziente) approva; senza, rifiuta."""
        azione = A_RIFIUTA if versione is None else A_APPROVA
        async with self.visite.scrittura(sede.sessione, azione) as conn:
            s = sede.site_id
            attore = await verifica(conn)  # TOCTOU
            self._consentito(attore, s, proposta)
            t = attore.tenant_id
            p = {"t": t, "s": s, "i": proposta}
            r = (await conn.execute(_UNA, p)).one_or_none()
            if r is None or not r[7]:
                raise account.NonTrovato(M_PROPOSTA, None, {s}, CH_APPROVA)
            if versione is not None:  # prima il paziente, come ogni modifica dell'anagrafica
                await self.pazienti._riga(conn, attore, s, r[3], True)
            stato, _ = (await conn.execute(_BLOCCA, p)).one()
            if stato != "in_attesa":
                raise PropostaDecisa(M_DECISA, proposta, {s}, CH_APPROVA)
            nuovo_id = None
            if versione is not None:
                r = (await conn.execute(_UNA, p)).one()
                nuovo_id = await self._applica(conn, attore, s, r, versione, dati or CorApprova())
            esito = "rifiutata" if versione is None else "approvata"
            await conn.execute(
                _DECIDI, {"t": t, "i": proposta, "stato": esito, "a": attore.account_id, "d": nuovo_id}
            )
            traccia = account.evento_audit(
                attore, azione, "consentito", proposta, [s], oggetto=CH_APPROVA, tipo=TIPO
            )
            if traccia is not None:
                await self.registro.registra(traccia, conn)
            return (await self._pubblica(conn, t, s, [(await conn.execute(_UNA, p)).one()]))[0]

    async def _applica(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        s: uuid.UUID,
        r: Any,
        versione: int,
        dati: CorApprova,
    ) -> uuid.UUID:
        """L'anagrafica cambia dalla stessa porta di sempre: versione nuova del domicilio, evento, storico e audit."""
        paziente = await self.pazienti._dettaglio(conn, attore, s, r[3])
        if paziente.version != versione:
            raise account.VersioneDiversa("versione_diversa", r[3], {s}, CH_APPROVA)
        _, nuovo, _ = _unisci(r)
        punto = dati.coordinates or nuovo.coordinates
        if punto is None or not nuovo.street:
            raise account.RichiestaNonValida(M_COORDINATE, r[0], {s}, CH_APPROVA, "coordinates")
        campi: dict[str, Any] = {}
        if paziente.address is not None:  # piano, citofono, referente e note d'accesso restano
            campi = paziente.address.model_dump(include=set(pazienti.Domicilio.model_fields))
        qualita = dati.geocode_quality if dati.coordinates is not None else None
        if (
            qualita is None
            and paziente.address is not None
            and paziente.address.coordinates == punto
            and dati.coordinates is None
        ):
            qualita = paziente.address.geocode_quality
        campi.update(
            street=nuovo.street, civic=nuovo.civic, city=nuovo.city, postal_code=nuovo.postal_code,
            coordinates=punto.model_dump(), geocode_quality=qualita or "manuale",
        )  # fmt: skip
        fatto = await self.pazienti.modifica(
            conn,
            attore,
            s,
            r[3],
            pazienti.ModificaPaziente(address=pazienti.Domicilio.model_validate(campi)),
            versione,
        )
        assert fatto.address is not None  # noqa: S101 (appena scritto)
        return fatto.address.id
