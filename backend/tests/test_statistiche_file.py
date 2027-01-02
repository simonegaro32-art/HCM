"""I file delle statistiche: PDF, Excel e CSV dallo stesso risultato (W-REP-007; ST-T28; STAT-020; DEC-207). Senza database."""

# ruff: noqa: E501, RUF001 (righe lunghe nei test; caratteri speciali voluti)
from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from hcm_backend import documento, indicatori, pdf
from hcm_backend import statistiche_file as file
from hcm_backend.documento import Numero, Tabella
from hcm_backend.statistiche import RepEsito
from tests.documenti_ambiente import formati_xlsx, leggi_csv, leggi_pdf, leggi_xlsx

HUB = Path(__file__).resolve().parents[2] / "frontend" / "src"
SEDE, SEDE_2 = ({"id": f"00000000-0000-0000-0000-00000000000{i}", "name": n, "timezone": "Europe/Rome"} for i, n in ((1, "=Roma; «Nord»"), (2, "Łódź")))  # fmt: skip


def misura(chiave: str, valore: float | None, **x: Any) -> dict[str, Any]:
    q = {"status": "complete", "reason": None, "valid_count": 1, "expected_count": 1}
    return {"metric_key": chiave, "measure": "count", "unit": "visite", "value": valore, "numerator": None, "denominator": None, "quality": {**q, **x.pop("q", {})}, **x}  # fmt: skip


RITARDO = {"measure": "rate", "unit": "percento", "numerator": 1, "denominator": 3}
MISURE = [
    misura("KPI-VIS-04", 1234),
    misura("KPI-VIS-14", 100 / 3, **RITARDO),
    misura("KPI-VIS-18", None, unit="ore", q={"status": "unavailable", "reason": "zero_denominator", "valid_count": 0, "expected_count": 0}),
    misura("KPI-ECO-11", -12.5, measure="total", unit="euro", q={"status": "partial", "reason": "missing_rate", "valid_count": 2, "expected_count": 3}),
]  # fmt: skip


def esito(**x: Any) -> RepEsito:
    return RepEsito.model_validate(
        {
            "period_start": "2026-10-01", "period_end": "2026-11-01", "period_state": "concluso", "sites": [SEDE, SEDE_2], "filters": {"service_id": None, "priority": "urgente", "kind": None},
            "data_as_of": datetime(2026, 11, 2, 8, 30, tzinfo=UTC), "metric_version": indicatori.VERSIONE, "results": MISURE,
            "reasons": [{"outcome": "annullata", "reason_code": "richiesta_paziente", "count": 2, "share": 100.0}], "qualifications": None, "services": None,
            "missing_rates": [{"kind": "ricavo_prestazione", "id": SEDE["id"], "name": "-Prelievo"}], "parts": None, **x,
        }
    )  # fmt: skip


def tre(e: RepEsito, titolo: str | None = None) -> tuple[list[dict[str, str]], dict[str, Any], str]:
    d = file.documento(e, titolo, None, "Europe/Rome")
    return leggi_csv(documento.scrivi(d, "csv")), leggi_xlsx(documento.scrivi(d, "xlsx")), "\n".join(leggi_pdf(documento.scrivi(d, "pdf")))  # fmt: skip


def italiano(v: str) -> float | None:
    return float(v.replace(",", ".")) if v else None


def test_st_t28_i_tre_formati_hanno_gli_stessi_numeri_e_gli_stessi_metadati() -> None:
    righe, fogli, testo = tre(esito(), "Mensile")
    numeri = {(r["Codice"], r["Misura"]): r for r in righe if not r["Voce"]}
    for m in MISURE:
        r, chiave = numeri[m["metric_key"], m["measure"]], (m["metric_key"], m["measure"])
        assert italiano(r["Valore"]) == (None if m["value"] is None else pytest.approx(m["value"], abs=0.05))
        assert (r["Fatti usati"], r["Fatti attesi"]) == tuple(str(m["quality"][k]) for k in ("valid_count", "expected_count"))  # fmt: skip
        assert (italiano(r["Numeratore"]), italiano(r["Denominatore"])) == (m["numerator"], m["denominator"]), chiave  # fmt: skip
        assert (r["Unità"], r["Base"]) == {"visite": ("visite", "effettivo"), "percento": ("percento", "effettivo"), "ore": ("ore", "effettivo"), "euro": ("euro", "stimato")}[m["unit"]], chiave  # fmt: skip
        assert (r["Dati aggiornati al"], r["Versione"]) == ("02/11/2026 09:30", indicatori.VERSIONE), chiave
        assert (r["Primo giorno"], r["Ultimo giorno"]) == ("01/10/2026", "31/10/2026")
        assert (r["Stato del periodo"], r["Filtri"]) == ("concluso", "priorità urgente")
    assert (
        numeri["KPI-ECO-11", "total"]["Qualità"] == "parziale"
        and numeri["KPI-ECO-11", "total"]["Base"] == "stimato"
    )
    # come li mostra Excel: il segno % non moltiplica per cento
    formati = formati_xlsx(documento.scrivi(file.documento(esito(), "Mensile", None, "Europe/Rome"), "xlsx"))
    assert [formati[k] for k in ("Visite completate", "Visite in ritardo, in percentuale", "Margine diretto stimato")] == [["#,##0"], ['#,##0.0"%"'], ['#,##0.00" €"']]  # fmt: skip
    # il foglio Dettaglio e il CSV sono la stessa tabella
    testa, *corpo = fogli["Dettaglio"]
    assert testa == list(righe[0]) and len(corpo) == len(righe)
    for a, b in zip(corpo, righe, strict=True):
        for x, y in zip([*a, *[None] * (len(testa) - len(a))], b.values(), strict=True):
            assert (
                (x == pytest.approx(italiano(y), abs=1e-5))
                if isinstance(x, float)
                else (x or "") == y.removeprefix("'")
            )
    # quello che si legge: gli stessi numeri nel PDF e nel primo foglio
    report = fogli["Report"]
    valori = {r[0]: r[2] for r in report if len(r) == 3}
    assert valori["Visite completate"] == 1234 and valori["Margine diretto stimato"] == -12.5
    for frase in ("Mensile", "1.234", "33,3%", "-12,50 €", "1 su 3", "Non calcolabile", "dal 01/10/2026 al 31/10/2026", "priorità urgente", "02/11/2026 09:30", "ricavo di -Prelievo",
                  "Lo chiede il paziente", "Dato parziale, 2 su 3: mancano delle tariffe"):  # fmt: skip
        assert frase in re.sub(r"\n(?=\S)", " ", testo) or frase in testo, frase
        if frase[0].isalpha() and "," not in frase:
            assert any(frase in str(c) for r in report for c in r), frase
    for k in ("KPI-VIS-04", "KPI-ECO-11"):
        assert any(indicatori.REGISTRO[k].definizione in r for r in fogli["Definizioni"])
    assert not any("KPI-LOG-01" in r for r in fogli["Definizioni"]), "solo cio che c'e nel report"


def test_il_csv_da_solo_dice_che_il_periodo_non_e_finito_e_perche_un_numero_manca() -> None:
    def prestazione(**x: Any) -> dict[str, Any]:
        vuoti = {
            k: None for k in ("cost", "mean_cost", "revenue", "margin", "margin_rate", "unproductive_cost")
        }
        zeri = {k: 0 for k in ("cost_count", "revenue_count", "margin_count", "unproductive", "unproductive_count")}  # fmt: skip
        return {"name": "Prelievo", "completed": 2, **vuoti, **zeri, **x}

    gratis = prestazione(name="Gratis", cost=8, mean_cost=4, revenue=0, margin=-8, cost_count=2, revenue_count=2, margin_count=2)  # fmt: skip
    futuro = parte(period_state="futuro")
    righe = tre(esito(period_state="in_corso", filters={"service_id": None, "priority": None, "kind": None}, services=[prestazione(), gratis, prestazione(name="Mai", completed=0)], parts=[futuro, futuro]))[0]  # fmt: skip
    assert {(r["Primo giorno"], r["Stato del periodo"]) for r in righe} == {("01/10/2026", "non finito"), ("01/09/2026", "non cominciato")}  # fmt: skip
    assert {r["Filtri"] for r in righe} == {"nessuno"}
    perche = {(r["Voce"], r["Misura"]): r["Motivo"] for r in righe if r["Voce"]}
    assert perche["Prelievo", "revenue"] == "mancano delle tariffe"
    assert "i tempi o i chilometri" in perche["Prelievo", "mean_cost"]
    assert perche["Gratis", "margin_rate"] == "il ricavo è zero" and perche["Gratis", "cost"] == ""
    assert perche["Mai", "mean_cost"] == "nel periodo non c'è niente su cui calcolarlo"


def test_un_nome_scritto_da_una_persona_non_diventa_una_formula() -> None:
    d = documento.Documento("t", [], [], [], Tabella("d", ["a"], [["=1+1"], ["+1"], ["-1"], ["@x"], ["\t=1"], ["\r=1"], ["a;b\n\"c"], [Numero(-1.5, 1)], [Numero(-1e-9)], [None]]), Tabella("d", ["a"], []), datetime.now(UTC))  # fmt: skip
    righe = [r["a"] for r in leggi_csv(documento.scrivi(d, "csv"))]
    assert righe[:8] == ["'=1+1", "'+1", "'-1", "'@x", "'\t=1", "'\r=1", 'a;b\n"c', "-1,5"] and righe[8] == "0"  # fmt: skip
    assert [r[0] for r in leggi_xlsx(documento.scrivi(d, "xlsx"))["Dettaglio"][1:5]] == ["=1+1", "+1", "-1", "@x"], "testo, non formula"  # fmt: skip


def test_il_pdf_scrive_i_nomi_che_puo_e_non_si_rompe_sugli_altri() -> None:
    assert pdf.pulito("Łódź è «così» €5 – d’Arco ș 漢\x00\n(") == "Lódz è «così» €5 – d’Arco s ?  ("
    testo = tre(esito(), "a(b)\\c")[2]
    assert "a(b)\\c" in testo and "=Roma; «Nord», Lódz" in testo
    righe = pdf.a_capo("x" * 300 + " fine", 100, 9)
    assert "".join(righe).replace(" ", "") == "x" * 300 + "fine"
    assert all(pdf.larghezza(r, 9) <= 100 for r in righe)


def test_il_pdf_continua_su_piu_pagine_con_l_intestazione_e_tutte_le_colonne() -> None:
    larga = Tabella("Grande", ["Nome", *(f"C{i}" for i in range(20))], [[f"riga {n}", *(Numero(n * 100 + i) for i in range(20))] for n in range(60)])  # fmt: skip
    d = documento.Documento("t", [], [], [larga], Tabella("d", ["a"], []), Tabella("Definizioni", ["a"], []), datetime(2026, 1, 1, tzinfo=UTC))  # fmt: skip
    pagine = leggi_pdf(documento.scrivi(d, "pdf"))
    assert len(pagine) > 6 and all(f"Pagina {n} di {len(pagine)}" in p for n, p in enumerate(pagine, start=1))
    assert all("Nome" in p for p in pagine if "riga" in p), "l'intestazione si ripete"
    insieme = "\n".join(pagine).split("\n")
    assert all(documento.numero(n * 100 + i, 0) in insieme for n in range(60) for i in range(20))


def parte(**x: Any) -> dict[str, Any]:
    return {"period_start": "2026-09-01", "period_end": "2026-10-01", "period_state": "concluso", "site": None, "results": MISURE[:2], "differences": None, "missing_rates": None, **x}  # fmt: skip


def test_confronti_altro_periodo_sedi_e_andamento() -> None:
    diff = [
        {"metric_key": "KPI-VIS-04", "measure": "count", "absolute": -3, "relative": None, "reason": None},
        {"metric_key": "KPI-VIS-14", "measure": "rate", "absolute": None, "relative": None, "reason": "period_not_finished"},
    ]  # fmt: skip
    righe, fogli, testo = tre(esito(parts=[parte(differences=diff)]))
    r = next(r for r in fogli["Report"] if r and r[0] == "Visite completate")
    assert r[1:] == [1234, 1234, -3]
    assert "(30 giorni contro 31)" in testo and "Non si confronta: uno dei due periodi non è finito" in testo.replace("\n", " ")  # fmt: skip
    differenze = [
        x for x in righe if x["Voce"].startswith("Differenza con il periodo dal 01/09/2026 al 30/09/2026")
    ]
    assert [(x["Valore"], x["Unità"], x["Qualità"]) for x in differenze] == [("-3", "visite", "completo"), ("", "punti percentuali", "non disponibile")]  # fmt: skip

    righe, fogli, _ = tre(
        esito(
            parts=[
                parte(site=SEDE),
                parte(site=SEDE_2, results=[MISURE[0], misura("KPI-VIS-14", None, **RITARDO)]),
            ]
        )
    )
    testa = next(r for r in fogli["Report"] if r and r[0] == "Indicatore")
    assert testa == ["Indicatore", SEDE["name"], SEDE_2["name"], "Tutte insieme"]
    r = next(r for r in fogli["Report"] if r and r[0] == "Visite in ritardo, in percentuale")
    assert r[2] == "Non calcolabile", "un dato che manca in una sede non e zero"
    assert {x["Sede"] for x in righe} == {"'=Roma; «Nord», Łódź", "'=Roma; «Nord»", "Łódź"}

    _, fogli, _ = tre(esito(parts=[parte(), parte(period_state="futuro")], period_state="in_corso"))
    prime = [r[0] for r in fogli["Report"] if r]
    assert "dal 01/09/2026 al 30/09/2026 (non cominciato)" in prime and "Tutto il periodo" in prime
    assert any(str(p).startswith("Attenzione: il periodo non è ancora finito") for p in prime)
    # un totale parziale accanto a uno intero si dice, in tutti e due i file da leggere
    casi: tuple[dict[str, Any], ...] = ({"site": SEDE}, {"differences": []}, {})
    for p in casi:
        _, fogli, testo = tre(
            esito(
                parts=[parte(**p, results=MISURE), parte(**p, results=MISURE[:2])][
                    : 1 if "differences" in p else 2
                ]
            )
        )
        voce = SEDE["name"] if "site" in p else "dal 01/09/2026 al 30/09/2026"
        frase = f"Dato parziale per «Margine diretto stimato»: {voce} (2 su 3), "
        assert any(frase in str(c) for r in fogli["Report"] for c in r), p
        assert "Dato parziale per «Margine diretto stimato»" in testo.replace("\n", " ")


def test_un_numero_nascosto_resta_nascosto_in_tutti_i_file() -> None:
    q = {"status": "complete", "reason": None, "valid_count": 1, "expected_count": 1}
    riga = {"name": "OSS", "people": 1, "available_hours": 7, "saturation": None, "planned_service_hours": 4, "actual_service_hours": None, "actual_quality": q, "hidden": ["saturation", "actual_service_hours"]}  # fmt: skip
    righe, fogli, testo = tre(esito(qualifications=[riga]))
    mie = {r["Misura"]: r for r in righe if r["Voce"] == "OSS"}
    for campo in ("saturation", "actual_service_hours"):
        assert (mie[campo]["Valore"], mie[campo]["Motivo"]) == ("", "non mostrato: riguarda una persona sola")
    assert mie["available_hours"]["Valore"] == "7"
    assert next(r for r in fogli["Report"] if r and r[0] == "OSS") == [
        "OSS",
        1,
        7,
        "Non mostrato",
        4,
        "Non mostrato",
    ]
    assert testo.count("Non mostrato") >= 2


def test_numeri_all_italiana() -> None:
    assert [documento.numero(v, c) for v, c in ((1234567.891, 2), (-0.001, 1), (-0.06, 1), (0, 0))] == ["1.234.567,89", "0,0", "-0,1", "0"]  # fmt: skip


def _testi(percorso: str) -> str:
    return (HUB / percorso).read_text(encoding="utf-8")


def test_i_nomi_sono_quelli_della_pagina() -> None:
    api = _testi("statistiche/api.ts")
    assert dict(re.findall(r'\{ gruppo: "(\w+)", titolo: "([^"]+)" \}', api)) == file.GRUPPI
    misure = {(k, m): t for k, m, t in re.findall(r'"(KPI-[A-Z]+-\d+) (\w+)": "([^"]+)"', api)}
    assert misure == file.MISURE and len(misure) > 30
    blocco = _testi("hub/testi.ts").split("MOTIVI_ESECUZIONE", 1)[1].split("};", 1)[0]
    assert dict(re.findall(r'(\w+): "([^"]+)"', blocco)) == file.MOTIVI
    blocco = _testi("richieste/varTesti.ts").split("const ANNULLA", 1)[1].split("};", 1)[0]
    assert {**dict(re.findall(r'(\w+): "([^"]+)"', blocco)), "ricorrenza_modificata": "Sostituita da una modifica della ricorrenza"} == file.MOTIVI_ANNULLA  # fmt: skip
