"""Controllo e pulizia dei file allegati (W-CHT-003, CA-CHT-003-01, SV-21, DEC-181, DEC-182): vale il contenuto, non il nome; dalle foto
spariscono posizione e altri dati nascosti, i pixel no. File SINTETICI."""

# ruff: noqa: E501 (righe lunghe nei test)
from __future__ import annotations

import io
import time
import zipfile

import pytest

from hcm_backend import formati_file as ff
from tests.file_di_prova import PDF, SEGRETO_FOTO, blocco, exif, jpeg, office, png


def rifiuto(tipo: str, dati: bytes) -> str:
    with pytest.raises(ff.FileNonValido) as e:
        ff.prepara(tipo, dati)
    return e.value.codice


@pytest.mark.parametrize("ordine", ["<", ">"])
def test_dalla_foto_spariscono_i_dati_nascosti_e_resta_il_verso(ordine: str) -> None:
    prima = jpeg(verso=6, ordine=ordine)
    dopo = ff.prepara(ff.JPEG, prima)
    assert SEGRETO_FOTO in prima and SEGRETO_FOTO not in dopo and b"adobe" not in dopo
    assert dopo.startswith(b"\xff\xd8\xff\xe0") and dopo.endswith(b"\xff\xd9")
    assert b"\x12\xff\x00\x34\xff\xd0\x56" in dopo and b"ICC_PROFILE" in dopo  # immagine e colori intatti
    assert ff._verso(dopo[dopo.index(b"Exif") :]) == 6
    assert ff.prepara(ff.JPEG, dopo) == dopo  # ripetere l'invio da lo stesso contenuto
    assert b"Exif" not in ff.prepara(ff.JPEG, jpeg(verso=1))
    assert b"Exif" not in ff.prepara(ff.JPEG, jpeg(verso=99))


def test_exif_storto_non_ferma_la_foto() -> None:
    for storto in (
        b"Exif\x00\x00",
        b"Exif\x00\x00II*\x00\xff\xff\xff\xff",
        b"Exif\x00\x00XXXX",
        exif(6)[:20],
    ):
        assert ff._verso(storto) is None


def test_dal_png_spariscono_i_testi() -> None:
    dopo = ff.prepara(ff.PNG, png())
    assert SEGRETO_FOTO not in dopo and b"IDAT" in dopo and dopo.endswith(blocco(b"IEND", b""))
    assert ff.prepara(ff.PNG, dopo) == dopo


def test_foto_rotte_o_enormi() -> None:
    buona = jpeg()
    fine = buona.index(b"\xff\xd9")
    for storta in (
        buona[:fine],
        buona[:30],
        b"\xff\xd8\xff\xd9",
        b"\xff\xd8\xff\xe0\x00\x01",
        b"\xff\xd8\xffciao",
    ):
        assert rifiuto(ff.JPEG, storta) == ff.E_DANNEGGIATO
    assert rifiuto(ff.JPEG, jpeg(larghezza=0)) == ff.E_DANNEGGIATO
    assert rifiuto(ff.JPEG, jpeg(larghezza=60000, altezza=60000)) == ff.E_GRANDE
    buono = png()
    for storto in (buono[:-60], buono.replace(b"IDAT", b"IDAX"), b"\x89PNG\r\n\x1a\n" + blocco(b"IDAT", b"")):
        assert rifiuto(ff.PNG, storto) == ff.E_DANNEGGIATO
    assert rifiuto(ff.PNG, png(60000, 60000)) == ff.E_GRANDE


def test_una_foto_di_soli_ff_costa_poco() -> None:
    buona = jpeg()
    fine = buona.index(b"\xff\xd9")
    da = time.perf_counter()
    assert rifiuto(ff.JPEG, buona[:fine] + b"\xff" * 9_000_000 + b"\x00") == ff.E_DANNEGGIATO
    ff.prepara(ff.JPEG, buona[:fine] + b"\xff" * 9_000_000 + b"\xd9")
    assert time.perf_counter() - da < 5  # al quadrato sarebbero ore


def test_vale_il_contenuto_non_il_tipo_dichiarato() -> None:
    assert ff.prepara(ff.PDF, PDF) == PDF
    for tipo in ff.ESTENSIONI:
        assert rifiuto(tipo, b"MZ\x90\x00 programma") == ff.E_TIPO
        assert rifiuto(tipo, b"") == ff.E_VUOTO
        assert rifiuto(tipo, b"x" * (ff.MAX_BYTE + 1)) == ff.E_GRANDE
    for tipo in ("application/msword", "application/zip", "text/html", "image/svg+xml", ""):
        assert rifiuto(tipo, PDF) == ff.E_TIPO


def test_word_ed_excel_senza_macro() -> None:
    for tipo in (ff.WORD, ff.EXCEL):
        buono = office(tipo)
        assert ff.prepara(tipo, buono) == buono
        assert rifiuto(tipo, office(tipo, altre={"word/vbaProject.bin": b"x"})) == ff.E_MACRO
        assert (
            rifiuto(tipo, office(tipo, "application/vnd.ms-word.document.macroEnabled.main+xml"))
            == ff.E_MACRO
        )
        assert rifiuto(tipo, office(tipo, "altro")) == ff.E_TIPO
        assert rifiuto(tipo, buono[: len(buono) // 2]) == ff.E_DANNEGGIATO
    assert rifiuto(ff.EXCEL, office(ff.WORD)) == ff.E_TIPO


def test_zip_che_esplodono() -> None:
    assert rifiuto(ff.WORD, office(altre={"bomba": b"\x00" * (30 * 1024 * 1024)})) == ff.E_GRANDE
    assert rifiuto(ff.WORD, office(altre={f"v{i}": b"" for i in range(ff.MAX_VOCI)})) == ff.E_DANNEGGIATO
    with zipfile.ZipFile(io.BytesIO(office())) as z:
        assert len(z.infolist()) == 2


@pytest.mark.parametrize(
    ("nome", "atteso"),
    [
        ("Referto  marzo.pdf", "Referto marzo.pdf"),
        ("C:\\Utenti\\a\\foglio.PDF", "foglio.pdf"),
        ("../../etc/passwd", "passwd.pdf"),
        ("fattura.pdf.exe", "fattura.pdf.exe.pdf"),
        ("dol\u202efdp.exe", "dolfdp.exe.pdf"),
        ("a\r\nSet-Cookie: x", "aSet-Cookie x.pdf"),
        ("caffe\u0300.pdf", "caffè.pdf"),
        ("x" * 300 + ".pdf", "x" * 116 + ".pdf"),
    ],
)
def test_il_nome_si_pulisce(nome: str, atteso: str) -> None:
    assert ff.nome_pulito(nome, ff.PDF) == atteso


def test_un_nome_che_non_resta_si_rifiuta() -> None:
    for storto in ("", ".pdf", "...", "\u202e", "cartella/"):
        with pytest.raises(ff.FileNonValido, match=ff.E_NOME):
            ff.nome_pulito(storto, ff.PDF)
