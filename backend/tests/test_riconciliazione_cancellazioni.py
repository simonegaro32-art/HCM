"""Riconciliazione dopo un ripristino (W-HIS-002; SV-29, INF-027 passo 4): un dato cancellato non ricompare.

Il ripristino da backup NON esiste in M03: lo si SIMULA riportando le righe dell'account allo stato di una
fotografia presa prima dell'anonimizzazione (e, se serve, senza i marcatori scritti dopo). La riconciliazione
(`cancellazione_account.riconcilia`) e quella vera, eseguita con la connessione del proprietario della
procedura di ripristino; le credenziali le toglie il passo di `hcm_retention` (DEC-48), qui eseguito dopo.
Dati sintetici. Residuo dichiarato: backup, WAL e copie reali sono di M12.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from sqlalchemy import Engine, create_engine

from hcm_backend import cancellazione_account as ca
from hcm_backend import conservazione, db, migrate, realtime
from hcm_backend.account import ServizioAccount
from hcm_backend.audit import RegistroAuditDb
from hcm_backend.autenticazione import chiave_username, normalizza_codice
from hcm_backend.db import sync_url
from hcm_backend.recupero import _chiave_email
from tests import conservazione_ambiente as amb
from tests import privacy_ambiente as pa
from tests.account_ambiente import Azienda, azienda_nuova, inserisci, svuota_rettifiche_di_prova
from tests.auth_ambiente import Banco
from tests.test_migrazione_0017 import come

pytestmark = pytest.mark.db


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    amb.svuota_conservazione_di_prova(owner_dsn)
    pa.svuota_privacy_di_prova(owner_dsn)
    svuota_rettifiche_di_prova(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture(scope="module")
def ripristino(schema: str) -> Iterator[Engine]:
    """La connessione del proprietario della procedura di ripristino (non un ruolo applicativo)."""
    engine = create_engine(sync_url(schema), hide_parameters=True)
    yield engine
    engine.dispose()


@pytest.fixture(scope="module")
def retention(retention_dsn: str) -> Iterator[Engine]:
    engine = create_engine(sync_url(retention_dsn), hide_parameters=True)
    yield engine
    engine.dispose()


def anonimizza(
    schema: str, app_dsn: str, az: Azienda, d: uuid.UUID, o: uuid.UUID, azione: str = "anonimizza"
) -> None:
    """La richiesta vera (parte sincrona, ruolo applicativo) sul servizio di dominio."""

    async def esegui() -> None:
        engine = db.make_engine(app_dsn)
        try:
            servizio = ca.ServizioCancellazioneAccount(ServizioAccount(engine, RegistroAuditDb(engine)))
            sessione = realtime.Sessione(uuid.uuid4().hex, az.id, d, 1, da_ticket=False)
            with come(schema, az.id) as c:
                versione = c.execute("SELECT version FROM account WHERE id = %s", (o,)).fetchone()
            assert versione is not None
            richiesta = ca.RichiestaPrivacyAccount(reason_code="richiesta_interessato")
            funzione = servizio.anonimizza if azione == "anonimizza" else servizio.limita
            await funzione(sessione, o, richiesta, int(versione[0]))
        finally:
            await engine.dispose()

    asyncio.run(esegui())


def mondo(schema: str) -> tuple[Azienda, uuid.UUID, uuid.UUID, pa.Dati]:
    az = azienda_nuova(schema)
    d = inserisci(schema, az, "direzione", [az.s1])
    o = inserisci(schema, az, "operatore", [az.s1])
    return az, d, o, pa.popola(schema, az, o)


def stato(schema: str, az: Azienda, o: uuid.UUID) -> tuple[str, str]:
    with come(schema, az.id) as c:
        r = c.execute("SELECT status, privacy_state FROM account WHERE id = %s", (o,)).fetchone()
    assert r is not None
    return r[0], r[1]


def attive(schema: str, az: Azienda, o: uuid.UUID) -> int:
    with come(schema, az.id) as c:
        r = c.execute(
            "SELECT count(*) FROM session WHERE account_id = %s AND revoked_at IS NULL", (o,)
        ).fetchone()
    assert r is not None
    return int(r[0])


def test_dopo_il_ripristino_il_dato_ricompare_e_la_riconciliazione_lo_anonimizza_di_nuovo(
    schema: str, app_dsn: str, ripristino: Engine, retention: Engine
) -> None:
    az, d, o, dati = mondo(schema)
    foto = pa.fotografia(schema, az, o)
    anonimizza(schema, app_dsn, az, d, o)
    assert conservazione.completa_anonimizzazioni(retention, az.id) == 1
    assert pa.residui(schema, dati.valori) == []
    esportati = ca.marcatori(ripristino, az.id)  # copiati FUORI dal backup
    assert [(m.account_id, m.azione) for m in esportati] == [(o, "anonimizza")]
    # il ripristino da un backup precedente, senza i marcatori scritti dopo
    pa.ripristina(schema, az, foto, con_marcatori=False)
    assert pa.residui(schema, [dati.username, dati.nome, dati.email])  # il dato cancellato e ricomparso
    assert stato(schema, az, o) == ("attivo", "normale") and attive(schema, az, o) == 2
    assert ca.marcatori(ripristino, az.id) == []  # e il database da solo non ne sa nulla
    # con la copia tornano anche i suoi dati personali dell'hub (bozze, viste, disposizione, presenza)
    with come(schema, az.id) as c:
        chi = {"t": az.id, "s": az.s1, "a": o}
        for tabella, colonne, valori in (
            ("personal_draft", "draft_kind, body", "'nuova_richiesta', '{}'"),
            ("saved_view", "section, label, filter_spec, column_spec, sort_spec", "'visite', 'Mia', '{}', '[]', '{}'"),  # noqa: E501
            ("dashboard_preference", "layout_spec", "'[]'"),
            ("edit_presence", "aggregate_type, aggregate_id, opened_at, expires_at", "'visita', %(a)s, now(), now() + interval '1 minute'"),  # noqa: E501
        ):  # fmt: skip
            c.execute(
                f"INSERT INTO {tabella} (tenant_id, site_id, account_id, {colonne}) VALUES (%(t)s, %(s)s, %(a)s, {valori})",  # noqa: E501, S608
                chi,
            )
    # la riconciliazione con i marcatori esterni lo riapplica prima di riaprire gli accessi
    esito = ca.riconcilia(ripristino, az.id, esportati)
    assert esito.riapplicati == [o] and esito.gia_a_posto == 0 and esito.assenti == 0
    assert pa.residui(schema, [dati.username, dati.nome, dati.etichetta]) == []  # la parte sincrona
    assert stato(schema, az, o) == ("disattivato", "anonimizzato") and attive(schema, az, o) == 0
    with come(schema, az.id) as c:
        for tabella in ("personal_draft", "saved_view", "dashboard_preference", "edit_presence"):
            assert c.execute(f"SELECT count(*) FROM {tabella}").fetchone() == (0,)  # noqa: S608
    with come(schema, az.id) as c:  # credenziali ancora li (inutilizzabili: account disattivato), come prima
        assert c.execute("SELECT count(*) FROM credential WHERE account_id = %s", (o,)).fetchone() == (1,)
    assert conservazione.completa_anonimizzazioni(retention, az.id) == 1  # il passo di hcm_retention
    assert pa.residui(schema, dati.valori) == []
    with come(schema, az.id) as c:
        assert c.execute("SELECT count(*) FROM credential WHERE account_id = %s", (o,)).fetchone() == (0,)
        assert c.execute("SELECT count(*) FROM totp_credential WHERE account_id = %s", (o,)).fetchone() == (
            0,
        )
        assert c.execute(  # il marcatore e tornato
            "SELECT subject_ref, action FROM deletion_reconciliation_marker"
        ).fetchall() == [(o, "anonimizza")]
        audit = c.execute(
            "SELECT actor_kind, action_code, object_code, target_ref, subject_account_ref "
            "FROM security_audit_event "
            "WHERE action_code = 'privacy.riconciliazione'"
        ).fetchall()
    assert audit == [("sistema", "privacy.riconciliazione", "account:r1:p0:x0", None, None)]  # solo conteggi
    # idempotente: un secondo passaggio non cambia nulla
    ancora = ca.riconcilia(ripristino, az.id)
    assert ancora.riapplicati == [] and ancora.gia_a_posto == 1 and ancora.assenti == 0
    assert stato(schema, az, o) == ("disattivato", "anonimizzato")


def test_con_i_marcatori_nel_database_non_servono_quelli_esterni(
    schema: str, app_dsn: str, ripristino: Engine, retention: Engine
) -> None:
    az, d, o, dati = mondo(schema)
    foto = pa.fotografia(schema, az, o)
    anonimizza(schema, app_dsn, az, d, o)
    pa.ripristina(schema, az, foto, con_marcatori=True)  # un backup che contiene gia il marcatore
    assert pa.residui(schema, [dati.username])
    assert ca.riconcilia(ripristino, az.id).riapplicati == [o]
    conservazione.completa_anonimizzazioni(retention, az.id)
    assert pa.residui(schema, dati.valori) == []


def test_la_limitazione_si_riapplica_e_l_anonimizzazione_ha_la_precedenza(
    schema: str, app_dsn: str, ripristino: Engine, retention: Engine
) -> None:
    az, d, o, dati = mondo(schema)
    solo_limitato = inserisci(schema, az, "operatore", [az.s1])
    foto = pa.fotografia(schema, az, o)
    foto_l = pa.fotografia(schema, az, solo_limitato)
    anonimizza(schema, app_dsn, az, d, o, "limita")
    anonimizza(schema, app_dsn, az, d, o)  # prima limitato, poi anonimizzato: due marcatori
    anonimizza(schema, app_dsn, az, d, solo_limitato, "limita")
    esportati = ca.marcatori(ripristino, az.id)
    assert sorted((m.azione) for m in esportati) == ["anonimizza", "limita", "limita"]
    pa.ripristina(schema, az, foto, con_marcatori=False)
    pa.ripristina(schema, az, foto_l, con_marcatori=False)
    assert stato(schema, az, solo_limitato) == ("attivo", "normale")
    esito = ca.riconcilia(ripristino, az.id, list(reversed(esportati)))  # l'ordine di arrivo non conta
    assert (
        sorted(esito.riapplicati) == sorted([o, solo_limitato]) and esito.gia_a_posto == 1
    )  # la `limita` di o
    assert stato(schema, az, o) == ("disattivato", "anonimizzato")
    assert stato(schema, az, solo_limitato) == ("sospeso", "limitato")
    conservazione.completa_anonimizzazioni(retention, az.id)
    assert pa.residui(schema, dati.valori) == []
    assert attive(schema, az, solo_limitato) == 0


def test_marcatore_di_un_account_assente_o_di_un_altra_azienda_non_tocca_nulla(
    schema: str, app_dsn: str, ripristino: Engine
) -> None:
    a, da, oa, dati_a = mondo(schema)
    b, db_, ob, dati_b = mondo(schema)
    assert da != db_ and oa != ob
    # account creato dopo il punto di ripristino: nel database ripristinato non esiste
    fantasma = ca.Marcatore(uuid.uuid4(), "anonimizza", datetime.now(UTC))
    esito = ca.riconcilia(ripristino, a.id, [fantasma])
    assert esito.riapplicati == [] and esito.assenti == 1
    # un marcatore dell'azienda A non puo agire sull'azienda B (contesto B, id di A) e viceversa
    ca_a = ca.Marcatore(oa, "anonimizza", datetime.now(UTC))
    esito = ca.riconcilia(ripristino, b.id, [ca_a])
    assert esito.riapplicati == [] and esito.assenti == 1
    assert stato(schema, a, oa) == ("attivo", "normale") and stato(schema, b, ob) == ("attivo", "normale")
    assert pa.residui(schema, [dati_a.username, dati_b.username])
    # positivo: nel contesto giusto vale
    assert ca.riconcilia(ripristino, a.id, [ca_a]).riapplicati == [oa]
    assert stato(schema, b, ob) == ("attivo", "normale")
    with pytest.raises(ValueError, match="azione"):
        ca.riconcilia(ripristino, a.id, [ca.Marcatore(oa, "cancella", datetime.now(UTC))])
    with pytest.raises(ValueError, match="fuso"):
        ca.riconcilia(ripristino, a.id, [], adesso=datetime.now(UTC).replace(tzinfo=None))


def test_la_riconciliazione_e_tutto_o_niente_per_azienda(
    schema: str, app_dsn: str, ripristino: Engine
) -> None:
    az, d, o, _ = mondo(schema)
    foto = pa.fotografia(schema, az, o)
    anonimizza(schema, app_dsn, az, d, o)
    esportati = ca.marcatori(ripristino, az.id)
    pa.ripristina(schema, az, foto, con_marcatori=False)
    with pytest.raises(
        ValueError, match="azione"
    ):  # secondo marcatore malformato: il primo non resta applicato
        ca.riconcilia(ripristino, az.id, [*esportati, ca.Marcatore(o, "cancella", datetime.now(UTC))])
    assert stato(schema, az, o) == ("attivo", "normale")
    assert ca.riconcilia(ripristino, az.id, esportati).riapplicati == [o]  # positivo


def test_nessun_ruolo_applicativo_puo_riconciliare(
    schema: str, app_dsn: str, retention_dsn: str, maint_dsn: str
) -> None:
    """Senza funzioni definer la riconciliazione e un atto del proprietario: i ruoli applicativi, con la
    stessa procedura, sono fermati dai privilegi e dai trigger (nessun attore Direzione)."""
    az, _, o, _ = mondo(schema)
    marcatore = ca.Marcatore(o, "anonimizza", datetime.now(UTC))
    for dsn in (app_dsn, retention_dsn, maint_dsn):
        engine = create_engine(sync_url(dsn), hide_parameters=True)
        try:
            with pytest.raises(Exception, match=r"."):
                ca.riconcilia(engine, az.id, [marcatore])
        finally:
            engine.dispose()
    assert stato(schema, az, o) == ("attivo", "normale")
    proprietario = create_engine(sync_url(schema), hide_parameters=True)  # positivo: il proprietario
    try:
        assert ca.riconcilia(proprietario, az.id, [marcatore]).riapplicati == [o]
    finally:
        proprietario.dispose()


def _contatori(schema: str, az: Azienda, banco: Banco, dati: pa.Dati) -> list[bytes]:
    """Due contatori di tentativi legati a username ed email di `dati` (come li crea il login)."""
    engine = db.make_engine(schema)
    try:
        auth = banco.servizio(engine)
        with come(schema, az.id) as c:
            codice = c.execute("SELECT code FROM tenant WHERE id = %s", (az.id,)).fetchone()
            assert codice is not None
            cod = normalizza_codice(codice[0])
            assert cod is not None
            chiavi = [
                auth.chiave("account", chiave_username(dati.username)),
                auth.chiave("recovery_key", f"{cod}/{_chiave_email(dati.email)}"),
            ]
            for kind, k in zip(("account", "recovery_key"), chiavi, strict=True):
                c.execute(
                    "INSERT INTO auth_throttle (tenant_id, kind, key_digest, failures, window_start, "
                    "updated_at) VALUES (%s, %s, %s, 1, now(), now())",
                    (az.id, kind, k),
                )
    finally:
        asyncio.run(engine.dispose())
    return chiavi


def test_la_riconciliazione_ruota_anche_le_chiavi_dei_contatori(
    schema: str, app_dsn: str, ripristino: Engine, retention: Engine
) -> None:
    banco = Banco(schema, app_dsn)
    az, d, o, dati = mondo(schema)
    chiavi = _contatori(schema, az, banco, dati)
    foto = pa.fotografia(schema, az, o)
    anonimizza(schema, app_dsn, az, d, o)
    pa.ripristina(schema, az, foto, con_marcatori=True)
    engine = db.make_engine(schema)
    try:
        auth = banco.servizio(engine)
        # senza il servizio (nessun segreto) le chiavi restano: residuo dichiarato, qui documentato
        assert pa.residui(schema, [], digest=chiavi) != []
        assert ca.riconcilia(ripristino, az.id, auth=auth).riapplicati == [o]
    finally:
        asyncio.run(engine.dispose())
    conservazione.completa_anonimizzazioni(retention, az.id)
    assert pa.residui(schema, dati.valori, digest=chiavi) == []
    with come(schema, az.id) as c:  # i contatori restano, con chiavi casuali
        assert c.execute(
            "SELECT count(*) FROM auth_throttle WHERE kind IN ('account', 'recovery_key')"
        ).fetchone() == (2,)


def test_senza_il_servizio_di_autenticazione_le_chiavi_dei_contatori_restano(
    schema: str, app_dsn: str, ripristino: Engine, retention: Engine
) -> None:
    banco = Banco(schema, app_dsn)
    az, d, o, dati = mondo(schema)
    chiavi = _contatori(schema, az, banco, dati)
    foto = pa.fotografia(schema, az, o)
    anonimizza(schema, app_dsn, az, d, o)
    pa.ripristina(schema, az, foto, con_marcatori=True)
    assert ca.riconcilia(ripristino, az.id).riapplicati == [o]
    conservazione.completa_anonimizzazioni(retention, az.id)
    assert pa.residui(schema, dati.valori) == []
    assert {r[0] for r in pa.residui(schema, [], digest=chiavi)} == {"auth_throttle"}  # residuo noto
