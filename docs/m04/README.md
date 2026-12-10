# M04 — Configurazione aziendale: record di milestone

Record datato (HCM-15 §9). Stato del lavoro corrente: [`HANDOFF.md`](../../HANDOFF.md). DoR e ordine dei 9 pacchetti: [01_DoR_M04.md](01_DoR_M04.md).

Questo file è l'**indice** di M04: piani, evidenze, prove, revisioni e residui di ogni pacchetto vanno in `pacchetti/W-xxx.md`. Leggi solo il file del pacchetto su cui lavori; le decisioni restano in [`docs/DECISIONI.md`](../DECISIONI.md).

| Campo | Valore |
|---|---|
| Milestone | M04 — Configurazione aziendale (HCM-15 §M04, r.135-143) |
| Prerequisiti | G-M03 firmato il 2026-12-08 |
| Avvio | 2026-12-08, ondata 1 (DoR) |
| Decisioni del titolare | D1-D7 per l'ondata 1 (DoR §4) |
| Gate | G-M04, non iniziato |
| Revisione baseline | 1.1, integrità OK sul commit `ed78498` |

## Pacchetti

| Ondata | W | Stato implementazione | Stato verifica |
|---|---|---|---|
| 1 | W-CFG-001 Attivazione delle aziende | IMPLEMENTED (PR #97 server, #98 hub e PDF) | PASS con residui (CI verde; L07 browser NOT_RUN, vedi pacchetto) |
| 1 | W-CFG-009 Disattivazione azienda | IN_REVIEW (server IMPLEMENTED, PR #99; hub UI-GP-02 nella PR #101) | server PASS con residui (CI verde, revisione DEC-26 OK; vedi pacchetto) |
| 1 | W-CFG-006 Prodotto unico completo | IN_REVIEW (solo test, [pacchetto](pacchetti/W-CFG-006.md)) | NOT_RUN finché la CI non è verde |
| 2 | W-CFG-002 Parametri azienda e sede | IN_REVIEW (solo server, [pacchetto](pacchetti/W-CFG-002.md)) | NOT_RUN finché la CI non è verde |
| 2 | W-CFG-004 Configurazione guidata | IN_REVIEW (server e hub fatti, [pacchetto](pacchetti/W-CFG-004.md)) | NOT_RUN finché la CI non è verde; L07 browser NOT_RUN |
| 2 | W-CFG-003 Delega configurazione e account | IN_PROGRESS (passo 1 di 5 fatto: accesso completo all'hub; passo 2: server e hub IMPLEMENTED in locale, CI non eseguita: UI-ADM-01, 02, 04, [pacchetto](pacchetti/W-CFG-003.md)) | NOT_RUN finché la CI non è verde; L07 browser e L13 NOT_RUN |
| 3 | W-CFG-007, W-CFG-005 | NOT_STARTED | NOT_RUN |
| 4 | W-CFG-010 | NOT_STARTED | NOT_RUN |

## Come aggiungere un record

- Nuovo pacchetto: crea `pacchetti/W-xxx.md` (titolo `# W-xxx — record di M04`, sezioni `## W-xxx — piano` e `## W-xxx — evidenze e residui`) e aggiorna la riga della tabella sopra.
- Non riportare qui evidenze o residui: l'indice deve restare breve.
