"""Riga di comando del primo gestore piattaforma (W-CFG-001; DEC-55).

La password si legge da terminale (getpass) o da stdin, mai da argomenti ne dall'ambiente; non finisce in
nessun output. Il TOTP si configura nello stesso passo; il comando crea solo il primo gestore. Ruolo reale
`hcm_platform`. Dati sintetici.
"""

from __future__ import annotations

import base64
import io
import json
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qs, urlsplit

import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncEngine

from hcm_backend import migrate, password, piattaforma, totp
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from tests.account_ambiente import Orologio, svuota_rettifiche_di_prova
from tests.auth_ambiente import CHIAVE_TICKET, CHIAVE_TOTP, esegui
from tests.piattaforma_ambiente import PWD_GP, svuota_piattaforma_di_prova

pytestmark = pytest.mark.db


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    svuota_piattaforma_di_prova(owner_dsn)
    svuota_rettifiche_di_prova(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture(autouse=True)
def _vuoto(schema: str) -> None:
    svuota_piattaforma_di_prova(schema)


def righe(dsn: str, sql: str) -> list[tuple[Any, ...]]:
    with psycopg.connect(dsn) as c:
        return c.execute(sql).fetchall()


def test_crea_primo_gestore_hash_argon2id_e_totp_cifrato(schema: str) -> None:
    segreto = totp.nuovo_segreto()
    cifratore = totp.Cifratore(CHIAVE_TOTP)

    async def scenario(engine: AsyncEngine) -> uuid.UUID:
        return await piattaforma.crea_primo_gestore(
            engine, "Gestore.Uno", "Gestore Uno", PWD_GP, segreto, cifratore
        )

    gid = esegui(schema, scenario)
    (ident,) = righe(schema, "SELECT id, username_normalized, status FROM platform_identity")
    assert ident == (gid, "gestore.uno", "attivo")
    ((hash_salvato, params),) = righe(
        schema, "SELECT password_hash, algorithm_params FROM platform_credential"
    )
    assert str(hash_salvato).startswith("$argon2id$") and "argon2id" in str(params)
    assert password.verifica(str(hash_salvato), PWD_GP)
    ((cifrato, versione),) = righe(schema, "SELECT secret_cipher, key_version FROM platform_totp")
    assert bytes(cifrato) != segreto and segreto not in bytes(cifrato)
    assert cifratore.decifra(bytes(cifrato), str(versione), piattaforma.RIFERIMENTO_TOTP, gid) == segreto
    # nessuna colonna contiene la password in chiaro
    tutto = json.dumps(righe(schema, "SELECT row_to_json(t) FROM platform_credential t"), default=str)
    assert PWD_GP not in tutto

    async def secondo(engine: AsyncEngine) -> None:
        await piattaforma.crea_primo_gestore(engine, "altro.gestore", "Altro", PWD_GP, segreto, cifratore)

    with pytest.raises(piattaforma.GestoreEsistente):
        esegui(schema, secondo)
    assert righe(schema, "SELECT count(*) FROM platform_identity") == [(1,)]  # nessuna modifica


@pytest.mark.parametrize("pw", ["corta", "qwertyuiopas", "123456789012"])
def test_password_debole_o_username_non_valido_non_scrivono_nulla(schema: str, pw: str) -> None:
    async def scenario(engine: AsyncEngine) -> None:
        await piattaforma.crea_primo_gestore(
            engine, "gestore.due", "Due", pw, totp.nuovo_segreto(), totp.Cifratore(CHIAVE_TOTP)
        )

    with pytest.raises(password.PasswordDebole):
        esegui(schema, scenario)

    async def username_storto(engine: AsyncEngine) -> None:
        await piattaforma.crea_primo_gestore(
            engine, "Un Utente!", "Due", PWD_GP, totp.nuovo_segreto(), totp.Cifratore(CHIAVE_TOTP)
        )

    with pytest.raises(ValueError, match="username"):
        esegui(schema, username_storto)
    assert righe(schema, "SELECT count(*) FROM platform_identity") == [(0,)]


def test_main_legge_la_password_da_stdin_stampa_il_totp_e_il_gp_poi_entra(
    schema: str,
    platform_dsn: str,
    app_dsn: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("HCM_DATABASE_URL_MIGRATOR", schema)
    monkeypatch.setenv("HCM_TOTP_CHIAVE", CHIAVE_TOTP)
    monkeypatch.setattr("sys.stdin", io.StringIO(PWD_GP + "\n"))
    assert (
        piattaforma.main(
            ["crea-gestore", "--username", "capo.piattaforma", "--nome", "Capo", "--senza-conferma-totp"]
        )
        == 0
    )
    fuori = capsys.readouterr()
    assert PWD_GP not in fuori.out + fuori.err  # la password non si stampa mai
    uri = next(r for r in fuori.out.splitlines() if r.startswith("otpauth://"))
    base32 = parse_qs(urlsplit(uri).query)["secret"][0]
    segreto = base64.b32decode(base32 + "=" * (-len(base32) % 8))
    assert righe(schema, "SELECT count(*) FROM platform_identity") == [(1,)]
    # il GP creato entra davvero: password e TOTP del comando
    orologio = Orologio()
    app = create_app(
        Settings(
            database_url=app_dsn,
            database_url_piattaforma=platform_dsn,
            environment="test",
            ticket_chiave=CHIAVE_TICKET,
            totp_chiave=CHIAVE_TOTP,
        ),
        orologio=orologio,
    )
    with TestClient(app) as client:
        sfida = client.post(
            "/api/v1/platform/auth/login", json={"username": "capo.piattaforma", "password": PWD_GP}
        )
        assert sfida.status_code == 200
        r = client.post(
            "/api/v1/platform/auth/totp/verify",
            json={"challenge": sfida.json()["challenge"], "code": totp.codice(segreto, orologio())},
        )
        assert r.status_code == 200 and r.json()["display_name"] == "Capo"
    # un secondo avvio non crea un altro gestore
    monkeypatch.setattr("sys.stdin", io.StringIO(PWD_GP + "\n"))
    assert (
        piattaforma.main(
            ["crea-gestore", "--username", "secondo.gp", "--nome", "Secondo", "--senza-conferma-totp"]
        )
        == 1
    )
    assert righe(schema, "SELECT count(*) FROM platform_identity") == [(1,)]


def test_main_rifiuta_senza_ambiente_o_con_password_debole_e_non_accetta_la_password_come_argomento(
    schema: str,
    platform_dsn: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv("HCM_DATABASE_URL_MIGRATOR", raising=False)
    monkeypatch.delenv("HCM_TOTP_CHIAVE", raising=False)
    assert piattaforma.main(["crea-gestore", "--username", "x.gestore", "--nome", "X"]) == 2
    monkeypatch.setenv("HCM_DATABASE_URL_MIGRATOR", schema)
    monkeypatch.setenv("HCM_TOTP_CHIAVE", CHIAVE_TOTP)
    monkeypatch.setattr("sys.stdin", io.StringIO("password123\n"))
    assert (
        piattaforma.main(["crea-gestore", "--username", "x.gestore", "--nome", "X", "--senza-conferma-totp"])
        == 2
    )
    errore = capsys.readouterr()
    assert (
        "password123" not in errore.out + errore.err and "password_" in errore.err
    )  # solo il codice del motivo
    assert righe(schema, "SELECT count(*) FROM platform_identity") == [(0,)]
    for opzione in ("--password", "--pw", "--password-stdin=x"):
        with pytest.raises(SystemExit) as uscita:
            piattaforma.main(["crea-gestore", "--username", "x.gestore", "--nome", "X", opzione, PWD_GP])
        assert uscita.value.code == 2  # argparse: nessun argomento accetta la password


def test_senza_terminale_il_comando_rifiuta_salvo_flag_esplicito(
    schema: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("HCM_DATABASE_URL_MIGRATOR", schema)
    monkeypatch.setenv("HCM_TOTP_CHIAVE", CHIAVE_TOTP)
    monkeypatch.setattr("sys.stdin", io.StringIO(PWD_GP + "\n"))
    assert piattaforma.main(["crea-gestore", "--username", "senza.tty", "--nome", "S"]) == 2
    fuori = capsys.readouterr()
    assert "otpauth://" not in fuori.out + fuori.err  # nessun URI stampato senza conferma
    assert "--senza-conferma-totp" in fuori.err
    assert righe(schema, "SELECT count(*) FROM platform_identity") == [(0,)]


def test_la_riga_di_comando_non_usa_il_dsn_del_ruolo_di_piattaforma(
    schema: str, platform_dsn: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("HCM_DATABASE_URL_MIGRATOR", raising=False)
    monkeypatch.setenv("HCM_DATABASE_URL_PIATTAFORMA", platform_dsn)  # l'ambiente del servizio, non basta
    monkeypatch.setenv("HCM_TOTP_CHIAVE", CHIAVE_TOTP)
    monkeypatch.setattr("sys.stdin", io.StringIO(PWD_GP + "\n"))
    args = ["crea-gestore", "--username", "solo.api", "--nome", "S", "--senza-conferma-totp"]
    assert piattaforma.main(args) == 2
    assert righe(schema, "SELECT count(*) FROM platform_identity") == [(0,)]


class TerminaleFinto(io.StringIO):
    def isatty(self) -> bool:
        return True


def _con_terminale(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], sbagliato: bool, pw: str = PWD_GP
) -> None:
    monkeypatch.setattr("sys.stdin", TerminaleFinto())
    monkeypatch.setattr("getpass.getpass", lambda prompt="": pw)  # due volte, uguale

    def codice_di_conferma(prompt: str = "") -> str:
        uri = next(r for r in capsys.readouterr().out.splitlines() if r.startswith("otpauth://"))
        base32 = parse_qs(urlsplit(uri).query)["secret"][0]
        segreto = base64.b32decode(base32 + "=" * (-len(base32) % 8))
        return "000000" if sbagliato else totp.codice(segreto, datetime.now(UTC))

    monkeypatch.setattr("builtins.input", codice_di_conferma)


def test_con_terminale_il_codice_di_conferma_e_obbligatorio(
    schema: str, platform_dsn: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("HCM_DATABASE_URL_MIGRATOR", schema)
    monkeypatch.setenv("HCM_TOTP_CHIAVE", CHIAVE_TOTP)
    _con_terminale(monkeypatch, capsys, sbagliato=True)
    assert piattaforma.main(["crea-gestore", "--username", "con.terminale", "--nome", "T"]) == 2
    assert righe(schema, "SELECT count(*) FROM platform_identity") == [(0,)]  # codice errato: nulla creato
    _con_terminale(monkeypatch, capsys, sbagliato=False)
    assert piattaforma.main(["crea-gestore", "--username", "con.terminale", "--nome", "T"]) == 0
    assert righe(schema, "SELECT count(*) FROM platform_identity") == [(1,)]
    # le due password del terminale devono coincidere
    svuota_piattaforma_di_prova(schema)
    risposte = iter([PWD_GP, "Un'altra-Password-Lunga-1"])
    monkeypatch.setattr("sys.stdin", TerminaleFinto())
    monkeypatch.setattr("getpass.getpass", lambda prompt="": next(risposte))
    with pytest.raises(SystemExit):
        piattaforma.main(["crea-gestore", "--username", "con.terminale", "--nome", "T"])
    assert righe(schema, "SELECT count(*) FROM platform_identity") == [(0,)]
