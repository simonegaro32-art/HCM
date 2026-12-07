"""Permessi per ruolo, eccezioni individuali e deleghe (W-SEC-001; REQ-SEC-001, CA-SEC-001-01).

HCM-04 SEC-POL-001 (tre ruoli D, A, O; nessun ruolo personalizzato ne delega temporanea automatica),
SEC-POL-002 (default nega), SEC-POL-003 (limiti non delegabili prevalgono), matrici 3.2-3.5 (PER-001...066).

Catalogo PROVVISORIO (TBD-22: "la composizione esatta dei permessi ordinari D rispetto ad A sara esplicitata
in HCM-07/08"): le chiavi sono un'invenzione di questo pacchetto, una per ciascuna riga PER tenant, con i
valori della matrice HCM-04 (lettura restrittiva, HCM-04 3.6). Il test `test_permessi_catalogo` confronta il
catalogo con la tabella di HCM-04: ogni PER-001...066 e mappato o dichiarato fuori tenant.

Valutazione (`consentito`, funzione pura, default nega): vero se e solo se l'attore (gia ricaricato dal
database a ogni richiesta: account attivo, revisione coincidente) ha la sede fra gli ambiti attivi E (il ruolo
ha il permesso di base OPPURE e un A con delega attiva del tipo giusto su quella sede) E nessun `deny` attivo
sulla chiave per quella sede o per tutte le sedi. Il `deny` prevale sempre. I valori `C` (con condizione) e
`P` (solo proprio) restano al codice di dominio che li usa.

Scelte del titolare (2026-12-03), isolate in costanti facili da cambiare:
- `ALLOW_AMMESSI` (DEC-32): chiavi ampliabili con un'eccezione `allow`. VUOTO: la Direzione puo solo togliere
  permessi (deny) e concedere le deleghe GDPR e configurazione per sede; ogni `allow` e rifiutato (403) e,
  se esistesse nel database, non avrebbe effetto.
- `CAMBIO_RUOLO_AMMESSO` (DEC-33): il ruolo di un account non cambia (trigger di 0007); chi cambia ruolo
  riceve un nuovo account e il vecchio si disattiva.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from types import MappingProxyType
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from hcm_backend.identita import AMMINISTRATIVO, DIREZIONE, OPERATORE, Attore, DelegaAttiva

# --- Scelte del titolare (DEC-32, DEC-33) ----------------------------------------------

ALLOW_AMMESSI: frozenset[str] = frozenset()  # DEC-32: nessuna chiave ampliabile con `allow`
CAMBIO_RUOLO_AMMESSO = False  # DEC-33: il ruolo non cambia (richiederebbe flusso e migrazione nuovi)
MAX_VOCI = 100  # voci per sostituzione (eccezioni o deleghe)

ALLOW = "allow"
DENY = "deny"
TIPI_DELEGA = ("gdpr", "configurazione")


class Valore(StrEnum):
    """Convenzioni di HCM-04 3.1."""

    S = "S"  # consentito nei limiti del ruolo e dello scope
    C = "C"  # con condizione operativa o giuridica (la verifica resta al codice di dominio)
    P = "P"  # solo per proprie assegnazioni o sessioni (idem)
    DIREZIONE_OPERATIVA = "A*"  # capacita ordinaria di A utilizzabile da D entro mandato e sedi proprie
    DELEGA = "Dg"  # solo dopo delega individuale prevista
    NESSUNO = "-"  # non attribuito


@dataclass(frozen=True)
class Permesso:
    chiave: str
    per: tuple[str, ...]  # righe della matrice HCM-04 coperte da questa chiave
    d: Valore
    a: Valore
    o: Valore

    def valore(self, ruolo: str) -> Valore:
        return {DIREZIONE: self.d, AMMINISTRATIVO: self.a, OPERATORE: self.o}.get(ruolo, Valore.NESSUNO)


_V = {v.value: v for v in Valore}


def _p(chiave: str, per: str, d: str, a: str, o: str) -> Permesso:
    return Permesso(chiave, tuple(f"PER-{n:03d}" for n in map(int, per.split(","))), _V[d], _V[a], _V[o])


_VOCI = (
    # 3.2 Gestione account e autorizzazioni
    _p("account.direzione.gestire", "4", "S", "-", "-"),
    _p("account.ordinari.gestire", "5,6,7", "S", "S", "-"),
    _p("account.reset_password.direzione", "8", "C", "-", "-"),
    _p("account.reset_password.ordinari", "9", "C", "C", "-"),
    _p("recupero.proprio", "10", "P", "P", "P"),
    _p("sessioni.proprie", "11", "P", "P", "P"),
    _p("sessioni.ordinari.gestire", "12", "S", "S", "-"),
    _p("sessioni.direzione.gestire", "13", "S", "-", "-"),
    _p("secondo_fattore.reset", "14", "C", "C", "-"),
    _p("permessi.eccezioni.gestire", "15", "S", "-", "-"),
    _p("deleghe.gdpr.gestire", "16", "S", "-", "-"),
    _p("deleghe.configurazione.gestire", "17", "S", "-", "-"),
    _p("dispositivo.wipe", "18", "C", "C", "-"),
    _p("sicurezza.politica.gestire", "19", "S", "-", "-"),
    _p("credenziali.proprie", "20", "P", "P", "P"),
    # 3.3 Operativita, risorse e pianificazione
    _p("operativo.paziente.anagrafica", "21", "A*", "S", "P"),
    _p("operativo.richieste.creare", "22", "A*", "S", "-"),
    _p("operativo.slot.consultare", "23", "A*", "S", "-"),
    _p("operativo.piano.confermare", "24", "A*", "C", "-"),
    _p("operativo.visita.annullare", "25", "A*", "C", "-"),
    _p("operativo.visita.note_esecuzione", "26", "A*", "C", "-"),
    _p("operativo.visita.rettificare", "27", "A*", "C", "-"),
    _p("operativo.calendario.consultare", "28", "A*", "S", "P"),
    _p("operativo.operatori.gestire", "29", "A*", "S", "-"),
    _p("operativo.turni.importare", "30", "A*", "S", "-"),
    _p("operativo.risorse.gestire", "31", "A*", "S", "-"),
    _p("operativo.mappa_mezzi.consultare", "32", "A*", "C", "-"),
    _p("operativo.agenda_visita.consultare", "33", "A*", "S", "P"),
    _p("operativo.esecuzione.confermare", "34", "-", "-", "P"),
    _p("operativo.checklist.compilare", "35", "-", "-", "P"),
    _p("operativo.domicilio.segnalare", "36", "-", "-", "P"),
    _p("operativo.domicilio.approvare", "37", "A*", "S", "-"),
    _p("operativo.richieste.trasferire", "38", "A*", "C", "-"),
    _p("operativo.ricerca.esportare", "39", "A*", "S", "-"),
    _p("operativo.viste.salvare", "40", "A*", "P", "-"),
    _p("operativo.notifiche.consultare", "41", "A*", "S", "P"),
    # 3.4 Comunicazioni
    _p("operativo.comunicazioni.canale_sede", "42", "A*", "S", "P"),
    _p("operativo.comunicazioni.chat_individuale", "43", "A*", "P", "P"),
    _p("operativo.comunicazioni.urgente_marcare", "44", "-", "-", "P"),
    _p("operativo.comunicazioni.urgenza_risolvere", "45", "A*", "S", "-"),
    _p("operativo.comunicazioni.archivio", "46", "A*", "S", "P"),
    _p("operativo.comunicazioni.annunci_pubblicare", "47", "A*", "S", "-"),
    _p("operativo.comunicazioni.annunci_leggere", "48", "A*", "S", "P"),
    _p("operativo.comunicazioni.annunci_visualizzazioni", "49", "A*", "S", "-"),
    _p("vietato.messaggi.modificare", "50", "-", "-", "-"),
    _p("operativo.comunicazioni.allegati", "51", "A*", "S", "P"),
    # 3.5 Configurazione, statistiche, privacy e audit
    _p("configurazione.azienda_sedi", "52", "S", "Dg", "-"),
    _p("configurazione.parametri", "53", "S", "Dg", "-"),
    _p("configurazione.cataloghi", "54", "S", "Dg", "-"),
    _p("configurazione.mapping_excel", "55", "S", "Dg", "-"),
    _p("configurazione.identita_azienda", "56", "S", "Dg", "-"),
    _p("statistiche.consultare", "57", "S", "-", "-"),
    _p("statistiche.costi.configurare", "58", "S", "-", "-"),
    _p("statistiche.esportare", "59", "S", "-", "-"),
    _p("audit_sicurezza.consultare", "60", "S", "-", "-"),
    _p("gdpr.ricerca_export", "61", "C", "Dg", "-"),
    _p("gdpr.rettifica_limitazione", "62", "C", "Dg", "-"),
    _p("gdpr.cancellazione", "63", "C", "Dg", "-"),
    _p("vietato.storico.alterare", "64", "-", "-", "-"),
    _p("vietato.ripristino.da_hub", "65", "-", "-", "-"),
    _p("vietato.retention.vincoli", "66", "-", "-", "-"),
    # Blocco legale di conservazione (W-HIS-003, DEC-49; SEC-POL-016): nessuna riga PER propria (precisa
    # PER-064/066), solo la Direzione, non delegabile, mai ampliabile ne deniabile (vedi NON_DELEGABILI).
    Permesso("conservazione.blocco_legale", (), Valore.S, Valore.NESSUNO, Valore.NESSUNO),
)
CATALOGO: MappingProxyType[str, Permesso] = MappingProxyType({v.chiave: v for v in _VOCI})
if len(CATALOGO) != len(_VOCI):  # invariante dell'import: ogni chiave compare una sola volta
    raise RuntimeError("chiavi duplicate nel catalogo dei permessi")

# PER di piattaforma: nessuna chiave tenant (HCM-04 3.2: GP separato, nessun diritto automatico sui dati).
FUORI_TENANT = frozenset({"PER-001", "PER-002", "PER-003"})
VIETATI = frozenset(c for c, v in CATALOGO.items() if c.startswith("vietato."))
# Mai delegabili (ne con `allow` ne con deleghe), per qualunque effetto: PER 4, 8, 13, 15, 16, 17, 19 e 57-60
# ("non delegabile") piu le operazioni vietate.
_NON_DELEGABILI_PER = frozenset(f"PER-{n:03d}" for n in (4, 8, 13, 15, 16, 17, 19, 57, 58, 59, 60))
CH_BLOCCO_LEGALE = "conservazione.blocco_legale"  # W-HIS-003, DEC-49: solo D, senza riga PER propria
NON_DELEGABILI = (
    frozenset(c for c, v in CATALOGO.items() if _NON_DELEGABILI_PER & set(v.per))
    | VIETATI
    | {CH_BLOCCO_LEGALE}
)
# Autoprotezione: ognuno recupera, gestisce le proprie sessioni e credenziali; nessun deny (PER-010/011/020).
AUTOPROTETTE = frozenset({"recupero.proprio", "sessioni.proprie", "credenziali.proprie"})
# Le deleghe sono per sede e coprono solo queste chiavi: configurazione 052-056, GDPR 061-063.
DELEGA_COPRE: MappingProxyType[str, frozenset[str]] = MappingProxyType(
    {
        "configurazione": frozenset(c for c, v in CATALOGO.items() if c.startswith("configurazione.")),
        "gdpr": frozenset(c for c, v in CATALOGO.items() if c.startswith("gdpr.")),
    }
)
TIPO_DELEGA_DI_CHIAVE: MappingProxyType[str, str] = MappingProxyType(
    {chiave: tipo for tipo, chiavi in DELEGA_COPRE.items() for chiave in chiavi}
)

CH_DIREZIONE = "account.direzione.gestire"
CH_ORDINARI = "account.ordinari.gestire"
CH_RESET_DIREZIONE = "account.reset_password.direzione"  # PER-008
CH_RESET_ORDINARI = "account.reset_password.ordinari"  # PER-009
CH_RESET_TOTP = "secondo_fattore.reset"  # PER-014 (W-SEC-005)
CH_ECCEZIONI = "permessi.eccezioni.gestire"
CH_DELEGA = {"gdpr": "deleghe.gdpr.gestire", "configurazione": "deleghe.configurazione.gestire"}

_BASE_UTILIZZABILE = (Valore.S, Valore.C, Valore.P)


def chiave_gestione_account(ruolo_bersaglio: str) -> str:
    """Chiave che regola la gestione di un account di quel ruolo."""
    return CH_DIREZIONE if ruolo_bersaglio == DIREZIONE else CH_ORDINARI


def ha_base(ruolo: str, chiave: str) -> bool:
    """Il ruolo ha di base la chiave (S, C, P; A* per D). Non conta la delega."""
    permesso = CATALOGO.get(chiave)
    if permesso is None:
        return False
    valore = permesso.valore(ruolo)
    return valore in _BASE_UTILIZZABILE or (ruolo == DIREZIONE and valore is Valore.DIREZIONE_OPERATIVA)


def deny_ammesso(ruolo: str, chiave: str) -> bool:
    """Un deny si concede solo su chiavi che il ruolo ha di base, non delegabili o autoprotette escluse."""
    return chiave not in NON_DELEGABILI and chiave not in AUTOPROTETTE and ha_base(ruolo, chiave)


def consentito(attore: Attore, chiave: str, sede: uuid.UUID | None) -> bool:
    """Valutazione unica dei permessi per sede. Default nega: chiave o ruolo ignoti, sede assente o fuori."""
    permesso = CATALOGO.get(chiave)
    if permesso is None or sede is None or sede not in attore.site_ids:
        return False
    if any(e.effetto == DENY and e.chiave == chiave and e.sede in (None, sede) for e in attore.eccezioni):
        return False  # il deny prevale su ogni altra regola
    if ha_base(attore.ruolo, chiave):
        return True
    if attore.ruolo == AMMINISTRATIVO and permesso.valore(AMMINISTRATIVO) is Valore.DELEGA:
        tipo = TIPO_DELEGA_DI_CHIAVE.get(chiave)
        return tipo is not None and DelegaAttiva(tipo, sede) in attore.deleghe
    if (
        attore.ruolo in (AMMINISTRATIVO, OPERATORE)
        and chiave in ALLOW_AMMESSI
        and chiave not in NON_DELEGABILI
    ):
        return any(e.effetto == ALLOW and e.chiave == chiave and e.sede == sede for e in attore.eccezioni)
    return False


def sedi_abilitate(attore: Attore, chiave: str) -> frozenset[uuid.UUID]:
    """Sedi dell'attore su cui la chiave e consentita (il deny per sede le toglie)."""
    return frozenset(s for s in attore.site_ids if consentito(attore, chiave, s))


# --- Ambiti del tempo reale (WebSocket e recupero eventi) -----------------------------------------


def _uuid_canonico(valore: str) -> uuid.UUID | None:
    try:
        u = uuid.UUID(valore)
    except ValueError:
        return None
    return u if str(u) == valore else None  # solo la forma canonica: nessuna variante equivalente


def ambito_consentito(attore: Attore, ambito: str) -> bool:
    """Grammatica `tenant | site:<uuid> | account:<uuid>`; tutto il resto e negato.

    `tenant`: solo il D che copre TUTTE le sedi dell'azienda (m-d); un D con mandato parziale non osserva
    l'intera azienda. `site:`: D e A con quella sede fra gli ambiti attivi (mai O). `account:`: il proprio.
    """
    if ambito == "tenant":
        return (
            attore.ruolo == DIREZIONE
            and attore.sedi_azienda is not None
            and attore.sedi_azienda <= attore.site_ids
        )
    tipo, separatore, valore = ambito.partition(":")
    ref = _uuid_canonico(valore) if separatore else None
    if ref is None:
        return False
    if tipo == "site":
        return attore.ruolo in (DIREZIONE, AMMINISTRATIVO) and ref in attore.site_ids
    if tipo == "account":
        return ref == attore.account_id
    return False


# --- Modelli di ingresso e uscita (API) -----------------------------------------------------------

Chiave = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$", max_length=80)]
TipoDelega = Literal["gdpr", "configurazione"]
Effetto = Literal["allow", "deny"]


class VoceEccezione(BaseModel):
    model_config = ConfigDict(extra="forbid")
    permission_key: Chiave
    # None = tutte le sedi: ammesso solo per `deny` (un `allow` e sempre per sede).
    site_id: uuid.UUID | None = None
    effect: Effetto

    @model_validator(mode="after")
    def _coerente(self) -> VoceEccezione:
        if self.permission_key not in CATALOGO:
            raise ValueError("chiave sconosciuta")  # il valore non si riflette (422 senza valori)
        if self.effect == ALLOW and self.site_id is None:
            raise ValueError("allow solo per sede")
        return self


class SostituisciEccezioni(BaseModel):
    """Insieme completo delle eccezioni attive dell'account: sostituisce il precedente (diff in DB)."""

    model_config = ConfigDict(extra="forbid")
    exceptions: list[VoceEccezione] = Field(max_length=MAX_VOCI)

    @model_validator(mode="after")
    def _senza_duplicati(self) -> SostituisciEccezioni:
        chiavi = [(v.permission_key, v.site_id) for v in self.exceptions]
        if len(set(chiavi)) != len(chiavi):
            raise ValueError("voci duplicate")
        return self


class VoceDelega(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: TipoDelega
    site_id: uuid.UUID


class SostituisciDeleghe(BaseModel):
    model_config = ConfigDict(extra="forbid")
    delegations: list[VoceDelega] = Field(max_length=MAX_VOCI)

    @model_validator(mode="after")
    def _senza_duplicati(self) -> SostituisciDeleghe:
        chiavi = [(v.kind, v.site_id) for v in self.delegations]
        if len(set(chiavi)) != len(chiavi):
            raise ValueError("voci duplicate")
        return self


class VoceBaseline(BaseModel):
    permission_key: str
    per: list[str]
    value: str
    site_ids: list[uuid.UUID]  # sedi del bersaglio visibili al D che legge
    delegable: bool  # coperta da una delega (per sede)


class EccezionePubblica(BaseModel):
    permission_key: str
    site_id: uuid.UUID | None
    effect: Effetto
    effective_from: datetime


class DelegaPubblica(BaseModel):
    kind: TipoDelega
    site_id: uuid.UUID
    granted_at: datetime


class VistaPermessi(BaseModel):
    """Permessi di un account: base per ruolo, eccezioni e deleghe attive. Solo sedi nell'ambito del D."""

    account_id: uuid.UUID
    role_code: Literal["direzione", "amministrativo", "operatore"]
    version: int
    baseline: list[VoceBaseline]
    exceptions: list[EccezionePubblica]
    delegations: list[DelegaPubblica]


def baseline(ruolo: str, sedi_visibili: list[uuid.UUID]) -> list[VoceBaseline]:
    return [
        VoceBaseline(
            permission_key=chiave,
            per=list(p.per),
            value=p.valore(ruolo).value,
            site_ids=sedi_visibili,
            delegable=chiave in TIPO_DELEGA_DI_CHIAVE,
        )
        for chiave, p in sorted(CATALOGO.items())
    ]
