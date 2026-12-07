# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-08 (Roma), sessione cloud Claude Code (M03 completata: 22 W uniti, G-M03 da firmare).
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…54). Record di M01: `docs/m01/README.md`.

```yaml
work_key: G-M03                 # gate di M03; prossima milestone M04 (configurazione aziendale)
milestone: M03
baseline_commit: e7585b6        # main dopo PR #93 (W-SEC-011, ultimo W di M03)
branch: claude/project-thread-20xlia
pr: "#94 DEC-52/53/54; PR del report G-M03"
requirements: []
acceptance: []
implementation_state: IMPLEMENTED   # tutti i 22 W di M03 (indice docs/m03/README.md)
verification_state: PASS            # proposto PASS con residui in docs/m03/G-M03_Report_Gate.md, in attesa della firma del titolare
changed_files: [docs/m03/G-M03_Report_Gate.md, docs/m03/README.md, HANDOFF.md]
checks:
  executed: ["CI ci-ok verde su ogni PR di M03 (#54-#94)", "suite backend locale 1329+ PASS"]
  not_run: [L13 UAT account col titolare, L07 hub su browser (DEC-16), telefono Android fisico (TBD-23), test con broker in locale, staging (DEC-17)]
  failed: []
blocking_tbd: []   # TBD-12/13 (validazione legale) e TBD-23/25 restano al titolare, non bloccanti per M04
open_decisions: ["G-M03: firma del titolare sul report docs/m03/G-M03_Report_Gate.md"]
residui_harness: ["graphify: installato dallo script dell'ambiente cloud Default (verificato 2026-12-07: graphify 0.9.127). Nei thread di progetto cloud gli hook e le permission di .claude/settings.json NON vengono eseguiti (doc Claude Code 'Projects', 'What threads pick up from your repositories'; prova 2026-12-07: scrittura in .claude/ non bloccata da HK-02). Quindi nei thread: grafo da generare a mano con graphify update . (circa 9 s) e perimetro HK-02 solo come regola scritta più controlli CI; gli hook valgono solo in sessioni non di progetto o eseguite sul computer del titolare"]
deadlines: ["2026-12-20: scadono le eccezioni npm audit dell'app (cross-spawn): aggiornare Expo tra il 12 e il 20 dicembre"]
uso:
  modello: claude-opus-5-5
  sessioni: 1 (thread M03, sostituto), chiuso al gate
  run_ci: non misurati
  limite_raggiunto: no
  token: non misurati
next_action: "Dopo la firma di G-M03: avviare M04 (Configurazione aziendale, HCM-15 r.135-143) in un THREAD NUOVO per ogni ondata (scelta del titolare del 2026-12-07). Primo passo: DoR di M04 (docs/m04/01_DoR_M04.md) con hcm-plan, come docs/m03/01_DoR_M03.md; residui M03 da portare in M04: L13 UAT account, L07 browser, schermate account/permessi/dispositivi, provisioning prima Direzione (REQ-CFG-001), scope_changed. Scadenza: aggiornare Expo entro il 2026-12-20."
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
1. Leggi questo file, `docs/DECISIONI.md` e l'indice della milestone in corso (`docs/m03/README.md`); poi solo il record del pacchetto su cui lavori (`docs/m03/pacchetti/W-xxx.md`). I documenti di BOOT (`docs/boot/`) e delle milestone chiuse (`docs/m01/`, `docs/m02/`) si aprono solo se servono per un riferimento preciso.
2. Controlla PR aperte e CI: `gh api repos/simonegaro32-art/hcm/pulls?state=open`.
3. Nessuna PR si unisce con `ci-ok` rosso. Merge dell'agente solo con `scripts/hcm_merge_pr.py`; PR di governance e pubblicazione finale del titolare (DEC-14).
