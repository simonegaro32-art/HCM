# M01 / 1 — Piano di lavoro Git

Applica HCM-15 §6 (r.275) e HCM-16 §16.13 con le deroghe DEC-03, DEC-07, DEC-08, DEC-14.

## 1. Issue

- **Una issue per pacchetto W** (DEC-07), titolo `W-XXX-NNN — <titolo REQ>`. Nessuna importazione in blocco delle 213 righe.
- Un W grande si divide in issue figlie collegate alla principale; l'owner responsabile resta uno.
- Il corpo contiene la scheda W di HCM-15 §6 (REQ, CA, TV, TBD, prerequisiti, stati, stima).
- Etichette proposte: `M01`…`M12`, `W`, `bloccato`, `decisione-titolare`, `governance`. Si creano quando servono.
- Mai dati personali, segreti, indirizzi reali o dump in issue, PR o log (HCM-12 §8).

## 2. Branch e PR

| Regola | Dettaglio |
|---|---|
| Branch | Uno per lavoro, mai `main`. Nelle sessioni cloud il nome lo assegna l'ambiente (`claude/...`); i subagent usano worktree in `.claude/worktrees/` (DEC-11) |
| PR | Una per consegna verificabile, con il template `.github/pull_request_template.md` (HCM-16 §16.13.1) e il riferimento `Refs #<issue>` |
| CI | `ci-ok` verde obbligatorio; nessun merge con CI rossa (DEC-03/08) |
| Merge di routine | Agente principale con `python3 scripts/hcm_merge_pr.py <n>` (DEC-14) |
| Merge di governance | Il titolare (file protetti: `.github/`, `.claude/`, `AGENTS.md`, `CLAUDE.md`, `tests/rls/`, baseline, script di controllo, registro strumenti) |
| Release, tag, deploy, store | Solo il titolare, sempre |
| Push forzato, rebase di branch altrui | Vietati |

## 3. Flusso per ogni W (HCM-16 WF-01…07)

1. Issue aperta e `hcm-plan` con stato READY.
2. Lavoro su branch dedicato (o worktree se in parallelo).
3. `hcm-verify`: prove eseguite, non eseguite, fallite, separate.
4. PR con evidenze; CI verde; merge secondo la tabella sopra.
5. `hcm-handoff` aggiorna `HANDOFF.md`; si aggiorna il record di milestone (`docs/mXX/README.md`).
6. A fine milestone: report di gate con residui espliciti, firmato dal titolare.

## 4. Stati

Implementazione: NOT_STARTED, IN_PROGRESS, IN_REVIEW, IMPLEMENTED, BLOCKED, NOT_APPLICABLE. Verifica: NOT_RUN, PASS, FAIL, BLOCKED, NOT_APPLICABLE. Il merge non implica PASS (HCM-12 §8). Per ogni evidenza si conservano SHA, job CI, data ed esito.
