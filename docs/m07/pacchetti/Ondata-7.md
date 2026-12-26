# M07, ondata 7 — Benchmark, demo e report di gate

Nessun pacchetto W nuovo: è la prova finale di W-ARC-018 e W-OPT-015 e la chiusura della milestone. Piano: [DoR §10](../01_DoR_M07.md). Decisioni: DEC-141, DEC-142. Risultati: [benchmark/](../benchmark/README.md). Gate: [report](../G-M07_Report_Gate.md), in attesa di firma.

## Che cosa c'è

- `backend/tests/benchmark_corpo.py`: casi sintetici da un seme, dalla visita sola alla settimana da 90 visite.
- `backend/tests/benchmark_controllo.py`: controllo delle regole dure, scritto senza usare il validatore.
- `backend/tests/benchmark_motore.py`: misure, confronto fra metodi, confronto con l'ottimo enumerato, tabelle.
- `backend/tests/benchmark_api.py`: tempi attraverso l'API e PostgreSQL.
- `backend/tests/test_benchmark.py`: 33 prove brevi in CI. I benchmark lunghi non girano in CI.
- Demo: una serie nuova (Fontana) per vedere «Chi ci va»; tre prove nel browser contro il server vero (UA-04, urgenza, serie); [guida L13 di M07](../L13_Guida_Prova_M07.md).

Nel motore cambia solo un commento: nessuna migrazione, nessuna rotta, nessun testo dell'hub.

## Residui delle ondate precedenti, chiusi con le misure

- W-OPT-004, limiti da calibrare: fatto, restano gli stessi (DEC-142).
- W-OPT-013, prima ricerca di una zona nuova che rilegge i dati 2 o 3 volte: al massimo 2 chiamate e 77 tratte, p95 0,40 s contro 0,22 s quando le strade sono già note. Accettabile.

## Verifiche e revisioni

Due revisioni indipendenti, una dopo l'altra, sola lettura. Nessuna ha trovato difetti nel motore o nel prodotto; tutti i rilievi riguardavano il benchmark e i documenti, e dopo le correzioni **le misure sono state rifatte da capo**.

`domain-architect` (DEC-26), 3 rilievi alti, 6 medi e 6 bassi. Corretti:
- un motore che non risponde mai avrebbe dato «0 violazioni»: ora una classe senza proposte fa fallire la misura;
- il controllo non guardava persone sospese o di un'altra sede, impegni, fermi programmati e durate, e i casi non li contenevano: aggiunti a tutti e due, con prove;
- il confronto fra limiti non comprendeva assenze e guasti: aggiunti;
- affermazioni più forti dei dati in DEC-142 e nel report: ridotte; la guida prometteva per Fontana una riga che si vede solo con Sartori;
- impronte per classe nei file dei risultati, e una prova in CI che le confronta coi casi di oggi.

Dichiarato, non corretto: per assenze e guasti, quale parte di un giro resta lo decide il prodotto (`scenari.dopo`); il controllo ne rifà i conti.

`code-reviewer`, 4 rilievi importanti sul controllo e sulle misure, corretti con una prova negativa dove possibile:
- uno scenario che dimenticava un giro intero senza dirlo passava il controllo;
- un'urgenza affidata a una squadra già andata via passava il controllo (non il validatore);
- `modifiche_locali` guardava solo il codice del prodotto e non quello del benchmark;
- `senza_tempo` poteva dare un falso FAIL su una macchina lenta.

Altre verifiche: `ruff`, `mypy`, prove dell'harness, integrità della baseline; demo ricostruita da zero e 10 prove nel browser contro il server vero. La suite completa la esegue la CI.
Non eseguiti come revisioni a sé: security-review, silent-failure-hunter, pr-test-analyzer, type-design-analyzer (nel prodotto cambia solo un commento).

## Residui

- una macchina sola, dati e strade inventati, una richiesta per volta: carico, concorrenza e durata sono NOT_RUN (M11);
- i tempi non sono controllati in CI: un rallentamento si vede solo ripetendo il benchmark a mano;
- giornate da 30 visite nuove in su: 5 secondi non bastano (DEC-142); oggi nessuna funzione le chiede;
- «otto visite insieme» attraverso il server arriva a 5,7 s;
- costi e tolleranza (TBD-07) non si calibrano finché i tempi di viaggio sono finti.
- in uno scenario una visita può restare da sistemare con il motivo «tempo finito» anche quando altro tempo non basterebbe: il motore non ha dimostrato che sia impossibile, e non lo dice.
