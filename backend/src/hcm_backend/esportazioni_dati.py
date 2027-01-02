"""Che cosa si puo esportare dall'hub e come si legge (W-HUB-013; REQ-HUB-013; HCM-04 PER-039; DEC-209…211).

Ogni elenco ha le sue colonne in un registro chiuso: si legge dal database solo cio che e stato scelto, e solo se l'account puo gia vederlo
nelle pagine dell'hub. Nessuna statistica, nessun costo, nessun registro di sicurezza, nessun messaggio individuale: nemmeno i propri.
Citofono e note di accesso al domicilio non si esportano: servono a chi va sul posto, che li ha nell'app.
"""

# ruff: noqa: E501, S608 (testo lungo; SQL composto solo da frammenti costanti del registro, ogni valore e un parametro)
from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import annunci, messaggi, operatori, ricerca_comunicazioni, storico, veicoli, visite
from hcm_backend import esportazioni_testi as parole
from hcm_backend.documento import Cella, Momento, Numero

Insieme = Literal["visite", "operatori", "veicoli", "storico", "pazienti", "comunicazioni"]
Filtro = Literal[
    "visit_state", "priority", "service_id", "operator_id", "vehicle_id", "status", "qualification_id", "event_type", "channel"
]  # fmt: skip
CH_PAZIENTE = visite.CH_PAZIENTE
NON_VISIBILE = "Nome non visibile"
Tipo = Literal["testo", "momento", "minuti", "si_no"]


@dataclass(frozen=True)
class Colonna:
    """`sql`: da dove viene, uno per ramo della lettura. `permesso`: serve anche questo. `base`: fra quelle proposte."""

    titolo: str
    sql: tuple[str, ...]
    peso: float = 1.0
    tipo: Tipo = "testo"
    voci: dict[str, str] | None = None
    permesso: str | None = None
    base: bool = True


@dataclass(frozen=True)
class Definizione:
    titolo: str
    permessi: tuple[str, ...]
    colonne: dict[str, Colonna]
    filtri: tuple[Filtro, ...]
    # un ramo per ogni tabella letta; `{colonne}` e cio che si e scelto, piu `chiave` e `quando` per l'ordine
    rami: tuple[str, ...]
    ordine: str
    periodo: bool = False
    avviso: str = ""
    # contiene dati di persone: conta per l'avviso di esportazioni insolite
    personale: bool = True


def _c(titolo: str, sql: str, peso: float = 1.0, **x: Any) -> Colonna:
    return Colonna(titolo, (sql,), peso, **x)


def _nome_paziente(colonna: str) -> str:
    """Solo finche la sede ha accesso al paziente, come nell'elenco delle visite."""
    return (
        f"(SELECT {colonna} FROM patient p JOIN patient_site_access pa ON pa.tenant_id = p.tenant_id AND pa.patient_id = p.id "
        "AND pa.site_id = v.site_id AND pa.revoked_at IS NULL WHERE p.tenant_id = q.tenant_id AND p.id = q.patient_id)"
    )


_STATO_VISITA = (
    "CASE WHEN v.lifecycle_state = 'annullata' THEN 'annullata' ELSE COALESCE(y.state, 'da_eseguire') END"
)
_SQUADRA = (
    "FROM visit_role_assignment a {} WHERE a.tenant_id = v.tenant_id "
    "AND a.visit_schedule_revision_id = v.current_schedule_revision_id"
)
_CON_OPERATORE = "JOIN operator w ON w.tenant_id = a.tenant_id AND w.id = a.operator_id"
_CON_VEICOLO = (
    "JOIN route_block b ON b.tenant_id = a.tenant_id AND b.id = a.route_block_id "
    "JOIN vehicle m ON m.tenant_id = b.tenant_id AND m.id = b.vehicle_id"
)
_VISITE = Definizione(
    "Visite",
    (visite.CH_CALENDARIO,),
    {
        "inizio": _c("Inizio concordato", "g.agreed_start", tipo="momento"),
        "durata": _c("Durata (min)", "g.duration_s / 60", 0.6, tipo="minuti"),
        "paziente": _c("Paziente", f"COALESCE({_nome_paziente("p.last_name || ' ' || p.first_name")}, '{NON_VISIBILE}')", 1.3, permesso=CH_PAZIENTE),
        "indirizzo": _c(
            "Indirizzo",
            "(SELECT concat_ws(', ', n.street || ' ' || n.civic, concat_ws(' ', n.postal_code, n.city)) FROM visit_address_snapshot n "
            f"WHERE n.tenant_id = g.tenant_id AND n.id = g.address_snapshot_id AND {_nome_paziente('true')})",
            1.6, permesso=CH_PAZIENTE, base=False,
        ),
        "telefono": _c("Telefono", _nome_paziente("p.phone"), permesso=CH_PAZIENTE, base=False),
        "prestazione": _c("Prestazione", "c.name", 1.3),
        "priorita": _c("Priorità", "q.priority", 0.7, voci=parole.PRIORITA),
        "operatori": _c("Operatori", f"(SELECT string_agg(w.last_name || ' ' || w.first_name, ', ' ORDER BY w.last_name, w.first_name, w.id) {_SQUADRA.format(_CON_OPERATORE)})", 1.4),
        "veicolo": _c("Veicolo", f"(SELECT min(m.code) {_SQUADRA.format(_CON_VEICOLO)})", 0.7),
        "stato": _c("Stato", _STATO_VISITA, 0.9, voci=parole.STATI_VISITA),
        "motivo": _c(
            "Motivo",
            "COALESCE(y.reason_code, (SELECT x.reason_code FROM occurrence_cancellation x WHERE x.tenant_id = v.tenant_id AND x.visit_id = v.id LIMIT 1))",
            1.2, voci=parole.MOTIVI, base=False,
        ),
        "arrivo": _c("Arrivo", "y.arrived_at", tipo="momento", base=False),
        "iniziata": _c("Inizio effettivo", "y.started_at", tipo="momento", base=False),
        "finita": _c("Fine effettiva", "y.ended_at", tipo="momento", base=False),
    },
    ("visit_state", "priority", "service_id", "operator_id", "vehicle_id"),
    (
        "SELECT {colonne}, g.agreed_start AS quando, v.id AS chiave FROM visit v "
        "JOIN occurrence o ON o.tenant_id = v.tenant_id AND o.id = v.occurrence_id "
        "JOIN service_request q ON q.tenant_id = o.tenant_id AND q.id = o.request_id "
        "JOIN request_line l ON l.tenant_id = o.tenant_id AND l.id = o.request_line_id "
        "JOIN service_catalog c ON c.tenant_id = l.tenant_id AND c.id = l.service_id "
        "JOIN visit_agreement_revision g ON g.tenant_id = v.tenant_id AND g.visit_id = v.id AND g.id = v.current_agreement_id "
        "LEFT JOIN visit_execution y ON y.tenant_id = v.tenant_id AND y.visit_id = v.id AND y.active "
        "WHERE v.tenant_id = :t AND v.site_id = :s AND g.agreed_start >= :da AND g.agreed_start < :a "
        f"AND (CAST(:visit_state AS text) IS NULL OR {_STATO_VISITA} = :visit_state) "
        "AND (CAST(:priority AS text) IS NULL OR q.priority = :priority) "
        "AND (CAST(:service_id AS uuid) IS NULL OR l.service_id = :service_id) "
        f"AND (CAST(:operator_id AS uuid) IS NULL OR EXISTS (SELECT 1 {_SQUADRA.format('')} AND a.operator_id = :operator_id)) "
        f"AND (CAST(:vehicle_id AS uuid) IS NULL OR EXISTS (SELECT 1 {_SQUADRA.format(_CON_VEICOLO)} AND m.id = :vehicle_id))",
    ),
    "quando, chiave",
    periodo=True,
)  # fmt: skip

_APERTA = "x.valid_from <= :oggi AND (x.valid_to IS NULL OR x.valid_to > :oggi)"
_OPERATORI = Definizione(
    "Operatori",
    (operatori.CH_OPERATORI,),
    {
        "cognome": _c("Cognome", "o.last_name"),
        "nome": _c("Nome", "o.first_name"),
        "codice": _c("Codice", "o.code", 0.7),
        "qualifiche": _c("Qualifiche", f"(SELECT string_agg(k.label, ', ' ORDER BY k.label) FROM operator_qualification x JOIN qualification k ON k.tenant_id = x.tenant_id AND k.id = x.qualification_id WHERE x.tenant_id = o.tenant_id AND x.operator_id = o.id AND {_APERTA})", 1.6),
        "dotazioni": _c("Attrezzature", f"(SELECT string_agg(DISTINCT k.label, ', ' ORDER BY k.label) FROM operator_equipment x JOIN equipment_type k ON k.tenant_id = x.tenant_id AND k.id = x.equipment_type_id WHERE x.tenant_id = o.tenant_id AND x.operator_id = o.id AND {_APERTA})", 1.6, base=False),
        "guida": _c("Può guidare", "o.driving_eligible", 0.7, tipo="si_no"),
        "sede": _c("Sede principale", "COALESCE((SELECT z.name FROM site z WHERE z.tenant_id = o.tenant_id AND z.id = o.main_site_id AND z.id = ANY(:sedi)), 'Un''altra sede')", 1.2, base=False),
        "stato": _c("Stato", "o.status", 0.8, voci=parole.STATI),
    },
    ("status", "qualification_id"),
    (
        "SELECT {colonne}, lower(o.last_name) AS quando, lower(o.first_name) AS poi, o.id AS chiave FROM operator o "
        f"WHERE o.tenant_id = :t AND (o.main_site_id = :s OR {messaggi.SEDE_ADESSO} = :s) "
        "AND (CAST(:status AS text) IS NULL OR o.status = :status) "
        "AND (CAST(:qualification_id AS uuid) IS NULL OR EXISTS (SELECT 1 FROM operator_qualification x WHERE x.tenant_id = o.tenant_id "
        f"AND x.operator_id = o.id AND x.qualification_id = :qualification_id AND {_APERTA}))",
    ),
    "quando, poi, chiave",
    avviso="Gli operatori di questa sede e quelli che ci lavorano adesso, com'erano al momento dell'esportazione.",
)  # fmt: skip

_VEICOLI = Definizione(
    "Veicoli",
    (veicoli.CH_RISORSE,),
    {
        "codice": _c("Codice", "v.code"),
        "targa": _c("Targa", "v.plate_normalized"),
        "stato": _c("Stato", "v.status", voci=parole.STATI),
        "fermo": _c("Fermo adesso", "u.period IS NOT NULL", tipo="si_no"),
        "motivo": _c("Motivo del fermo", "u.reason_code", voci=parole.FERMI),
        "fermo_da": _c("Fermo dal", "lower(u.period)", tipo="momento", base=False),
        "fermo_fino": _c("Fermo fino al", "upper(u.period)", tipo="momento"),
    },
    ("status",),
    (
        "SELECT {colonne}, v.code AS quando, v.id AS chiave FROM vehicle v LEFT JOIN LATERAL (SELECT w.period, w.reason_code "
        "FROM vehicle_unavailability w WHERE w.tenant_id = v.tenant_id AND w.vehicle_id = v.id AND w.cancelled_at IS NULL "
        "AND w.period @> CAST(:ora AS timestamptz) ORDER BY upper(w.period) DESC NULLS FIRST LIMIT 1) u ON true "
        "WHERE v.tenant_id = :t AND v.site_id = :s AND (CAST(:status AS text) IS NULL OR v.status = :status)",
    ),
    "quando, chiave",
    avviso="I veicoli della sede, com'erano al momento dell'esportazione.",
    personale=False,
)

# i nomi e le parole si aggiungono dopo, con la stessa lettura della pagina «Storico»
_STORICO = Definizione(
    "Storico",
    (storico.CH_STORICO,),
    {
        "quando": _c("Quando", "occurred_at", tipo="momento"),
        "evento": _c("Che cosa", "event_type", 1.6),
        "soggetto": _c("Su che cosa", "aggregate_id", 1.6),
        "autore": _c("Chi", "actor_account_id", 1.2),
        "motivo": _c("Motivo", "reason_code", 1.2, voci=parole.MOTIVI),
    },
    ("event_type", "operator_id", "vehicle_id"),
    (
        f"SELECT {storico.COLONNE_EVENTO}, occurred_at AS quando, id AS chiave FROM operational_history_event "
        "WHERE tenant_id = :t AND site_id = :s AND occurred_at >= :da AND occurred_at < :a "
        "AND (aggregate_type <> 'richiesta' OR :richieste) "
        "AND (CAST(:event_type AS text) IS NULL OR event_type = :event_type) "
        f"AND (CAST(:operator_id AS uuid) IS NULL OR {storico.F_OPERATORE.replace(':operatore', ':operator_id')}) "
        f"AND (CAST(:vehicle_id AS uuid) IS NULL OR {storico.F_VEICOLO.replace(':veicolo', ':vehicle_id')})",
    ),
    "quando, chiave",
    periodo=True,
    avviso="I valori di prima e dopo ogni modifica si leggono nella pagina «Storico».",
)

_PAZIENTI = Definizione(
    "Pazienti",
    (CH_PAZIENTE,),
    {
        "cognome": _c("Cognome", "p.last_name"),
        "nome": _c("Nome", "p.first_name"),
        "telefono": _c("Telefono", "p.phone"),
        "indirizzo": _c("Indirizzo", "d.street || ' ' || d.civic", 1.6),
        "cap": _c("CAP", "d.postal_code", 0.6),
        "citta": _c("Città", "d.city"),
        "referente": _c("Referente", "d.contact_name", 1.2, base=False),
        "telefono_referente": _c("Telefono del referente", "d.contact_phone", base=False),
        "inserito": _c("In anagrafica dal", "p.created_at", tipo="momento", base=False),
    },
    (),
    (
        "SELECT {colonne}, lower(p.last_name) AS quando, lower(p.first_name) AS poi, p.id AS chiave FROM patient p "
        "JOIN patient_site_access x ON x.tenant_id = p.tenant_id AND x.patient_id = p.id AND x.site_id = :s AND x.revoked_at IS NULL "
        "LEFT JOIN patient_address d ON d.tenant_id = p.tenant_id AND d.patient_id = p.id AND d.superseded_at IS NULL "
        "WHERE p.tenant_id = :t",
    ),
    "quando, poi, chiave",
    avviso="I pazienti della sede, com'erano al momento dell'esportazione.",
)


def _file(chiave: str, riga: str) -> str:
    return (
        "(SELECT string_agg(f.original_name, ', ' ORDER BY k.position) FROM communication_attachment k JOIN communication_file f "
        f"ON f.tenant_id = k.tenant_id AND f.id = k.file_id WHERE k.tenant_id = {riga}.tenant_id AND k.{chiave} = {riga}.id)"
    )


_COMUNICAZIONI = Definizione(
    "Comunicazioni",
    (ricerca_comunicazioni.CH,),
    {
        "quando": Colonna("Quando", ("m.sent_at", "n.published_at"), tipo="momento"),
        "dove": Colonna("Dove", ("'sede'", "'annuncio'"), 0.9, voci=parole.CANALI),
        "operatore": Colonna("Conversazione con", ("o.last_name || ' ' || o.first_name", "NULL"), 1.1),
        "autore": Colonna("Scritto da", ("w.display_name", "w.display_name"), 1.1),
        "titolo": Colonna("Titolo", ("NULL", "n.title"), 1.1),
        "testo": Colonna("Testo", ("m.body", "n.body"), 3.0),
        "allegati": Colonna("File allegati", (_file("message_id", "m"), _file("announcement_id", "n")), 1.2),
        "urgenza": Colonna("Urgenza", ("z.state", "NULL"), 0.8, voci=parole.URGENZE, base=False),
        "gestita_da": Colonna("Urgenza gestita da", ("(SELECT k.display_name FROM account k WHERE k.tenant_id = z.tenant_id AND k.id = z.assigned_account_id)", "NULL"), 1.1, base=False),
        "esito": Colonna("Esito dell'urgenza", ("z.outcome", "NULL"), 1.6, base=False),
        "aperto_da": Colonna(
            "Annuncio aperto da",
            ("NULL", "(SELECT string_agg(COALESCE(j.last_name || ' ' || j.first_name, k.display_name), ', ' ORDER BY i.first_opened_at, i.account_id) "
             "FROM announcement_view i JOIN account k ON k.tenant_id = i.tenant_id AND k.id = i.account_id "
             "LEFT JOIN operator j ON j.tenant_id = k.tenant_id AND j.id = k.operator_id WHERE i.tenant_id = n.tenant_id AND i.announcement_id = n.id)"),
            1.6, permesso=annunci.CH_APERTURE, base=False,
        ),
    },
    ("channel", "operator_id"),
    (
        "SELECT {colonne}, m.sent_at AS quando, m.id AS chiave FROM chat_message m "
        "JOIN conversation c ON c.tenant_id = m.tenant_id AND c.id = m.conversation_id AND c.kind = 'sede' "
        "JOIN operator o ON o.tenant_id = c.tenant_id AND o.id = c.operator_id "
        "JOIN account w ON w.tenant_id = m.tenant_id AND w.id = m.author_account_id "
        "LEFT JOIN chat_urgent_case z ON z.tenant_id = m.tenant_id AND z.message_id = m.id "
        "WHERE m.tenant_id = :t AND m.site_id = :s AND c.site_id = :s AND :canale AND m.sent_at >= :da AND m.sent_at < :a "
        "AND (CAST(:channel AS text) IS NULL OR :channel = 'sede') "
        "AND (CAST(:operator_id AS uuid) IS NULL OR c.operator_id = :operator_id)",
        "SELECT {colonne}, n.published_at AS quando, n.id AS chiave FROM announcement n "
        "JOIN account w ON w.tenant_id = n.tenant_id AND w.id = n.author_account_id "
        "WHERE n.tenant_id = :t AND n.site_id = :s AND :annunci AND n.published_at >= :da AND n.published_at < :a "
        # un annuncio non e di un operatore, come nella ricerca
        "AND (CAST(:channel AS text) IS NULL OR :channel = 'annuncio') AND CAST(:operator_id AS uuid) IS NULL",
    ),
    "quando, chiave",
    periodo=True,
    avviso="I messaggi individuali non si esportano.",
)  # fmt: skip

REGISTRO: dict[Insieme, Definizione] = {
    "visite": _VISITE,
    "operatori": _OPERATORI,
    "veicoli": _VEICOLI,
    "storico": _STORICO,
    "pazienti": _PAZIENTI,
    "comunicazioni": _COMUNICAZIONI,
}


def puo_leggere(quale: Insieme, puo: Callable[[str], bool]) -> bool:
    d = REGISTRO[quale]
    if quale == "comunicazioni" and not (puo(messaggi.CH_CANALE) or puo(annunci.CH_LEGGI)):
        return False
    return all(puo(k) for k in d.permessi)


# il permesso di ogni ramo delle comunicazioni
CH_RAMO = {"sede": messaggi.CH_CANALE, "annuncio": annunci.CH_LEGGI}


def avvisi(quale: Insieme, puo: Callable[[str], bool], di_un_operatore: bool = False) -> list[str]:
    """Che cosa c'e nell'elenco per chi lo chiede: cio che manca per un permesso o per un filtro si dice, o sembrerebbe intero."""
    d = REGISTRO[quale]
    if quale == "comunicazioni":
        if not puo(messaggi.CH_CANALE):
            testo = "Ci sono solo gli annunci: il tuo accesso non comprende i messaggi del canale di sede."
        elif not puo(annunci.CH_LEGGI):
            testo = "Ci sono solo i messaggi del canale di sede: il tuo accesso non comprende gli annunci."
        elif di_un_operatore:
            testo = "Ci sono solo i messaggi del canale di sede con questo operatore: gli annunci sono per tutti e non si filtrano per operatore."
        else:
            testo = "Ci sono i messaggi del canale di sede e gli annunci."
        return [f"{testo} {d.avviso}"]
    mancano = quale == "storico" and not puo(storico.CH_RICHIESTE)
    return [
        *([d.avviso] if d.avviso else []),
        *(["Gli eventi delle richieste non ci sono: il tuo accesso non li comprende."] if mancano else []),
    ]


def _cella(c: Colonna, v: Any, fuso: ZoneInfo) -> Cella:
    if v is None or v == "":
        return None
    if c.tipo == "momento":
        return Momento(v.astimezone(fuso))
    if c.tipo == "minuti":
        return Numero(float(v))
    if c.tipo == "si_no":
        return "Sì" if v else "No"
    if c.voci is not None:  # un codice nuovo senza parole non esce come codice
        return c.voci.get(v, parole.MOTIVO_IGNOTO if c.voci is parole.MOTIVI else "Altro")
    return str(v)


async def leggi(
    conn: AsyncConnection,
    t: uuid.UUID,
    s: uuid.UUID,
    quale: Insieme,
    colonne: list[str],
    valori: dict[str, Any],
    puo: Callable[[str], bool],
    fuso: ZoneInfo,
    massimo: int,
) -> list[list[Cella]]:
    """Le righe, al piu `massimo` + 1: una di troppo dice che non ci stanno tutte. `valori`: filtri, periodo e ora."""
    d = REGISTRO[quale]
    scelte = [d.colonne[k] for k in colonne]
    rami = []
    for n, ramo in enumerate(d.rami):
        # con piu rami ogni colonna ha lo stesso tipo in tutti
        cast = "CAST({} AS text)" if len(d.rami) > 1 else "{}"
        lette = ", ".join(
            f"{c.sql[n] if c.tipo != 'testo' else cast.format(c.sql[n])} AS c{i}"
            for i, c in enumerate(scelte)
        )
        rami.append(ramo.replace("{colonne}", lette))
    righe = (
        await conn.execute(
            text(f"{' UNION ALL '.join(rami)} ORDER BY {d.ordine} LIMIT :lim"),
            {
                **valori,
                "t": t,
                "s": s,
                "lim": massimo + 1,
                "canale": puo(messaggi.CH_CANALE),
                "annunci": puo(annunci.CH_LEGGI),
                "richieste": puo(storico.CH_RICHIESTE),
            },
        )
    ).all()
    if quale == "storico":
        return await _righe_storico(conn, t, s, righe, colonne, puo, fuso)
    return [[_cella(c, r[i], fuso) for i, c in enumerate(scelte)] for r in righe]


async def _righe_storico(
    conn: AsyncConnection, t: uuid.UUID, s: uuid.UUID, righe: Any, colonne: list[str], puo: Callable[[str], bool], fuso: ZoneInfo
) -> list[list[Cella]]:  # fmt: skip
    nomi = await storico.nomi(conn, t, righe, [s] if puo(CH_PAZIENTE) else [])

    def cella(chiave: str, r: Any) -> Cella:
        if chiave == "evento":
            return parole.evento(r.event_type, r.aggregate_type)
        if chiave == "soggetto":
            return nomi.get(str(r.aggregate_id), NON_VISIBILE)
        if chiave == "autore":
            return nomi.get(str(r.actor_account_id), NON_VISIBILE)
        valore: datetime | str | None = r.quando if chiave == "quando" else r.reason_code
        return _cella(_STORICO.colonne[chiave], valore, fuso)

    return [[cella(k, r) for k in colonne] for r in righe]
