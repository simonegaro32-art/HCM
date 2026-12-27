"""Centro avvisi (W-LIF-006, W-HUB-004, W-HUB-017, W-APP-008; CA-LIF-006-01, CA-HUB-004-01, CA-HUB-017-01, CA-APP-008-01; PER-041;
HCM-08 `T/notifications`, `M/notifications`; DEC-161, DEC-162; DoR M08 §8). `avvisi.py` e un'altra cosa: gli avvisi di sicurezza.

- Gli avvisi li creano e li chiudono i trigger di 0063 dove il fatto e scritto. Qui si leggono, si segnano letti e, solo per le
  segnalazioni di una persona, si chiudono a mano. Leggere non risolve mai niente.
- Hub: `GET T/notifications` riunisce TUTTE le sedi in cui chi chiede ha la chiave, con l'origine di ognuno. Non da nessun diritto in
  piu: per aprire cio che riguarda un'altra sede si passa prima a quella sede, con il controllo di sempre.
- I conflitti con la stessa causa e la stessa risorsa stanno in un avviso solo; le visite che riguarda si leggono al momento.
- `severity`: cio che riguarda una visita che comincia entro 24 ore e urgente adesso, anche se ieri non lo era.
- App: `GET M/notifications`, solo i propri, senza nomi ne indirizzi; `visit_id` solo se la visita e ancora sua. `on_shift`: solo in
  turno l'app puo richiamare l'attenzione (REQ-APP-008); fuori turno il numero si vede lo stesso.

Gli istanti dell'avviso (`first_at`, `last_at`) sono del database, quelli delle visite dell'orologio del server.
"""

# ruff: noqa: E501 (testo lungo; SQL composto solo da frammenti costanti)
from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Awaitable, Callable, Iterable, Sequence
from datetime import datetime, timedelta
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import account, identita, permessi, sedi, visite
from hcm_backend.realtime import Sessione

A_ELENCO = "avvisi.elenco"
A_LETTO = "avvisi.letto"
A_RISOLVI = "avvisi.risolto"
A_MIEI = "avvisi.miei"
TIPO = "notification"
CH_NOTIFICHE = "operativo.notifiche.consultare"  # PER-041
CH_CANALE = "operativo.comunicazioni.canale_sede"  # PER-042, come in messaggi.py
M_AVVISO = "avviso_non_disponibile"
M_AUTOMATICO = "avviso_si_chiude_da_solo"
M_CHIUSO = "avviso_gia_risolto"
# VALORI PROVVISORI
URGENTE_ENTRO = timedelta(hours=24)
GIORNI_OPERATORE = 14
VISITA_PASSATA = timedelta(hours=24)  # poi una novita su quella visita non serve piu
LIMITE = 200
LIMITE_OPERATORE = 100
VISITE_MASSIME = 20

Categoria = Literal[
    "conflitto", "registrazione", "esecuzione", "segnalazione", "passaggio", "trasferimento", "visita", "istruzioni", "ritardo",
    "mezzo", "domicilio", "messaggio",
]  # fmt: skip
CodiceAvviso = Literal[
    "conflitto_aperto", "registrazione_da_controllare", "visita_non_eseguita", "visita_interrotta", "imprevisto_segnalato",
    "turno_finito_prima", "passaggio_da_comunicare", "richiesta_trasferita", "visita_assegnata", "visita_tolta", "visita_annullata",
    "visita_spostata", "visita_modificata", "visita_riaperta", "istruzioni_cambiate", "ritardo_segnalato", "registrazione_accettata",
    "registrazione_non_accettata", "mezzo_senza_segnale", "rientro_in_ritardo", "domicilio_da_controllare", "domicilio_corretto",
    "domicilio_non_corretto", "messaggio_urgente", "urgenza_passata", "urgenza_senza_responsabile",
]  # fmt: skip
Gravita = Literal["urgente", "importante", "informativa"]
Stato = Literal["aperto", "risolto"]
A_MANO: frozenset[str] = frozenset({"esecuzione", "segnalazione"})
_ORDINE: dict[str, int] = {"urgente": 0, "importante": 1, "informativa": 2}


class AvvisoAutomatico(account.ConflittoRisorsa):
    voce = (M_AUTOMATICO, "L'avviso si chiude da solo quando il problema e sistemato")


class AvvisoRisolto(account.ConflittoRisorsa):
    voce = (M_CHIUSO, "L'avviso e gia stato chiuso")


class NotVisita(BaseModel):
    """Che cosa riguarda: una visita, oppure una prestazione non ancora fissata (allora solo la richiesta)."""

    visit_id: uuid.UUID | None
    request_id: uuid.UUID | None
    starts_at: datetime | None


class NotSegnalazione(BaseModel):
    reason_code: str
    note: str | None
    occurred_at: datetime
    received_at: datetime
    operator_absent: bool = Field(
        description="Quando e arrivata l'operatore risultava assente: se no, le sue visite non sono state segnate"
    )


class NotRientro(BaseModel):
    """Il mezzo dovrebbe rientrare a `expected_return` invece che a `planned_return`; `next_departure`: la sua uscita successiva."""

    planned_return: datetime
    expected_return: datetime
    overdue: bool = Field(
        description="Doveva essere rientrato e una visita e ancora aperta: `expected_return` e solo l'ora del controllo"
    )
    next_departure: datetime | None


class NotAvviso(BaseModel):
    """`visits`: le prime 20, dalla piu vicina; `count`: quante sono. Nomi, targhe e nota solo a chi puo vedere il calendario di
    quella sede."""

    id: uuid.UUID
    site_id: uuid.UUID
    site_name: str
    timezone: str
    category: Categoria
    code: CodiceAvviso
    cause_code: str | None
    severity: Gravita
    state: Stato
    count: int
    occurrences: int
    visits: list[NotVisita]
    operator_id: uuid.UUID | None
    operator_name: str | None
    vehicle_id: uuid.UUID | None
    vehicle_code: str | None
    request_id: uuid.UUID | None
    report: NotSegnalazione | None
    vehicle_return: NotRientro | None = Field(description="Solo per un rientro in ritardo ancora aperto")
    first_at: datetime
    last_at: datetime
    read: bool
    can_resolve: bool
    resolved_at: datetime | None


class NotSede(BaseModel):
    site_id: uuid.UUID
    site_name: str
    open_count: int
    unread_count: int


class NotCentro(BaseModel):
    """I conteggi riguardano tutti gli avvisi aperti delle sedi autorizzate, qualunque sia il filtro."""

    items: list[NotAvviso]
    truncated: bool
    open_count: int
    unread_count: int
    urgent_count: int
    sites: list[NotSede]
    as_of: datetime


class NotLetto(BaseModel):
    """`last_at` dell'avviso che si aveva davanti: una novita arrivata dopo resta da leggere."""

    model_config = ConfigDict(extra="forbid")

    last_at: AwareDatetime


class NotMio(BaseModel):
    id: uuid.UUID
    site_name: str
    timezone: str
    category: Categoria
    code: CodiceAvviso
    severity: Gravita
    starts_at: datetime | None
    visit_id: uuid.UUID | None = Field(description="Solo se la visita e ancora assegnata a chi chiede")
    last_at: datetime
    read: bool


class NotMiei(BaseModel):
    """Prima quelli urgenti da leggere, poi dal piu recente. `on_shift`: chi chiede e in turno adesso."""

    items: list[NotMio]
    truncated: bool
    unread_count: int
    on_shift: bool
    as_of: datetime


_BASE = (
    "SELECT n.id, n.site_id, s.name, s.timezone, n.category, n.code, n.cause_code, n.severity, n.state, n.occurrences, n.dedup_key, "
    "n.visit_id, g.agreed_start, n.subject_operator_id, o.last_name || ' ' || o.first_name, n.subject_vehicle_id, m.code, n.request_id, "
    "e.structured_reason, e.note, e.occurred_at, e.received_at, n.first_at, n.last_at, COALESCE(r.seen_through >= n.last_at, false), n.resolved_at, "
    "EXISTS (SELECT 1 FROM operator_unavailability u WHERE u.tenant_id = e.tenant_id AND u.operator_id = e.operator_id "
    "AND u.period @> e.received_at), l.planned_return, l.expected_return, l.next_departure, l.expected_return > l.reported_return "
    "FROM notification n JOIN site s ON s.tenant_id = n.tenant_id AND s.id = n.site_id "
    "LEFT JOIN visit v ON v.tenant_id = n.tenant_id AND v.id = n.visit_id "
    "LEFT JOIN visit_agreement_revision g ON g.tenant_id = v.tenant_id AND g.id = v.current_agreement_id "
    "LEFT JOIN operator o ON o.tenant_id = n.tenant_id AND o.id = n.subject_operator_id "
    "LEFT JOIN vehicle m ON m.tenant_id = n.tenant_id AND m.id = n.subject_vehicle_id "
    "LEFT JOIN operator_operational_event e ON e.tenant_id = n.tenant_id AND e.id = n.event_id "
    "LEFT JOIN vehicle_late_return l ON l.tenant_id = n.tenant_id AND l.vehicle_id = n.subject_vehicle_id AND l.state = 'aperto' "
    "AND n.code = 'rientro_in_ritardo' AND n.state = 'aperto' "
    "LEFT JOIN notification_recipient r ON r.tenant_id = n.tenant_id AND r.notification_id = n.id AND r.account_id = :a "
    "WHERE n.tenant_id = :t AND n.site_id = ANY(:sedi) AND n.operator_id IS NULL "
    "AND (n.category <> 'messaggio' OR n.site_id = ANY(:canale)) "
)
_APERTI = text(_BASE + "AND n.state = 'aperto'")
_RISOLTI = text(
    _BASE + "AND n.state = 'risolto' AND (CAST(:cat AS text) IS NULL OR n.category = :cat) "
    "AND (CAST(:grav AS text) IS NULL OR n.severity = :grav) AND (CAST(:v AS uuid) IS NULL OR n.visit_id = :v) "
    "AND NOT (:leggere AND COALESCE(r.seen_through >= n.last_at, false)) ORDER BY n.resolved_at DESC, n.id LIMIT :lim"
)
_UNO = text(_BASE + "AND n.id = :i")
# le visite e le prestazioni di ogni gruppo di conflitti o di registrazioni ancora aperto
_MEMBRI = text(
    "SELECT c.site_id, notification_chiave_conflitto(c.cause_code, c.vehicle_id, c.operator_id, c.visit_id) AS chiave, c.visit_id, "
    "l.request_id, g.agreed_start FROM operational_conflict c "
    "LEFT JOIN visit v ON v.tenant_id = c.tenant_id AND v.id = c.visit_id "
    "LEFT JOIN visit_agreement_revision g ON g.tenant_id = v.tenant_id AND g.id = v.current_agreement_id "
    "LEFT JOIN occurrence x ON x.tenant_id = c.tenant_id AND x.id = c.occurrence_id "
    "LEFT JOIN request_line l ON l.tenant_id = x.tenant_id AND l.id = x.request_line_id "
    "WHERE c.tenant_id = :t AND c.site_id = ANY(:sedi) AND c.state = 'aperto' "
    "UNION ALL SELECT k.site_id, 'registrazione:' || k.operator_id, k.visit_id, NULL, g.agreed_start FROM sync_conflict k "
    "JOIN visit v ON v.tenant_id = k.tenant_id AND v.id = k.visit_id "
    "JOIN visit_agreement_revision g ON g.tenant_id = v.tenant_id AND g.id = v.current_agreement_id "
    "WHERE k.tenant_id = :t AND k.site_id = ANY(:sedi) AND k.state = 'aperto' ORDER BY agreed_start NULLS LAST, visit_id"
)
_LETTO = text(
    "INSERT INTO notification_recipient AS r (tenant_id, notification_id, account_id, seen_through) "
    "SELECT n.tenant_id, n.id, :a, LEAST(n.last_at, CAST(:fino AS timestamptz)) FROM notification n "
    "WHERE n.tenant_id = :t AND n.id = :i AND (CAST(:op AS uuid) IS NOT NULL OR n.site_id = ANY(:sedi)) AND n.operator_id IS NOT DISTINCT FROM CAST(:op AS uuid) "
    "ON CONFLICT (tenant_id, notification_id, account_id) DO UPDATE SET seen_through = GREATEST(r.seen_through, EXCLUDED.seen_through) "
    "RETURNING 1"
)
_BLOCCA = text(
    "SELECT category, state FROM notification WHERE tenant_id = :t AND site_id = :s AND id = :i AND operator_id IS NULL FOR UPDATE"
)
_RISOLVI = text(
    "UPDATE notification SET state = 'risolto', resolved_at = clock_timestamp(), resolved_by = :a WHERE tenant_id = :t AND id = :i"
)
_SEDI = text("SELECT id, name FROM site WHERE tenant_id = :t AND id = ANY(:sedi) ORDER BY name, id")
# sono suoi e senza nomi: si leggono anche se intanto lavora in un'altra sede; la visita si apre solo dalla sede di adesso
_MIEI = text(
    "SELECT n.id, s.name, s.timezone, n.category, n.code, n.severity, n.starts_at, "
    "(SELECT v.id FROM visit v JOIN visit_role_assignment a ON a.tenant_id = v.tenant_id "
    "AND a.visit_schedule_revision_id = v.current_schedule_revision_id AND a.operator_id = :op "
    "WHERE v.tenant_id = n.tenant_id AND v.id = n.visit_id AND v.lifecycle_state = 'confermata' AND v.site_id = ANY(:sedi) LIMIT 1), "
    "n.last_at, COALESCE(r.seen_through >= n.last_at, false) AS letto, count(*) OVER (), "
    "count(*) FILTER (WHERE COALESCE(r.seen_through >= n.last_at, false) = false) OVER () "
    "FROM notification n JOIN site s ON s.tenant_id = n.tenant_id AND s.id = n.site_id "
    "LEFT JOIN notification_recipient r ON r.tenant_id = n.tenant_id AND r.notification_id = n.id AND r.account_id = :a "
    "WHERE n.tenant_id = :t AND n.operator_id = :op AND n.state = 'aperto' "
    "AND n.last_at > clock_timestamp() - make_interval(days => :giorni) "
    "AND (n.starts_at IS NULL OR n.starts_at > :soglia) "
    # se non ci stanno tutti, prima quelli urgenti da leggere
    "ORDER BY (COALESCE(r.seen_through >= n.last_at, false) = false AND (n.severity = 'urgente' "
    "OR (n.severity = 'importante' AND COALESCE(n.starts_at <= :vicina, false)))) DESC, n.last_at DESC, n.id LIMIT :lim"
)
_IN_TURNO = text(
    "SELECT EXISTS (SELECT 1 FROM shift_revision r JOIN shift_segment g ON g.tenant_id = r.tenant_id AND g.shift_revision_id = r.id "
    "WHERE r.tenant_id = :t AND r.operator_id = :op AND r.superseded_at IS NULL AND g.period @> CAST(:ora AS timestamptz)) "
    "AND NOT EXISTS (SELECT 1 FROM operator_unavailability u WHERE u.tenant_id = :t AND u.operator_id = :op AND u.cancelled_at IS NULL "
    "AND u.period @> CAST(:ora AS timestamptz))"
)


async def in_turno(conn: AsyncConnection, t: uuid.UUID, op: uuid.UUID, ora: datetime) -> bool:
    """Dentro un segmento del turno, pause comprese, e non assente."""
    return bool((await conn.execute(_IN_TURNO, {"t": t, "op": op, "ora": ora})).scalar_one())


def gravita(base: Gravita, inizio: datetime | None, ora: datetime) -> Gravita:
    """La visita comincia entro 24 ore, o e cominciata da poco: cio che era importante adesso e urgente."""
    vicina = inizio is not None and ora - VISITA_PASSATA < inizio <= ora + URGENTE_ENTRO
    return "urgente" if base == "importante" and vicina else base


def _ordina(voci: Iterable[NotAvviso]) -> list[NotAvviso]:
    recenti = sorted(voci, key=lambda x: (x.last_at, x.id.int), reverse=True)
    return sorted(recenti, key=lambda x: _ORDINE[x.severity])


class ServizioNotifiche:
    def __init__(self, servizio: visite.ServizioVisite) -> None:
        self.visite = servizio
        self.registro, self.orologio = servizio.registro, servizio.orologio

    # --- hub -------------------------------------------------------------------------------------------------------

    async def _autorizzate(
        self, conn: AsyncConnection, sessione: Sessione
    ) -> tuple[identita.Attore, list[uuid.UUID]]:
        attore = await identita.carica_attore(conn, sessione, self.orologio())
        if attore is None:
            raise account.NonAutenticato("sessione_non_valida")
        if attore.ruolo not in sedi.RUOLI_HUB:
            raise account.NonConsentito("ruolo_non_consentito", None, None, CH_NOTIFICHE)
        ammesse = sorted(permessi.sedi_abilitate(attore, CH_NOTIFICHE), key=str)
        if not ammesse:
            raise account.NonConsentito("permesso_negato", None, attore.site_ids, CH_NOTIFICHE)
        return attore, ammesse

    @staticmethod
    def _canale(attore: identita.Attore, ammesse: list[uuid.UUID]) -> list[uuid.UUID]:
        """Dove puo leggere i messaggi della sede (PER-042): altrove non vede nemmeno che ce n'e uno urgente."""
        return [s for s in ammesse if permessi.consentito(attore, CH_CANALE, s)]

    async def _pubblica(
        self, conn: AsyncConnection, attore: identita.Attore, righe: Sequence[Any], ammesse: list[uuid.UUID]
    ) -> list[NotAvviso]:
        ora = self.orologio()
        gruppi: dict[tuple[uuid.UUID, str], list[NotVisita]] = defaultdict(list)
        if any(r[8] == "aperto" and r[4] in ("conflitto", "registrazione") for r in righe):
            for s, chiave, v, richiesta, inizio in await conn.execute(
                _MEMBRI, {"t": attore.tenant_id, "sedi": ammesse}
            ):
                gruppi[s, chiave].append(NotVisita(visit_id=v, request_id=richiesta, starts_at=inizio))
        voci = []
        for r in righe:
            vede = permessi.consentito(attore, visite.CH_CALENDARIO, r[1])
            sua = [NotVisita(visit_id=r[11], request_id=r[17], starts_at=r[12])] if r[11] or r[17] else []
            membri = gruppi.get((r[1], r[10])) if r[8] == "aperto" else None
            # la stessa visita puo avere piu registrazioni da controllare: si conta una volta
            riguarda = list(
                {
                    (x.visit_id, x.request_id if x.visit_id is None else None): x for x in membri or sua
                }.values()
            )
            inizi = [
                x.starts_at
                for x in riguarda
                if x.starts_at is not None and x.starts_at > ora - VISITA_PASSATA
            ]
            voci.append(
                NotAvviso(
                    id=r[0], site_id=r[1], site_name=r[2], timezone=r[3], category=r[4], code=r[5], cause_code=r[6],
                    severity=gravita(r[7], min(inizi, default=None), ora) if r[8] == "aperto" else r[7],
                    state=r[8], count=max(1, len(riguarda)), occurrences=r[9], visits=riguarda[:VISITE_MASSIME],
                    operator_id=r[13], operator_name=r[14] if vede else None, vehicle_id=r[15], vehicle_code=r[16] if vede else None,
                    request_id=r[17],
                    report=None if r[18] is None else NotSegnalazione(
                        reason_code=r[18], note=r[19] if vede else None, occurred_at=r[20], received_at=r[21], operator_absent=r[26]
                    ),
                    vehicle_return=None if r[27] is None else NotRientro(
                        planned_return=r[27], expected_return=r[28], next_departure=r[29], overdue=r[30]
                    ),
                    first_at=r[22], last_at=r[23], read=r[24], can_resolve=r[8] == "aperto" and r[4] in A_MANO, resolved_at=r[25],
                )
            )  # fmt: skip
        return voci

    async def centro(
        self,
        sessione: Sessione,
        *,
        stato: Stato = "aperto",
        sede: uuid.UUID | None = None,
        gravita_: Gravita | None = None,
        categoria: Categoria | None = None,
        visita: uuid.UUID | None = None,
        solo_da_leggere: bool = False,
    ) -> NotCentro:
        async with self.visite.scrittura(sessione, A_ELENCO) as conn:
            attore, ammesse = await self._autorizzate(conn, sessione)
            if sede is not None and sede not in ammesse:  # fuori ambito o inesistente: la stessa risposta
                raise account.NonTrovato("sede_non_disponibile", None, None, CH_NOTIFICHE)
            valori = {
                "t": attore.tenant_id,
                "a": attore.account_id,
                "sedi": ammesse,
                "canale": self._canale(attore, ammesse),
            }
            righe = (await conn.execute(_APERTI, valori)).all()
            aperti = _ordina(await self._pubblica(conn, attore, righe, ammesse))
            voci = aperti
            if stato == "risolto":
                scelte = {**valori, "sedi": [sede] if sede else ammesse, "cat": categoria, "grav": gravita_, "v": visita, "leggere": solo_da_leggere, "lim": LIMITE + 1}  # fmt: skip
                chiusi = (await conn.execute(_RISOLTI, scelte)).all()
                voci = await self._pubblica(conn, attore, chiusi, ammesse)
            nomi = (await conn.execute(_SEDI, {"t": attore.tenant_id, "sedi": ammesse})).all()
        voci = [
            x for x in voci
            if (sede is None or x.site_id == sede) and (gravita_ is None or x.severity == gravita_)
            and (categoria is None or x.category == categoria) and not (solo_da_leggere and x.read)
            and (visita is None or any(v.visit_id == visita for v in x.visits))
        ]  # fmt: skip
        return NotCentro(
            items=voci[:LIMITE],
            truncated=len(voci) > LIMITE,
            open_count=len(aperti),
            unread_count=sum(not x.read for x in aperti),
            urgent_count=sum(x.severity == "urgente" for x in aperti),
            sites=[
                NotSede(
                    site_id=i, site_name=nome, open_count=sum(x.site_id == i for x in aperti),
                    unread_count=sum(x.site_id == i and not x.read for x in aperti),
                )
                for i, nome in nomi
            ],
            as_of=self.orologio(),
        )  # fmt: skip

    async def _segna(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        ammesse: list[uuid.UUID],
        op: uuid.UUID | None,
        avviso: uuid.UUID,
        dati: NotLetto,
    ) -> None:
        valori = {
            "t": attore.tenant_id, "a": attore.account_id, "i": avviso, "sedi": ammesse, "op": op, "fino": dati.last_at,
        }  # fmt: skip
        if (await conn.execute(_LETTO, valori)).first() is None:
            raise account.NonTrovato(M_AVVISO, None, None, CH_NOTIFICHE)

    async def letto(self, sessione: Sessione, avviso: uuid.UUID, dati: NotLetto) -> None:
        async with self.visite.scrittura(sessione, A_LETTO) as conn:
            attore, ammesse = await self._autorizzate(conn, sessione)
            await self._segna(conn, attore, ammesse, None, avviso, dati)

    async def risolvi(
        self,
        sede: sedi.SedeAttiva,
        avviso: uuid.UUID,
        verifica: Callable[[AsyncConnection], Awaitable[identita.Attore]],
    ) -> NotAvviso:
        """Una persona dell'ufficio chiude la segnalazione di cui si e occupata. Un problema ancora aperto non si chiude da qui."""
        async with self.visite.scrittura(sede.sessione, A_RISOLVI) as conn:
            s = sede.site_id
            attore = await verifica(conn)
            if not permessi.consentito(attore, CH_NOTIFICHE, s):
                raise account.NonConsentito("permesso_negato", avviso, {s}, CH_NOTIFICHE)
            valori = {"t": attore.tenant_id, "s": s, "i": avviso}
            r = (await conn.execute(_BLOCCA, valori)).one_or_none()
            if r is None:
                raise account.NonTrovato(M_AVVISO, None, {s}, CH_NOTIFICHE)
            if r[0] not in A_MANO:
                raise AvvisoAutomatico(M_AUTOMATICO, avviso, {s}, CH_NOTIFICHE)
            if r[1] != "aperto":
                raise AvvisoRisolto(M_CHIUSO, avviso, {s}, CH_NOTIFICHE)
            await conn.execute(_RISOLVI, {"t": attore.tenant_id, "i": avviso, "a": attore.account_id})
            traccia = account.evento_audit(
                attore, A_RISOLVI, "consentito", avviso, [s], oggetto=CH_NOTIFICHE, tipo=TIPO
            )
            if traccia is not None:
                await self.registro.registra(traccia, conn)
            riga = (
                await conn.execute(
                    _UNO, {**valori, "a": attore.account_id, "sedi": [s], "canale": self._canale(attore, [s])}
                )
            ).one()
            return (await self._pubblica(conn, attore, [riga], [s]))[0]

    # --- app -------------------------------------------------------------------------------------------------------

    async def _mio(
        self, conn: AsyncConnection, sessione: Sessione
    ) -> tuple[identita.Attore, uuid.UUID | None, list[uuid.UUID]]:
        attore, op = await self.visite.operatore_m(conn, sessione, CH_NOTIFICHE)
        ammesse = sorted(permessi.sedi_abilitate(attore, CH_NOTIFICHE), key=str)
        if not ammesse:
            raise account.NonConsentito("permesso_negato", None, attore.site_ids, CH_NOTIFICHE)
        return attore, op, ammesse

    async def miei(self, sessione: Sessione) -> NotMiei:
        async with self.visite.scrittura(sessione, A_MIEI) as conn:
            attore, op, ammesse = await self._mio(conn, sessione)
            ora = self.orologio()
            if op is None:
                return NotMiei(items=[], truncated=False, unread_count=0, on_shift=False, as_of=ora)
            valori = {
                "t": attore.tenant_id, "a": attore.account_id, "op": op, "sedi": ammesse, "giorni": GIORNI_OPERATORE,
                "soglia": ora - VISITA_PASSATA, "vicina": ora + URGENTE_ENTRO, "lim": LIMITE_OPERATORE,
            }  # fmt: skip
            righe = (await conn.execute(_MIEI, valori)).all()
            turno = await in_turno(conn, attore.tenant_id, op, ora)
        voci = [
            NotMio(
                id=r[0], site_name=r[1], timezone=r[2], category=r[3], code=r[4], severity=gravita(r[5], r[6], ora), starts_at=r[6],
                visit_id=r[7], last_at=r[8], read=r[9],
            )
            for r in righe
        ]  # fmt: skip
        voci.sort(key=lambda x: x.read or x.severity != "urgente")
        return NotMiei(
            items=voci, truncated=bool(righe) and righe[0][10] > len(righe), unread_count=righe[0][11] if righe else 0,
            on_shift=turno, as_of=ora,
        )  # fmt: skip

    async def mio_letto(self, sessione: Sessione, avviso: uuid.UUID, dati: NotLetto) -> None:
        async with self.visite.scrittura(sessione, A_LETTO) as conn:
            attore, op, ammesse = await self._mio(conn, sessione)
            if op is None:
                raise account.NonTrovato(M_AVVISO, None, None, CH_NOTIFICHE)
            await self._segna(conn, attore, ammesse, op, avviso, dati)
