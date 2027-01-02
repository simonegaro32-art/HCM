# M07 — Report di gate G-M07

Data 2026-12-26 (Roma). Milestone M07 "Ottimizzazione avanzata". Baseline 1.1 integra. Riferimenti: HCM-15 §M07 (r.177-185, tabella r.485-511), indice di milestone [README.md](README.md), record in [pacchetti/](pacchetti/), DoR in [01_DoR_M07.md](01_DoR_M07.md), misure in [benchmark/](benchmark/README.md). Decisioni prese in M07: DEC-119…142 (`docs/DECISIONI.md`), scelte dall'agente su delega del titolare.

**Firmato dal titolare il 2027-01-02: PASS con residui** (§8). La prova guidata L13 non risulta superata: provando la demo il titolare ha trovato diverse cose da sistemare, non ancora elencate, che restano un residuo.

## 1. Pacchetti W (28 di 28)

REQ-OPT-002 è superato e non ha un pacchetto (HCM-15). Ogni PR è unita solo con `ci-ok` verde tramite `scripts/hcm_merge_pr.py`; per l'ondata 7 e questo report vale la stessa condizione. Ogni ondata ha avuto due revisioni indipendenti (`domain-architect`, poi `code-reviewer`).

| Ondata | W | Contenuto | PR | Implementazione | Verifica |
|---|---|---|---|---|---|
| 1 | W-OPT-007, 008, 009, 010 | Giri con più visite, margini, griglia, scelta a parità di slot, presentazione | #154 | IMPLEMENTED | PASS |
| 1, 4 | W-OPT-005 | Ordinaria che non sposta nessuno; urgente che può ritardare e lo dice | #154, #157 | IMPLEMENTED | PASS |
| 2 | W-OPT-013 | Tempi di viaggio per ora di partenza, validità, uso contato | #155 | IMPLEMENTED in parte | PASS per il calcolo; fornitore solo finto, navigazione nell'app in W-APP-004 |
| 2 | W-OPT-016 | Servizio dei viaggi fermo: nessuna conferma nuova, mai zero minuti | #155 | IMPLEMENTED | PASS |
| 3 | W-OPT-001, 003, 004, 015, W-ARC-006, W-ARC-018 | Ordine degli obiettivi, motore unico, tempi massimi ed esiti, solver OR-Tools, metodo scelto dal motore | #156 | IMPLEMENTED | PASS |
| 4 | W-URG-001, W-URG-002, W-TER-001, W-OPT-006 | Soglia del ritardo, approvazione, prima il territorio | #157 | IMPLEMENTED | PASS |
| 4, 6 | W-TER-002 | Territorio, sede, riorganizzazione | #157, #159 | IMPLEMENTED | PASS |
| 5 | W-ECO-001, 002, 003, W-OPT-011, W-OPT-012 | Continuità entro la tolleranza, orizzonti, turni mancanti | #158 | IMPLEMENTED | PASS |
| 6 | W-STA-004, W-STA-010, W-VEH-005, W-OPT-014, W-HUB-034 | Assenze, sostituzioni, guasti, ritardi, controlli programmati | #159 | IMPLEMENTED | PASS; segnalazioni dall'app in M08 |

Chiusa anche la parte di W-HUB-005 (M06) sulle proposte per più visite (#159).

## 2. Criteri del gate (HCM-15, §M07)

| Criterio | Evidenza | Esito |
|---|---|---|
| Soluzioni valide prima di essere mostrate | Ogni piano passa dal validatore della conferma (`test_motore.py`); nel benchmark un secondo controllo, scritto a parte, trova 0 violazioni in 1.205 misure, di cui 1.138 con un piano da controllare | PASS |
| Confronto con oracoli piccoli | 200 casi su 200 uguali all'ottimo trovato elencando tutto (`benchmark/oracolo.json`); in CI `test_motore_oracolo.py`, `test_giri_oracolo.py`, `test_motore_ricorrenze.py`, `test_urgenze.py` | PASS |
| Esiti di tempo scaduto distinti | Impossibile, dati mancanti e tempo finito danno tre esiti diversi in tutti i casi del benchmark e in `test_benchmark.py`; il tempo finito senza nessuna soluzione è provato in `test_motore.py`; un tempo scaduto non è mai un'impossibilità | PASS |
| Fino a tre scenari dove previsto | Assenze e guasti: da 1 a 3 scenari a confronto (`test_scenari.py`, `test_scenari_api.py`) | PASS |
| Costi e ritardi entro le regole | Ritardo urgente ammesso solo entro la soglia e approvato (`test_urgenze_api.py`); costo in più per la continuità entro la tolleranza (`test_motore_ricorrenze.py`). I valori sono provvisori | PASS sulle regole; valori da confermare |
| Nessuna modifica senza approvazione | Scenari, urgenze e ritardi cambiano solo con la conferma, tutto o niente (`test_scenari_api.py`); prova nel browser contro il server vero | PASS |
| Benchmark ripetibili con metriche e parametri | Stesso seme, stesso caso (impronta dei casi consegnati verificata in CI su tre classi); file con macchina, versioni, parametri, semi e commit | PASS |

## 3. Che cosa dicono le misure

Numeri e tabelle in [benchmark/README.md](benchmark/README.md).

**Dimostrano**, sui casi provati:
- nessuna delle regole controllate è violata, con nessun metodo (elenco in DoR §10.2; restano fuori le dotazioni, che sono un avviso);
- sui casi piccoli il motore trova davvero l'ottimo;
- una visita sola e un'urgenza hanno risposta in meno di mezzo secondo, anche passando dal server e dal database; una serie, nel solo motore, in meno di 2 secondi fino a 180 giorni con 20 operatori;
- sui casi mai usati per scegliere i limiti: nessuna violazione; servite tutte le 230 visite delle giornate da 8 e 15, tutte quelle delle serie, 210 su 211 di assenze e guasti.

**Non dimostrano**:
- che i piani grandi siano ottimi: sono confrontati col migliore *conosciuto*, non col migliore possibile;
- che 5 secondi bastino per pianificare un giorno intero da zero: con 60 visite nuove se ne servono 483 su 600 (DEC-142). Oggi nessuna funzione lo fa;
- che i tempi reggano con molti utenti insieme: una richiesta per volta, una macchina sola, nessuna rete. La prova di carico è di M11/M12;
- che i giri siano convenienti nella realtà: minuti di strada, costi e volumi sono inventati.

«Otto visite insieme» attraverso il server arriva a 5,7 secondi: sopra i 5 preliminari per uno slot, sotto i 15 per una riorganizzazione locale (REQ-ARC-019: obiettivi preliminari, non impegni).

## 4. Strategia di prova

| Livello | Evidenza | Esito |
|---|---|---|
| L02-L03 unità e proprietà | pytest del motore e delle regole, Vitest dell'hub | PASS |
| L04-L06 persistenza, contratto, integrazione | PostgreSQL vero, migrazioni 0053-0058 con RLS e ritorno indietro, OpenAPI, `compose-integration` | PASS |
| L07 browser | Prove simulate e prove contro il server vero (`hub-reale`), con assenza e scenari (UA-04), urgenza e serie | PASS |
| L09 matematica | Oracoli e benchmark, sezione 2 | PASS |
| L10 prestazioni | Tempi del motore e dell'API, una richiesta per volta | PASS come misura; carico, concorrenza e durata NOT_RUN |
| L12 sicurezza | Due aziende e due sedi sulle rotte nuove; revisioni DEC-26 | PASS nel perimetro; pentest in M11/M12 |
| L13 UAT | Guide di M06 e M07 | **NOT_RUN** |

## 5. Questioni aperte (TBD) indicate da HCM-15

| TBD | Oggi | Chi decide |
|---|---|---|
| TBD-01, TBD-08 ritardi e ricerca urgente | 30 minuti al massimo, territorio poi sede poi riorganizzazione (DEC-129…131, 140): provvisori | titolare |
| TBD-06 metrica della continuità | DEC-133: provvisoria | titolare |
| TBD-07 costi e tolleranza | DEC-120 e DEC-134: provvisori, su strade inventate | titolare, con tempi veri |
| TBD-14 intervalli dei veicoli | Regole di DEC-119 e DEC-125 p.4 (un mezzo per giro; secondo mezzo solo approvato) | titolare |
| TBD-18 margini e soglie | Per ogni sede nei parametri; 15 minuti di griglia e controllo del giorno prima alle 16 come da baseline | titolare |
| TBD-25 fornitore dei tempi di viaggio | Solo matrice finta. Google o altri costano: nulla è stato attivato | titolare (costi) |
| TBD-26 limiti del motore | DEC-127 e DEC-142: misurati, ancora provvisori | agente, su macchine e volumi reali |

Nessuna blocca M08. Tutte vanno chiuse prima di dati reali.

## 6. Residui principali

| # | Residuo | Owner | Quando |
|---|---|---|---|
| 1 | Prove guidate L13 di M06 e M07, firme di G-M06 e G-M07 | titolare | Appena può; il lavoro prosegue su sua richiesta |
| 2 | Tempi di viaggio veri e, con quelli, nuova misura di costi e tolleranza | titolare (costi), poi agente | Prima di dati reali |
| 3 | A giro partito le visite successive non si modificano né si annullano dall'hub; posizione vera delle squadre; avvisi agli operatori | agente | M08 |
| 4 | Pianificare un giorno intero da zero: tempo massimo più lungo da stabilire | agente | Quando nasce la funzione |
| 5 | Serie molto lunghe con tanta scelta: può finire il tempo e dare qualche visita a un sostituto (record W-OPT-011); non è successo nei casi misurati | agente | Con i limiti definitivi |
| 6 | Il riesame automatico guarda una visita per volta e non usa la riorganizzazione | agente | M08 o dopo |
| 7 | Carico, concorrenza e durata; contrasto AA e audit WCAG | agente | M11 |
| 8 | Residui di G-M06 ancora aperti: n.3-10 del suo report | come lì | come lì |

I residui minori stanno nei record delle ondate.

## 7. Esito proposto

**G-M07: PASS con residui**, condizionato alla prova guidata L13 senza difetti bloccanti. Se il titolare firma prima di farla, L13 resta un residuo NOT_RUN dichiarato.

Il passaggio di M07 **non** autorizza acquisti, servizi a pagamento, pubblicazioni, staging, dati reali o modifiche sostanziali (HCM-15).

## 8. Firma del titolare

**G-M07 PASS con residui**, firmato dal titolare il 2027-01-02 alle 10:17 (Roma) con «intanto ti firmo tutto», insieme agli altri gate in attesa (G-M06, G-M07, G-M08, G-M09 e G-M10).

Prima ha provato la demo e ha trovato diverse cose da sistemare. Non le ha ancora elencate e ha scelto di vederle a sviluppo finito: «io direi di farli alla fine finisci tutto e poi ne parliamo». Sono quindi un **residuo dichiarato**, la cui gravità non si conosce ancora, e la prova guidata L13 **non risulta superata**.

La firma vale per questo gate con i residui scritti sopra. Non vale per G-M11 e G-M12, che non ci sono ancora, e non autorizza rilascio, spese, staging, dati reali o durate di conservazione.
