@AGENTS.md

# Workflow Claude Code

- Inizia ogni task con la skill `hcm-plan`; implementa solo dopo un piano senza blocchi.
- Prima di dichiarare un task completo usa `hcm-verify`; a fine sessione o prima di interrompere usa `hcm-handoff`.
- Subagent disponibili: `domain-architect` (sola lettura: requisiti, impatto e revisione indipendente dei diff su sicurezza e dati, DEC-26), `backend-data` (implementazione backend/DB in worktree), `frontend-mobile` (hub web e app Expo in worktree, DEC-26) e `optimization` (motore, solver e benchmark in worktree, DEC-97). Invocali solo se pertinenti, uno alla volta, con perimetro e risultato verificabile. Niente Agent Teams, niente deleghe a cascata.
- Gli hook di progetto (`.claude/settings.json`) mostrano il contesto all'avvio e bloccano scritture fuori perimetro: se un hook blocca, non cercare scorciatoie; spiega il blocco nel report.
- Strumenti ammessi: `project/tools-register.yaml`. Nessun server MCP. Nessun plugin installato (pyright-lsp revocato, DEC-13). Componenti esterni copiati nel repo: skill `graphify` (DEC-37), skill Expo `expo-upgrade` ed `expo-data-fetching` e 5 revisori di sola lettura da pr-review-toolkit (`code-reviewer`, `silent-failure-hunter`, `pr-test-analyzer`, `type-design-analyzer`, `comment-analyzer`), DEC-39. Skill di consultazione `ui-ux-pro-max` (DEC-61): prevale `hcm-design`, regole in `.claude/skills/ui-ux-pro-max/LEGGIMI-HCM.md`. Per lavori su `mobile/` consulta le skill Expo (non attivare EAS né account Expo); i revisori si usano da `hcm-verify`.
- Per GitHub usa `gh` per leggere stato, aprire PR e leggere la CI. Merge solo con `scripts/hcm_merge_pr.py` (DEC-14, DEC-20: anche PR di governance, sempre con CI verde); mai release, tag o pubblicazione.

## graphify (DEC-37)

Grafo della conoscenza del repository in `graphify-out/` (non versionato, `.gitignore`). Skill: `.claude/skills/graphify/SKILL.md`, comando `/graphify`.

- Versione fissata: `uv tool install graphifyy==0.9.127` (pacchetto con due "y"). Se `graphify` manca, gli hook non fanno nulla: installalo con quel comando, mai con `--upgrade` né senza versione.
- Se `graphify-out/graph.json` manca o è vecchio, rigeneralo con `graphify update .` (solo AST, locale, nessuna rete né spesa).
- Con il grafo presente usalo prima di grep o letture di file per le domande sul codice, e scrivi questa regola nel prompt dei subagent che esplorano codice: `graphify def NOME`, `graphify callers NOME` / `graphify callees NOME` (`--depth 3` per i chiamanti dei chiamanti), `graphify chain DA A`, `graphify importers FILE`, `graphify tests NOME`, `graphify outline FILE`; `graphify query "<domanda>"` per come una funzione attraversa più file; `graphify path "<A>" "<B>"` per le relazioni, `graphify explain "<concetto>"` per un concetto, `graphify section "<titolo>"` per una sezione Markdown. Leggi i file solo nelle righe indicate.
- `graphify-out/GRAPH_REPORT.md` solo per una revisione ampia dell'architettura.
- Dopo aver modificato codice: `graphify update .`.
- Il grafo è un aiuto alla navigazione, non una prova: non sostituisce `scripts/hcm_find_id.py`, test, CI né la lettura delle fonti per REQ, CA e baseline.
- Vietati (DEC-09, DEC-21, DEC-37): chiavi `GEMINI_API_KEY`/`GOOGLE_API_KEY` o altri backend LLM a consumo (`graphify label`, `cluster-only` con backend, `--backend`), il server `graphify-mcp`, Graphify Cloud, `graphify add`/`clone` di URL esterni, `graphify hook install` (hook Git) e l'opzione `--strict`.
