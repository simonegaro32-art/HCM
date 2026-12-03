@AGENTS.md

# Workflow Claude Code

- Inizia ogni task con la skill `hcm-plan`; implementa solo dopo un piano senza blocchi.
- Prima di dichiarare un task completo usa `hcm-verify`; a fine sessione o prima di interrompere usa `hcm-handoff`.
- Subagent disponibili: `domain-architect` (sola lettura: requisiti, impatto e revisione indipendente dei diff su sicurezza e dati, DEC-26), `backend-data` (implementazione backend/DB in worktree) e `frontend-mobile` (hub web e app Expo in worktree, DEC-26). Invocali solo se pertinenti, uno alla volta, con perimetro e risultato verificabile. Niente Agent Teams, niente deleghe a cascata.
- Gli hook di progetto (`.claude/settings.json`) mostrano il contesto all'avvio e bloccano scritture fuori perimetro: se un hook blocca, non cercare scorciatoie; spiega il blocco nel report.
- Strumenti ammessi: `project/tools-register.yaml`. Nessun server MCP. Nessun plugin (pyright-lsp revocato, DEC-13).
- Per GitHub usa `gh` per leggere stato, aprire PR e leggere la CI. Merge solo con `scripts/hcm_merge_pr.py` (DEC-14, DEC-20: anche PR di governance, sempre con CI verde); mai release, tag o pubblicazione.
