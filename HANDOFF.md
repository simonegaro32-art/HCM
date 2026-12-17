# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-17 10:45 (Roma), fine dell'ondata 2 di M05 (veicoli e dotazioni).
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…76). Record di M05: `docs/m05/README.md`.

```yaml
work_key: M05-ondata-2   # W-VEH-002 -> 008 -> 007 -> 006 (veicoli e dotazioni), CHIUSA lato codice
milestone: M05
baseline_commit: 3d058ab        # main dopo PR #124
branch: claude/w-veh-006
pr: "#122, #123 (W-VEH-002), #124 (W-VEH-008) unite con ci-ok verde; #125 (W-VEH-007) e la PR di W-VEH-006 con questo HANDOFF da unire con ci-ok verde"
requirements: [REQ-VEH-002, REQ-VEH-008, REQ-VEH-007, REQ-VEH-006]
acceptance: [CA-VEH-002-01, CA-VEH-008-01, CA-VEH-007-01, CA-VEH-006-01]
implementation_state: IMPLEMENTED   # i 4 W dell'ondata 2 (008 solo regole pure, collegamento con W-VEH-001/M06)
verification_state: NOT_RUN         # PASS in CI per 002 e 008; 007 e 006 fino al loro ci-ok; CA-VEH-006-01 e CA-VEH-008-01 parziali (assegnazioni in W-VEH-001/M06)
changed_files: [backend/src/hcm_backend/migrations/versions/0035_dotazioni_operatori.py, backend/src/hcm_backend/operatori.py, backend/src/hcm_backend/idoneita.py, backend/src/hcm_backend/cataloghi.py, backend/src/hcm_backend/main.py, backend/openapi.json, packages/api-types/schema.d.ts, frontend/src/operatori/, frontend/test/unit/, backend/tests/, docs/DECISIONI.md, docs/m05/, HANDOFF.md]
last_verified_commit: 2bbdb9b       # ci-ok verde sulla PR #124
checks:
  executed: ["W-VEH-007: revisione DEC-26 (7 corretti) e code-reviewer hub (1 importante corretto)", "W-VEH-006: revisione DEC-26 OK (2 minori corretti, 1 documentato, 1 residuo; CA parziale), code-reviewer hub (3 corretti)", "locale W-VEH-006: 360 + 100 + 35 test backend PASS (3 SKIPPED broker = NOT_RUN), Vitest 272 PASS, tsc e build PASS"]
  not_run: [ci-ok di #125 e della PR di W-VEH-006, suite backend completa in locale (solo in CI), Playwright e prova contro il server reale, Android]
  failed: []
blocking_tbd: []
open_decisions: ["Motivi di fermo dei veicoli e di 'non attivo' degli operatori provvisori, da confermare in blocco col titolare", "Rettifica di un rientro registrato per errore: decidere nel piano di W-VEH-001", "CA-VEH-006-01 (controllo all'assegnazione) e CA-VEH-008-01 (veicolo davvero prenotato): da completare con W-VEH-001 e M06, da riportare nel report G-M05"]
residui_harness: ["Nei thread cloud hook e permission di .claude/settings.json non girano: perimetro come regola scritta più CI", "backend-checks: limite 25 minuti (DEC-71)", "android-build: npm audit signatures può fallire 3 volte di fila con EMISSINGSIGNATUREKEY (DEC-68); un rilancio dei job falliti è bastato il 17/12", "test locali: PostgreSQL usa e getta come utente postgres (su postgres -c initdb/pg_ctl da /usr/lib/postgresql/16/bin, porta a scelta), HCM_PG_ADMIN_DSN=postgresql://postgres@localhost:PORTA/postgres, venv Python 3.12 dal lockfile; mai due pytest in parallelo", "worktree dei subagent negato nei thread: lavorano nel checkout principale, uno alla volta"]
deadlines: []
uso:
  modello: claude-opus-5-5
  sessioni: 1 (thread «Proseguire M05 ondata 2 veicoli», 17/12)
  run_ci: non misurati
  limite_raggiunto: no
  token: non misurati
next_action: "1) Se #125 o la PR di W-VEH-006 non sono unite: unirle con ci-ok verde (python3 scripts/hcm_merge_pr.py N), prima #125. 2) Ondata 3 di M05 in un THREAD NUOVO: W-STA-005 -> W-STA-003 (+ issue #102) -> W-CFG-008 -> W-STA-015 (DoR docs/m05/01_DoR_M05.md, scelte D9+ con le consigliate per la delega del titolare del 17/12, registrate in DECISIONI). Leggere HANDOFF, DECISIONI, docs/m05/README.md e la DoR."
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
