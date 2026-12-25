# W-OPT-011 — record di M07 (ondata 5)

Record unico dell'ondata 5: W-ECO-001, W-ECO-002, W-ECO-003, W-OPT-011 e W-OPT-012.
Piano: DoR §8 ([01_DoR_M07.md](../01_DoR_M07.md)); decisioni DEC-133…135. Server, migrazione 0057 e hub in una sola PR.

## Che cosa cambia

Per una prestazione che si ripete il sistema cerca di mandare sempre la stessa persona. Lo fa anche se costa un po' di strada in più, ma non oltre 10 minuti in media per ogni visita ripetuta di quel giorno, e mai rinunciando a una visita o a una regola. Per le visite singole conta prima il costo, come prima.

Se per alcuni giorni i turni non ci sono ancora, quelle visite restano in attesa con il motivo «turni di quel giorno non ancora caricati». Quando i turni arrivano, il riesame prepara le proposte. Non conferma nulla da solo.

Nella proposta per la serie l'hub dice chi ci va e quante volte.

## Evidenze

| W | Dove si prova |
|---|---|
| W-ECO-001, W-ECO-002, W-ECO-003, W-OPT-011 | `backend/tests/test_motore_ricorrenze.py`: soglia esatta e oltre, singole, copertura, orario e mezzo, 120 casi casuali contro l'enumerazione completa |
| W-OPT-011 | `backend/tests/test_ricorrenze_api.py`: la storia conta per serie; una richiesta singola non la eredita |
| W-OPT-012 | `backend/tests/test_ricorrenze_api.py`: 30 giorni, conferma di 23, 7 in attesa, file Excel dei turni, proposte del riesame; `test_migrazione_0057.py` |
| Hub | `frontend/test/unit/pianificazione.test.tsx`, `urgenze.test.tsx` |

Una prova singola in più, non ripetuta in CI: 1600 altri casi casuali contro l'enumerazione completa, nessuna differenza.

Cinque prove già esistenti usavano una sede senza alcun turno per dire «nessun orario possibile». Con DEC-135 quel caso significa «turni mancanti»: ora la sede ha un operatore in turno senza la qualifica, e le verifiche sono rimaste quelle di prima.

## Revisioni

Revisione DEC-26 (`domain-architect`): nessun rilievo bloccante, 3 medi e 7 bassi.
- Corretti con una prova: in una squadra il sostituto dell'abituale cambiava ogni giorno; un giorno senza nessuno in turno, dentro il periodo di un file confermato, risultava «turni non caricati»; una seconda ricerca interrotta dal tempo prendeva il posto di una prima già completa; senza storia della serie la tolleranza si spendeva per chi aveva fatto un'altra prestazione; i rimedi sceglievano l'abituale in un modo diverso dalla ricerca.
- Corretti nei testi: il riesame automatico guarda 62 giorni; il motivo «turni non ancora caricati» non conta gli orari; la tolleranza è in comune fra le visite dello stesso gruppo.
- Dichiarati fra i residui: serie molto lunghe e visite già «per ora non pianificabili».

Seconda revisione (`code-reviewer`): nessun rilievo critico, 2 importanti e 2 minori, tutti corretti.
- Gli abituali di una squadra potevano essere due persone che non guidano: ora almeno una guida sempre.
- Cercando una visita sola, con qualifiche doppie o persone che non guidano, si perdevano operatori abituali disponibili: ora la squadra ne ha il numero massimo, confrontato con tutte le squadre possibili su 150 casi casuali.
- Commenti rimasti indietro e un parametro mai usato.

## Residui

- tolleranza di 10 unità provvisoria (TBD-07) e metrica della continuità provvisoria (TBD-06): il titolare può cambiarle;
- con molte combinazioni il confronto si fa col costo più basso trovato, non con un minimo dimostrato;
- il riesame periodico esamina una visita per volta, con la storia della serie, e guarda 62 giorni;
- una serie molto lunga (circa 180 giorni con 20 operatori) può esaurire il tempo: le visite ci sono tutte, ma alcune vanno a un sostituto anche se l'abituale poteva; con 62 giorni non succede;
- una visita già «per ora non pianificabile» resta tale finché non si trova un orario, anche se il motivo diventa la mancanza dei turni;
- la ricerca urgente non usa la tolleranza;
- un giorno con i turni caricati solo in parte conta come conosciuto: se nessuno può andare, la visita diventa «per ora non pianificabile» fino al riesame successivo;
- costi calcolati su tempi di viaggio finti (DEC-88, TBD-25).
