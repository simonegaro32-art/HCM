# W-ARC-019 — record di M11 (ondata 2)

Dati sintetici in più misure, tempi misurati, ricerca dei messaggi, limiti delle statistiche, costi e durate ai limiti. Piano: DoR §5 ([01_DoR_M11.md](../01_DoR_M11.md)); decisioni DEC-214, DEC-215 e DEC-216. Una sola PR, migrazione 0074 (soli indici), nessuna libreria nuova, nessuna schermata cambiata.

## Che cosa cambia per chi usa il programma

Con un anno di dati le pagine restano veloci: la ricerca nei messaggi passa da circa 3 secondi a meno di due decimi, la conferma di una visita da 0,75 a 0,25 secondi, le statistiche di un mese da 6-13 a poco più di 1. Con pochi dati non si nota differenza. Tabelle e limiti delle misure: [benchmark/](../benchmark/README.md).

## Evidenze

| Parte | Dove si prova |
|---|---|
| TST-004…006: dati ripetibili, senza riferimenti persi, con visite che il programma giudica fattibili | `backend/tests/test_misure_sintetiche.py` |
| LD-01, una richiesta alla volta | `backend/tests/benchmark_carico.py singole`, risultati in `benchmark/singole_grande.json` |
| LD-02, da 10 a 120 persone insieme | `benchmark_carico.py insieme`, `benchmark/insieme_grande*.json` |
| ARCH-VAL-001 (**parziale**): pagine mentre due persone calcolano orari senza sosta | `benchmark/calcoli_grande*.json` |
| Le letture non tornano a scorrere lo storico | `test_misure_sintetiche.py`: righe guardate dal database, in CI |
| MT-22: durate da un secondo a un giorno, viaggi di un giorno, margini ai massimi, valori fuori dominio | `backend/tests/test_motore_estremi.py` |
| Migrazione 0074 avanti e indietro | `backend/tests/test_migrazione_0074.py` |

I tempi si misurano a mano: in CI cambierebbero con la macchina. La CI conta le righe guardate; la ricerca dei messaggi e i costi delle statistiche non hanno questa prova, perché con pochi dati il difetto non si vede.

## Difetti trovati e corretti

- Sei letture e la conferma di una visita rallentavano con lo storico (DEC-215).
- Una distanza assurda dal servizio delle strade avrebbe fatto fallire il salvataggio della stima.

## Revisioni

- `domain-architect` (DEC-26) su letture, accessi e migrazione: nessun difetto; due rilievi sulle prove MT-22, corretti (durata oltre un giorno rifiutata dall'API, costi passati dal solver). L'uguaglianza delle risposte, che aveva solo dedotto dal codice, è stata poi confrontata su 76 letture con il programma di prima.
- `/code-review high`: un rilievo, i numeri dei dati scritti nei documenti erano di una versione precedente del generatore: corretti. Le misure erano già fatte sui dati di oggi, riga per riga.
- `pr-test-analyzer`: nessun vuoto importante; due facoltativi non aggiunti (un turno a cavallo della mezzanotte, che il programma non ammette, e la velocità della ricerca, che si misura a mano).
- `/security-review`: fatta dall'autore senza altri agenti, nessun rilievo. Cambiano solo query con parametri legati; le parole cercate diventano lettere e cifre prima di entrare nella ricerca. `silent-failure-hunter` non eseguito: nessuna gestione di errori cambia.

Eseguiti in locale: 227 prove del server sulle parti toccate, 203 su dati, motore, migrazione e struttura, prove RLS e harness, ruff, mypy, integrità della baseline. NOT_RUN in locale: suite completa del server, hub, app, emulatore e container: li esegue la CI.

## Firma dei gate

Il 2027-01-02 il titolare ha firmato G-M06, G-M07, G-M08, G-M09 e G-M10, tutti PASS con residui: parole e limiti nei cinque report. Provando la demo ha trovato diverse cose da sistemare, non ancora elencate, che vuole vedere a sviluppo finito: le prove guidate L13 non risultano superate.

## Residui

| Residuo | Chi |
|---|---|
| Un processo solo regge circa 30 persone insieme sulla macchina di prova; più processi sono misurati ma non accesi | ondata 3 |
| La conferma di una visita supera 0,5 s al p95 con 30 persone insieme: causa da cercare | ondata 3 |
| Una lettura su 1.170 ha perso la connessione con 120 persone e tre processi | ondata 3 |
| Tempi sulla macchina vera, con la rete e i fornitori | M12 (TBD-17, TBD-25, TBD-26) |
