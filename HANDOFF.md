# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-13 08:05 (Roma), stop delle 8:00 a metà dell'ondata 2 di M05 (veicoli).
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…75). Record di M05: `docs/m05/README.md`.

```yaml
work_key: M05-ondata-2   # W-VEH-002 -> 008 -> 007 -> 006 (veicoli), IN CORSO
milestone: M05
baseline_commit: fd4419c        # main dopo PR #122
branch: claude/project-thread-5c5jy0
pr: "#122 unita (W-VEH-002 server, DEC-74/75); #123 aperta con ci-ok VERDE sul commit 0d563bd (W-VEH-002 hub): unirla per prima (questo HANDOFF è aggiunto alla stessa PR, attendere il nuovo ci-ok)"
requirements: [REQ-VEH-002, REQ-VEH-008, REQ-VEH-007, REQ-VEH-006]
acceptance: [CA-VEH-002-01, CA-VEH-008-01, CA-VEH-007-01, CA-VEH-006-01]
implementation_state: IN_PROGRESS   # 002 IMPLEMENTED; 008 e 007 pronti NON committati (patch); 006 NOT_STARTED
verification_state: NOT_RUN         # PASS in CI per 002 server; il resto fino al ci-ok
lavoro_salvato_fuori_dal_repo: "/mnt/project-files/hcm-wip/m05-ondata2-veh008-veh007.patch (git apply su 0d563bd, verificato con git apply --check). Contiene: W-VEH-008 (veicoli_impatti.py + test_veicoli_impatti.py, record docs/m05/pacchetti/W-VEH-008.md) e W-VEH-007 (migrazione 0034_rientri_veicoli.py, veicoli_rientri.py, parametri.valore_di_sede, 2 rotte S/vehicles/{id}/returns, vehicle_event 'rientro_registrato', test_migrazione_0034.py, test_rientri_veicoli_api.py, head 0033->0034 nei test di migrazione, openapi.json e schema.d.ts rigenerati, hub: «Registra il rientro in sede» e «Ultimi rientri» nel dettaglio veicolo + prova Vitest; record docs/m05/pacchetti/W-VEH-007.md)"
checks:
  executed: ["W-VEH-002: revisione DEC-26 (8 rilievi corretti), code-reviewer hub (5 rilievi corretti), ci-ok PR #122 e #123", "W-VEH-008: 4 prove pure PASS in locale", "W-VEH-007: revisione DEC-26 (2 maggiori e 6 minori: 7 corretti, 1 lasciato come prassi del repo, decisione aperta sulla rettifica), test 0034 e API PASS in locale, Vitest 266 PASS, build PASS"]
  not_run: [ci-ok di W-VEH-008 e W-VEH-007, suite backend completa con la 0034, revisione del codice dell'hub dei rientri]
  failed: []
blocking_tbd: []
open_decisions: ["Motivi di fermo provvisori (manutenzione, guasto, preparazione, altro) da confermare in blocco", "Rettifica di un rientro registrato per errore (evento compensativo o Idempotency-Key): decidere nel piano di W-VEH-001", "Motivi di 'non attivo' degli operatori provvisori, da confermare"]
residui_harness: ["Nei thread cloud hook e permission di .claude/settings.json non girano: perimetro come regola scritta più CI", "backend-checks: limite 25 minuti (DEC-71)", "test locali: PostgreSQL in /tmp e venv Python 3.12; mai due pytest in parallelo; se compare DependentObjectsStillExist su hcm_retention, eliminare il database hcm_test_* rimasto da una sessione interrotta", "worktree dei subagent negato nei thread"]
deadlines: []
uso:
  modello: claude-opus-5-5
  sessioni: 1 (thread «Sviluppare M05 ondata 2 veicoli»)
  limite_raggiunto: no; stop alle 8:00 del 13/12 per la finestra del titolare
next_action: "Thread NUOVO al via di Simone. 1) Unire #123 con ci-ok verde (python3 scripts/hcm_merge_pr.py 123). 2) Ripartire il branch da main, git apply della patch in /mnt/project-files/hcm-wip/, aprire PR W-VEH-008 (solo veicoli_impatti.py, test_veicoli_impatti.py, record 008) e unirla con ci-ok; poi PR W-VEH-007 con il resto (revisione del codice dell'hub prima del merge; suite backend completa). 3) W-VEH-006 attrezzature per operatore (PUT S/operators/{id}/equipment come le qualifiche di W-STA-001, operator_equipment, UI-RES-09, DEC-26). 4) Fine ondata: HANDOFF e avviso al coordinatore; ondata 3 in thread nuovo."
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
