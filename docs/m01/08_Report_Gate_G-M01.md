# M01 / 5 — Report di gate G-M01

Data 2026-12-02. Milestone M01 "Progettazione tecnica", pacchetto `W-ARC-020` (issue [#9](https://github.com/simonegaro32-art/HCM/issues/9)). Baseline 1.1 integra. Commit di riferimento: `main` dopo la PR #13 (`3cce1db`).

## 1. Elementi del gate (HCM-15 r.101)

| Elemento | Evidenza | Esito verifica |
|---|---|---|
| Baseline revisionata | [01_Riesame_baseline_TBD.md](01_Riesame_baseline_TBD.md): integrità 19/19, 4 discrepanze minori registrate, TBD pertinenti valutati. PR #10 | PASS (review documentale) |
| Configurazione Harness verificata | H0 PASS ([verbale](../boot/H0_Verbale_Firma.md)); HT-13 e HT-21 PASS ([07](07_Verbale_HT-13_HT-21.md), PR #13) | PASS, con residui HT-15 (DEC-08) e hook nei thread (DEC-12) |
| Contratti pertinenti e DoR | [05_DoR_M02.md](05_DoR_M02.md): 15 schede, ordine a ondate, decisioni DEC-15…19. PR #11, #12 | PASS (review documentale) |
| CI plan | [06_Piano_CI_dati_sintetici.md](06_Piano_CI_dati_sintetici.md). PR #12 | PASS (review documentale) |
| Registro rischi | [04_Registro_rischi.md](04_Registro_rischi.md), 17 rischi. PR #10 | PASS (review documentale) |
| Nessuna autorizzazione implicita a codice o acquisti | Nessun codice applicativo in M01; nessun acquisto; DEC-17 (M02 solo locale/CI), DEC-19 (nessuna iscrizione Apple) | PASS |

Tutte le PR di M01 (#10–#13) sono state unite con `ci-ok` verde tramite `hcm_merge_pr.py` (DEC-14).

## 2. Requisito e accettazione

| ID | Stato implementazione | Stato verifica | Nota |
|---|---|---|---|
| REQ-ARC-020 | IN_PROGRESS | — | È un vincolo di processo che vale per tutte le milestone: si chiude solo al gate di rilascio (M12) |
| CA-ARC-020-01 | — | PASS **per il perimetro M01** | Campione: le 5 consegne di M01 hanno ciascuna requisito, dipendenze, prova ed evidenza (PR, CI, verbale). Il CA va ripetuto a ogni gate |
| GX-ARC-020 | — | NOT_RUN | Simulare un gate con test bloccante e feature incompleta: da eseguire al primo gate con codice (G-M02). Il meccanismo "CI rossa = niente merge" è già provato da HT-19 (PR #2) |

## 3. Residui e azioni

| # | Residuo | Owner | Quando |
|---|---|---|---|
| 1 | Nessuna branch protection (HT-15, DEC-08) | titolare | Rivalutare con altri collaboratori o prima di M12 |
| 2 | Hook non caricati nei thread di progetto (DEC-12) | titolare + agente | Rivalutare prima di M02 |
| 3 | TBD-16, 17, 25, 26, 27 aperti (TBD-27 chiuso in parte da M01) | titolare | TBD-25 prima dei W che usano provider; TBD-26 in M06–M07 |
| 4 | Staging, KMS cloud, backup geografico assenti in M02 (DEC-17) | titolare | Scelta del provider prima di M11 |
| 5 | iPhone rinviato, distribuzione senza store (DEC-19) | titolare | Da riconsiderare dopo la v1 Android |
| 6 | Quota mensile di GitHub Actions da tenere sotto controllo | agente | Ogni W che aggiunge job pesanti |
| 7 | Verifica letterale delle fonti originarie non possibile (TBD-16) | — | Nessuna chiusura implicita |
| 8 | Metodo di stima senza consuntivi | agente | Ricalibrare dopo i primi 3 W di M02 |

## 4. Esito

**G-M01: PASS con residui**, nessun residuo bloccante per avviare M02. M02 parte dall'ondata 1 (W-ARC-014 pipeline, W-ARC-002 scheletro backend), un pacchetto alla volta.

Il passaggio di M01 **non** autorizza da solo acquisti, servizi a pagamento, pubblicazioni o modifiche sostanziali (HCM-15 r.101).

## 5. Firma del titolare

**G-M01 PASS con residui**, firmato dal titolare il 2026-12-02 alle 10:56 (Roma) con la scheda "Sì, firmo G-M01" nel thread di progetto di M01. M01 è chiusa; M02 può partire secondo [05_DoR_M02.md](05_DoR_M02.md), un pacchetto W alla volta.
