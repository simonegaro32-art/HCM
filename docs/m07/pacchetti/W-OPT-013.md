# W-OPT-013 — record di M07 (ondata 2)

Record unico dell'ondata 2: W-OPT-013 e W-OPT-016.
Piano: DoR §5 ([01_DoR_M07.md](../01_DoR_M07.md)); decisioni DEC-122…124. Server, migrazione e testi dell'hub in una sola PR.

## Che cosa cambia

Prima i minuti di strada venivano calcolati sul momento dalla matrice finta. Ora arrivano da un servizio esterno sostituibile: ogni stima vale per una tratta, un verso e un'ora di partenza, si salva e si riusa per un tempo limitato. Il fornitore è ancora quello finto: nessuna chiamata a Google, nessun costo.

Se il servizio non risponde, il sistema non inventa minuti: non propone e non conferma visite nuove, lascia intatte quelle confermate e lo dice nell'hub. Annullare una visita resta sempre possibile.

## Evidenze

| W | Dove si prova |
|---|---|
| W-OPT-013 | `backend/tests/test_viaggi.py` (contratto dell'adattatore, ore, versi), `test_giri_oracolo.py` e `test_slot_oracolo.py` (regola della partenza riscritta in modo indipendente), `test_stime_api.py` (riuso, scadenza, due aziende) |
| W-OPT-016 | `backend/tests/test_stime_api.py` (ricerca, conferma, modifica, annullamento e riesame a servizio fermo, poi ripresa) |

Migrazione: `backend/tests/test_migrazione_0054.py`. Hub: `frontend/test/unit/pianificazione.test.tsx`.

## Revisioni

Revisione DEC-26 (`domain-architect`): nessun rilievo bloccante, 5 medi e 5 bassi.
- Corretti con una prova: la migrazione non lega più i minuti vecchi alla sede attuale quando il giro è dubbio; la modifica dentro un giro con una sola tratta mancante risponde 409 e non 500; la ricerca non dice «nessun orario» se non conosce la strada di un giro; la verifica di un conflitto chiede le stime; una regola di riuso nuova non usa le stime vecchie; attesa massima di 20 s per lavoro.
- Corretto senza una prova dedicata: la sede resta ferma (`FOR SHARE`) mentre si scrive un giro.
- Precisato in DEC-122: il margine della sede non entra nella scelta dell'ora di partenza.
- Aggiunte le prove mancanti: risposta a metà, nessun lock tenuto durante la richiesta esterna.

@@REV2@@

## Residui

- fornitore vero, costi, termini di riuso delle stime e privacy: decisione del titolare (TBD-25). Prima della produzione serve un'impostazione esplicita del fornitore; oggi le colonne della fonte ammettono solo `matrice_finta`;
- navigazione e mappa nell'app (CA-OPT-013-01, seconda parte): W-APP-004;
- validità, limiti e tentativi sono provvisori (DEC-123);
- se si annulla una visita mentre il servizio è fermo, le altre visite del giro diventano da verificare e vanno sistemate con una modifica manuale;
- la prima ricerca di una zona nuova rilegge i dati 2 o 3 volte, una per ogni gruppo di stime mancanti: da misurare con il benchmark dell'ondata 7.
