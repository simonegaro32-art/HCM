# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-12 18:20 (Roma), fine dell'ondata 1 di M05 (operatori).
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…73). Record di M05: `docs/m05/README.md`.

```yaml
work_key: M05-ondata-1   # W-STA-001, 002, 007, 009 (operatori) chiusa
milestone: M05
baseline_commit: da36484        # main dopo PR #119
branch: claude/w-sta-009-preferenze
pr: "#116-#119 unite con ci-ok verde (W-STA-001 server e hub, W-STA-002 server e hub); #120 W-STA-007 da unire con ci-ok verde; PR di W-STA-009 con questo HANDOFF"
requirements: [REQ-STA-001, REQ-STA-002, REQ-STA-007, REQ-STA-009]
acceptance: [CA-STA-001-01, CA-STA-002-01, CA-STA-007-01, CA-STA-009-01]
implementation_state: IMPLEMENTED   # i 4 W dell'ondata 1
verification_state: NOT_RUN         # PASS in CI per 001 e 002; 007 e 009 fino al loro ci-ok
changed_files: [docs/m05/pacchetti/W-STA-009.md, backend/tests/test_idoneita.py, backend/tests/test_operatori_api.py, docs/m05/README.md, HANDOFF.md]
last_verified_commit: 7d90797       # ci-ok verde sulla PR #119
checks:
  executed: ["revisioni DEC-26 di W-STA-001 e W-STA-002 server (correzioni applicate)", "revisione del codice degli hub di W-STA-001 (4 rilievi) e W-STA-002 (3 rilievi), corretti", "suite backend 1765 PASS in locale (20 skipped broker = NOT_RUN)", "Vitest 256 PASS, Playwright 12 PASS (API simulata)"]
  not_run: [ci-ok di #120 e della PR di W-STA-009, prova dell'hub contro il server reale, contrasto AA (UX-TBD-12), Android]
  failed: []
blocking_tbd: []
open_decisions: ["Scheda D0-D6 senza risposta: consigliate applicate (regola del titolare: senza risposta vale la consigliata)", "Motivi di 'non attivo' provvisori (cessazione_rapporto, sospensione_temporanea, errore_inserimento, altro) da confermare in blocco col titolare", "Sedi: un 403 mette tutta la pagina in sola lettura (scelta dell'agente da rivedere)"]
residui_harness: ["graphify: installato dallo script dell'ambiente cloud Default (graphify 0.9.127). Nei thread di progetto cloud gli hook e le permission di .claude/settings.json NON vengono eseguiti: grafo da generare a mano con graphify update . e perimetro HK-02 solo come regola scritta più controlli CI", "npm audit signatures dell'app: retry x3 solo per EMISSINGSIGNATUREKEY (DEC-68)", "backend-checks: limite 25 minuti (DEC-71); la suite cresce, tenere d'occhio la durata", "test locali: PostgreSQL usa e getta in /tmp e venv Python 3.12 dal lockfile (il Python di sistema è 3.13); non lanciare due sessioni pytest in parallelo", "worktree dei subagent negato nei thread: i subagent lavorano nel checkout principale, uno alla volta", "Vitest: attesa delle query asincrone a 5 s (frontend/test/unit/impostazioni.ts) per prove instabili sui runner carichi; se tornano rosse a caso, cercare la causa e non alzare ancora il limite"]
deadlines: []
uso:
  modello: claude-opus-5-5
  sessioni: 2 (thread «Sviluppare M05 Risorse» e «Sviluppare M05 ondata 1 operatori»)
  run_ci: non misurati
  limite_raggiunto: sì una volta (12/12 ~13:10 Roma); regola del titolare fino al 13/12 8:00: ripartire subito al ripristino
  token: non misurati
next_action: "Se #120 o la PR di W-STA-009 non sono unite: unirle con ci-ok verde (python3 scripts/hcm_merge_pr.py N). Poi M05 ondata 2 (veicoli: W-VEH-002 -> 008 -> 007 -> 006) in un THREAD NUOVO aperto dal coordinatore: chiedere al titolare D7 (targa, motivi di indisponibilità) e D8 (chi registra il rientro) con scheda e consigliata (DoR §4.2). Leggere HANDOFF, DECISIONI, docs/m05/README.md, docs/m05/01_DoR_M05.md."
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
