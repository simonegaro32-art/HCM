# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-12 12:00 (Roma), chiusura di M04 (G-M04 firmato).
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…71). Record di M01: `docs/m01/README.md`.

```yaml
work_key: G-M04   # M04 chiusa
milestone: M04 (chiusa) -> M05
baseline_commit: 5a22805        # main dopo PR #113
branch: claude/chiusura-m04-1797072904
pr: "#113 (W-CFG-010, DEC-69/70/71, report G-M04) unita con ci-ok verde; PR di chiusura con la firma di G-M04 e questo HANDOFF"
requirements: []
acceptance: []
implementation_state: IMPLEMENTED   # 9 W di M04 (W-CFG-003 passo 5 = L13 rimandata a fine M06)
verification_state: PASS            # G-M04 PASS con residui, firmato dal titolare il 2026-12-12
changed_files: [HANDOFF.md, docs/m04/G-M04_Report_Gate.md, docs/m04/README.md, docs/m04/pacchetti/W-CFG-010.md]
last_verified_commit: 225443a       # ci-ok verde sulla PR #113
checks:
  executed: ["CI ci-ok verde sulla PR #113", "revisione DEC-26 di W-CFG-010 chiusa"]
  not_run: [L13/UA-12 col titolare (rimandata a fine M06), Android su emulatore per logo e nome, telefono fisico (TBD-23), staging (DEC-17)]
  failed: []
blocking_tbd: []
open_decisions: []
residui_harness: ["graphify: installato dallo script dell'ambiente cloud Default (graphify 0.9.127). Nei thread di progetto cloud gli hook e le permission di .claude/settings.json NON vengono eseguiti: grafo da generare a mano con graphify update . e perimetro HK-02 solo come regola scritta più controlli CI", "npm audit signatures dell'app: retry x3 solo per EMISSINGSIGNATUREKEY (DEC-68)", "backend-checks: limite 25 minuti (DEC-71); la suite cresce, tenere d'occhio la durata", "test locali: non lanciare due sessioni pytest in parallelo sullo stesso PostgreSQL (i ruoli sono del cluster)"]
deadlines: []
uso:
  modello: claude-opus-5-5
  sessioni: 1 (thread M04 ondata 4)
  run_ci: non misurati
  limite_raggiunto: no
  token: non misurati
next_action: "M05 (Risorse) in un THREAD NUOVO: DoR di M05 (HCM-15 §M05) con le ondate e le scelte da chiedere al titolare; leggere HANDOFF, docs/DECISIONI.md, docs/m04/G-M04_Report_Gate.md §4 (residui). Avvisare il titolare a fine M06 per la prima demo e L13."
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
