"""Marchio dell'azienda: nome mostrato e logo PNG (W-CFG-005; REQ-CFG-005, CA-CFG-005-01, TV-CFG-005).

Sessioni reali (login, ticket HMAC), ruolo applicativo reale, RLS FORCE. Provati: TV-CFG-005 (due aziende con
due loghi diversi: ognuna legge il proprio, mai quello dell'altra), PNG non validi (altri formati, CRC,
IHDR, dimensioni, dimensione del file, dati dopo IEND) con 422 senza scritture, blocchi accessori tolti,
permessi positivi e negativi (DEC-67), `If-Match`, 304, nessuna modifica effettiva, eventi di sola aggiunta,
audit con codici fissi senza contenuti, concorrenza, limite del corpo prima della lettura completa, contratto
OpenAPI. Dati sintetici.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import struct
import uuid
import zlib
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any, ClassVar

import psycopg
import pytest
from fastapi.testclient import TestClient

from hcm_backend import account, db, marchio, migrate, realtime
from hcm_backend.audit import RegistroAuditDb
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from tests.account_ambiente import Azienda, azienda_nuova
from tests.auth_ambiente import CHIAVE_TICKET, CHIAVE_TOTP, Banco
from tests.marchio_ambiente import (
    FIRMA,
    PERMESSO_MARCHIO,
    blocco,
    dati_immagine,
    ihdr,
    png,
    svuota_marchio_di_prova,
    tipi_di_blocco,
)
from tests.parametri_ambiente import A, Amb, D, O, svuota_parametri_di_prova

pytestmark = pytest.mark.db
CONTRATTO = Path(__file__).resolve().parents[1] / "openapi.json"
PNG = {"Content-Type": "image/png"}


@pytest.fixture
def amb(owner_dsn: str, app_dsn: str) -> Iterator[Amb]:
    migrate.run(owner_dsn, "upgrade", "head")
    banco = Banco(owner_dsn, app_dsn)
    app = create_app(
        Settings(
            database_url=app_dsn, environment="test", ticket_chiave=CHIAVE_TICKET, totp_chiave=CHIAVE_TOTP
        ),
        registro_audit=banco.audit,
        orologio=banco.orologio,
    )
    banco.audit.collega(app)
    with TestClient(app) as client:
        yield Amb(banco, client)
    svuota_marchio_di_prova(owner_dsn)
    svuota_parametri_di_prova(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture
def az(amb: Amb) -> Azienda:
    return azienda_nuova(amb.owner)


@pytest.fixture
def altra(amb: Amb) -> Azienda:
    return azienda_nuova(amb.owner)


def se(v: int) -> dict[str, str]:
    return {"If-Match": f'"{v}"'}


def logo(amb: Amb, az: Azienda, h: dict[str, str], dati: bytes, versione: int, **intest: str) -> Any:
    return amb.client.put(
        amb.t(az, "branding", "logo"), headers={**h, **se(versione), **PNG, **intest}, content=dati
    )


def nome(amb: Amb, az: Azienda, h: dict[str, str], valore: Any, versione: int) -> Any:
    return amb.client.patch(
        amb.t(az, "branding"), headers={**h, **se(versione)}, json={"display_name": valore}
    )


def stato(amb: Amb, az: Azienda) -> list[tuple[Any, ...]]:
    """(nome, hash esadecimale, versione, byte del logo) della riga del marchio."""
    return amb.righe(
        az,
        "SELECT display_name, encode(logo_sha256, 'hex'), version, logo_png FROM tenant_branding "
        "WHERE tenant_id = %s",
        az.id,
    )


def righe_marchio(amb: Amb, az: Azienda) -> tuple[int, int]:
    return (
        int(amb.righe(az, "SELECT count(*) FROM tenant_branding")[0][0]),
        int(amb.righe(az, "SELECT count(*) FROM tenant_branding_event")[0][0]),
    )


def azioni(amb: Amb, az: Azienda) -> list[str]:
    return [r[0] for r in amb.righe(az, "SELECT action FROM tenant_branding_event ORDER BY created_at, id")]


def nome_registro(amb: Amb, az: Azienda, valore: str) -> None:
    with psycopg.connect(amb.owner) as c:
        c.execute("UPDATE tenant SET name = %s WHERE id = %s", (valore, az.id))


def sha(dati: bytes) -> str:
    return hashlib.sha256(dati).hexdigest()


# --- TV-CFG-005 / CA-CFG-005-01 ------------------------------------------------------------------------


def test_tv_cfg_005_due_aziende_due_loghi_ognuna_vede_il_proprio(
    amb: Amb, az: Azienda, altra: Azienda
) -> None:
    nome_registro(amb, az, "Alfa Assistenza")
    nome_registro(amb, altra, "Beta Cura")
    _, ha = amb.utente(az, D, [az.s1, az.s2])
    _, hb = amb.utente(altra, D, [altra.s1, altra.s2])
    logo_a, logo_b = png(8, 8, seme=1), png(16, 8, seme=2)
    assert logo(amb, az, ha, logo_a, 0).status_code == 200
    assert logo(amb, altra, hb, logo_b, 0).status_code == 200
    assert nome(amb, az, ha, "Alfa Casa", 1).status_code == 200  # nome mostrato diverso dal registro
    ra = amb.client.get(amb.t(az, "branding"), headers=ha).json()
    rb = amb.client.get(amb.t(altra, "branding"), headers=hb).json()
    assert (ra["display_name"], ra["registry_name"], ra["name_is_custom"]) == (
        "Alfa Casa",
        "Alfa Assistenza",
        True,
    )
    assert (rb["display_name"], rb["registry_name"], rb["name_is_custom"]) == (
        "Beta Cura",
        "Beta Cura",
        False,
    )
    assert ra["logo_sha256"] == sha(logo_a) and rb["logo_sha256"] == sha(logo_b)
    assert ra["logo_sha256"] != rb["logo_sha256"]
    assert ra["logo_url"] == f"/api/v1/tenants/{az.id}/branding/logo"
    ga = amb.client.get(ra["logo_url"], headers=ha)
    gb = amb.client.get(rb["logo_url"], headers=hb)
    assert ga.status_code == gb.status_code == 200
    assert ga.content == logo_a and gb.content == logo_b  # PNG minimi: la pulizia non toglie nulla
    # mai il logo dell'altra azienda: con il ticket dell'una, il percorso dell'altra e un 404 uniforme
    assert amb.client.get(amb.t(altra, "branding", "logo"), headers=ha).status_code == 404
    assert amb.client.get(amb.t(altra, "branding"), headers=ha).status_code == 404
    assert (
        amb.client.put(
            amb.t(altra, "branding", "logo"), headers={**ha, **se(1), **PNG}, content=logo_a
        ).status_code
        == 404
    )
    assert amb.righe(altra, "SELECT encode(logo_sha256, 'hex') FROM tenant_branding") == [(sha(logo_b),)]
    assert amb.righe(az, "SELECT encode(logo_sha256, 'hex') FROM tenant_branding") == [(sha(logo_a),)]


def test_senza_scritture_il_nome_e_quello_di_registro_e_la_versione_zero(amb: Amb, az: Azienda) -> None:
    nome_registro(amb, az, "Alfa Assistenza")
    _, h = amb.utente(az, D, [az.s1, az.s2])
    r = amb.client.get(amb.t(az, "branding"), headers=h)
    assert r.status_code == 200 and r.headers["etag"] == '"0"'
    assert r.json() == {
        "display_name": "Alfa Assistenza", "registry_name": "Alfa Assistenza", "name_is_custom": False,
        "has_logo": False, "logo_sha256": None, "logo_url": None, "version": 0,
    }  # fmt: skip
    assert amb.client.get(amb.t(az, "branding", "logo"), headers=h).status_code == 404
    assert righe_marchio(amb, az) == (0, 0)


# --- nome mostrato -------------------------------------------------------------------------------------


def test_nome_mostrato_si_cambia_e_torna_al_nome_di_registro(amb: Amb, az: Azienda) -> None:
    nome_registro(amb, az, "Alfa Assistenza")
    _, h = amb.utente(az, D, [az.s1, az.s2])
    r = nome(amb, az, h, "  Alfa Casa  ", 0)
    assert r.status_code == 200 and r.headers["etag"] == '"1"'
    assert r.json()["display_name"] == "Alfa Casa" and r.json()["name_is_custom"] is True
    assert nome(amb, az, h, "Alfa Casa", 1).headers["etag"] == '"1"'  # nessuna modifica effettiva
    r = nome(amb, az, h, None, 1)  # torna al nome di registro
    assert r.status_code == 200 and r.json()["display_name"] == "Alfa Assistenza"
    assert r.json()["name_is_custom"] is False and r.json()["version"] == 2
    assert stato(amb, az)[0][0] is None
    assert nome(amb, az, h, None, 2).headers["etag"] == '"2"'  # di nuovo senza effetto
    assert azioni(amb, az) == ["nome_cambiato", "nome_cambiato"]
    assert amb.righe(
        az, "SELECT name_before, name_after FROM tenant_branding_event ORDER BY created_at, id"
    ) == [(None, "Alfa Casa"), ("Alfa Casa", None)]


def test_primo_null_senza_riga_non_scrive_nulla(amb: Amb, az: Azienda) -> None:
    _, h = amb.utente(az, D, [az.s1, az.s2])
    assert nome(amb, az, h, None, 0).json()["version"] == 0
    assert righe_marchio(amb, az) == (0, 0)


@pytest.mark.parametrize(
    "corpo",
    [
        {},
        {"display_name": ""},
        {"display_name": "   "},
        {"display_name": "a" * 121},
        {"display_name": "con\ncontrollo"},
        {"display_name": "zero​width"},
        {"display_name": 5},
        {"display_name": "ok", "extra": 1},
        {"display_name": "㎒" * 41},  # NFKC: 3 caratteri ciascuno, 123 dopo la normalizzazione
    ],
)
def test_nome_non_valido_422_senza_scritture(amb: Amb, az: Azienda, corpo: dict[str, Any]) -> None:
    _, h = amb.utente(az, D, [az.s1, az.s2])
    r = amb.client.patch(amb.t(az, "branding"), headers={**h, **se(0)}, json=corpo)
    assert r.status_code == 422
    assert righe_marchio(amb, az) == (0, 0)


def test_nome_nfkc_e_lunghezza_dopo_la_normalizzazione(amb: Amb, az: Azienda) -> None:
    _, h = amb.utente(az, D, [az.s1, az.s2])
    r = nome(amb, az, h, "㎒" * 40, 0)  # 40 caratteri che diventano 120: ammesso
    assert r.status_code == 200 and r.json()["display_name"] == "MHz" * 40
    r = nome(amb, az, h, "ﬁlo", 1)  # legatura «fi» -> «fi»
    assert r.json()["display_name"] == "filo"


# --- If-Match ----------------------------------------------------------------------------------------------


def test_if_match_assente_428_vecchio_412_e_nessuna_scrittura(amb: Amb, az: Azienda) -> None:
    _, h = amb.utente(az, D, [az.s1, az.s2])
    p, pl = amb.t(az, "branding"), amb.t(az, "branding", "logo")
    corpo = png(2, 2)
    assert amb.client.patch(p, headers=h, json={"display_name": "X"}).status_code == 428
    assert amb.client.patch(p, headers={**h, "If-Match": "*"}, json={"display_name": "X"}).status_code == 428
    assert amb.client.put(pl, headers={**h, **PNG}, content=corpo).status_code == 428
    assert amb.client.delete(pl, headers=h).status_code == 428
    assert nome(amb, az, h, "X", 3).status_code == 412  # versione che non c'e
    assert logo(amb, az, h, corpo, 1).status_code == 412
    assert amb.client.delete(pl, headers={**h, **se(1)}).status_code == 412
    assert righe_marchio(amb, az) == (0, 0)
    assert nome(amb, az, h, "X", 0).status_code == 200
    assert nome(amb, az, h, "Y", 0).status_code == 412  # versione vecchia
    assert logo(amb, az, h, corpo, 0).status_code == 412
    assert logo(amb, az, h, corpo, 1).status_code == 200
    assert amb.client.delete(pl, headers={**h, **se(1)}).status_code == 412
    assert amb.client.delete(pl, headers={**h, **se(2)}).status_code == 200
    assert stato(amb, az)[0][0] == "X" and stato(amb, az)[0][2] == 3
    negati = [x for x in amb.eventi(az, "marchio.") if x[1] == "negato"]
    assert [x[2] for x in negati].count("versione_diversa") == 6


# --- logo: lettura, 304, rimozione ---------------------------------------------------------------------


def test_logo_intestazioni_etag_304_e_rimozione(amb: Amb, az: Azienda) -> None:
    _, h = amb.utente(az, D, [az.s1, az.s2])
    pl = amb.t(az, "branding", "logo")
    dati = png(5, 3, seme=7)
    r = logo(amb, az, h, dati, 0)
    assert r.status_code == 200 and r.headers["etag"] == '"1"'
    assert r.json()["has_logo"] is True and r.json()["logo_sha256"] == sha(dati)
    g = amb.client.get(pl, headers=h)
    assert g.status_code == 200 and g.content == dati
    assert g.headers["content-type"] == "image/png"
    assert g.headers["x-content-type-options"] == "nosniff"
    assert g.headers["content-disposition"] == "inline"
    assert "private" in g.headers["cache-control"]
    assert g.headers["etag"] == f'"{sha(dati)}"'
    n = amb.client.get(pl, headers={**h, "If-None-Match": g.headers["etag"]})
    assert n.status_code == 304 and n.content == b"" and n.headers["etag"] == g.headers["etag"]
    assert amb.client.get(pl, headers={**h, "If-None-Match": f'W/"{sha(dati)}", "altro"'}).status_code == 304
    assert amb.client.get(pl, headers={**h, "If-None-Match": '"altro"'}).status_code == 200
    assert amb.client.get(pl, headers={**h, "If-None-Match": '"abc*"'}).status_code == 200  # `*` solo intero
    assert amb.client.get(pl, headers={**h, "If-None-Match": "abc*"}).status_code == 200
    assert amb.client.get(pl, headers={**h, "If-None-Match": '"altro", *'}).status_code == 304
    assert g.headers["content-security-policy"] == "default-src 'none'; sandbox"
    assert g.headers["cross-origin-resource-policy"] == "same-origin"
    assert n.headers["content-security-policy"] == "default-src 'none'; sandbox"
    assert n.headers["cross-origin-resource-policy"] == "same-origin"
    # lo stesso logo di nuovo: nessuna scrittura, nessun incremento
    assert logo(amb, az, h, dati, 1).headers["etag"] == '"1"'
    assert azioni(amb, az) == ["logo_caricato"]
    # un logo diverso cambia ETag, versione ed evento
    nuovo = png(5, 3, seme=8)
    assert logo(amb, az, h, nuovo, 1).headers["etag"] == '"2"'
    assert amb.client.get(pl, headers={**h, "If-None-Match": g.headers["etag"]}).status_code == 200
    r = amb.client.delete(pl, headers={**h, **se(2)})
    assert r.status_code == 200 and r.json()["has_logo"] is False and r.json()["logo_url"] is None
    assert r.headers["etag"] == '"3"'
    assert amb.client.get(pl, headers=h).status_code == 404
    assert amb.client.get(pl, headers={**h, "If-None-Match": "*"}).status_code == 404
    assert amb.client.delete(pl, headers={**h, **se(3)}).headers["etag"] == '"3"'  # niente da togliere
    assert azioni(amb, az) == ["logo_caricato", "logo_caricato", "logo_tolto"]
    assert stato(amb, az)[0][1:] == (None, 3, None)


# --- PNG non validi: 422 senza scritture ---------------------------------------------------------------


def _idat(w: int = 4, h: int = 4) -> bytes:
    return blocco(b"IDAT", dati_immagine(w, h))


def _senza_ihdr() -> bytes:
    return FIRMA + _idat() + blocco(b"IEND")


def _crc_errato() -> bytes:
    buono = png(4, 4)
    pos = buono.index(b"IDAT") - 4
    (n,) = struct.unpack(">I", buono[pos : pos + 4])
    fine = pos + 8 + n
    return buono[:fine] + bytes([buono[fine] ^ 0xFF]) + buono[fine + 1 :]


def _flusso(dati: bytes, w: int = 4, h: int = 4, **kw: int) -> bytes:
    return FIRMA + ihdr(w, h, **kw) + blocco(b"IDAT", dati) + blocco(b"IEND")


CASI_NON_VALIDI = {
    "jpeg": (b"\xff\xd8\xff\xe0\x00\x10JFIF" + b"\x00" * 40, "logo_non_png"),
    "gif": (b"GIF89a" + b"\x00" * 40, "logo_non_png"),
    "svg": (b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>', "logo_non_png"),
    "vuoto": (b"", "logo_non_png"),
    "firma_incompleta": (FIRMA[:5], "logo_non_png"),
    "solo_firma": (FIRMA, "logo_danneggiato"),
    "crc_errato": (_crc_errato(), "logo_danneggiato"),
    "ihdr_mancante": (_senza_ihdr(), "logo_danneggiato"),
    "ihdr_doppio": (FIRMA + ihdr(4, 4) + ihdr(4, 4) + _idat() + blocco(b"IEND"), "logo_danneggiato"),
    "ihdr_corto": (FIRMA + blocco(b"IHDR", b"\x00" * 12) + _idat() + blocco(b"IEND"), "logo_danneggiato"),
    "colore_non_ammesso": (_flusso(dati_immagine(4, 4), colore=5), "logo_danneggiato"),
    "profondita_non_ammessa": (_flusso(dati_immagine(4, 4), profondita=16, colore=3), "logo_danneggiato"),
    "senza_iend": (png(4, 4)[:-12], "logo_danneggiato"),
    "senza_idat": (FIRMA + ihdr(4, 4) + blocco(b"IEND"), "logo_danneggiato"),
    "dati_dopo_iend": (png(4, 4, dopo_iend=b"<script>x</script>"), "logo_danneggiato"),
    "blocco_dopo_iend": (png(4, 4, dopo_iend=blocco(b"tEXt", b"k\x00v")), "logo_danneggiato"),
    "troncato": (png(4, 4)[:-20], "logo_danneggiato"),
    "critico_sconosciuto": (png(4, 4, prima_di_idat=[blocco(b"ABCD", b"x")]), "logo_danneggiato"),
    "idat_non_consecutivi": (
        FIRMA + ihdr(4, 4) + _idat() + blocco(b"tEXt", b"k\x00v") + _idat() + blocco(b"IEND"),
        "logo_danneggiato",
    ),
    "plte_dopo_idat": (
        FIRMA + ihdr(4, 4, colore=2) + _idat() + blocco(b"PLTE", b"\x00" * 3) + blocco(b"IEND"),
        "logo_danneggiato",
    ),
    "palette_mancante": (_flusso(dati_immagine(4, 4, 8, 3), colore=3), "logo_danneggiato"),
    "plte_oltre_2_alla_profondita": (
        FIRMA
        + ihdr(4, 4, 1, 3)
        + blocco(b"PLTE", bytes(9))
        + blocco(b"IDAT", dati_immagine(4, 4, 1, 3))
        + blocco(b"IEND"),
        "logo_danneggiato",
    ),
    "trns_colore_3_piu_lungo_della_palette": (
        FIRMA
        + ihdr(4, 4, 8, 3)
        + blocco(b"PLTE", bytes(6))
        + blocco(b"tRNS", b"\xff\x80\x00")
        + blocco(b"IDAT", dati_immagine(4, 4, 8, 3))
        + blocco(b"IEND"),
        "logo_danneggiato",
    ),
    "trns_colore_3_vuoto": (
        FIRMA
        + ihdr(4, 4, 8, 3)
        + blocco(b"PLTE", bytes(6))
        + blocco(b"tRNS", b"")
        + blocco(b"IDAT", dati_immagine(4, 4, 8, 3))
        + blocco(b"IEND"),
        "logo_danneggiato",
    ),
    "trns_colore_4": (
        FIRMA
        + ihdr(4, 4, 8, 4)
        + blocco(b"tRNS", b"\x00\x01")
        + blocco(b"IDAT", dati_immagine(4, 4, 8, 4))
        + blocco(b"IEND"),
        "logo_danneggiato",
    ),
    "trns_colore_6": (
        FIRMA
        + ihdr(4, 4, 8, 6)
        + blocco(b"tRNS", b"\x00\x01")
        + blocco(b"IDAT", dati_immagine(4, 4, 8, 6))
        + blocco(b"IEND"),
        "logo_danneggiato",
    ),
    "byte_dopo_la_fine_dello_stream_zlib": (_flusso(dati_immagine(4, 4) + b"x"), "logo_danneggiato"),
    "lunghezza_blocco_oltre_2_alla_31": (
        FIRMA + ihdr(4, 4) + struct.pack(">I", 0x80000000) + b"IDAT" + bytes(16) + blocco(b"IEND"),
        "logo_danneggiato",
    ),
    "tipo_di_blocco_non_alfabetico": (
        FIRMA + ihdr(4, 4) + blocco(b"ID4T", b"x") + _idat() + blocco(b"IEND"),
        "logo_danneggiato",
    ),
    "flusso_non_zlib": (_flusso(b"non e un flusso zlib"), "logo_danneggiato"),
    "flusso_corto": (_flusso(zlib.compress(b"\x00" * 10)), "logo_danneggiato"),
    "flusso_lungo": (_flusso(zlib.compress(b"\x00" * 100000), 4, 4), "logo_danneggiato"),
    "filtro_non_valido": (_flusso(zlib.compress((b"\x09" + b"\x00" * 16) * 4)), "logo_danneggiato"),
    "larghezza_zero": (_flusso(dati_immagine(4, 4), w=0), "logo_dimensioni"),
    "altezza_zero": (_flusso(dati_immagine(4, 4), h=0), "logo_dimensioni"),
    "larghezza_oltre_limite": (png(1025, 1), "logo_dimensioni"),
    "altezza_oltre_limite": (png(1, 1025), "logo_dimensioni"),
    "dimensioni_enormi": (_flusso(dati_immagine(4, 4), w=2**31 - 1, h=2**31 - 1), "logo_dimensioni"),
    "oltre_256_kb": (
        png(4, 4, prima_di_idat=[blocco(b"tEXt", b"k\x00" + b"a" * 262144)]),
        "logo_troppo_grande",
    ),
}


@pytest.mark.parametrize("caso", sorted(CASI_NON_VALIDI))
def test_png_non_valido_422_con_codice_fisso_e_nessuna_scrittura(amb: Amb, az: Azienda, caso: str) -> None:
    dati, codice = CASI_NON_VALIDI[caso]
    _, h = amb.utente(az, D, [az.s1, az.s2])
    r = logo(amb, az, h, dati, 0)
    assert r.status_code == 422, r.text
    assert r.json()["field_errors"] == [{"field": "logo", "code": codice}]
    assert righe_marchio(amb, az) == (0, 0)
    assert [x[2] for x in amb.eventi(az, "marchio.") if x[1] == "negato"] == [codice]


def test_massimo_256_kb_e_1024_px_sono_ammessi(amb: Amb, az: Azienda) -> None:
    _, h = amb.utente(az, D, [az.s1, az.s2])
    grande = png(1024, 1024, seme=3, colore=0, profondita=8)  # i byte uguali si comprimono: piccolo
    assert len(grande) < marchio.MAX_LOGO_BYTE
    assert logo(amb, az, h, grande, 0).status_code == 200
    # esattamente 256 KB di file (con un blocco accessorio di riempimento che la pulizia toglie)
    base = png(4, 4, seme=4)
    riempimento = marchio.MAX_LOGO_BYTE - len(base) - 12
    esatto = png(4, 4, seme=4, prima_di_idat=[blocco(b"tEXt", b"k\x00" + b"a" * (riempimento - 2))])
    assert len(esatto) == marchio.MAX_LOGO_BYTE
    r = logo(amb, az, h, esatto, 1)
    assert r.status_code == 200 and r.json()["logo_sha256"] == sha(base)
    assert logo(amb, az, h, esatto + b"x", 2).status_code == 422


def test_content_type_obbligatorio_e_solo_image_png(amb: Amb, az: Azienda) -> None:
    _, h = amb.utente(az, D, [az.s1, az.s2])
    dati = png(2, 2)
    pl = amb.t(az, "branding", "logo")
    for tipo in ("image/jpeg", "application/octet-stream", "application/json", "image/svg+xml", "text/plain"):
        r = amb.client.put(pl, headers={**h, **se(0), "Content-Type": tipo}, content=dati)
        assert r.status_code == 422 and r.json()["field_errors"][0]["code"] == "logo_non_png", tipo
    r = amb.client.put(pl, headers={**h, **se(0)}, content=dati)  # senza Content-Type
    assert r.status_code == 422 and r.json()["field_errors"][0]["code"] == "logo_non_png"
    assert righe_marchio(amb, az) == (0, 0)
    ok = amb.client.put(pl, headers={**h, **se(0), "Content-Type": "Image/PNG; charset=binary"}, content=dati)
    assert ok.status_code == 200


def test_il_limite_vale_prima_di_leggere_tutto_il_corpo_anche_senza_content_length(
    amb: Amb, az: Azienda
) -> None:
    _, h = amb.utente(az, D, [az.s1, az.s2])
    letti = 0

    def pezzi() -> Iterator[bytes]:
        nonlocal letti
        for _ in range(400):  # 400 x 16 KB = 6,4 MB, se il server leggesse tutto
            letti += 1
            yield b"\x00" * 16384

    r = amb.client.put(
        amb.t(az, "branding", "logo"), headers={**h, **se(0), **PNG}, content=pezzi()
    )  # senza Content-Length: trasferimento a blocchi
    assert r.status_code == 422 and r.json()["field_errors"][0]["code"] == "logo_troppo_grande"
    assert righe_marchio(amb, az) == (0, 0)


def test_content_length_piu_piccola_del_corpo_reale_non_aggira_il_limite(amb: Amb, az: Azienda) -> None:
    _, h = amb.utente(az, D, [az.s1, az.s2])
    grande = b"\x00" * (marchio.MAX_LOGO_BYTE + 1000)
    r = logo(amb, az, h, grande, 0, **{"Content-Length": "10"})
    assert r.status_code == 422 and r.json()["field_errors"][0]["code"] == "logo_troppo_grande"
    assert righe_marchio(amb, az) == (0, 0)


def test_client_disconnesso_durante_il_corpo_400_fisso_senza_scritture(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, h = amb.utente(az, D, [az.s1, az.s2])

    async def interrotto(request: Any, massimo: int) -> bytes:
        raise marchio.RichiestaInterrotta

    monkeypatch.setattr(marchio, "leggi_corpo_limitato", interrotto)
    r = logo(amb, az, h, png(2, 2), 0)
    assert r.status_code == 400 and r.json()["code"] == "errore_http"  # corpo generico, nessun dettaglio
    assert righe_marchio(amb, az) == (0, 0)
    assert amb.eventi(az, "marchio.") == []


def test_lettura_del_corpo_con_client_disconnesso_non_e_un_errore_interno() -> None:
    from starlette.requests import ClientDisconnect

    class Finta:
        headers: ClassVar[dict[str, str]] = {}

        async def stream(self) -> AsyncIterator[bytes]:
            yield b"x"
            raise ClientDisconnect

    with pytest.raises(marchio.RichiestaInterrotta):
        asyncio.run(marchio.leggi_corpo_limitato(Finta(), 4096))  # type: ignore[arg-type]


def test_lettura_del_corpo_si_ferma_al_limite_senza_consumare_il_resto() -> None:
    consumati = 0

    class Finta:
        def __init__(self, headers: dict[str, str] | None = None) -> None:
            self.headers = headers or {}

        async def stream(self) -> AsyncIterator[bytes]:
            nonlocal consumati
            while consumati < 10_000:
                consumati += 1
                yield b"x" * 1024

    with pytest.raises(marchio.LogoNonValido) as e:
        asyncio.run(marchio.leggi_corpo_limitato(Finta(), 4096))  # type: ignore[arg-type]
    assert e.value.codice == "logo_troppo_grande" and consumati == 5

    consumati = 0
    with pytest.raises(marchio.LogoNonValido):
        asyncio.run(marchio.leggi_corpo_limitato(Finta({"content-length": "999999999"}), 4096))  # type: ignore[arg-type]
    assert consumati == 0  # rifiutato dalla sola intestazione


# --- pulizia dei blocchi accessori ---------------------------------------------------------------------


def test_i_blocchi_accessori_sono_tolti_e_il_testo_non_resta_nel_file_salvato(amb: Amb, az: Azienda) -> None:
    _, h = amb.utente(az, D, [az.s1, az.s2])
    segreto = b"TESTO-RISERVATO-XYZ"
    dati = png(
        6,
        6,
        seme=5,
        prima_di_idat=[
            blocco(b"tEXt", b"Comment\x00" + segreto),
            blocco(b"zTXt", b"k\x00\x00" + zlib.compress(segreto)),
            blocco(b"iTXt", b"k\x00\x00\x00\x00\x00" + segreto),
            blocco(b"iCCP", b"profilo\x00\x00" + zlib.compress(segreto)),
            blocco(b"gAMA", struct.pack(">I", 45455)),
            blocco(b"pHYs", struct.pack(">IIB", 2835, 2835, 1)),
            blocco(b"eXIf", b"MM\x00*" + segreto),
            blocco(b"abCD", segreto),  # accessorio sconosciuto (seconda lettera... primo bit minuscolo)
        ],
        dopo_idat=[
            blocco(b"tIME", struct.pack(">HBBBBB", 2026, 1, 1, 0, 0, 0)),
            blocco(b"tEXt", b"a\x00" + segreto),
        ],
    )
    assert segreto in dati
    r = logo(amb, az, h, dati, 0)
    assert r.status_code == 200
    salvato = amb.client.get(amb.t(az, "branding", "logo"), headers=h).content
    assert segreto not in salvato and tipi_di_blocco(salvato) == [b"IHDR", b"IDAT", b"IEND"]
    assert r.json()["logo_sha256"] == sha(salvato)
    riga = stato(amb, az)[0]
    assert segreto not in bytes(riga[3]) and bytes(riga[3]) == salvato
    pulito = png(6, 6, seme=5)
    assert salvato == pulito  # la ricostruzione e il PNG minimo equivalente


def test_palette_e_trasparenza_si_conservano(amb: Amb, az: Azienda) -> None:
    _, h = amb.utente(az, D, [az.s1, az.s2])
    dati = (
        FIRMA
        + ihdr(4, 4, 8, 3)
        + blocco(b"tEXt", b"k\x00v")
        + blocco(b"PLTE", bytes(range(12)))
        + blocco(b"tRNS", b"\xff\x80")
        + blocco(b"IDAT", dati_immagine(4, 4, 8, 3))
        + blocco(b"IEND")
    )
    assert logo(amb, az, h, dati, 0).status_code == 200
    salvato = amb.client.get(amb.t(az, "branding", "logo"), headers=h).content
    assert tipi_di_blocco(salvato) == [b"IHDR", b"PLTE", b"tRNS", b"IDAT", b"IEND"]
    # 16 bit, scala di grigi con alfa, intrecciato: ammessi
    for colore, prof in ((0, 1), (0, 16), (2, 16), (4, 8), (6, 16)):
        assert marchio.pulisci_png(png(7, 5, colore=colore, profondita=prof))


def test_png_intrecciato_adam7_valido(amb: Amb, az: Azienda) -> None:
    larghezza, altezza = 9, 7
    righe = marchio._lunghezze_righe(larghezza, altezza, 4, 8, 1)
    flusso = zlib.compress(b"".join(b"\x00" + b"\x01" * (n - 1) for n in righe))
    dati = FIRMA + ihdr(larghezza, altezza, 8, 6, 1) + blocco(b"IDAT", flusso) + blocco(b"IEND")
    assert marchio.pulisci_png(dati) == dati
    _, h = amb.utente(az, D, [az.s1, az.s2])
    assert logo(amb, az, h, dati, 0).status_code == 200
    sbagliato = FIRMA + ihdr(larghezza, altezza, 8, 6, 0) + blocco(b"IDAT", flusso) + blocco(b"IEND")
    with pytest.raises(marchio.LogoNonValido):
        marchio.pulisci_png(sbagliato)


# --- permessi ------------------------------------------------------------------------------------------


def scrivi(amb: Amb, az: Azienda, h: dict[str, str], versione: int) -> list[int]:
    return [
        nome(amb, az, h, "Nome", versione).status_code,
        logo(amb, az, h, png(3, 3), versione + 1).status_code,
        amb.client.delete(amb.t(az, "branding", "logo"), headers={**h, **se(versione + 2)}).status_code,
    ]


def test_operatore_legge_ma_non_scrive(amb: Amb, az: Azienda) -> None:
    d, hd = amb.utente(az, D, [az.s1, az.s2])
    assert logo(amb, az, hd, png(3, 3), 0).status_code == 200
    _, h = amb.utente(az, O, [az.s1])
    assert amb.client.get(amb.t(az, "branding"), headers=h).status_code == 200
    assert amb.client.get(amb.t(az, "branding", "logo"), headers=h).status_code == 200
    prima = (righe_marchio(amb, az), stato(amb, az))
    assert scrivi(amb, az, h, 1) == [403] * 3
    assert (righe_marchio(amb, az), stato(amb, az)) == prima
    negati = [x for x in amb.eventi(az, "marchio.") if x[1] == "negato"]
    assert len(negati) == 3 and {x[2] for x in negati} == {"ruolo_non_consentito"}
    assert {x[6] for x in negati} == {PERMESSO_MARCHIO} and d is not None


def test_operatore_senza_ambito_non_legge(amb: Amb, az: Azienda) -> None:
    _, h = amb.utente(az, O, [])
    assert amb.client.get(amb.t(az, "branding"), headers=h).status_code == 403
    assert amb.client.get(amb.t(az, "branding", "logo"), headers=h).status_code == 403


def test_amministrativo_scrive_solo_con_la_delega_di_configurazione_su_tutte_le_sedi(
    amb: Amb, az: Azienda
) -> None:
    d, _ = amb.utente(az, D, [az.s1, az.s2])
    a1, h1 = amb.utente(az, A, [az.s1])
    assert amb.client.get(amb.t(az, "branding"), headers=h1).status_code == 200  # legge
    assert scrivi(amb, az, h1, 0) == [403] * 3  # senza delega
    amb.delega(az, a1, d, az.s1)  # delega su tutte le SUE sedi, ma l'ambito non copre l'azienda
    assert scrivi(amb, az, h1, 0) == [403] * 3
    a2, h2 = amb.utente(az, A, [az.s1, az.s2])
    assert scrivi(amb, az, h2, 0) == [403] * 3
    amb.delega(az, a2, d, az.s1)  # delega parziale
    assert scrivi(amb, az, h2, 0) == [403] * 3
    assert righe_marchio(amb, az) == (0, 0)
    negati = [x for x in amb.eventi(az, "marchio.") if x[1] == "negato"]
    assert len(negati) == 12 and {x[2] for x in negati} == {"permesso_negato"}
    amb.delega(az, a2, d, az.s2)  # delega su tutte le sedi: scrive
    assert scrivi(amb, az, h2, 0) == [200, 200, 200]
    assert azioni(amb, az) == ["nome_cambiato", "logo_caricato", "logo_tolto"]


def test_amministrativo_con_deny_su_una_sede_non_scrive_e_su_tutte_non_legge(amb: Amb, az: Azienda) -> None:
    d, _ = amb.utente(az, D, [az.s1, az.s2])
    a, h = amb.utente(az, A, [az.s1, az.s2])
    amb.delega(az, a, d, az.s1)
    amb.delega(az, a, d, az.s2)
    assert nome(amb, az, h, "Nome", 0).status_code == 200  # controllo positivo: la delega piena basta
    amb.nega(az, a, d, PERMESSO_MARCHIO, az.s2)
    assert amb.client.get(amb.t(az, "branding"), headers=h).status_code == 200
    assert scrivi(amb, az, h, 1) == [403] * 3
    b, hb = amb.utente(az, A, [az.s1])
    amb.nega(az, b, d, PERMESSO_MARCHIO, None)
    assert amb.client.get(amb.t(az, "branding"), headers=hb).status_code == 200  # il marchio si legge sempre


def test_direzione_con_mandato_parziale_legge_ma_non_scrive_quella_piena_scrive(
    amb: Amb, az: Azienda
) -> None:
    _, h1 = amb.utente(az, D, [az.s1])  # mandato parziale
    assert amb.client.get(amb.t(az, "branding"), headers=h1).status_code == 200
    assert scrivi(amb, az, h1, 0) == [403] * 3
    assert righe_marchio(amb, az) == (0, 0)
    assert {x[2] for x in amb.eventi(az, "marchio.") if x[1] == "negato"} == {"permesso_negato"}
    _, h2 = amb.utente(az, D, [az.s1, az.s2])
    assert scrivi(amb, az, h2, 0) == [200, 200, 200]


def test_senza_ticket_401(amb: Amb, az: Azienda) -> None:
    assert amb.client.get(amb.t(az, "branding")).status_code == 401
    assert amb.client.get(amb.t(az, "branding", "logo")).status_code == 401
    assert amb.client.put(amb.t(az, "branding", "logo"), headers=PNG, content=png()).status_code == 401
    assert amb.client.patch(amb.t(az, "branding"), json={"display_name": "X"}).status_code == 401
    assert amb.client.delete(amb.t(az, "branding", "logo")).status_code == 401


def test_un_non_autorizzato_riceve_403_e_non_422_su_un_file_non_valido(amb: Amb, az: Azienda) -> None:
    _, h = amb.utente(az, O, [az.s1])
    r = logo(amb, az, h, b"GIF89a", 0)
    assert r.status_code == 403
    r = amb.client.put(
        amb.t(az, "branding", "logo"), headers={**h, **se(0), "Content-Type": "text/plain"}, content=b"x"
    )
    assert r.status_code == 403


# --- audit ---------------------------------------------------------------------------------------------


def test_audit_con_codici_fissi_bersaglio_azienda_e_nessun_contenuto(amb: Amb, az: Azienda) -> None:
    _, h = amb.utente(az, D, [az.s1, az.s2])
    nome(amb, az, h, "Nome riservato XYZ", 0)
    logo(amb, az, h, png(3, 3, prima_di_idat=[blocco(b"tEXt", b"k\x00TESTO-XYZ")]), 1)
    amb.client.delete(amb.t(az, "branding", "logo"), headers={**h, **se(2)})
    amb.client.get(amb.t(az, "branding"), headers=h)  # una lettura consentita non genera audit
    amb.client.get(amb.t(az, "branding", "logo"), headers=h)
    ev = amb.eventi(az, "marchio.")
    assert [(x[0], x[1], x[2] or "", x[5], x[6]) for x in ev] == [
        ("marchio.nome_modifica", "consentito", "", "tenant_branding", PERMESSO_MARCHIO),
        ("marchio.logo_carica", "consentito", "", "tenant_branding", PERMESSO_MARCHIO),
        ("marchio.logo_togli", "consentito", "", "tenant_branding", PERMESSO_MARCHIO),
    ]
    assert {str(x[4]) for x in ev} == {str(az.id)}
    testo = json.dumps(amb.righe(az, "SELECT to_jsonb(t) FROM security_audit_event t"), default=str)
    assert "XYZ" not in testo


# --- concorrenza ---------------------------------------------------------------------------------------


def test_concorrenza_stessa_versione_una_sola_scrittura_vince(app_dsn: str, amb: Amb, az: Azienda) -> None:
    d, _ = amb.utente(az, D, [az.s1, az.s2])

    async def prova() -> tuple[list[str], list[str]]:
        engine = db.make_engine(app_dsn)
        srv = marchio.ServizioMarchio(engine, RegistroAuditDb(engine), lambda: amb.banco.orologio())
        sess = realtime.Sessione(uuid.uuid4().hex, az.id, d, 1, da_ticket=False)
        try:

            async def cambia(n: int) -> str:
                try:
                    await srv.modifica_nome(sess, marchio.ModificaNome(display_name=f"Nome {n}"), 0)
                except account.ErroreAccount as exc:
                    return exc.__class__.__name__
                return "ok"

            async def carica(n: int) -> str:
                try:
                    await srv.carica_logo(sess, png(3, 3, seme=n), 1)
                except account.ErroreAccount as exc:
                    return exc.__class__.__name__
                return "ok"

            nomi = list(await asyncio.wait_for(asyncio.gather(*(cambia(n) for n in range(5))), 30))
            loghi = list(await asyncio.wait_for(asyncio.gather(*(carica(n) for n in range(5))), 30))
            return nomi, loghi
        finally:
            await engine.dispose()

    nomi, loghi = asyncio.run(prova())
    assert sorted(nomi) == ["VersioneDiversa"] * 4 + ["ok"]
    assert sorted(loghi) == ["VersioneDiversa"] * 4 + ["ok"]
    assert stato(amb, az)[0][2] == 2 and azioni(amb, az).count("nome_cambiato") == 1
    assert righe_marchio(amb, az) == (1, 2)


# --- contratto -----------------------------------------------------------------------------------------


def test_contratto_openapi_dichiara_le_rotte_if_match_etag_errori_e_corpo_png() -> None:
    spec = json.loads(CONTRATTO.read_text(encoding="utf-8"))
    base = "/api/v1/tenants/{tenant_id}/branding"
    marchio_, logo_ = spec["paths"][base], spec["paths"][base + "/logo"]
    assert set(marchio_) == {"get", "patch"} and set(logo_) == {"get", "put", "delete"}
    for op in (marchio_["patch"], logo_["put"], logo_["delete"]):
        ifm = next(p for p in op["parameters"] if p["name"] == "if-match")
        assert ifm["required"] is True
        assert "ETag" in op["responses"]["200"]["headers"]
        for codice in ("401", "403", "404", "409", "412", "422", "428"):
            assert codice in op["responses"], codice
    assert "ETag" in marchio_["get"]["responses"]["200"]["headers"]
    assert list(logo_["put"]["requestBody"]["content"]) == ["image/png"]
    assert logo_["put"]["requestBody"]["required"] is True
    assert list(logo_["get"]["responses"]["200"]["content"]) == ["image/png"]
    assert "304" in logo_["get"]["responses"] and "ETag" in logo_["get"]["responses"]["200"]["headers"]
    ruoli = {(p, m) for p, v in spec["paths"].items() if "/branding" in p for m in v}
    assert len(ruoli) == 5  # nessun'altra rotta di marchio


# --- regola di scrittura senza database ----------------------------------------------------------------


def _attore(ruolo: str, sedi: set[uuid.UUID], azienda: set[uuid.UUID], deleghe: bool = False) -> Any:
    from hcm_backend import identita

    return identita.Attore(
        account_id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        ruolo=ruolo,
        site_ids=frozenset(sedi),
        deleghe=frozenset(identita.DelegaAttiva("configurazione", s) for s in sedi)
        if deleghe
        else frozenset(),
        sedi_azienda=frozenset(azienda),
    )


def test_regola_di_scrittura_isolata_in_una_funzione_stessa_dei_cataloghi() -> None:
    s1, s2 = uuid.uuid4(), uuid.uuid4()
    ok = marchio.ServizioMarchio._scrittura_consentita
    ok(_attore(D, {s1, s2}, {s1, s2}))
    ok(_attore(A, {s1, s2}, {s1, s2}, deleghe=True))
    for attore in (
        _attore(D, {s1}, {s1, s2}),
        _attore(A, {s1, s2}, {s1, s2}),  # senza delega
        _attore(A, {s1}, {s1, s2}, deleghe=True),  # delega parziale
        _attore(O, {s1, s2}, {s1, s2}),
        _attore(D, set(), set()),  # azienda senza sedi: fail closed
    ):
        with pytest.raises(account.NonConsentito):
            ok(attore)
    lettura = marchio.ServizioMarchio._lettura_consentita
    for ruolo in (D, A, O):
        lettura(_attore(ruolo, {s1}, {s1, s2}))
        with pytest.raises(account.NonConsentito):
            lettura(_attore(ruolo, set(), {s1, s2}))
