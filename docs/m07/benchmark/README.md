# Benchmark del motore (M07, ondata 7)

Dati sintetici, viaggi finti, nessun dato reale. Regole: DEC-141. Limiti: DEC-127 e DEC-142.

| File | Che cosa misura | Semi | Commit |
|---|---|---|---|
| `corpo.json` | Il motore com'è, su tutte le classi, 3 ripetizioni, un processo alla volta | 101-110 | `6be6d0a` |
| `strategie.json` | Metodi e limiti a confronto, 3 processi insieme: conta la qualità, i tempi sono indicativi | 1-5 | `6be6d0a` |
| `oracolo.json` | Casi piccoli contro l'elenco di tutte le soluzioni | 1000-1199 | `6be6d0a` |
| `api.json` | Le stesse operazioni attraverso l'API e PostgreSQL | 7 | `6be6d0a` |

Ogni file porta macchina, versioni, parametri, limiti e ogni singola misura; i primi tre anche l'impronta dei casi, che una prova in CI confronta con quelli di oggi. Il quarto ha un solo scenario fisso. Macchina: Intel(R) Xeon(R) Processor @ 2.60GHz, 4 processori, 16 GB di memoria, Python 3.12.3, OR-Tools 9.15.6755, un thread per il solver. p95 = valore osservato sotto cui sta il 95 % delle misure.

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
| slot_piccola | 10 | 30 | FEASIBLE 30 | enumerazione | 10/10 | 0/0 | 23,70 | 0,04 | 0,06 | 0,06 | 0,04 | 177 | 59 | 0 |
| slot_media | 10 | 30 | FEASIBLE 30 | enumerazione | 10/10 | 0/0 | 33,80 | 0,09 | 0,12 | 0,12 | 0,09 | 177 | 123 | 0 |
| slot_grande | 10 | 30 | FEASIBLE 30 | enumerazione | 10/10 | 0/0 | 35,70 | 0,20 | 0,28 | 0,28 | 0,20 | 177 | 264 | 0 |
| giornata_4 | 10 | 30 | OPTIMAL 30 | cp_sat | 39/40 | 2/2 | 1,00 | 0,23 | 2,13 | 2,19 | 0,78 | 190 | 40 | 0 |
| giornata_8 | 10 | 30 | FEASIBLE 15, OPTIMAL 9, TIME_LIMIT_FEASIBLE 6 | ricerca_locale, cp_sat | 80/80 | 9/9 | 1,00 | 3,71 | 4,54 | 4,55 | 3,39 | 224 | 157 | 0 |
| giornata_15 | 10 | 30 | FEASIBLE 16, TIME_LIMIT_FEASIBLE 14 | ricerca_locale | 150/150 | 10/10 | 1,00 | 4,04 | 4,53 | 4,53 | 3,86 | 177 | 579 | 0 |
| giornata_30 | 10 | 30 | TIME_LIMIT_FEASIBLE 30 | ricerca_locale | 300/300 | 32/32 | 1,00 | 4,54 | 4,59 | 4,59 | 4,55 | 177 | 2130 | 0 |
| giornata_60 | 10 | 30 | TIME_LIMIT_FEASIBLE 30 | costruzione | 483/600 | 57/57 | 1,00 | 4,68 | 4,78 | 4,78 | 4,68 | 177 | 8188 | 0 |
| settimana_90 | 10 | 30 | TIME_LIMIT_FEASIBLE 30 | ricerca_locale | 893/900 | 51/51 | 1,00 | 4,56 | 4,59 | 4,59 | 4,56 | 177 | 3462 | 0 |
| serie_30 | 10 | 30 | OPTIMAL 30 | enumerazione | 130/130 | 0/0 | 1,00 | 0,08 | 0,14 | 0,14 | 0,09 | 177 | 75 | 0 |
| serie_62 | 10 | 30 | OPTIMAL 30 | enumerazione | 260/260 | 0/0 | 1,00 | 0,27 | 0,57 | 0,61 | 0,34 | 177 | 156 | 0 |
| serie_180 | 10 | 30 | OPTIMAL 30 | enumerazione | 770/770 | 0/0 | 1,00 | 1,09 | 1,58 | 1,63 | 1,12 | 179 | 431 | 0 |
| urgenza_media | 10 | 30 | FEASIBLE 30 | enumerazione | 10/10 | 10/10 | 9,30 | 0,04 | 0,05 | 0,05 | 0,04 | 179 | 64 | 0 |
| urgenza_grande | 10 | 30 | FEASIBLE 30 | enumerazione | 10/10 | 10/10 | 10,80 | 0,15 | 0,16 | 0,16 | 0,14 | 179 | 135 | 0 |
| assenza_media | 10 | 30 | FEASIBLE 30 | cp_sat, ricerca_locale | 56/57 | 0/0 | 3,00 | 0,81 | 3,28 | 3,29 | 1,33 | 179 | 178 | 0 |
| assenza_grande | 10 | 30 | FEASIBLE 30 | cp_sat, ricerca_locale | 74/74 | 0/0 | 3,00 | 1,83 | 3,85 | 3,86 | 2,42 | 179 | 312 | 0 |
| guasto_media | 10 | 30 | FEASIBLE 30 | cp_sat, ricerca_locale | 80/80 | 0/0 | 3,00 | 1,46 | 3,17 | 3,18 | 1,68 | 179 | 194 | 0 |
| impossibile | 10 | 30 | INFEASIBLE_PROVEN 30 | cp_sat | 0/40 | 0/3 | 0,00 | 0,02 | 0,02 | 0,02 | 0,02 | 179 | 0 | 0 |
| senza_strada | 10 | 30 | DATA_UNAVAILABLE 30 | cp_sat | 0/40 | 0/5 | 0,00 | 0,02 | 0,04 | 0,04 | 0,02 | 179 | 12 | 0 |
| senza_tempo | 10 | 30 | TIME_LIMIT_FEASIBLE 30 | costruzione | 14/300 | 14/36 | 1,00 | 0,06 | 0,07 | 0,07 | 0,06 | 179 | 1996 | 0 |

«Servite»: visite collocate sulle visite chieste (per assenze e guasti, le visite dei giri colpiti). «RAM» comprende i casi già caricati in memoria. Che cosa contiene ogni classe è scritto in `CLASSI` di `benchmark_corpo.py`; `senza_tempo` ha un tempo massimo quasi nullo, apposta. 

Fino a 30 visite nuove in un giorno, e per serie, urgenze, assenze e guasti, ne restano fuori due in tutto. In `giornata_4`, seme 103, una non si può servire insieme alle altre, ed è dimostrato. In `assenza_media`, seme 106, una resta da sistemare a mano col motivo «tempo finito», e in una prova a mano non è entrata nemmeno in 60 secondi. Con 60 visite in un giorno, invece, manca il tempo. Le tre ripetizioni danno le stesse visite e lo stesso costo, tranne in cinque casi grandi (`giornata_60` semi 102, 104, 106 e 109; `settimana_90` seme 103).

Il numero nel nome della classe è quello delle visite nuove (per le serie, dei giorni).

## Contro l'ottimo vero

| Casi | Uguali all'ottimo enumerato | Esiti | Violazioni | max s |
|---|---|---|---|---|
| 200 | 200 | OPTIMAL 193, INFEASIBLE_PROVEN 7 | 0 | 0,09 |

## Metodi e limiti a confronto

«Migliore conosciuto» è il migliore fra tutte le prove su quel caso, non un ottimo dimostrato. Il costo si confronta solo a parità di visite servite.

| Classe | Strategia | Uguale al migliore conosciuto | Visite in meno | Costo in più, a parità di visite | Dimostrati ottimi | p50 s | max s |
|---|---|---|---|---|---|---|---|
| giornata_4 | costruzione | 3/5 | 0 | 4,17 % (5 casi) | 0/5 | 0,04 | 0,05 |
| giornata_4 | ricerca_locale | 4/5 | 0 | 3,19 % (5 casi) | 0/5 | 0,81 | 1,17 |
| giornata_4 | adattivo | 5/5 | 0 | 0,00 % (5 casi) | 5/5 | 0,24 | 0,86 |
| giornata_4 | solver_fino_a_6 | 5/5 | 0 | 0,00 % (5 casi) | 5/5 | 0,24 | 0,90 |
| giornata_4 | solver_fino_a_15 | 5/5 | 0 | 0,00 % (5 casi) | 5/5 | 0,29 | 0,87 |
| giornata_4 | ricerca_breve | 5/5 | 0 | 0,00 % (5 casi) | 5/5 | 0,24 | 0,88 |
| giornata_4 | ricerca_lunga | 5/5 | 0 | 0,00 % (5 casi) | 5/5 | 0,24 | 0,89 |
| giornata_4 | tetto_2 | 5/5 | 0 | 0,00 % (5 casi) | 5/5 | 0,24 | 0,98 |
| giornata_4 | tetto_15 | 5/5 | 0 | 0,00 % (5 casi) | 5/5 | 0,24 | 1,06 |
| giornata_8 | costruzione | 0/5 | 1 | 7,87 % (4 casi) | 0/5 | 0,09 | 0,13 |
| giornata_8 | ricerca_locale | 3/5 | 0 | 2,23 % (5 casi) | 0/5 | 1,43 | 1,68 |
| giornata_8 | adattivo | 4/5 | 0 | 0,69 % (5 casi) | 2/5 | 4,29 | 4,53 |
| giornata_8 | solver_fino_a_6 | 3/5 | 0 | 2,23 % (5 casi) | 0/5 | 1,41 | 1,72 |
| giornata_8 | solver_fino_a_15 | 4/5 | 0 | 3,06 % (5 casi) | 2/5 | 4,52 | 4,58 |
| giornata_8 | ricerca_breve | 4/5 | 0 | 0,69 % (5 casi) | 2/5 | 4,36 | 4,53 |
| giornata_8 | ricerca_lunga | 4/5 | 0 | 0,69 % (5 casi) | 2/5 | 4,36 | 4,52 |
| giornata_8 | tetto_2 | 1/5 | 1 | 4,04 % (4 casi) | 0/5 | 1,83 | 1,85 |
| giornata_8 | tetto_15 | 4/5 | 0 | 0,69 % (5 casi) | 3/5 | 4,30 | 5,24 |
| giornata_15 | costruzione | 0/5 | 0 | 10,98 % (5 casi) | 0/5 | 0,33 | 0,39 |
| giornata_15 | ricerca_locale | 5/5 | 0 | 0,00 % (5 casi) | 0/5 | 4,52 | 4,53 |
| giornata_15 | adattivo | 5/5 | 0 | 0,00 % (5 casi) | 0/5 | 4,52 | 4,54 |
| giornata_15 | solver_fino_a_6 | 5/5 | 0 | 0,00 % (5 casi) | 0/5 | 4,51 | 4,52 |
| giornata_15 | solver_fino_a_15 | 3/5 | 0 | 0,82 % (5 casi) | 0/5 | 4,53 | 4,54 |
| giornata_15 | ricerca_breve | 3/5 | 0 | 1,80 % (5 casi) | 0/5 | 2,11 | 2,92 |
| giornata_15 | ricerca_lunga | 5/5 | 0 | 0,00 % (5 casi) | 0/5 | 4,52 | 4,54 |
| giornata_15 | tetto_2 | 2/5 | 0 | 1,09 % (5 casi) | 0/5 | 1,83 | 1,85 |
| giornata_15 | tetto_15 | 5/5 | 0 | 0,00 % (5 casi) | 0/5 | 5,53 | 5,70 |
| giornata_30 | costruzione | 0/5 | 0 | 12,15 % (5 casi) | 0/5 | 1,37 | 1,62 |
| giornata_30 | ricerca_locale | 1/5 | 0 | 3,08 % (5 casi) | 0/5 | 4,56 | 4,57 |
| giornata_30 | adattivo | 1/5 | 0 | 3,08 % (5 casi) | 0/5 | 4,55 | 4,58 |
| giornata_30 | solver_fino_a_6 | 1/5 | 0 | 3,08 % (5 casi) | 0/5 | 4,56 | 4,58 |
| giornata_30 | solver_fino_a_15 | 1/5 | 0 | 3,08 % (5 casi) | 0/5 | 4,54 | 4,55 |
| giornata_30 | ricerca_breve | 1/5 | 0 | 3,40 % (5 casi) | 0/5 | 4,58 | 4,61 |
| giornata_30 | ricerca_lunga | 1/5 | 0 | 3,08 % (5 casi) | 0/5 | 4,53 | 4,56 |
| giornata_30 | tetto_2 | 0/5 | 0 | 8,66 % (5 casi) | 0/5 | 1,85 | 1,89 |
| giornata_30 | tetto_15 | 5/5 | 0 | 0,00 % (5 casi) | 0/5 | 13,53 | 13,56 |
| giornata_60 | costruzione | 0/5 | 67 | non confrontabile | 0/5 | 4,68 | 4,82 |
| giornata_60 | ricerca_locale | 0/5 | 69 | non confrontabile | 0/5 | 4,65 | 4,78 |
| giornata_60 | adattivo | 0/5 | 68 | non confrontabile | 0/5 | 4,66 | 4,81 |
| giornata_60 | solver_fino_a_6 | 0/5 | 63 | non confrontabile | 0/5 | 4,75 | 4,82 |
| giornata_60 | solver_fino_a_15 | 0/5 | 64 | non confrontabile | 0/5 | 4,73 | 4,77 |
| giornata_60 | ricerca_breve | 0/5 | 65 | non confrontabile | 0/5 | 4,74 | 4,79 |
| giornata_60 | ricerca_lunga | 0/5 | 68 | non confrontabile | 0/5 | 4,68 | 4,80 |
| giornata_60 | tetto_2 | 0/5 | 175 | non confrontabile | 0/5 | 1,96 | 2,08 |
| giornata_60 | tetto_15 | 5/5 | 0 | 0,00 % (5 casi) | 0/5 | 13,55 | 13,64 |
| settimana_90 | costruzione | 0/5 | 1 | 4,32 % (4 casi) | 0/5 | 2,68 | 3,21 |
| settimana_90 | ricerca_locale | 0/5 | 1 | 2,58 % (4 casi) | 0/5 | 4,56 | 4,57 |
| settimana_90 | adattivo | 0/5 | 1 | 2,45 % (4 casi) | 0/5 | 4,57 | 4,60 |
| settimana_90 | solver_fino_a_6 | 0/5 | 1 | 2,65 % (4 casi) | 0/5 | 4,57 | 4,60 |
| settimana_90 | solver_fino_a_15 | 0/5 | 1 | 3,01 % (4 casi) | 0/5 | 4,57 | 4,59 |
| settimana_90 | ricerca_breve | 0/5 | 1 | 2,65 % (4 casi) | 0/5 | 4,57 | 4,58 |
| settimana_90 | ricerca_lunga | 0/5 | 1 | 2,65 % (4 casi) | 0/5 | 4,58 | 4,59 |
| settimana_90 | tetto_2 | 0/5 | 138 | non confrontabile | 0/5 | 1,90 | 1,95 |
| settimana_90 | tetto_15 | 5/5 | 0 | 0,00 % (5 casi) | 0/5 | 13,56 | 13,57 |
| serie_30 | costruzione | 5/5 | 0 | 0,00 % (5 casi) | 0/5 | 0,12 | 0,25 |
| serie_30 | ricerca_locale | 5/5 | 0 | 0,00 % (5 casi) | 0/5 | 4,16 | 4,51 |
| serie_30 | adattivo | 5/5 | 0 | 0,00 % (5 casi) | 5/5 | 0,09 | 0,16 |
| serie_30 | solver_fino_a_6 | 5/5 | 0 | 0,00 % (5 casi) | 5/5 | 0,09 | 0,15 |
| serie_30 | solver_fino_a_15 | 5/5 | 0 | 0,00 % (5 casi) | 5/5 | 0,09 | 0,15 |
| serie_30 | ricerca_breve | 5/5 | 0 | 0,00 % (5 casi) | 5/5 | 0,09 | 0,15 |
| serie_30 | ricerca_lunga | 5/5 | 0 | 0,00 % (5 casi) | 5/5 | 0,09 | 0,16 |
| serie_30 | tetto_2 | 5/5 | 0 | 0,00 % (5 casi) | 5/5 | 0,09 | 0,15 |
| serie_30 | tetto_15 | 5/5 | 0 | 0,00 % (5 casi) | 5/5 | 0,13 | 0,15 |
| assenza_media | costruzione | 4/5 | 0 | 3,83 % (5 casi) | 0/5 | 0,25 | 0,37 |
| assenza_media | ricerca_locale | 5/5 | 0 | 0,00 % (5 casi) | 0/5 | 3,68 | 4,52 |
| assenza_media | adattivo | 5/5 | 0 | 0,00 % (5 casi) | 0/5 | 0,56 | 1,12 |
| assenza_media | solver_fino_a_6 | 5/5 | 0 | 0,00 % (5 casi) | 0/5 | 0,69 | 3,52 |
| assenza_media | solver_fino_a_15 | 5/5 | 0 | 0,00 % (5 casi) | 0/5 | 0,57 | 1,12 |
| assenza_media | ricerca_breve | 5/5 | 0 | 0,00 % (5 casi) | 0/5 | 0,57 | 1,12 |
| assenza_media | ricerca_lunga | 5/5 | 0 | 0,00 % (5 casi) | 0/5 | 0,57 | 1,11 |
| assenza_media | tetto_2 | 5/5 | 0 | 0,00 % (5 casi) | 0/5 | 0,57 | 1,38 |
| assenza_media | tetto_15 | 5/5 | 0 | 0,00 % (5 casi) | 0/5 | 0,58 | 1,12 |
| guasto_media | costruzione | 3/5 | 0 | 1,60 % (5 casi) | 0/5 | 0,38 | 0,46 |
| guasto_media | ricerca_locale | 4/5 | 0 | 0,95 % (5 casi) | 0/5 | 4,23 | 4,48 |
| guasto_media | adattivo | 5/5 | 0 | 0,00 % (5 casi) | 0/5 | 1,16 | 2,79 |
| guasto_media | solver_fino_a_6 | 4/5 | 0 | 0,95 % (5 casi) | 0/5 | 4,23 | 4,48 |
| guasto_media | solver_fino_a_15 | 5/5 | 0 | 0,00 % (5 casi) | 0/5 | 1,15 | 2,83 |
| guasto_media | ricerca_breve | 5/5 | 0 | 0,00 % (5 casi) | 0/5 | 1,20 | 2,77 |
| guasto_media | ricerca_lunga | 5/5 | 0 | 0,00 % (5 casi) | 0/5 | 1,20 | 2,75 |
| guasto_media | tetto_2 | 5/5 | 0 | 0,00 % (5 casi) | 0/5 | 1,30 | 1,76 |
| guasto_media | tetto_15 | 5/5 | 0 | 0,00 % (5 casi) | 0/5 | 1,20 | 4,19 |

**Lettura.** Fino a 15 visite nuove nello stesso giorno, nelle serie, nelle assenze e nei guasti, nessun'altra scelta serve più visite o costa meno in media del motore com'è (`adattivo`). In un caso da 8 visite un'altra scelta ha trovato un piano meno caro. Da 30 visite in su conta soprattutto il tempo: in 15 secondi si trovano piani migliori che in 5, e in 2 se ne perdono parecchi. Perciò i limiti restano, e chi un domani pianificherà un giorno intero dovrà dare più tempo (DEC-142).

## Attraverso il server

Una richiesta per volta, server e database sulla stessa macchina, nessuna rete.

| Operazione | Misure | p50 s | p95 s | max s | Chiamate al servizio dei viaggi (max) | Tratte chieste (max) |
|---|---|---|---|---|---|---|
| conferma di una visita | 40 | 0,08 | 0,10 | 0,14 | 0 | 0 |
| orari per una visita, casa mai vista | 20 | 0,37 | 0,40 | 0,41 | 2 | 77 |
| orari per una visita, strade gia note | 20 | 0,18 | 0,22 | 0,28 | 0 | 0 |
| urgenza, casa mai vista | 10 | 0,26 | 0,27 | 0,27 | 2 | 45 |
| otto visite insieme | 6 | 4,54 | 5,67 | 5,67 | 2 | 74 |
| assenza di un operatore | 6 | 0,07 | 0,09 | 0,09 | 0 | 0 |
| scenari per le sue visite | 6 | 2,28 | 4,60 | 4,60 | 1 | 91 |
| elenco delle visite del giorno | 30 | 0,02 | 0,02 | 0,14 | 0 | 0 |

## Che cosa queste misure non dicono

Niente su carico e utenti insieme, su altre macchine, su strade e volumi veri. I piani grandi sono validi, non dimostrati ottimi.
