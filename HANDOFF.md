# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-25 (Roma), fine dell'ondata 7 di M06: G-M06 in attesa di prova L13 e firma del titolare.
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…118). Record di M06: `docs/m06/README.md`; DoR e ondate: `docs/m06/01_DoR_M06.md` (piano dell'ondata 7 in §11).

```yaml
work_key: M06-ondata-7   # ultima ondata di M06 e report G-M06
milestone: M06
baseline_commit: ea079e3   # main dopo PR #153 (ondata 7 unita con ci-ok verde)
branch: claude/project-thread-46tnvo
pr: "#153 (server, hub, demo locale, prove contro il server vero, report G-M06, guida L13): vale come chiusura solo se unita"
requirements: [REQ-HUB-002, REQ-HUB-001, REQ-HUB-010, REQ-HUB-015, REQ-HUB-014, REQ-HUB-012, REQ-HUB-018, REQ-HUB-011, REQ-HUB-029]
acceptance: [CA-HUB-002-01, CA-HUB-001-01, CA-HUB-010-01, CA-HUB-015-01, CA-HUB-014-01, CA-HUB-012-01, CA-HUB-018-01]   # residui nel record W-HUB-002
implementation_state: IMPLEMENTED
verification_state: PASS            # ci-ok verde della PR #153 (condizione per unirla); L13 NOT_RUN, G-M06 IN_REVIEW
changed_files: [backend/src/hcm_backend/, backend/migrations/versions/, backend/tests/, frontend/src/, frontend/test/, infrastructure/demo/, scripts/demo.sh, scripts/ci/hub_reale.sh, .github/workflows/ci.yml, docs/DECISIONI.md, docs/m06/]
last_verified_commit: 2fe335f   # ci-ok verde della PR #153
checks:
  executed: ["Suite completa del server in locale 2.554 PASS, 22 saltati, prima delle correzioni di revisione; dopo, solo i file toccati", "Hub: 453 test unitari, 22 Playwright simulati, 6 contro il server vero", "Passi della guida L13 eseguiti da un browser automatico", "Revisione DEC-26 e code-reviewer: rilievi corretti", "ruff, mypy, OpenAPI --check, harness, baseline"]
  not_run: ["L13 col titolare e demo su un Mac vero", "contrasto AA e audit WCAG (UX-TBD-12)", "security-review, silent-failure-hunter, pr-test-analyzer e type-design-analyzer: temi affidati a domain-architect e code-reviewer"]
  failed: []
blocking_tbd: []
open_decisions: ["Avvisare la sede di destinazione quando arriva una richiesta trasferita (oggi la vede ricaricando l'elenco)", "Elenchi dei motivi provvisori di annullamento e trasferimento (DEC-106, DEC-108)", "Ricerca dei rimedi: dire quando si ferma al tetto di 5 s", "Conservazione di tec_job, optimization_run ed esiti del riesame (DEC-104)", "Spostare un'occorrenza su una data alternativa (oggi solo indicativa, DEC-99 p.5)", "PER-024 controllato dopo la validazione del corpo (DEC-99 p.9)", "Storico degli eventi paziente leggibile con PER-028 senza PER-021 (dall'ondata 1)", "Date nel passato non rifiutate per richieste e ricorrenze", "Valori provvisori di DEC-93 p.6, DEC-98 p.10 e DEC-99", "Export dei pazienti (M06 o M10) e audit delle letture dell'anagrafica", "Residui M05: valori provvisori, CON-04 senza valore, rettifica sforamenti (M08), pulizia anteprime import (TBD-11/12)"]
residui_harness: ["Nei thread cloud hook e permission di .claude/settings.json non girano e l'isolamento worktree dei subagent e negato: creare il worktree a mano (git worktree add) e passarne il percorso; nel worktree esportare PYTHONPATH=<worktree>/backend/src in ogni comando", "backend-checks diviso in 3 job (DEC-87, DEC-110); ripartizione in scripts/ci/ripartisci_test_backend.py pesata con le durate misurate di scripts/ci/durate_test_backend.json (rimisurate il 25/12: 2790 s in tutto; le macchine della CI vanno da 0,75 a 1,15 volte questi tempi, quindi da DEC-110 le parti sono 3)", "Demo locale: scripts/demo.sh; prove hub-reale con scripts/ci/hub_reale.sh; nel container cloud le immagini Docker si costruiscono solo passando proxy e CA alla build, poi HCM_DEMO_SENZA_COSTRUIRE=1", "android-build: EMISSINGSIGNATUREKEY (DEC-68): rilanciare i job falliti a run finito", "dependency-registry: a volte manca il punteggio Scorecard (servizio esterno), rilanciare il job","compose-integration: exit 255 esterno, un rilancio basta", "Versione di testa delle migrazioni: backend/tests/versione_testa.py (ora 0051)", "test locali: PostgreSQL usa e getta come utente postgres sulla porta 5433, HCM_PG_ADMIN_DSN=postgresql://postgres@localhost:5433/postgres; venv con python3.12 e backend/requirements-dev.lock; due pytest in parallelo solo su cluster PostgreSQL diversi (porte diverse); Chromium del container: HCM_CHROMIUM=/opt/pw-browsers/chromium", "TV-CFG-006: nessun nome con plan, piano, module, feature, latitude, longitude, posizione", "Schemi OpenAPI: nomi di modelli Pydantic unici"]
deadlines: []
uso:
  modello: claude-opus-5-6
  sessioni: 1 (thread «Sviluppare M06 ondata 7 e gate», 25/12; subagent domain-architect e code-reviewer)
  run_ci: non misurate
  limite_raggiunto: no
  token: non misurati
next_action: "Il titolare fa la prova L13 (docs/m06/L13_Guida_Prova_Hub.md) e firma G-M06 (docs/m06/G-M06_Report_Gate.md): registrare esiti e firma con una PR. Poi M07 in un thread NUOVO, partendo da hcm-plan e dal DoR di M07."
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
