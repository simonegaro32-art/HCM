# Verbale del gate H0: autorizzazione a iniziare il codice applicativo

Stato: **FIRMATO**. Gate H0: **PASS** (2026-12-02).
Preparato il 2026-12-02 da una sessione cloud Claude Code, su richiesta del titolare. Il verbale riassume; le prove sono nei documenti citati.

## Cosa autorizza la firma
Con la firma il titolare dichiara che l'harness è pronto e autorizza l'inizio del lavoro applicativo dalla milestone **M01**,
un pacchetto W alla volta, con le regole di `AGENTS.md`. La firma **non** autorizza rilasci o pubblicazioni (DEC-14).

## Riepilogo della checklist H0 (HCM-16 §16.18.2)
| # | Voce | Esito | Prova |
|---|---|---|---|
| 1 | Baseline corretta e identificabile | PASS | 19/19 hash in `docs/baseline-1.1/SHA256SUMS.txt`; job CI `baseline-integrity` |
| 2 | Confini degli ambienti | PASS con residuo accettato | HT-09/HT-10 in BOOT-10-11. Residuo: nei thread di progetto gli hook non si caricano (DEC-12) |
| 3 | Condizioni del servizio AI, licenze e costi | PASS | DEC-09: addestramento spento, solo abbonamento mensile senza crediti extra |
| 4 | AGENTS/CLAUDE, agenti, skill, hook, script | PASS con residuo accettato | Smoke test S1–S5, fase B; HK-02 corretto (DEC-11); pyright-lsp revocato (DEC-13) |
| 5 | Worktree e recupero sessione | PASS | HT-04 (PR #5), HT-17 |
| 6 | Git privato e CI | PASS con residuo accettato | PR #1 verde, PR #2 rossa come atteso. Nessuna branch protection con il piano Free (DEC-08) |
| 7 | Tracciabilità e DoR/DoD con prova a secco | PASS | S2, R5, PR #2 |
| 8 | Benchmark | NOT_APPLICABLE prima di H0 | Sostituito dallo smoke test, benchmark dopo M03 (DEC-04) |
| 9 | Test dell'harness (HT) applicabili | PASS con voci NOT_RUN | Tabella HT in BOOT-10-11. NOT_RUN: HT-13 (istruzioni ingannevoli), HT-21 (task ASS/SUP), da eseguire entro M01 |
| 10 | Responsabilità umane e autorizzazione | PASS | Ruoli al titolare (DEC-10); firma qui sotto |

## Residui accettati dal titolare
- **DEC-08 / HT-15:** GitHub non impedisce tecnicamente un merge con CI rossa. Compensazione: script di merge con controlli e regola `ci-ok` verde (DEC-14).
- **DEC-12:** nei thread di progetto gli hook HK-01/HK-02 non sono attivi. Il controllo vero sono CI e review; da rivalutare prima di M02.
- **HT-13 e HT-21 NOT_RUN:** non bloccano l'avvio di M01, ma vanno eseguiti entro la sua chiusura.

## Regole in vigore dopo H0
- Un pacchetto W alla volta, con piano (`hcm-plan`) e verifica (`hcm-verify`); stato in `HANDOFF.md`.
- Merge: l'agente principale solo con `scripts/hcm_merge_pr.py`; PR di governance e pubblicazione finale del titolare (DEC-14).
- Nessun dato reale, nessuna credenziale; spesa entro l'abbonamento mensile (DEC-09).

## Firma del titolare
- Titolare: simone (GitHub `simonegaro32-art`)
- Data: 2026-12-02, 10:31 (Roma)
- Dichiarazione: "Sì, firmo H0", scelta dal titolare nella scheda di decisione "Firmi il gate H0 e autorizzi l'inizio di M01?" nel thread del progetto HCM
- Conferma: il merge di questa PR da parte del titolare
