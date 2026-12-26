# W-STA-004 — record di M07 (ondata 6)

Record unico dell'ondata 6: W-STA-004, W-STA-010, W-VEH-005, W-OPT-014, W-HUB-034, più la parte rimasta di W-HUB-005 (UA-04) e di W-TER-002.
Piano: DoR §9 ([01_DoR_M07.md](../01_DoR_M07.md)); decisioni DEC-136…140. Server, migrazione 0058 e hub in una sola PR.

## Che cosa cambia

Quando una persona manca o un mezzo si guasta, lo si registra e il sistema elenca subito le visite colpite. Per rimetterle in piedi propone fino a tre scenari da confrontare. Uno scenario si conferma tutto insieme, oppure non cambia nulla.

Se una visita comincia o finisce tardi, il sistema dice quali visite dopo ne risentono. Il giorno prima e la mattina ricontrolla da solo il programma e prepara le proposte.

Se per un'urgenza non c'è posto, prova anche a spostare le visite di un altro giro.

Nessuna visita confermata cambia senza la conferma di una persona.

## Evidenze

| W | Dove si prova |
|---|---|
| W-STA-004, W-STA-010, W-HUB-005, W-TER-002 | `backend/tests/test_scenari.py` (regole), `test_scenari_api.py`, `test_migrazione_0058.py` |
| W-VEH-005 | `backend/tests/test_veicoli_api.py`, `test_scenari_api.py` |
| W-OPT-014 | `backend/tests/test_ritardi_giro_api.py` |
| W-HUB-034 | `backend/tests/test_controlli_api.py` |
| Hub | `frontend/test/unit/scenari.test.tsx`, `veicoli.test.tsx`, `urgenze.test.tsx`; `frontend/test/browser/hub.spec.ts` (scenari a confronto solo con la tastiera) |

Prove già esistenti adeguate: il tick ora accoda anche i controlli, quindi `test_riesame_api.py` conta i soli riesami dove serve e aggiorna un totale; gli elenchi di motivi e privilegi delle migrazioni 0033 e 0056 tengono conto della 0058.

## Revisioni

Revisione DEC-26 (`domain-architect`): 1 rilievo bloccante, 4 alti, 3 medi e 3 bassi. Corretti con una prova dove si può provare.
- Bloccante: un ritardo annunciato prima dell'inizio dava uno scenario identico al piano, e confermarlo cancellava l'allarme. Ora conta l'orario vero di tutto il giro, anche per chi è già per strada, e le visite non risolte restano segnalate.
- Alti: il ritardo di un altro giro non contava; un guasto dopo il rientro previsto non fermava la squadra; una visita non ancora cominciata per il ritardo non si poteva spostare; un controllo fallito cinque volte andava perso.
- Medi: guasto e conferma potevano bloccarsi a vicenda (ora prendono persone e mezzi nello stesso ordine; non riprodotto con una prova); una visita che si prolunga sembrava finita; la stessa assenza si registrava due volte.
- Bassi: precisato che la sostituzione riguarda un giro; aggiunte le prove dei permessi e fra aziende diverse; rese più forti le prove deboli.

Seconda revisione (`code-reviewer`): 7 rilievi, tutti corretti; i primi tre con prove in `test_scenari.py`.
- Un controllo appena aggiunto scartava anche scenari buoni; una visita dopo quella tolta tornava in orario anche se la squadra non poteva arrivarci; una squadra in viaggio fra due visite risultava in sede.
- Hub: una visita già cominciata era fra quelle da sistemare; dopo una conferma senza risposta la pagina non rileggeva; «Cerca di nuovo» spariva dopo un errore. Corretti anche due commenti non veri.

## Residui

- il riesame automatico non usa la riorganizzazione per le urgenze;
- se si annulla o si modifica una visita di un giro in ritardo, gli orari previsti delle altre restano quelli di prima fino a una nuova segnalazione;
- modificando a mano una visita, il sistema non impedisce di lasciarla alla stessa squadra in ritardo;
- chi lavora in due sedi: il ritardo conta solo nella sede del giro;
- una nuova segnalazione ricalcola gli orari delle visite successive, anche quelli segnalati a parte per loro;
- il conflitto di una visita già conclusa resta aperto, tranne quando si conferma uno scenario del suo giro;
- una visita con un ritardo già approvato non si sposta con gli scenari: si usa la modifica assistita;
- i ritardi li inserisce chi lavora nell'hub: le segnalazioni e gli avvisi agli operatori sono di M08;
- uno scenario usa la durata concordata, non quella più lunga segnalata;
- valori provvisori: 20 visite per ricerca, 12 giri liberabili, 4 ore di vicinanza, 12 ore di scarto;
- tempi di viaggio finti (DEC-88, TBD-25).
