# W-OPS-001 — record di M08 (ondata 3)

Record unico dell'ondata 3: W-OPS-001, W-OPS-002, W-OPS-003, W-STA-013, W-SCH-001, W-SCH-002, W-HUB-019, W-HUB-020, W-OPS-005 (recupero).
Piano: DoR §6 ([01_DoR_M08.md](../01_DoR_M08.md)); decisioni DEC-153…156. Server, migrazione 0061, hub e app in una sola PR.

## Che cosa cambia

Quando l'operatore registra arrivo, inizio o fine, il sistema ricalcola da solo gli orari previsti delle visite dopo. L'orario concordato col paziente non cambia. Finire prima non anticipa nessuno.

Se un ritardo supera la tolleranza della sede, la visita diventa da verificare. Il sistema prepara le proposte per riorganizzare il giro: niente cambia finché una persona non ne conferma una.

Le visite non ancora cominciate di un giro già partito ora si possono modificare o annullare (risolve DEC-119 p.11). Un orario o un indirizzo nuovo vale solo se la squadra ci arriva partendo da adesso. Se una visita si annulla mentre la squadra è in strada, persone e mezzo restano occupati fino al rientro vero.

A visita cominciata l'ufficio può cambiare solo le note e la fine prevista. Ogni visita ha due testi: istruzioni per l'operatore, che si leggono sull'app anche senza rete, e nota interna, che all'operatore non arriva mai.

Una visita non eseguita si può recuperare nello stesso giorno con un pulsante. Nasce una richiesta in attesa: orario e conferma si scelgono come sempre.

## Evidenze

| Parte | Dove si prova |
|---|---|
| Regole degli orari previsti, rientro, giro già partito | `backend/tests/test_previsioni.py`, `test_giri.py` |
| Ricalcolo dalle registrazioni, ricerche di proposte, annullamenti e modifiche a giro partito, gara fra arrivo e annullamento | `backend/tests/test_giro_in_corso_api.py`, `test_annullamenti_api.py`, `test_modifiche_api.py` |
| Servizio dei tempi di viaggio fermo, sede senza coordinate | `backend/tests/test_stime_api.py` |
| Note e istruzioni | `backend/tests/test_note_visita_api.py` |
| Recupero in giornata | `backend/tests/test_recupero_visita_api.py` |
| Database: isolamento, vincoli, ritorno indietro | `backend/tests/test_migrazione_0061.py`, `test_isolamento_inventario.py` |
| Hub | `frontend/test/unit/giroInCorso.test.tsx`, `frontend/test/browser/hub.spec.ts` (sola tastiera) |
| App | `mobile/test/agenda.test.ts`, `lavoro.test.ts`; emulatore Android in CI: istruzioni lette senza rete dopo un riavvio |

## Revisioni

Revisione DEC-26 (`domain-architect`): nessun bloccante, 3 rilievi alti, 5 medi, 6 bassi. Corretti tutti tranne due, dichiarati nei residui (urgenza nel giro riscritto, ricerca persa se il lavoro cade), e uno non necessario oggi: nessun evento in tempo reale dopo il ricalcolo, perché l'hub rilegge a intervalli.
- Alti: un orario nuovo si accettava anche se per arrivarci la squadra doveva essere partita prima; una visita rimasta aperta per errore cancellava i ritardi di quelle dopo; persone e mezzo risultavano liberi prima del rientro vero.

Seconda revisione (`silent-failure-hunter`): 5 rilievi (2 alti, 2 medi, 1 basso), tutti corretti. Fra questi: con il servizio dei tempi di viaggio fermo il ricalcolo risultava fatto; senza coordinate della sede un annullamento poteva fallire; un annullamento che superava la tolleranza non faceva partire le proposte.

Terza revisione (`code-reviewer`): 3 rilievi, tutti corretti. Un difetto vero: «Modificata dalla sede» compariva su una visita non cambiata quando ne usciva un'altra dal giro.

Quarta revisione (`pr-test-analyzer`): 8 rilievi, tutti corretti. Le prove nuove hanno trovato un altro difetto: annullando una visita molto in ritardo, i tempi di strada di quelle ore non si leggevano e il rientro tornava quello di prima.

Quinta revisione (`/code-review high`): 7 rilievi, tutti corretti e provati. Annullare una visita col mezzo fermo e la squadra in strada falliva sempre; il ritardo di un giro riscritto si contava due volte; due annullamenti di fila liberavano la squadra ancora in viaggio; gli orari dopo un annullamento non contavano la deviazione già fatta; il ricalcolo in ritardo partiva per un solo giro; l'ufficio non poteva confermare un orario già calcolato; il telefono conservava orari previsti vecchi. Per questo il giro ricorda fin quando la squadra è fuori per le visite tolte (`route_block.out_until`) e da quando può essere alla prossima (`next_from`).

## Residui

- se uno scenario toglie la prima visita di un giro già riscritto in corsa, la deviazione ricordata da quel giro si perde;
- gli orari previsti si aggiornano a ogni registrazione o segnalazione: se nessuno registra niente, non avanzano da soli;
- finire prima non libera prima persone e mezzo: restano occupati fino al rientro previsto;
- un'urgenza non entra in un giro già partito da cui è stata tolta la prima visita: risponde che il giro non si può cambiare;
- il recupero non entra in un giro già partito: solo le urgenze possono;
- se il lavoro in background cade proprio fra il ricalcolo e la ricerca delle proposte, la ricerca non parte: il ritardo resta segnalato e l'ufficio può chiederla;
- dopo una modifica o un annullamento la ricerca delle proposte può partire con qualche minuto di attesa (la avvia il controllo periodico);
- HCM-08 prevede una rotta a parte per la stima residua della visita: la sostituisce la segnalazione del ritardo con la sola fine;
- terminare o modificare una ricorrenza lascia stare i giri già partiti e i recuperi in attesa;
- il testo delle note non entra ancora nella conservazione e nell'esportazione dei dati personali, come già la nota dell'operatore;
- nessun avviso all'operatore quando cambiano le istruzioni: compare «Modificata dalla sede»; gli avvisi sono nell'ondata 5.
