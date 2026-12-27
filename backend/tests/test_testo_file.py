"""Il testo dentro i file (W-CHT-020; CA-CHT-020-01; DEC-187, DEC-188). Con i programmi veri: dove mancano le prove che li usano
risultano SKIPPED = NOT_RUN. File SINTETICI."""

# ruff: noqa: E501, S603 (righe lunghe nei test; comandi costanti)
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from hcm_backend import formati_file as ff
from hcm_backend import recinto
from hcm_backend import testo_file as tf
from tests.file_di_prova import PDF, SCANSIONE, office, pdf, png, word


def _strumenti() -> bool:
    if any(shutil.which(x) is None for x in tf.STRUMENTI):
        return False
    return {"ita", "osd"} <= tf._lingue()


# in CI i programmi ci devono essere: mancando, le prove falliscono invece di risultare saltate
OBBLIGATORI = os.environ.get("HCM_STRUMENTI_REQUIRED") == "1"
con_strumenti = pytest.mark.skipif(
    not OBBLIGATORI and not _strumenti(), reason="poppler o tesseract (ita) non installati"
)


@con_strumenti
def test_ca_cht_020_pdf_con_testo_scansione_e_foto() -> None:
    x = tf.leggi(ff.PDF, pdf(b"Il deambulatore si ritira in sede", b"Seconda pagina: gioved\xec chiuso"))
    assert x.esito == "completo"
    assert "deambulatore si ritira" in x.testo and "giovedì chiuso" in x.testo
    for tipo, dati in ((ff.PDF, pdf(None)), (ff.PNG, SCANSIONE)):
        x = tf.leggi(tipo, dati)
        assert x.esito == "completo" and "guanti monouso" in x.testo and "Lambrate" in x.testo
    # una scansione fra due pagine di testo
    x = tf.leggi(ff.PDF, pdf(b"Pagina di apertura", None, b"Pagina di chiusura"))
    assert x.testo.index("apertura") < x.testo.index("magazzino") < x.testo.index("chiusura")


@con_strumenti
def test_limiti_di_un_pdf(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tf, "PAGINE", 2)
    x = tf.leggi(ff.PDF, pdf(b"Pagina numero uno qui", b"Pagina numero due qui", b"Pagina numero tre qui"))
    assert x.esito == "parziale" and "due" in x.testo and "tre" not in x.testo
    monkeypatch.setattr(tf, "PAGINE_OCR", 1)
    x = tf.leggi(ff.PDF, pdf(None, None))
    assert x.esito == "parziale" and x.testo.count("Lambrate") == 1
    monkeypatch.setattr(tf, "TEMPO_FILE_S", -1.0)
    assert tf.leggi(ff.PDF, pdf(None)) == ("", "non_leggibile")
    x = tf.leggi(ff.PDF, pdf(b"Pagina numero uno qui", None))
    assert x.esito == "parziale" and "uno" in x.testo


@con_strumenti
def test_file_guasti_o_senza_parole() -> None:
    assert tf.leggi(ff.PDF, PDF) == ("", "non_leggibile")
    assert tf.leggi(ff.PNG, SCANSIONE[:200]) == ("", "non_leggibile")
    assert tf.leggi(ff.JPEG, b"\xff\xd8 niente") == ("", "non_leggibile")
    assert tf.leggi(ff.PNG, png()).esito in ("vuoto", "non_leggibile")


def test_i_programmi_non_ricevono_credenziali_e_hanno_un_limite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HCM_S3_SECRET_KEY", "RISERVATO")
    assert tf._lancia(tmp_path, "sh", "-c", "env > uscita; ulimit -v >> uscita; ulimit -c >> uscita")
    uscita = (tmp_path / "uscita").read_text()
    assert "RISERVATO" not in uscita and "HCM_" not in uscita
    assert uscita.split()[-2:] == [str(tf.MEMORIA // 1024), "0"]
    monkeypatch.setattr(tf, "USCITA", 1024)
    assert not tf._lancia(tmp_path, "sh", "-c", "head -c 5000 /dev/zero > grande")
    assert (tmp_path / "grande").stat().st_size <= 1024
    monkeypatch.setattr(tf, "TEMPO_PASSO_S", 1)
    assert not tf._lancia(tmp_path, "sleep", "5")


@pytest.mark.parametrize("tipo", ["INET", "UNIX"])
def test_i_programmi_non_hanno_la_rete(tmp_path: Path, tipo: str) -> None:
    apre = [sys.executable, "-c", f"import socket; socket.socket(socket.AF_{tipo}, socket.SOCK_STREAM)"]
    assert subprocess.run(apre, check=False).returncode == 0  # fuori dal recinto si puo
    assert not tf._lancia(tmp_path, *apre)
    assert tf._lancia(tmp_path, sys.executable, "-c", "import socket")
    # nemmeno un programma avviato dal programma
    assert not tf._lancia(tmp_path, "sh", "-c", f"'{apre[0]}' -c '{apre[2]}'")


def test_senza_recinto_non_si_apre_nulla(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(recinto, "_ARCHITETTURE", {})
    assert recinto.main(["touch", str(tmp_path / "x")]) == recinto.SENZA_RECINTO
    assert not (tmp_path / "x").exists()
    monkeypatch.setattr(tf, "STRUMENTI", ())
    monkeypatch.setattr(tf, "_lingue", lambda: frozenset({"ita", "osd"}))
    tf.verifica_strumenti()
    monkeypatch.setattr(recinto, "__file__", str(tmp_path / "manca.py"))
    with pytest.raises(tf.StrumentoMancante, match="recinto"):
        tf.verifica_strumenti()
    with pytest.raises(tf.Interrotto):  # un guasto nostro non e un difetto del file
        tf.leggi(ff.WORD, word("buono"))
    monkeypatch.undo()
    monkeypatch.setattr(tf, "_lingue", lambda: frozenset({"eng"}))
    monkeypatch.setattr(tf, "STRUMENTI", ())
    with pytest.raises(tf.StrumentoMancante, match="ita"):
        tf.verifica_strumenti()
    monkeypatch.setattr(recinto, "SENZA_RECINTO", 7)
    with pytest.raises(tf.StrumentoMancante, match="recinto"):
        tf._lancia(tmp_path, "sh", "-c", "exit 7")


def test_un_programma_caduto_o_lento_si_riprova(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(tf.Interrotto, match="sh: -9"):
        tf._esegui(tmp_path, "sh", "-c", "kill -9 $$")
    monkeypatch.setattr(tf, "TEMPO_PASSO_S", 0)
    for tipo, dati in ((ff.PDF, pdf(None)), (ff.PNG, SCANSIONE), (ff.WORD, word("buono"))):
        with pytest.raises(tf.Interrotto):
            tf.leggi(tipo, dati)


def test_programma_mancante_e_un_guasto_del_lettore(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(tf.StrumentoMancante):
        tf._lancia(tmp_path, "programma-che-non-esiste")
    monkeypatch.setattr(tf, "STRUMENTI", ("prlimit", "programma-che-non-esiste"))
    with pytest.raises(tf.StrumentoMancante, match="programma-che-non-esiste"):
        tf.verifica_strumenti()


def test_word_con_parole_divise_note_e_intestazioni() -> None:
    x = tf.leggi(
        ff.WORD,
        word("Il deam|bulatore", "è pronto", altre={"word/footnotes.xml": b'<w:f xmlns:w="w"><w:t>in nota</w:t></w:f>', "word/styles.xml": b"<x><t>stile</t></x>"}),
    )  # fmt: skip
    assert x == ("Il deambulatore è pronto in nota", "completo")
    assert tf.leggi(ff.WORD, word()) == ("", "vuoto")


def test_excel_testi_numeri_e_nomi_dei_fogli() -> None:
    dati = office(ff.EXCEL, altre={
        "xl/sharedStrings.xml": b"<sst><si><t>Guanti</t></si><si><r><t>Masche</t></r><r><t>rine</t></r></si></sst>",
        "xl/worksheets/sheet1.xml": b'<worksheet><c t="s"><v>0</v></c><c><v>4471</v></c><c t="inlineStr"><is><t>in riga</t></is></c></worksheet>',
    })  # fmt: skip
    x = tf.leggi(ff.EXCEL, dati)
    assert x.esito == "completo" and set(x.testo.split()) == {"Guanti", "Mascherine", "4471", "in", "riga"}


def test_excel_commenti_delle_celle() -> None:
    dati = office(ff.EXCEL, altre={
        "xl/comments1.xml": b"<comments><comment><text><r><t>da ordinare</t></r></text></comment></comments>",
        "xl/threadedComments/threadedComment1.xml": b"<ThreadedComments><threadedComment><text>urgente</text></threadedComment></ThreadedComments>",
    })  # fmt: skip
    assert {"da", "ordinare", "urgente"} <= set(tf.leggi(ff.EXCEL, dati).testo.split())


def test_in_un_foglio_pieno_di_numeri_si_trovano_le_parole() -> None:
    celle = b"".join(b"<c><v>%d</v></c>" % n for n in range(10**9, 10**9 + 30_000))
    dati = office(ff.EXCEL, altre={"xl/worksheets/sheet1.xml": b"<w>" + celle + b"</w>", "xl/sharedStrings.xml": b"<sst><si><t>Deambulatore</t></si></sst>"})  # fmt: skip
    x = tf.leggi(ff.EXCEL, dati)
    assert x.esito == "parziale" and "Deambulatore" in x.testo


def test_office_ostile_o_guasto(monkeypatch: pytest.MonkeyPatch) -> None:
    entita = b'<!DOCTYPE x [<!ENTITY a "aaaaaaaaaa">]><x><t>&a;</t></x>'
    assert tf.leggi(ff.WORD, word(altre={"word/header1.xml": entita})) == ("", "non_leggibile")
    assert tf.leggi(ff.WORD, b"PK niente") == ("", "non_leggibile")
    sconosciuta = b'<?xml version="1.0" encoding="foo"?><x><t>a</t></x>'
    assert tf.leggi(ff.WORD, word(altre={"word/header1.xml": sconosciuta})) == ("", "non_leggibile")
    x = tf.leggi(ff.WORD, word("prima parte", altre={"word/header1.xml": b"<x><t>rotto"}))
    assert x.esito == "parziale" and x.testo.startswith("prima parte")
    monkeypatch.setattr(tf, "XML_VOCE", 100_000)
    x = tf.leggi(ff.WORD, word("testo", altre={"word/header1.xml": b"<x>" + b" " * 5_000_000}))
    assert x == ("testo", "parziale")
    assert tf.leggi("text/plain", b"ciao") == ("", "non_leggibile")


def test_testo_tagliato_e_ripulito(monkeypatch: pytest.MonkeyPatch) -> None:
    assert tf.pulito("a\x00b\n\n c\u200b\ud800 d") == ("a b c d", False)
    monkeypatch.setattr(tf, "TESTO_MASSIMO", 9)
    assert tf.leggi(ff.WORD, word("uno due tre quattro")) == ("uno due t", "parziale")
