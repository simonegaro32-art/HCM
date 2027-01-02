# W-ARC-019 e W-SEC-015 — record di M11 (ondata 1)

Record unico dell'ondata 1: che cosa è provato, che cosa manca e chi lo chiude; cancelli della CI. Piano: DoR §4 ([01_DoR_M11.md](../01_DoR_M11.md)); decisioni DEC-212 e DEC-213. Una sola PR, nessuna migrazione, nessuna modifica al programma.

## Che cosa cambia

[Mappa_prove.md](../Mappa_prove.md) collega i 213 requisiti e 110 scenari (UA, SY, FT, ST, LD, MT, ARCH-VAL) alle loro prove automatiche. Nasce da `mappa_prove.toml` e la CI la controlla a ogni PR.

| | Completa | Parziale | Assente |
|---|---|---|---|
| Requisiti | 196 | 15 | 2 |
| Scenari | 75 | 27 | 8 |

I due requisiti senza prove sono di M12: fornitori e regioni (REQ-SEC-016), aggiornamento dell'app (REQ-ARC-015). Gli otto scenari assenti sono carico, ripristino con telefoni senza rete e aggiornamento obbligatorio.

**Come si aggiorna**: chi rinomina, toglie o aggiunge una prova cambia `mappa_prove.toml` e lancia `python3 scripts/check_mappa_prove.py --scrivi`.

## Evidenze

| Parte | Dove si prova |
|---|---|
| CA-ARC-019-01 (parziale), CA-ARC-020-01 (parziale): nessuna voce manca o avanza, ogni prova esiste ed è attiva, ogni lacuna ha chi la chiude | `tests/harness/test_mappa_prove.py`, con undici casi inventati di prove spente o inesistenti e i loro contrari |
| CA-SEC-015-01 (parziale): ogni job decide l'unione; un solo controllo rosso, annullato o saltato la ferma; il rilascio passa da tutta la CI | `tests/harness/test_cancelli_ci.py` |
| CA-OPT-008-01: il primo orario possibile sale al quarto d'ora solo se ci sta | `backend/tests/test_slot.py` |
| CA-HUB-012-01: lo storico dice durata di prima, durata nuova e motivo | `backend/tests/test_modifiche_api.py` |
| CA-APP-001-01, CA-APP-006-01, CA-APP-012-01: cinque sezioni, nessuna statistica a chi lavora | `mobile/test/sezioni.test.ts` |
| SY-01: se il telefono non riesce a salvare, la registrazione non sembra fatta | `mobile/test/lavoro.test.ts` |

Nessuna delle prove nuove ha trovato un difetto del programma.

NOT_RUN: suite completa del server, hub, emulatore e container in locale: li esegue la CI.

## Revisioni

- `domain-architect`, revisione del significato dei collegamenti chiesta da HCM-15 §M11: tutte le voci confrontate con il loro criterio, per una gran parte letto anche il corpo delle prove. Cinque coperture troppo alte, 25 collegamenti deboli, cinque lacune descritte male, cinque residui non assegnati: tutti corretti. Per il 429 del fornitore di strade la lacuna è dichiarata e non provata.
- `/code-review medium`: 8 rilievi, tutti corretti. Il controllo accettava prove spente in alcuni modi e testi presenti solo nei commenti degli script; una lacuna con due responsabili ne nascondeva uno.
- Sicurezza letta dall'autore: lo script legge solo file del repository, senza rete né segreti. `/security-review`, `silent-failure-hunter`, `pr-test-analyzer` e gli altri revisori non eseguiti: nessun codice del programma cambia.

## Limiti del controllo

- Dice che una prova esiste ed è attiva, non che dimostri il criterio: quello lo ha guardato la revisione, e va rifatto quando una voce cambia.
- Una prova che si salta da sola a certe condizioni (senza database, dopo una certa ora) vale come attiva.
- Gli scenari GX, SV, INT e SC-03 non hanno una voce: ondate 5 e 7.

## Residui

Sono le righe «Che cosa manca» della mappa, divise per ondata nella DoR §2. Aspettano il titolare: notifica ad app chiusa (TBD-23), durate di conservazione (TBD-11, TBD-13), controllo di sicurezza di un esterno, telefono vero, fornitori e staging (TBD-25, M12).
