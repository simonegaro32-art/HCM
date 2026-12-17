# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-17 (Roma), fine dell'ondata 5 di M05 (occupazioni ed equipaggi).
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…84). Record di M05: `docs/m05/README.md`.

```yaml
work_key: M05-ondata-5   # W-VEH-001 -> W-VEH-003 -> W-VEH-004 -> W-STA-008, CHIUSA lato codice
milestone: M05
baseline_commit: 4c4f05a        # main dopo PR #131
branch: claude/project-thread-et6xty
pr: "#132 (tutta l'ondata 5, issue #133 e questo HANDOFF): da unire con ci-ok verde"
requirements: [REQ-VEH-001, REQ-VEH-003, REQ-VEH-004, REQ-STA-008]
acceptance: [CA-VEH-001-01, CA-VEH-003-01, CA-VEH-004-01, CA-STA-008-01]   # tutti parziali fino a M06 (visite)
implementation_state: IMPLEMENTED   # migrazione 0041 occupazioni, servizio interno di conferma, regole pure (assegnazione_veicoli, equipaggi, continuita)
verification_state: NOT_RUN         # fino al ci-ok della PR #132
changed_files: [backend/src/hcm_backend/migrations/versions/0041_occupazioni.py, backend/src/hcm_backend/occupazioni.py, backend/src/hcm_backend/assegnazione_veicoli.py, backend/src/hcm_backend/equipaggi.py, backend/src/hcm_backend/continuita.py, backend/tests/, frontend/test/unit/ (helper per #133), docs/DECISIONI.md, docs/m05/, HANDOFF.md]
last_verified_commit: null          # ci-ok non ancora verde sull'ultimo commit dell'ondata
checks:
  executed: ["W-VEH-001: revisione DEC-26 (0 bloccanti, 3 maggiori, 3 minori: corretti o dichiarati in DEC-83)", "equipaggi e continuita: /code-review medium, 5 rilievi corretti", "locale con PostgreSQL 16: migrazione 0041, occupazioni (anche conferme concorrenti e serializzazione con trasferimenti e fermi), assegnazione, equipaggi, continuita, prodotto unico, inventario isolamento, tenant AST, architettura PASS", "harness 118, Vitest 288, tsc PASS; i tre file Vitest instabili 4 giri su 4 verdi con la CPU occupata"]
  not_run: [ci-ok dell'ultimo commit, suite backend completa in locale (solo in CI), Android]
  failed: ["primo giro CI della PR #132: backend-checks rosso su TV-CFG-006 (colonna source_plan_revision_id con termine vietato): colonna tolta, arriva in M06"]
blocking_tbd: []
open_decisions: ["Motivi e limiti provvisori (fermo veicoli, 'non attivo' operatori, sforamenti, import) da confermare in blocco col titolare", "Codici di non fattibilita D14 (DEC-80) e nuovi codici provvisori di DEC-84 da confermare in blocco (TBD-05)", "D16 15 minuti provvisori (TBD-14); tolleranza della continuita ricorrente CON-04 ancora da decidere (nessun valore nel codice)", "Tutti i CA di M05 legati alle visite parziali fino a M06, da riportare nel report G-M05", "M06: FK di route_block_id e colonna della revisione di origine delle occupazioni con un nome ammesso da TV-CFG-006; alert quando un fermo o un trasferimento nasce dopo un'occupazione confermata", "Rettifica per aggiunta degli sforamenti (M08)", "Pulizia periodica delle anteprime di import abbandonate (TBD-11/12)"]
residui_harness: ["Nei thread cloud hook e permission di .claude/settings.json non girano: perimetro come regola scritta piu CI", "backend-checks: limite 25 minuti (DEC-71); con l'ondata 5 il job dura circa 23 minuti, da tenere d'occhio", "android-build: npm audit signatures puo fallire 3 volte di fila con EMISSINGSIGNATUREKEY (DEC-68); un rilancio dei job falliti basta", "compose-integration: l'avvio dei container puo fallire (exit 255) per cause esterne; un rilancio dei job falliti basta", "frontend-checks: i test Vitest instabili per tempi (sessioniDispositivi, gestione, operatori) sono stati corretti con la issue #133; se ne compare un altro, stesso rimedio (aspettare la fine dei caricamenti, mai alzare i timeout)", "test locali: PostgreSQL usa e getta come utente postgres, avviato con -o \"-p 5433 -k /tmp -c listen_addresses=localhost\", HCM_PG_ADMIN_DSN=postgresql://postgres@localhost:5433/postgres; venv con python3.12; mai due pytest in parallelo", "Playwright locale: HCM_CHROMIUM=/opt/pw-browsers/chromium", "test_tenant_ast: l'origine di transazione_async deve essere un nome semplice (es. sessione = sede.sessione)", "TV-CFG-006 (test_prodotto_unico): nessun nome di tabella, colonna o vincolo con termini come plan, module, feature; controllarlo prima di copiare nomi da HCM-07"]
deadlines: []
uso:
  modello: claude-opus-5-5
  sessioni: 1 (thread «Sviluppare M05 ondata 5», 17/12, con una pausa per limite d'uso)
  run_ci: non misurati
  limite_raggiunto: si, una volta (ripresa dopo il ripristino)
  token: non misurati
next_action: "1) Se la PR #132 non e unita: unirla con ci-ok verde (python3 scripts/hcm_merge_pr.py 132). 2) Ondata 6 di M05 in un THREAD NUOVO: W-REQ-005 (checklist attrezzature, D18 con la consigliata: rotte M/checklists e schermata minima Expo con prova su emulatore), poi i passi operatori, veicoli e turni dell'onboarding e la verifica delle risorse (D19 con la consigliata), logo e nome su emulatore Android (residuo n.7), UA-04 in integrazione e report G-M05 (la firma resta del titolare). Leggere HANDOFF, DECISIONI, docs/m05/README.md e la DoR."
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
