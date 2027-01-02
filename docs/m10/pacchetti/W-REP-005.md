# W-REP-005 — record di M10 (ondata 3)

Record unico dell'ondata 3: W-REP-005 (costi, ricavi e margini) e il costo logistico di W-REP-003 (KPI-LOG-10).
Piano: DoR §6 ([01_DoR_M10.md](../01_DoR_M10.md)); decisioni DEC-198…201. Server, hub e prove in una sola PR, migrazione 0070.

## Che cosa cambia

La Direzione di tutte le sedi ha la pagina «Tariffe», che si apre da «Statistiche». Scrive il costo orario di una qualifica o di una persona, il costo al chilometro e il ricavo di una prestazione, ognuno con il giorno da cui vale. Cambiare da oggi non tocca i numeri di prima. Il passato si corregge solo con un motivo; una data sbagliata si può spostare; la tariffa sostituita resta in elenco.

La pagina «Statistiche» ha tre tabelle in più: costi dei giri del periodo; costi, ricavi e margini delle visite; gli stessi numeri per prestazione. Sono stime: il piano confermato per le tariffe inserite. Una tariffa che manca non vale zero: il dato resta parziale, e la pagina dice quale tariffa inserire.

La CI divide le prove del server in 7 gruppi invece di 6 (DEC-201).

## Evidenze

| Parte | Dove si prova |
|---|---|
| E-04, quote, due qualifiche, mezzanotte, tariffa di una persona, ricavo mancante o zero, pause, giri riscritti o sostituiti, calcolo indipendente | `backend/tests/test_statistiche_economia_api.py` |
| Il calcolo non scrive righe (CA-REP-005-01) | `backend/tests/test_statistiche_economia_api.py` |
| Scrittura delle tariffe, motivo, spostamento di una data, scritture insieme, permessi, altra azienda, audit | `backend/tests/test_tariffe_api.py` |
| Tabella, trigger, permessi del database, RLS, ritorno indietro rifiutato se ci sono tariffe | `backend/tests/test_migrazione_0070.py`, `backend/tests/test_isolamento_inventario.py` |
| Pagine «Tariffe» e «Statistiche» | `frontend/test/unit/tariffe.test.tsx`, `frontend/test/unit/statistiche.test.tsx` |
| Dalla tariffa scritta nell'hub al costo, contro il server vero | `frontend/test/reale/hub.spec.ts` (CI) |

Misura locale (2027-01-02, due letture di fila, database usa e getta): 30 operatori, 10.950 giri e 54.750 visite, un anno, con tariffe individuali che cambiano: 4,3-4,8 secondi per i costi, 6,9 per tutti gli indicatori. Il limite è 15 secondi. `_molte()` in `statistiche_economia.py` serve a questo: senza, un anno con 5.475 giri superava il limite. Nessuna prova automatica lo protegge.

NOT_RUN: misura con molto carico insieme (ST-T31 completo, ondata 5); prova guidata con il titolare (L13, ondata 6); contrasto e audit WCAG (UX-TBD-12).

## Revisioni

- `/code-review high`: 4 rilievi. Corretti tre: le voci non attive non comparivano fra le tariffe; il testo prometteva il costo delle visite annullate; una data sbagliata non si poteva spostare. Il quarto è nei residui (tariffa di una persona ricavabile).
- `/security-review`, letta dall'autore senza sotto-revisori: nessun rilievo.
- `domain-architect` (DEC-26): 6 rilievi, nessun numero sbagliato e nessuna vulnerabilità. Corretti: prove su pause e giri riscritti, messaggio dopo una risposta persa, motivo del margine senza visite, causa dei dati mancanti, questo record. Il sesto (revisioni di tariffa usate) è precisato in DEC-199.
- `silent-failure-hunter`: 4 rilievi, tutti corretti.
- `pr-test-analyzer`: 6 rilievi. Accolti cinque; il sesto, una prova automatica di durata, è nei residui.
- `type-design-analyzer` non eseguito a parte.

## Da confermare con la firma di G-M10

- DEC-198: chi scrive le tariffe e come si corregge il passato.
- DEC-199: che cosa entra nel costo stimato e come si divide fra le visite.
- DEC-200: ricavi e margini, e che cosa resta fuori.

## Residui

- nessun costo effettivo: viaggi e attese veri non si misurano (TBD-STAT-03);
- la tariffa di una persona si può ricavare dai costi quando nel periodo lavora da sola, anche da una Direzione di una parte delle sedi, che dalle tariffe è esclusa (TBD-STAT-06, da chiudere prima dei dati reali);
- le tariffe valgono per tutta l'azienda: niente differenze per sede, mezzo, notte o festivi (TBD-STAT-05);
- i chilometri sono in linea d'aria finché manca un fornitore di mappe (TBD-25): il costo può essere più basso del vero;
- dopo un annullamento a mezzo già partito il costo di quel giro non si conosce, e si conta fra i dati mancanti;
- se allo stesso giro mancano sia una tariffa sia i chilometri, la pagina indica prima la tariffa;
- nessuna prova automatica sulla durata del calcolo di un anno: la misura va rifatta con ST-T31 (ondata 5);
- confronti e andamento nel tempo sono nell'ondata 4.
