# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-25 (Roma), fine dell'ondata 6 di M06 (annullamento, ricorrenze, trasferimento fra sedi).
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…109). Record di M06: `docs/m06/README.md`; DoR e ondate: `docs/m06/01_DoR_M06.md` (piano dell'ondata 6 in §10).

```yaml
work_key: M06-ondata-6   # W-HUB-008, W-HUB-007, W-HUB-024, W-HUB-032, CHIUSA con la PR #152
milestone: M06
baseline_commit: 200e92f   # main dopo PR #151
branch: claude/project-thread-5y8a3w
pr: "#152 (server, migrazione 0051, hub, record): vale come chiusura solo se unita"
requirements: [REQ-HUB-008, REQ-HUB-007, REQ-HUB-024, REQ-HUB-032]
acceptance: [CA-HUB-008-01, CA-HUB-007-01, CA-HUB-024-01, CA-HUB-032-01]   # residui nel record W-HUB-008
implementation_state: IMPLEMENTED
verification_state: PASS            # ci-ok verde della PR #152 (condizione per unirla)
changed_files: [backend/src/hcm_backend/annullamenti.py, backend/src/hcm_backend/serie.py, backend/src/hcm_backend/trasferimento_richieste.py, backend/src/hcm_backend/checklist.py, backend/migrations/versions/0051_annullamenti_serie_trasferimenti.py, backend/tests/, frontend/src/richieste/, docs/DECISIONI.md, docs/m06/]
last_verified_commit: null       # vedi ci-ok della PR #152
checks:
  executed: ["Server locale con PostgreSQL 16: annullamenti, serie, trasferimenti, checklist, corse, migrazione 0051 e regressioni di richieste, pianificazione, modifiche, conflitti, riesame verdi; ruff, mypy, OpenAPI --check, harness, baseline", "Revisione DEC-26 di domain-architect e code-reviewer sul diff: rilievi corretti o motivati nel record", "Hub: Vitest, Playwright 21 PASS, tsc, build"]
  not_run: ["suite backend completa in locale (la esegue la CI)", "prove con broker e Docker in locale (CI)", "security-review, silent-failure-hunter, pr-test-analyzer e type-design-analyzer: non eseguiti, temi affidati a domain-architect e code-reviewer", "contrasto AA e audit WCAG delle schermate nuove (UX-TBD-12)", "hub contro il backend reale"]
  failed: []
blocking_tbd: []
open_decisions: ["Avvisare la sede di destinazione quando arriva una richiesta trasferita (oggi la vede ricaricando l'elenco)", "Elenchi dei motivi provvisori di annullamento e trasferimento (DEC-106, DEC-108)", "Ricerca dei rimedi: dire quando si ferma al tetto di 5 s", "Conservazione di tec_job, optimization_run ed esiti del riesame (DEC-104)", "Spostare un'occorrenza su una data alternativa (oggi solo indicativa, DEC-99 p.5)", "PER-024 controllato dopo la validazione del corpo (DEC-99 p.9)", "Storico degli eventi paziente leggibile con PER-028 senza PER-021 (dall'ondata 1)", "Date nel passato non rifiutate per richieste e ricorrenze", "Valori provvisori di DEC-93 p.6, DEC-98 p.10 e DEC-99", "Export dei pazienti (M06 o M10) e audit delle letture dell'anagrafica", "Residui M05: valori provvisori, CON-04 senza valore, rettifica sforamenti (M08), pulizia anteprime import (TBD-11/12)"]
residui_harness: ["Nei thread cloud hook e permission di .claude/settings.json non girano e l'isolamento worktree dei subagent e negato: creare il worktree a mano (git worktree add) e passarne il percorso; nel worktree esportare PYTHONPATH=<worktree>/backend/src in ogni comando", "backend-checks diviso in 2 job (DEC-87); ripartizione in scripts/ci/ripartisci_test_backend.py pesata con le durate misurate di scripts/ci/durate_test_backend.json (rimisurate il 25/12: 1396 s per parte; le macchine della CI vanno da 0,75 a 1,15 volte questi tempi, quindi su una macchina lenta 2 parti superano i 25 minuti. Serve una terza parte in .github/workflows/ci.yml, file protetto: autorizzazione del titolare)", "android-build: EMISSINGSIGNATUREKEY (DEC-68): rilanciare i job falliti a run finito", "dependency-registry: a volte manca il punteggio Scorecard (servizio esterno), rilanciare il job","compose-integration: exit 255 esterno, un rilancio basta", "Versione di testa delle migrazioni: backend/tests/versione_testa.py (ora 0051)", "test locali: PostgreSQL usa e getta come utente postgres sulla porta 5433, HCM_PG_ADMIN_DSN=postgresql://postgres@localhost:5433/postgres; venv con python3.12 e backend/requirements-dev.lock; due pytest in parallelo solo su cluster PostgreSQL diversi (porte diverse); Chromium del container: HCM_CHROMIUM=/opt/pw-browsers/chromium", "TV-CFG-006: nessun nome con plan, piano, module, feature, latitude, longitude, posizione", "Schemi OpenAPI: nomi di modelli Pydantic unici"]
deadlines: []
uso:
  modello: claude-opus-5-6
  sessioni: 1 (thread «Sviluppare M06 ondata 6», 25/12; subagent domain-architect e code-reviewer)
  run_ci: non misurate
  limite_raggiunto: no
  token: non misurati
next_action: "Ondata 7 di M06 in un thread NUOVO: W-HUB-002, W-HUB-001, W-HUB-010, W-HUB-015, W-HUB-014, W-HUB-012, W-HUB-018 e report G-M06 (firma solo del titolare). Partire da main dopo la PR #152 con hcm-plan e DoR M06 §4; scrivere le scelte (D33) come DEC-110 e seguenti. Leggere HANDOFF, DECISIONI (DEC-94…109), docs/m06/README.md e docs/m06/pacchetti/W-HUB-008.md."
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
1. Leggi questo file, `docs/DECISIONI.md` e l'indice della milestone in corso (`docs/m06/README.md`); poi solo il record del pacchetto su cui lavori (`docs/m06/pacchetti/W-xxx.md`). I documenti di BOOT (`docs/boot/`) e delle milestone chiuse (`docs/m01/`, `docs/m02/`) si aprono solo se servono per un riferimento preciso.
2. Controlla PR aperte e CI: `gh api repos/simonegaro32-art/hcm/pulls?state=open`.
3. Nessuna PR si unisce con `ci-ok` rosso. Merge dell'agente solo con `scripts/hcm_merge_pr.py`; PR di governance e pubblicazione finale del titolare (DEC-14).
