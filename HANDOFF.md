# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-18 (Roma), fine dell'ondata 1 di M06 (pazienti).
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…90). Record di M06: `docs/m06/README.md`; DoR e ondate: `docs/m06/01_DoR_M06.md`.

```yaml
work_key: M06-ondata-1   # W-REQ-001 -> W-REQ-007 -> W-HUB-029, CHIUSA
milestone: M06
baseline_commit: 641d321        # main dopo PR #138 (prima #135 firma G-M05 in f53d744 e #137 DoR M06 + CI in 2 job in fd13612)
branch: claude/project-thread-n552fh
pr: "#138 (ondata 1) unita; PR di questo HANDOFF da unire con ci-ok verde"
requirements: [REQ-REQ-001, REQ-REQ-007, REQ-HUB-029]
acceptance: [CA-REQ-001-01, CA-REQ-007-01, CA-HUB-029-01]   # 007 parziale fino all'ondata 3 (operatore assegnato), 029 fino all'ondata 7 (esecutore di conservazione)
implementation_state: IMPLEMENTED   # 0044 pazienti, 0045 origine occupazioni, pazienti.py e 6 rotte di sede, log L12, pagina Pazienti dell'hub
verification_state: PASS            # ci-ok verde della PR #138 su 1141370
changed_files: [backend/src/hcm_backend/migrations/versions/0044_pazienti.py, backend/src/hcm_backend/migrations/versions/0045_occupazioni_origine.py, backend/src/hcm_backend/pazienti.py, backend/src/hcm_backend/main.py, backend/src/hcm_backend/osservabilita.py, backend/src/hcm_backend/conservazione.py, backend/src/hcm_backend/storico.py, backend/src/hcm_backend/blocco_legale.py, backend/openapi.json, backend/tests/, frontend/src/pazienti/, frontend/src/pagine/Pazienti.tsx, frontend/test/, packages/api-types/schema.d.ts, docs/m06/]
last_verified_commit: 1141370
checks:
  executed: ["server: revisione DEC-26 (0 bloccanti, 2 maggiori corretti: cursore di ricerca limitato alla sede, prova di concorrenza sul domicilio; minori corretti o dichiarati nel record)", "hub: code-reviewer (2 alti corretti: versione presa dalla risposta dopo il salvataggio, moduli anagrafica e domicilio indipendenti)", "locale con PostgreSQL 16: suite backend completa verde (broker assente = NOT_RUN), Vitest 314, Playwright 13, tsc e build", "ci-ok verde della PR #138 con backend-checks in 2 parti"]
  not_run: ["gitleaks locale (solo in CI)", "parte dell'operatore assegnato di CA-REQ-007-01 (ondata 3)", "contrasto AA e prova da tastiera della pagina Pazienti"]
  failed: ["PR #136: backend-checks parte 1 rossa per test_posta dopo test_piattaforma_cli (structlog legato a uno stdout chiuso da capsys): corretto in osservabilita.py nella PR #137 che la sostituisce", "PR #135: backend-checks annullato al limite di 25 minuti col job unico; verde dopo l'aggiornamento con la CI divisa", "android-build: EMISSINGSIGNATUREKEY su un giro della #137, verde al rilancio"]
blocking_tbd: []
open_decisions: ["Export dei pazienti (GX-REQ-001 «cercare ed esportare»): in M06 o con la privacy in M10", "Audit delle letture consentite dell'anagrafica (oggi solo scritture e negazioni)", "Valori provvisori: note d'accesso 500 caratteri (DEC-90), omonimi max 20, ricerca max 5 parole, pagina 100", "DELETE/TRUNCATE di patient_address e patient_site_access senza trigger: barriera da decidere con l'esecutore di conservazione (ondata 7)", "source_schedule_revision_id senza FK fino all'ondata 3", "Residui M05 ancora validi: valori provvisori da confermare in blocco, CON-04 senza valore, rettifica sforamenti (M08), pulizia anteprime import (TBD-11/12)"]
residui_harness: ["Nei thread cloud hook e permission di .claude/settings.json non girano e l'isolamento worktree dei subagent e negato: creare il worktree a mano (git worktree add) e passarne il percorso", "backend-checks diviso in 2 job (DEC-87), circa 10-12 minuti ciascuno; ripartizione per file in scripts/ci/ripartisci_test_backend.py: un test che dipende dall'ordine puo emergere quando la ripartizione cambia", "android-build: EMISSINGSIGNATUREKEY (DEC-68): rilanciare i job falliti", "compose-integration: l'avvio dei container puo fallire (exit 255) per cause esterne; un rilancio basta", "Versione di testa delle migrazioni: una sola costante in backend/tests/versione_testa.py (test_versione_testa la confronta con Alembic)", "test locali: PostgreSQL usa e getta come utente postgres sulla porta 5433, HCM_PG_ADMIN_DSN=postgresql://postgres@localhost:5433/postgres; venv con python3.12; mai due pytest in parallelo", "Playwright locale: npm run build prima, poi HCM_CHROMIUM=/opt/pw-browsers/chromium npx playwright test --trace off", "TV-CFG-006 (test_prodotto_unico): nessun nome con plan, piano, module, feature, latitude, longitude; le coordinate dei pazienti sono {east, north}"]
deadlines: []
uso:
  modello: claude-opus-5-5
  sessioni: 1 (thread «Proseguire M06 ondata 1 pazienti», 18/12; subagent backend-data, frontend-mobile, domain-architect, code-reviewer)
  run_ci: 5
  limite_raggiunto: no
  token: non misurati
next_action: "Ondata 2 di M06 in un THREAD NUOVO: W-REQ-006 -> W-REQ-003 -> W-REQ-008 -> W-REQ-004 -> W-REQ-002 -> W-HUB-033 -> W-HUB-025 -> W-HUB-026 (richieste e occorrenze, D24 ricorrenze e D25 urgente con la consigliata della DoR §4.2, Idempotency-Key su creazione richiesta). Leggere HANDOFF, DECISIONI (DEC-87…90), docs/m06/README.md e la DoR §3-§4."
```

## Stato M01

| # | Consegna | Stato |
|---|---|---|
| 1 | Record, riesame baseline/TBD, stima, piano Git, rischi | IMPLEMENTED (PR #10) |
| 2 | DoR e contratti dei 15 W di M02 | IMPLEMENTED (PR #11) |
| 3 | Piano CI e dati sintetici; DEC-15…19 | IMPLEMENTED (PR #12) |
| 4 | HT-13 e HT-21 | PASS (PR #13) |
| 5 | Report G-M01 | PASS con residui, firmato dal titolare il 2026-12-02 (PR #14) |

## Stato BOOT (piano snellito in 6 passi)

| Passo | Contenuto | Stato |
|---|---|---|
| 1 | BOOT-01 integrità baseline | PASS (19/19, anche in CI) |
| 2 | Ambiente + CLI | Sostituito dalla scelta delle sessioni cloud Claude Code (2026-12-02) |
| 3 | Repo e CI | PASS: PR #1 verde in CI. Branch protection assente (residuo HT-15 accettato, DEC-08) |
| 4 | Configurazione minima | PASS; residuo hook nei thread accettato (DEC-12), pyright-lsp revocato (DEC-13) |
| 5 | Prova a secco difetto RLS | PASS: PR #2 rossa in CI e chiusa senza unire |
| 6 | Smoke test + firma H0 | Smoke test 5/6 PASS; HT-04 PASS dopo DEC-11; **H0 PASS**, firmato il 2026-12-02 |

## Come riprendere
1. Leggi questo file, `docs/DECISIONI.md` e l'indice della milestone in corso (`docs/m05/README.md`); poi solo il record del pacchetto su cui lavori (`docs/m05/pacchetti/W-xxx.md`). I documenti di BOOT (`docs/boot/`) e delle milestone chiuse (`docs/m01/`, `docs/m02/`) si aprono solo se servono per un riferimento preciso.
2. Controlla PR aperte e CI: `gh api repos/simonegaro32-art/hcm/pulls?state=open`.
3. Nessuna PR si unisce con `ci-ok` rosso. Merge dell'agente solo con `scripts/hcm_merge_pr.py`; PR di governance e pubblicazione finale del titolare (DEC-14).
