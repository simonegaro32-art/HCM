"""Job `retention.applica` (W-SEC-008; CA-SEC-008-01, SEC-POL-016/017, DAT-017/018/019).

Ruoli reali: il job usa la connessione di `hcm_retention` (DEC-48), il controllo legge col ruolo applicativo.
Regole FINTE e dati sintetici (TBD-13). Ogni prova negativa ha il suo controllo positivo.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from datetime import timedelta

import psycopg
import pytest
import structlog
from sqlalchemy import Engine, create_engine
from sqlalchemy.exc import OperationalError

from hcm_backend import conservazione, migrate, osservabilita
from hcm_backend.conservazione import ErroreConservazione
from hcm_backend.db import sync_url
from tests import conservazione_ambiente as amb
from tests import privacy_ambiente as pa
from tests.account_ambiente import Azienda, azienda_nuova, inserisci, svuota_rettifiche_di_prova
from tests.conservazione_ambiente import ORA, RECENTE, SCADUTO
from tests.test_migrazione_0017 import come

pytestmark = pytest.mark.db
STORICO = "operational_history_event"
AUDIT = "security_audit_event"
ALERT = "security_alert"


@pytest.fixture(autouse=True)
def _log_ripristinato() -> Iterator[None]:
    yield
    structlog.reset_defaults()  # una configurazione che punta all'uscita catturata si chiude con il test


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    amb.svuota_conservazione_di_prova(owner_dsn)
    svuota_rettifiche_di_prova(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture(scope="module")
def motore(schema: str, retention_dsn: str) -> Iterator[Engine]:
    del schema
    engine = create_engine(sync_url(retention_dsn), hide_parameters=True)
    yield engine
    engine.dispose()


def _azienda(schema: str) -> tuple[Azienda, uuid.UUID]:
    a = azienda_nuova(schema)
    return a, inserisci(schema, a, "direzione", [a.s1])


def test_le_tre_righe_del_ca_con_il_ruolo_di_conservazione(
    schema: str, app_dsn: str, motore: Engine, capsys: pytest.CaptureFixture[str]
) -> None:
    a, d = _azienda(schema)
    amb.regola(schema, a.id, "storico_operativo", "cancella")
    amb.regola(schema, a.id, "audit_sicurezza", "anonimizza")
    # riga 1: scaduto -> cancellato (anche con la sua rettifica, tutta scaduta)
    scaduto = amb.storico(schema, a.id, a.s1, d, SCADUTO)
    scaduto_rett = amb.storico(schema, a.id, a.s1, d, SCADUTO, corregge=scaduto)
    # riga 2: vincolato (blocco circoscritto) -> conservato; piu un recente e un gruppo con rettifica recente
    aggregato_bloccato = uuid.uuid4()
    vincolato = amb.storico(schema, a.id, a.s1, d, SCADUTO, aggregato=aggregato_bloccato)
    amb.blocco(schema, a.id, "storico_operativo", aggregato_bloccato, d)
    recente = amb.storico(schema, a.id, a.s1, d, RECENTE)
    vecchio_rett_recente = amb.storico(schema, a.id, a.s1, d, SCADUTO)
    rett_recente = amb.storico(schema, a.id, a.s1, d, RECENTE, corregge=vecchio_rett_recente)
    # riga 3: utile -> anonimizzato in modo irreversibile (audit); piu uno dietro avviso aperto e uno recente
    attore, bersaglio = uuid.uuid4(), uuid.uuid4()
    utile = amb.audit(schema, a.id, SCADUTO, attore=attore, bersaglio=bersaglio)
    con_avviso = amb.audit(schema, a.id, SCADUTO, attore=attore)
    amb.avviso(schema, a.id, con_avviso, d)
    audit_recente = amb.audit(schema, a.id, RECENTE, attore=attore)
    bloccato_audit = amb.audit(schema, a.id, SCADUTO, attore=uuid.uuid4(), bersaglio=aggregato_bloccato)
    amb.blocco(schema, a.id, "audit_sicurezza", aggregato_bloccato, d)
    osservabilita.configura("retention-test")

    esito = conservazione.applica(motore, a.id, ORA)

    storico_atteso = {vincolato, recente, vecchio_rett_recente, rett_recente}
    assert amb.esistono(app_dsn, a.id, STORICO, [scaduto, scaduto_rett, *storico_atteso]) == storico_atteso
    assert esito.per_categoria["storico_operativo"].cancellati == 2
    # audit: l'evento utile resta ma senza riferimenti (NULL: nessun hash, nessuno pseudonimo)
    with come(app_dsn, a.id) as c:
        riga = c.execute(
            "SELECT actor_kind, actor_ref, target_ref, subject_account_ref, scope_site_id, correlation_id, "
            "action_code, outcome, attore_verificato FROM security_audit_event WHERE id = %s",
            (utile,),
        ).fetchone()
        assert riga == ("anonimo", None, None, None, None, "anonimizzato", "account.read", "consentito", True)
        testo = json.dumps(
            c.execute("SELECT to_jsonb(e) FROM security_audit_event e WHERE e.id = %s", (utile,)).fetchone()[
                0
            ]  # type: ignore[index]
        )
        assert str(attore) not in testo and str(bersaglio) not in testo
        # gli altri eventi non cambiano: dietro un avviso aperto, recente, sotto blocco
        for intatto, rif in ((con_avviso, attore), (audit_recente, attore), (bloccato_audit, None)):
            r = c.execute(
                "SELECT actor_kind, actor_ref, correlation_id FROM security_audit_event WHERE id = %s",
                (intatto,),
            ).fetchone()
            assert r is not None and r[0] == "account" and r[2] != "anonimizzato"
            assert rif is None or r[1] == rif
        # audit senza copie inutili: un evento per categoria con solo conteggi, nessun id
        eventi = c.execute(
            "SELECT actor_kind, actor_ref, object_code, outcome, target_ref, subject_account_ref "
            "FROM security_audit_event WHERE action_code = 'retention.applicata' ORDER BY object_code"
        ).fetchall()
    assert eventi == [
        ("sistema", None, "audit_sicurezza:c0:a1:k2", "consentito", None, None),
        ("sistema", None, "storico_operativo:c2:a0:k3", "consentito", None, None),
    ]
    assert esito.per_categoria["audit_sicurezza"].anonimizzati == 1
    # nessun dato cancellato o anonimizzato nei log: solo categoria, conteggi e classe dell'errore
    uscita = capsys.readouterr().out
    assert "retention.applicata" in uscita
    for riservato in (scaduto, scaduto_rett, utile, attore, bersaglio, aggregato_bloccato):
        assert str(riservato) not in uscita
    # idempotente: una seconda esecuzione non cambia nulla e non scrive altri eventi
    again = conservazione.applica(motore, a.id, ORA)
    assert again.per_categoria["storico_operativo"].cancellati == 0
    assert again.per_categoria["audit_sicurezza"].anonimizzati == 0
    with come(app_dsn, a.id) as c:
        n_eventi = c.execute(
            f"SELECT count(*) FROM {AUDIT} WHERE action_code = 'retention.applicata'"  # noqa: S608
        ).fetchone()
        assert n_eventi == (2,)


def test_cancella_audit_con_avvisi_risolti_mai_con_avvisi_aperti(
    schema: str, app_dsn: str, motore: Engine
) -> None:
    a, d = _azienda(schema)
    amb.regola(schema, a.id, "audit_sicurezza", "cancella")
    risolto = amb.audit(schema, a.id, SCADUTO)
    avviso_risolto = amb.avviso(schema, a.id, risolto, d, risolto=True)
    aperto = amb.audit(schema, a.id, SCADUTO)
    avviso_aperto = amb.avviso(schema, a.id, aperto, d)
    semplice = amb.audit(schema, a.id, SCADUTO)
    esito = conservazione.applica(motore, a.id, ORA)
    assert amb.esistono(app_dsn, a.id, AUDIT, [risolto, aperto, semplice]) == {aperto}
    assert amb.esistono(app_dsn, a.id, ALERT, [avviso_risolto, avviso_aperto]) == {avviso_aperto}
    assert esito.per_categoria["audit_sicurezza"].cancellati == 2


def test_senza_regola_nulla_si_cancella_ne_si_anonimizza(schema: str, app_dsn: str, motore: Engine) -> None:
    a, d = _azienda(schema)
    s = amb.storico(schema, a.id, a.s1, d, SCADUTO)
    e = amb.audit(schema, a.id, SCADUTO, attore=d)
    esito = conservazione.applica(motore, a.id, ORA)
    assert amb.esistono(app_dsn, a.id, STORICO, [s]) == {s}
    with come(app_dsn, a.id) as c:
        assert c.execute(f"SELECT actor_ref FROM {AUDIT} WHERE id = %s", (e,)).fetchone() == (d,)  # noqa: S608
        n_eventi = c.execute(
            f"SELECT count(*) FROM {AUDIT} WHERE action_code = 'retention.applicata'"  # noqa: S608
        ).fetchone()
        assert n_eventi == (0,)
    assert all(c.cancellati == c.anonimizzati == 0 for c in esito.per_categoria.values())
    # controllo positivo: con una regola della categoria quello stesso record si cancella
    amb.regola(schema, a.id, "storico_operativo", "cancella")
    conservazione.applica(motore, a.id, ORA)
    assert amb.esistono(app_dsn, a.id, STORICO, [s]) == set()
    # una regola di un'altra categoria non estende la cancellazione all'audit
    with come(app_dsn, a.id) as c:
        assert c.execute(f"SELECT actor_ref FROM {AUDIT} WHERE id = %s", (e,)).fetchone() == (d,)  # noqa: S608


def test_il_job_non_tocca_un_altra_azienda_e_i_blocchi_non_viaggiano(
    schema: str, app_dsn: str, retention_dsn: str, motore: Engine
) -> None:
    a, da = _azienda(schema)
    b, db = _azienda(schema)
    comune = uuid.uuid4()  # stesso riferimento in due aziende: il blocco di A non vale per B
    sa = amb.storico(schema, a.id, a.s1, da, SCADUTO, aggregato=comune)
    sb = amb.storico(schema, b.id, b.s1, db, SCADUTO, aggregato=comune)
    amb.blocco(schema, a.id, "storico_operativo", comune, da)
    amb.regola(schema, a.id, "storico_operativo", "cancella")
    amb.regola(schema, b.id, "storico_operativo", "cancella")
    conservazione.applica(motore, b.id, ORA)  # solo B
    assert amb.esistono(app_dsn, b.id, STORICO, [sb]) == set(), "il blocco di A non protegge B"
    assert amb.esistono(app_dsn, a.id, STORICO, [sa]) == {sa}, "il job di B non tocca A"
    conservazione.applica(motore, a.id, ORA)
    assert amb.esistono(app_dsn, a.id, STORICO, [sa]) == {sa}, "con il blocco di A, A conserva"
    # a livello di database: col contesto di A non si cancella nulla di B, e senza contesto non si vede nulla
    sb2 = amb.storico(schema, b.id, b.s1, db, SCADUTO)
    pa.popola(schema, a, da)  # credenziali, sfide e note di stato in A e in B
    ob = inserisci(schema, b, "operatore", [b.s1])
    pa.popola(schema, b, ob)
    with psycopg.connect(retention_dsn) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(a.id),))
        assert c.execute(f"DELETE FROM {STORICO} WHERE tenant_id = %s", (b.id,)).rowcount == 0  # noqa: S608
        c.execute("SELECT set_config('hcm.tenant_id', '', true)")
        assert c.execute(f"SELECT count(*) FROM {STORICO}").fetchone() == (0,)  # noqa: S608
        assert c.execute(f"DELETE FROM {STORICO}").rowcount == 0  # noqa: S608
        # senza contesto non vede nessun account (RLS), anche se dalla 0023 legge alcune colonne
        assert c.execute("SELECT count(*) FROM account").fetchone() == (0,)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):  # nessun privilegio sul resto
            c.execute("SELECT count(*) FROM session")
    # credenziali, sfide, eventi: senza contesto zero righe (RLS fail closed), col contesto di A mai B
    tabelle = ("credential", "auth_challenge", "account_status_event")
    with psycopg.connect(retention_dsn) as c:
        c.execute("SELECT set_config('hcm.tenant_id', '', true)")
        for t in tabelle:
            assert c.execute(f"SELECT count(*) FROM {t}").fetchone() == (0,), t  # noqa: S608
    with psycopg.connect(retention_dsn) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(a.id),))
        for t in tabelle:
            assert c.execute(f"SELECT count(*) FROM {t} WHERE tenant_id = %s", (b.id,)).fetchone() == (  # noqa: S608
                0,
            ), t
            assert c.execute(f"SELECT count(*) FROM {t} WHERE account_id = %s", (ob,)).fetchone() == (  # noqa: S608
                0,
            ), t
        assert c.execute("SELECT count(*) FROM account WHERE tenant_id = %s", (b.id,)).fetchone() == (0,)
        for t in tabelle:  # controllo positivo: le righe di A si vedono, la sonda non e cieca
            n = c.execute(f"SELECT count(*) FROM {t} WHERE tenant_id = %s", (a.id,)).fetchone()  # noqa: S608
            assert n is not None and n[0] >= 1, t
        assert c.execute("SELECT count(*) FROM account WHERE tenant_id = %s", (a.id,)).fetchone() == (1,)
    assert amb.esistono(app_dsn, b.id, STORICO, [sb2]) == {sb2}


def test_blocco_revocato_non_protegge_piu(schema: str, app_dsn: str, motore: Engine) -> None:
    a, d = _azienda(schema)
    amb.regola(schema, a.id, "storico_operativo", "cancella")
    rif = uuid.uuid4()
    s = amb.storico(schema, a.id, a.s1, d, SCADUTO, aggregato=rif)
    hold = amb.blocco(schema, a.id, "storico_operativo", rif, d)
    conservazione.applica(motore, a.id, ORA)
    assert amb.esistono(app_dsn, a.id, STORICO, [s]) == {s}
    amb.revoca_blocco(schema, a.id, hold, d)
    conservazione.applica(motore, a.id, ORA)
    assert amb.esistono(app_dsn, a.id, STORICO, [s]) == set()


def test_lotti_senza_fame_dei_record_conservati(schema: str, app_dsn: str, motore: Engine) -> None:
    a, d = _azienda(schema)
    amb.regola(schema, a.id, "storico_operativo", "cancella")
    bloccati = []
    for _ in range(3):  # i piu vecchi sono sotto blocco: non devono impedire di arrivare agli altri
        rif = uuid.uuid4()
        bloccati.append(amb.storico(schema, a.id, a.s1, d, SCADUTO - timedelta(days=100), aggregato=rif))
        amb.blocco(schema, a.id, "storico_operativo", rif, d)
    da_cancellare = [amb.storico(schema, a.id, a.s1, d, SCADUTO) for _ in range(5)]
    esito = conservazione.applica(motore, a.id, ORA, lotto=2)
    assert amb.esistono(app_dsn, a.id, STORICO, bloccati + da_cancellare) == set(bloccati)
    assert esito.per_categoria["storico_operativo"].cancellati == 5
    with come(app_dsn, a.id) as c:  # un evento di audit per lotto che ha cambiato qualcosa
        righe = c.execute(
            f"SELECT object_code FROM {AUDIT} WHERE action_code = 'retention.applicata' ORDER BY occurred_at"  # noqa: S608
        ).fetchall()
    assert sorted(r[0] for r in righe) == ["storico_operativo:c1:a0:k1", "storico_operativo:c2:a0:k0",
                                           "storico_operativo:c2:a0:k0"]  # fmt: skip


def test_se_l_audit_fallisce_la_cancellazione_torna_indietro(
    schema: str, app_dsn: str, motore: Engine
) -> None:
    a, d = _azienda(schema)
    amb.regola(schema, a.id, "storico_operativo", "cancella")
    s = amb.storico(schema, a.id, a.s1, d, SCADUTO)
    with psycopg.connect(schema, autocommit=True) as c:
        c.execute(f"REVOKE INSERT ON {AUDIT} FROM hcm_retention")
    try:
        with pytest.raises(Exception, match="permission denied"):
            conservazione.applica(motore, a.id, ORA)
        assert amb.esistono(app_dsn, a.id, STORICO, [s]) == {s}, "la cancellazione e tornata indietro"
    finally:
        mig = __import__("importlib").import_module("hcm_backend.migrations.versions.0021_conservazione")
        with psycopg.connect(schema, autocommit=True) as c:
            c.execute(f"GRANT INSERT ({mig.INSERT_EVENTO}) ON {AUDIT} TO hcm_retention")
    conservazione.applica(motore, a.id, ORA)  # controllo positivo: ripristinato l'audit, il job cancella
    assert amb.esistono(app_dsn, a.id, STORICO, [s]) == set()


def test_blocco_inserito_fra_la_lettura_e_la_cancellazione_viene_rifiutato(
    schema: str, app_dsn: str, motore: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    a, d = _azienda(schema)
    amb.regola(schema, a.id, "storico_operativo", "cancella")
    agg = uuid.uuid4()
    s = amb.storico(schema, a.id, a.s1, d, SCADUTO, aggregato=agg)
    originale = conservazione._leggi_blocchi

    def leggi_poi_blocca(conn: object, tenant_id: uuid.UUID, categoria: str) -> list[conservazione.Blocco]:
        letti = originale(conn, tenant_id, categoria)
        assert letti == [], "il job non vede ancora alcun blocco"
        amb.blocco(schema, a.id, "storico_operativo", agg, d)  # un'altra sessione, gia confermata
        return letti

    monkeypatch.setattr(conservazione, "_leggi_blocchi", leggi_poi_blocca)
    with pytest.raises(OperationalError, match="legal hold attivo") as exc:
        conservazione.applica(motore, a.id, ORA)
    assert isinstance(exc.value.orig, psycopg.errors.ObjectNotInPrerequisiteState)
    monkeypatch.undo()
    assert amb.esistono(app_dsn, a.id, STORICO, [s]) == {s}, "la cancellazione e tornata indietro"
    with come(app_dsn, a.id) as c:  # nessun audit parziale: solo l'evento negato senza conteggi
        assert c.execute(
            f"SELECT outcome, object_code FROM {AUDIT} WHERE action_code = 'retention.applicata'"  # noqa: S608
        ).fetchall() == [("negato", "storico_operativo:c0:a0:k0")]
    conservazione.applica(motore, a.id, ORA)  # ora il blocco e noto: si conserva
    assert amb.esistono(app_dsn, a.id, STORICO, [s]) == {s}


def test_un_lotto_che_fallisce_lascia_un_evento_negato_senza_dati(
    schema: str, app_dsn: str, motore: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    a, d = _azienda(schema)
    amb.regola(schema, a.id, "storico_operativo", "cancella")
    s = amb.storico(schema, a.id, a.s1, d, SCADUTO)

    def guasto(*_: object, **__: object) -> None:
        raise RuntimeError("guasto sintetico")

    monkeypatch.setattr(conservazione, "_lotto_storico", guasto)
    with pytest.raises(RuntimeError):
        conservazione.applica(motore, a.id, ORA)
    monkeypatch.undo()
    assert amb.esistono(app_dsn, a.id, STORICO, [s]) == {s}
    with come(app_dsn, a.id) as c:
        assert c.execute(
            f"SELECT outcome, reason_code, object_code, actor_ref FROM {AUDIT} "  # noqa: S608
            "WHERE action_code = 'retention.applicata'"
        ).fetchall() == [("negato", "errore_applicazione", "storico_operativo:c0:a0:k0", None)]


def test_azienda_non_rivalidata_e_rifiutata(schema: str, motore: Engine) -> None:
    del schema
    with pytest.raises(ErroreConservazione, match="azienda"):
        conservazione.applica(motore, uuid.uuid4(), ORA)
    with pytest.raises(Exception, match=r"contesto|tenant"):
        conservazione.applica(motore, uuid.UUID(int=0), ORA)


def test_applica_tutte_isola_il_guasto_di_un_azienda(
    schema: str, app_dsn: str, retention_dsn: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    a, da = _azienda(schema)
    b, db = _azienda(schema)
    for az in (a, b):
        amb.regola(schema, az.id, "storico_operativo", "cancella")
    sa = amb.storico(schema, a.id, a.s1, da, SCADUTO)
    sb = amb.storico(schema, b.id, b.s1, db, SCADUTO)
    originale = conservazione._lotto_storico

    def guasto_su_a(conn: object, tenant_id: uuid.UUID, *args: object, **kw: object) -> object:
        if tenant_id == a.id:
            raise RuntimeError("guasto sintetico")
        return originale(conn, tenant_id, *args, **kw)  # type: ignore[arg-type]

    monkeypatch.setattr(conservazione, "_lotto_storico", guasto_su_a)
    risultato = conservazione.applica_tutte(retention_dsn, ORA)
    assert risultato.errori[a.id] == "RuntimeError"
    assert b.id in risultato.per_tenant and not risultato.completo
    assert amb.esistono(app_dsn, a.id, STORICO, [sa]) == {sa}
    assert amb.esistono(app_dsn, b.id, STORICO, [sb]) == set()
