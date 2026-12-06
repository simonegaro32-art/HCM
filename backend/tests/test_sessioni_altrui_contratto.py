"""Sessioni di altri account (W-SEC-006): parti senza database (etichetta, chiavi, contratto)."""

from __future__ import annotations

import pytest

from hcm_backend import identita, openapi, permessi, sessioni, sessioni_altrui

UA_ANDROID = "HCM-Android/1.0 (Linux; Android 14; Pixel 8) okhttp/4.12"
UA_WEB = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML) Chrome/126.0 Safari/537.36"


@pytest.mark.parametrize(
    ("ua", "atteso"),
    [
        (UA_ANDROID, "Android"),
        ("Mozilla/5.0 (Linux; Android 13; SM-S901B) Chrome/126 Mobile", "Android"),
        (UA_WEB, "Windows"),
        ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Safari/605", "macOS"),
        ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) Mobile", "iOS"),
        ("Mozilla/5.0 (iPad; CPU OS 17_5 like Mac OS X) Mobile", "iOS"),
        ("Mozilla/5.0 (X11; Linux x86_64; rv:127.0) Gecko Firefox/127.0", "Linux"),
        ("curl/8.5.0", "altro"),
        ("", "altro"),
        (None, "altro"),
        ("A" * 5000 + " Android", "altro"),
    ],
)
def test_etichetta_dispositivo_vocabolario_fisso(ua: str | None, atteso: str) -> None:
    assert sessioni.etichetta_dispositivo(ua) == atteso
    assert sessioni.etichetta_dispositivo(ua) in sessioni.ETICHETTE_DISPOSITIVO


def test_la_chiave_non_e_quella_degli_account_e_una_d_non_ha_deny_ammessi() -> None:
    assert (
        sessioni_altrui.CH_ORDINARI in permessi.CATALOGO and sessioni_altrui.CH_DIREZIONE in permessi.CATALOGO
    )
    assert sessioni_altrui.CH_ORDINARI != permessi.CH_ORDINARI
    assert permessi.ha_base(identita.AMMINISTRATIVO, sessioni_altrui.CH_ORDINARI)
    assert permessi.ha_base(identita.DIREZIONE, sessioni_altrui.CH_DIREZIONE)
    assert not permessi.ha_base(identita.AMMINISTRATIVO, sessioni_altrui.CH_DIREZIONE)
    assert not permessi.ha_base(identita.OPERATORE, sessioni_altrui.CH_ORDINARI)


def test_contratto_openapi_delle_rotte_delle_sessioni_altrui() -> None:
    spec = openapi.contract()
    base = "/api/v1/tenants/{tenant_id}/accounts/{account_id}/sessions"
    attese = {
        (base, "get"): ("sessioni_account_elenco", {"200", "401", "403", "404", "422", "503"}),
        (f"{base}/{{session_id}}", "delete"): (
            "sessioni_account_revoca", {"204", "401", "403", "404", "422", "503"},
        ),
        (f"{base}/revoke-all", "post"): (
            "sessioni_account_revoca_tutte", {"200", "401", "403", "404", "422", "503"},
        ),
    }  # fmt: skip
    for (percorso, metodo), (operazione, codici) in attese.items():
        op = spec["paths"][percorso][metodo]
        assert op["operationId"] == operazione
        assert set(op["responses"]) >= codici, (operazione, set(op["responses"]))
        nomi = {p["name"].lower() for p in op.get("parameters", [])}
        assert "if-match" not in nomi, "revoca idempotente: niente If-Match"
    schemi = spec["components"]["schemas"]
    assert set(schemi["SessioneAccount"]["properties"]) == {
        "id", "client_kind", "device_label", "issued_at", "last_activity_at", "expires_at",
    }  # fmt: skip
    assert set(schemi["Revocate"]["properties"]) == {"revoked"}
    assert set(schemi["ElencoSessioniAccount"]["properties"]) == {"items", "truncated"}


class _Orig:
    def __init__(self, sqlstate: str) -> None:
        self.sqlstate = sqlstate


def _errore_db(sqlstate: str) -> Exception:
    from sqlalchemy.exc import DBAPIError

    return DBAPIError("stmt", {}, _Orig(sqlstate))  # type: ignore[arg-type]


def _conta(errori: list[Exception], esito: str = "ok") -> tuple[list[int], object]:
    chiamate: list[int] = []

    async def operazione() -> str:
        chiamate.append(1)
        if len(chiamate) <= len(errori):
            raise errori[len(chiamate) - 1]
        return esito

    return chiamate, operazione


def test_ripeti_su_stallo_ripete_solo_il_40p01_e_poi_riesce() -> None:
    import asyncio

    chiamate, op = _conta([_errore_db("40P01"), _errore_db("40P01")])
    assert asyncio.run(sessioni.ripeti_su_stallo(op)) == "ok"  # type: ignore[arg-type]
    assert len(chiamate) == 3


@pytest.mark.parametrize("sqlstate", ["40001", "23514", "57014"])
def test_ripeti_su_stallo_non_ripete_altri_errori_del_database(sqlstate: str) -> None:
    import asyncio

    from sqlalchemy.exc import DBAPIError

    chiamate, op = _conta([_errore_db(sqlstate)])
    with pytest.raises(DBAPIError):
        asyncio.run(sessioni.ripeti_su_stallo(op))  # type: ignore[arg-type]
    assert len(chiamate) == 1


def test_ripeti_su_stallo_non_ripete_errori_di_dominio() -> None:
    import asyncio

    chiamate, op = _conta([sessioni.SessioneNonValida()])
    with pytest.raises(sessioni.SessioneNonValida):
        asyncio.run(sessioni.ripeti_su_stallo(op))  # type: ignore[arg-type]
    assert len(chiamate) == 1


def test_ripeti_su_stallo_si_arrende_dopo_i_tentativi_previsti() -> None:
    import asyncio

    from sqlalchemy.exc import DBAPIError

    chiamate, op = _conta([_errore_db("40P01")] * (sessioni.TENTATIVI_STALLO + 2))
    with pytest.raises(DBAPIError):
        asyncio.run(sessioni.ripeti_su_stallo(op))  # type: ignore[arg-type]
    assert len(chiamate) == sessioni.TENTATIVI_STALLO
