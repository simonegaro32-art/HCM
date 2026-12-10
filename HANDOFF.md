# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-10 20:05 (Roma), thread M04 ondata 2 (parametri aziendali e schermate account).
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…66). Record di M01: `docs/m01/README.md`.

```yaml
work_key: W-CFG-003 (passo 5, L13)   # M04 ondata 2
milestone: M04
baseline_commit: 69842b3        # main dopo PR #108
branch: claude/project-thread-cyanpk
pr: "ondata 2 unite: #103 (W-CFG-002), #104 (W-CFG-004), #105 (hub accesso e Il mio account), #106 (W-CFG-003 deleghe e account), #107 (sessioni e dispositivi), #108 (Playwright L07); nessuna PR aperta oltre a quella di questo aggiornamento"
requirements: [REQ-CFG-002, REQ-CFG-003, REQ-CFG-004]
acceptance: [CA-CFG-002-01, CA-CFG-003-01, CA-CFG-004-01]
implementation_state: IN_PROGRESS     # W-CFG-002 e 004 IMPLEMENTED; W-CFG-003 passi 1-4 IMPLEMENTED, passo 5 (L13) da preparare
verification_state: NOT_RUN           # CI verde su tutte le PR dell'ondata 2; L13 col titolare NOT_RUN
changed_files: [HANDOFF.md, docs/m04/README.md, project/dependencies.toml]
last_verified_commit: 69842b3         # ci-ok verde sulla PR #108
checks:
  executed: ["CI ci-ok verde sulle PR #103-#108", "suite backend locale 1532+ PASS", "Vitest hub 141 PASS", "Playwright 4 percorsi PASS in CI (L07 per i percorsi coperti)"]
  not_run: [L13 UAT account col titolare, contrasto WCAG con strumento, telefono Android fisico (TBD-23), test con broker in locale, staging (DEC-17)]
  failed: []
blocking_tbd: []
open_decisions: []   # D8, D9, D13 chiuse come DEC-63, DEC-64, DEC-65; nuove sedi alle Direzioni con mandato pieno DEC-66
residui_harness: ["graphify: installato dallo script dell'ambiente cloud Default (graphify 0.9.127). Nei thread di progetto cloud gli hook e le permission di .claude/settings.json NON vengono eseguiti: grafo da generare a mano con graphify update . e perimetro HK-02 solo come regola scritta più controlli CI"]
deadlines: ["2026-12-20: scadono le eccezioni npm audit dell'app (cross-spawn): aggiornare Expo tra il 12 e il 20 dicembre (ondata 3)"]
uso:
  modello: claude-opus-5-5
  sessioni: 1 (thread M04 ondata 2, con subagent backend-data, frontend-mobile, domain-architect)
  run_ci: non misurati
  limite_raggiunto: no
  token: non misurati
next_action: "Ondata 2 di M04 quasi chiusa. Resta il passo 5 di W-CFG-003: preparare la prova L13 col titolare (hub sul Mac). Serve: (a) proxy di sviluppo in frontend/vite.config.ts verso l'API del compose (/api e /ws, HCM_API_URL) e HCM_WS_ORIGINI/HCM_URL_PUBBLICO nell'.env del compose; (b) un modo per leggere le email finte in locale (oggi EmailFinta tiene i messaggi solo in memoria: il recupero password non è provabile in L13 senza un adattatore di sviluppo, da progettare senza mai scrivere destinatari o corpi nei log); (c) guida passo passo per Simone (docker compose, crea-gestore con TOTP, attivazione azienda, primo accesso, account, delega, parametri). Docker non è disponibile nelle sessioni cloud: la procedura va verificata almeno con API locale + PostgreSQL usa e getta + vite dev. Poi ondata 3 (W-CFG-007, W-CFG-005) in un THREAD NUOVO, con D10-D11, e aggiornamento di Expo entro il 2026-12-20. Residui piccoli: issue #102; RiquadroCredenziali del GP con role alertdialog senza trappola del focus; catalogo provvisorio dei motivi di sospensione/disattivazione/reset TOTP nell'hub (API-TBD-01)."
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
1. Leggi questo file, `docs/DECISIONI.md` e l'indice della milestone in corso (`docs/m04/README.md`); poi solo il record del pacchetto su cui lavori (`docs/m04/pacchetti/W-xxx.md`). I documenti di BOOT (`docs/boot/`) e delle milestone chiuse (`docs/m01/`, `docs/m02/`) si aprono solo se servono per un riferimento preciso.
2. Controlla PR aperte e CI: `gh api repos/simonegaro32-art/hcm/pulls?state=open`.
3. Nessuna PR si unisce con `ci-ok` rosso. Merge dell'agente solo con `scripts/hcm_merge_pr.py`; PR di governance e pubblicazione finale del titolare (DEC-14).
