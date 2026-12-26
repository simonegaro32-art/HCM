# M07, ondata 7 — Benchmark, demo e report di gate

Nessun pacchetto W nuovo: è la prova finale di W-ARC-018 e W-OPT-015 e la chiusura della milestone. Piano: [DoR §10](../01_DoR_M07.md). Decisioni: DEC-141, DEC-142. Risultati: [benchmark/](../benchmark/README.md). Gate: [report](../G-M07_Report_Gate.md), in attesa di firma.

## Che cosa c'è

- `backend/tests/benchmark_corpo.py`: casi sintetici da un seme, dalla visita sola alla settimana da 90 visite.
- `backend/tests/benchmark_controllo.py`: controllo delle regole dure, scritto senza usare il validatore.
- `backend/tests/benchmark_motore.py`: misure, confronto fra metodi, confronto con l'ottimo enumerato, tabelle.
- `backend/tests/benchmark_api.py`: tempi attraverso l'API e PostgreSQL.
- `backend/tests/test_benchmark.py`: 25 prove brevi in CI. I benchmark lunghi non girano in CI.
- Demo: una serie nuova (Fontana) per vedere «Chi ci va»; tre prove nel browser contro il server vero (UA-04, urgenza, serie); [guida L13 di M07](../L13_Guida_Prova_M07.md).

Nel motore cambia solo un commento: nessuna migrazione, nessuna rotta, nessun testo dell'hub.

## Residui delle ondate precedenti, chiusi con le misure

- W-OPT-004, limiti da calibrare: fatto, restano gli stessi (DEC-142).
- W-OPT-013, prima ricerca di una zona nuova che rilegge i dati 2 o 3 volte: al massimo 2 chiamate e 77 tratte, p95 0,37 s contro 0,17 s quando le strade sono già note. Accettabile.

## Verifiche e revisioni

@REV@

## Residui

- una macchina sola, dati e strade inventati, una richiesta per volta: carico, concorrenza e durata sono NOT_RUN (M11);
- i tempi non sono controllati in CI: un rallentamento si vede solo ripetendo il benchmark a mano;
- giornate da 30 visite nuove in su: 5 secondi non bastano (DEC-142); oggi nessuna funzione le chiede;
- «otto visite insieme» attraverso il server arriva a 5,7 s;
- costi e tolleranza (TBD-07) non si calibrano finché i tempi di viaggio sono finti.
