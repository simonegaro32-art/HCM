# W-APP-002 — record di M08 (ondata 1)

Record unico dell'ondata 1: W-HUB-031, W-APP-001, W-APP-002, W-APP-003, W-APP-012, W-SCH-003, W-OPS-005, W-OPS-006, W-HUB-023, W-OPS-013.
Piano: DoR §4 ([01_DoR_M08.md](../01_DoR_M08.md)); decisioni DEC-143…147. Server, migrazione 0059, hub e app in una sola PR.

## Che cosa cambia

L'operatore apre l'app e trova le sue visite, per giorno, settimana o mese. Quando la sede conferma una visita, compare da sola entro 30 secondi. Toccandola vede dove andare, come entrare, chi chiamare e con che cosa.

Dalla partenza del giro registra l'arrivo, l'inizio e la fine. Se la visita non si può fare, o si interrompe, sceglie il motivo e può scrivere una nota.

L'hub mostra che cosa è successo davvero, chi l'ha registrato e quando. Il quadro del giorno si rilegge ogni minuto e segnala le visite non eseguite e interrotte; elenco e scheda si rileggono quando si aprono.

Il motore sa quali visite sono cominciate: un'urgenza o uno scenario possono riscrivere il giro intorno, ma non le spostano.

L'orario concordato col paziente non cambia mai per una registrazione, e nessuna visita viene riprogrammata da sola.

## Evidenze

| Parte | Dove si prova |
|---|---|
| Regole | `backend/tests/test_esecuzione_regole.py` |
| API, permessi, aziende diverse, invii ripetuti e insieme | `backend/tests/test_agenda_api.py` |
| Database: eventi non modificabili, stato derivato, piano fermo | `backend/tests/test_migrazione_0059.py`, `test_isolamento_inventario.py` |
| Urgenze, scenari, ritardi, riesame e controlli con visite cominciate o chiuse; mezzanotte | `backend/tests/test_esecuzione_giro_api.py` |
| Hub | `frontend/test/unit/amministrativo.test.tsx` |
| App: regole, richieste e testi | `mobile/test/agenda.test.ts` |
| App vera su emulatore Android, contro il server vero | CI, job `android-build`: agenda, scheda, arrivo, inizio, fine |
| Quattro gruppi di test | `tests/harness/test_ripartisci_test_backend.py` |

La visita usata sull'emulatore è scritta da `scripts/ci/visita_sintetica.sql`. Lo stesso file è provato in `test_agenda_api.py`.

## Revisioni

Revisione DEC-26 (`domain-architect`): 1 rilievo bloccante, 1 alto, 5 medi, 7 bassi. Tutti corretti.
- Bloccante: dopo il primo arrivo registrato non si poteva più inserire un'urgenza nel giro, né sostituire chi si ammalava. Il database ora tiene ferma la visita cominciata, non il giro intorno.
- Alto: chi pianifica decideva «cominciata» solo dall'orologio; ora conta anche la registrazione.
- Medi: una visita chiusa si ricontrollava ancora con il riesame, i controlli e i ritardi, e accettava ritardi; l'app diceva «non è partita» quando non lo sapeva; il quadro contava due volte le visite in corso; le visite a cavallo della mezzanotte sparivano.
- Bassi: orologio del server che torna indietro, limiti dell'agenda con fusi diversi, letture sovrapposte e attesa senza fine nell'app, contatto visibile senza PER-021, una prova Android debole, frasi inesatte nei documenti.

Seconda revisione (`code-reviewer`): nessun rilievo grave, 8 fra medi, minori e note. Tutti corretti.
- Un'urgenza può entrare prima di una visita già chiusa, se non la sposta; alle 00:05 la visita delle 23:45 è ancora la prossima.
- «Controlla» non riusa un risultato che contava una visita poi chiusa; il quadro dice la data delle visite di altri giorni; l'hub non annuncia più il ritardo di una visita conclusa; il lettore di schermo dice «Visita aperta».
- Un ritardo ripetuto dopo la chiusura riceve la risposta di prima; la prova del ritorno indietro cerca anche il trigger nuovo.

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

## Correzioni dopo la prima CI (PR 161)

- Il vincolo differito della migrazione 0059 si chiama `visit_con_esecuzione_invariata`: il nome di prima conteneva una parola vietata da TV-CFG-006.
- `tests/benchmark_corpo.py`: l'impronta dei casi salta `Fermata.esecuzione` solo quando e vuota. I casi di M07 non sono cambiati: tutte le 20 impronte consegnate in `docs/m07/benchmark/corpo.json` coincidono e i file non sono stati toccati.
