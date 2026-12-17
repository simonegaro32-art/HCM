"""Formati Excel propri (W-CFG-008; REQ-CFG-008, CA-CFG-008-01, DEC-79): definizioni valide e rifiutate,
lettura di un formato per righe e di uno a calendario (turni spezzati, pause, riposi, errori con riga e colonna).
Senza database. Dati sintetici."""
# ruff: noqa: E501 (righe lunghe di dati nei test)

from __future__ import annotations

from datetime import date

import pytest
from pydantic import ValidationError

from hcm_backend import xlsx
from hcm_backend.turni_formati import FormatoCalendario, FormatoRighe, NuovoFormato, leggi_con_formato
from tests.xlsx_ambiente import costruisci

G1, G2, G3 = date(2030, 1, 8), date(2030, 1, 9), date(2030, 1, 10)


def righe() -> FormatoRighe:
    return FormatoRighe(
        layout="righe", first_data_row=3, operator_code="B", date="A", start="D", end="E", kind="F",
        work_values=["L"], break_values=["P", "pausa"],
    )  # fmt: skip


def calendario() -> FormatoCalendario:
    return FormatoCalendario(
        layout="calendario",
        operator_code="A",
        date_row=2,
        first_day_column="C",
        last_day_column="E",
        first_data_row=3,
    )


@pytest.mark.parametrize(
    "definizione",
    [
        {"layout": "righe", "first_data_row": 2, "operator_code": "A", "date": "A", "start": "C", "end": "D"},
        {"layout": "righe", "first_data_row": 2, "operator_code": "a", "date": "B", "start": "C", "end": "D"},
        {
            "layout": "righe",
            "first_data_row": 2,
            "operator_code": "A",
            "date": "B",
            "start": "C",
            "end": "D",
            "kind": "E",
            "work_values": ["x"],
            "break_values": ["X"],
        },
        {
            "layout": "calendario",
            "operator_code": "C",
            "date_row": 1,
            "first_day_column": "B",
            "last_day_column": "H",
            "first_data_row": 2,
        },
        {
            "layout": "calendario",
            "operator_code": "A",
            "date_row": 1,
            "first_day_column": "B",
            "last_day_column": "ZZ",
            "first_data_row": 2,
        },
        {
            "layout": "calendario",
            "operator_code": "A",
            "date_row": 3,
            "first_day_column": "B",
            "last_day_column": "C",
            "first_data_row": 3,
        },
        {"layout": "altro"},
        {
            "layout": "righe",
            "first_data_row": 2,
            "operator_code": "A",
            "date": "B",
            "start": "C",
            "end": "D",
            "extra": 1,
        },
    ],
)
def test_definizioni_rifiutate(definizione: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        NuovoFormato.model_validate({"name": "Formato", "definition": definizione})


def test_formato_per_righe_con_valori_del_tipo_e_righe_ignorate() -> None:
    dati = costruisci(
        [
            ["Turni gennaio"],  # titolo prima dei dati
            ["Data", "Matricola", "Note", "Dalle", "Alle", "T"],
            ["08/01/2030", "A1", "x", "08:00", "12:00", "L"],
            ["08/01/2030", "A1", None, "10:00", "10:15", "p"],
            [None, None, "solo una nota", None, None, None],  # riga senza dati: ignorata
            ["08/01/2030", "A1", None, "13:00", "14:00", "ferie"],
        ]
    )
    letti = leggi_con_formato(dati, righe())
    assert [(r.riga, r.codice, r.giorno, r.tipo, r.inizio, r.fine, r.errori) for r in letti] == [
        (3, "A1", G1, "lavoro", "08:00", "12:00", []),
        (4, "A1", G1, "pausa", "10:00", "10:15", []),
        (6, "A1", G1, None, "13:00", "14:00", ["tipo_non_valido"]),
    ]


def test_formato_a_calendario_spezzati_pause_riposi_ed_errori_con_colonna() -> None:
    dati = costruisci(
        [
            ["Piano settimanale"],
            ["Codice", "Nome", "2030-01-08", "2030-01-09", "2030-01-10"],
            ["A1", "Rossi", "08:00-12:00 / 15:00-19:00 (10:00-10:15)", "R", None],
            ["B2", "Verdi", "7.00-13.00", "mattina", 8],
            [None, "senza codice", "08:00-09:00", None, None],
        ]
    )
    letti = leggi_con_formato(dati, calendario())
    assert [(r.riga, r.colonna, r.codice, r.giorno, r.tipo, r.inizio, r.fine, r.errori) for r in letti] == [
        (3, "C", "A1", G1, "lavoro", "08:00", "12:00", []),
        (3, "C", "A1", G1, "lavoro", "15:00", "19:00", []),
        (3, "C", "A1", G1, "pausa", "10:00", "10:15", []),
        (4, "C", "B2", G1, "lavoro", "07:00", "13:00", []),
        (4, "D", "B2", G2, None, None, None, ["ora_non_valida"]),
        (4, "E", "B2", G3, None, None, None, ["ora_non_valida"]),
        (5, "A", None, None, None, None, None, ["codice_mancante"]),
    ]
    assert len({r.numero for r in letti}) == len(letti)  # progressivo unico anche con piu segmenti per riga


def test_calendario_data_non_valida_parentesi_spaiata_e_file_vuoto() -> None:
    dati = costruisci(
        [["x"], ["Codice", "", "ieri", "2030-01-09", ""], ["A1", "", "08:00-09:00", "(08:00-09:00", None]]
    )
    letti = leggi_con_formato(dati, calendario())
    assert [(r.riga, r.colonna, r.errori) for r in letti] == [
        (2, "C", ["data_non_valida"]),
        (3, "D", ["ora_non_valida"]),
    ]
    with pytest.raises(xlsx.XlsxNonValido) as exc:
        leggi_con_formato(costruisci([["x"], ["Codice", "", "2030-01-08"]]), calendario())
    assert exc.value.codice == "file_vuoto"
