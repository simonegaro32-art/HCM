# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-17 (Roma), fine dell'ondata 6 di M05 e report G-M05 pronto per la firma.
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…86). Record di M05: `docs/m05/README.md`; report di gate: `docs/m05/G-M05_Report_Gate.md`.

```yaml
work_key: M05-gate   # ondata 6 (W-REQ-005, passi risorse dell'onboarding, Android) CHIUSA; G-M05 da firmare
milestone: M05
baseline_commit: ded4fd7        # main dopo PR #134
branch: claude/project-thread-zwx6jv
pr: "PR del report G-M05 e di questo HANDOFF (da unire con ci-ok verde); PR #134 (ondata 6) unita"
requirements: [REQ-REQ-005, REQ-CFG-010]
acceptance: [CA-REQ-005-01]
implementation_state: IMPLEMENTED   # 0042 checklist, 0043 passi onboarding, hub Checklist, schermata app, passo emulatore
verification_state: PASS            # ci-ok verde della PR #134 su 975a69b (anche android-build con emulatore)
changed_files: [docs/m05/G-M05_Report_Gate.md, docs/m05/README.md, HANDOFF.md]
last_verified_commit: 975a69b
checks:
  executed: ["W-REQ-005: revisione DEC-26 (1 bloccante: test delle migrazioni 0042/0043 aggiunti; mancanze sempre visibili, istante del controllo dal database, extra passato non rimovibile, origine manuale coerente: corretti)", "hub e app: revisione del codice (1 rilievo: esiti del giorno vecchio, corretto)", "ci-ok verde sulla PR #134 (suite backend completa, Playwright, Vitest, emulatore Android)"]
  not_run: ["UA-04 completa (visite in M06)", "telefono fisico (TBD-23)", "L13/UA-12 col titolare (fine M06)"]
  failed: ["primo giro CI della PR #134: test_migrazione_0037 si aspettava ancora la versione 0041, corretto", "android-build: EMISSINGSIGNATUREKEY su un giro, passato al giro successivo"]
blocking_tbd: []
open_decisions: ["Firma di G-M05 da parte del titolare (report in docs/m05/G-M05_Report_Gate.md)", "Valori provvisori da confermare in blocco: motivi operatori e veicoli, D14, D16 15 minuti, finestre checklist 60/30/7 giorni (DEC-85), limiti Excel", "Tolleranza della continuita ricorrente CON-04 ancora senza valore", "CA di M05 legati alle visite parziali fino a M06; avviso in tempo reale e offline della checklist in M08", "M06: FK di route_block_id, colonna della revisione di origine delle occupazioni con nome ammesso da TV-CFG-006, alert su fermi o trasferimenti dopo un'occupazione confermata, extra della checklist dalle visite (SC-03-27)", "Rettifica per aggiunta degli sforamenti (M08)", "Pulizia periodica delle anteprime di import abbandonate (TBD-11/12)"]
residui_harness: ["Nei thread cloud hook e permission di .claude/settings.json non girano: perimetro come regola scritta piu CI", "backend-checks: limite 25 minuti (DEC-71); con l'ondata 6 il job dura circa 23 minuti e 20 secondi: al prossimo aumento serve una decisione (dividere il job o alzare il limite)", "android-build: npm audit signatures puo fallire 3 volte di fila con EMISSINGSIGNATUREKEY (DEC-68); un rilancio basta", "compose-integration: l'avvio dei container puo fallire (exit 255) per cause esterne; un rilancio basta", "Una nuova migrazione cambia la versione di testa: aggiornare TUTTI i test che la confrontano (grep di '\"00NN\"' in backend/tests, anche test_migrazione_0025/0026/0037)", "test locali: PostgreSQL usa e getta come utente postgres sulla porta 5433, HCM_PG_ADMIN_DSN=postgresql://postgres@localhost:5433/postgres; venv con python3.12; mai due pytest in parallelo", "Playwright locale: npm run build prima, poi HCM_CHROMIUM=/opt/pw-browsers/chromium npx playwright test", "TV-CFG-006 (test_prodotto_unico): le rotte GET senza parametri rispondono 200/422 anche a D e A, mai 403; nessun nome con plan, module, feature"]
deadlines: []
uso:
  modello: claude-opus-5-5
  sessioni: 1 (thread «Sviluppare M05 ondata 6 e gate», 17/12, con un riassunto del contesto)
  run_ci: 4 (2 annullati da push successivi)
  limite_raggiunto: no
  token: non misurati
next_action: "1) Se la PR del report G-M05 non e unita: unirla con ci-ok verde (python3 scripts/hcm_merge_pr.py <n>). 2) Attendere la firma del titolare su G-M05 (docs/m05/G-M05_Report_Gate.md §6): alla firma registrarla in §6 con data e parole del titolare. 3) Solo dopo la firma: DoR di M06 (visite e pianificazione) in un THREAD NUOVO, leggendo HANDOFF, DECISIONI, il report G-M05 §4 e HCM-15 §M06."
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
