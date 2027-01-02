# ruff: noqa: E501, S311 (righe lunghe; seme fisso, nessuna crittografia)
"""Dati SINTETICI in tre misure, con un manifesto (HCM-14 §4, TST-004…TST-006; W-ARC-019; DoR M11 §5; DEC-214).

Aziende, sedi, persone, mezzi, turni, pazienti inventati, visite passate con il loro esito e future confermate, giri con viaggi e
margini, messaggi, allegati gia letti, annunci, storico e tariffe. Stesso seme e stessi parametri: stesse righe, stessa impronta.

    python -m tests.misure_sintetiche manifesto piccola          # conteggi e impronta, senza database
    python -m tests.misure_sintetiche verifica piccola media     # il manifesto consegnato coincide col generato
    python -m tests.misure_sintetiche carica media --dsn DSN     # database vuoto, gia migrato, superutente

Il piano e un testimone: ogni giro rispetta turni, pause, qualifiche, posti, guida, viaggi e margini della matrice finta. Lo prova
`test_misure_sintetiche.py` con il controllo di fattibilita del programma. Non e un piano ottimo.

Le righe si scrivono in blocco (COPY) con i trigger sospesi, perche dalle rotte ci vorrebbero giorni: restano attivi vincoli di
colonna, unicita e sovrapposizioni; i riferimenti fra tabelle li ricontrolla `orfani` a fine caricamento. Mancano avvisi,
registro di sicurezza, lavori in coda, assenze, fermi dei mezzi e dotazioni.

Ogni sede ha la sua sequenza di sorteggi: si genera da sola, e piu sedi si caricano insieme."""

from __future__ import annotations

import argparse
import functools
import hashlib
import json
import random
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import psycopg

from hcm_backend.fattibilita import Margine
from hcm_backend.viaggi import Punto, distanza_km, minuti

VERSIONE = 1
SEME = 20270102
BASE = date(2030, 1, 7)  # lunedi: il giorno di `tests.auth_ambiente.T0`
FUSO = "Europe/Rome"
ROMA = ZoneInfo(FUSO)
MANIFESTI = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "misure"
MARGINE = Margine(True, 10, 5, 20)  # i valori iniziali dei parametri
CICLO = 182  # giorni di una ricorrenza, poi si rinnova (il massimo e un anno)
PDF = "application/pdf"


@dataclass(frozen=True)
class Misura:
    """Per azienda: `sedi`. Per sede: il resto. `visite` e `messaggi` al giorno (meta visite il sabato e la domenica)."""

    nome: str
    aziende: int
    sedi: int
    operatori: int
    veicoli: int
    visite: int
    giorni_prima: int
    giorni_dopo: int
    pazienti: int
    messaggi: int
    giorni_messaggi: int


MISURE = {
    m.nome: m
    for m in (
        Misura("piccola", 2, 2, 4, 3, 12, 30, 14, 40, 10, 60),
        Misura("media", 2, 3, 15, 6, 40, 365, 30, 150, 40, 730),
        Misura("grande", 2, 6, 30, 12, 60, 365, 30, 400, 100, 1095),
    )
}

COLONNE: dict[str, str] = {
    "tenant": "id code name",
    "site": "id tenant_id code name timezone coordinates coordinates_quality",
    "account": "id tenant_id username_normalized display_name role_code status operator_id",
    "account_site_scope": "id tenant_id account_id site_id granted_by",
    "device": "id tenant_id account_id app_instance_id platform created_at last_seen_at",
    "qualification": "id tenant_id code label",
    "service_catalog": "id tenant_id code name current_revision_id",
    "service_revision": "id tenant_id service_id revision_no duration_s actor_account_id",
    "service_role_requirement": "id tenant_id service_revision_id qualification_id count",
    "economic_rate_revision": "id tenant_id rate_kind qualification_id service_id unit value effective_from created_by",
    "operator": "id tenant_id code first_name last_name main_site_id driving_eligible",
    "operator_qualification": "id tenant_id operator_id qualification_id valid_from created_by",
    "vehicle": "id tenant_id site_id code plate_normalized",
    "patient": "id tenant_id first_name last_name phone created_by",
    "patient_address": "id tenant_id patient_id street civic city coordinates geocode_quality effective_from created_by",
    "patient_site_access": "id tenant_id patient_id site_id access_basis granted_by",
    "shift_revision": "id tenant_id site_id operator_id service_date revision_no source_kind created_by",
    "shift_segment": "id tenant_id shift_revision_id period kind",
    "planning_scope_revision": "id tenant_id site_id service_date",
    "service_request": "id tenant_id site_id patient_id priority intake_at state created_by",
    "request_line": "id tenant_id request_id line_no kind requested_date service_id service_revision_id authorized_duration_s window_start_min window_end_min window_mode",
    "recurrence_rule": "id tenant_id request_line_id current_revision_id",
    "recurrence_revision": "id tenant_id rule_id revision_no weekdays start_date end_date effective_from created_by",
    "occurrence": "id tenant_id site_id request_id request_line_id recurrence_revision_id occurrence_key intended_date window_start window_end planning_state",
    "occurrence_role_slot": "id tenant_id occurrence_id slot_no qualification_id origin",
    "occurrence_cancellation": "id tenant_id site_id occurrence_id scope reason_code cancelled_by cancelled_at",
    "schedule_revision": "id tenant_id site_id revision_no cause approved_by approved_at",
    "route_block": "id tenant_id site_id schedule_revision_id vehicle_id planned_departure planned_return start_anchor_kind end_anchor_kind anchor_coordinates",
    "route_block_member": "id tenant_id site_id route_block_id operator_id member_role",
    "route_stop": "id tenant_id site_id route_block_id stop_order kind visit_schedule_revision_id planned_arrival planned_start planned_departure",
    "route_leg": "id tenant_id site_id route_block_id from_stop_id to_stop_id planned_departure planned_arrival planned_distance_m nominal_travel_s buffer_s travel_source",
    "operator_commitment": "id tenant_id site_id operator_id occupied_range route_block_id created_by source_schedule_revision_id",
    "vehicle_commitment": "id tenant_id site_id vehicle_id occupied_range route_block_id created_by source_schedule_revision_id",
    "visit": "id tenant_id site_id occurrence_id confirmed_at current_agreement_id current_schedule_revision_id",
    "visit_address_snapshot": "id tenant_id site_id source_address_id street civic city coordinates geocode_quality captured_at",
    "appointment_change_verification": "id tenant_id site_id visit_id channel outcome declared_at patient_contact_verified_by",
    "visit_agreement_revision": "id tenant_id site_id visit_id revision_no agreed_start duration_s service_revision_id address_snapshot_id patient_verification_id confirmed_by confirmed_at",
    "visit_schedule_revision": "id tenant_id site_id visit_id schedule_revision_id agreement_revision_id feasibility_at_commit",
    "visit_role_assignment": "id tenant_id site_id visit_id visit_schedule_revision_id occurrence_id occurrence_role_slot_id operator_id route_block_id",
    "visit_feasibility_current": "id tenant_id site_id visit_id evaluated_schedule_revision_id evaluation_state source_kind evaluated_at",
    "visit_execution": "id tenant_id site_id visit_id state arrived_at started_at ended_at closed_at reason_code last_event_id",
    "visit_execution_event": "id tenant_id site_id visit_id visit_schedule_revision_id actor_account_id operator_id event_type occurred_at received_at client_event_id reason_code",
    "operational_history_event": "id tenant_id site_id occurred_at aggregate_type aggregate_id event_type before_after_minimal actor_account_id correlation_id",
    "conversation": "id tenant_id site_id kind operator_id office_account_id last_sequence last_message_at",
    "chat_message": "id tenant_id site_id conversation_id sequence author_account_id author_side body client_message_id device_id written_at sent_at urgent attachment_count",
    "chat_urgent_case": "id tenant_id site_id conversation_id message_id state assigned_account_id opened_at claimed_at resolved_at outcome changed_at",
    "conversation_read_cursor": "tenant_id conversation_id account_id last_seen_sequence",
    "announcement": "id tenant_id site_id author_account_id client_announcement_id title body published_at expires_at",
    "tec_allegato": "id tenant_id stato tipo_mime dimensione sha256",
    "tec_indice_allegato": "tenant_id allegato_id testo esito",
    "communication_file": "id tenant_id site_id author_account_id client_file_id original_name media_type size_bytes created_at",
    "communication_attachment": "tenant_id file_id message_id position",
}  # fmt: skip

Righe = dict[str, list[str]]
# nome, secondi, qualifiche dei posti (1 = base, 2 = specializzata), peso, ricavo
PRESTAZIONI = (("Igiene personale", 1800, (1,), 0.65, "24.5"), ("Medicazione semplice", 2700, (2,), 0.25, "38"), ("Mobilizzazione in due", 2700, (1, 1), 0.10, "46"))  # fmt: skip
NOMI = ("Ada", "Bruno", "Carla", "Dino", "Elsa", "Furio", "Gina", "Ivo", "Lia", "Mara", "Nino", "Olga", "Pio", "Rita", "Sara", "Tino", "Ugo", "Vera", "Zeno", "Alba")  # fmt: skip
SILLABE = ("ba", "ce", "di", "fo", "gu", "la", "me", "ni", "po", "ru", "sa", "te", "vi", "zo", "ca", "ne")
COMUNI = (
    "ciao buongiorno grazie visita domani oggi sede turno mezzo auto chiavi ritardo arrivo partenza giro paziente porta citofono "
    "parcheggio strada traffico telefono cambio orario mattina pomeriggio collega materiale guanti scorta furgone benzina modulo "
    "foglio firma ufficio risposta conferma dopo prima anche ancora manca serve pronto finito rientro pausa settimana lunedi "
    "venerdi piano scala ascensore cortile via numero nuovo vecchio sposto passo lascio ritiro consegno aspetto chiamo"
).split()


@functools.cache
def vocabolario() -> tuple[tuple[str, ...], tuple[float, ...]]:
    """Parole comuni e una coda di parole rare inventate: la n-esima compare circa 1/n volte la prima."""
    rare = [a + b + c for a in SILLABE for b in SILLABE for c in SILLABE]
    parole = (*COMUNI, *rare)
    somma, pesi = 0.0, []
    for n in range(len(parole)):
        somma += 1 / (n + 2)
        pesi.append(somma)
    return parole, tuple(pesi)


def testo(rnd: random.Random, quante: int) -> str:
    parole, pesi = vocabolario()
    return " ".join(rnd.choices(parole, cum_weights=pesi, k=quante))


def _v(x: Any) -> str:
    return "\\N" if x is None else x if isinstance(x, str) else str(x)


class Blocco:
    """Righe pronte per COPY, tabella per tabella."""

    def __init__(self) -> None:
        self.righe: Righe = defaultdict(list)

    def __call__(self, tabella: str, *valori: Any) -> None:
        self.righe[tabella].append("\t".join(map(_v, valori)) + "\n")


class Giorno:
    """Istanti di un giorno locale, in minuti dalla mezzanotte; le ore di lavoro vengono dopo il cambio dell'ora."""

    def __init__(self, g: date) -> None:
        self.data, self.iso = g, g.isoformat()
        self.zero = datetime(g.year, g.month, g.day, 8, tzinfo=ROMA).astimezone(UTC) - timedelta(hours=8)

    def istante(self, m: float) -> datetime:
        return self.zero + timedelta(minutes=m)

    def __call__(self, m: float) -> str:
        return self.istante(m).isoformat()

    def intervallo(self, da: float, a: float) -> str:
        return f'["{self(da)}","{self(a)}")'


@dataclass(frozen=True)
class Chiavi:
    """Identificativi ricavati dal seme e dal percorso logico: non cambiano da una macchina all'altra."""

    seme: int
    misura: str
    azienda: int

    def __call__(self, *percorso: Any) -> str:
        testo_ = f"{self.seme}:{self.misura}:{self.azienda}:{':'.join(map(str, percorso))}"
        h = hashlib.blake2b(testo_.encode(), digest_size=16).hexdigest()
        return f"{h[:8]}-{h[8:12]}-4{h[13:16]}-a{h[17:20]}-{h[20:]}"

    @property
    def t(self) -> str:
        return self("azienda")

    def sorteggi(self, *percorso: Any) -> random.Random:
        return random.Random(f"{self.seme}:{self.misura}:{self.azienda}:{':'.join(map(str, percorso))}")


def codice_azienda(m: Misura, a: int) -> str:
    return f"{m.nome}-{a}"


def punto_sede(s: int) -> Punto:
    return Punto(round(12 + 0.4 * (s % 3), 4), round(42 + 0.3 * (s // 3), 4))


def _posizione(p: Punto) -> str:
    return f"({p.x},{p.y})"


def azienda(m: Misura, a: int, seme: int = SEME) -> Iterator[Righe]:
    """L'azienda, le sedi, la Direzione, il catalogo e le tariffe."""
    k, b = Chiavi(seme, m.nome, a), Blocco()
    t, d = k.t, k("direzione")
    b("tenant", t, codice_azienda(m, a), f"Azienda sintetica {m.nome} {a}")
    b("account", d, t, "direzione", "Direzione sintetica", "direzione", "attivo", None)
    for s in range(m.sedi):
        b("site", k("sede", s), t, f"S{s}", f"Sede {s}", FUSO, _posizione(punto_sede(s)), "manuale")
        b("account_site_scope", k("ambito", "d", s), t, d, k("sede", s), d)
    dal = (BASE - timedelta(days=m.giorni_prima + 30)).isoformat()
    for q, (nome, costo) in enumerate((("Base", "18"), ("Specializzata", "26.5")), 1):
        b("qualification", k("qualifica", q), t, f"Q{q}", nome)
        b("economic_rate_revision", k("costo", q), t, "orario_qualifica", k("qualifica", q), None, "ora", costo, dal, d)  # fmt: skip
    b("economic_rate_revision", k("chilometro"), t, "chilometro", None, None, "km", "0.42", dal, d)
    for n, (nome, durata, posti, _, ricavo) in enumerate(PRESTAZIONI):
        sv, rev = k("prestazione", n), k("prestazione", n, "revisione")
        b("service_catalog", sv, t, f"P{n}", nome, rev)
        b("service_revision", rev, t, sv, 1, durata, d)
        for q, quanti in Counter(posti).items():
            b("service_role_requirement", k("posto", n, q), t, rev, k("qualifica", q), quanti)
        b(
            "economic_rate_revision",
            k("ricavo", n),
            t,
            "ricavo_prestazione",
            None,
            sv,
            "visita",
            ricavo,
            dal,
            d,
        )
    yield b.righe


@dataclass(frozen=True)
class Richiesta:
    """Una prestazione da fare in una mezza giornata; `serie` = ricorrenza, altrimenti singola."""

    id: str
    riga: str
    revisione: str | None
    paziente: int
    prestazione: int
    mattina: bool
    urgente: bool
    ricevuta: str


STATO_RICHIESTA = {"confermata": "pianificata", "da_pianificare": "da_pianificare", "annullata": "annullata"}
MEZZE = {True: (480, 780), False: (840, 1080)}  # il turno: 8-13, pausa, 14-18
FINESTRE = {True: (480, 750), False: (840, 1050)}  # inizio del servizio


class Sede:
    """Una sede con la sua storia. Genera un blocco di righe per l'anagrafica, uno per ogni mese e uno per i messaggi."""

    def __init__(self, m: Misura, a: int, s: int, seme: int = SEME) -> None:
        self.m, self.k, self.s = m, Chiavi(seme, m.nome, a), s
        k = self.k
        self.t, self.d, self.id, self.punto = k.t, k("direzione"), k("sede", s), punto_sede(s)
        self.ufficio = [k("ufficio", s, n) for n in range(2)]
        self.operatori = [k("operatore", s, n) for n in range(m.operatori)]
        self.account = [k("account", s, n) for n in range(m.operatori)]
        self.telefoni = [k("telefono", s, n) for n in range(m.operatori)]
        self.veicoli = [k("veicolo", s, n) for n in range(m.veicoli)]
        self.qualifiche = [{1, 2} if n % 3 == 0 else {1} for n in range(m.operatori)]
        rnd = k.sorteggi("case", s)
        self.case = [
            Punto(round(self.punto.x + rnd.gauss(0, 0.035), 4), round(self.punto.y + rnd.gauss(0, 0.027), 4))
            for _ in range(m.pazienti)
        ]
        self.revisioni = 0

    def anagrafica(self) -> Iterator[Righe]:
        b, k, t, m, d, s = Blocco(), self.k, self.t, self.m, self.d, self.s
        prima = (BASE - timedelta(days=m.giorni_prima + 30)).isoformat()
        nascita = Giorno(BASE - timedelta(days=m.giorni_messaggi + 30))(600)
        for n, u in enumerate(self.ufficio):
            b("account", u, t, f"ufficio-{s}-{n}", f"Ufficio {s} {n}", "amministrativo", "attivo", None)
            b("account_site_scope", k("ambito", u), t, u, self.id, d)
        for n, o in enumerate(self.operatori):
            nome = NOMI[n % len(NOMI)]
            b("operator", o, t, f"O{s}-{n:03d}", nome, f"Operatore{n:03d}", self.id, True)
            b("account", self.account[n], t, f"operatore-{s}-{n}", f"{nome} Operatore{n:03d}", "operatore", "attivo", o)  # fmt: skip
            b("account_site_scope", k("ambito", o), t, self.account[n], self.id, d)
            b("device", self.telefoni[n], t, self.account[n], k("app", s, n), "android", nascita, nascita)
            for q in sorted(self.qualifiche[n]):
                b("operator_qualification", k("titolo", s, n, q), t, o, k("qualifica", q), prima, d)
        for n, v in enumerate(self.veicoli):
            b("vehicle", v, t, self.id, f"M{s}-{n:02d}", f"ZZ{s:02d}{n:02d}X")
        for n, casa in enumerate(self.case):
            p = k("paziente", s, n)
            b("patient", p, t, NOMI[n * 7 % len(NOMI)], f"Paziente{n:04d}", f"000 {n:07d}", d)
            b("patient_address", k("casa", s, n), t, p, "Via Inventata", n + 1, "Citta Finta", _posizione(casa), "alta", f"{prima}T00:00:00+00:00", d)  # fmt: skip
            b("patient_site_access", k("accesso", s, n), t, p, self.id, "creazione", d)
        yield b.righe

    # --- Visite -------------------------------------------------------------------------------------------------------

    def _richiesta(
        self, b: Blocco, rnd: random.Random, nome: tuple[Any, ...], dal: date, giorno: date | None
    ) -> Richiesta:
        """`giorno`: singola di quel giorno; altrimenti ogni settimana da `dal` per un ciclo."""
        k, t = self.k, self.t
        n = rnd.choices(range(len(PRESTAZIONI)), weights=[x[3] for x in PRESTAZIONI])[0]
        r = Richiesta(
            k("richiesta", self.s, *nome),
            k("riga", self.s, *nome),
            None if giorno else k("serie", self.s, *nome, "revisione"),
            rnd.randrange(self.m.pazienti),
            n,
            rnd.random() < 0.55,
            giorno is not None and rnd.random() < 0.1,
            Giorno(dal - timedelta(days=rnd.randint(2, 9)))(rnd.randint(540, 1000)),
        )
        if giorno is None:
            self._domanda(b, r, None, "pianificata")
            regola = k("serie", self.s, *nome)
            b("recurrence_rule", regola, t, r.riga, r.revisione)
            fine = min(dal + timedelta(days=CICLO - 1), BASE + timedelta(days=self.m.giorni_dopo))
            b(
                "recurrence_revision",
                r.revisione,
                t,
                regola,
                1,
                f"{{{dal.isoweekday()}}}",
                dal,
                fine,
                r.ricevuta,
                self.d,
            )
        return r

    def _domanda(self, b: Blocco, r: Richiesta, giorno: str | None, stato: str) -> None:
        k, t, n = self.k, self.t, r.prestazione
        b("service_request", r.id, t, self.id, k("paziente", self.s, r.paziente), "urgente" if r.urgente else "ordinaria", r.ricevuta, stato, self.d)  # fmt: skip
        b("request_line", r.riga, t, r.id, 1, "singola" if giorno else "ricorrente", giorno, k("prestazione", n), k("prestazione", n, "revisione"), PRESTAZIONI[n][1], *FINESTRE[r.mattina], "inizio")  # fmt: skip

    def visite(self) -> Iterator[Righe]:
        m, rnd = self.m, self.k.sorteggi("visite", self.s)
        inizio = BASE - timedelta(days=m.giorni_prima)
        serie: dict[int, list[Richiesta]] = {}
        b = Blocco()
        for i in range(m.giorni_prima + m.giorni_dopo + 1):
            g = Giorno(inizio + timedelta(days=i))
            feriale = g.data.isoweekday() < 6
            quante = m.visite if feriale else m.visite // 2
            fisse = quante * 7 // 10
            if i % CICLO < 7:  # le ricorrenze cominciano, o si rinnovano
                serie[g.data.isoweekday()] = [self._richiesta(b, rnd, (i, n), g.data, None) for n in range(fisse)]  # fmt: skip
            singole = [self._richiesta(b, rnd, (i, n), g.data, g.data) for n in range(fisse, quante)]
            self._giornata(b, rnd, i, g, [*serie[g.data.isoweekday()], *singole])
            if i % 30 == 29:
                yield b.righe
                b = Blocco()
        yield b.righe

    def _giornata(self, b: Blocco, rnd: random.Random, i: int, g: Giorno, da_fare: list[Richiesta]) -> None:
        m, k, t, s = self.m, self.k, self.t, self.s
        riposi = (0, 1) if m.operatori >= 10 else (0,)
        presenti = [n for n in range(m.operatori) if (n + i) % 7 not in riposi]
        for n in presenti:
            turno = k("turno", s, i, n)
            b("shift_revision", turno, t, self.id, self.operatori[n], g.iso, 1, "manuale", self.d)
            for x, (da, a, tipo) in enumerate(((480, 780, "lavoro"), (780, 840, "pausa"), (840, 1080, "lavoro"))):  # fmt: skip
                b("shift_segment", k("turno", s, i, n, x), t, turno, g.intervallo(da, a), tipo)
        b("planning_scope_revision", k("ambito", s, i), t, self.id, g.iso)
        for mattina in (True, False):
            squadre = self._squadre(presenti, sum(len(PRESTAZIONI[r.prestazione][2]) > 1 for r in da_fare if r.mattina == mattina))  # fmt: skip
            percorsi: list[list[tuple[Richiesta, tuple[int, ...]]]] = [[] for _ in squadre]
            avanzi = []
            for r in da_fare:
                if r.mattina != mattina:
                    continue
                if rnd.random() < 0.03:
                    self._annullata(b, i, g, r)
                    continue
                scelte = [
                    (len(percorsi[x]), x, chi) for x, sq in enumerate(squadre) if (chi := self._chi(sq, r))
                ]
                if not scelte:
                    avanzi.append(r)
                    continue
                _, x, chi = min(scelte)
                percorsi[x].append((r, chi))
            for x, tappe in enumerate(percorsi):
                avanzi += self._giro(b, rnd, i, g, mattina, x, squadre[x], tappe)
            for r in avanzi:
                # nel passato non resta niente in attesa: chi non ha trovato posto non lascia tracce
                if g.data > BASE:
                    self._occorrenza(b, i, g, r, "da_pianificare")

    def _squadre(self, presenti: list[int], in_due: int) -> list[list[int]]:
        """Un mezzo per squadra. Chi esce in due fa solo prestazioni da due: nessuno accompagna senza servire (HCM-06 §6.2)."""
        alla_guida, altri = presenti[: self.m.veicoli], presenti[self.m.veicoli :]
        alla_guida.sort(key=lambda n: (len(self.qualifiche[n]), n))  # chi e specializzato esce da solo
        coppie = min(-(-in_due // 3), len(altri), len(alla_guida))
        return [[n, altri[x]] if x < coppie else [n] for x, n in enumerate(alla_guida)]

    def _chi(self, squadra: list[int], r: Richiesta) -> tuple[int, ...] | None:
        """Chi della squadra copre i posti della prestazione, uno per posto; nessuno deve avanzare."""
        if len(squadra) != len(PRESTAZIONI[r.prestazione][2]):
            return None
        liberi, scelti = list(squadra), []
        for q in PRESTAZIONI[r.prestazione][2]:
            n = next((x for x in liberi if q in self.qualifiche[x]), None)
            if n is None:
                return None
            liberi.remove(n)
            scelti.append(n)
        return tuple(scelti)

    def _occorrenza(self, b: Blocco, i: int, g: Giorno, r: Richiesta, stato: str) -> str:
        k, t = self.k, self.t
        occ = k("occorrenza", r.riga, i)
        if r.revisione is None:
            self._domanda(b, r, g.iso, STATO_RICHIESTA[stato])
        da, a = FINESTRE[r.mattina]
        chiave = f"{'r1' if r.revisione else 's'}:{g.iso}"
        b("occurrence", occ, t, self.id, r.id, r.riga, r.revisione, chiave, g.iso, g(da), g(a), stato)
        for n, q in enumerate(PRESTAZIONI[r.prestazione][2], 1):
            b("occurrence_role_slot", k(occ, "posto", n), t, occ, n, k("qualifica", q), "catalogo")
        return occ

    def _annullata(self, b: Blocco, i: int, g: Giorno, r: Richiesta) -> None:
        occ = self._occorrenza(b, i, g, r, "annullata")
        quando = Giorno(g.data - timedelta(days=1))(660)
        b("occurrence_cancellation", self.k(occ, "annullata"), self.t, self.id, occ, "singola", "richiesta_paziente", self.d, quando)  # fmt: skip

    def _giro(
        self,
        b: Blocco,
        rnd: random.Random,
        i: int,
        g: Giorno,
        mattina: bool,
        x: int,
        squadra: list[int],
        tappe: Sequence[tuple[Richiesta, tuple[int, ...]]],
    ) -> list[Richiesta]:
        """Il giro di una squadra in mezza giornata. Restituisce le prestazioni che non ci stanno."""
        k, t, sede = self.k, self.t, self.id
        apre, chiude = MEZZE[mattina]
        ultimo = FINESTRE[mattina][1]
        dove, ora, parte = self.punto, apre + 15 * rnd.randint(0, 1), apre
        fermate: list[tuple[Richiesta, tuple[int, ...], int, int, int, tuple[int, int]]] = []
        fuori = []

        def viaggio(da: Punto, a: Punto, quando: int) -> tuple[int, int]:
            # il valore piu alto fra l'ora in cui si parte e quella dopo: l'arrivo puo cadere nella fascia di punta
            v = max(minuti(da, a, g.istante(quando), FUSO), minuti(da, a, g.istante(quando + 60), FUSO))
            return v, MARGINE.minuti(v)

        for r, chi in tappe:
            casa = self.case[r.paziente]
            andata = viaggio(dove, casa, ora)
            arrivo = ora + sum(andata)
            comincia = -(-arrivo // 15) * 15
            finisce = comincia + PRESTAZIONI[r.prestazione][1] // 60
            if comincia > ultimo or finisce + sum(viaggio(casa, self.punto, finisce)) > chiude:
                fuori.append(r)
                continue
            if not fermate:  # dalla sede si esce per arrivare puntuali, senza attese
                arrivo, parte = comincia, comincia - sum(andata)
            fermate.append((r, chi, arrivo, comincia, finisce, andata))
            dove, ora = casa, finisce
        if not fermate:
            return fuori
        ritorno = viaggio(dove, self.punto, ora)
        rientro = ora + sum(ritorno)
        giro, rev = k("giro", self.s, i, mattina, x), k("revisione", self.s, i, mattina, x)
        self.revisioni += 1
        approvato = Giorno(g.data - timedelta(days=2))(600)
        u, v = self.ufficio[self.revisioni % 2], self.veicoli[x]
        b("schedule_revision", rev, t, sede, self.revisioni, "conferma", u, approvato)
        b("route_block", giro, t, sede, rev, v, g(parte), g(rientro), "sede", "sede", _posizione(self.punto))
        for n, chi_ in enumerate(squadra):
            o = self.operatori[chi_]
            b(
                "route_block_member",
                k(giro, "membro", n),
                t,
                sede,
                giro,
                o,
                "passeggero" if n else "conducente",
            )
            b(
                "operator_commitment",
                k(giro, "impegno", n),
                t,
                sede,
                o,
                g.intervallo(parte, rientro),
                giro,
                u,
                rev,
            )
        b("vehicle_commitment", k(giro, "mezzo"), t, sede, v, g.intervallo(parte, rientro), giro, u, rev)
        b("route_stop", k(giro, 1), t, sede, giro, 1, "sede", None, g(parte), None, None)
        dove, ora = self.punto, parte
        vero = float(parte)  # quando la squadra riparte davvero
        for n, (r, chi, arrivo, comincia, finisce, andata) in enumerate(fermate, 2):
            occ = self._occorrenza(b, i, g, r, "confermata")
            casa = self.case[r.paziente]
            vsr = self._visita(b, i, g, r, occ, chi, comincia, finisce, rev, giro, u, approvato)
            b("route_stop", k(giro, n), t, sede, giro, n, "visita", vsr, g(arrivo), g(comincia), g(finisce))
            self._tratta(b, g, giro, n, ora, arrivo, distanza_km(dove, casa), andata)
            if g.data < BASE:
                vero = self._esito(b, rnd, g, occ, vsr, chi[0], comincia, finisce, vero + andata[0])
            dove, ora = casa, finisce
        n = len(fermate) + 2
        b("route_stop", k(giro, n), t, sede, giro, n, "sede", None, g(rientro), None, None)
        self._tratta(b, g, giro, n, ora, rientro, distanza_km(dove, self.punto), ritorno)
        return fuori

    def _tratta(self, b: Blocco, g: Giorno, giro: str, n: int, da: int, a: int, km: float, tempi: tuple[int, int]) -> None:  # fmt: skip
        k = self.k
        b("route_leg", k(giro, "tratta", n), self.t, self.id, giro, k(giro, n - 1), k(giro, n), g(da), g(a), round(km * 1000), tempi[0] * 60, tempi[1] * 60, "matrice_finta")  # fmt: skip

    def _visita(
        self, b: Blocco, i: int, g: Giorno, r: Richiesta, occ: str, chi: tuple[int, ...], comincia: int, finisce: int,
        rev: str, giro: str, u: str, approvato: str,
    ) -> str:  # fmt: skip
        k, t, sede = self.k, self.t, self.id
        v, accordo, vsr, foto, sentito = (k(occ, x) for x in ("visita", "accordo", "programma", "indirizzo", "verifica"))  # fmt: skip
        b("visit", v, t, sede, occ, approvato, accordo, vsr)
        b("visit_address_snapshot", foto, t, sede, k("casa", self.s, r.paziente), "Via Inventata", r.paziente + 1, "Citta Finta", _posizione(self.case[r.paziente]), "alta", approvato)  # fmt: skip
        b("appointment_change_verification", sentito, t, sede, v, "telefono", "accettato", approvato, u)
        b("visit_agreement_revision", accordo, t, sede, v, 1, g(comincia), (finisce - comincia) * 60, k("prestazione", r.prestazione, "revisione"), foto, sentito, u, approvato)  # fmt: skip
        b("visit_schedule_revision", vsr, t, sede, v, rev, accordo, "fattibile")
        for n, x in enumerate(chi, 1):
            b("visit_role_assignment", k(occ, "assegnato", n), t, sede, v, vsr, occ, k(occ, "posto", n), self.operatori[x], giro)  # fmt: skip
        b(
            "visit_feasibility_current",
            k(occ, "fattibile"),
            t,
            sede,
            v,
            vsr,
            "fattibile",
            "conferma",
            approvato,
        )
        self._storico(b, v, "visita.confermata", "confermata", approvato, u)
        return vsr

    def _storico(self, b: Blocco, v: str, evento: str, stato: str, quando: str, chi: str) -> None:
        k = self.k
        b("operational_history_event", k(v, evento), self.t, self.id, quando, "visita", v, evento, f'{{"after": {{"state": "{stato}"}}}}', chi, k(v, evento, "richiesta"))  # fmt: skip

    def _esito(
        self, b: Blocco, rnd: random.Random, g: Giorno, occ: str, vsr: str, chi: int, comincia: int, finisce: int, arriva: float
    ) -> float:  # fmt: skip
        """Com'e andata: orari veri in ordine, mai due visite insieme. Restituisce quando la squadra riparte."""
        k, t, v = self.k, self.t, self.k(occ, "visita")
        caso = rnd.random()
        stato = "completata" if caso < 0.94 else "non_eseguita" if caso < 0.98 else "interrotta"
        arrivo = round(max(arriva, comincia - rnd.randint(0, 6)), 2)
        inizio = round(max(arrivo + 1, comincia + rnd.gauss(2, 5)), 2)
        durata = (finisce - comincia) * (rnd.uniform(0.85, 1.25) if stato == "completata" else rnd.uniform(0.2, 0.7))  # fmt: skip
        fine = round(inizio + durata, 2) if stato != "non_eseguita" else round(arrivo + 10, 2)
        motivo = {"non_eseguita": "paziente_assente", "interrotta": "paziente"}.get(stato)
        eventi = [("arrivo", arrivo), ("non_eseguita", fine)] if stato == "non_eseguita" else [("arrivo", arrivo), ("inizio", inizio), ("fine" if stato == "completata" else "interruzione", fine)]  # fmt: skip
        for tipo, quando in eventi:
            b("visit_execution_event", k(occ, tipo), t, self.id, v, vsr, self.account[chi], self.operatori[chi], tipo, g(quando), g(quando + 0.1), k(occ, tipo, "telefono"), motivo if tipo in ("non_eseguita", "interruzione") else None)  # fmt: skip
        eseguita = stato != "non_eseguita"
        b("visit_execution", k(occ, "esecuzione"), t, self.id, v, stato, g(arrivo), g(inizio) if eseguita else None, g(fine) if eseguita else None, g(fine), motivo, k(occ, eventi[-1][0]))  # fmt: skip
        self._storico(b, v, f"visita.{stato}", stato, g(fine), self.account[chi])
        return fine

    # --- Messaggi -----------------------------------------------------------------------------------------------------

    def messaggi(self) -> Iterator[Righe]:
        """Ogni operatore ha il canale della sede; uno su tre parla anche da solo con una persona dell'ufficio."""
        m, k, t, sede, s = self.m, self.k, self.t, self.id, self.s
        rnd, b = k.sorteggi("messaggi", s), Blocco()
        canali: list[tuple[str, int, str | None]] = [(k("canale", s, n), n, None) for n in range(m.operatori)]
        canali += [(k("individuale", s, n), n, self.ufficio[n % 2]) for n in range(0, m.operatori, 3)]
        ultimo: dict[str, tuple[int, str]] = {}
        x = 0
        for i in range(m.giorni_messaggi):
            g = Giorno(BASE - timedelta(days=m.giorni_messaggi - i))
            for quando in sorted(rnd.uniform(420, 1200) for _ in range(m.messaggi)):
                x += 1
                c, n, persona = canali[rnd.randrange(len(canali))]
                dal_telefono = rnd.random() < 0.6
                urgente = dal_telefono and persona is None and rnd.random() < 0.01
                file = rnd.random() < 0.02
                autore = self.account[n] if dal_telefono else persona or self.ufficio[x % 2]
                seq, id_ = ultimo.get(c, (0, ""))[0] + 1, k("messaggio", s, x)
                ora = g(quando)
                ultimo[c] = seq, ora
                b("chat_message", id_, t, sede, c, seq, autore, "operatore" if dal_telefono else "ufficio", testo(rnd, rnd.randint(4, 24)), k("invio", s, x), self.telefoni[n] if dal_telefono else None, ora, ora, urgente, int(file))  # fmt: skip
                if urgente:
                    aperta = i >= m.giorni_messaggi - 2
                    presa, chiusa = (None, None) if aperta else (g(quando + 4), g(quando + 30))
                    b("chat_urgent_case", k(id_, "urgenza"), t, sede, c, id_, "in_attesa" if aperta else "risolta", None if aperta else self.ufficio[0], ora, presa, chiusa, None if aperta else "Risolta per telefono", chiusa or ora)  # fmt: skip
                if file:
                    f = k(id_, "file")
                    b(
                        "tec_allegato",
                        f,
                        t,
                        "pulito",
                        PDF,
                        20_000 + x % 9_000,
                        hashlib.sha256(f.encode()).hexdigest(),
                    )
                    b("tec_indice_allegato", t, f, testo(rnd, 200), "completo")
                    b("communication_file", f, t, sede, autore, k(id_, "caricamento"), f"{testo(rnd, 2)} {x}.pdf", PDF, 20_000 + x % 9_000, ora)  # fmt: skip
                    b("communication_attachment", t, f, id_, 1)
            if i % 7 == 0:
                b("announcement", k("annuncio", s, i), t, sede, self.ufficio[0], k("annuncio", s, i, "invio"), f"Avviso {i // 7 + 1}", testo(rnd, 60), g(600), None)  # fmt: skip
            if i % 120 == 119:
                yield b.righe
                b = Blocco()
        for c, n, persona in canali:
            seq, ora_ = ultimo.get(c, (0, None))
            b("conversation", c, t, sede, "individuale" if persona else "sede", self.operatori[n], persona, seq, ora_)  # fmt: skip
            if seq > 5:  # gli ultimi cinque restano da leggere
                b("conversation_read_cursor", t, c, persona or self.ufficio[0], seq - 5)
        yield b.righe

    def tutto(self) -> Iterator[Righe]:
        yield from self.anagrafica()
        yield from self.visite()
        yield from self.messaggi()


# --- Conteggi e impronta ------------------------------------------------------------------------------------------------

Parte = tuple[str, int, int | None]  # misura, azienda, sede (None: cio che e dell'azienda)
Conto = tuple[Counter[str], str]


def parti(m: Misura) -> list[Parte]:
    return [(m.nome, a, s) for a in range(m.aziende) for s in (None, *range(m.sedi))]


def genera(parte: Parte, seme: int = SEME) -> Iterator[Righe]:
    nome, a, s = parte
    m = MISURE[nome]
    return azienda(m, a, seme) if s is None else Sede(m, a, s, seme).tutto()


def conta(parte: Parte, seme: int = SEME, scrivi: Callable[[Righe], None] | None = None) -> Conto:
    """Quante righe per tabella e l'impronta di una parte; `scrivi` le riceve mentre passano."""
    quante: Counter[str] = Counter()
    h = hashlib.sha256()
    for blocco in genera(parte, seme):
        for tabella, righe in blocco.items():
            quante[tabella] += len(righe)
            h.update(f"{tabella}\n".encode() + "".join(righe).encode())
        if scrivi:
            scrivi(blocco)
    return quante, h.hexdigest()


def manifesto(m: Misura, conti: Sequence[Conto], seme: int = SEME) -> dict[str, Any]:
    """TST-006. Le impronte delle parti, in ordine, fanno l'impronta del tutto."""
    righe = sum((c for c, _ in conti), Counter[str]())
    return {
        "id": f"hcm-{m.nome}-v{VERSIONE}-{seme}",
        "versione": VERSIONE,
        "seme": seme,
        "parametri": asdict(m),
        "giorno_base": BASE.isoformat(),
        "fuso": FUSO,
        "viaggi": "matrice finta di hcm_backend.viaggi (DEC-98), margine 10 %, da 5 a 20 minuti",
        "fattibilita": "nota: ogni visita confermata ha un giro che rispetta i vincoli",
        "righe": dict(sorted(righe.items())),
        "righe_in_tutto": righe.total(),
        "sha256": hashlib.sha256("".join(h for _, h in conti).encode()).hexdigest(),
        "dati_reali": False,
    }


def serializza(dati: dict[str, Any]) -> str:
    return json.dumps(dati, ensure_ascii=False, indent=2) + "\n"


# --- Caricamento --------------------------------------------------------------------------------------------------------


def _carica_parte(dsn: str, seme: int, parte: Parte) -> Conto:
    with psycopg.connect(dsn) as conn:
        conn.execute("SET LOCAL session_replication_role = replica")

        def scrivi(blocco: Righe) -> None:
            for tabella, righe in blocco.items():
                with conn.cursor().copy(
                    f"COPY {tabella} ({', '.join(COLONNE[tabella].split())}) FROM STDIN"
                ) as c:
                    c.write("".join(righe))

        return conta(parte, seme, scrivi)


def carica(dsn: str, m: Misura, seme: int = SEME, processi: int = 4) -> dict[str, Any]:
    """Scrive la misura in un database gia migrato e restituisce il suo manifesto. `dsn`: superutente, per sospendere i trigger."""
    with ProcessPoolExecutor(processi) as p:
        conti = list(p.map(functools.partial(_carica_parte, dsn, seme), parti(m)))
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute("VACUUM ANALYZE")
    return manifesto(m, conti, seme)


def orfani(dsn: str) -> list[tuple[str, int]]:
    """I riferimenti che non trovano la loro riga, per vincolo: con i trigger sospesi il database non li controlla."""
    trovati = []
    with psycopg.connect(dsn) as conn:
        vincoli = conn.execute(
            "SELECT c.conname, c.conrelid::regclass::text, c.confrelid::regclass::text, "
            "(SELECT array_agg(a.attname::text ORDER BY x.n) FROM unnest(c.conkey) WITH ORDINALITY x(k, n) JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = x.k), "
            "(SELECT array_agg(a.attname::text ORDER BY x.n) FROM unnest(c.confkey) WITH ORDINALITY x(k, n) JOIN pg_attribute a ON a.attrelid = c.confrelid AND a.attnum = x.k) "
            "FROM pg_constraint c WHERE c.contype = 'f' AND c.conrelid::regclass::text = ANY(%s) ORDER BY 2, 1",
            (list(COLONNE),),
        ).fetchall()
        for nome, da, a, qui, la in vincoli:
            pieni = " AND ".join(f"x.{c} IS NOT NULL" for c in qui)
            uguali = " AND ".join(f"y.{f} = x.{c}" for c, f in zip(qui, la, strict=True))
            riga = conn.execute(
                f"SELECT count(*) FROM {da} x WHERE {pieni} AND NOT EXISTS (SELECT 1 FROM {a} y WHERE {uguali})"  # noqa: S608
            ).fetchone()
            if riga and riga[0]:
                trovati.append((nome, int(riga[0])))
    return trovati


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("che", choices=("manifesto", "verifica", "carica"))
    p.add_argument("misure", nargs="+", choices=tuple(MISURE))
    p.add_argument("--dsn")
    p.add_argument("--processi", type=int, default=4)
    x = p.parse_args(argv)
    esito = 0
    for nome in x.misure:
        m, consegnato = MISURE[nome], MANIFESTI / f"{nome}.json"
        if x.che == "carica":
            if not x.dsn:
                p.error("serve --dsn")
            fatto = serializza(carica(x.dsn, m, processi=x.processi))
            if persi := orfani(x.dsn):
                print(f"{nome}: riferimenti senza riga: {persi}", file=sys.stderr)
                esito = 1
        else:
            with ProcessPoolExecutor(x.processi) as pool:
                fatto = serializza(manifesto(m, list(pool.map(conta, parti(m)))))
        if x.che == "manifesto":
            print(fatto, end="")
        elif not consegnato.is_file() or consegnato.read_text(encoding="utf-8") != fatto:
            print(f"{nome}: diverso da {consegnato}", file=sys.stderr)
            esito = 1
    return esito


if __name__ == "__main__":
    sys.exit(main())
