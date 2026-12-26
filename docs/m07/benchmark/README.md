# Benchmark del motore (M07, ondata 7)

Dati sintetici, viaggi finti, nessun dato reale. Regole: DEC-141. Limiti: DEC-127 e DEC-142.

| File | Che cosa misura | Semi | Commit |
|---|---|---|---|
| `corpo.json` | Il motore com'è, su tutte le classi, 3 ripetizioni, un processo alla volta | 101-110 | `5b9b258` |
| `strategie.json` | Metodi e limiti a confronto, 3 processi insieme: conta la qualità, i tempi sono indicativi | 1-5 | `037dea6` |
| `oracolo.json` | Casi piccoli contro l'elenco di tutte le soluzioni | 1000-1199 | `5b9b258` |
| `api.json` | Le stesse operazioni attraverso l'API e PostgreSQL | 7 | `5b9b258` |

Ogni file porta macchina, versioni, parametri, impronta dei casi e ogni singola misura. Macchina: Intel(R) Xeon(R) Processor @ 2.60GHz, 4 processori, 16 GB di memoria, Python 3.12.3, OR-Tools 9.15.6755, un thread per il solver. p95 = valore osservato sotto cui sta il 95 % delle misure.

## Come si ripete

Da `backend/`, con `PYTHONPATH=src`:

```
python -m tests.benchmark_motore corpo --semi validazione --ripetizioni 3 --uscita corpo.json
python -m tests.benchmark_motore strategie --semi calibrazione --processi 3 --uscita strategie.json
python -m tests.benchmark_motore oracolo --uscita oracolo.json
python -m tests.benchmark_motore tabelle corpo.json strategie.json oracolo.json
HCM_PG_ADMIN_DSN=... HCM_BENCHMARK_USCITA=api.json python -m pytest -q -s tests/benchmark_api.py
```

Stesso seme, stesso caso. I tempi cambiano da una macchina all'altra e, dove il tempo finisce prima della dimostrazione, può cambiare di poco anche il piano.

## Il motore com'è, su casi mai usati per scegliere i limiti

| Classe | Casi | Misure | Esiti | Metodo | Servite | Urgenti | Proposte per caso | p50 s | p95 s | max s | CPU s | RAM MB | Tratte | Violazioni |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| slot_piccola | 10 | 30 | FEASIBLE 30 | enumerazione | 10/10 | 0/0 | 28,80 | 0,05 | 0,06 | 0,06 | 0,05 | 177 | 60 | 0 |
| slot_media | 10 | 30 | FEASIBLE 30 | enumerazione | 10/10 | 0/0 | 36,30 | 0,08 | 0,12 | 0,12 | 0,09 | 178 | 121 | 0 |
| slot_grande | 10 | 30 | FEASIBLE 30 | enumerazione | 10/10 | 0/0 | 37,40 | 0,19 | 0,26 | 0,28 | 0,19 | 178 | 264 | 0 |
| giornata_4 | 10 | 30 | OPTIMAL 30 | cp_sat | 40/40 | 2/2 | 1,00 | 0,26 | 2,08 | 2,10 | 0,72 | 189 | 40 | 0 |
| giornata_8 | 10 | 30 | FEASIBLE 18, TIME_LIMIT_FEASIBLE 6, OPTIMAL 6 | ricerca_locale, cp_sat | 79/80 | 9/9 | 1,00 | 2,82 | 4,55 | 4,55 | 3,17 | 234 | 159 | 0 |
| giornata_15 | 10 | 30 | FEASIBLE 21, TIME_LIMIT_FEASIBLE 9 | ricerca_locale | 150/150 | 10/10 | 1,00 | 3,49 | 4,54 | 4,54 | 3,52 | 178 | 579 | 0 |
| giornata_30 | 10 | 30 | TIME_LIMIT_FEASIBLE 30 | ricerca_locale | 300/300 | 32/32 | 1,00 | 4,54 | 4,58 | 4,58 | 4,54 | 178 | 2130 | 0 |
| giornata_60 | 10 | 30 | TIME_LIMIT_FEASIBLE 30 | costruzione, ricerca_locale | 572/600 | 57/57 | 1,00 | 4,63 | 4,74 | 4,76 | 4,65 | 178 | 8258 | 0 |
| settimana_90 | 10 | 30 | TIME_LIMIT_FEASIBLE 30 | ricerca_locale | 895/900 | 51/51 | 1,00 | 4,56 | 4,58 | 4,58 | 4,56 | 178 | 3462 | 0 |
| serie_30 | 10 | 30 | OPTIMAL 30 | enumerazione | 130/130 | 0/0 | 1,00 | 0,07 | 0,08 | 0,08 | 0,07 | 178 | 75 | 0 |
| serie_62 | 10 | 30 | OPTIMAL 30 | enumerazione | 260/260 | 0/0 | 1,00 | 0,21 | 0,31 | 0,32 | 0,23 | 178 | 156 | 0 |
| serie_180 | 10 | 30 | OPTIMAL 30 | enumerazione | 770/770 | 0/0 | 1,00 | 0,74 | 0,83 | 0,83 | 0,76 | 180 | 431 | 0 |
| urgenza_media | 10 | 30 | FEASIBLE 30 | enumerazione | 10/10 | 10/10 | 10,40 | 0,04 | 0,04 | 0,04 | 0,04 | 180 | 62 | 0 |
| urgenza_grande | 10 | 30 | FEASIBLE 30 | enumerazione | 10/10 | 10/10 | 11,80 | 0,12 | 0,14 | 0,14 | 0,13 | 180 | 136 | 0 |
| assenza_media | 10 | 30 | FEASIBLE 30 | cp_sat, ricerca_locale | 60/60 | 0/0 | 3,00 | 0,55 | 2,51 | 2,52 | 0,74 | 180 | 141 | 0 |
| assenza_grande | 10 | 30 | FEASIBLE 30 | ricerca_locale, cp_sat | 75/76 | 0/0 | 2,80 | 3,34 | 4,11 | 4,11 | 3,18 | 180 | 319 | 0 |
| guasto_media | 10 | 30 | FEASIBLE 30 | cp_sat, ricerca_locale | 76/76 | 0/0 | 3,00 | 0,72 | 2,12 | 2,12 | 0,84 | 180 | 157 | 0 |
| impossibile | 10 | 30 | INFEASIBLE_PROVEN 30 | cp_sat | 0/40 | 0/3 | 0,00 | 0,01 | 0,01 | 0,01 | 0,01 | 180 | 0 | 0 |
| senza_strada | 10 | 30 | DATA_UNAVAILABLE 30 | cp_sat | 0/40 | 0/5 | 0,00 | 0,02 | 0,03 | 0,03 | 0,02 | 180 | 12 | 0 |
| senza_tempo | 10 | 30 | TIME_LIMIT_FEASIBLE 30 | costruzione | 19/300 | 19/36 | 1,00 | 0,05 | 0,06 | 0,06 | 0,05 | 180 | 1999 | 0 |

«Servite»: visite collocate sulle visite chieste (per assenze e guasti, le visite dei giri colpiti). «RAM» comprende i casi già caricati in memoria. Che cosa contiene ogni classe è scritto in `CLASSI` di `benchmark_corpo.py`; `senza_tempo` ha un tempo massimo quasi nullo, apposta. 

Due casi hanno lasciato fuori una visita, e lo dicono: `giornata_8`, seme 106, dove in 5 secondi se ne servono 7 e in 10 tutte e 8, col risultato dimostrato; `assenza_grande`, seme 102, dove nemmeno 60 secondi bastano. La visita resta da sistemare con il motivo «tempo finito», mai come impossibile. Le tre ripetizioni danno lo stesso piano, tranne che in due casi grandi (`giornata_60` seme 108, `settimana_90` seme 102).

Il numero nel nome della classe è quello delle visite nuove (per le serie, dei giorni).

## Contro l'ottimo vero

| Casi | Uguali all'ottimo enumerato | Esiti | Violazioni | max s |
|---|---|---|---|---|
| 200 | 200 | OPTIMAL 193, INFEASIBLE_PROVEN 7 | 0 | 0,10 |

## Metodi e limiti a confronto

«Migliore conosciuto» è il migliore fra tutte le prove su quel caso, non un ottimo dimostrato. Il costo si confronta solo a parità di visite servite.

| Classe | Strategia | Uguale al migliore conosciuto | Visite in meno | Costo in più, a parità di visite | Dimostrati ottimi | p50 s | max s |
|---|---|---|---|---|---|---|---|
| giornata_4 | costruzione | 3/5 | 0 | 4,17 % (5 casi) | 0/5 | 0,03 | 0,04 |
| giornata_4 | ricerca_locale | 3/5 | 0 | 3,59 % (5 casi) | 0/5 | 0,59 | 0,87 |
| giornata_4 | adattivo | 5/5 | 0 | 0,00 % (5 casi) | 5/5 | 0,37 | 0,98 |
| giornata_4 | solver_fino_a_6 | 5/5 | 0 | 0,00 % (5 casi) | 5/5 | 0,37 | 1,02 |
| giornata_4 | solver_fino_a_15 | 5/5 | 0 | 0,00 % (5 casi) | 5/5 | 0,37 | 0,96 |
| giornata_4 | ricerca_breve | 5/5 | 0 | 0,00 % (5 casi) | 5/5 | 0,37 | 1,00 |
| giornata_4 | ricerca_lunga | 5/5 | 0 | 0,00 % (5 casi) | 5/5 | 0,37 | 0,96 |
| giornata_4 | tetto_2 | 5/5 | 0 | 0,00 % (5 casi) | 5/5 | 0,37 | 1,01 |
| giornata_4 | tetto_15 | 5/5 | 0 | 0,00 % (5 casi) | 5/5 | 0,37 | 0,98 |
| giornata_8 | costruzione | 1/5 | 0 | 5,48 % (5 casi) | 0/5 | 0,09 | 0,10 |
| giornata_8 | ricerca_locale | 3/5 | 0 | 1,74 % (5 casi) | 0/5 | 1,19 | 1,53 |
| giornata_8 | adattivo | 5/5 | 0 | 0,00 % (5 casi) | 1/5 | 4,44 | 4,63 |
| giornata_8 | solver_fino_a_6 | 3/5 | 0 | 1,74 % (5 casi) | 0/5 | 1,19 | 1,42 |
| giornata_8 | solver_fino_a_15 | 4/5 | 0 | 2,74 % (5 casi) | 0/5 | 4,56 | 4,61 |
| giornata_8 | ricerca_breve | 5/5 | 0 | 0,00 % (5 casi) | 1/5 | 4,49 | 4,61 |
| giornata_8 | ricerca_lunga | 5/5 | 0 | 0,00 % (5 casi) | 1/5 | 4,36 | 4,54 |
| giornata_8 | tetto_2 | 2/5 | 0 | 2,74 % (5 casi) | 0/5 | 1,84 | 1,85 |
| giornata_8 | tetto_15 | 5/5 | 0 | 0,00 % (5 casi) | 3/5 | 4,57 | 5,21 |
| giornata_15 | costruzione | 0/5 | 0 | 9,37 % (5 casi) | 0/5 | 0,27 | 0,28 |
| giornata_15 | ricerca_locale | 5/5 | 0 | 0,00 % (5 casi) | 0/5 | 3,36 | 4,51 |
| giornata_15 | adattivo | 5/5 | 0 | 0,00 % (5 casi) | 0/5 | 3,35 | 4,52 |
| giornata_15 | solver_fino_a_6 | 5/5 | 0 | 0,00 % (5 casi) | 0/5 | 3,39 | 4,52 |
| giornata_15 | solver_fino_a_15 | 4/5 | 0 | 0,72 % (5 casi) | 0/5 | 4,47 | 4,53 |
| giornata_15 | ricerca_breve | 4/5 | 0 | 0,93 % (5 casi) | 0/5 | 1,88 | 2,25 |
| giornata_15 | ricerca_lunga | 5/5 | 0 | 0,00 % (5 casi) | 0/5 | 4,52 | 4,53 |
| giornata_15 | tetto_2 | 4/5 | 0 | 0,79 % (5 casi) | 0/5 | 1,81 | 1,85 |
| giornata_15 | tetto_15 | 5/5 | 0 | 0,00 % (5 casi) | 0/5 | 3,40 | 6,26 |
| giornata_30 | costruzione | 0/5 | 0 | 11,44 % (5 casi) | 0/5 | 1,23 | 1,46 |
| giornata_30 | ricerca_locale | 1/5 | 0 | 1,93 % (5 casi) | 0/5 | 4,55 | 4,58 |
| giornata_30 | adattivo | 1/5 | 0 | 1,93 % (5 casi) | 0/5 | 4,55 | 4,59 |
| giornata_30 | solver_fino_a_6 | 1/5 | 0 | 1,93 % (5 casi) | 0/5 | 4,59 | 4,59 |
| giornata_30 | solver_fino_a_15 | 1/5 | 0 | 1,93 % (5 casi) | 0/5 | 4,55 | 4,58 |
| giornata_30 | ricerca_breve | 1/5 | 0 | 1,93 % (5 casi) | 0/5 | 4,57 | 4,60 |
| giornata_30 | ricerca_lunga | 1/5 | 0 | 1,93 % (5 casi) | 0/5 | 4,57 | 4,60 |
| giornata_30 | tetto_2 | 0/5 | 0 | 8,13 % (5 casi) | 0/5 | 1,84 | 1,88 |
| giornata_30 | tetto_15 | 5/5 | 0 | 0,00 % (5 casi) | 0/5 | 13,52 | 13,54 |
| giornata_60 | costruzione | 0/5 | 17 | 2,50 % (1 casi) | 0/5 | 4,62 | 4,75 |
| giornata_60 | ricerca_locale | 0/5 | 17 | 2,50 % (1 casi) | 0/5 | 4,75 | 4,77 |
| giornata_60 | adattivo | 0/5 | 18 | 2,50 % (1 casi) | 0/5 | 4,71 | 4,76 |
| giornata_60 | solver_fino_a_6 | 0/5 | 16 | 2,96 % (2 casi) | 0/5 | 4,72 | 4,74 |
| giornata_60 | solver_fino_a_15 | 0/5 | 16 | 2,50 % (1 casi) | 0/5 | 4,65 | 4,70 |
| giornata_60 | ricerca_breve | 0/5 | 18 | 2,96 % (2 casi) | 0/5 | 4,67 | 4,74 |
| giornata_60 | ricerca_lunga | 0/5 | 19 | 2,50 % (1 casi) | 0/5 | 4,70 | 4,75 |
| giornata_60 | tetto_2 | 0/5 | 136 | non confrontabile | 0/5 | 2,01 | 2,04 |
| giornata_60 | tetto_15 | 5/5 | 0 | 0,00 % (5 casi) | 0/5 | 13,61 | 13,67 |
| settimana_90 | costruzione | 0/5 | 1 | 5,97 % (4 casi) | 0/5 | 2,18 | 2,40 |
| settimana_90 | ricerca_locale | 0/5 | 1 | 2,21 % (4 casi) | 0/5 | 4,57 | 4,57 |
| settimana_90 | adattivo | 0/5 | 1 | 2,21 % (4 casi) | 0/5 | 4,56 | 4,58 |
| settimana_90 | solver_fino_a_6 | 0/5 | 1 | 2,21 % (4 casi) | 0/5 | 4,55 | 4,57 |
| settimana_90 | solver_fino_a_15 | 0/5 | 1 | 2,21 % (4 casi) | 0/5 | 4,56 | 4,56 |
| settimana_90 | ricerca_breve | 0/5 | 1 | 2,21 % (4 casi) | 0/5 | 4,57 | 4,58 |
| settimana_90 | ricerca_lunga | 0/5 | 1 | 2,21 % (4 casi) | 0/5 | 4,57 | 4,58 |
| settimana_90 | tetto_2 | 0/5 | 41 | 4,08 % (1 casi) | 0/5 | 1,91 | 1,92 |
| settimana_90 | tetto_15 | 5/5 | 0 | 0,00 % (5 casi) | 0/5 | 13,56 | 13,58 |
| serie_30 | costruzione | 5/5 | 0 | 0,00 % (5 casi) | 0/5 | 0,10 | 0,11 |
| serie_30 | ricerca_locale | 5/5 | 0 | 0,00 % (5 casi) | 0/5 | 3,20 | 3,58 |
| serie_30 | adattivo | 5/5 | 0 | 0,00 % (5 casi) | 5/5 | 0,08 | 0,09 |
| serie_30 | solver_fino_a_6 | 5/5 | 0 | 0,00 % (5 casi) | 5/5 | 0,08 | 0,09 |
| serie_30 | solver_fino_a_15 | 5/5 | 0 | 0,00 % (5 casi) | 5/5 | 0,08 | 0,14 |
| serie_30 | ricerca_breve | 5/5 | 0 | 0,00 % (5 casi) | 5/5 | 0,08 | 0,09 |
| serie_30 | ricerca_lunga | 5/5 | 0 | 0,00 % (5 casi) | 5/5 | 0,08 | 0,08 |
| serie_30 | tetto_2 | 5/5 | 0 | 0,00 % (5 casi) | 5/5 | 0,09 | 0,09 |
| serie_30 | tetto_15 | 5/5 | 0 | 0,00 % (5 casi) | 5/5 | 0,08 | 0,09 |

**Lettura.** Il motore com'è (`adattivo`) è il migliore o alla pari fino a 15 visite nuove nello stesso giorno, sui semi 1-5. Da 30 in su conta solo il tempo: in 15 secondi si trovano piani migliori che in 5, e in 2 se ne perdono parecchi. Perciò i limiti restano, e chi un domani pianificherà un giorno intero dovrà dare più tempo (DEC-142).

## Attraverso il server

Una richiesta per volta, server e database sulla stessa macchina, nessuna rete.

| Operazione | Misure | p50 s | p95 s | max s | Chiamate al servizio dei viaggi (max) | Tratte chieste (max) |
|---|---|---|---|---|---|---|
| conferma di una visita | 40 | 0,08 | 0,12 | 0,19 | 0 | 0 |
| orari per una visita, casa mai vista | 20 | 0,35 | 0,37 | 0,47 | 2 | 77 |
| orari per una visita, strade gia note | 20 | 0,16 | 0,17 | 0,18 | 0 | 0 |
| urgenza, casa mai vista | 10 | 0,25 | 0,26 | 0,26 | 2 | 45 |
| otto visite insieme | 6 | 5,02 | 5,70 | 5,70 | 2 | 74 |
| assenza di un operatore | 6 | 0,08 | 0,09 | 0,09 | 0 | 0 |
| scenari per le sue visite | 6 | 2,34 | 4,61 | 4,61 | 1 | 91 |
| elenco delle visite del giorno | 30 | 0,02 | 0,02 | 0,03 | 0 | 0 |

## Che cosa queste misure non dicono

Niente su carico e utenti insieme, su altre macchine, su strade e volumi veri. I piani grandi sono validi, non dimostrati ottimi.
