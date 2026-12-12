# M04 — Configurazione aziendale: record di milestone

Record datato (HCM-15 §9). Stato del lavoro corrente: [`HANDOFF.md`](../../HANDOFF.md). DoR e ordine dei 9 pacchetti: [01_DoR_M04.md](01_DoR_M04.md).

Questo file è l'**indice** di M04: piani, evidenze, prove, revisioni e residui di ogni pacchetto vanno in `pacchetti/W-xxx.md`. Leggi solo il file del pacchetto su cui lavori; le decisioni restano in [`docs/DECISIONI.md`](../DECISIONI.md).

| Campo | Valore |
|---|---|
| Milestone | M04 — Configurazione aziendale (HCM-15 §M04, r.135-143) |
| Prerequisiti | G-M03 firmato il 2026-12-08 |
| Avvio | 2026-12-08, ondata 1 (DoR) |
| Decisioni del titolare | D1-D7 per l'ondata 1 (DoR §4); D8-D9, D13 (DEC-63-65), DEC-66; D10-D11 e ondata 3 (DEC-67, DEC-68); D12 e onboarding (DEC-69, DEC-70) |
| Gate | G-M04 PASS con residui, firmato il 2026-12-12 ([report](G-M04_Report_Gate.md)) |
| Revisione baseline | 1.1, integrità OK sul commit `ed78498` |

## Pacchetti

| Ondata | W | Stato implementazione | Stato verifica |
|---|---|---|---|
| 1 | W-CFG-001 Attivazione delle aziende | IMPLEMENTED (PR #97 server, #98 hub e PDF) | PASS con residui (CI verde; L07 browser NOT_RUN, vedi pacchetto) |
| 1 | W-CFG-009 Disattivazione azienda | IMPLEMENTED (PR #99 server, #101 hub UI-GP-02; issue #102 job vecchi) | PASS con residui (CI verde, revisione DEC-26 OK; vedi pacchetto) |
| 1 | W-CFG-006 Prodotto unico completo | IMPLEMENTED (solo test, PR #101, [pacchetto](pacchetti/W-CFG-006.md)) | PASS (CI verde) |
| 2 | W-CFG-002 Parametri azienda e sede | IMPLEMENTED (server, PR #103, [pacchetto](pacchetti/W-CFG-002.md)) | PASS con residui (CI verde, revisione DEC-26 OK; controllo ordinario del piano in M06) |
| 2 | W-CFG-004 Configurazione guidata | IMPLEMENTED (server e hub, PR #104, [pacchetto](pacchetti/W-CFG-004.md)) | PASS con residui (CI verde, revisione DEC-26 OK; L07 nel browser dalla PR #108) |
| 2 | W-CFG-003 Delega configurazione e account | IN_PROGRESS (passi 1-4 di 5 IMPLEMENTED: PR #105, #106, #107, #108; passo 5 L13 col titolare da preparare, [pacchetto](pacchetti/W-CFG-003.md)) | TV-CFG-003 PASS in CI; L07 PASS in CI per i percorsi coperti; L13 NOT_RUN |
| 3 | W-CFG-007 Cataloghi qualifiche e risorse | IMPLEMENTED (server e hub, PR #111, [pacchetto](pacchetti/W-CFG-007.md)) | PASS con residui (CI verde, revisione DEC-26 OK; assegnazioni agli operatori in M05) |
| 3 | W-CFG-005 Logo e nome dell'azienda | IMPLEMENTED (server, hub e app, PR #112, [pacchetto](pacchetti/W-CFG-005.md)) | PASS con residui (CI verde, revisione DEC-26 OK; Android su emulatore NOT_RUN) |
| 4 | W-CFG-010 Onboarding guidato | IMPLEMENTED (server e hub, PR #113, [pacchetto](pacchetti/W-CFG-010.md)) | PASS (CI verde, revisione DEC-26 OK) |

## Come aggiungere un record

- Nuovo pacchetto: crea `pacchetti/W-xxx.md` (titolo `# W-xxx — record di M04`, sezioni `## W-xxx — piano` e `## W-xxx — evidenze e residui`) e aggiorna la riga della tabella sopra.
- Non riportare qui evidenze o residui: l'indice deve restare breve.
