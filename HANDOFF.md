# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-12 15:45 (Roma), thread M05 ondata 1 (W-STA-001).
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…72). Record di M01: `docs/m01/README.md`.

```yaml
work_key: W-STA-001   # M05 ondata 1 (operatori), primo pacchetto
milestone: M05
baseline_commit: 15455c4        # main dopo PR #116
branch: claude/w-sta-001-hub
pr: "#115 DoR M05 unita; #116 W-STA-001 server unita con ci-ok verde; PR hub W-STA-001 (pagina Operatori + focus riquadro GP) aperta, NON unita"
requirements: [REQ-STA-001]
acceptance: [CA-STA-001-01]
implementation_state: IN_REVIEW     # server IMPLEMENTED (PR #116); hub IN_REVIEW
verification_state: NOT_RUN         # CI della PR hub; revisione del codice hub interrotta (limite d'uso)
changed_files: [frontend/src/pagine/Operatori.tsx, frontend/src/operatori/, frontend/src/App.tsx, frontend/src/piattaforma/RiquadroCredenziali.tsx, frontend/src/piattaforma/AreaGp.tsx, frontend/test/, docs/m05/pacchetti/W-STA-001.md, docs/DECISIONI.md, HANDOFF.md]
last_verified_commit: 024db4e       # ci-ok verde sulla PR #116
checks:
  executed: ["PR #116: ci-ok verde, revisione DEC-26 OK con correzioni applicate, suite backend 1723 PASS in locale", "hub: Vitest 218 PASS, tsc, build, Playwright 10 PASS con API simulata"]
  not_run: [CI della PR hub, revisione del codice hub (code-reviewer interrotto dal limite d'uso), prova dell'hub contro il server reale, contrasto AA]
  failed: []
blocking_tbd: []
open_decisions: ["Scheda D0-D6 della DoR M05 senza risposta: si procede sulle consigliate (tutte a); D3 superata da DEC-72", "Motivi di 'non attivo' provvisori (cessazione_rapporto, sospensione_temporanea, errore_inserimento, altro) da confermare in blocco col titolare"]
residui_harness: ["graphify: installato dallo script dell'ambiente cloud Default (graphify 0.9.127). Nei thread di progetto cloud gli hook e le permission di .claude/settings.json NON vengono eseguiti: grafo da generare a mano con graphify update . e perimetro HK-02 solo come regola scritta più controlli CI", "npm audit signatures dell'app: retry x3 solo per EMISSINGSIGNATUREKEY (DEC-68)", "backend-checks: limite 25 minuti (DEC-71); la suite cresce, tenere d'occhio la durata", "test locali: PostgreSQL usa e getta in /tmp e venv Python 3.12 dal lockfile (il Python di sistema è 3.13); non lanciare due sessioni pytest in parallelo", "worktree dei subagent negato nei thread: i subagent lavorano nel checkout principale, uno alla volta"]
deadlines: []
uso:
  modello: claude-opus-5-5
  sessioni: 1 (thread M05 ondata 1, con domain-architect x2, backend-data x2, frontend-mobile x1)
  run_ci: non misurati
  limite_raggiunto: sì (limite delle 5 ore, 12/12 ~13:10 Roma)
  token: non misurati
next_action: "In un THREAD NUOVO (ondata 1 M05, continua): 1) revisione del codice della PR hub W-STA-001 (code-reviewer) e correzioni; unire con ci-ok verde (python3 scripts/hcm_merge_pr.py N). 2) W-STA-002 trasferimenti con il flusso richiesta/risposta di DEC-72 e la pagina hub delle sedi (DoR §3). 3) W-STA-007, W-STA-009. Poi HANDOFF e stop a fine ondata. Leggere docs/m05/README.md, docs/m05/01_DoR_M05.md e docs/m05/pacchetti/W-STA-001.md."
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
