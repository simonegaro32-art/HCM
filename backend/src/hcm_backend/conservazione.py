"""Conservazione, cancellazione e anonimizzazione (W-SEC-008; REQ-SEC-008, CA-SEC-008-01).

HCM-04 SEC-POL-016/017, HCM-07 DAT-018, DAT-017 (i job rivalidano il tenant), DAT-019; DEC-48 (ruolo
`hcm_retention`), DEC-49 (blocco solo dalla Direzione, rotte con W-HIS-003).

Principi:
- Senza una regola efficace per la categoria NON si cancella e non si anonimizza nulla (conserva sempre).
  Nessuna durata inventata (HCM-04:268, TBD-13): in produzione non esiste alcuna regola, le regole di prova
  sono fixture dichiarate finte (la migrazione 0021 ammette solo regole `finta:`).
- La decisione e una funzione PURA (`decidi`): regola efficace, blocchi (legal hold circoscritto, avviso
  aperto), scadenza; il job (`applica`) legge, decide e applica. Un evento di storico si cancella
  insieme alle sue rettifiche, mai da solo, e solo quando e scaduto anche l'ultimo membro del gruppo
  (PROVVISORIO). Un evento di audit dietro un avviso aperto si conserva; con avvisi tutti risolti si
  cancella insieme a loro; con avvisi (anche risolti) non si anonimizza, perche l'avviso porta il soggetto
  (PROVVISORIO).
- Il job gira con la connessione del ruolo `hcm_retention` (mai quella dell'applicazione): per azienda, con il
  contesto RLS impostato da `contesto.transazione` e l'azienda rivalidata in ogni lotto. Lotti da 500 eventi
  (con le loro rettifiche) per transazione (PROVVISORIO). Esecuzione prevista: giornaliera (PROVVISORIO),
  fuori dal percorso critico; lo schedulatore non e ancora cablato (come il ciclo di manutenzione).
- Audit `retention.applicata` nella STESSA transazione del lotto: solo categoria, conteggi ed esito
  (`object_code` = `<categoria>:c<cancellati>:a<anonimizzati>:k<conservati>`; c, a e k contano sempre RIGHE:
  per lo storico un evento e le sue rettifiche sono piu righe), nessun id e nessun contenuto.
  Se l'audit fallisce, il lotto torna indietro. Un lotto che fallisce lascia un evento `negato` best effort.
- Nessun dato cancellato in audit o log: il log ha solo categoria, conteggi e classe dell'errore.
- Completamento dell'anonimizzazione di un account (W-HIS-002, DEC-48/DEC-50, `completa_anonimizzazioni`): un
  passo del job. La parte sincrona la fa il runtime (account disattivato, credenziali gia inutilizzabili);
  qui, per gli account `anonimizzato`, si cancellano credenziali, secondo fattore e sfide e si azzerano le
  note degli eventi di stato e l'email. I trigger della 0023 ammettono a `hcm_retention` solo questo, solo
  per un account anonimizzato. Non dipende da una regola di conservazione: la decisione e gia presa (DEC-50).
- Anonimizzazione (solo `audit_sicurezza`): i riferimenti diventano NULL, senza hash ne pseudonimi stabili
  (SEC-POL-017); il trigger della 0021 ammette solo quella forma. Le statistiche aggregate anonime sono M10.
"""

from __future__ import annotations

import sys
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, get_args

from sqlalchemy import Engine, create_engine, text

from hcm_backend import contesto, osservabilita
from hcm_backend.db import sync_url

# Elenco chiuso (DAT-018), allineato al CHECK di `retention_rule_revision.category` (0021, esteso dalla 0044
# con `paziente`): un test li confronta. `paziente` (W-HUB-029) NON ha regole: senza regola efficace si
# conserva sempre; la cancellazione dei pazienti con visite si progetta con la conservazione dell'ondata 7
# (finche non esiste un esecutore, `_esegui_lotto` non tocca nulla per questa categoria, nemmeno con una
# regola).
Categoria = Literal["storico_operativo", "audit_sicurezza", "paziente"]
CATEGORIE: tuple[str, ...] = get_args(Categoria)
Azione = Literal["cancella", "anonimizza"]
Decisione = Literal["cancella", "conserva", "anonimizza"]

LOTTO = 500  # PROVVISORIO
AZIONE_AUDIT = "retention.applicata"
ANONIMIZZATO = "anonimizzato"  # valore di `correlation_id` di un evento anonimizzato (marcatura)
_INIZIO = datetime(1, 1, 1, tzinfo=UTC)
_UUID_NULLO = uuid.UUID(int=0)


class ErroreConservazione(Exception):
    """Il job non puo operare in sicurezza: l'azienda non e rivalidata o i dati non coincidono."""


@dataclass(frozen=True)
class Regola:
    category: str
    action: Azione
    duration_days: int
    effective_from: datetime
    version: int


@dataclass(frozen=True)
class Blocco:
    """Legal hold circoscritto a una categoria e a un riferimento (HCM-07 `legal_hold`)."""

    category: str
    aggregate_ref: uuid.UUID
    imposed_at: datetime
    lifted_at: datetime | None = None


@dataclass(frozen=True)
class Record:
    """Un record (o un gruppo: evento e rettifiche) esaminato per la decisione."""

    category: str
    creato_il: datetime  # per un gruppo, l'ultimo membro
    riferimenti: frozenset[uuid.UUID] = frozenset()
    vincolato: bool = False  # es. evento dietro un avviso aperto
    con_avvisi: bool = False  # ha avvisi (anche risolti): non si anonimizza
    anonimizzato: bool = False


def regola_efficace(categoria: str, regole: list[Regola], adesso: datetime) -> Regola | None:
    """Ultima versione in vigore per la categoria; `None` se non ce n'e nessuna."""
    valide = [r for r in regole if r.category == categoria and r.effective_from <= adesso]
    return max(valide, key=lambda r: r.version) if valide else None


def blocco_attivo(record: Record, blocchi: list[Blocco], adesso: datetime) -> bool:
    return any(
        b.category == record.category
        and b.aggregate_ref in record.riferimenti
        and b.imposed_at <= adesso
        and (b.lifted_at is None or b.lifted_at > adesso)
        for b in blocchi
    )


def decidi(record: Record, regole: list[Regola], blocchi: list[Blocco], adesso: datetime) -> Decisione:
    """Cancella, conserva o anonimizza. Senza regola, con un blocco o prima della scadenza: conserva."""
    regola = regola_efficace(record.category, regole, adesso)
    if regola is None or record.vincolato or blocco_attivo(record, blocchi, adesso):
        return "conserva"
    if adesso < record.creato_il + timedelta(days=regola.duration_days):
        return "conserva"
    if regola.action == "cancella":
        return "cancella"
    return "conserva" if record.anonimizzato or record.con_avvisi else "anonimizza"


# --- Job ----------------------------------------------------------------------------------------------


@dataclass
class Conteggi:
    cancellati: int = 0
    anonimizzati: int = 0
    conservati: int = 0


@dataclass
class EsitoAzienda:
    per_categoria: dict[str, Conteggi] = field(default_factory=dict)
    account_completati: int = 0  # anonimizzazioni di account portate a termine (W-HIS-002)


@dataclass
class _Lotto:
    esaminati: int = 0
    cursore: tuple[datetime, uuid.UUID] | None = None
    conteggi: Conteggi = field(default_factory=Conteggi)


_REGOLE = text(
    "SELECT tenant_id, category, action, duration_days, effective_from, version "
    "FROM retention_rule_revision WHERE category = :c"
)
_BLOCCHI = text(
    "SELECT tenant_id, category, aggregate_ref, imposed_at, lifted_at FROM legal_hold WHERE category = :c"
)
_AZIENDA = text("SELECT count(*) FROM tenant WHERE id = :t")
CATEGORIA_PAZIENTE = "paziente"
CATEGORIA_PRIVACY = "privacy_account"  # solo nell'`object_code` dell'audit del passo
# Il passo non legge mai l'email ne le note (minimizzazione): scorre gli account anonimizzati per id e
# azzera; l'email e scelta con `email_verified_at` (CHECK di 0013: NULL se e solo se lo e l'email) e le note
# con un azzeramento che il trigger di 0023 salta (RETURN NULL) se la nota e gia NULL, cosi rowcount conta
# solo le righe davvero cambiate e il passo e idempotente.
_ANON_ACCOUNT = text(
    "SELECT id FROM account WHERE privacy_state = 'anonimizzato' AND id > :dopo ORDER BY id LIMIT :lotto"
)
_ANON_CANCELLA = tuple(
    text(f"DELETE FROM {tabella} WHERE account_id = ANY(CAST(:ids AS uuid[])) RETURNING account_id")  # noqa: S608
    for tabella in ("credential", "totp_credential", "auth_challenge")
)
_ANON_EMAIL = text(
    "UPDATE account SET verified_email = NULL, email_verified_at = NULL "
    "WHERE id = ANY(CAST(:ids AS uuid[])) AND privacy_state = 'anonimizzato' "
    "AND email_verified_at IS NOT NULL RETURNING id"
)
_ANON_NOTE = text(
    "UPDATE account_status_event SET reason_note = NULL "
    "WHERE account_id = ANY(CAST(:ids AS uuid[])) RETURNING account_id"
)
_STORICO_ORIGINALI = text(
    "SELECT id, occurred_at, aggregate_id, actor_account_id FROM operational_history_event "
    "WHERE corrects_event_id IS NULL AND occurred_at < :limite AND (occurred_at, id) > (:ct, :ci) "
    "ORDER BY occurred_at, id LIMIT :lotto"
)
_STORICO_RETTIFICHE = text(
    "SELECT id, corrects_event_id, occurred_at, aggregate_id, actor_account_id "
    "FROM operational_history_event "
    "WHERE corrects_event_id = ANY(CAST(:ids AS uuid[]))"
)
_STORICO_CANCELLA = text("DELETE FROM operational_history_event WHERE id = ANY(CAST(:ids AS uuid[]))")
_AUDIT_EVENTI = text(
    "SELECT e.id, e.occurred_at, e.actor_ref, e.target_ref, e.subject_account_ref, "
    "(e.correlation_id = :anonimo) AS anonimizzato, count(a.id) AS avvisi, "
    "count(a.id) FILTER (WHERE a.state = 'aperto') AS aperti "
    "FROM security_audit_event e LEFT JOIN security_alert a "
    "ON a.tenant_id = e.tenant_id AND a.event_ref = e.id "
    "WHERE e.occurred_at < :limite AND (e.occurred_at, e.id) > (:ct, :ci) "
    "GROUP BY e.id ORDER BY e.occurred_at, e.id LIMIT :lotto"
)
_AUDIT_AVVISI_CANCELLA = text(
    "DELETE FROM security_alert WHERE event_ref = ANY(CAST(:ids AS uuid[])) AND state = 'risolto'"
)
_AUDIT_CANCELLA = text("DELETE FROM security_audit_event WHERE id = ANY(CAST(:ids AS uuid[]))")
_AUDIT_ANONIMIZZA = text(
    "UPDATE security_audit_event SET actor_kind = CASE WHEN actor_kind = 'sistema' THEN 'sistema' "
    "ELSE 'anonimo' END, actor_ref = NULL, target_ref = NULL, subject_account_ref = NULL, "
    "scope_site_id = NULL, correlation_id = :anonimo WHERE id = ANY(CAST(:ids AS uuid[]))"
)
_AUDIT_EVENTO = text(
    "INSERT INTO security_audit_event (tenant_id, actor_kind, actor_ref, attore_verificato, action_code, "
    "outcome, reason_code, object_code, target_type, target_ref, subject_account_ref, scope_site_id, "
    "correlation_id, client_kind) "
    "VALUES (:t, 'sistema', NULL, true, :azione, :esito, :motivo, :oggetto, "
    "NULL, NULL, NULL, NULL, :cid, NULL)"
)


def _ora(adesso: datetime | None) -> datetime:
    valore = adesso or datetime.now(UTC)
    if valore.tzinfo is None:
        raise ValueError("istante senza fuso orario")
    return valore


def _leggi_regole(conn: Any, tenant_id: uuid.UUID, categoria: str) -> list[Regola]:
    righe = conn.execute(_REGOLE, {"c": categoria}).all()
    if any(r.tenant_id != tenant_id for r in righe):  # difesa in profondita: la RLS lo impedisce gia
        raise ErroreConservazione("regola di un'altra azienda")
    return [Regola(r.category, r.action, r.duration_days, r.effective_from, r.version) for r in righe]


def _leggi_blocchi(conn: Any, tenant_id: uuid.UUID, categoria: str) -> list[Blocco]:
    righe = conn.execute(_BLOCCHI, {"c": categoria}).all()
    if any(r.tenant_id != tenant_id for r in righe):
        raise ErroreConservazione("blocco di un'altra azienda")
    return [Blocco(r.category, r.aggregate_ref, r.imposed_at, r.lifted_at) for r in righe]


def _registra_audit(
    conn: Any,
    tenant_id: uuid.UUID,
    categoria: str,
    c: Conteggi,
    esito: Literal["consentito", "negato"] = "consentito",
) -> None:
    """Evento `retention.applicata`: categoria, conteggi ed esito. Nessun id, nessun contenuto."""
    conn.execute(
        _AUDIT_EVENTO,
        {
            "t": tenant_id,
            "azione": AZIONE_AUDIT,
            "esito": esito,
            "motivo": "errore_applicazione" if esito == "negato" else None,
            "oggetto": f"{categoria}:c{c.cancellati}:a{c.anonimizzati}:k{c.conservati}",
            "cid": osservabilita.nuovo_id(),
        },
    )


def _lotto_storico(
    conn: Any, tenant_id: uuid.UUID, regola: Regola, regole: list[Regola], blocchi: list[Blocco],
    adesso: datetime, cursore: tuple[datetime, uuid.UUID] | None, lotto: int,
) -> _Lotto:  # fmt: skip
    ct, ci = cursore or (_INIZIO, _UUID_NULLO)
    originali = conn.execute(
        _STORICO_ORIGINALI,
        {"limite": adesso - timedelta(days=regola.duration_days), "ct": ct, "ci": ci, "lotto": lotto},
    ).all()
    esito = _Lotto(esaminati=len(originali))
    if not originali:
        return esito
    esito.cursore = (originali[-1].occurred_at, originali[-1].id)
    rettifiche = conn.execute(_STORICO_RETTIFICHE, {"ids": [o.id for o in originali]}).all()
    da_cancellare: list[uuid.UUID] = []
    for o in originali:
        gruppo = [o, *[r for r in rettifiche if r.corrects_event_id == o.id]]
        record = Record(
            category="storico_operativo",
            creato_il=max(m.occurred_at for m in gruppo),
            riferimenti=frozenset({m.aggregate_id for m in gruppo} | {m.actor_account_id for m in gruppo}),
        )
        if decidi(record, regole, blocchi, adesso) == "cancella":
            da_cancellare += [m.id for m in gruppo]  # l'evento e le sue rettifiche, mai da solo
        else:
            esito.conteggi.conservati += len(gruppo)  # righe, come i cancellati
    if da_cancellare:
        # Un solo comando: la FK della rettifica si verifica a fine istruzione.
        if conn.execute(_STORICO_CANCELLA, {"ids": da_cancellare}).rowcount != len(da_cancellare):
            raise ErroreConservazione("righe cancellate diverse da quelle decise")
        esito.conteggi.cancellati = len(da_cancellare)
    return esito


def _lotto_audit(
    conn: Any, tenant_id: uuid.UUID, regola: Regola, regole: list[Regola], blocchi: list[Blocco],
    adesso: datetime, cursore: tuple[datetime, uuid.UUID] | None, lotto: int,
) -> _Lotto:  # fmt: skip
    ct, ci = cursore or (_INIZIO, _UUID_NULLO)
    eventi = conn.execute(
        _AUDIT_EVENTI,
        {
            "limite": adesso - timedelta(days=regola.duration_days),
            "ct": ct,
            "ci": ci,
            "lotto": lotto,
            "anonimo": ANONIMIZZATO,
        },
    ).all()
    esito = _Lotto(esaminati=len(eventi))
    if not eventi:
        return esito
    esito.cursore = (eventi[-1].occurred_at, eventi[-1].id)
    cancella: list[uuid.UUID] = []
    con_avvisi: list[uuid.UUID] = []
    anonimizza: list[uuid.UUID] = []
    for e in eventi:
        record = Record(
            category="audit_sicurezza",
            creato_il=e.occurred_at,
            riferimenti=frozenset(r for r in (e.actor_ref, e.target_ref, e.subject_account_ref) if r),
            vincolato=e.aperti > 0,
            con_avvisi=e.avvisi > 0,
            anonimizzato=e.anonimizzato,
        )
        decisione = decidi(record, regole, blocchi, adesso)
        if decisione == "cancella":
            cancella.append(e.id)
            if e.avvisi:
                con_avvisi.append(e.id)
        elif decisione == "anonimizza":
            anonimizza.append(e.id)
        else:
            esito.conteggi.conservati += 1
    if cancella:
        if con_avvisi:  # solo avvisi risolti (il trigger rifiuta gli aperti): cancellati con il loro evento
            conn.execute(_AUDIT_AVVISI_CANCELLA, {"ids": con_avvisi})
        if conn.execute(_AUDIT_CANCELLA, {"ids": cancella}).rowcount != len(cancella):
            raise ErroreConservazione("righe cancellate diverse da quelle decise")
        esito.conteggi.cancellati = len(cancella)
    if anonimizza:
        if conn.execute(_AUDIT_ANONIMIZZA, {"ids": anonimizza, "anonimo": ANONIMIZZATO}).rowcount != len(
            anonimizza
        ):
            raise ErroreConservazione("righe anonimizzate diverse da quelle decise")
        esito.conteggi.anonimizzati = len(anonimizza)
    return esito


def _esegui_lotto(
    engine: Engine, tenant_id: uuid.UUID, categoria: str, adesso: datetime,
    cursore: tuple[datetime, uuid.UUID] | None, lotto: int,
) -> _Lotto:  # fmt: skip
    """Un lotto in UNA transazione: contesto dell'azienda, rivalidazione, lettura delle regole, applicazione e
    audit. Se una qualunque di queste fallisce, tutto il lotto torna indietro."""
    with contesto.transazione(engine, tenant_id) as conn:
        if conn.execute(_AZIENDA, {"t": tenant_id}).scalar_one() != 1:  # DAT-017: rivalida l'azienda
            raise ErroreConservazione("azienda non disponibile")
        regole = _leggi_regole(conn, tenant_id, categoria)
        regola = regola_efficace(categoria, regole, adesso)
        if regola is None:  # senza regola efficace non si tocca nulla
            return _Lotto()
        if categoria == CATEGORIA_PAZIENTE:  # nessun esecutore ancora (ondata 7, W-HUB-029): si conserva
            return _Lotto()
        blocchi = _leggi_blocchi(conn, tenant_id, categoria)
        funzione = _lotto_storico if categoria == "storico_operativo" else _lotto_audit
        esito = funzione(conn, tenant_id, regola, regole, blocchi, adesso, cursore, lotto)
        c = esito.conteggi
        if c.cancellati or c.anonimizzati:
            _registra_audit(conn, tenant_id, categoria, c)
        return esito


def _registra_fallimento(engine: Engine, tenant_id: uuid.UUID, categoria: str) -> None:
    """Dopo il rollback del lotto: un evento `negato` senza conteggi; se fallisce anche questo, il log."""
    try:
        with contesto.transazione(engine, tenant_id) as conn:
            _registra_audit(conn, tenant_id, categoria, Conteggi(), esito="negato")
    except Exception as exc:
        osservabilita.log().error("retention.audit_fallimento_non_scritto", errore=exc.__class__.__name__)


def _completa_lotto(
    engine: Engine, tenant_id: uuid.UUID, lotto: int, dopo: uuid.UUID
) -> tuple[int, int, int, int, uuid.UUID | None]:
    """Un lotto in UNA transazione, con audit solo se cambia qualcosa: (esaminati, account toccati,
    righe cancellate, note ed email azzerate, ultimo id)."""
    with contesto.transazione(engine, tenant_id) as conn:
        if conn.execute(_AZIENDA, {"t": tenant_id}).scalar_one() != 1:  # DAT-017: rivalida l'azienda
            raise ErroreConservazione("azienda non disponibile")
        ids = [r.id for r in conn.execute(_ANON_ACCOUNT, {"dopo": dopo, "lotto": lotto})]
        if not ids:
            return 0, 0, 0, 0, None
        toccati: set[uuid.UUID] = set()
        cancellate = 0
        for q in _ANON_CANCELLA:
            righe = conn.execute(q, {"ids": ids}).all()
            cancellate += len(righe)
            toccati.update(r[0] for r in righe)
        note = 0
        for q in (_ANON_NOTE, _ANON_EMAIL):
            righe = conn.execute(q, {"ids": ids}).all()
            note += len(righe)
            toccati.update(r[0] for r in righe)
        if toccati:
            _registra_audit(conn, tenant_id, CATEGORIA_PRIVACY, Conteggi(cancellate, note, 0))
        return len(ids), len(toccati), cancellate, note, ids[-1]


def completa_anonimizzazioni(engine: Engine, tenant_id: uuid.UUID, lotto: int = LOTTO) -> int:
    """Porta a termine le anonimizzazioni di account dell'azienda (DEC-48): torna il numero di account."""
    totale = 0
    try:
        dopo = uuid.UUID(int=0)
        while True:
            esaminati, toccati, _, _, ultimo = _completa_lotto(engine, tenant_id, lotto, dopo)
            totale += toccati
            if esaminati < lotto or ultimo is None:
                break
            dopo = ultimo
    except Exception as exc:
        osservabilita.log().error(
            "retention.fallita", categoria=CATEGORIA_PRIVACY, errore=exc.__class__.__name__
        )
        _registra_fallimento(engine, tenant_id, CATEGORIA_PRIVACY)
        raise
    if totale:
        osservabilita.log().info("retention.account_anonimizzati_completati", account=totale)
    return totale


def applica(
    engine: Engine, tenant_id: uuid.UUID, adesso: datetime | None = None, lotto: int = LOTTO
) -> EsitoAzienda:
    """`retention.applica` per UNA azienda: tutte le categorie, a lotti, con la connessione di retention."""
    istante = _ora(adesso)
    risultato = EsitoAzienda()
    for categoria in CATEGORIE:
        totale = Conteggi()
        cursore: tuple[datetime, uuid.UUID] | None = None
        try:
            while True:
                esito = _esegui_lotto(engine, tenant_id, categoria, istante, cursore, lotto)
                totale.cancellati += esito.conteggi.cancellati
                totale.anonimizzati += esito.conteggi.anonimizzati
                totale.conservati += esito.conteggi.conservati
                cursore = esito.cursore
                if esito.esaminati < lotto:
                    break
        except Exception as exc:
            osservabilita.log().error("retention.fallita", categoria=categoria, errore=exc.__class__.__name__)
            _registra_fallimento(engine, tenant_id, categoria)
            raise
        risultato.per_categoria[categoria] = totale
        osservabilita.log().info(
            "retention.applicata",
            categoria=categoria,
            cancellati=totale.cancellati,
            anonimizzati=totale.anonimizzati,
            conservati=totale.conservati,
        )
    risultato.account_completati = completa_anonimizzazioni(engine, tenant_id, max(lotto, 1))
    return risultato


def applica_tutte(
    dsn_retention: str, adesso: datetime | None = None, lotto: int = LOTTO
) -> contesto.RisultatoManutenzione[EsitoAzienda]:
    """Tutte le aziende, una alla volta; il guasto di una non ferma le altre (solo la classe dell'errore)."""
    engine = create_engine(sync_url(dsn_retention), pool_pre_ping=True, hide_parameters=True)
    try:
        # Anche le aziende disattivate (W-CFG-009, D7-ii): conservazione e anonimizzazione non si fermano.
        return contesto.per_ogni_tenant(
            engine, lambda t: applica(engine, t, adesso, lotto), solo_attivi=False
        )
    finally:
        engine.dispose()


def main(argv: list[str] | None = None) -> int:
    """`python -m hcm_backend.conservazione`: DSN di `hcm_retention` in HCM_RETENTION_DATABASE_URL."""
    import os

    osservabilita.configura("retention")
    dsn = os.environ.get("HCM_RETENTION_DATABASE_URL")
    if not dsn or (argv is not None and argv):
        sys.stderr.write(
            "uso: HCM_RETENTION_DATABASE_URL=<dsn di hcm_retention> python -m hcm_backend.conservazione\n"
        )
        return 2
    return 0 if applica_tutte(dsn).completo else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
