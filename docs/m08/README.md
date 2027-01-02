# M08 — Esecuzione e logistica: record di milestone

Record datato (HCM-15 §9). Stato del lavoro corrente: [`HANDOFF.md`](../../HANDOFF.md). DoR e ondate: [01_DoR_M08.md](01_DoR_M08.md).

Questo file è l'**indice** di M08: piani, evidenze, revisioni e residui stanno in `pacchetti/W-xxx.md`. Le decisioni restano in [`docs/DECISIONI.md`](../DECISIONI.md).

| Campo | Valore |
|---|---|
| Milestone | M08 — Esecuzione e logistica (HCM-15 §M08, r.191-199; tabella r.517-564) |
| Prerequisiti | G-M06 e G-M07 firmati il 2027-01-02, dopo l'avvio: partenza anticipata su richiesta del titolare (DoR §1, P1) |
| Avvio | 2026-12-26 |
| Decisioni | Ondata 1 = DEC-143…147; ondata 2 = DEC-148…152; ondata 3 = DEC-153…156; ondata 4 = DEC-157…160; ondata 5 = DEC-161…164; ondata 6 = DEC-165…169; ondata 7 = DEC-170 |
| Gate | G-M08: [report](G-M08_Report_Gate.md), PASS con residui, firmato dal titolare il 2027-01-02; prova del titolare: [guida](L13_Guida_Prova_M08.md) |
| Revisione baseline | 1.1 |

## Pacchetti

| Ondata | W | Stato implementazione | Stato verifica |
|---|---|---|---|
| 1 | W-APP-002 Dettaglio visita e azioni (record dell'ondata: [W-APP-002.md](pacchetti/W-APP-002.md)) | IMPLEMENTED (server, app, hub); mappa e strada stimata dall'ondata 6 | PASS solo con `ci-ok` verde della PR dell'ondata |
| 1 | W-HUB-031 Pubblicazione immediata | IMPLEMENTED con la rete, e senza rete dall'ondata 2 | come sopra |
| 1 | W-APP-001 Home e navigazione | IMPLEMENTED in parte: Agenda, Mappa, Checklist, Profilo | come sopra, CA parziale: Chat in M09 |
| 1 | W-APP-003 Agenda multiorizzonte | IMPLEMENTED con la rete, e senza rete dall'ondata 2 | come sopra |
| 1 | W-APP-012 Nessuna statistica | IMPLEMENTED | come sopra |
| 1 | W-OPS-005 Visita non eseguita | IMPLEMENTED; recupero in giornata dall'ondata 3 | come sopra |
| 1 | W-OPS-006 Contatto non riuscito | IMPLEMENTED | come sopra |
| 1 | W-HUB-023 Visita interrotta | IMPLEMENTED con la rete, e senza rete dall'ondata 2 | come sopra |
| 1 | W-SCH-003 Orario effettivo | IMPLEMENTED; correzione dall'ondata 4 | come sopra |
| 1 | W-OPS-013 Navigazione esterna | IMPLEMENTED | come sopra |
| 2 | W-OPS-007 Lavoro senza rete esteso (record dell'ondata: [W-OPS-007.md](pacchetti/W-OPS-007.md)) | IMPLEMENTED; correzione degli orari dall'ondata 4 | PASS solo con `ci-ok` verde della PR dell'ondata |
| 2 | W-ARC-009 Invio e conflitti | IMPLEMENTED con la deroga di DEC-148 | come sopra |
| 2 | W-APP-010 Indicazione di sincronizzazione | IMPLEMENTED | come sopra |
| 2 | W-APP-005 Checklist giornaliera unificata | IMPLEMENTED | come sopra |
| 2 | W-APP-009 Visita modificata | IMPLEMENTED; avviso dall'ondata 5 | come sopra |
| 3 | W-OPS-001 Ricalcolo a visita terminata (record dell'ondata: [W-OPS-001.md](pacchetti/W-OPS-001.md)) | IMPLEMENTED | PASS solo con `ci-ok` verde della PR dell'ondata |
| 3 | W-OPS-002 Rientro intermedio | IMPLEMENTED come consiglio | come sopra |
| 3 | W-OPS-003 Finire prima | IMPLEMENTED | come sopra |
| 3 | W-STA-013 Gestione del ritardo | IMPLEMENTED; avviso dall'ondata 5 | come sopra |
| 3 | W-SCH-001, W-SCH-002 Orario concordato e previsto | IMPLEMENTED | come sopra |
| 3 | W-HUB-020 Modifiche durante la visita | IMPLEMENTED | come sopra |
| 3 | W-HUB-019 Note separate | IMPLEMENTED | come sopra |
| 4 | W-HUB-021 Correzione degli orari veri (record dell'ondata: [W-HUB-021.md](pacchetti/W-HUB-021.md)) | IMPLEMENTED; indicatori ricalcolati in M10 | PASS solo con `ci-ok` verde della PR dell'ondata |
| 4 | W-HUB-022 Riapertura | IMPLEMENTED | come sopra |
| 4 | W-SCH-003 Orario effettivo, correzione | IMPLEMENTED | come sopra |
| 4 | W-OPS-008 Visita cambiata con l'operatore senza rete | IMPLEMENTED; avviso dall'ondata 5 | come sopra |
| 4 | W-COM-001 Versione arrivata ai telefoni | IMPLEMENTED | come sopra |
| 4 | W-COM-002 Verifica delle consegne | IMPLEMENTED | come sopra |
| 5 | W-LIF-006 Avvisi (record dell'ondata: [W-LIF-006.md](pacchetti/W-LIF-006.md)) | IMPLEMENTED; notifica ad app chiusa rinviata (DEC-162) | PASS solo con `ci-ok` verde della PR dell'ondata |
| 5 | W-HUB-004 Avvisi nell'hub | IMPLEMENTED | come sopra |
| 5 | W-HUB-017 Centro avvisi di tutte le sedi | IMPLEMENTED | come sopra |
| 5 | W-APP-008 Centro avvisi dell'app | IMPLEMENTED; notifica ad app chiusa rinviata | come sopra |
| 5 | W-APP-007 Segnalare un imprevisto | IMPLEMENTED | come sopra |
| 5 | W-STA-012 Fine turno anticipata | IMPLEMENTED | come sopra |
| 5 | W-APP-006 Profilo e turni | IMPLEMENTED | come sopra |
| 6 | W-OPS-009 Posizione dei mezzi (record dell'ondata: [W-OPS-009.md](pacchetti/W-OPS-009.md)) | IMPLEMENTED con posizione simulata | PASS solo con `ci-ok` verde della PR dell'ondata |
| 6 | W-OPS-010 Segnale vecchio | IMPLEMENTED | come sopra |
| 6 | W-SEC-010 Geolocalizzazione | IMPLEMENTED per la parte simulata; GPS vero vietato fino alla verifica giuridica (SV-27) | come sopra |
| 6 | W-VEH-009 Rientro in ritardo | IMPLEMENTED | come sopra |
| 6 | W-OPS-012 Correzione degli indirizzi | IMPLEMENTED | come sopra |
| 6 | W-APP-004 Mappa nell'app | IMPLEMENTED come schema; sfondo Google da decidere | come sopra |
| 6 | W-OPS-011 Arrivo suggerito | IMPLEMENTED con posizione di prova | come sopra |
| 7 | REQ-OPS-004 Eventi operativi, voce assorbita: solo verifica integrata, più demo e guida (record: [REQ-OPS-004.md](pacchetti/REQ-OPS-004.md)) | IMPLEMENTED | PASS solo con `ci-ok` verde della PR dell'ondata; prova del titolare NOT_RUN |
