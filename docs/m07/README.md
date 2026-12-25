# M07 — Ottimizzazione avanzata: record di milestone

Record datato (HCM-15 §9). Stato del lavoro corrente: [`HANDOFF.md`](../../HANDOFF.md). DoR e ondate: [01_DoR_M07.md](01_DoR_M07.md).

Questo file è l'**indice** di M07: piani, evidenze, revisioni e residui stanno in `pacchetti/W-xxx.md`. Le decisioni restano in [`docs/DECISIONI.md`](../DECISIONI.md).

| Campo | Valore |
|---|---|
| Milestone | M07 — Ottimizzazione avanzata (HCM-15 §M07, r.177-185; tabella r.485-511) |
| Prerequisiti | G-M06 **non ancora firmato**: avvio anticipato su richiesta del titolare (DoR §1, P1) |
| Avvio | 2026-12-25 |
| Decisioni | Ondata 1 = DEC-119…121; ondata 2 = DEC-122…124; ondata 3 = DEC-125…128; ondata 4 = DEC-129…132; ondata 5 = DEC-133…135 |
| Gate | G-M07 (ondata 7) |
| Revisione baseline | 1.1 |

## Pacchetti

| Ondata | W | Stato implementazione | Stato verifica |
|---|---|---|---|
| 1 | W-OPT-007 Buffer tempi di percorrenza (record dell'ondata: [W-OPT-007.md](pacchetti/W-OPT-007.md)) | IMPLEMENTED (backend e hub) | PASS solo con `ci-ok` verde della PR dell'ondata |
| 1 | W-OPT-008 Griglia degli slot | IMPLEMENTED (backend) | come sopra |
| 1 | W-OPT-009 Scelta risorse a parità di slot | IMPLEMENTED (backend) | come sopra; coefficienti provvisori (TBD-07) |
| 1 | W-OPT-010 Presentazione degli slot | IMPLEMENTED (backend e hub) | come sopra |
| 1 | W-OPT-005 Prenotazione ordinaria e urgenze | IMPLEMENTED (ordinaria nell'ondata 1, urgenze nell'ondata 4) | PASS solo con `ci-ok` verde della PR dell'ondata 4 |
| 2 | W-OPT-013 Tempi di viaggio e navigazione (record dell'ondata: [W-OPT-013.md](pacchetti/W-OPT-013.md)) | IMPLEMENTED in parte (calcolo; fornitore finto) | PASS solo con `ci-ok` verde della PR dell'ondata; CA parziale: navigazione in W-APP-004 |
| 2 | W-OPT-016 Provider mappe indisponibile | IMPLEMENTED (backend e hub) | come sopra |
| 3 | W-OPT-004 Motore adattivo (record dell'ondata: [W-OPT-004.md](pacchetti/W-OPT-004.md)) | IMPLEMENTED (backend e hub) | PASS solo con `ci-ok` verde della PR dell'ondata |
| 3 | W-OPT-001 Ottimizzazione gerarchica | IMPLEMENTED (backend) | come sopra; urgenti provate nel motore, flusso nell'ondata 4 |
| 3 | W-OPT-003 Funzione obiettivo vigente | IMPLEMENTED (backend) | come sopra |
| 3 | W-OPT-015 Tempi massimi e classificazione esiti | IMPLEMENTED (backend e hub) | come sopra; limiti provvisori (TBD-26) |
| 3 | W-ARC-006 Solver e licenze | IMPLEMENTED (backend) | come sopra |
| 3 | W-ARC-018 Strategia algoritmica adattiva | IMPLEMENTED (backend) | come sopra |
| 4 | W-URG-001 Soglia di ritardo urgente (record dell'ondata: [W-URG-001.md](pacchetti/W-URG-001.md)) | IMPLEMENTED (backend e hub) | PASS solo con `ci-ok` verde della PR dell'ondata; valori provvisori (TBD-01, TBD-08) |
| 4 | W-URG-002 Approvazione amministrativa del ritardo | IMPLEMENTED (backend e hub) | come sopra; l'avviso all'operatore è di M08 |
| 4 | W-TER-001 Priorità operativa territoriale | IMPLEMENTED (backend e hub) | come sopra; posizione secondo il piano, non reale (M08) |
| 4 | W-TER-002 Progressione della ricerca urgente | IMPLEMENTED in parte | CA parziale: riorganizzazione nell'ondata 6 |
| 4 | W-OPT-006 Ammissibilità del ritardo urgente | IMPLEMENTED (backend) | come sopra |
| 5 | W-OPT-011 Continuità nelle ricorrenze (record dell'ondata: [W-OPT-011.md](pacchetti/W-OPT-011.md)) | IMPLEMENTED (backend e hub) | PASS solo con `ci-ok` verde della PR dell'ondata; tolleranza provvisoria (TBD-07) |
| 5 | W-ECO-001, W-ECO-002, W-ECO-003 Costo e continuità | IMPLEMENTED (backend) | come sopra; metrica provvisoria (TBD-06) |
| 5 | W-OPT-012 Orizzonti e ricorrenze | IMPLEMENTED (backend e hub) | come sopra |
| 6-7 | Gli altri pacchetti, elenco nel DoR §2 | NOT_STARTED | NOT_RUN |
