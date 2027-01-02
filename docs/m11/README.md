# M11 — Testing integrato e validazione: record di milestone

Record datato (HCM-15 §9). Stato del lavoro corrente: [`HANDOFF.md`](../../HANDOFF.md). DoR e ondate: [01_DoR_M11.md](01_DoR_M11.md). Che cosa è provato e che cosa manca: [Mappa_prove.md](Mappa_prove.md).

Questo file è l'**indice** di M11: evidenze, revisioni e residui stanno in `pacchetti/`. Le decisioni restano in [`docs/DECISIONI.md`](../DECISIONI.md).

| Campo | Valore |
|---|---|
| Milestone | M11 — Testing integrato e validazione (HCM-15 §M11, r.233-243; tabella r.605-611) |
| Prerequisiti | G-M06, G-M07, G-M08, G-M09 e G-M10 firmati il 2027-01-02, dopo l'avvio: partenza anticipata su richiesta del titolare (DoR §1, P1) |
| Avvio | 2027-01-02 |
| Ondate | 7 |
| Decisioni | Ondate = DEC-212; ondata 1 = DEC-213; ondata 2 = DEC-214…216; ondata 3 = DEC-217 e DEC-218; ondata 4 = DEC-222…224 |
| Gate | G-M11: non ancora preparato |
| Revisione baseline | 1.1 |

## Pacchetti

| Ondata | W | Stato implementazione | Stato verifica |
|---|---|---|---|
| 1 | W-ARC-019 Mappa delle prove (record: [W-ARC-019_ondata1.md](pacchetti/W-ARC-019_ondata1.md)) | IN_PROGRESS: il pacchetto si chiude nell'ondata 7 | PASS della sola ondata 1, e solo con `ci-ok` verde della sua PR |
| 1 | W-SEC-015 Cancelli della CI (stesso record) | IN_PROGRESS: resto nell'ondata 5 | come sopra |
| 2 | W-ARC-019 Dati in più misure e tempi (record: [W-ARC-019_ondata2.md](pacchetti/W-ARC-019_ondata2.md); misure: [benchmark/](benchmark/README.md)) | IN_PROGRESS: il pacchetto si chiude nell'ondata 7 | PASS della sola ondata 2, e solo con `ci-ok` verde della sua PR |
| 3 | W-ARC-019 Carico oltre il limite e guasti (record: [W-ARC-019_ondata3.md](pacchetti/W-ARC-019_ondata3.md); misure: [benchmark/](benchmark/README.md)) | IN_PROGRESS: il pacchetto si chiude nell'ondata 7 | PASS della sola ondata 3, e solo con `ci-ok` verde della sua PR |
| 4 | W-SEC-013 Ripristino, W-ARC-014 versione annullata, W-ARC-019 (record: [W-ARC-019_ondata4.md](pacchetti/W-ARC-019_ondata4.md); runbook: [Ripristino.md](Ripristino.md)) | IN_PROGRESS: W-ARC-019 si chiude nell'ondata 7; di W-SEC-013 e W-ARC-014 resta lo staging (M12) | PASS della sola ondata 4, e solo con `ci-ok` verde della sua PR |
