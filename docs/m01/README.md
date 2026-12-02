# M01 — Progettazione tecnica: record di milestone

Record datato richiesto da HCM-15 §9 (r.340). Si aggiorna a ogni consegna. Stato del lavoro corrente: [`HANDOFF.md`](../../HANDOFF.md).

| Campo | Valore |
|---|---|
| Milestone | M01 — Progettazione tecnica (HCM-15 §4, r.93–105) |
| Pacchetto W | `W-ARC-020` — issue [#9](https://github.com/simonegaro32-art/HCM/issues/9) |
| Requisito | `REQ-ARC-020` — Sviluppo per milestone (HCM-02 r.1439) |
| Accettazione | `CA-ARC-020-01` / `TV-ARC-020`; scenario `GX-ARC-020` (HCM-14 r.521, r.629) |
| Revisione baseline | 1.1, integrità OK (`scripts/check_baseline.sh`) sul commit `ab1489a` |
| Prerequisiti | H0 PASS, firmato il 2026-12-02 ([verbale](../boot/H0_Verbale_Firma.md)) |
| Avvio | 2026-12-02, piano in 5 consegne approvato dal titolare (scheda in chat) |
| Codice applicativo | Nessuno in M01 (G-M01: "nessuna autorizzazione implicita a produrre codice") |
| Stato implementazione | IMPLEMENTED; gate G-M01 firmato il 2026-12-02 |
| Stato verifica | PASS per il perimetro M01 (GX-ARC-020 NOT_RUN, al gate G-M02) |

## Consegne

| # | Consegna | Documento | Stato |
|---|---|---|---|
| 1 | Riesame baseline e TBD | [01_Riesame_baseline_TBD.md](01_Riesame_baseline_TBD.md) | IMPLEMENTED (PR #10) |
| 1 | Metodo di stima | [02_Metodo_di_stima.md](02_Metodo_di_stima.md) | IMPLEMENTED (PR #10) |
| 1 | Piano di lavoro Git | [03_Piano_lavoro_Git.md](03_Piano_lavoro_Git.md) | IMPLEMENTED (PR #10) |
| 1 | Registro dei rischi | [04_Registro_rischi.md](04_Registro_rischi.md) | IMPLEMENTED (PR #10) |
| 2 | DoR e contratti dei 15 W di M02 | [05_DoR_M02.md](05_DoR_M02.md) | IMPLEMENTED (PR #11); decisioni DEC-15…18 approvate |
| 3 | Piano CI (L01, L12) e dati sintetici | [06_Piano_CI_dati_sintetici.md](06_Piano_CI_dati_sintetici.md) | IMPLEMENTED (PR #12); DEC-15…19 |
| 4 | Prove harness HT-13 e HT-21 | [07_Verbale_HT-13_HT-21.md](07_Verbale_HT-13_HT-21.md) | IMPLEMENTED (PR #13); HT-13 PASS, HT-21 PASS (campione singolo) |
| 5 | Report di gate G-M01 e firma del titolare | [08_Report_Gate_G-M01.md](08_Report_Gate_G-M01.md) | **G-M01 PASS con residui, firmato 2026-12-02** |

## Gate G-M01 (HCM-15 r.101) — copertura prevista

| Elemento del gate | Dove si dimostra | Stato |
|---|---|---|
| Baseline revisionata | Consegna 1, documento 01 | PASS (vedi report 08) |
| Configurazione Harness verificata | Evidenze BOOT/H0 + consegna 4 (HT-13, HT-21) | PASS (vedi report 08) |
| Contratti pertinenti e DoR | Consegna 2, documento 05 | PASS (vedi report 08) |
| CI plan | Consegna 3, documento 06 | PASS (vedi report 08) |
| Registro rischi | Consegna 1, documento 04 | PASS (vedi report 08) |

## Conteggi (HCM-15 §9)

Requisiti vigenti numerati 190, riconciliazioni trasversali 21, voci storiche non autonome 2 (HCM-13). In M01: 1 requisito assegnato (`REQ-ARC-020`), 0 implementati, 0 prove applicative eseguite.
