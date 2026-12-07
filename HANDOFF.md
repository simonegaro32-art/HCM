# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-07 (Roma), sessione cloud Claude Code (M03: W-SEC-007 server e DEC-46 unite, parte app in PR).
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…51). Record di M01: `docs/m01/README.md`.

```yaml
work_key: W-HIS-003             # ondata 6 di M03 (secondo pacchetto, dopo W-SEC-008)
milestone: M03
baseline_commit: 2d315af     # main dopo PR #84 (W-SEC-007 parte 2 server)
branch: w-his-003   # commit locale, nessun push (base 954f7bd, contiene W-SEC-008)
pr: da aprire
requirements: [REQ-HIS-003]
acceptance: [CA-HIS-003-01]
implementation_state: IN_REVIEW   # W-HIS-003 (W-SEC-008 e W-SEC-012 sul ramo base, da unire)
verification_state: NOT_RUN     # locale: pytest backend PASS (numeri in docs/m03/pacchetti/W-HIS-003.md), ruff, mypy; TV non applicabile (CA-HIS-003-01 coperto da pytest); revisione indipendente (DEC-26) non eseguita; manca ci-ok
changed_files: [backend/src/hcm_backend/{blocco_legale,main,permessi}.py, backend/src/hcm_backend/migrations/versions/0022_blocco_legale_rotte.py, backend/tests/{test_blocco_legale_api,test_migrazione_0022}.py, backend/tests (testa migrazione 0021 -> 0022; test_migrazione_0021 per il runtime su legal_hold), backend/openapi.json, packages/api-types/schema.d.ts, docs/m03/README.md, HANDOFF.md]
checks:
  executed: ["W-HIS-003: pytest backend, ruff, mypy, harness, rls, check_baseline, openapi --check, tsc (esiti in docs/m03/pacchetti/W-HIS-003.md)"]
  not_run: [ci-ok su W-SEC-008 e W-SEC-012, revisione indipendente W-SEC-008, validazione legale delle regole (TBD-13), test con broker, prova reale di Keystore/biometria/root (TBD-23), staging (DEC-17)]
  failed: []
blocking_tbd: []   # TBD-11/12/13 non bloccanti; valori provvisori H1-H8 in docs/m03/pacchetti/W-HIS-001.md
open_decisions: ["W-HIS-001: valori provvisori H1-H8 (solo visite rettificabili, una rettifica per evento, chiave PER-027) da confermare", "W-SEC-005: valori provvisori (link 30 min, 3 invii/ora, TOTP richiesto nel recupero) in docs/m03/pacchetti/W-SEC-005.md", "W-SEC-006: un deny su account.*.gestire toglie anche la chiusura delle sessioni? (scheda 2026-12-06)", "W-SEC-009: valori provvisori D2-D8 in docs/m03/pacchetti/W-SEC-009.md da confermare prima del PASS", "W-HUB-016: scelte provvisorie U1-U7 in docs/m03/pacchetti/W-HUB-016.md (sede nel percorso + contesto di sessione, solo D/A, ultima sede non ricordata)"]
residui_harness: ["graphify: installato dallo script dell'ambiente cloud Default (verificato 2026-12-07: graphify 0.9.127). Nei thread di progetto cloud gli hook e le permission di .claude/settings.json NON vengono eseguiti (doc Claude Code 'Projects', 'What threads pick up from your repositories'; prova 2026-12-07: scrittura in .claude/ non bloccata da HK-02). Quindi nei thread: grafo da generare a mano con graphify update . (circa 9 s) e perimetro HK-02 solo come regola scritta più controlli CI; gli hook valgono solo in sessioni non di progetto o eseguite sul computer del titolare"]
deadlines: ["2026-12-20: scadono le eccezioni npm audit dell'app (cross-spawn): aggiornare Expo tra il 12 e il 20 dicembre"]
uso:
  modello: claude-opus-5-5
  sessioni: 1 (thread M03, sostituto)
  run_ci: non misurati
  limite_raggiunto: no
  token: non misurati
next_action: "W-HIS-002 (anonimizzazione account, DEC-50); poi W-SEC-011 (DEC-51, export con avvisi.PREFISSO_EXPORT). Aprire le PR di W-SEC-012, W-SEC-008 e W-HIS-003 e unirle con ci-ok verde (W-HIS-003 dipende da 0021: unire dopo W-SEC-008). Valori provvisori da presentare in blocco prima di G-M03 (H, D, U, P, Q, A1-A2, V1 di W-SEC-012; P1-P7 di W-SEC-008; L1-L5 di W-HIS-003)."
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
