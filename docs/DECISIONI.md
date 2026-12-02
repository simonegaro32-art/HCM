# Registro delle decisioni post-baseline

Deroghe e precisazioni alla baseline 1.1 decise dal titolare dopo il 1 dicembre 2026.
La baseline (`docs/baseline-1.1/`) **non si modifica**: quando una decisione la cambia, si registra qui.
Una decisione entra in questo file nella stessa PR che la applica. Solo il titolare approva.

Stati: APPROVATA, APERTA (in attesa del titolare), SUPERATA (indicare da cosa).

| ID | Data | Decisione | Deroga a | Stato | Riferimento |
|---|---|---|---|---|---|
| DEC-01 | 2026-12-02 | Gli agenti lavorano nelle **sessioni cloud Claude Code**. Il Mac serve solo per supervisione, review e Android; nessuna VM locale (Colima) | HCM-12 ADR-DEV-01 (Local-first ibrido) per la sola collocazione degli agenti; HCM-10 §19; BOOT-02; HCM-16 HTBD-02 | APPROVATA | Scelta del titolare nel thread "Valuta le linee guida dell'harness" |
| DEC-02 | 2026-12-02 | Bootstrap **snellito in 6 passi** invece di 11 BOOT; verbali accorpati (`docs/boot/README.md`) | HCM-16 §16.17; consegna `03_PIANO_RIPRESA_BOOT.md` §2 | APPROVATA | Idem |
| DEC-03 | 2026-12-02 | Piano **GitHub Free** senza branch protection. Regola compensativa: nessuna PR si unisce con `ci-ok` rosso; merge solo del titolare | HCM-16 §16.14 (required checks protetti), HT-15, HTBD-05 | APPROVATA; accettazione del residuo HT-15 in H0: APERTA | `project/tools-register.yaml`; BOOT-10-11 |
| DEC-04 | 2026-12-02 | Il **benchmark A/B** (96–144 run) è sostituito prima di H0 da uno smoke test di 6 task; il benchmark si fa dopo M03 su codice reale | HCM-16 §16.16; HTBD-07 | APPROVATA | Piano snellito |
| DEC-05 | 2026-12-02 | Configurazione **graduale**: 2 subagent (`domain-architect`, `backend-data`), 3 skill (`hcm-plan`, `hcm-verify`, `hcm-handoff`), 3 hook (HK-01, HK-02, HK-04). `frontend-mobile` in M04, `optimization` in M06, `hcm-implement`/`hcm-benchmark`/`hcm-release-check` quando servono. Scheda PA leggera per i plugin LSP ufficiali, PA-01–10 completa per ciò che porta hook, MCP o rete | HCM-16 §§16.3, 16.4, 16.5, 16.7 | APPROVATA | `project/tools-register.yaml` |
| DEC-06 | 2026-12-01 | **Superpowers** scartato | Consegna `03_PIANO_RIPRESA_BOOT.md` §3 (esperimento isolato) | APPROVATA | `project/tools-register.yaml` |
| DEC-07 | 2026-12-02 | **Fonte unica = questo repository.** Stato in `HANDOFF.md`; issue GitHub da M01, una per pacchetto W. La cartella del progetto e la memoria contengono solo puntatori | HCM-16 (STATUS/BACKLOG/BLOCKERS separati) | APPROVATA | Thread "Organizzare documentazione e piano d'azione" |

## Decisioni aperte (prima della firma H0)

| ID | Domanda | Raccomandazione |
|---|---|---|
| DEC-08 | HT-15: accettare la mancanza di branch protection come residuo, oppure GitHub Pro (circa 4 USD/mese)? | Accettare; rivalutare con altri collaboratori o prima di M12 |
| DEC-09 | Condizioni del servizio AI: piano Claude, impostazione sull'uso del codice per l'addestramento, tetto di spesa mensile (HTBD-01) | Verificare l'impostazione privacy dell'account e fissare un tetto |
| DEC-10 | Ruoli umani (HTBD-09): il titolare è revisore, responsabile sicurezza e responsabile rilascio | Accettare e riportarlo nel verbale H0 |
| DEC-11 | HT-04: autorizzare la correzione di HK-02 (`.claude/hooks/pre_tool_use.py`, file protetto) perché i worktree degli agenti in `.claude/worktrees/<nome>/` siano scrivibili con lo stesso perimetro della radice? | Autorizzare (sessione con `HCM_ALLOW_GOVERNANCE_EDIT=1` impostata dal titolare), aggiungere un test in `tests/harness` e rieseguire HT-04 |
| DEC-12 | Rilievo 1: nei thread di progetto gli hook HK-01/HK-02 non sono attivi (la sessione parte fuori dal repo). Accettarlo come residuo, oppure caricarli dallo script di avvio dell'ambiente cloud (richiede anche di adattare HK-02 per trovare la radice del repo)? | Accettare per H0 come residuo (gate = CI e review, hook = feedback); pianificare il caricamento dall'ambiente prima di M02 |
| DEC-13 | Rilievo 2: lo strumento LSP di pyright-lsp non è disponibile nelle sessioni cloud. Revocare il plugin (HT-12) e usare `pyright` da riga di comando, oppure tenerlo ADMITTED non collaudato? | Revocare il plugin e valutare `pyright` come controllo in CI quando arriva il codice Python (M02) |
