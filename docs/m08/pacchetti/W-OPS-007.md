# W-OPS-007 — record di M08 (ondata 2)

Record unico dell'ondata 2: W-OPS-007, W-ARC-009, W-APP-010, W-APP-005, W-APP-009.
Piano: DoR §5 ([01_DoR_M08.md](../01_DoR_M08.md)); decisioni DEC-148…152. Server, migrazione 0060, hub, app e prova su emulatore in una sola PR.

## Che cosa cambia

L'operatore lavora allo stesso modo con e senza rete. Agenda e schede dei prossimi 7 giorni sono sul telefono, cifrate. Arrivo, inizio, fine, motivi e checklist si salvano subito e partono da soli appena torna la rete, con l'ora in cui sono avvenuti.

Una riga in alto dice di quando sono i dati e quante registrazioni aspettano. Se è tutto a posto, non compare.

Se intanto la sede ha cambiato la visita, la registrazione non si perde e non cambia niente da sola. L'operatore legge perché non è stata accettata. L'ufficio la trova in Conflitti e nel quadro del giorno, e dice se è andata così.

Una visita cambiata dopo che era già arrivata sul telefono è segnata «Modificata dalla sede» finché non si apre.

## Evidenze

| Parte | Dove si prova |
|---|---|
| Invio, esiti, ordine, ripetizioni, titolo, revoca, permessi, aziende diverse, ufficio | `backend/tests/test_sincronizzazione_api.py` |
| Database: isolamento, controllo una volta sola, istanti, ritorno indietro | `backend/tests/test_migrazione_0060.py`, `test_isolamento_inventario.py` |
| App: copia, coda, proiezione, visibilità, cambio di sessione | `mobile/test/lavoro.test.ts`, `coda.test.ts`, `porta-offline.test.ts`, `revoca.test.ts`, `wipe.test.ts` |
| Hub | `frontend/test/unit/conflitti.test.tsx`, `amministrativo.test.tsx` |
| App vera su emulatore Android, contro il server vero | CI, job `android-build`: arrivo con la rete; poi server irraggiungibile, spunta, inizio, riavvio dell'app, fine; server di nuovo raggiungibile, tutto arrivato |

## Revisioni

REVISIONI

## Residui

- la schermata «Registrazioni» è solo l'elenco di ciò che resta sul telefono e «Provare adesso» è facoltativo: tutto parte da solo (REQ-APP-010);
- segnare valida una registrazione non cambia gli orari della visita: rettifica nell'ondata 4;
- il telefono sa che un permesso o una sede sono cambiati solo quando si ricollega;
- la checklist di un giorno nuovo richiede la rete almeno una volta quel giorno;
- a titolo scaduto, su una visita già aperta si ammettono per due ore tutte le azioni che servono a portarla a termine, non solo la chiusura;
- nessun avviso quando una visita viene modificata o una registrazione va controllata: ondata 5;
- dalla sezione dell'hub non si apre ancora la visita con un tocco;
- valori provvisori: finestra di 7 giorni, 5, 2 e 15 minuti di tolleranza, 50 registrazioni per invio.
