# W-REP-004 — record di M10 (ondata 2)

Record unico dell'ondata 2: W-REP-004 (operatori e mezzi) e W-REP-003 (chilometri e viaggi).
Piano: DoR §5 ([01_DoR_M10.md](../01_DoR_M10.md)); decisioni DEC-195…197. Server, hub e prove in una sola PR, nessuna migrazione e nessuna rotta nuova.

## Che cosa cambia

La pagina «Statistiche» ha tre tabelle in più. «Operatori»: ore lavorabili, ore impegnate, ore rimaste, ore di visita previste e svolte, impegni fuori disponibilità. «Mezzi»: quanti mezzi si usano e per quante ore. «Viaggi»: chilometri, tempi di viaggio, attese e rientri previsti.

Una quarta tabella divide le ore degli operatori per qualifica. Il numero di una persona sola non si mostra, e nemmeno quello che permetterebbe di ricavarlo dal totale.

Da ora ogni giro confermato salva i metri di ogni tratta, presi dalla stima di viaggio già ricevuta. Ciò che il programma non misura è scritto come «non misurato», mai dedotto dal piano.

## Evidenze

| Parte | Dove si prova |
|---|---|
| E-03, E-05, pause, margini, due qualifiche, trasferimento, mezzo fermo, confini del periodo, calcolo indipendente minuto per minuto | `backend/tests/test_statistiche_risorse_api.py` |
| Turni sostituiti, assenze e fermi annullati, ritorno ad attivo, turno di notte | `backend/tests/test_statistiche_risorse_api.py` |
| Chilometri dei giri confermati dalle rotte, tratta per tratta, anche con le stime scadute | `backend/tests/test_statistiche_risorse_api.py` |
| Sedi del mandato e altra azienda; numero di una persona sola non ricavabile | `backend/tests/test_statistiche_risorse_api.py` |
| Pagina: tabelle, dati mancanti, valori nascosti, filtri | `frontend/test/unit/statistiche.test.tsx` |
| Pagina contro il server vero, con i dati della demo | `frontend/test/reale/hub.spec.ts` (CI) |

Misura locale (2027-01-02, due letture di fila, database usa e getta, nessun altro carico): 30 operatori, 10.950 giri e 54.750 visite, un anno: 2,4 secondi per tutti gli indicatori. Il limite è 15 secondi.

NOT_RUN: misura con molto carico insieme (ST-T31 completo, ondata 5); prova guidata con il titolare (L13, ondata 6); contrasto e audit WCAG (UX-TBD-12).

## Revisioni

- `/code-review medium`: 5 rilievi, corretti: persona sola valutata per ogni numero, rientro a mezzanotte, metri di stime scadute, pausa di un'altra sede, giri cambiati per strada.
- `/security-review`, letta dall'autore senza sotto-revisori: nessun rilievo.
- `domain-architect` (DEC-26): 5 rilievi, nessuna lettura possibile fra aziende o sedi. Corretti: il valore di una persona sola si ricavava dal totale; un giro cambiato due volte per strada risultava completo; un rientro accorciato contava viaggio durante la visita; mancava questo record. La data delle decisioni è quella di Roma, quindi resta.
- `silent-failure-hunter`: 3 rilievi. Corretti due: i giri con il rientro accorciato ora contano fra i mancanti; la tabella per qualifica dice quante visite si conoscono. Il terzo è nei residui (stima di un altro orario).
- `pr-test-analyzer`: 6 rilievi sulle prove, tutti accolti.
- `type-design-analyzer` non eseguito a parte.

## Da confermare con la firma di G-M10

- DEC-195: come si contano le ore di operatori e mezzi, e quali numeri non si mostrano.
- DEC-196: che cosa non si misura.
- DEC-197: chilometri previsti salvati con il giro.

## Residui

- nessuna misura effettiva di viaggi, attese, rientri e chilometri (TBD-STAT-03, TBD-13);
- il programma non ha gli orari in cui ogni mezzo si può usare: mezzi disponibili e percentuale di uso non si calcolano (TBD-STAT-04, scelta del titolare);
- le ore di visita svolte si conoscono solo per le visite con un operatore (TBD-STAT-02);
- i giri confermati prima di questa ondata non hanno chilometri, e con il fornitore finto sono distanze in linea d'aria (TBD-25);
- i metri vengono dalla stima valida della stessa tratta più vicina all'ora di partenza: con un fornitore vero potrebbe riguardare un percorso diverso da quello dei minuti;
- un numero di una persona sola resta ricavabile se la sua qualifica è l'unica con quel dato, o confrontando periodi e sedi; i totali di sede non si nascondono (TBD-STAT-06, da chiudere prima dei dati reali);
- turni, assenze e giri registrati dopo cambiano i numeri del passato;
- visite e risorse si leggono con due istruzioni: un fatto scritto in mezzo può comparire in una sola delle due;
- l'andamento nel tempo di REQ-REP-004 è nell'ondata 4, il costo logistico (KPI-LOG-10) nell'ondata 3.
