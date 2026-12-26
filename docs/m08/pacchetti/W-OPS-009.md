# W-OPS-009 — record di M08 (ondata 6)

Record unico dell'ondata 6: W-OPS-009, W-OPS-010, W-SEC-010, W-VEH-009, W-OPS-012, W-APP-004, W-OPS-011.
Piano: DoR §9 ([01_DoR_M08.md](../01_DoR_M08.md)); decisioni DEC-165…168. Server, migrazione 0064, hub e app in una sola PR.

## Che cosa cambia

L'hub ha la pagina «Mappa dei mezzi»: quali mezzi sono fuori, con chi, le tappe, l'ultima posizione e quando rientrano. La posizione è simulata, e la pagina lo dice sempre. Se il segnale è vecchio il mezzo si vede tratteggiato, con l'ora dell'ultimo dato, e nasce un avviso che si chiude quando il segnale torna.

Se un mezzo rientra tardi nasce un avviso. Se il ritardo tocca l'uscita dopo, l'avviso nasce anche sotto la soglia, è urgente, e il sistema cerca le alternative. Nessuna visita cambia da sola.

Un operatore che trova un indirizzo sbagliato propone quello giusto dall'app, anche senza rete, e Google Maps lo porta subito lì. L'ufficio lo trova in «Indirizzi da controllare» e decide. L'anagrafica cambia solo allora; le visite già concordate restano com'erano e si elencano.

L'app ha la mappa del giorno, che funziona senza rete, con strada e ritorno stimati. Vicino a un paziente chiede «siete arrivati?», ma non registra niente da sola.

## Evidenze

| Parte | Dove si prova |
|---|---|
| Posizione simulata, segnale vecchio, rientro in ritardo, mappa | `backend/tests/test_mezzi_in_giro_api.py` |
| Correzione degli indirizzi | `backend/tests/test_correzioni_domicilio_api.py` |
| Database: isolamento, privilegi, ritorno indietro | `backend/tests/test_migrazione_0064.py`, `test_isolamento_inventario.py` |
| Hub | `frontend/test/unit/mappa.test.tsx`, `frontend/test/browser/hub.spec.ts` |
| App | `mobile/test/mappa.test.ts`, `mobile/test/lavoro.test.ts`; nessuna posizione letta dal telefono: `mobile/test/nessuna-posizione.test.ts`; sull'emulatore `scripts/ci/android_emulatore.sh` |

NOT_RUN: caratteri ingranditi 1,3 e 2,0 nell'app; verifica completa del contrasto; prova guidata con il titolare (L13).

## Revisioni

- `domain-architect` (DEC-26): 14 rilievi, tutti corretti. I più seri: dopo l'approvazione l'app poteva portare al punto proposto invece che a quello deciso dall'ufficio; un giro mai chiuso non dava ritardo; con due giri aperti la mappa nascondeva il ritardo; l'avviso di segnale perso si chiudeva dopo 24 ore da solo; il punto di casa era visibile anche a chi non può vedere il paziente.
- `/code-review high`: 10 rilievi, tutti corretti. I più seri: nella scheda della visita mancavano punto e indirizzo segnalato; le tappe sulla mappa dell'ufficio non seguivano l'ordine del giro; un rientro di oggi poteva chiudere il giro di ieri.
- `silent-failure-hunter`: 12 rilievi, 11 corretti. I più seri: dopo l'approvazione la navigazione poteva usare un punto di prova; un punto segnalato per il vecchio indirizzo poteva finire sul nuovo; dopo un trasferimento la proposta restava aperta senza che nessuno la vedesse. Resta: se lo stesso operatore usa due telefoni, una correzione già superata risulta «ricevuta» fino alla lettura successiva dell'agenda.
- `pr-test-analyzer`: 6 prove mancanti e 3 prove deboli, tutte scritte o rifatte (permessi uno per uno, controllo dal programmatore vero, dati dell'indirizzo che restano, limite di 12 ore, due sedi).

## Residui

- la mappa è uno schema, senza strade: Google Maps come sfondo è a consumo e lo decide il titolare (TBD-10, TBD-13);
- il GPS vero dei mezzi e la posizione vera del telefono restano spenti: prima serve la verifica giuridica (SV-27);
- la posizione non corregge gli orari previsti: con dati simulati direbbe solo ciò che il programma sa già;
- per provare la mappa nella demo va acceso il servizio `programmatore` con `HCM_MEZZI_SIMULATI=1`: entra nella demo dell'ondata 7;
- il pulsante «rientro in sede» dell'app per i rientri non previsti (DEC-75) non c'è ancora: li registra l'ufficio;
- se un mezzo si ferma sulla strada del ritorno, a visite chiuse, il ritardo non si vede: serve una segnalazione della squadra o il GPS vero;
- un mezzo che non ha mai mandato un dato si vede sulla mappa come «nessun segnale», senza avviso;
- la posizione di un mezzo fermo coincide con la casa di un paziente: va scritto nella valutazione giuridica (SV-27);
- dopo una correzione l'indirizzo delle visite già concordate si cambia una visita alla volta;
- una perdita di segnale si prova solo spegnendo la simulazione;
- 24 ore, 12 ore, 150 metri, 30 secondi e il limite di 100 proposte sono provvisori;
- le proposte di indirizzo non entrano ancora nella conservazione e nell'esportazione dei dati personali: da chiudere in M10, prima dei dati reali.
