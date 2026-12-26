# W-APP-002 — record di M08 (ondata 1)

Record unico dell'ondata 1: W-HUB-031, W-APP-001, W-APP-002, W-APP-003, W-APP-012, W-SCH-003, W-OPS-005, W-OPS-006, W-HUB-023, W-OPS-013.
Piano: DoR §4 ([01_DoR_M08.md](../01_DoR_M08.md)); decisioni DEC-143…147. Server, migrazione 0059, hub e app in una sola PR.

## Che cosa cambia

L'operatore apre l'app e trova le sue visite, per giorno, settimana o mese. Quando la sede conferma una visita, compare da sola entro 30 secondi. Toccandola vede dove andare, come entrare, chi chiamare e con che cosa.

Dalla partenza del giro registra l'arrivo, l'inizio e la fine. Se la visita non si può fare, o si interrompe, sceglie il motivo e può scrivere una nota.

L'hub mostra subito che cosa è successo davvero, chi l'ha registrato e quando. Il quadro del giorno segnala le visite non eseguite e interrotte.

L'orario concordato col paziente non cambia mai per una registrazione, e nessuna visita viene riprogrammata da sola.

## Evidenze

| Parte | Dove si prova |
|---|---|
| Regole | `backend/tests/test_esecuzione_regole.py` |
| API, permessi, aziende diverse, invii ripetuti e insieme | `backend/tests/test_agenda_api.py` |
| Database: eventi non modificabili, stato derivato, piano fermo | `backend/tests/test_migrazione_0059.py`, `test_isolamento_inventario.py` |
| Hub | `frontend/test/unit/amministrativo.test.tsx` |
| App: regole, richieste e testi | `mobile/test/agenda.test.ts` |
| App vera su emulatore Android, contro il server vero | CI, job `android-build`: agenda, scheda, arrivo, inizio, fine |
| Quattro gruppi di test | `tests/harness/test_ripartisci_test_backend.py` |

La visita usata sull'emulatore è scritta da `scripts/ci/visita_sintetica.sql`. Lo stesso file è provato in `test_agenda_api.py`.

## Revisioni

@@REVISIONI@@

## Residui

- senza rete l'agenda mostra solo gli ultimi dati già letti e non si può registrare: ondata 2, con l'ora presa dal telefono e l'identificativo del dispositivo;
- ciò che si registra non ricalcola ancora gli orari delle visite dopo; un ritardo si segnala dall'hub come in M07: ondata 3;
- le visite dopo di un giro già partito non si modificano né si annullano: ondata 3 (DEC-119 p.11);
- la proposta di recupero in giornata di una visita non eseguita: ondata 3;
- il conflitto già aperto di una visita poi conclusa resta nell'elenco dei conflitti: ondata 3;
- gli errori di registrazione si correggono con la rettifica e la riapertura: ondata 4. La rettifica dello storico esistente non cambia lo stato di esecuzione;
- nessuna notifica: l'hub mostra le visite non eseguite nel quadro, ma non avvisa chi sta guardando un'altra pagina: ondata 5;
- mappa, stima del tragitto e posizione: ondata 6. Chat: M09. Nel menu dell'app compaiono quando esistono;
- la scheda non mostra un codice della visita e l'elenco delle visite dell'hub non ha un filtro per stato di esecuzione;
- valori provvisori: 12 ore per aprire una visita dopo il rientro previsto, nota di 300 caratteri, agenda da 31 giorni fa a 90 giorni avanti, elenchi dei motivi.
