# Registro delle decisioni post-baseline

Deroghe e precisazioni alla baseline 1.1 decise dal titolare dopo il 1 dicembre 2026.
La baseline (`docs/baseline-1.1/`) **non si modifica**: quando una decisione la cambia, si registra qui.
Una decisione entra in questo file nella stessa PR che la applica. Solo il titolare approva.

Stati: APPROVATA, APERTA (in attesa del titolare), SUPERATA (indicare da cosa).

| ID | Data | Decisione | Deroga a | Stato | Riferimento |
|---|---|---|---|---|---|
| DEC-01 | 2026-12-02 | Gli agenti lavorano nelle **sessioni cloud Claude Code**. Il Mac serve solo per supervisione, review e Android; nessuna VM locale (Colima) | HCM-12 ADR-DEV-01 (Local-first ibrido) per la sola collocazione degli agenti; HCM-10 §19; BOOT-02; HCM-16 HTBD-02 | APPROVATA | Scelta del titolare nel thread "Valuta le linee guida dell'harness" |
| DEC-02 | 2026-12-02 | Bootstrap **snellito in 6 passi** invece di 11 BOOT; verbali accorpati (`docs/boot/README.md`) | HCM-16 §16.17; consegna `03_PIANO_RIPRESA_BOOT.md` §2 | APPROVATA | Idem |
| DEC-03 | 2026-12-02 | Piano **GitHub Free** senza branch protection. Regola compensativa: nessuna PR si unisce con `ci-ok` rosso; merge solo del titolare (modificata da DEC-14) | HCM-16 §16.14 (required checks protetti), HT-15, HTBD-05 | APPROVATA; accettazione del residuo HT-15 in H0: APERTA | `project/tools-register.yaml`; BOOT-10-11 |
| DEC-04 | 2026-12-02 | Il **benchmark A/B** (96–144 run) è sostituito prima di H0 da uno smoke test di 6 task; il benchmark si fa dopo M03 su codice reale | HCM-16 §16.16; HTBD-07 | APPROVATA | Piano snellito |
| DEC-05 | 2026-12-02 | Configurazione **graduale**: 2 subagent (`domain-architect`, `backend-data`), 3 skill (`hcm-plan`, `hcm-verify`, `hcm-handoff`), 3 hook (HK-01, HK-02, HK-04). `frontend-mobile` in M04, `optimization` in M06, `hcm-implement`/`hcm-benchmark`/`hcm-release-check` quando servono. Scheda PA leggera per i plugin LSP ufficiali, PA-01–10 completa per ciò che porta hook, MCP o rete | HCM-16 §§16.3, 16.4, 16.5, 16.7 | APPROVATA | `project/tools-register.yaml` |
| DEC-06 | 2026-12-01 | **Superpowers** scartato | Consegna `03_PIANO_RIPRESA_BOOT.md` §3 (esperimento isolato) | APPROVATA | `project/tools-register.yaml` |
| DEC-07 | 2026-12-02 | **Fonte unica = questo repository.** Stato in `HANDOFF.md`; issue GitHub da M01, una per pacchetto W. La cartella del progetto e la memoria contengono solo puntatori | HCM-16 (STATUS/BACKLOG/BLOCKERS separati) | APPROVATA | Thread "Organizzare documentazione e piano d'azione" |
| DEC-11 | 2026-12-02 | HK-02 applica il perimetro **relativo al worktree** per `.claude/worktrees/<nome>/`: il subagent scrive nel proprio worktree, i file di governance del worktree restano protetti. Il pre-commit nei worktree usa il gitleaks verificato della cartella principale | Nessuna (correzione di HK-02, HCM-16 §16.7.1) | APPROVATA | Risposta "si" del titolare in chat; BOOT-10-11 fase B/C |
| DEC-12 | 2026-12-02 | Nei thread di progetto gli hook HK-01/HK-02 non si caricano (la sessione parte fuori dal repo): accettato come **residuo per H0**. Gli hook restano un aiuto; il controllo vero sono CI e review. Caricarli dall'ambiente cloud è da rivalutare prima di M02 | HCM-16 §16.7 (hook attivi in ogni sessione) | APPROVATA | Idem |
| DEC-13 | 2026-12-02 | Plugin **pyright-lsp revocato**: nelle sessioni cloud non espone lo strumento LSP né diagnostiche. `pyright` da riga di comando in CI da valutare in M02 | DEC-05 (scheda leggera per i plugin LSP) | APPROVATA | Idem; `project/tools-register.yaml` |
| DEC-08 | 2026-12-02 | Si resta su **GitHub Free**: la mancanza di branch protection (HT-15) è un residuo accettato. Vale la regola di DEC-03 (merge solo con `ci-ok` verde, solo il titolare). Da rivalutare con altri collaboratori o prima di M12 | HCM-16 §16.14, HT-15 | APPROVATA | Scheda di decisione del titolare in chat |
| DEC-09 | 2026-12-02 | Servizio AI: impostazione dell'account sull'uso delle conversazioni per l'addestramento **spenta**; spesa limitata all'**abbonamento mensile Claude, nessun credito extra** (lavoro a consumo da evitare o chiedere prima) | HCM-16 HTBD-01 | APPROVATA | Risposte del titolare in chat ("spento"; "rimanere nell'abbonamento mensile, non usare crediti extra") |
| DEC-10 | 2026-12-02 | Ruoli umani: il **titolare** è revisore, responsabile sicurezza e responsabile rilascio. Gli agenti non ricoprono questi ruoli (il merge di routine è delegato con i limiti di DEC-14) | HCM-16 HTBD-09 | APPROVATA | Risposta del titolare in chat |
| DEC-14 | 2026-12-02 | **Merge delegato all'agente principale**, pubblicazione finale esclusa. L'agente unisce solo con `scripts/hcm_merge_pr.py`, che verifica: PR aperta verso `main`, senza conflitti, `ci-ok` verde sullo SHA di testa, nessun file di governance (quelli protetti da HK-02). Le PR di governance le unisce il titolare. Release, tag, deployment e pubblicazione negli store restano del titolare e sono bloccati da HK-02 | Modifica DEC-03 e DEC-10 (merge solo del titolare); HCM-16 §16.14 | APPROVATA | Messaggio del titolare in chat: "ti do il permesso di unire i merge ma non di fare la pubblicazione finale" |

## Decisioni aperte (prima della firma H0)

Nessuna. Resta solo la firma H0 del titolare.
