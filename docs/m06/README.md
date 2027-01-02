# M06 — Richieste e pianificazione ordinaria: record di milestone

Record datato (HCM-15 §9). Stato del lavoro corrente: [`HANDOFF.md`](../../HANDOFF.md). DoR, ondate e decisioni dei 39 pacchetti: [01_DoR_M06.md](01_DoR_M06.md).

Questo file è l'**indice** di M06: piani, evidenze, prove, revisioni e residui di ogni pacchetto vanno in `pacchetti/W-xxx.md`. Leggi solo il file del pacchetto su cui lavori; le decisioni restano in [`docs/DECISIONI.md`](../DECISIONI.md).

| Campo | Valore |
|---|---|
| Milestone | M06 — Richieste e pianificazione ordinaria (HCM-15 §M06, r.163-171; tabella r.439-482) |
| Prerequisiti | G-M05 firmato il 2026-12-17 |
| Avvio | 2026-12-17, DoR |
| Decisioni | D20-D23 = DEC-87…90 (consigliate, delega del titolare); D24-D25 = DEC-91/92 (ondata 2, più DEC-93); D26-D28 e D34 = DEC-94…97 (ondata 3, più DEC-98); D29-D30 = DEC-100/101 (ondata 4, più DEC-102…104); ondata 5 = DEC-105; ondata 6 (D31-D32) = DEC-106…109; ondata 7 (D33) = DEC-111…118 |
| Gate | G-M06 (ondata 7): PASS con residui, firmato dal titolare il 2027-01-02 ([G-M06_Report_Gate.md](G-M06_Report_Gate.md)) |
| Revisione baseline | 1.1 |

## Pacchetti

| Ondata | W | Stato implementazione | Stato verifica |
|---|---|---|---|
| 1 | W-REQ-001 Anagrafica minima del paziente | IMPLEMENTED (backend e hub) | PASS (ci-ok PR #138) |
| 1 | W-REQ-007 Domicilio e accesso | IMPLEMENTED (backend e hub; operatore assegnato con l'ondata 3) | PASS (ci-ok PR #138); CA parziale fino all'ondata 3 |
| 1 | W-HUB-029 Nessun archivio pazienti attivi/inattivi | IMPLEMENTED (backend e hub) | PASS (ci-ok PR #138 e #153); applicazione della conservazione in M11 (DEC-118) |
| 2 | W-REQ-006 Scelta della sede | IMPLEMENTED (backend e hub) | PASS (ci-ok PR #140); CA parziale fino all'ondata 3 |
| 2 | W-REQ-003 Prestazioni singole e ricorrenti (record dell'ondata: [W-REQ-003.md](pacchetti/W-REQ-003.md)) | IMPLEMENTED (backend e hub) | PASS (ci-ok PR #140) |
| 2 | W-REQ-008 Richiesta multiprestazione | IMPLEMENTED (backend e hub) | PASS (ci-ok PR #140); esiti distinti della conferma nell'ondata 3 |
| 2 | W-REQ-004 Priorità operativa | IMPLEMENTED (backend e hub) | PASS (ci-ok PR #140); invarianza delle visite nell'ondata 3 |
| 2 | W-REQ-002 Catalogo prestazioni (extra della singola richiesta) | IMPLEMENTED (backend e hub) | PASS (ci-ok PR #140); rivalutazione della fattibilità nell'ondata 3 |
| 2 | W-HUB-033 Origine amministrativa | IMPLEMENTED (backend) | PASS (ci-ok PR #140) |
| 2 | W-HUB-025 Avviso duplicati e Idempotency-Key | IMPLEMENTED (backend e hub) | PASS (ci-ok PR #140) |
| 2 | W-HUB-026 Disponibilità paziente | IMPLEMENTED (backend e hub) | PASS (ci-ok PR #140); verifica col paziente nell'ondata 3 |
| 3 | W-HUB-006, W-HUB-028, W-HUB-027, W-LIF-002, W-HUB-011, W-VIS-003, W-LIF-001 | IMPLEMENTED (PR #143, #144, #145 backend; PR #146 hub; DEC-94…99) | PASS (ci-ok PR #145 e #146); alert di VIS-003 all'ondata 4, «completare» di LIF-001 in M08 |
| 4 | W-VIS-001, W-VIS-002, W-LIF-003, W-LIF-004, W-LIF-005 (record dell'ondata: [W-VIS-001.md](pacchetti/W-VIS-001.md)) | IMPLEMENTED (PR #148, #149 backend; PR #150 riesame e hub; DEC-100…104) | PASS (ci-ok PR #150) |
| 5 | W-HUB-009 Modifica assistita (record dell'ondata: [W-HUB-009.md](pacchetti/W-HUB-009.md)) | IMPLEMENTED (backend e hub) | PASS (ci-ok PR #151) |
| 5 | W-HUB-003 Effetti prima della conferma | IMPLEMENTED (backend e hub) | PASS (ci-ok PR #151) |
| 5 | W-REQ-009 Modifica dopo la conferma | IMPLEMENTED in parte (durata; cancellazione con l'ondata 6; attrezzatura aggiunta non ammessa) | PASS (ci-ok PR #151 e #152); CA parziale, vedi [W-HUB-008.md](pacchetti/W-HUB-008.md) |
| 5 | W-HUB-005 Nessuna azione massiva | IMPLEMENTED in parte (proposta su più visite in M07) | PASS (ci-ok PR #151); CA parziale fino a M07 |
| 5 | W-HUB-030 Cambio di domicilio | IMPLEMENTED (backend e hub) | PASS (ci-ok PR #151) |
| 6 | W-HUB-008 Cancellazione con motivo (record dell'ondata: [W-HUB-008.md](pacchetti/W-HUB-008.md)) | IMPLEMENTED (backend e hub) | PASS (ci-ok PR #152) |
| 6 | W-HUB-007 Modifica della ricorrenza | IMPLEMENTED (backend e hub) | PASS (ci-ok PR #152) |
| 6 | W-HUB-024 Termine della ricorrenza | IMPLEMENTED (backend e hub) | PASS (ci-ok PR #152) |
| 6 | W-HUB-032 Trasferimento fra sedi | IMPLEMENTED (backend e hub) | PASS (ci-ok PR #152) |
| 7 | W-HUB-002 Calendario e tabella (record dell'ondata: [W-HUB-002.md](pacchetti/W-HUB-002.md)) | IMPLEMENTED (backend e hub) | PASS (ci-ok PR #153) |
| 7 | W-HUB-001 Pagina iniziale | IMPLEMENTED (backend e hub; mappa in M08) | PASS (ci-ok PR #153) |
| 7 | W-HUB-010 Bozze personali | IMPLEMENTED (backend e hub) | PASS (ci-ok PR #153) |
| 7 | W-HUB-011 Presenza in modifica (resto dell'ondata 3) | IMPLEMENTED (backend e hub) | PASS (ci-ok PR #153) |
| 7 | W-HUB-015 Viste salvate | IMPLEMENTED (backend e hub) | PASS (ci-ok PR #153) |
| 7 | W-HUB-014 Ricerca | IMPLEMENTED (backend e hub) | PASS (ci-ok PR #153) |
| 7 | W-HUB-012 Storico | IMPLEMENTED (backend e hub) | PASS (ci-ok PR #153) |
| 7 | W-HUB-018 Nessun passaggio di consegne | IMPLEMENTED (solo prove) | PASS (ci-ok PR #153) |
| 7 | G-M06: [report del gate](G-M06_Report_Gate.md) e prova guidata L13 ([guida](L13_Guida_Prova_Hub.md)) | IMPLEMENTED | Gate firmato il 2027-01-02; L13 non superata: difetti della demo da elencare |

## Come aggiungere un record

- Nuovo pacchetto: crea `pacchetti/W-xxx.md` (titolo `# W-xxx — record di M06`, sezioni `## W-xxx — piano` e `## W-xxx — evidenze e residui`) e aggiorna la riga della tabella sopra (le righe delle ondate 2-7 si dividono per W quando l'ondata parte).
- Non riportare qui evidenze o residui: l'indice deve restare breve.
