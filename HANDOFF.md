# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-06 ~06:25 (Roma), sessione cloud Claude Code (M03 ondata 2: W-SEC-003 in PR #63 approvata, W-SEC-004 in PR propria approvata; lavoro in pausa alle 8:00 su richiesta del titolare).
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…35). Record di M01: `docs/m01/README.md`.

```yaml
work_key: W-SEC-004             # ondata 2 di M03
milestone: M03
baseline_commit: 8152798     # main dopo PR #64
branch: claude/w-sec-004-sessioni   # sopra claude/w-sec-003-accesso (PR #63)
worktree: .claude/worktrees/w-sec-004
requirements: [REQ-SEC-003, REQ-SEC-004]
acceptance: [CA-SEC-003-01, CA-SEC-004-01]
implementation_state: IN_REVIEW
verification_state: NOT_RUN     # esiti locali verdi (739 test backend); manca ci-ok; al massimo PASS parziale (TBD-09, TBD-22, TBD-25)
last_verified_commit: 8152798
changed_files: [backend/*, frontend/src/api/*, mobile/src/auth/*, packages/api-types/*, docs/m03/README.md, docs/DECISIONI.md, infrastructure/compose/*, HANDOFF.md]
checks:
  executed: ["W-SEC-003 (PR #63): revisione indipendente OK (login incluso, DEC-35); ci-ok verde su tutto tranne android-build", "W-SEC-004: due revisioni indipendenti, esito OK; controlli locali verdi", "eccezione cross-spawn GHSA-m6qr (PR #64) unita"]
  not_run: [ci-ok su W-SEC-004, prove su browser e dispositivo reali, revoca WS fra repliche in processi separati, staging (DEC-17)]
  failed: ["android-build su PR #63: nuovo avviso npm GHSA-w3gc-668g-rf8f su cross-spawn (solo build mobile), serve eccezione con scadenza approvata dal titolare (scheda inviata il 2026-12-06)"]
blocking_tbd: []   # TBD-09/22/11/25 provvisori restrittivi, non bloccanti
open_decisions: ["eccezione npm per GHSA-w3gc-668g-rf8f (scheda 2026-12-06)", "conferma del titolare sul modello di sessione (30 giorni, titolo 15 min, grazia 60 s; ogni riduzione di permessi chiude tutte le sessioni) prima di dichiarare PASS TV-SEC-004 (HCM-04:497)"]
deadlines: ["2026-12-20: scadono le eccezioni npm audit dell'app (cross-spawn, minimatch): aggiornare Expo tra il 12 e il 20 dicembre"]
uso:
  modello: non registrato
  sessioni: 1 (thread M03)
  run_ci: non misurati
  limite_raggiunto: si   # pause del 2026-12-04 per fine utilizzo; minuti GitHub Actions finiti, repo reso pubblico dal titolare
  token: non misurati
next_action: "PAUSA: riprendere solo al segnale del titolare. Poi: se approvata, PR con l'eccezione GHSA-w3gc-668g-rf8f; unire #63 con ci-ok verde; fare merge di main nel branch di W-SEC-004, ribasare la PR su main e unirla con ci-ok verde; poi W-SEC-006 e W-SEC-005."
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
1. Leggi questo file, `docs/DECISIONI.md`, `docs/boot/BOOT-04-05-09_Repo_CI_Configurazione.md` e `docs/boot/BOOT-10-11_Smoke_Test_e_Checklist_H0.md`.
2. Controlla PR aperte e CI: `gh api repos/simonegaro32-art/hcm/pulls?state=open`.
3. Nessuna PR si unisce con `ci-ok` rosso. Merge dell'agente solo con `scripts/hcm_merge_pr.py`; PR di governance e pubblicazione finale del titolare (DEC-14).
