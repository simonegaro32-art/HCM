"""Ambiente di prova per la cancellazione lecita dell'account (W-HIS-002): dati sintetici, residui.

Solo dati sintetici: stringhe casuali che non somigliano a persone reali. Gli inserimenti li fa il migrator
(provisioning/fixture). Nessuna via analoga nel codice applicativo.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

import psycopg
import psycopg.rows

from tests.account_ambiente import T0, Azienda

DIGEST = hashlib.sha256(b"sintetico privacy").digest()


@dataclass
class Dati:
    """I valori personali sintetici di un account e gli id delle righe collegate."""

    account: uuid.UUID
    username: str
    nome: str
    email: str
    nota: str
    etichetta: str
    sessioni: list[uuid.UUID] = field(default_factory=list)
    dispositivo: uuid.UUID | None = None
    titolo: uuid.UUID | None = None

    @property
    def valori(self) -> list[str]:
        return [self.username, self.nome, self.email, self.nota, self.etichetta]


def _ctx(c: psycopg.Connection[Any], az: Azienda) -> None:
    c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))


def popola(owner: str, az: Azienda, account: uuid.UUID, con_totp: bool = True) -> Dati:
    """Dati personali e righe collegate (sessioni, dispositivo, titolo, sfida, TOTP, nota di stato)."""
    sale = secrets.token_hex(5)
    d = Dati(
        account,
        f"mrossi-{sale}",
        f"Nome Cognome {sale}",
        f"persona.{sale}@esempio.test",
        f"nota riservata {sale}",
        f"telefono di {sale}",
    )
    with psycopg.connect(owner) as c:
        _ctx(c, az)
        c.execute(
            "UPDATE account SET username_normalized = %s, display_name = %s, verified_email = %s, "
            "email_verified_at = %s WHERE tenant_id = %s AND id = %s",
            (d.username, d.nome, d.email, T0, az.id, account),
        )
        dev = uuid.uuid4()
        c.execute(
            "INSERT INTO device (id, tenant_id, account_id, app_instance_id, platform, created_at, "
            "last_seen_at) VALUES (%s, %s, %s, %s, 'android', %s, %s)",
            (dev, az.id, account, uuid.uuid4(), T0, T0),
        )
        d.dispositivo = dev
        for etichetta, legato in ((d.etichetta, dev), (f"{d.etichetta} bis", None)):
            sid = uuid.uuid4()
            c.execute(
                "INSERT INTO session (id, tenant_id, account_id, client_kind, device_label, auth_revision, "
                "refresh_digest, issued_at, absolute_expires_at, last_activity_at, device_id) "
                "VALUES (%s, %s, %s, 'android', %s, 1, %s, %s, %s, %s, %s)",
                (sid, az.id, account, etichetta, DIGEST, T0, T0 + timedelta(days=30), T0, legato),
            )
            d.sessioni.append(sid)
        d.titolo = uuid.uuid4()
        c.execute(
            "INSERT INTO offline_grant (id, tenant_id, account_id, device_id, session_id, scope_site_id, "
            "issued_at, expires_at, revocation_version) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 1)",
            (d.titolo, az.id, account, dev, d.sessioni[0], az.s1, T0, T0 + timedelta(hours=24)),
        )
        c.execute(
            "INSERT INTO auth_challenge (tenant_id, account_id, kind, token_digest, auth_revision, "
            "created_at, expires_at, pending_email, delivery_state, delivery_updated_at) "
            "VALUES (%s, %s, 'email_verification', %s, 1, %s, %s, %s, 'in_coda', %s)",
            (az.id, account, secrets.token_bytes(32), T0, T0 + timedelta(hours=1), d.email, T0),
        )
        if con_totp:
            c.execute(
                "INSERT INTO totp_credential (tenant_id, account_id, encrypted_secret, key_version) "
                "VALUES (%s, %s, %s, 'abcdef01')",
                (az.id, account, DIGEST),
            )
        c.execute(
            "INSERT INTO account_status_event (tenant_id, account_id, from_status, to_status, reason_code, "
            "reason_note, actor_account_id, recorded_at, correlation_id) "
            "VALUES (%s, %s, 'attivo', 'attivo', 'verifica_dati', %s, %s, %s, 'corr-privacy-0001')",
            (az.id, account, d.nota, account, T0),
        )
    return d


def residui(owner: str, valori: list[str], digest: list[bytes] | None = None) -> list[tuple[str, str, int]]:
    """Scansione di OGNI colonna di testo, jsonb e bytea di OGNI tabella dello schema pubblico, azienda per
    azienda: dove compare ancora uno dei `valori` (senza distinguere maiuscole). Vuoto = nessun residuo."""
    trovati: list[tuple[str, str, int]] = []
    with psycopg.connect(owner) as c:
        colonne = c.execute(
            "SELECT table_name, column_name, data_type FROM information_schema.columns "
            "WHERE table_schema = 'public' AND data_type IN ('text', 'character varying', 'jsonb', 'json', "
            "'bytea') AND table_name IN (SELECT tablename FROM pg_tables WHERE schemaname = 'public') "
            "ORDER BY 1, 2"
        ).fetchall()
        tenant = [r[0] for r in c.execute("SELECT id FROM tenant").fetchall()]
        assert colonne, "la scansione non e vuota"
        for t in tenant:
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(t),))
            for tabella, colonna, tipo in colonne:
                for v in valori:
                    if tipo == "bytea":
                        cond = f"position(convert_to(%s, 'UTF8') in \"{colonna}\") > 0"
                    else:
                        cond = f'"{colonna}"::text ILIKE %s'
                        v = f"%{v}%"
                    n = c.execute(f'SELECT count(*) FROM "{tabella}" WHERE {cond}', (v,)).fetchone()  # noqa: S608
                    assert n is not None
                    if n[0]:
                        trovati.append((tabella, colonna, int(n[0])))
            for tabella, colonna, tipo in colonne:
                for b in digest or []:
                    if tipo == "bytea":
                        cond = f'position(%s::bytea in "{colonna}") > 0'
                        n = c.execute(f'SELECT count(*) FROM "{tabella}" WHERE {cond}', (b,)).fetchone()  # noqa: S608
                        assert n is not None
                        if n[0]:
                            trovati.append((tabella, colonna, int(n[0])))
    return trovati


def svuota_privacy_di_prova(owner: str) -> None:
    """Solo per i test: prima di un `downgrade` (la 0023 rifiuta marcatori e account non normali) toglie i
    marcatori e riporta gli account a `normale`. Il proprietario sospende i trigger utente (DDL, limite
    noto), azienda per azienda. Nessuna via analoga nel codice applicativo."""
    with psycopg.connect(owner) as c:
        if not c.execute("SELECT to_regclass('deletion_reconciliation_marker')").fetchone()[0]:  # type: ignore[index]
            return
        if c.execute("SELECT to_regclass('privacy_action_preview')").fetchone()[0]:  # type: ignore[index]
            # 0024: il downgrade rifiuta le anteprime (prova dell'autorizzazione): solo nei test si tolgono
            c.execute("ALTER TABLE privacy_action_preview DISABLE TRIGGER USER")
            for (tenant,) in c.execute("SELECT id FROM tenant").fetchall():
                c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
                c.execute("DELETE FROM privacy_action_preview")
            c.execute("ALTER TABLE privacy_action_preview ENABLE TRIGGER USER")
        c.execute("ALTER TABLE deletion_reconciliation_marker DISABLE TRIGGER USER")
        c.execute("ALTER TABLE account DISABLE TRIGGER USER")
        for (tenant,) in c.execute("SELECT id FROM tenant").fetchall():
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
            c.execute("DELETE FROM deletion_reconciliation_marker")
            c.execute(
                "UPDATE account SET privacy_state = 'normale', privacy_changed_at = NULL "
                "WHERE privacy_state <> 'normale'"
            )
        c.execute("ALTER TABLE account ENABLE TRIGGER USER")
        c.execute("ALTER TABLE deletion_reconciliation_marker ENABLE TRIGGER USER")


# --- Ripristino simulato da backup (SV-29) ------------------------------------------------------------------

TABELLE_ACCOUNT = (
    "account",
    "credential",
    "totp_credential",
    "auth_challenge",
    "device",
    "session",
    "offline_grant",
    "account_status_event",
)


def fotografia(owner: str, az: Azienda, account: uuid.UUID) -> dict[str, list[dict[str, Any]]]:
    """Le righe dell'account in ogni tabella collegata, come le conterrebbe un backup fatto prima."""
    foto: dict[str, list[dict[str, Any]]] = {}
    with psycopg.connect(owner, row_factory=psycopg.rows.dict_row) as c:
        _ctx(c, az)
        for t in TABELLE_ACCOUNT:
            colonna = "id" if t == "account" else "account_id"
            foto[t] = c.execute(f'SELECT * FROM "{t}" WHERE {colonna} = %s', (account,)).fetchall()  # noqa: S608
    return foto


def ripristina(owner: str, az: Azienda, foto: dict[str, list[dict[str, Any]]], con_marcatori: bool) -> None:
    """Riporta il database allo stato della fotografia, come un ripristino da backup (SIMULATO): il
    proprietario
    sospende i trigger utente (DDL, limite noto) e riscrive o reinserisce le righe. Senza `con_marcatori` il
    backup e precedente ai marcatori: la tabella dei marcatori ne e priva (un marcatore scritto dopo il
    punto di ripristino non sta nel backup)."""
    tabelle = (*TABELLE_ACCOUNT, "deletion_reconciliation_marker")
    with psycopg.connect(owner) as c:
        _ctx(c, az)
        for t in tabelle:
            c.execute(f'ALTER TABLE "{t}" DISABLE TRIGGER USER')
        for t in TABELLE_ACCOUNT:
            for r in foto[t]:
                colonne = list(r)
                assegna = ", ".join(f'"{k}" = %s' for k in colonne if k != "id")
                valori = [r[k] for k in colonne if k != "id"]
                n = c.execute(f'UPDATE "{t}" SET {assegna} WHERE id = %s', (*valori, r["id"])).rowcount  # noqa: S608
                if not n:
                    segnaposto = ", ".join(["%s"] * len(colonne))
                    nomi = ", ".join(f'"{k}"' for k in colonne)
                    c.execute(f'INSERT INTO "{t}" ({nomi}) VALUES ({segnaposto})', [r[k] for k in colonne])  # noqa: S608
        if not con_marcatori:
            c.execute("DELETE FROM deletion_reconciliation_marker")
        for t in tabelle:
            c.execute(f'ALTER TABLE "{t}" ENABLE TRIGGER USER')
