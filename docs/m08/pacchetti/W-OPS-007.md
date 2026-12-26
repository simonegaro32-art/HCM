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

Revisione DEC-26 (`domain-architect`): nessun bloccante, 2 rilievi alti, 6 medi, 6 bassi. Tutti corretti.
- Alti: ciò che restava sul telefono a una cancellazione da remoto non partiva mai e impediva di uscire; dopo «Ho capito» una registrazione respinta risultava fatta.
- Medi: lavoro applicato dopo che l'ufficio aveva chiuso l'accesso; spunta ripetuta in parallelo data per non valida; due colleghi con orari poco diversi generavano casi da controllare; lavoro di un operatore poi disattivato perso; «Provare adesso» che non provava; sede nuova senza titolo.
- Bassi: visita chiusa con una registrazione giudicata non valida, «La sede lo vede» detto troppo presto, conferma persa se cambia la sessione, note rimaste dopo un accesso negato, orologio fermo col telefono in riposo, nota leggibile con il solo permesso di decidere.

Seconda revisione (`/code-review`, livello alto): 7 rilievi, tutti nell'app e tutti corretti. Visita dei giorni passati che spariva dallo schermo; registrazione ferma fino a 30 secondi durante una rilettura; rete muta che bloccava tutti gli invii (ora ogni chiamata ha un limite di 20 secondi); ora del telefono corretta indietro o in avanti; checklist senza messaggio d'errore; checklist legata al permesso dell'agenda.

Terza revisione (`silent-failure-hunter`): 7 rilievi (1 alto, 3 medi, 3 bassi), tutti corretti. Fra questi: una registrazione illeggibile nella coda fermava le altre; un errore inatteso su un comando faceva fallire tutto l'invio; un avvio non riuscito non si ritentava; un'ora di oltre un anno fa ora è rifiutata.

Quarta revisione (`pr-test-analyzer`): 8 rilievi, tutti corretti. Un difetto vero: una spunta già arrivata e rimandata da un telefono cancellato risultava respinta invece che doppia. Gli altri sono prove rafforzate: isolamento fra sedi, giudizio dell'ufficio e visita aperta, ora del server diversa da quella del telefono, cancellazione vera delle copie, scelta ricevuta dal server dell'hub, downgrade della 0060 con un solo tipo di dato, uscita sull'emulatore.

`/security-review` non eseguita come passo a sé (NOT_RUN): sicurezza e isolamento sono stati guardati nella revisione DEC-26 e nella terza.

## Residui

- la schermata «Registrazioni» è solo l'elenco di ciò che resta sul telefono e «Provare adesso» è facoltativo: tutto parte da solo (REQ-APP-010);
- segnare valida una registrazione non cambia gli orari della visita: rettifica nell'ondata 4;
- il telefono sa che un permesso o una sede sono cambiati solo quando si ricollega;
- la checklist di un giorno nuovo richiede la rete almeno una volta quel giorno;
- a titolo scaduto, su una visita già aperta si ammettono per due ore tutte le azioni che servono a portarla a termine, non solo la chiusura;
- nessun avviso quando una visita viene modificata o una registrazione va controllata: ondata 5;
- dalla sezione dell'hub non si apre ancora la visita con un tocco;
- un telefono revocato ma non cancellato resta revocato (DEC-46): le sue registrazioni partono solo se l'ufficio chiede anche la cancellazione e l'operatore rientra. Intanto non può uscire dall'account e l'app gli dice di chiamare la sede;
- valori provvisori: finestra di 7 giorni, 5, 2 e 15 minuti di tolleranza, 50 registrazioni per invio.
