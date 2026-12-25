# W-OPT-004 — record di M07 (ondata 3)

Record unico dell'ondata 3: W-OPT-001, W-OPT-003, W-OPT-004, W-OPT-015, W-ARC-006 e W-ARC-018.
Piano: DoR §6 ([01_DoR_M07.md](../01_DoR_M07.md)); decisioni DEC-125…128. Server, migrazione 0055 e testi dell'hub in una sola PR.

## Che cosa cambia

Prima «Proponi per la serie» sistemava le visite una alla volta: la prima prendeva le risorse migliori e le altre si adattavano. Ora un motore unico le guarda tutte insieme e sceglie, nell'ordine: più urgenti servite, più visite servite, meno strada e attese, più continuità con gli operatori abituali.

Due o più visite nuove possono stare nello stesso giro. L'hub dice con quali. Se se ne conferma solo una parte, il giro si ricalcola.

Il motore dice anche quanto vale la sua risposta: ottima e dimostrata, buona ma non dimostrata, interrotta dal tempo, impossibile e dimostrata, oppure guasto tecnico. Un tempo scaduto non è mai presentato come «impossibile».

La ricerca per una visita sola dà gli stessi risultati di prima.

## Evidenze

| W | Dove si prova |
|---|---|
| W-OPT-001, W-OPT-003, W-ARC-018 | `backend/tests/test_motore_oracolo.py`: 123 casi casuali confrontati con un secondo programma che prova tutte le combinazioni; stesse quattro misure, e il validatore della conferma accetta ogni piano |
| W-OPT-004 | `backend/tests/test_motore.py` (stesso contratto per ogni dimensione), `test_motore_api.py` (proposta, conferma intera e parziale, giro confermato, replica, concorrenza) |
| W-OPT-015 | `backend/tests/test_motore.py` (tempo scaduto con e senza soluzione, guasto, 400 visite con l'orologio vero), `test_migrazione_0055.py` |
| W-ARC-006 | `backend/tests/test_motore.py` (solo `solutore.py` importa OR-Tools), registro delle dipendenze in CI |

Controllo una tantum fuori dalla suite: altri 2700 casi casuali, nessuna differenza con l'enumerazione completa. Hub: `frontend/test/unit/pianificazione.test.tsx` e `giro.test.tsx`.

## Benchmark

`backend/tests/benchmark_motore.py`, dati sintetici a seme fisso, una giornata, container cloud con 4 CPU e un solo thread, 2026-12-25. Memoria massima 343 MB. Tetto di 5 s, di cui il 10% per il controllo finale. Tutte le visite servite in ogni caso.

| Visite | Operatori | Mezzi | Seme | Uscite possibili | Letterali | Metodo | Esito | Servite | Secondi |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 10 | 5 | 1 | 4 | 44 | enumerazione | OPTIMAL | 1 | 0.00 |
| 1 | 10 | 5 | 2 | 4 | 60 | enumerazione | OPTIMAL | 1 | 0.00 |
| 1 | 10 | 5 | 3 | 12 | 228 | enumerazione | OPTIMAL | 1 | 0.01 |
| 2 | 10 | 5 | 1 | 8 | 128 | cp_sat | OPTIMAL | 2 | 0.02 |
| 2 | 10 | 5 | 2 | 8 | 136 | cp_sat | OPTIMAL | 2 | 0.02 |
| 2 | 10 | 5 | 3 | 30 | 576 | cp_sat | OPTIMAL | 2 | 0.06 |
| 4 | 20 | 8 | 1 | 35 | 1203 | cp_sat | OPTIMAL | 4 | 0.13 |
| 4 | 20 | 8 | 2 | 44 | 1688 | cp_sat | OPTIMAL | 4 | 0.25 |
| 4 | 20 | 8 | 3 | 152 | 4749 | cp_sat | OPTIMAL | 4 | 0.92 |
| 6 | 20 | 8 | 1 | 797 | 27193 | cp_sat | OPTIMAL | 6 | 4.43 |
| 6 | 20 | 8 | 2 | 231 | 9253 | cp_sat | OPTIMAL | 6 | 2.19 |
| 6 | 20 | 8 | 3 | 4961 | 215080 | ricerca_locale | FEASIBLE | 6 | 2.13 |
| 8 | 20 | 8 | 1 | 2246 | 68685 | cp_sat | TIME_LIMIT_FEASIBLE | 8 | 4.59 |
| 8 | 20 | 8 | 2 | 269 | 11642 | cp_sat | OPTIMAL | 8 | 3.61 |
| 8 | 20 | 8 | 3 | oltre il limite |  | ricerca_locale | FEASIBLE | 8 | 1.98 |
| 10 | 20 | 8 | 1 | oltre il limite |  | ricerca_locale | FEASIBLE | 10 | 2.82 |
| 10 | 20 | 8 | 2 | 1206 | 52271 | cp_sat | TIME_LIMIT_FEASIBLE | 10 | 4.57 |
| 10 | 20 | 8 | 3 | oltre il limite |  | ricerca_locale | FEASIBLE | 10 | 1.99 |
| 15 | 30 | 10 | 1 | oltre il limite |  | ricerca_locale | FEASIBLE | 15 | 3.76 |
| 15 | 30 | 10 | 2 | oltre il limite |  | ricerca_locale | FEASIBLE | 15 | 3.09 |
| 15 | 30 | 10 | 3 | oltre il limite |  | ricerca_locale | FEASIBLE | 15 | 3.88 |
| 30 | 40 | 15 | 1 | oltre il limite |  | ricerca_locale | TIME_LIMIT_FEASIBLE | 30 | 4.53 |
| 30 | 40 | 15 | 2 | oltre il limite |  | ricerca_locale | TIME_LIMIT_FEASIBLE | 30 | 4.53 |
| 30 | 40 | 15 | 3 | oltre il limite |  | ricerca_locale | TIME_LIMIT_FEASIBLE | 30 | 4.52 |

Lettura: fino a 4 visite in una giornata la dimostrazione arriva in meno di un secondo. Da 6 a 10 spesso serve tutto il tempo: la soluzione è valida ma non sempre dimostrata. Oltre, decide la ricerca locale, che non dimostra nulla. Una serie di 400 visite in 400 giorni diversi costa circa 2 secondi.

## Revisioni

REVISIONI_QUI

## Residui

- limiti di tempo e di dimensione provvisori (DEC-127, TBD-26): da calibrare nell'ondata 7 con volumi realistici;
- costi provvisori (DEC-120, TBD-07) e tempi di viaggio finti (DEC-88, TBD-25);
- le urgenze contano già nel motore, ma il loro flusso (ritardi ammessi, richiesta dal territorio) è dell'ondata 4;
- il riesame automatico guarda ancora una visita per volta;
- la ricerca per una visita sola può ancora proporre un secondo veicolo nello stesso turno: la conferma lo ferma e chiede l'approvazione, come prima (DEC-105 p.7);
- `ortools` e `protobuf` non pubblicano su PyPI una firma di provenienza: versione e impronta sono fissate;
- `pandas` e `numpy` entrano solo perché richieste da OR-Tools e fanno crescere l'immagine del server.
