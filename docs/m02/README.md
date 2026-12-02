# M02 — Fondazioni: record di milestone

Record datato (HCM-15 §9). Stato del lavoro corrente: [`HANDOFF.md`](../../HANDOFF.md). DoR e ordine dei 15 pacchetti: [`docs/m01/05_DoR_M02.md`](../m01/05_DoR_M02.md).

| Campo | Valore |
|---|---|
| Milestone | M02 — Fondazioni (HCM-15 §10) |
| Prerequisiti | G-M01 firmato il 2026-12-02; DEC-15…19 approvate |
| Avvio | 2026-12-02, ondata 1 (W-ARC-014, W-ARC-002) |
| Ambiente | Solo locale e CI, nessun provider (DEC-17) |
| Revisione baseline | 1.1, integrità OK sul commit `8d3ee5d` |

## Pacchetti

| Ondata | W | Issue | Stato implementazione | Stato verifica |
|---|---|---|---|---|
| 1 | W-ARC-014 Continuous Delivery | [#15](https://github.com/simonegaro32-art/hcm/issues/15) | IMPLEMENTED (PR #16, unita dal titolare) | PASS per la parte CI; residui sotto |
| 1 | W-ARC-002 Stack backend | — | NOT_STARTED | NOT_RUN |
| 2–6 | Altri 13 W | — | NOT_STARTED | NOT_RUN |

## Rivalutazione hook nei thread (DEC-12), 2026-12-02

Prova nel thread "Sviluppare M02 Fondazioni": un comando contenente `gh release` (bloccato da HK-02) è stato eseguito senza blocco e `CLAUDE_PROJECT_DIR` era vuota. La sessione del thread parte da `/home/user`, fuori dal repository, quindi `.claude/settings.json` non viene caricato: HK-01 e HK-02 **non sono attivi** nei thread.

Esito: il residuo DEC-12 resta. I controlli effettivi restano la CI (`ci-ok`), `scripts/hcm_merge_pr.py` (rifiuta le PR con file di governance) e la review del titolare. Rimedio possibile, da decidere dal titolare perché cambia la configurazione dell'ambiente cloud: uno script di setup dell'ambiente che avvii le sessioni nella cartella del repository o copi gli hook nelle impostazioni utente.

## W-ARC-014 — piano (hcm-plan)

```yaml
stato: READY
work_key: W-ARC-014
requisiti: [REQ-ARC-014]
accettazione: [CA-ARC-014-01]
riferimenti:
  - HCM-02 r.1397 (REQ-ARC-014)
  - HCM-05 r.408, r.410 (ARCH-VAL-023, ARCH-VAL-025); §16 ARC-DES-031
  - HCM-10 r.140-161 (INF-019, INF-020 gate G1-G7), r.165-167 (INF-021, INF-022)
  - docs/m01/06_Piano_CI_dati_sintetici.md §2-3
perimetro_scrittura: [.github/workflows/, VERSION, project/dependencies.toml, scripts/check_dependency_registry.py,
  .claude/hooks/pre_tool_use.py, scripts/hcm_merge_pr.py, tests/harness/, docs/m02/, HANDOFF.md]
prove_previste:
  - TV-ARC-014 parte CI: release con test fallito bloccata (release-gate rosso)
  - TV-ARC-014 parte CI: prova a vuoto con controlli verdi, evidenza release-evidence.json
  - tests/harness (registro dipendenze, perimetro HK-02, merge)
tbd_bloccanti: []
rischi:
  - minuti di Actions (GitHub Free): job backend non applicabile finché manca backend/
  - approvazione umana senza ambienti protetti (non disponibili su repo privato Free)
piano:
  - ci.yml riusabile dalla release; job backend-checks (Ruff, mypy, Pytest, contratto OpenAPI) pronto per W-ARC-002
  - job dependency-registry e registro project/dependencies.toml (DEC-16), audit dei lockfile backend
  - release.yml: SemVer = VERSION, CI completa, release-gate, evidenza; nessuna pubblicazione
  - registro, script e VERSION diventano file di governance (HK-02 e merge)
  - dopo il merge del titolare: prove a vuoto verde e rossa, evidenze qui
```

### Scelte e motivi

- **Approvazione umana (G6).** Su repository privato con GitHub Free gli ambienti protetti con revisori obbligatori non sono disponibili. L'approvazione è il tag `vX.Y.Z`, che solo il titolare crea (DEC-14, HK-02); il workflow non pubblica né distribuisce nulla. Ambiente protetto vero: residuo.
- **Registro dipendenze protetto.** `project/dependencies.toml` e il suo controllo sono file di governance: una PR che aggiunge o cambia una libreria la unisce il titolare, e così l'approvazione di DEC-16 è imposta dalla CI e non solo dalla regola.
- **Tipi: mypy** invece di pyright da riga di comando (DEC-13): è un pacchetto Python puro, non scarica Node.js durante la CI. Entra nel registro con W-ARC-002.
- **Contratto del job backend** (lo rispetta W-ARC-002): `backend/pyproject.toml`, `backend/requirements-dev.lock` con hash (comprende il backend di build), pacchetto `hcm_backend` con `python -m hcm_backend.openapi --check openapi.json`, test in `backend/` con `python -m pytest`.

### Residui attesi (registrati, non PASS)

| Parte di CA-ARC-014-01 | Motivo | Quando |
|---|---|---|
| Staging e approvazione su ambiente protetto | Nessun provider (DEC-17), nessun ambiente protetto su Free | Scelta provider (TBD-25), prima di M11 |
| Migrazione e rollback con app precedente | Alembic arriva con W-ARC-017; app Android con W-ARC-004 | Ondate 2 e 6; prova completa su staging |

### Evidenze TV-ARC-014 (parte CI), 2026-12-02

Prove a vuoto con `workflow_dispatch`, versione `0.1.0`, nessun tag e nessuna pubblicazione.

| Prova | Revisione | Run | Esito atteso | Esito |
|---|---|---|---|---|
| Release con tutti i controlli verdi | `c61b0e8` (main dopo PR #16) | [46857694285](https://github.com/simonegaro32-art/hcm/actions/runs/46857694285) | `release-gate` verde, evidenza `release-evidence.json` (`published: false`) | PASS: 9 job verdi, artefatto `release-evidence` |
| Release con test fallito voluto | `67108e2` (`tests/harness/test_prova_release_rossa.py`, poi rimosso) | [46857718946](https://github.com/simonegaro32-art/hcm/actions/runs/46857718946) | `harness-tests` rosso → `ci-ok` rosso → `release-gate` rosso, release bloccata | PASS: release bloccata |

Verifica di W-ARC-014: **PASS** per gate G1–G3 e blocco della release in CI; **residui** per staging, approvazione su ambiente protetto e migrazione/rollback (tabella sopra). Il job `backend-checks` è verde come "non applicabile": la prova reale arriva con W-ARC-002.
