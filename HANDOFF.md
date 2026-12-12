# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-12 16:55 (Roma), thread M05 ondata 1 (W-STA-002).
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…73). Record di M01: `docs/m01/README.md`.

```yaml
work_key: W-STA-002   # M05 ondata 1 (operatori), secondo pacchetto
milestone: M05
baseline_commit: 8461211        # main dopo PR #117
branch: claude/w-sta-002-trasferimenti
pr: "#116 W-STA-001 server e #117 W-STA-001 hub (+DEC-72) unite con ci-ok verde; PR server W-STA-002 aperta, NON unita"
requirements: [REQ-STA-002]
acceptance: [CA-STA-002-01]
implementation_state: IN_REVIEW     # W-STA-001 IMPLEMENTED; W-STA-002 server IN_REVIEW, hub NOT_STARTED
verification_state: NOT_RUN         # CI e revisione DEC-26 della PR server W-STA-002
changed_files: [backend/src/hcm_backend/migrations/versions/0032_trasferimenti.py, backend/src/hcm_backend/trasferimenti.py, identita.py, operatori.py, titolo_offline.py, account.py, main.py, backend/tests/, backend/openapi.json, packages/api-types/schema.d.ts, docs/m05/, docs/DECISIONI.md]
last_verified_commit: bcb3799       # ci-ok verde sulla PR #117
checks:
  executed: ["PR #117: revisione del codice (4 rilievi corretti), ci-ok verde", "W-STA-002 server in locale: ruff, mypy, openapi --check, suite backend 1754 PASS (20 skipped broker = NOT_RUN), harness 118 PASS, baseline OK"]
  not_run: [CI e revisione DEC-26 della PR server W-STA-002, hub W-STA-002 (pagina Sedi, trasferimenti, richieste), contrasto AA]
  failed: []
blocking_tbd: []
open_decisions: ["Scheda D0-D6 senza risposta: consigliate applicate (regola del titolare fino al 13/12 8:00: senza risposta vale la consigliata)", "Motivi di 'non attivo' provvisori da confermare in blocco col titolare"]
residui_harness: ["graphify: installato dallo script dell'ambiente cloud Default (graphify 0.9.127). Nei thread di progetto cloud gli hook e le permission di .claude/settings.json NON vengono eseguiti: grafo da generare a mano con graphify update . e perimetro HK-02 solo come regola scritta più controlli CI", "npm audit signatures dell'app: retry x3 solo per EMISSINGSIGNATUREKEY (DEC-68)", "backend-checks: limite 25 minuti (DEC-71); la suite cresce, tenere d'occhio la durata", "test locali: PostgreSQL usa e getta in /tmp e venv Python 3.12 dal lockfile (il Python di sistema è 3.13); non lanciare due sessioni pytest in parallelo", "worktree dei subagent negato nei thread: i subagent lavorano nel checkout principale, uno alla volta"]
deadlines: []
uso:
  modello: claude-opus-5-5
  sessioni: 2 (thread M05 ondata 1, poi thread «Sviluppare M05 ondata 1 operatori»)
  run_ci: non misurati
  limite_raggiunto: sì una volta (12/12 ~13:10 Roma); regola del titolare fino al 13/12 8:00: ripartire subito al ripristino
  token: non misurati
next_action: "1) PR server W-STA-002: revisione DEC-26 (domain-architect), correzioni, merge con ci-ok verde. 2) PR hub W-STA-002 (pagina Sedi UI-CFG-02, sezione Sede e trasferimenti, richieste in arrivo/uscita; piano punti 12-14 in docs/m05/pacchetti/W-STA-002.md). 3) W-STA-007, W-STA-009. Poi HANDOFF e fine ondata (il coordinatore apre il thread successivo)."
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
