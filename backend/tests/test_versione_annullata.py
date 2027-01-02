"""Una versione nuova messa in servizio e poi annullata, e una migrazione che si ferma a meta (FT-09, ARCH-VAL-023; REQ-ARC-014).

Si torna indietro cambiando il programma, mai il database: il programma della versione precedente, preso da git, deve funzionare sullo
schema nuovo. Per questo una migrazione puo aggiungere ma non togliere cio che la versione precedente usa (HCM-10 INF-021: prima si aggiunge,
si toglie in una versione successiva). Dati sintetici.
"""

# ruff: noqa: E501, F811, S603, S607 (testo lungo; comandi fissi)
from __future__ import annotations

import contextlib
import copy
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import time
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import psycopg
import pytest

from hcm_backend import migrate
from tests.auth_ambiente import CHIAVE_TICKET, CHIAVE_TOTP
from tests.parametri_ambiente import Amb
from tests.pian_ambiente import conta
from tests.ripristino_ambiente import incidente, svuota_ripristini_di_prova
from tests.test_agenda_api import mia, quando
from tests.test_realtime import porta_libera
from tests.test_ripristino_telefoni import foto, handshake  # noqa: F401
from tests.test_sincronizzazione_api import fatto, giro, invia, rientra  # noqa: F401
from tests.variazioni_ambiente import amb as amb_variazioni  # noqa: F401
from tests.variazioni_ambiente import az  # noqa: F401
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db
RADICE = Path(__file__).resolve().parents[2]
SERVER = """
import os
from datetime import datetime
from pathlib import Path
import hcm_backend
from hcm_backend.config import Settings
from hcm_backend.main import create_app

assert Path(hcm_backend.__file__).is_relative_to(os.environ["HCM_PROVA_SORGENTE"]), hcm_backend.__file__

def server():
    return create_app(
        Settings(database_url=os.environ["HCM_DATABASE_URL"], environment="test",
                 ticket_chiave=os.environ["HCM_PROVA_TICKET"], totp_chiave=os.environ["HCM_PROVA_TOTP"]),
        orologio=lambda: datetime.fromisoformat(Path(os.environ["HCM_PROVA_ORA"]).read_text()),
    )
"""
# Cio che una migrazione toglie apposta, quando la versione precedente gia non lo usa piu: "tabella.colonna" e perche.
TOLTE_APPOSTA: dict[str, str] = {}


def _git(*cosa: str) -> bytes:
    return subprocess.run(["git", "-C", str(RADICE), *cosa], check=True, capture_output=True).stdout


def _versione_precedente() -> str:
    """Nella CI e su main si prova un'unione: la versione precedente e il suo primo genitore. Su un ramo, il punto da cui e partito."""
    for esiste, quale in (("HEAD^2", "HEAD^1"), ("origin/main", "origin/main"), ("HEAD^1", "HEAD^1")):
        with contextlib.suppress(subprocess.CalledProcessError):
            _git("rev-parse", "--verify", "--quiet", esiste)
            return (
                quale
                if esiste != "origin/main"
                else _git("merge-base", "origin/main", "HEAD").decode().strip()
            )
    if os.environ.get("HCM_DB_REQUIRED") == "1":
        pytest.fail("versione precedente non trovata: serve checkout con fetch-depth 2")
    pytest.skip("versione precedente non trovata in git")


@pytest.fixture(scope="module")
def precedente(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """I sorgenti del backend com'erano nella versione precedente."""
    dove = tmp_path_factory.mktemp("precedente")
    with tarfile.open(fileobj=io.BytesIO(_git("archive", _versione_precedente(), "backend/src"))) as t:
        t.extractall(dove, filter="data")
    (dove / "versione_precedente.py").write_text(SERVER, encoding="utf-8")
    return dove


def _testa(sorgente: Path) -> str:
    return max(
        p.name[:4] for p in (sorgente / "backend/src/hcm_backend/migrations/versions").glob("[0-9]*.py")
    )


@pytest.fixture
def amb(amb_variazioni: Amb) -> Iterator[Amb]:
    yield amb_variazioni
    svuota_ripristini_di_prova(amb_variazioni.owner)


@contextlib.contextmanager
def vecchio_programma(amb: Amb, sorgente: Path, app_dsn: str) -> Iterator[None]:
    """Al posto del server nuovo risponde quello della versione precedente, con lo stesso database, le stesse chiavi e la stessa ora."""
    porta, ora, nuovo = porta_libera(), sorgente / "ora", amb.client
    env = {
        **os.environ,
        "HCM_DATABASE_URL": app_dsn,
        "HCM_PROVA_TICKET": CHIAVE_TICKET,
        "HCM_PROVA_TOTP": CHIAVE_TOTP,
        "HCM_PROVA_ORA": str(ora),
        "HCM_PROVA_SORGENTE": str(sorgente),
        "PYTHONPATH": os.pathsep.join([str(sorgente), str(sorgente / "backend/src")]),
    }

    def segna_ora(_: httpx.Request) -> None:
        pronta = ora.with_suffix(".nuova")
        pronta.write_text(amb.banco.orologio().isoformat(), encoding="utf-8")
        pronta.replace(ora)

    p = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "versione_precedente:server", "--factory", "--host", "127.0.0.1", "--port", str(porta), "--log-level", "warning"],
        cwd=sorgente,
        env=env,
    )  # fmt: skip
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{porta}", timeout=30, event_hooks={"request": [segna_ora]}) as c:  # fmt: skip
            fine = time.monotonic() + 60
            while True:
                assert p.poll() is None, "la versione precedente non parte sullo schema nuovo"
                with contextlib.suppress(httpx.TransportError):
                    if c.get("/health/ready").status_code == 200:
                        break
                assert time.monotonic() < fine, "la versione precedente non e pronta sullo schema nuovo"
                time.sleep(0.2)
            amb.client = c  # type: ignore[assignment]
            yield
    finally:
        amb.client = nuovo
        p.terminate()
        p.wait(timeout=30)


def test_annullata_la_versione_nuova_si_lavora_con_la_precedente_e_poi_si_riprova(
    amb: Amb, giro: SimpleNamespace, foto: Any, precedente: Path, app_dsn: str
) -> None:
    """La versione nuova scrive cio che la vecchia non conosce (un ripristino, le sessioni che ha chiuso) e riceve una registrazione. Poi si
    annulla: con la precedente si legge, si entra, la coda del telefono arriva una volta sola. Si rimette la nuova e non manca niente."""
    g, p = giro, giro.p
    punto, f = amb.banco.orologio(), foto()
    quando(amb, g.m, "08:30")
    incidente(amb.owner, f, punto, amb.banco.orologio())
    rientra(amb, g.m, "09:10", p)
    assert handshake(amb, p)["restore"] is not None
    arrivo, inizio, fine = (
        fatto(p, g.a.id, che, ora)
        for che, ora in (("arrivo", "09:02"), ("inizio", "09:05"), ("fine", "09:31"))
    )
    assert invia(amb, p, arrivo) == [("applied", None)]

    with vecchio_programma(amb, precedente, app_dsn):
        assert mia(amb, p, g.a.id)["execution_state"] == "arrivata"  # chi era dentro resta dentro
        rientra(amb, g.m, "09:40", p)  # e chi esce rientra
        assert invia(amb, p, arrivo, inizio, fine) == [
            ("duplicate", None),
            ("applied", None),
            ("applied", None),
        ]
        assert mia(amb, p, g.a.id)["execution_state"] == "completata"

    rientra(amb, g.m, "09:50", p)
    assert invia(amb, p, arrivo, inizio, fine) == [("duplicate", None)] * 3
    assert mia(amb, p, g.a.id)["execution_state"] == "completata"
    assert conta(amb, g.az, "visit_execution_event", "sync_conflict") == [3, 0]
    assert handshake(amb, p)["restore"] is not None


# --- cancello: una migrazione non toglie cio che la versione precedente usa ---------------------------------------------


Colonne = dict[
    str, tuple[str, bool, bool]
]  # "tabella.colonna" -> tipo, obbligatoria, con un valore di partenza


def schema(dsn: str) -> tuple[Colonne, set[str]]:
    with psycopg.connect(dsn) as c:
        return _schema_di(c)


def _schema_di(c: psycopg.Connection[Any]) -> tuple[Colonne, set[str]]:
    """Le colonne, e i permessi dei ruoli dell'applicazione su ciascuna."""
    colonne: Colonne = {
        f"{t}.{n}": (tipo, obbligatoria, con_valore)
        for t, n, tipo, obbligatoria, con_valore in c.execute(
            "SELECT c.relname, a.attname, format_type(a.atttypid, a.atttypmod), a.attnotnull, "
            "a.atthasdef OR a.attidentity <> '' FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid "
            "WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r', 'p', 'v') AND a.attnum > 0 AND NOT a.attisdropped"
        )
    }
    permessi = {
        f"{che} su {t}.{n}"
        for t, n, che in c.execute(
            "SELECT table_name, column_name, privilege_type FROM information_schema.column_privileges "
            "WHERE table_schema = 'public' AND grantee <> current_user"
        )
    }
    return colonne, permessi


def incompatibilita(prima: tuple[Colonne, set[str]], dopo: tuple[Colonne, set[str]]) -> list[str]:
    """Che cosa impedirebbe alla versione precedente di lavorare sullo schema nuovo."""
    vecchie, nuove = prima[0], dopo[0]
    tabelle = {n.split(".")[0] for n in vecchie}
    tolte = {n for n in vecchie if n not in nuove}
    return sorted(
        [f"{n}: tolta o rinominata" for n in tolte if n not in TOLTE_APPOSTA]
        + [f"{n}: cambia tipo" for n, x in vecchie.items() if n in nuove and nuove[n][0] != x[0]]
        + [
            f"{n}: diventa obbligatoria"
            for n, x in vecchie.items()
            if n in nuove and nuove[n][1] and not x[1]
        ]
        + [
            f"{n}: nuova e obbligatoria senza un valore di partenza"
            for n, x in nuove.items()
            if n not in vecchie and n.split(".")[0] in tabelle and x[1] and not x[2]
        ]
        + [f"{x}: permesso tolto" for x in prima[1] - dopo[1] if x.split(" su ")[1] not in tolte]
    )


def test_la_migrazione_nuova_lascia_lavorare_la_versione_precedente(
    owner_dsn: str, app_dsn: str, precedente: Path
) -> None:
    try:
        migrate.run(owner_dsn, "upgrade", _testa(precedente))
        prima = schema(owner_dsn)
        migrate.run(owner_dsn, "upgrade", "head")
        assert incompatibilita(prima, schema(owner_dsn)) == []
        # e il cancello si accorge di ciascuna delle cose che la fermerebbero
        for guasto, atteso in (
            ("ALTER TABLE site RENAME COLUMN name TO nome", "site.name: tolta o rinominata"),
            ("ALTER TABLE site ALTER COLUMN name TYPE varchar(7)", "site.name: cambia tipo"),
            ("ALTER TABLE site ADD COLUMN prova int NOT NULL", "site.prova: nuova e obbligatoria senza un valore di partenza"),
            ("ALTER TABLE session ALTER COLUMN revoked_reason SET NOT NULL", "session.revoked_reason: diventa obbligatoria"),
        ):  # fmt: skip
            with psycopg.connect(owner_dsn, autocommit=True) as c:
                # si guarda dentro la transazione, e poi si annulla
                c.execute("BEGIN")
                c.execute(guasto)
                dentro = _schema_di(c)
                c.execute("ROLLBACK")
            assert atteso in incompatibilita(prima, dentro), guasto
    finally:
        migrate.run(owner_dsn, "downgrade", "base")


def _nomi(amb: Amb) -> list[Any]:
    with psycopg.connect(amb.owner) as c:
        tutti = []
        for (tenant,) in c.execute("SELECT id FROM tenant ORDER BY id").fetchall():
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
            tutti += c.execute("SELECT name FROM site ORDER BY id").fetchall()
    assert tutti
    return tutti


# --- l'app gia installata sui telefoni ----------------------------------------------------------------------------------

# Rotte che l'app usa (HCM-08: M/* e accesso). Cio che si toglie apposta: il punto del contratto e perche.
ROTTE_APP = ("/api/v1/me", "/api/v1/auth/")
TOLTO_DAL_CONTRATTO: dict[str, str] = {}


def rotture(prima: dict[str, Any], dopo: dict[str, Any]) -> list[str]:
    """Che cosa smetterebbe di funzionare per un'app scritta sul contratto di prima. Un campo in piu nelle risposte va bene."""
    trovate: list[str] = []
    visti: set[tuple[int, int, bool]] = set()

    def apri(d: dict[str, Any], x: Any) -> dict[str, Any]:
        while isinstance(x, dict) and "$ref" in x:
            x = d["components"]["schemas"][x["$ref"].rsplit("/", 1)[1]]
        rami = [r for r in x.get("anyOf", []) if r.get("type") != "null"] if isinstance(x, dict) else []
        return apri(d, rami[0]) if len(rami) == 1 else dict(x or {}) if not rami else {"anyOf": rami}

    def nullo(d: dict[str, Any], x: dict[str, Any]) -> bool:
        return any(r.get("type") == "null" for r in x.get("anyOf", []))

    def guarda(dove: str, a: Any, b: Any, risposta: bool) -> None:
        va, vb = apri(prima, a), apri(dopo, b)
        chi = (id(a), id(b), risposta)
        if chi in visti:
            return
        visti.add(chi)
        if va.get("type") != vb.get("type"):
            trovate.append(f"{dove}: cambia tipo")
            return
        if risposta and nullo(dopo, b) and not nullo(prima, a):
            trovate.append(f"{dove}: ora puo mancare")
        if not risposta and nullo(prima, a) and not nullo(dopo, b):
            trovate.append(f"{dove}: ora serve")
        ea, eb = set(va.get("enum", [])), set(vb.get("enum", []))
        if not risposta and eb and not ea <= eb:
            trovate.append(f"{dove}: valore non piu accettato")
        pa, pb = va.get("properties", {}), vb.get("properties", {})
        for n in pa:
            if n not in pb:
                trovate.append(f"{dove}.{n}: tolto")
            else:
                guarda(f"{dove}.{n}", pa[n], pb[n], risposta)
        ra, rb = set(va.get("required", [])), set(vb.get("required", []))
        mancanti = (ra - rb) & set(pb) if risposta else rb - ra
        trovate.extend(f"{dove}.{n}: {'non piu garantito' if risposta else 'ora serve'}" for n in mancanti)
        if "items" in va and "items" in vb:
            guarda(f"{dove}[]", va["items"], vb["items"], risposta)

    def corpo(x: dict[str, Any]) -> Any:
        return x.get("content", {}).get("application/json", {}).get("schema", {})

    for rotta, metodi in prima["paths"].items():
        if not rotta.startswith(ROTTE_APP):
            continue
        for metodo, a in metodi.items():
            if not isinstance(a, dict) or "responses" not in a:
                continue
            dove, b = f"{metodo.upper()} {rotta}", dopo["paths"].get(rotta, {}).get(metodo)
            if b is None:
                trovate.append(f"{dove}: tolta")
                continue
            guarda(f"{dove} invio", corpo(a.get("requestBody", {})), corpo(b.get("requestBody", {})), False)
            vecchi = {(p["in"], p["name"]) for p in a.get("parameters", []) if p.get("required")}
            trovate.extend(
                f"{dove}: ora serve {p['name']}"
                for p in b.get("parameters", [])
                if p.get("required") and (p["in"], p["name"]) not in vecchi
            )
            for codice, r in a["responses"].items():
                if codice.startswith("2"):
                    if codice not in b["responses"]:
                        trovate.append(f"{dove}: non risponde piu {codice}")
                    else:
                        guarda(f"{dove} risposta", corpo(r), corpo(b["responses"][codice]), True)
    return sorted(x for x in trovate if x not in TOLTO_DAL_CONTRATTO)


def test_l_app_della_versione_precedente_lavora_col_server_nuovo() -> None:
    prima = json.loads(_git("show", f"{_versione_precedente()}:backend/openapi.json"))
    adesso = json.loads((RADICE / "backend/openapi.json").read_text(encoding="utf-8"))
    assert any(r.startswith("/api/v1/me/sync") for r in prima["paths"])
    assert rotture(prima, adesso) == []
    # e il cancello si accorge di ciascuna delle cose che la fermerebbero
    comandi = "/api/v1/me/sync/commands"

    def schema_di(d: dict[str, Any], x: dict[str, Any]) -> dict[str, Any]:
        return dict.__getitem__(d["components"]["schemas"], x["$ref"].rsplit("/", 1)[1])

    guasto = copy.deepcopy(adesso)
    del guasto["paths"][comandi]
    assert f"POST {comandi}: tolta" in rotture(adesso, guasto)

    guasto = copy.deepcopy(adesso)
    o = guasto["paths"][comandi]["post"]
    invio = schema_di(guasto, o["requestBody"]["content"]["application/json"]["schema"])
    invio["properties"]["prova"] = {"type": "string"}
    invio["required"] = [*invio["required"], "prova"]
    risposta = schema_di(guasto, o["responses"]["200"]["content"]["application/json"]["schema"])
    del risposta["properties"]["results"]
    trovate = rotture(adesso, guasto)
    assert f"POST {comandi} invio.prova: ora serve" in trovate
    assert f"POST {comandi} risposta.results: tolto" in trovate


# --- una migrazione che si ferma a meta ---------------------------------------------------------------------------------


def test_una_migrazione_che_si_ferma_a_meta_non_lascia_niente_e_si_continua_a_lavorare(
    amb: Amb, giro: SimpleNamespace, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    g, p = giro, giro.p
    copia = tmp_path / "migrations"
    shutil.copytree(migrate.MIGRATIONS, copia, ignore=shutil.ignore_patterns("__pycache__"))
    (copia / "versions/9998_prova.py").write_text(_MIGRAZIONE.format(io="9998", prima=VERSIONE_TESTA, fai='op.execute("CREATE TABLE prova_a_meta (id int)"); op.execute("UPDATE site SET name = name || \' rotta\'")'), encoding="utf-8")  # fmt: skip
    (copia / "versions/9999_prova.py").write_text(_MIGRAZIONE.format(io="9999", prima="9998", fai='op.execute("ALTER TABLE site DROP COLUMN name CASCADE"); op.execute("SELECT 1 / 0")'), encoding="utf-8")  # fmt: skip
    prima = (schema(amb.owner), _nomi(amb))
    monkeypatch.setattr(migrate, "MIGRATIONS", copia)
    with pytest.raises(Exception, match="division by zero"):
        migrate.run(amb.owner, "upgrade", "head")
    monkeypatch.undo()
    assert (schema(amb.owner), _nomi(amb)) == prima
    with psycopg.connect(amb.owner) as c:
        assert c.execute("SELECT version_num FROM alembic_version").fetchall() == [(VERSIONE_TESTA,)]
    assert amb.client.get("/health/ready").status_code == 200
    rientra(amb, g.m, "09:10", p)
    assert invia(amb, p, fatto(p, g.a.id, "arrivo", "09:02")) == [("applied", None)]


_MIGRAZIONE = '''"""prova"""
from alembic import op

revision = "{io}"
down_revision = "{prima}"
branch_labels = None
depends_on = None


def upgrade() -> None:
    {fai}


def downgrade() -> None:
    raise NotImplementedError
'''
