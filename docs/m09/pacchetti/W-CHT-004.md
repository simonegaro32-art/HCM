# W-CHT-004 — record di M09 (ondata 2)

Record unico dell'ondata 2: W-CHT-004, W-CHT-005, W-CHT-006 e il riepilogo di W-CHT-007.
Piano: DoR §5 ([01_DoR_M09.md](../01_DoR_M09.md)); decisioni DEC-175…177. Server, migrazione 0066, hub e app in una sola PR.

## Che cosa cambia

Dall'app l'operatore può segnare come urgente un messaggio all'ufficio. Sotto al messaggio legge a che punto è: ancora sul telefono, in attesa, chi se ne occupa, com'è finita. Finché nessuno se ne occupa, l'app dice di telefonare se non si può aspettare.

Nell'hub un'urgenza che aspetta si vede da ogni pagina. Una persona la prende in carico, una sola alla volta, e per chiuderla scrive com'è finita. Può affidarla a chi è disponibile in quel momento.

Se chi l'ha in carico non è più disponibile, l'urgenza passa da sola a un amministrativo disponibile della stessa sede. Se non c'è nessuno torna in attesa e lo si segnala. In alto l'hub dice alla persona se risulta disponibile, e un pulsante le permette di cambiarlo.

Quando nessuna conversazione è aperta, la pagina «Messaggi» mostra il riepilogo. Nessuna visita cambia.

## Evidenze

| Parte | Dove si prova |
|---|---|
| Un solo responsabile, soluzione, passaggi, disponibilità, permessi, riepilogo | `backend/tests/test_messaggi_urgenti_api.py` |
| Database: isolamento, privilegi, passaggi ammessi, storia immutabile, ritorno indietro | `backend/tests/test_migrazione_0066.py`, `test_isolamento_inventario.py` |
| Hub | `frontend/test/unit/messaggiUrgenti.test.tsx`, `frontend/test/browser/hub.spec.ts` |
| App | `mobile/test/messaggi.test.ts`; sull'emulatore `scripts/ci/android_emulatore.sh` |

NOT_RUN: caratteri ingranditi 1,3 e 2,0 nell'app; verifica completa del contrasto; prova guidata con il titolare (L13, a fine fase).
CA-CHT-007-01 è provato solo per il riepilogo: i filtri dell'archivio sono nell'ondata 5.

## Revisioni

- `/code-review high`: 5 rilievi, tutti corretti. I più seri: prendere in carico un'urgenza mentre partiva il segnale dell'hub poteva dare errore; chi entrava dopo un altro nella stessa finestra ne ereditava i rifiuti e i dati.
- `domain-architect` (DEC-26): 5 rilievi. Corretti nel codice: una sessione non più valida contava ancora come presenza; il centro avvisi mostrava le urgenze a chi non può leggere i messaggi; chi si vedeva togliere un'urgenza non riceveva l'avviso. La storia che dice quando una persona non era disponibile è ora scritta come eccezione in DEC-177.
- `silent-failure-hunter`: 8 rilievi, tutti corretti. I più seri: con il server fermo l'hub diceva ancora «disponibile»; un «Non sono disponibile» non salvato non si notava.
- `pr-test-analyzer`: 8 lacune, 7 chiuse. Resta la prova delle finestre di 7 e 30 giorni, nei residui.
- Dati e sicurezza: la revisione indipendente è quella di `domain-architect`.

## Da confermare con la firma di G-M09

- DEC-177: l'ufficio vede quali colleghi sono disponibili adesso, senza orari né durate; la storia di un'urgenza però dice quando è passata di mano perché una persona non era più disponibile. Riguarda chi lavora: va mostrato al titolare prima dei dati reali.
- DEC-176: la riassegnazione automatica va solo agli amministrativi, mai alla Direzione.

## Residui

- ad app o hub chiusi non arriva nessuna notifica (TBD-23): un'urgenza si vede quando qualcuno apre l'hub;
- 3 minuti, 10 minuti, 7 e 30 giorni, 100 urgenze per elenco e 500 caratteri sono provvisori (TBD-18);
- le urgenze entrano nella conservazione e nell'esportazione dei dati personali in M10, come i messaggi;
- la scelta «urgente» di un testo non ancora inviato si ricorda finché l'app resta aperta;
- prove da aggiungere: finestre di 7 e 30 giorni del riepilogo e delle risolte.
