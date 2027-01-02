"""Dopo un ripristino del database a un istante passato (W-SEC-013, W-ARC-019; REQ-SEC-013; HCM-10 INF-027; HCM-14 SY-10, FT-11, ST-13,
ARCH-VAL-021; DEC-222; DoR M11 §7). Procedura del proprietario, ad accessi chiusi: la lancia `infrastructure/compose/ripristina.sh`.

Il database tornato indietro non sa che cosa e successo dopo: un account sospeso risulta attivo, un telefono rubato risulta buono, una
password cambiata torna quella vecchia. Tre passi:

- `esporta` legge dallo stato piu recente raggiungibile (il database prima dell'incidente, o recuperato fino all'ultimo WAL) l'elenco di cio
  che toglie accesso o dati. Solo id, codici, revisioni e istanti: nessun nome, email o dato di persone assistite. Porta la sua impronta.
- `riconcilia` riapplica l'elenco al database ripristinato, una transazione per azienda, tutto o niente. Dove non si sa quale permesso
  sia cambiato, l'account resta sospeso finche la Direzione non lo ricontrolla: nel dubbio si chiude.
- `verifica` dice se si puo riaprire: schema, RLS, chiavi del secondo fattore, nessuna sessione di prima.

Le sessioni si chiudono tutte con motivo `restore`, mai `admin`: il lavoro fatto senza rete da chi non ha perso l'accesso resta valido. Lo
stesso passo registra in `restore_event` il punto del ripristino, che dice ai telefoni quali registrazioni rimandare (SY-10).

Rifare `riconcilia` con lo stesso elenco non cambia niente: un'azienda gia fatta si salta. Nell'audit vanno solo conteggi."""

# ruff: noqa: E501 (SQL e frasi)
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Connection, Engine, create_engine, text

from hcm_backend import cancellazione_account, contesto, osservabilita, totp
from hcm_backend.config import Settings
from hcm_backend.db import sync_url

VERSIONE = 1
A_RIPRISTINO = "sistema.ripristino"
SEGNAPOSTO = uuid.UUID("00000000-0000-0000-0000-00000000fa11")

_ESPORTA_PER_AZIENDA = {
    "account": "SELECT a.id, a.role_code, a.status, a.auth_revision, a.email_verified_at, "
    "(SELECT max(e.recorded_at) FROM account_status_event e WHERE e.account_id = a.id) AS stato_dal FROM account a ORDER BY a.id",
    "marcatori": "SELECT subject_ref, action, recorded_at FROM deletion_reconciliation_marker WHERE subject_type = 'account' ORDER BY recorded_at, id",
    "dispositivi": "SELECT id, account_id, app_instance_id, platform, created_at, last_seen_at, revoked_at, revoked_reason, wipe_requested_at, "
    "wipe_requested_by, wipe_delivered_at, wipe_ack_at, wipe_result, wipe_pending_count FROM device WHERE revoked_at IS NOT NULL ORDER BY id",
    "sessioni_tolte": "SELECT id, revoked_at FROM session WHERE revoked_reason = 'admin' ORDER BY id",
    "blocchi_legali": "SELECT id, category, aggregate_ref, basis_ref FROM legal_hold WHERE lifted_at IS NULL ORDER BY id",
    "ripristini": "SELECT id, recovered_to, reopened_at FROM restore_event ORDER BY reopened_at, id",
}


class ErroreRipristino(Exception):
    """La procedura si ferma: messaggio per chi la esegue, senza dati personali."""


# --- esporta ------------------------------------------------------------------------------------------------------------


def _valore(v: Any) -> Any:
    if isinstance(v, datetime):
        return v.astimezone(UTC).isoformat()
    return str(v) if isinstance(v, uuid.UUID) else v


def _righe(conn: Connection, sql: str) -> list[dict[str, Any]]:
    return [{k: _valore(v) for k, v in r._mapping.items()} for r in conn.execute(text(sql))]


def _impronta(elenco: dict[str, Any]) -> str:
    corpo = {k: v for k, v in elenco.items() if k != "impronta"}
    return hashlib.sha256(json.dumps(corpo, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def esporta(engine: Engine) -> dict[str, Any]:
    with engine.begin() as conn:
        aziende = _righe(
            conn,
            f"SELECT id, status, access_revision FROM tenant WHERE id <> '{SEGNAPOSTO}' ORDER BY id",  # noqa: S608
        )
        piattaforma = _righe(conn, "SELECT id, status, auth_revision FROM platform_identity ORDER BY id")
    for a in aziende:
        with contesto.transazione(engine, uuid.UUID(a["id"])) as conn:
            for nome, sql in _ESPORTA_PER_AZIENDA.items():
                a[nome] = _righe(conn, sql)
    elenco: dict[str, Any] = {
        "versione": VERSIONE,
        "id": str(uuid.uuid4()),
        "letto": datetime.now(UTC).isoformat(),
        "piattaforma": piattaforma,
        "aziende": aziende,
    }
    return elenco | {"impronta": _impronta(elenco)}


def leggi_elenco(grezzo: str) -> dict[str, Any]:
    """Un elenco troncato o ritoccato non si usa: riaprirebbe accessi senza dirlo."""
    try:
        elenco = json.loads(grezzo)
    except ValueError:
        raise ErroreRipristino("l'elenco non si legge") from None
    if not isinstance(elenco, dict) or elenco.get("versione") != VERSIONE:
        raise ErroreRipristino("l'elenco non e di questa versione del programma")
    if elenco.get("impronta") != _impronta(elenco):
        raise ErroreRipristino("l'elenco e incompleto o modificato: l'impronta non torna")
    return elenco


# --- riconcilia ---------------------------------------------------------------------------------------------------------


@dataclass
class EsitoAzienda:
    """Che cosa e stato rifatto e che cosa resta a una persona. Solo id."""

    azienda: str
    gia_fatta: bool = False
    privacy: int = 0
    tolti: list[str] = field(default_factory=list)  # sospesi o disattivati dopo il punto: di nuovo cosi
    da_rivedere: list[str] = field(
        default_factory=list
    )  # sospesi adesso: accesso o permessi cambiati dopo il punto
    lasciati: list[str] = field(default_factory=list)  # come sopra, ma lasciati attivi da chi esegue
    dispositivi: int = 0
    sessioni_tolte: int = 0
    sessioni_chiuse: int = 0
    account_persi: list[str] = field(default_factory=list)  # creati dopo il punto
    wipe_da_rifare: list[str] = field(default_factory=list)
    blocchi_da_rifare: list[str] = field(default_factory=list)


@dataclass
class EsitoRipristino:
    punto: str
    con_elenco: bool
    aziende: list[EsitoAzienda] = field(default_factory=list)
    aziende_perse: list[str] = field(default_factory=list)
    gestori_tolti: list[str] = field(default_factory=list)
    gestori_da_rivedere: list[str] = field(default_factory=list)


_FATTO = text("SELECT EXISTS (SELECT 1 FROM restore_event WHERE id = :id)")
_ACCOUNT = text(
    "SELECT id, role_code, status, auth_revision, email_verified_at, privacy_state FROM account ORDER BY id FOR UPDATE"
)
_STATO_ACCOUNT = text(
    "UPDATE account SET status = :stato, auth_revision = GREATEST(auth_revision + 1, CAST(:rev AS bigint)), version = version + 1, "
    "updated_at = :ora WHERE id = :id"
)
_REVISIONE = text("UPDATE account SET auth_revision = :rev WHERE id = :id AND auth_revision < :rev")
_TITOLI = text(
    "UPDATE offline_grant SET revoked_at = :ora, revoked_reason = :motivo WHERE revoked_at IS NULL AND expires_at > :ora "
    "AND (account_id = :account OR device_id = :device)"
)
_DISPOSITIVI_ACCOUNT = text(
    "UPDATE device SET revoked_at = :ora, revoked_reason = 'account' WHERE account_id = :id AND revoked_at IS NULL"
)
_REVOCA_DISPOSITIVO = text(
    "UPDATE device SET revoked_at = CAST(:revoked_at AS timestamptz), revoked_reason = :revoked_reason "
    "WHERE id = :id AND revoked_at IS NULL"
)
_NUOVO_DISPOSITIVO = text(
    "INSERT INTO device (id, tenant_id, account_id, app_instance_id, platform, created_at, last_seen_at, revoked_at, revoked_reason) "
    "VALUES (:id, :t, :account_id, :app_instance_id, :platform, :created_at, :last_seen_at, :revoked_at, :revoked_reason)"
)
# Il database fa avanzare la cancellazione del telefono di un passo alla volta.
_WIPE = (
    text(
        "UPDATE device SET wipe_requested_at = CAST(:wipe_requested_at AS timestamptz), wipe_requested_by = CAST(:wipe_requested_by AS uuid) "
        "WHERE id = :id AND wipe_requested_at IS NULL AND CAST(:wipe_requested_at AS timestamptz) IS NOT NULL"
    ),
    text(
        "UPDATE device SET wipe_delivered_at = CAST(:wipe_delivered_at AS timestamptz) "
        "WHERE id = :id AND wipe_requested_at IS NOT NULL AND wipe_delivered_at IS NULL AND CAST(:wipe_delivered_at AS timestamptz) IS NOT NULL"
    ),
    text(
        "UPDATE device SET wipe_ack_at = CAST(:wipe_ack_at AS timestamptz), wipe_result = :wipe_result, wipe_pending_count = :wipe_pending_count "
        "WHERE id = :id AND wipe_delivered_at IS NOT NULL AND wipe_ack_at IS NULL AND CAST(:wipe_ack_at AS timestamptz) IS NOT NULL"
    ),
)
_SESSIONE_TOLTA = text(
    "UPDATE session SET revoked_at = CAST(:revoked_at AS timestamptz), revoked_reason = 'admin' WHERE id = :id AND revoked_at IS NULL"
)
# Chi e stato sospeso: il lavoro senza rete fatto da quel momento in poi non vale, anche se l'evento di stato e perso.
_SESSIONI_SOSPESO = text(
    "UPDATE session SET revoked_at = COALESCE(CAST(:dal AS timestamptz), :ora), revoked_reason = 'admin' "
    "WHERE account_id = :id AND revoked_at IS NULL"
)
_CHIUDI_SESSIONI = text(
    "UPDATE session SET revoked_at = :ora, revoked_reason = 'restore' WHERE revoked_at IS NULL"
)
# Link di recupero, codici e sfide emessi prima del punto: uno gia usato dopo tornerebbe buono.
_CONSUMA_SFIDE = text("UPDATE auth_challenge SET consumed_at = :ora WHERE consumed_at IS NULL")
_EVENTO = text(
    "INSERT INTO restore_event (id, tenant_id, recovered_to, reopened_at) "
    "VALUES (:id, :t, CAST(:punto AS timestamptz), CAST(:riaperto AS timestamptz)) ON CONFLICT (id) DO NOTHING"
)


def _id_evento(chiave: str, azienda: uuid.UUID) -> uuid.UUID:
    return uuid.uuid5(azienda, f"ripristino:{chiave}")


def riconcilia(
    engine: Engine,
    punto: datetime,
    elenco: dict[str, Any] | None,
    *,
    lascia_attivi: Sequence[uuid.UUID] = (),
    adesso: datetime | None = None,
) -> EsitoRipristino:
    """`engine`: la connessione del proprietario, sul database ripristinato, con l'API ferma. `elenco=None` solo per scelta di chi
    esegue: le revoche successive al punto sono perse e vanno rifatte a mano."""
    if punto.tzinfo is None:
        raise ErroreRipristino("il punto del ripristino deve avere il fuso orario")
    ora = adesso or datetime.now(UTC)
    if punto > ora:
        raise ErroreRipristino("il punto del ripristino e nel futuro")
    if elenco is not None and datetime.fromisoformat(elenco["letto"]) < punto:
        raise ErroreRipristino(
            "l'elenco e stato letto prima del punto del ripristino: non dice che cosa e successo dopo"
        )
    esito = EsitoRipristino(punto.astimezone(UTC).isoformat(), elenco is not None)
    chiave = esito.punto if elenco is None else str(elenco["id"])
    note = {uuid.UUID(a["id"]): a for a in (elenco or {"aziende": []})["aziende"]}
    with engine.begin() as conn:
        presenti = [
            r[0]
            for r in conn.execute(text("SELECT id FROM tenant WHERE id <> :s ORDER BY id"), {"s": SEGNAPOSTO})
        ]
    esito.aziende_perse = [str(i) for i in note if i not in presenti]
    for azienda in presenti:
        esito.aziende.append(
            _azienda(engine, azienda, punto, ora, chiave, note.get(azienda), frozenset(lascia_attivi))
        )
    if not presenti or not all(a.gia_fatta for a in esito.aziende):
        _piattaforma(engine, (elenco or {"piattaforma": []})["piattaforma"], ora, esito)
    return esito


def _azienda(
    engine: Engine,
    azienda: uuid.UUID,
    punto: datetime,
    ora: datetime,
    chiave: str,
    nota: dict[str, Any] | None,
    lascia: frozenset[uuid.UUID],
) -> EsitoAzienda:
    esito = EsitoAzienda(str(azienda))
    evento = _id_evento(chiave, azienda)
    with contesto.transazione(engine, azienda) as conn:
        if conn.execute(_FATTO, {"id": evento}).scalar_one():
            esito.gia_fatta = True
            return esito
    # Per prime le cancellazioni: transazione loro, ripetibile, gia provata da W-HIS-002.
    marcatori = None
    if nota is not None:
        marcatori = [
            cancellazione_account.Marcatore(
                uuid.UUID(m["subject_ref"]), m["action"], datetime.fromisoformat(m["recorded_at"])
            )
            for m in nota["marcatori"]
        ]
    esito.privacy = len(cancellazione_account.riconcilia(engine, azienda, marcatori, ora).riapplicati)
    with contesto.transazione(engine, azienda) as conn:
        if nota is not None:
            _stato_azienda(conn, azienda, nota)
            _account(conn, nota, ora, lascia, esito)
            _dispositivi(conn, azienda, nota, ora, esito)
            for s in nota["sessioni_tolte"]:
                esito.sessioni_tolte += conn.execute(_SESSIONE_TOLTA, s).rowcount
            ci_sono = {str(r[0]) for r in conn.execute(text("SELECT id FROM legal_hold"))}
            esito.blocchi_da_rifare = [
                f"{b['category']} {b['aggregate_ref']} ({b['basis_ref']})"
                for b in nota["blocchi_legali"]
                if b["id"] not in ci_sono
            ]
            for r in nota["ripristini"]:
                conn.execute(
                    _EVENTO,
                    {"id": r["id"], "t": azienda, "punto": r["recovered_to"], "riaperto": r["reopened_at"]},
                )
        esito.sessioni_chiuse = conn.execute(_CHIUDI_SESSIONI, {"ora": ora}).rowcount
        conn.execute(_CONSUMA_SFIDE, {"ora": ora})
        conn.execute(_EVENTO, {"id": evento, "t": azienda, "punto": punto, "riaperto": ora})
        conn.execute(
            cancellazione_account._AUDIT_SISTEMA,
            {
                "t": azienda,
                "azione": A_RIPRISTINO,
                "oggetto": f"ripristino:t{len(esito.tolti)}:r{len(esito.da_rivedere)}:d{esito.dispositivi}:s{esito.sessioni_chiuse}",
                "cid": osservabilita.nuovo_id(),
            },
        )
    return esito


def _stato_azienda(conn: Connection, azienda: uuid.UUID, nota: dict[str, Any]) -> None:
    p = {"t": azienda, "rev": nota["access_revision"]}
    if nota["status"] == "disattivato":
        conn.execute(
            text("UPDATE tenant SET status = 'disattivato' WHERE id = :t AND status <> 'disattivato'"), p
        )
    # Disattivata e riattivata dopo il punto: i titoli di prima restano senza valore (DEC-62).
    conn.execute(text("UPDATE tenant SET access_revision = :rev WHERE id = :t AND access_revision < :rev"), p)


def _account(
    conn: Connection, nota: dict[str, Any], ora: datetime, lascia: frozenset[uuid.UUID], esito: EsitoAzienda
) -> None:
    righe = {str(r.id): r for r in conn.execute(_ACCOUNT)}
    direzioni = {i for i, r in righe.items() if r.role_code == "direzione" and r.status == "attivo"}
    for e in nota["account"]:
        r = righe.get(e["id"])
        if r is None:
            esito.account_persi.append(e["id"])
            continue
        if r.status == "disattivato":
            continue
        p = {
            "ora": ora,
            "id": r.id,
            "rev": e["auth_revision"],
            "account": r.id,
            "device": None,
            "motivo": "account",
        }
        email = None if r.email_verified_at is None else _valore(r.email_verified_at)
        if e["status"] == "disattivato" or (e["status"] == "sospeso" and r.status != "sospeso"):
            conn.execute(_STATO_ACCOUNT, p | {"stato": e["status"]})
            conn.execute(_TITOLI, p)
            esito.sessioni_tolte += conn.execute(_SESSIONI_SOSPESO, p | {"dal": e["stato_dal"]}).rowcount
            if e["status"] == "disattivato":
                conn.execute(_DISPOSITIVI_ACCOUNT, p)
            esito.tolti.append(e["id"])
        elif e["auth_revision"] != r.auth_revision or (email is not None and e["email_verified_at"] != email):
            # Password, secondo fattore, sedi o permessi cambiati dopo il punto: quali, il database non lo sa piu.
            if r.id in lascia:
                conn.execute(_REVISIONE, p)
                esito.lasciati.append(e["id"])
            else:
                if r.status != "sospeso":
                    conn.execute(_STATO_ACCOUNT, p | {"stato": "sospeso"})
                    conn.execute(_TITOLI, p)
                esito.da_rivedere.append(e["id"])
    restano = direzioni - set(esito.tolti) - set(esito.da_rivedere)
    if nota["status"] == "attivo" and direzioni and not restano:
        dubbie = ", ".join(i for i in esito.da_rivedere if i in direzioni) or "nessuna"
        raise ErroreRipristino(
            f"azienda {esito.azienda}: nessuna Direzione resterebbe attiva. Verificare di persona chi e, poi rilanciare con "
            f"--lascia-attivo per una di queste: {dubbie}"
        )


def _dispositivi(
    conn: Connection, azienda: uuid.UUID, nota: dict[str, Any], ora: datetime, esito: EsitoAzienda
) -> None:
    account = {str(r[0]) for r in conn.execute(text("SELECT id FROM account"))}
    prima = {
        str(r.id): r
        for r in conn.execute(text("SELECT id, revoked_at, wipe_requested_at FROM device FOR UPDATE"))
    }
    for d in nota["dispositivi"]:
        if d["account_id"] not in account:
            continue  # l'account stesso non c'e piu
        r = prima.get(d["id"])
        if (
            r is None
        ):  # registrato e revocato dopo il punto: senza la riga, al ritorno il telefono sembrerebbe nuovo
            conn.execute(_NUOVO_DISPOSITIVO, d | {"t": azienda})
            esito.dispositivi += 1
        elif r.revoked_at is None:
            conn.execute(_REVOCA_DISPOSITIVO, d)
            conn.execute(_TITOLI, {"ora": ora, "motivo": "device", "account": None, "device": d["id"]})
            esito.dispositivi += 1
        if (
            d["wipe_requested_at"] is not None
            and (r is None or r.wipe_requested_at is None)
            and d["wipe_requested_by"] not in account
        ):
            esito.wipe_da_rifare.append(d["id"])
            continue
        for passo in _WIPE:
            conn.execute(passo, d)


def _piattaforma(engine: Engine, note: list[dict[str, Any]], ora: datetime, esito: EsitoRipristino) -> None:
    with engine.begin() as conn:
        righe = {
            str(r.id): r
            for r in conn.execute(text("SELECT id, status, auth_revision FROM platform_identity FOR UPDATE"))
        }
        for e in note:
            r = righe.get(e["id"])
            if r is None or r.status == "disattivato":
                continue
            if e["status"] == "disattivato":
                conn.execute(
                    text(
                        "UPDATE platform_identity SET status = 'disattivato', auth_revision = auth_revision + 1 WHERE id = :id"
                    ),
                    e,
                )
                esito.gestori_tolti.append(e["id"])
            elif e["auth_revision"] != r.auth_revision:
                esito.gestori_da_rivedere.append(e["id"])
        conn.execute(
            text("UPDATE platform_session SET revoked_at = :ora WHERE revoked_at IS NULL"), {"ora": ora}
        )


# --- verifica -----------------------------------------------------------------------------------------------------------

_SENZA_RLS = text(
    "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
    "JOIN pg_attribute a ON a.attrelid = c.oid AND a.attname = 'tenant_id' AND NOT a.attisdropped "
    "WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p') AND NOT (c.relrowsecurity AND c.relforcerowsecurity "
    "AND EXISTS (SELECT 1 FROM pg_policy p WHERE p.polrelid = c.oid)) ORDER BY 1"
)


def verifica(engine: Engine, cifratore: totp.Cifratore | None, versione_attesa: str) -> list[str]:
    """I motivi per non riaprire; lista vuota: si puo."""
    problemi: list[str] = []
    with engine.begin() as conn:
        versione = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
        if versione != versione_attesa:
            return [
                f"lo schema e {versione}, il programma aspetta {versione_attesa}: lanciare le migrazioni, poi riconcilia e verifica"
            ]
        problemi += [f"tabella senza protezione per azienda: {r[0]}" for r in conn.execute(_SENZA_RLS)]
        aziende = [
            r[0]
            for r in conn.execute(text("SELECT id FROM tenant WHERE id <> :s ORDER BY id"), {"s": SEGNAPOSTO})
        ]
        if conn.execute(
            text("SELECT EXISTS (SELECT 1 FROM platform_session WHERE revoked_at IS NULL)")
        ).scalar_one():
            problemi.append("sessioni del gestore piattaforma ancora aperte")
    for azienda in aziende:
        with contesto.transazione(engine, azienda) as conn:
            if not conn.execute(text("SELECT EXISTS (SELECT 1 FROM restore_event)")).scalar_one():
                problemi.append(f"azienda {azienda}: non riconciliata")
            aperte = conn.execute(text("SELECT count(*) FROM session WHERE revoked_at IS NULL")).scalar_one()
            if aperte:
                problemi.append(f"azienda {azienda}: {aperte} sessioni ancora aperte")
            segreti = conn.execute(
                text("SELECT account_id, encrypted_secret, key_version FROM totp_credential")
            ).all()
            illeggibili = 0
            for s in segreti:
                try:
                    if cifratore is None:
                        raise totp.ChiaveNonDisponibile
                    cifratore.decifra(bytes(s.encrypted_secret), s.key_version, azienda, s.account_id)
                except totp.ChiaveNonDisponibile:
                    illeggibili += 1
            if illeggibili:
                problemi.append(
                    f"azienda {azienda}: {illeggibili} secondi fattori su {len(segreti)} non si leggono con la chiave configurata "
                    "(HCM_TOTP_CHIAVE o HCM_TOTP_CHIAVI_PRECEDENTI)"
                )
    return problemi


# --- riga di comando ----------------------------------------------------------------------------------------------------


def racconta(e: EsitoRipristino) -> list[str]:
    righe = [f"database tornato a {e.punto}"]
    if not e.con_elenco:
        righe.append(
            "ATTENZIONE: senza elenco. Sospensioni, revoche e cancellazioni fatte dopo quel punto sono perse e vanno rifatte a mano"
        )
    for a in e.aziende:
        if a.gia_fatta:
            righe.append(f"azienda {a.azienda}: gia riconciliata")
            continue
        righe.append(
            f"azienda {a.azienda}: cancellazioni {a.privacy}, accessi tolti di nuovo {len(a.tolti)}, dispositivi {a.dispositivi}, "
            f"sessioni chiuse {a.sessioni_chiuse + a.sessioni_tolte}"
        )
        for titolo, voci in (
            ("account sospesi, la Direzione li ricontrolla prima di riattivarli", a.da_rivedere),
            ("account lasciati attivi da chi esegue", a.lasciati),
            ("account creati dopo il punto, da rifare", a.account_persi),
            ("telefoni da cancellare, richiesta da rifare", a.wipe_da_rifare),
            ("blocchi legali da rifare PRIMA della conservazione", a.blocchi_da_rifare),
        ):
            righe += [f"  {titolo}: {v}" for v in voci]
    righe += [f"azienda creata dopo il punto, da rifare: {i}" for i in e.aziende_perse]
    righe += [f"gestore piattaforma disattivato di nuovo: {i}" for i in e.gestori_tolti]
    righe += [
        f"gestore piattaforma con accesso cambiato dopo il punto, cambiare subito la password: {i}"
        for i in e.gestori_da_rivedere
    ]
    return righe


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Dopo un ripristino del database (HCM-10 INF-027)")
    azioni = parser.add_subparsers(dest="azione", required=True)
    azioni.add_parser("esporta", help="scrive sull'uscita l'elenco di cio che toglie accesso o dati")
    r = azioni.add_parser("riconcilia", help="legge l'elenco dall'ingresso e lo riapplica")
    r.add_argument(
        "--punto", required=True, type=datetime.fromisoformat, help="istante del ripristino, con il fuso"
    )
    r.add_argument("--senza-elenco", action="store_true", help="le revoche successive al punto sono perse")
    r.add_argument(
        "--lascia-attivo",
        action="append",
        default=[],
        type=uuid.UUID,
        help="id di un account da non sospendere",
    )
    azioni.add_parser("verifica", help="dice se si puo riaprire")
    args = parser.parse_args(argv)
    url = Settings.from_env().database_url
    if not url:
        parser.error("HCM_DATABASE_URL non impostata")
    engine = create_engine(sync_url(url), hide_parameters=True)
    try:
        if args.azione == "esporta":
            json.dump(esporta(engine), sys.stdout, sort_keys=True)
            return 0
        if args.azione == "riconcilia":
            elenco = None if args.senza_elenco else leggi_elenco(sys.stdin.read())
            print(
                "\n".join(racconta(riconcilia(engine, args.punto, elenco, lascia_attivi=args.lascia_attivo)))
            )
            return 0
        s = Settings.from_env()
        cifratore = totp.Cifratore(s.totp_chiave, s.totp_chiavi_precedenti) if s.totp_chiave else None
        problemi = verifica(engine, cifratore, testa())
        print("\n".join(f"NON RIAPRIRE: {p}" for p in problemi) or "verifica superata: si puo riaprire")
        return 3 if problemi else 0
    except ErroreRipristino as exc:
        print(f"ERRORE: {exc}", file=sys.stderr)
        return 2
    finally:
        engine.dispose()


def testa() -> str:
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    from hcm_backend.migrate import MIGRATIONS

    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS))
    return str(ScriptDirectory.from_config(cfg).get_current_head())


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(main())
