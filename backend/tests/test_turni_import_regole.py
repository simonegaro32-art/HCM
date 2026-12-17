"""Regole pure dell'import dei turni da Excel (W-STA-003; REQ-STA-003, DoR M05 punto 5, DEC-78): lettore
`.xlsx` interno (difese anti zip-bomb, DOCTYPE, macro, formule), conversione di date e ore, modello standard e
validazione di un gruppo operatore-giorno. Senza database. Dati sintetici."""

from __future__ import annotations

import io
import uuid
import zipfile
import zoneinfo
from datetime import date

import pytest

from hcm_backend import xlsx
from hcm_backend.turni import confini_giorno, istante_locale
from hcm_backend.turni_import import (
    INTESTAZIONI_MODELLO,
    RigaFile,
    converti_codice,
    converti_data,
    converti_ora,
    converti_tipo,
    leggi_file,
    modello,
    valida_gruppo,
)
from tests.xlsx_ambiente import costruisci

ROMA = zoneinfo.ZoneInfo("Europe/Rome")
G = date(2030, 1, 8)


def test_modello_standard_si_rilegge_e_ha_byte_stabili() -> None:
    dati = modello()
    assert dati == modello()  # stesso file a ogni download
    foglio = xlsx.leggi(dati, 10)
    assert foglio.righe[0].celle == INTESTAZIONI_MODELLO
    righe = leggi_file(dati)
    assert [(r.numero, r.codice, r.giorno, r.tipo, r.inizio, r.fine, r.errori) for r in righe] == [
        (2, "OP001", date(2027, 1, 11), "lavoro", "08:00", "13:00", []),
        (3, "OP001", date(2027, 1, 11), "pausa", "10:30", "10:45", []),
        (4, "OP001", date(2027, 1, 11), "lavoro", "15:00", "19:00", []),
    ]


def test_valori_di_excel_numeri_seriali_frazioni_e_stringhe_condivise() -> None:
    dati = costruisci(
        [
            ["Data", "Fine", "Codice operatore", "Inizio", "Tipo"],  # colonne in qualsiasi ordine
            [47491, 0.5, "A1", 0.3333333333, None],  # 2030-01-08, 12:00, 08:00, tipo vuoto = lavoro
            [47491, 1.0, 1234, "13:30", "Pausa"],  # 24:00, codice numerico, tipo maiuscolo
            [None, None, None, None, None],  # riga vuota: ignorata
            ["08/01/2030", "00:00", "B2", "18.00", "lavoro"],  # data italiana, 00:00 di fine = 24:00
        ]
    )
    righe = leggi_file(dati)
    assert [(r.numero, r.codice, r.giorno, r.tipo, r.inizio, r.fine) for r in righe] == [
        (2, "A1", G, "lavoro", "08:00", "12:00"),
        (3, "1234", G, "pausa", "13:30", "24:00"),
        (5, "B2", G, "lavoro", "18:00", "24:00"),
    ]


def test_sistema_di_date_1904() -> None:
    assert xlsx.leggi(costruisci([["x"]], data1904=True), 5).data1904
    assert converti_data(46029.0, True) == G
    assert converti_data(47491.0, False) == G


@pytest.mark.parametrize(
    ("valore", "fine", "atteso"),
    [
        (0.0, False, "00:00"),
        (0.0, True, "24:00"),
        (1.0, True, "24:00"),
        (1.0, False, None),
        (0.999999, False, None),  # arrotonda a 24:00: non e un inizio
        (1.5, False, None),  # data e ora insieme: rifiutata
        ("7:05", False, "07:05"),
        ("07:05:00", False, "07:05"),
        ("24:00", True, "24:00"),
        ("24:00", False, None),
        ("25:00", False, None),
        ("8", False, None),
        (True, False, None),
    ],
)
def test_converti_ora(valore: xlsx.Valore, fine: bool, atteso: str | None) -> None:
    assert converti_ora(valore, fine) == atteso


def test_converti_data_codice_e_tipo() -> None:
    assert converti_data("2030-02-30", False) is None
    assert converti_data(47491.5, False) is None  # con ora: non e una data pura
    assert converti_data("domani", False) is None
    assert converti_data(True, False) is None
    assert converti_codice(12.0) == "12" and converti_codice(12.5) is None and converti_codice("") is None
    assert converti_tipo("riposo") is None and converti_tipo("") == "lavoro"


def test_righe_con_errori_di_lettura_e_formule() -> None:
    dati = costruisci(
        [
            ["Codice operatore", "Data", "Inizio", "Fine", "Tipo"],
            [None, "ieri", "8", "12:00", "riposo"],
            ["A1", ("TODAY()", "47491"), "08:00", "12:00", "lavoro"],
        ]
    )
    righe = leggi_file(dati)
    assert righe[0].errori == ["codice_mancante", "data_non_valida", "ora_non_valida", "tipo_non_valido"]
    assert righe[1].errori == ["formula_non_ammessa"]  # mai il valore in cache di una formula


@pytest.mark.parametrize(
    ("dati", "codice"),
    [
        (b"non e uno zip", "file_non_xlsx"),
        (b"PK\x03\x04troncato", "file_danneggiato"),
        (costruisci([["x"]], macro=True), "file_con_macro"),
        (costruisci([["x"]], voci_extra={"xl/vbaProject.bin": b"\x00"}), "file_con_macro"),
        (
            costruisci(
                [], foglio_xml=b'<!DOCTYPE x [<!ENTITY a "aaaa">]><worksheet><sheetData/></worksheet>'
            ),
            "file_danneggiato",
        ),
        (costruisci([], foglio_xml=b"<worksheet><sheetData><row"), "file_danneggiato"),
    ],
)
def test_file_rifiutati(dati: bytes, codice: str) -> None:
    with pytest.raises(xlsx.XlsxNonValido) as exc:
        xlsx.leggi(dati, 10)
    assert exc.value.codice == codice


def test_doctype_in_utf16_e_zip_corrotto_rifiutati() -> None:
    utf16 = '<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE x [<!ENTITY a "b">]><worksheet/>'.encode(
        "utf-16"
    )
    with pytest.raises(xlsx.XlsxNonValido) as exc:
        xlsx.leggi(costruisci([], foglio_xml=utf16), 10)
    assert exc.value.codice == "file_danneggiato"
    buono = costruisci(
        [["Codice operatore", "Data", "Inizio", "Fine"], ["A1", "2030-01-08", "08:00", "12:00"]]
    )
    meta = len(buono) // 2
    rotto = buono[:meta] + bytes(b ^ 0xFF for b in buono[meta : meta + 40]) + buono[meta + 40 :]
    with pytest.raises(xlsx.XlsxNonValido) as exc:
        xlsx.leggi(rotto, 10)
    assert exc.value.codice == "file_danneggiato"


def test_bomba_di_compressione_e_troppe_voci() -> None:
    uscita = io.BytesIO()
    with zipfile.ZipFile(uscita, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("xl/workbook.xml", b"<workbook>" + b" " * (20 * 1024 * 1024) + b"</workbook>")
    with pytest.raises(xlsx.XlsxNonValido) as exc:
        xlsx.leggi(uscita.getvalue(), 10)
    assert exc.value.codice == "file_troppo_grande"
    molte = costruisci([["x"]], voci_extra={f"x/{i}.xml": b"<a/>" for i in range(xlsx.MAX_VOCI)})
    with pytest.raises(xlsx.XlsxNonValido) as exc:
        xlsx.leggi(molte, 10)
    assert exc.value.codice == "file_troppo_grande"


def test_troppe_righe_intestazione_mancante_e_file_vuoto() -> None:
    with pytest.raises(xlsx.XlsxNonValido) as exc:
        xlsx.leggi(costruisci([["a"], ["b"], ["c"]]), 2)
    assert exc.value.codice == "troppe_righe"
    for righe, codice in (
        ([["Nome", "Cognome"], ["x", "y"]], "intestazione_mancante"),
        ([], "file_vuoto"),
        ([list(INTESTAZIONI_MODELLO)], "file_vuoto"),
    ):
        with pytest.raises(xlsx.XlsxNonValido) as exc:
            leggi_file(costruisci(righe))
        assert exc.value.codice == codice


def _riga(n: int, tipo: str, da: str, a: str) -> RigaFile:
    return RigaFile(n, "A1", G, tipo, da, a, [], uuid.uuid4())  # type: ignore[arg-type]


def test_valida_gruppo_turno_spezzato_pausa_e_errori_per_riga() -> None:
    giorno = confini_giorno(G, ROMA)
    segmenti, errori = valida_gruppo(
        [
            _riga(2, "lavoro", "08:00", "12:00"),
            _riga(3, "pausa", "10:00", "10:15"),
            _riga(4, "lavoro", "15:00", "19:00"),
        ],
        G,
        ROMA,
        [giorno],
    )
    assert errori == {} and segmenti is not None
    assert [(s.tipo, s.inizio, s.fine) for s in segmenti][1] == (
        "pausa",
        istante_locale(G, "10:00", ROMA),
        istante_locale(G, "10:15", ROMA),
    )
    # pausa fuori dal lavoro: errore sulla riga della pausa
    _, errori = valida_gruppo(
        [_riga(2, "lavoro", "08:00", "12:00"), _riga(3, "pausa", "13:00", "13:15")], G, ROMA, [giorno]
    )
    assert errori == {3: "pausa_fuori_lavoro"}
    # lavoro fuori dalla parte del giorno in cui l'operatore e della sede (trasferito dalle 12)
    mezzogiorno = istante_locale(G, "12:00", ROMA)
    _, errori = valida_gruppo(
        [_riga(2, "lavoro", "08:00", "12:00"), _riga(3, "lavoro", "13:00", "15:00")],
        G,
        ROMA,
        [(giorno[0], mezzogiorno)],
    )
    assert errori == {3: "sede_non_effettiva"}
    # troppi segmenti
    molte = [_riga(i, "lavoro", f"{i:02d}:00", f"{i:02d}:30") for i in range(1, 14)]
    _, errori = valida_gruppo(molte, G, ROMA, [giorno])
    assert set(errori.values()) == {"troppi_segmenti"} and len(errori) == 13


def test_valida_gruppo_ora_inesistente_al_passaggio_all_ora_legale() -> None:
    giorno = date(2030, 3, 31)
    _, errori = valida_gruppo(
        [RigaFile(2, "A1", giorno, "lavoro", "02:30", "06:00", [], uuid.uuid4())],
        giorno,
        ROMA,
        [confini_giorno(giorno, ROMA)],
    )
    assert errori == {2: "ora_inesistente"}
