# W-ARC-019 — record di M11 (ondata 3)

Più processi del server, carico oltre il limite, guasti sotto carico, ore di lavoro continuo. Piano: DoR §6 ([01_DoR_M11.md](../01_DoR_M11.md)); decisioni DEC-217 e DEC-218. Una sola PR, nessuna migrazione, nessuna libreria nuova, nessun cambio al contratto API.

## Che cosa cambia per chi usa il programma

Il server usa tre processi invece di uno: chi cerca gli orari non rallenta più gli altri, e la conferma di una visita con 30 persone al lavoro torna sotto mezzo secondo. Se il server cade proprio mentre si conferma una visita, l'hub dice che non sa se la conferma è arrivata e fa ripetere l'invio, senza creare visite doppie; prima poteva scrivere «non è stato eseguito» anche quando la visita c'era. Misure: [benchmark/](../benchmark/README.md).

## I tre punti ereditati dall'ondata 2

| Punto | Causa | Correzione |
|---|---|---|
| Un processo solo regge 30 persone | la ricerca degli orari occupa il processo | tre processi, dopo aver provato avvisi, permessi, misure e limite delle statistiche |
| Conferma oltre 0,5 s con 30 persone | circa 160 letture per conferma, in fila dietro ai calcoli; non due conferme che si aspettano | parametri della sede letti insieme e più processi: 0,45 s il caso peggiore |
| Una connessione persa a 120 | il server chiudeva le connessioni ferme da 5 secondi, proprio mentre venivano riusate | 75 secondi; nessuna persa fino a 480 persone |

## Evidenze

| Parte | Dove si prova |
|---|---|
| ARCH-VAL-001 (**parziale**): più processi | `backend/tests/test_piu_processi.py`, `test_hub_cliente_fermo.py` |
| FT-08: il database cade a metà conferma | `backend/tests/test_database_cade.py`, `frontend/test/unit/pianificazione.test.tsx` |
| LD-03, LD-04, LD-07, LD-09, ARCH-VAL-002, ARCH-VAL-020 | `backend/tests/benchmark_limite.py`, risultati in `benchmark/*.json` |
| LD-05, LD-06, LD-08 (**parziali**) | come sopra: 104 minuti di lavoro continuo, calcoli finti, una macchina sola |
| Tre processi e misure esposte nei container | `scripts/ci/compose_smoke.sh` |

## Difetti trovati e corretti

- Con più processi, chi perdeva un permesso o una sede, veniva sospeso, limitato o anonimizzato, o cambiava password restava collegato agli avvisi sugli altri processi fino a 60 secondi. Gli avvisi portano solo codici, e ogni altra richiesta era già rifiutata.
- Un telefono che non legge poteva fermare gli avvisi di tutti quelli collegati allo stesso processo: ora si stacca dopo 5 secondi e si ricollega.
- Molti accessi insieme potevano esaurire la memoria del server, e un controllo della password che non partiva valeva come password sbagliata.
- A database spento le letture rispondevano con un errore generico.
- Un container dell'API fermato e riacceso non ripartiva: la cartella delle misure non era più scrivibile. L'ha trovato la CI, nella prova di ripristino del database.
- L'allarme «servizio delle strade fermo» sarebbe rimasto acceso dopo la morte di un processo.

La prova sull'emulatore «senza rete» toglieva solo la strada verso il server: con le connessioni tenute aperte più a lungo l'app restava collegata davvero. Ora chiude anche quelle, come quando la rete cade.

## Revisioni

- `domain-architect` (DEC-26): dieci rilievi, tutti corretti o scritti in DEC-217; sei voci della mappa erano troppo ottimiste, ora quattro sono parziali (LD-05 dopo la misura) e le altre hanno la prova che mancava.
- `/code-review high`: cinque rilievi, tutti corretti.
- `silent-failure-hunter`: quattro rilievi, tutti corretti. Il più serio: dopo un invio dall'esito incerto si potevano cambiare i campi e rischiare due conferme diverse; ora i campi restano fermi e si rimanda lo stesso invio, oppure si chiude e la pagina rilegge.
- `pr-test-analyzer`: sei prove mancanti o deboli, tutte aggiunte.
- `/security-review`: un rilievo medio, corretto: limitare o anonimizzare una persona chiudeva gli avvisi solo sul processo che rispondeva. Ora su tutti, con la prova.
- Dopo queste correzioni la sicurezza non è stata ripassata da capo: le righe cambiate usano la stessa funzione della sospensione.

Eseguiti in locale: prove delle parti toccate, harness, RLS, ruff, mypy, integrità della baseline. NOT_RUN in locale: suite completa del server, container, app ed emulatore: li esegue la CI.

## Residui

| Residuo | Chi |
|---|---|
| La ricerca degli orari si calcola ancora dentro il server; oltre circa 60 persone su questa macchina le attese crescono e nessuno viene respinto | M12, con la macchina vera (TBD-17, TBD-25, TBD-26) |
| La memoria del server cresce circa 1 MB al minuto dopo un'ora e mezza: non sembrano dati trattenuti, ma va provata una giornata intera | M12 |
| Report, lettura dei file e import veri insieme alle urgenze; macchine separate | M12 |
| Venti accessi alla volta per azienda e indirizzo di rete: un ufficio più grande che entra nello stesso istante riceve «riprovare» | M12, con l'uso vero |
| Gli allarmi non arrivano ancora a nessuno | M12 |
