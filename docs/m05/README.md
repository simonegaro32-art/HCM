# M05 — Risorse: record di milestone

Record datato (HCM-15 §9). Stato del lavoro corrente: [`HANDOFF.md`](../../HANDOFF.md). DoR, ondate e decisioni dei 21 pacchetti: [01_DoR_M05.md](01_DoR_M05.md).

Questo file è l'**indice** di M05: piani, evidenze, prove, revisioni e residui di ogni pacchetto vanno in `pacchetti/W-xxx.md`. Leggi solo il file del pacchetto su cui lavori; le decisioni restano in [`docs/DECISIONI.md`](../DECISIONI.md).

| Campo | Valore |
|---|---|
| Milestone | M05 — Risorse (HCM-15 §M05, r.149-159; tabella r.413-437) |
| Prerequisiti | G-M04 firmato il 2026-12-12 |
| Avvio | 2026-12-12, DoR |
| Decisioni del titolare | D0-D6 (DoR §4.1): consigliate applicate, scheda senza risposta; D3 sostituita da DEC-72 (richiesta e risposta); regole di dettaglio dei trasferimenti DEC-73; D7 = DEC-74 (targa facoltativa), D8 = DEC-75 (rientro: casella dell'Operatore, agenda solo come stima); D9-D13 = DEC-78/79; D14 = DEC-80 (codici di non fattibilità); D15 = DEC-81 (sforamenti dall'hub); W-VEH-001 = DEC-83; D16 e D17 = DEC-84; D18 = DEC-85; D19 = DEC-86 |
| Gate | G-M05 (ondata 6) |
| Revisione baseline | 1.1 |

## Pacchetti

| Ondata | W | Stato implementazione | Stato verifica |
|---|---|---|---|
| 1 | W-STA-001 Qualifiche multiple | IMPLEMENTED (server PR #116, hub PR #117; [pacchetto](pacchetti/W-STA-001.md)) | PASS in CI (`ci-ok`) con revisione DEC-26 (server) e revisione del codice (hub) |
| 1 | W-STA-002 Sede principale e trasferimenti (+ pagina hub sedi) | IMPLEMENTED (server PR #118, hub PR #119; [pacchetto](pacchetti/W-STA-002.md)) | PASS in CI (`ci-ok`) con revisione DEC-26 (server) e revisione del codice (hub) |
| 1 | W-STA-007 Abilitazione alla guida | IMPLEMENTED (server, PR #120; [pacchetto](pacchetti/W-STA-007.md)) | PASS in CI (`ci-ok`) |
| 1 | W-STA-009 Nessuna preferenza individuale | IMPLEMENTED (solo prove; [pacchetto](pacchetti/W-STA-009.md)) | NOT_RUN fino a `ci-ok` |
| 2 | W-VEH-002 Anagrafica e calendario veicoli | IMPLEMENTED (server PR #122, hub PR #123; [pacchetto](pacchetti/W-VEH-002.md)) | PASS in CI (server) con revisione DEC-26; hub NOT_RUN fino a `ci-ok` |
| 2 | W-VEH-008 Indisponibilità manuale veicolo | IMPLEMENTED (regole pure; [pacchetto](pacchetti/W-VEH-008.md)) | NOT_RUN fino a `ci-ok` |
| 2 | W-VEH-007 Riutilizzo del mezzo al rientro | IMPLEMENTED ([pacchetto](pacchetti/W-VEH-007.md)) | NOT_RUN fino a `ci-ok` |
| 2 | W-VEH-006 Attrezzature per operatore | IMPLEMENTED (server e hub; [pacchetto](pacchetti/W-VEH-006.md)) | NOT_RUN fino a `ci-ok`; CA-VEH-006-01 parziale (assegnazione in M06) |
| 3 | W-STA-005 Turni spezzati e pause | IMPLEMENTED (server e hub, PR #127 unita; [pacchetto](pacchetti/W-STA-005.md)) | PASS (`ci-ok` della PR #127) |
| 3 | W-STA-003 Turni da Excel (+ issue #102) | IMPLEMENTED (server e hub, DEC-77, DEC-78; [pacchetto](pacchetti/W-STA-003.md)) | NOT_RUN fino a `ci-ok` |
| 3 | W-CFG-008 Importazione Excel configurabile | IMPLEMENTED (server e hub, DEC-79; [pacchetto](pacchetti/W-CFG-008.md)) | NOT_RUN fino a `ci-ok` |
| 3 | W-STA-015 Prevalenza dell'ultimo Excel | IMPLEMENTED (con W-STA-003: prove CA-STA-015-01 nel [pacchetto](pacchetti/W-STA-003.md)) | NOT_RUN fino a `ci-ok` |
| 4 | W-STA-014 Nuova importazione autorevole | IMPLEMENTED (regole pure e prova dell'import concorrente, DEC-80; [pacchetto](pacchetti/W-STA-014.md)) | NOT_RUN fino a `ci-ok`; CA-STA-014-01 parziale (visite in M06) |
| 4 | W-STA-016 Fattibilità entro il turno | IMPLEMENTED (validatore puro, DEC-80; [pacchetto](pacchetti/W-STA-014.md)) | NOT_RUN fino a `ci-ok`; CA-STA-016-01 parziale (visite in M06) |
| 4 | W-STA-006 Straordinari e sforamenti | IMPLEMENTED (server e hub, 0040, DEC-81; [pacchetto](pacchetti/W-STA-006.md)) | NOT_RUN fino a `ci-ok`; CA-STA-006-01 parziale (visite in M06) |
| 4 | W-STA-011 Idoneità per qualifica | IMPLEMENTED (regola pura, DEC-82; [pacchetto](pacchetti/W-STA-011.md)) | NOT_RUN fino a `ci-ok`; CA-STA-011-01 parziale (conferma vera in M06) |
| 5 | W-VEH-001 Assegnazione automatica dei veicoli | IMPLEMENTED (0041 occupazioni, proposta pura, DEC-83; [pacchetto](pacchetti/W-VEH-001.md)) | NOT_RUN fino a `ci-ok`; CA-VEH-001-01 parziale (conferma delle visite in M06) |
| 5 | W-VEH-003 Equipaggi dinamici | IMPLEMENTED (regola pura, D16 provvisoria, DEC-84; [pacchetto](pacchetti/W-VEH-003.md)) | NOT_RUN fino a `ci-ok`; CA-VEH-003-01 parziale (blocchi veri in M06) |
| 5 | W-VEH-004 Stabilità del veicolo nel turno | IMPLEMENTED (regola pura con W-VEH-003, DEC-84; [pacchetto](pacchetti/W-VEH-003.md)) | NOT_RUN fino a `ci-ok`; CA-VEH-004-01 parziale (approvazione vera in M06) |
| 5 | W-STA-008 Continuità operatore-paziente | IMPLEMENTED (regola di confronto pura, D17, DEC-84; [pacchetto](pacchetti/W-STA-008.md)) | NOT_RUN fino a `ci-ok`; CA-STA-008-01 parziale (uso nel motore in M06) |
| 6 | W-REQ-005 Checklist attrezzature (+ passi risorse dell'onboarding, Android, G-M05) | IMPLEMENTED (0042, 0043, hub e app, DEC-85/86; [pacchetto](pacchetti/W-REQ-005.md)) | NOT_RUN fino a `ci-ok` |

## Come aggiungere un record

- Nuovo pacchetto: crea `pacchetti/W-xxx.md` (titolo `# W-xxx — record di M05`, sezioni `## W-xxx — piano` e `## W-xxx — evidenze e residui`) e aggiorna la riga della tabella sopra.
- Non riportare qui evidenze o residui: l'indice deve restare breve.
