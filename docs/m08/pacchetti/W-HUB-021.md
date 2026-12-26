# W-HUB-021 — record di M08 (ondata 4)

Record unico dell'ondata 4: W-HUB-021, W-HUB-022, W-SCH-003 (correzione), W-OPS-008, W-COM-001, W-COM-002.
Piano: DoR §7 ([01_DoR_M08.md](../01_DoR_M08.md)); decisioni DEC-157…160. Server, migrazione 0062, hub e app in una sola PR.

## Che cosa cambia

L'ufficio può correggere arrivo, inizio e fine di una visita completata. Prima vede che cosa cambia, poi conferma con un motivo. L'orario concordato resta quello, e gli orari di prima restano nella visita.

Se la squadra ha chiuso una visita troppo presto, l'ufficio la riapre: torna in corso e la squadra la chiude di nuovo dall'app. La visita si conta una volta sola.

Se una visita passa a un'altra squadra mentre chi l'aveva può essere senza rete, la squadra nuova non può cominciare finché l'ufficio non dice di averlo avvisato. Se intanto chi l'aveva ha registrato qualcosa, prima si controlla quella registrazione. L'hub mostra chi chiamare, l'app dice di chiamare la sede.

Nella visita si vede se è arrivata sul telefono di ognuno. Se una modifica non è ancora arrivata, lo dice anche il calendario.

## Evidenze

| Parte | Dove si prova |
|---|---|
| Correzione e riapertura | `backend/tests/test_rettifiche_api.py` |
| Blocco, avvisi, consegna ai telefoni | `backend/tests/test_passaggi_api.py` |
| Database: isolamento, revisioni, blocco, ritorno indietro | `backend/tests/test_migrazione_0062.py`, `test_isolamento_inventario.py` |
| Hub | `frontend/test/unit/rettifiche.test.tsx`, `amministrativo.test.tsx`, `conflitti.test.tsx`, `frontend/test/browser/hub.spec.ts` (sola tastiera) |
| App | `mobile/test/agenda.test.ts`, `lavoro.test.ts` |

## Revisioni

DA_COMPILARE

## Residui

- se la visita l'ha fatta davvero l'operatore di prima e la sua registrazione è giudicata valida, la visita resta ferma: oggi non c'è un modo per registrarla come eseguita da lui, l'ufficio può solo annullarla, anche passata l'ora;
- la conferma del telefono arriva alla lettura successiva dell'agenda, di solito dopo 30 secondi, e solo con l'app aperta;
- il blocco guarda i permessi di lavoro senza rete della sede della visita: un telefono con una versione vecchia dell'app non conferma mai, quindi serve la telefonata;
- nessun avviso all'operatore: lo si chiama; gli avvisi sono nell'ondata 5;
- gli indicatori non esistono ancora (M10): la correzione mostra solo durata e puntualità della visita;
- una visita interrotta o non eseguita non si corregge né si riapre;
- elenchi dei motivi, 12 ore e 5 minuti sono valori provvisori;
- la nota di correzioni e riaperture non entra ancora nella conservazione e nell'esportazione dei dati personali, come le altre note.
