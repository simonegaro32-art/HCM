# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-18 (Roma), ondata 3 di M06 FERMA a metà su richiesta del titolare («Fermo», 16:06).
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…99). Record di M06: `docs/m06/README.md`; DoR e ondate: `docs/m06/01_DoR_M06.md` (piano dell'ondata 3 in §7).

```yaml
work_key: M06-ondata-3   # W-HUB-006 -> W-HUB-028 -> W-HUB-027 -> W-LIF-002 -> W-HUB-011 -> W-VIS-003 -> W-LIF-001, IN_PROGRESS (PR0 unita, PR1 aperta)
milestone: M06
baseline_commit: 7a77a52        # main dopo PR #143 (PR0 dell'ondata 3)
branch: claude/project-thread-o22f6o
pr: "#143 (PR0: lock di ambito #141, DEC-93 p.5 dotazione condivisa, DoR §7, DEC-94…98) UNITA; #144 (PR1: 0047_visite, 0048_occupazioni_fk, viaggi.py, slot.py, validatore.py) APERTA, NON unita: correzioni della revisione DEC-26 pushate (9d5c0c0, 6893c5f, f615cdf) e questo HANDOFF; da unire con ci-ok verde"
requirements: [REQ-HUB-006, REQ-HUB-028, REQ-HUB-027, REQ-LIF-002, REQ-HUB-011, REQ-VIS-003, REQ-LIF-001]
acceptance: [CA-HUB-006-01, CA-HUB-028-01, CA-HUB-027-01, CA-LIF-002-01, CA-HUB-011-01, CA-VIS-003-01, CA-LIF-001-01]   # tutti NOT_RUN: servono conferma e rotte (PR2)
implementation_state: IN_PROGRESS   # PR0 fatta; PR1 schema e regole pure fatte; PR2 (conferma.py e rotte) e PR3 (hub) da fare
verification_state: NOT_RUN         # PR1: suite locale 2249 PASS, 20 SKIPPED (broker = NOT_RUN); ci-ok delle correzioni da attendere
changed_files: [backend/src/hcm_backend/ambito.py, backend/src/hcm_backend/occupazioni.py, backend/src/hcm_backend/richieste.py, backend/src/hcm_backend/migrations/versions/0047_visite.py, backend/src/hcm_backend/migrations/versions/0048_occupazioni_fk.py, backend/src/hcm_backend/viaggi.py, backend/src/hcm_backend/slot.py, backend/src/hcm_backend/validatore.py, backend/tests/, docs/DECISIONI.md, docs/m06/]
last_verified_commit: 7a77a52       # ci-ok verde della PR #143
checks:
  executed: ["PR0: ci-ok verde (034e203); controprova: senza i lock di ambito il test dei giorni incrociati va in stallo 3 volte su 3", "PR1: revisione DEC-26 (3 bloccanti di isolamento tra sedi, 5 maggiori, minori) tutta corretta con prove negative, salvo l'helper DDL di prova ancora in test_migrazione_0041/0045 (m3, da decidere)", "PR1 locale con PostgreSQL 16: suite backend 2249 PASS, 20 SKIPPED; ruff, mypy"]
  not_run: ["ci-ok della PR #144 sulle correzioni", "seconda revisione DEC-26 delle correzioni (consigliata prima del merge)", "PR2 e PR3"]
  failed: []
blocking_tbd: []
open_decisions: ["Storico degli eventi paziente leggibile con PER-028 senza PER-021 (dall'ondata 1)", "Date nel passato non rifiutate per richieste e ricorrenze", "Valori provvisori di DEC-93 p.6 e DEC-98 p.10", "Export dei pazienti (M06 o M10) e audit delle letture dell'anagrafica", "Residui M05: valori provvisori, CON-04 senza valore, rettifica sforamenti (M08), pulizia anteprime import (TBD-11/12)"]
residui_harness: ["Nei thread cloud hook e permission di .claude/settings.json non girano e l'isolamento worktree dei subagent e negato: creare il worktree a mano (git worktree add) e passarne il percorso", "backend-checks diviso in 2 job (DEC-87); ripartizione in scripts/ci/ripartisci_test_backend.py", "android-build: EMISSINGSIGNATUREKEY (DEC-68): rilanciare i job falliti a run finito", "compose-integration: exit 255 esterno, un rilancio basta", "Versione di testa delle migrazioni: backend/tests/versione_testa.py (ora 0048)", "test locali: PostgreSQL usa e getta come utente postgres sulla porta 5433, HCM_PG_ADMIN_DSN=postgresql://postgres@localhost:5433/postgres; venv con python3.12; mai due pytest in parallelo", "TV-CFG-006: nessun nome con plan, piano, module, feature, latitude, longitude, posizione", "Schemi OpenAPI: nomi di modelli Pydantic unici"]
deadlines: []
uso:
  modello: claude-opus-5-5
  sessioni: 1 (thread «Sviluppare M06 ondata 3 slot e conferma», 18/12; subagent domain-architect x2, backend-data x2)
  run_ci: 2
  limite_raggiunto: no
  token: non misurati
next_action: "Alla ripresa (solo col via del titolare, THREAD NUOVO): 1) attendere ci-ok verde della PR #144 (rilanciare i job falliti se android-build o compose-integration falliscono per cause esterne), far rivedere le correzioni da domain-architect (DEC-26) e unirla con scripts/hcm_merge_pr.py; 2) PR2 dell'ondata 3: conferma.py e rotte (DoR §7.4; note per la PR2: gli stati di occorrenza e richiesta li cambia il trigger dell'inserimento della visita, revisione dopo i lock di ambito, planning_scope_revision con INSERT ON CONFLICT prima di proposal_scope, snapshot con source_address_id sempre valorizzato, mai diag.message_detail nei log, ordine di scrittura come tests/visite_ambiente.py::Mondo.conferma, rotta PATCH T/sites/{id} per le coordinate); 3) PR3 hub (§7.5); 4) HANDOFF di fine ondata."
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
