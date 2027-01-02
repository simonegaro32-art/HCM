# M09 — Comunicazioni: record di milestone

Record datato (HCM-15 §9). Stato del lavoro corrente: [`HANDOFF.md`](../../HANDOFF.md). DoR e ondate: [01_DoR_M09.md](01_DoR_M09.md).

Questo file è l'**indice** di M09: evidenze, revisioni e residui stanno in `pacchetti/W-xxx.md`. Le decisioni restano in [`docs/DECISIONI.md`](../DECISIONI.md).

| Campo | Valore |
|---|---|
| Milestone | M09 — Comunicazioni (HCM-15 §M09, r.205-215; tabella r.565-590) |
| Prerequisiti | G-M06, G-M07 e G-M08 firmati il 2027-01-02, dopo l'avvio: partenza anticipata su richiesta del titolare (DoR §1, P1) |
| Avvio | 2026-12-27 |
| Decisioni | Ondate = DEC-171; ondata 1 = DEC-172…174; ondata 2 = DEC-175…177; ondata 3 = DEC-178…180; ondata 4 = DEC-181…184; ondata 5 = DEC-185…188; ondata 6 = DEC-189, DEC-190 |
| Gate | G-M09: PASS con residui, firmato dal titolare il 2027-01-02, [report](G-M09_Report_Gate.md) e [guida di prova](L13_Guida_Prova_M09.md) |
| Revisione baseline | 1.1 |

## Pacchetti

| Ondata | W | Stato implementazione | Stato verifica |
|---|---|---|---|
| 1 | W-CHT-002 Canale della sede e individuali (record dell'ondata: [W-CHT-002.md](pacchetti/W-CHT-002.md)) | IMPLEMENTED | PASS solo con `ci-ok` verde della PR dell'ondata |
| 1 | W-CHT-001 Messaggi di testo | IMPLEMENTED | come sopra |
| 1 | W-CHT-008 Messaggi non modificabili | IMPLEMENTED | come sopra |
| 1 | W-CHT-009 Nessun legame con le visite | IMPLEMENTED | come sopra |
| 1 | W-CHT-014 Trasferimento | IMPLEMENTED per i messaggi; annunci: vedi ondata 3 | come sopra, CA parziale |
| 1 | W-CHT-016 Nessuna telefonia | IMPLEMENTED | come sopra |
| 1 | W-CHT-017 Fine del rapporto | IMPLEMENTED | come sopra |
| 1 | W-CHT-018 Assenza | IMPLEMENTED; avvisi solo in turno: vedi ondata 6 | come sopra |
| 1 | W-CHT-019 Invio affidabile | IMPLEMENTED; allegati con l'ondata 4 | come sopra |
| 2 | W-CHT-004 Messaggi urgenti (record dell'ondata: [W-CHT-004.md](pacchetti/W-CHT-004.md)) | IMPLEMENTED | PASS solo con `ci-ok` verde della PR dell'ondata |
| 2 | W-CHT-005 Riassegnazione | IMPLEMENTED | come sopra |
| 2 | W-CHT-006 Disponibilità dell'ufficio | IMPLEMENTED; tempi provvisori (TBD-18) | come sopra |
| 2 | W-CHT-007 Riepilogo | IMPLEMENTED per il riepilogo; archivio: vedi ondata 5 | come sopra, CA parziale |
| 3 | W-CHT-010 Annunci della sede (record dell'ondata: [W-CHT-010.md](pacchetti/W-CHT-010.md)) | IMPLEMENTED; allegati con l'ondata 4, avvisi con l'ondata 6 | PASS solo con `ci-ok` verde della PR dell'ondata, CA parziale |
| 3 | W-CHT-011 Chi ha aperto un annuncio | IMPLEMENTED | come sopra |
| 3 | W-CHT-012 Scadenza e archivio | IMPLEMENTED | come sopra |
| 3 | W-CHT-014 Trasferimento, parte annunci | IMPLEMENTED | come sopra |
| 4 | W-CHT-003 Allegati nei messaggi (record dell'ondata: [W-CHT-003.md](pacchetti/W-CHT-003.md)) | IMPLEMENTED; limiti provvisori (TBD-23) | PASS solo con `ci-ok` verde della PR dell'ondata |
| 4 | W-CHT-010 Annunci, parte allegati | IMPLEMENTED | come sopra |
| 5 | W-CHT-020 Ricerca nei testi, nei documenti e nelle scansioni (record dell'ondata: [W-CHT-020.md](pacchetti/W-CHT-020.md)) | IMPLEMENTED; limiti provvisori (TBD-23) | PASS solo con `ci-ok` verde della PR dell'ondata |
| 5 | W-CHT-007 Archivio | IMPLEMENTED | come sopra |
| 6 | W-CHT-013 Avvisi solo in turno (record dell'ondata: [W-CHT-013.md](pacchetti/W-CHT-013.md)) | IMPLEMENTED dentro l'app; notifica ad app chiusa non realizzata (TBD-23) | PASS solo con `ci-ok` verde della PR dell'ondata, CA parziale |
| 6 | W-CHT-015 Avvisi durante visita e pausa | IMPLEMENTED dentro l'app | come sopra |
| 6 | Verifica integrata UA-09, demo e guida | IMPLEMENTED | come sopra; prova del titolare NOT_RUN |
