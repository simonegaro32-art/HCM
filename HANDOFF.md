# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-08 14:20 (Roma), thread M04 ondata 1, FERMATO su richiesta del titolare (riparte quando lo dice lui, in un thread nuovo).
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…54). Record di M01: `docs/m01/README.md`.

```yaml
work_key: G-M03                 # gate di M03; prossima milestone M04 (configurazione aziendale)
milestone: M03
baseline_commit: 5e423e0        # main dopo PR #94 (DEC-52/53/54)
branch: claude/project-thread-20xlia
pr: "#94 DEC-52/53/54; PR del report G-M03"
requirements: []
acceptance: []
implementation_state: IMPLEMENTED   # tutti i 22 W di M03 (indice docs/m03/README.md)
verification_state: PASS            # G-M03 PASS con residui, firmato dal titolare il 2026-12-08 (docs/m03/G-M03_Report_Gate.md)
changed_files: [docs/m03/G-M03_Report_Gate.md, docs/m03/README.md, HANDOFF.md]
checks:
  executed: ["CI ci-ok verde su ogni PR di M03 (#54-#94)", "suite backend locale 1329+ PASS"]
  not_run: [L13 UAT account col titolare, L07 hub su browser (DEC-16), telefono Android fisico (TBD-23), test con broker in locale, staging (DEC-17)]
  failed: []
blocking_tbd: []   # TBD-12/13 (validazione legale) e TBD-23/25 restano al titolare, non bloccanti per M04
open_decisions: []
residui_harness: ["graphify: installato dallo script dell'ambiente cloud Default (verificato 2026-12-07: graphify 0.9.127). Nei thread di progetto cloud gli hook e le permission di .claude/settings.json NON vengono eseguiti (doc Claude Code 'Projects', 'What threads pick up from your repositories'; prova 2026-12-07: scrittura in .claude/ non bloccata da HK-02). Quindi nei thread: grafo da generare a mano con graphify update . (circa 9 s) e perimetro HK-02 solo come regola scritta più controlli CI; gli hook valgono solo in sessioni non di progetto o eseguite sul computer del titolare"]
deadlines: ["2026-12-20: scadono le eccezioni npm audit dell'app (cross-spawn): aggiornare Expo tra il 12 e il 20 dicembre"]
uso:
  modello: claude-opus-5-5
  sessioni: 1 (thread M03, sostituto), chiuso al gate
  run_ci: non misurati
  limite_raggiunto: no
  token: non misurati
next_action: "FERMO: ripartire solo quando il titolare lo dice, in un THREAD NUOVO. Stato M04 ondata 1: W-CFG-001 server (PR #97) e hub con PDF delle credenziali (PR #98) UNITE. W-CFG-009 (disattivazione/riattivazione) nella PR #99 (branch claude/project-thread-97kdur): prima revisione DEC-26 OK con correzioni, tutte fatte nel commit 9ca7f68 (suite locale 1447 PASS); mancano CI verde sull'ultimo commit, una rilettura veloce delle correzioni (domain-architect) e il merge con hcm_merge_pr.py. Poi: W-CFG-006 (solo test di verifica, DoR §5), pannello hub UI-GP-02 per disattivare/riattivare, issue per i job vecchi non rivalidati alla riattivazione, elenchi dei motivi di disattivazione provvisori da confermare col titolare. Decisioni nuove: DEC-55…62 (DEC-61 è la skill ui-ux-pro-max, DEC-62 la disattivazione). Ondate successive di M04: DoR docs/m04/01_DoR_M04.md §3 e domande D8-D13 §4.3. Scadenza: aggiornare Expo entro il 2026-12-20."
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
