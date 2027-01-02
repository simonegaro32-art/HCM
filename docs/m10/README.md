# M10 — Reporting: record di milestone

Record datato (HCM-15 §9). Stato del lavoro corrente: [`HANDOFF.md`](../../HANDOFF.md). DoR e ondate: [01_DoR_M10.md](01_DoR_M10.md).

Questo file è l'**indice** di M10: evidenze, revisioni e residui stanno in `pacchetti/W-xxx.md`. Le decisioni restano in [`docs/DECISIONI.md`](../DECISIONI.md).

| Campo | Valore |
|---|---|
| Milestone | M10 — Reporting (HCM-15 §M10, r.219-229; tabella r.590-605) |
| Prerequisiti | G-M06, G-M07, G-M08 e G-M09 firmati il 2027-01-02, dopo l'avvio: partenza anticipata su richiesta del titolare (DoR §1, P1) |
| Avvio | 2027-01-01 |
| Ondate | 6 |
| Decisioni | Ondate = DEC-191; ondata 1 = DEC-192…194; ondata 2 = DEC-195…197; ondata 3 = DEC-198…201; ondata 4 = DEC-202…204; ondata 5 = DEC-205…208; ondata 6 = DEC-209…211 |
| Gate | G-M10: PASS con residui, firmato dal titolare il 2027-01-02 ([report](G-M10_Report_Gate.md), [guida L13](L13_Guida_Prova_M10.md)) |
| Revisione baseline | 1.1 |

## Pacchetti

| Ondata | W | Stato implementazione | Stato verifica |
|---|---|---|---|
| 1 | W-REP-002 Indicatori sulle visite (record dell'ondata: [W-REP-002.md](pacchetti/W-REP-002.md)) | IMPLEMENTED | PASS solo con `ci-ok` verde della PR dell'ondata |
| 1 | W-REP-001 Statistiche della Direzione | IMPLEMENTED; esportazione aggiunta nell'ondata 5; personalizzazione aggiunta nell'ondata 4 | come sopra |
| 1 | W-REP-006 Più sedi | IMPLEMENTED; esportazione e approfondimento aggiunti nell'ondata 5; confronti aggiunti nell'ondata 4 | come sopra |
| 1 | W-REP-008 Nessun obiettivo di prestazione | IMPLEMENTED | come sopra |
| 1 | W-REP-009 Calcolo su richiesta | IMPLEMENTED; lavori P4 e risultati temporanei aggiunti nell'ondata 5 | come sopra |
| 2 | W-REP-004 Uso di operatori e mezzi (record dell'ondata: [W-REP-004.md](pacchetti/W-REP-004.md)) | IMPLEMENTED; andamento nel tempo aggiunto nell'ondata 4 | PASS solo con `ci-ok` verde della PR dell'ondata |
| 2 | W-REP-003 Chilometri e viaggi | IMPLEMENTED; costo logistico (KPI-LOG-10) aggiunto nell'ondata 3 | come sopra |
| 3 | W-REP-005 Costi, ricavi e margini stimati (record dell'ondata: [W-REP-005.md](pacchetti/W-REP-005.md)) | IMPLEMENTED; confronti aggiunti nell'ondata 4 | PASS solo con `ci-ok` verde della PR dell'ondata |
| 4 | W-REP-001, W-REP-006 Pagina personale, confronti e andamento (record dell'ondata: [W-REP-001.md](pacchetti/W-REP-001.md)) | IMPLEMENTED | PASS solo con `ci-ok` verde della PR dell'ondata |
| 5 | W-REP-007 Report e file, W-REP-009 (resto), approfondimento di W-REP-006 (record dell'ondata: [W-REP-007.md](pacchetti/W-REP-007.md)) | IMPLEMENTED | PASS solo con `ci-ok` verde della PR dell'ondata |
| 6 | W-HUB-013 Esportazioni operative, UA-10, guida e report (record dell'ondata: [W-HUB-013.md](pacchetti/W-HUB-013.md)) | IMPLEMENTED | PASS solo con `ci-ok` verde della PR dell'ondata; L13 col titolare NOT_RUN |
