"""I file delle esportazioni operative, senza database (W-HUB-013; CA-HUB-013-01; DEC-209). Dati SINTETICI."""

# ruff: noqa: E501 (righe lunghe nei test)
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from hcm_backend import documento, esportazioni_dati, esportazioni_testi, pdf
from hcm_backend.documento import Cella, Elenco, Momento, Numero
from tests.documenti_ambiente import formati_xlsx, leggi_csv, leggi_pdf, leggi_xlsx

ORA = datetime(2030, 6, 3, 8, 30)
RIGHE: list[list[Cella]] = [
    ["Rossi", Momento(ORA), Numero(30), None],
    ['=HYPERLINK("x")', Momento(ORA, ora=False), Numero(45), "+39 055 010"],
]


def elenco(righe: list[list[Cella]] = RIGHE) -> Elenco:
    return Elenco("Visite: Sede Nord", [("Sede", "Sede Nord"), ("Filtri", "nessuno")], ["Un avviso."], ["Paziente", "Inizio", "Durata", "Telefono"], [1, 1, 1, 1], righe, ORA)  # fmt: skip


def test_le_stesse_righe_nei_tre_formati_e_nessuna_formula() -> None:
    csv_ = leggi_csv(documento.scrivi_elenco(elenco(), "csv"))
    assert [list(r.values()) for r in csv_] == [
        ["Rossi", "03/06/2030 08:30", "30", ""],
        ['\'=HYPERLINK("x")', "03/06/2030", "45", "'+39 055 010"],
    ]
    grezzo = documento.scrivi_elenco(elenco(), "xlsx")
    fogli = leggi_xlsx(grezzo)
    assert list(fogli) == ["Dati", "Informazioni"]
    # la tabella comincia dalla prima riga; 47637 e il 3 giugno 2030 per Excel
    assert fogli["Dati"][0] == ["Paziente", "Inizio", "Durata", "Telefono"]
    assert fogli["Dati"][1] == ["Rossi", 47637 + round(8.5 / 24, 8), 30]
    assert fogli["Dati"][2] == ['=HYPERLINK("x")', 47637, 45, "+39 055 010"]
    assert formati_xlsx(grezzo)["Rossi"][0] == "dd/mm/yyyy hh:mm"
    assert ["Filtri", "nessuno"] in fogli["Informazioni"] and ["Un avviso."] in fogli["Informazioni"]
    [pagina] = leggi_pdf(documento.scrivi_elenco(elenco(), "pdf"))
    for x in ("Visite: Sede Nord", "Un avviso.", "Rossi", "03/06/2030 08:30", "+39 055 010"):
        assert x in pagina


def test_senza_righe_il_file_si_apre() -> None:
    for f in ("csv", "xlsx", "pdf"):
        assert documento.scrivi_elenco(elenco([]), f)


def test_un_testo_piu_alto_della_pagina_continua_e_non_si_perde() -> None:
    parole = [f"parola{i}" for i in range(1500)]
    pagine = leggi_pdf(documento.scrivi_elenco(elenco([[" ".join(parole), None, None, "in fondo"]]), "pdf"))
    assert len(pagine) > 2
    assert re.findall(r"parola\d+", "\n".join(pagine)) == parole
    f = pdf.Foglio("x", ORA)
    f.tabella("x", ["a"], [[(" ".join(parole), False)]], [1.0])
    alti = [float(y) for p in f.pagine for y in re.findall(rb"BT \S+ \S+ Tf \S+ (\S+) Td", b"\n".join(p))]
    assert min(alti) >= pdf.MARGINE - 1, "nessuna riga sotto il bordo"


def test_gli_eventi_hanno_gli_stessi_nomi_dell_hub() -> None:
    hub = (Path(__file__).parents[2] / "frontend/src/hub/testi.ts").read_text(encoding="utf-8")
    blocco = hub.split("export const EVENTI")[1].split("\n};")[0]
    assert dict(re.findall(r'^\s*"?([a-z_.]+)"?: "(.*)",$', blocco, re.M)) == esportazioni_testi.EVENTI


def test_motivi_e_stati_hanno_le_stesse_parole_dell_hub() -> None:
    radice = Path(__file__).parents[2] / "frontend/src"
    hub = "".join(f.read_text(encoding="utf-8") for f in sorted(radice.rglob("*.ts")))
    coppie = set(re.findall(r'(?:valore: )?"?([a-z_]+)"?(?:, testo)?: "([^"]+)"', hub))
    for voci in (esportazioni_testi.MOTIVI, esportazioni_testi.PRIORITA):
        # di questo motivo l'hub non ha parole sue: scrive «Motivo registrato»
        assert set(voci.items()) - coppie <= {("ricorrenza_modificata", "Sostituita da una modifica della ricorrenza")}  # fmt: skip
    for k, x in esportazioni_testi.STATI_VISITA.items():
        assert k == "annullata" or {(k, x), (k, f"{x} (!)")} & coppie
    assert '`Altro evento su ${OGGETTO[e.aggregate_type] ?? "un elemento"}`' in hub
    assert esportazioni_testi.evento("visita.nuova", "visita") == "Altro evento su visita"


def test_un_pdf_che_perde_dei_caratteri_lo_dice() -> None:
    nota = "non sa scrivere alcuni caratteri"
    russo = documento.scrivi_elenco(elenco([["Ковальчук", None, None, "Perché?"]]), "pdf")
    assert nota in "".join(leggi_pdf(russo)).replace("\n", " ")
    assert nota not in "".join(leggi_pdf(documento.scrivi_elenco(elenco([["Niccolò", None, None, "Perché?"]]), "pdf")))  # fmt: skip


def test_niente_statistiche_costi_citofoni_o_messaggi_individuali() -> None:
    tutto = " ".join(
        " ".join([*d.rami, *(x for c in d.colonne.values() for x in c.sql)])
        for d in esportazioni_dati.REGISTRO.values()
    )
    for vietato in ("intercom", "access_notes", "economic_rate", "security_audit", "report_run", "individuale", "coordinates"):  # fmt: skip
        assert vietato not in tutto, vietato
    assert "c.kind = 'sede'" in tutto
