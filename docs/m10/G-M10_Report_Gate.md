# M10 — Report di gate G-M10

Data 2027-01-02 (Roma). Milestone M10 "Reporting". Baseline 1.1 integra. Riferimenti: HCM-15 §M10 (r.219-229, tabella r.590-605), indice [README.md](README.md), record in [pacchetti/](pacchetti/), DoR in [01_DoR_M10.md](01_DoR_M10.md). Decisioni prese in M10: DEC-191…211 (`docs/DECISIONI.md`), scelte dall'agente su delega del titolare.

**Firmato dal titolare il 2027-01-02: PASS con residui** (§8). La prova guidata L13 non risulta superata: provando la demo il titolare ha trovato diverse cose da sistemare, non ancora elencate, che restano un residuo.

## 1. Requisiti (10 di 10)

Ogni PR è unita solo con `ci-ok` verde tramite `scripts/hcm_merge_pr.py`; per l'ondata 6 e questo report vale la stessa condizione. Ogni ondata ha avuto revisioni, con esiti nei record.

| Ondata | W | Contenuto | PR | Implementazione | Verifica |
|---|---|---|---|---|---|
| 1 | W-REP-001, 002, 006, 008, 009 (prima parte) | Indicatori sulle visite, solo per la Direzione | #174 | IMPLEMENTED | PASS |
| 2 | W-REP-003, 004 | Ore di operatori e mezzi, viaggi e chilometri previsti | #175 | IMPLEMENTED | PASS; l'uso dei mezzi in percentuale non si calcola (TBD-STAT-04) |
| 3 | W-REP-005 | Tariffe, costi, ricavi e margini stimati | #176 | IMPLEMENTED | PASS |
| 4 | W-REP-001, 006 (resto) | Pagina personale, confronti, andamento | #177 | IMPLEMENTED | PASS |
| 5 | W-REP-007, 009, 006 (resto) | Report PDF, Excel e CSV, calcoli lunghi, modelli | #178 | IMPLEMENTED | PASS |
| 6 | W-HUB-013, UA-10 | Esportazioni dell'ufficio, verifica integrata, guida | quella di questo report | IMPLEMENTED | PASS con `ci-ok` verde |

## 2. Criteri del gate (HCM-15, §M10)

| Criterio | Evidenza | Esito |
|---|---|---|
| Calcolo indipendente e casi numerici ripetibili | `test_statistiche_api.py`, `test_statistiche_risorse_api.py`, `test_statistiche_economia_api.py`: esempi del dizionario e calcolo a parte su fatti inventati | PASS |
| Un dato che manca non è zero | `test_statistiche_api.py`, `test_statistiche_file.py`: valore vuoto con il motivo, anche nei file | PASS |
| Stime ed effettivi distinti | `test_statistiche_risorse_api.py`, `test_statistiche_economia_api.py`: viaggi e chilometri effettivi «non misurati», costi sempre «stimati» | PASS |
| Nessuna classifica di persone | `test_statistiche_api.py`: il contratto non ha persone, obiettivi o classifiche; `hub.spec.ts` | PASS |
| Le urgenze non rallentano | `test_jobs.py`, `test_architettura.py`; misura a mano: urgenze entro 27 millisecondi (95 su 100) con e senza un report pesante | PASS nelle prove; la misura è di una macchina sola |
| Nessun numero fra aziende diverse | `test_statistiche_api.py`, `test_statistiche_confronti_api.py`, `test_isolamento_inventario.py` | PASS |

Strategia di prova chiesta da HCM-15:

| Prova | Evidenza | Esito |
|---|---|---|
| UA-10 | `hub.spec.ts`, tre prove contro il server vero | PASS automatica con `ci-ok` verde; col titolare NOT_RUN |
| Più qualifiche, squadre, sede temporanea, denominatore zero | `test_statistiche_api.py`, `test_statistiche_risorse_api.py`, `test_statistiche_confronti_api.py` | PASS |
| Esportazioni | `test_statistiche_file.py`, `test_statistiche_report_api.py`, `test_esportazioni_api.py`, `test_esportazioni_file.py` | PASS |
| L10 prestazioni | Misure a mano nei record W-REP-007 e W-HUB-013 | **Parziale**: nessuna prova automatica sulla durata |
| L11 resilienza | Guasti del database e della coda nelle prove dei report | PASS nelle prove |
| L12 sicurezza | Revisioni DEC-26 a ogni ondata | PASS nel perimetro; pentest in M11/M12 |
| L13 | [Guida](L13_Guida_Prova_M10.md) | **NOT_RUN** |

## 3. Che cosa non dimostrano queste prove

- I numeri sono giusti su fatti inventati: nessun confronto con i conti veri di un'azienda.
- I costi sono stime dalle tariffe e dal piano: non sono contabilità.
- I file non sono stati aperti con Microsoft Excel.
- Nessuna misura con molte aziende o con anni di dati su una macchina di produzione.

## 4. Scelte da confermare con la firma

Le ha prese l'agente su delega. Le prime cinque riguardano persone e dati riservati: vanno guardate prima di usare dati veri.

| Scelta | In breve |
|---|---|
| DEC-194 | Le statistiche le vede solo la Direzione, e non può delegarle |
| DEC-211 | L'ufficio esporta messaggi della sede e annunci, mai i messaggi individuali; più di 5 elenchi di persone in un'ora avvisano la Direzione |
| DEC-209 | L'ufficio può scaricare anche l'elenco dei pazienti; sul server non resta copia; citofono e note di casa non escono |
| DEC-195 | Come si contano le ore di chi lavora |
| DEC-198, DEC-199, DEC-200 | Tariffe, costi, ricavi e margini: sono stime, e dai costi si può ricavare la tariffa di una persona sola |
| DEC-192, DEC-193 | Come si contano le visite; un dato che manca non è mai zero |
| DEC-196, DEC-197 | Viaggi e chilometri veri non si misurano: ci sono solo quelli previsti |
| DEC-202, DEC-203 | Confronti fra sedi e periodi, senza giudizi di meglio o peggio |
| DEC-204, DEC-208, DEC-210 | Pagina, viste e modelli sono personali; niente parte da solo |
| DEC-205, DEC-206, DEC-207 | Un risultato resta un'ora; i calcoli lunghi aspettano; che cosa c'è nei file |

DEC-191 (ondate) e DEC-201 (test in 7 gruppi) sono organizzative.

## 5. Questioni aperte (TBD)

| TBD | Oggi | Chi decide |
|---|---|---|
| **TBD-STAT-04** orari in cui ogni mezzo si può usare | Non si registrano, quindi la percentuale di uso dei mezzi non si calcola | titolare |
| **TBD-STAT-06** numeri piccoli | Un giorno di una sede può mostrare una visita sola; dai costi si ricava la tariffa di una persona | titolare, con un consulente, **prima di dati reali** |
| TBD-11, TBD-13 conservazione | Niente si cancella; nessuna durata scelta | titolare, con un consulente, prima di dati reali |
| TBD-22 limiti e soglie | Provvisori: righe per file, avviso di esportazioni insolite | titolare |
| TBD-24 dizionario degli indicatori | Applicato con DEC-192…200, da validare | titolare |
| TBD-25 statistiche su chi lavora | Nessun numero per persona; valutazione di riservatezza da fare | titolare, con un consulente |
| TBD-STAT-08 tempi e coda | Limiti provvisori | agente, con le misure di M11 |

Nessuna blocca M11. TBD-STAT-06, TBD-11, TBD-13 e TBD-25 vanno chiuse prima di dati reali.

## 6. Residui principali

| # | Residuo | Owner | Quando |
|---|---|---|---|
| 1 | Prove guidate L13 di M06, M07, M08, M09 e M10; firme dei cinque gate | titolare | Appena può |
| 2 | Percentuale di uso dei mezzi | titolare, poi agente | Dopo la scelta su TBD-STAT-04 |
| 3 | Numeri piccoli e tariffa di una persona sola | titolare, poi agente | Prima di dati reali |
| 4 | Durate di conservazione e cancellazione, anche dei messaggi (residuo 3 di G-M09; la parte esportazione è chiusa) | titolare, poi agente | Prima di dati reali |
| 5 | Regole per custodire e cancellare i file scaricati | titolare | Prima di dati reali |
| 6 | Misure di durata automatiche e con molti dati | agente | M11 |
| 7 | Contrasto e audit WCAG, file in Microsoft Excel | agente | M11 |
| 8 | Aggiornare tre strumenti di costruzione dell'app (DEC-190) | agente | Dal 10 al 22 gennaio 2027 |
| 9 | Residui di G-M06, G-M07, G-M08 e G-M09 ancora aperti | come lì | come lì |

I residui minori stanno nei record delle ondate.

## 7. Esito proposto

**G-M10: PASS con residui**, condizionato a `ci-ok` verde della PR dell'ondata 6, alla prova guidata L13 senza difetti bloccanti e all'accettazione del residuo n.2. Se il titolare firma prima della prova, L13 resta un residuo NOT_RUN dichiarato.

Il passaggio di M10 **non** autorizza acquisti, servizi a pagamento, pubblicazioni, staging, dati reali o modifiche sostanziali (HCM-15).

## 8. Firma del titolare

**G-M10 PASS con residui**, firmato dal titolare il 2027-01-02 alle 10:17 (Roma) con «intanto ti firmo tutto», insieme agli altri gate in attesa (G-M06, G-M07, G-M08, G-M09 e G-M10).

Prima ha provato la demo e ha trovato diverse cose da sistemare. Non le ha ancora elencate e ha scelto di vederle a sviluppo finito: «io direi di farli alla fine finisci tutto e poi ne parliamo». Sono quindi un **residuo dichiarato**, la cui gravità non si conosce ancora, e la prova guidata L13 **non risulta superata**.

La firma vale per questo gate con i residui scritti sopra. Non vale per G-M11 e G-M12, che non ci sono ancora, e non autorizza rilascio, spese, staging, dati reali o durate di conservazione.
