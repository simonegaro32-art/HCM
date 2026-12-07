"""Ambiente di prova per la conservazione (W-SEC-008): regole FINTE, record e blocchi sintetici.

Solo dati sintetici: UUID casuali, nessuna durata reale (le durate di prova sono dichiarate finte, TBD-13).
Gli inserimenti li fa il migrator (provisioning/fixture): il runtime non puo scrivere regole ne blocchi.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg

# "Adesso" dei test: l'orologio reale (gli eventi che il job scrive hanno l'ora del server)
ORA = datetime.now(UTC)
SCADUTO = ORA - timedelta(days=90)
RECENTE = ORA - timedelta(days=5)
GIORNI = 30  # durata FINTA di prova
CID = "corr-0021-prova"


def _contesto(c: psycopg.Connection[Any], tenant: uuid.UUID) -> None:
    c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))


def regola(
    owner_dsn: str,
    tenant: uuid.UUID,
    categoria: str,
    azione: str = "cancella",
    giorni: int = GIORNI,
    versione: int = 1,
    da: datetime = ORA - timedelta(days=3650),
) -> None:
    with psycopg.connect(owner_dsn) as c:
        _contesto(c, tenant)
        c.execute(
            "INSERT INTO retention_rule_revision (tenant_id, category, basis_ref, trigger_kind, action, "
            "duration_days, effective_from, version, sintetica) "
            "VALUES (%s, %s, 'finta:prova', 'creazione_record', %s, %s, %s, %s, true)",
            (tenant, categoria, azione, giorni, da, versione),
        )


def blocco(
    owner_dsn: str, tenant: uuid.UUID, categoria: str, riferimento: uuid.UUID, direzione: uuid.UUID
) -> uuid.UUID:
    with psycopg.connect(owner_dsn) as c:
        _contesto(c, tenant)
        riga = c.execute(
            "INSERT INTO legal_hold (tenant_id, category, aggregate_ref, basis_ref, authorized_by, "
            "imposed_at) "
            "VALUES (%s, %s, %s, 'finta:blocco', %s, %s) RETURNING id",
            (tenant, categoria, riferimento, direzione, ORA - timedelta(days=200)),
        ).fetchone()
    assert riga is not None
    return riga[0]  # type: ignore[no-any-return]


def revoca_blocco(owner_dsn: str, tenant: uuid.UUID, hold: uuid.UUID, direzione: uuid.UUID) -> None:
    with psycopg.connect(owner_dsn) as c:
        _contesto(c, tenant)
        c.execute(
            "UPDATE legal_hold SET lifted_at = %s, lifted_by = %s WHERE id = %s",
            (ORA - timedelta(days=1), direzione, hold),
        )


def storico(
    owner_dsn: str,
    tenant: uuid.UUID,
    sede: uuid.UUID,
    attore: uuid.UUID,
    quando: datetime,
    aggregato: uuid.UUID | None = None,
    corregge: uuid.UUID | None = None,
) -> uuid.UUID:
    with psycopg.connect(owner_dsn) as c:
        _contesto(c, tenant)
        if corregge is not None:
            o = c.execute(
                "SELECT aggregate_id FROM operational_history_event WHERE id = %s", (corregge,)
            ).fetchone()
            assert o is not None
            aggregato = o[0]
        riga = c.execute(
            "INSERT INTO operational_history_event (tenant_id, site_id, aggregate_type, aggregate_id, "
            "event_type, before_after_minimal, reason_code, actor_account_id, correlation_id, "
            "corrects_event_id, occurred_at) "
            "VALUES (%s, %s, 'visita', %s, %s, '{}'::jsonb, %s, %s, %s, %s, %s) RETURNING id",
            (
                tenant,
                sede,
                aggregato or uuid.uuid4(),
                "rettifica" if corregge else "visita.orari_effettivi",
                "errore_di_registrazione" if corregge else None,
                attore,
                CID,
                corregge,
                quando,
            ),
        ).fetchone()
    assert riga is not None
    return riga[0]  # type: ignore[no-any-return]


def audit(
    owner_dsn: str,
    tenant: uuid.UUID,
    quando: datetime,
    attore: uuid.UUID | None = None,
    bersaglio: uuid.UUID | None = None,
    azione: str = "account.read",
    sede: uuid.UUID | None = None,
    senza_sede: bool = False,
) -> uuid.UUID:
    with psycopg.connect(owner_dsn) as c:
        _contesto(c, tenant)
        riga = c.execute(
            "INSERT INTO security_audit_event (tenant_id, actor_kind, actor_ref, attore_verificato, "
            "action_code, outcome, target_type, target_ref, subject_account_ref, scope_site_id, "
            "correlation_id, occurred_at) "
            "VALUES (%s, %s, %s, true, %s, 'consentito', %s, %s, %s, %s, %s, %s) RETURNING id",
            (
                tenant,
                "account" if attore else "anonimo",
                attore,
                azione,
                "account" if bersaglio else None,
                bersaglio,
                bersaglio,
                None if senza_sede else (sede or uuid.uuid4()),
                CID + uuid.uuid4().hex[:6],
                quando,
            ),
        ).fetchone()
    assert riga is not None
    return riga[0]  # type: ignore[no-any-return]


def avviso(
    owner_dsn: str, tenant: uuid.UUID, evento: uuid.UUID, direzione: uuid.UUID, risolto: bool = False
) -> uuid.UUID:
    with psycopg.connect(owner_dsn) as c:
        _contesto(c, tenant)
        riga = c.execute(
            "INSERT INTO security_alert (tenant_id, rule_code, severity, dedup_key, subject_ref, event_ref) "
            "VALUES (%s, 'tenant_diverso', 'alta', %s, %s, %s) RETURNING id",
            (tenant, f"k:{uuid.uuid4().hex[:10]}", uuid.uuid4(), evento),
        ).fetchone()
        assert riga is not None
        if risolto:
            c.execute(
                "UPDATE security_alert SET state = 'risolto', resolved_at = now(), resolved_by = %s, "
                "resolution_code = 'falso_positivo' WHERE id = %s",
                (direzione, riga[0]),
            )
    return riga[0]  # type: ignore[no-any-return]


def esistono(dsn: str, tenant: uuid.UUID, tabella: str, ids: list[uuid.UUID]) -> set[uuid.UUID]:
    """Quali degli id esistono ancora (letti dal ruolo indicato, con il contesto dell'azienda)."""
    with psycopg.connect(dsn) as c:
        _contesto(c, tenant)
        righe = c.execute(f"SELECT id FROM {tabella} WHERE id = ANY(%s)", (ids,)).fetchall()  # noqa: S608
    return {r[0] for r in righe}


def svuota_conservazione_di_prova(owner_dsn: str) -> None:
    """Solo per i test: toglie regole e blocchi sintetici prima di un `downgrade` (la 0021 li rifiuta: sono
    prova). Il proprietario sospende i trigger delle due tabelle (DDL, limite noto) azienda per azienda.
    Nessuna via analoga nel codice applicativo."""
    with psycopg.connect(owner_dsn) as c:
        if not c.execute("SELECT to_regclass('legal_hold')").fetchone()[0]:  # type: ignore[index]
            return
        for tabella in ("retention_rule_revision", "legal_hold"):
            c.execute(f"ALTER TABLE {tabella} DISABLE TRIGGER USER")
            for (tenant,) in c.execute("SELECT id FROM tenant").fetchall():
                _contesto(c, tenant)
                c.execute(f"DELETE FROM {tabella}")  # noqa: S608
            c.execute(f"ALTER TABLE {tabella} ENABLE TRIGGER USER")
