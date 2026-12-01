# HCM-11 — Dizionario degli indicatori statistici

**Progetto:** HomeCare Management 2.0  
**Versione:** 1.0.0-draft  
**Data:** 29 novembre 2026  
**Stato:** specifica metodologica preliminare; da validare mediante dati sintetici e collaudo  
**Dipendenze:** HCM-01–10; successivi HCM-13 (tracciabilità), HCM-14 (testing).

## 1. Scopo, perimetro e fonti

Il reporting direzionale fornisce misure di domanda, erogazione operativa, logistica, capacità e costi diretti stimati. Non è cartella clinica, PAI, sistema di valutazione clinica, contabilità, fatturazione, elaborazione paghe, budgeting, simulatore di assunzioni o sistema di valutazione delle prestazioni individuali. Nessun target, classifica del personale o soglia di performance. Le soglie operative del motore di pianificazione restano un tema distinto.

La fonte normativa funzionale è HCM-02 v1.0.0-draft.2, §5.1 (REQ-REP-001–009), integrata da HCM-03 per le regole operative, HCM-04 per le autorizzazioni e la conservazione, HCM-05 e HCM-10 per la strategia di elaborazione, HCM-06 per le quantità del modello matematico, HCM-07 §§6–11 e 13 per le entità, HCM-08 API-015 per i contratti, HCM-09 §9 e FLOW-15 per l'interazione. Sono state consultate direttamente le sezioni pertinenti di HCM-02, HCM-03, HCM-04, HCM-06, HCM-07, HCM-08, HCM-09 e HCM-10; HCM-01 e HCM-05 sono dipendenze documentali richiamate, non oggetto di verifica integrale in questa revisione. La conversazione originale non è integralmente verificata: non attribuire alle singole formule l'approvazione storica delle funzionalità.

Le decisioni 5.1.1–5.1.9 stabiliscono **quali famiglie di indicatori** fornire e i confini funzionali. I denominatori, gli algoritmi di attribuzione e la granularità qui definiti sono formalizzazioni tecniche (D), non ulteriori decisioni aziendali. Gli aspetti marcati TBD sono condizioni da verificare prima di dichiarare disponibile il relativo indicatore. Nessun valore numerico di produzione è fissato dal presente documento.

## 2. Convenzioni comuni e contratto metodologico

**STAT-001 (V) — Accesso.** Solo Direzione/Admin dell'azienda, nelle sedi autorizzate; diritto non delegabile. L'amministrativo ordinario può accedere ai dati operativi nei limiti previsti, ma non a metriche, tassi, report direzionali, query, cache o esportazioni economiche. L'operatore non riceve statistiche neppure personali. Il gestore della piattaforma non ha accesso implicito ai dati aziendali. Nessun confronto interaziendale. REQ-REP-001, REQ-REP-006, REQ-SEC-001.

**STAT-002 (D) — Granularità.** Tutti i conteggi sono eseguiti su una chiave di fatto definita: richiesta, occorrenza, visita, persona-intervallo, veicolo-intervallo, tratta o evento. Non contare righe di join, revisioni, posti professionali, tentativi di pianificazione o messaggi come visite. Separare fatto operativo e disponibilità. Il periodo dei fatti è [inizio, fine), nel calendario della sede (Europe/Rome per le sedi italiane); timestamp normalizzati in UTC, confini convertiti server-side. Le durate sono differenze di istanti e non di orari locali testuali; i giorni di cambio ora legale sono corretti senza assumere 24 ore. Gli intervalli che attraversano i confini vengono ritagliati secondo la metrica.

**STAT-003 (D) — As-of e coorti.** Ogni query usa un riferimento `data_as_of` e un insieme coerente di fatti autorizzati. Per le misure di volume distinguere coorte di ingresso (intake), coorte di domanda (data obiettivo dell'occorrenza), coorte di appuntamento (orario concordato), coorte di esecuzione (inizio effettivo) e coorte di esito (evento finale). Non sommare coorti diverse in uno stesso rapporto. I report di esito per appuntamento usano l'accordo valido alla chiusura dell'esito o, se non chiuso, al cut-off; se la data concordata è stata modificata prima della chiusura, l'attribuzione può cambiare, con revisione documentata. Le statistiche di flusso per evento, ove indicate, usano il relativo istante. Il riferimento storico non è l'ETA corrente. Non promettere la ricostruzione di una fotografia passata se dati, revisioni o permessi non la consentono.

**STAT-004 (D) — Null e qualità.** `0` significa un valore osservato o derivato con certezza pari a zero; `null` significa assenza di valore computabile, non applicabilità o indisponibilità lecita. Denominatore zero → `null` (non applicabile); valori mancanti → non imputare zero. Rapporto parziale su sottoinsieme noto solo se esplicitamente etichettato, con numerosità valida/attesa e motivo; nessuna estrapolazione al totale. Stati concettuali: `complete`, `partial`, `unavailable`, `not_applicable`; motivi distinti `missing_data`, `not_authorized`, `not_measured`, `not_retainable`, `invalid_data`, `zero_denominator`, `pending_outcome`, `insufficient_coverage`. I nomi wire sono da armonizzare con HCM-08. Nessuna soglia arbitraria di copertura minima: TBD-STAT-03. Le somme parziali riportano il sottototale noto, non un totale completo.

**STAT-005 (D) — Basi di osservazione.** `planned` = piano confermato con revisione esplicita; `actual` = dato osservato/registrato validamente; `estimated` = stima documentata. Non presentare una stima come misurazione. `actual` non implica una misura perfetta: indicare sorgente e qualità, in particolare telemetria GPS aggregata. Gli orari concordati, stimati ed effettivi non si sovrascrivono (CON-01). Per lo scostamento piano/realtà confrontare la revisione valida prima dell'esecuzione, non un piano riscritto dopo. Se non ricostruibile, valore mancante. L'esposizione del valore assoluto, del confronto e della qualità usa sempre la stessa base. REQ-SCH-001, REQ-SCH-002, REQ-SCH-003.

**STAT-006 (D) — Aggregazione e filtri.** Per somme additive aggregare fatti disgiunti; per medie e percentuali sommare numeratori e denominatori, poi dividere; per conteggi distinti unire gli insiemi delle chiavi; per misure di confronto ricostruire il perimetro comparabile. La query valida lato server l'allowlist dei filtri per ogni metrica. Base comune: periodo, una/più/tutte le sedi autorizzate; dove pertinente servizio, priorità, esito, qualifica, motivo. Non offrire raggruppamento per singolo operatore per confronto o ranking; tasso individuale di costo è un input riservato, non una dimensione di performance. Per periodo corrente indicare parziale/in corso, senza confrontare automaticamente un mese incompleto con uno intero. Esportazione e UI condividono la stessa definizione.

**STAT-007 (D) — Unità.** Calcolo su secondi, metri, importi decimali e valute coerenti; conversione in ore/minuti/km/percentuali alla proiezione. Arrotondare in presentazione, non prima dell'aggregazione. Importi stimati espressi in EUR per il perimetro italiano; non sommare valute diverse e non introdurre cambio valuta non richiesto. Per variazioni percentuali fra periodi il denominatore è il valore del periodo base; se zero, variazione relativa non applicabile; differenza in punti percentuali per due tassi. Distinguere persone-ora, veicoli-ora e visite-ora.

## 3. Fatti e fonti dati logiche

Le fonti seguenti sono entità HCM-07; le relazioni e gli attributi fisici restano da realizzare. Dove non esiste una misura storica sufficiente, non fingere che la presenza del nome di una tabella costituisca disponibilità del dato.

| Alias | Grana | Fonte logica e regola |
|---|---|---|
| F-RQ | richiesta | `service_request`: intake, priorità, sede attribuita al momento dell'ingresso; `request_transfer` per trasferimenti. |
| F-OC | occorrenza | `occurrence`, `request_line`, `recurrence_revision`, `occurrence_role_slot`: domanda distinta, data/finestra e revisioni. Escludere bozze, duplicazioni tecniche e occorrenze mai autorizzate; ricorrenze non ancora generate possono impedire una misura completa. |
| F-V | visita | `visit`, `visit_agreement_revision`, `visit_plan_revision`, `visit_feasibility_current`: accordo, piano e fattibilità distinti; una visita con più assegnazioni resta una. |
| F-X | esecuzione | `visit_execution` attiva, `visit_execution_event`, `visit_execution_correction`, `visit_reopen_event`: fatti effettivi validi, tempi corretti, motivo e risultato. |
| F-P | percorso pianificato | `route_block`, `route_stop`, `route_leg`, `operator_commitment`, `vehicle_commitment`, `route_block_member`: revisione di piano selezionata, non tutte le versioni. |
| F-L | misura logistica | `logistics_measure`: fatto per mezzo/blocco/visita/periodo, kind, value, basis, quality, metodologia; eventuali `vehicle_operational_event` verificabili. |
| F-H | capacità persone | `shift_revision`, `shift_segment`, `operator_unavailability`, `operator_site_assignment`, `operator_qualification`: intervalli effettivi e qualifiche al periodo pertinente. |
| F-M | capacità mezzi | `vehicle`, `vehicle_unavailability`, `vehicle_commitment`, eventuale dato temporale sull'orario operativo del mezzo. Non usare indisponibilità o stato corrente come prova di interi giorni passati. |
| F-C | costo | `economic_rate_revision`: costo orario, costo km e ricavo unitario facoltativo con efficacia storica. |
| F-R | revisione e report | `operational_history_event`, `report_run`, `export_template`, `dashboard_preference`, `anonymous_statistics`: tracciabilità e configurazioni, non nuove fonti di attività. |

Le query su queste fonti rispettano RLS, scope di sede, revisione e retention. L'accesso a dati personali identificabili è minimizzato; i risultati direzionali aggregati non richiedono recapiti, note operative testuali, messaggi, coordinate o cartelle cliniche.

## 4. Insiemi e formule di base

Per periodo P e scope S, indicare con O(P) l'insieme delle occorrenze valide con data obiettivo nel periodo; V(P) le visite distinte con accordo attribuito al periodo secondo STAT-003. Vc, Va, Vi, Vn sono sottoinsiemi di V con esito corrente valido rispettivamente completata, annullata, interrotta e non eseguita; Vo è l'insieme residuo aperto. L'insieme O è distinto da V: una ricorrenza può generare più occorrenze, una occorrenza può avere più tentativi di recupero ma non più di una visita corrente impegnante. Un tentativo non riuscito non va cancellato quando si recupera l'occorrenza. Una riapertura di una visita erroneamente completata invalida il precedente esito; la medesima visita non è due visite. Per le percentuali di domanda si deduplicano le occorrenze, non i tentativi.

Definire C(P) come sottoinsieme di O(P) con almeno una conferma valida o un'esecuzione legittimamente originata da conferma, esclusa la domanda soltanto annullata senza copertura sostitutiva. Definire E(P) come sottoinsieme di O(P) con almeno un completamento valido. L'eventuale recupero successivo al periodo resta attribuito alla coorte di domanda al cut-off, non al periodo di esecuzione. Rappresentare separatamente occorrenze ancora aperte e cancellate: il denominatore di domanda è la domanda autorizzata generata e osservabile (incluse quelle poi annullate), con motivi separati. Le regole di revisione/cessazione che rimuovono occorrenze non ancora dovute richiedono semantica storica chiara; vedi TBD-STAT-01. Questa scelta non giudica appropriatezza clinica.

Per v con orari effettivi validi: ritardo d(v)=max(0, inizio_effettivo − inizio_concordato), anticipo a(v)=max(0, inizio_concordato − inizio_effettivo). La puntualità è definita rispetto all'inizio concordato (non arrivo, ETA o slot di 15 min). Base metodologica proposta: inizio non successivo all'accordo; gli eventuali anticipi vanno segnalati separatamente e non sono automaticamente approvazione operativa. Non introdurre tolleranze di performance o riutilizzare i limiti urgenti. Per durata t(v)=fine_effettiva − inizio_effettivo, con eventi validi e cronologia verificata. Per differenze confrontare t(v) con durata concordata della revisione pertinente. Per ogni rapporto denominatore non nullo; mancanza di inizio esclude dal sottoinsieme misurabile e riduce la copertura.

## 5. Catalogo KPI — domanda, appuntamenti, esiti (REQ-REP-002)

Le righe sono indicatori con ID stabili; i nomi non sono ancora i testi definitivi della UI. P = periodo, S = sedi, filtro servizio/priorità/esito solo se coerente con grana. `\|X\|` è cardinalità di chiavi distinte. I numeri di conteggio possono essere zero soltanto se la fonte della coorte è completa.

| ID | Indicatore e formula | Unità / coorte | Fonte e limiti |
|---|---|---|---|
| KPI-VIS-01 | Richieste ricevute = count distinct request_id con intake in P. | richieste; ingresso | F-RQ; una richiesta multi-prestazione vale una. |
| KPI-VIS-02 | Prestazioni richieste = \|O(P)\|. | occorrenze; domanda | F-OC; includere pendenti e annullate successive, escludere bozze/duplicati tecnici; indicare copertura generazione. |
| KPI-VIS-03 | Visite pianificate/confermate = \|V(P)\|, con conferma legittima. | visite; appuntamento | F-V; include visite poi chiuse; distinguere capacità attiva da volume storico. Non conta proposte. |
| KPI-VIS-04 | Visite completate = \|Vc\|. | visite; appuntamento | F-X; esito valido alla data as-of; riaperta non completata. |
| KPI-VIS-05 | Visite annullate = \|Va\|. | visite; appuntamento | F-V/X; include motivo noto, non annulla domanda retroattivamente. |
| KPI-VIS-06 | Visite interrotte = \|Vi\|. | visite; appuntamento | F-X; iniziate e non completate; non automaticamente recuperate. |
| KPI-VIS-07 | Visite non eseguite = \|Vn\|. | visite; appuntamento | F-X; non iniziate, motivo strutturato. |
| KPI-VIS-08 | Visite aperte = \|Vo\| = \|V\| − \|Vc ∪ Va ∪ Vi ∪ Vn\|. | visite; appuntamento | F-V/X; disaggregazione confermata/in corso dove possibile; non chiamare fallite. |
| KPI-VIS-09 | Tasso di completamento degli esiti chiusi = 100 × \|Vc\| / (\|Vc\|+\|Va\|+\|Vi\|+\|Vn\|). | %; appuntamento | F-V/X; indicare esiti aperti e copertura. Non esclude annullate dal denominatore. |
| KPI-VIS-10 | Tasso soddisfacimento domanda = 100 × \|E(P)\| / \|O(P)\|. | %; domanda | F-OC/X; dedup recuperi; include aperte nel denominatore e label coorte as-of. |
| KPI-VIS-11 | Tasso copertura di pianificazione = 100 × \|C(P)\| / \|O(P)\|. | %; domanda | F-OC/V; solo conferme valide, non proposte. |
| KPI-VIS-12 | Puntualità di inizio = 100 × n(inizio effettivo ≤ concordato) / n(inizi misurabili). | %; appuntamento | F-V/X; conteggia inizi validi anche di interrotte; esclude visite mai iniziate e mancanti, mostra copertura. |
| KPI-VIS-13 | Ritardo medio di inizio = sum d(v) / n(inizi misurabili). | min; appuntamento | F-V/X; include zero; non media dei soli ritardi. |
| KPI-VIS-14 | Visite con ritardo = n(d(v)>0); tasso = 100 × n(d>0)/n(inizi misurabili). | visite e %; appuntamento | F-V/X; ritardo effettivo non ETA. |
| KPI-VIS-15 | Anticipi = n(a(v)>0); anticipo medio fra inizi misurabili = sum a/n. | visite e min; appuntamento | F-V/X; dettaglio metodologico della puntualità, non autorizza anticipo. |
| KPI-VIS-16 | Durata media effettiva = sum t(v) / n(completate con t valido). | min; appuntamento | F-X; interrotte escluse dalla media dei completamenti, durata parziale separata nel dettaglio esiti. |
| KPI-VIS-17 | Scostamento medio durata = sum (t(v)−durata concordata(v))/n(coppie valide). | min con segno; appuntamento | F-V/X; completate; deviazione nulla non prova assenza di dispersione. |
| KPI-VIS-18 | Attesa per soddisfacimento = mean(primo inizio valido della visita completata − intake richiesta) sulle occorrenze completate, in P per coorte domanda. | ore/giorni | F-RQ/OC/X; distinta dall'attesa operativa del personale; nelle ricorrenze comprende l'attesa programmata. Filtrare ordinaria/urgente e singola/ricorrente quando disponibile; non interpretare come ritardo. |
| KPI-VIS-19 | Distribuzione motivi esito = count distinct visit_id per outcome e reason_code; quota sul totale del relativo esito. | visite e %; appuntamento | F-X/V; categoria non classificato distinta; non analizzare note cliniche/chat. |
| KPI-VIS-20 | Urgenze richieste e soddisfatte = \|O_u(P)\| e \|E_u(P)\|; quota = 100 × \|E_u\|/\|O_u\|. | occorrenze e %; domanda | F-RQ/OC/X; priorità storica pertinente, non urgenza chat. |
| KPI-VIS-21 | Tempo risposta urgenze = mean(primo inizio valido della visita completata − intake) per E_u(P). | min; domanda | F-RQ/X; esplicita base completate; pendenti separate. Non è un SLA né un indicatore clinico. |
| KPI-VIS-22 | Continuità operatore–paziente nelle ricorrenze = 100 × posti professionali con medesimo operatore rispetto al precedente completamento comparabile / posti comparabili. | %; appuntamento | F-OC/V/X; regola di matching §5.1, nessun ranking individuale. |

Per leggibilità, i caratteri `|` all'interno delle espressioni matematiche della tabella vanno letti come cardinalità, non separatori di colonna. La tabella viene resa con delimitatori Markdown opportunamente escapati.

### 5.1 Continuità e urgenze

La continuità in KPI-VIS-22 misura una proprietà dei programmi ricorrenti, non il grado di bravura degli operatori. Il confronto usa coppie consecutive di completamenti della stessa regola/linea di ricorrenza e dello stesso paziente, ordinate per inizio effettivo. Il precedente può appartenere a un periodo anteriore a P, purché lecito e disponibile. La prima visita non ha precedente: non entra nel denominatore. Per visita multiprofessionale, confrontare multinsiemi di operatori per qualifica richiesta: per ogni qualifica q, numeratore = dimensione dell'intersezione dei due insiemi di assegnati effettivi q; denominatore = numero di posti comparabili (minimo dei due conteggi per q). Aggiunte/rimozioni sono evidenziate nella qualità; non creare matching fra qualifiche diverse. Se non è possibile verificare chi ha eseguito, calcolare eventualmente la continuità **pianificata** separata, non attribuirla come effettiva. Se la regola di assegnazione degli eventi multioperatore non è conclusa, la metrica resta non disponibile per quel sottoinsieme (TBD-STAT-02). Il criterio del solver è distinto: non usare il KPI come una nuova soglia del modello HCM-06.

Per urgenze conservare priorità e data d'ingresso pertinenti. Una urgenza è una richiesta di pianificazione, non un messaggio urgente in chat. Gli effetti sulle altre visite rimangono misurati da ritardo/inizio, e non giustificano una nuova statistica di valutazione di chi ha approvato. Le occorrenze urgenti non completate sono comprese nella quota di domanda e mostrate come aperte/chiuse senza successo; nessun tempo di risposta inventato per un caso pendente.

## 6. Catalogo KPI — logistica (REQ-REP-003)

**STAT-008 (V/D) — Origine e minimizzazione.** La distanza pianificata proviene da F-P e da misure lecite già disponibili. Quella effettiva è una misura aggregata di mezzo da F-L, non la differenza di coordinate GPS a posteriori. Non richiedere nuove chiamate Google a fini statistici, né costruire uno storico di traiettorie. Lo smartphone non è sorgente di monitoraggio continuo. Il veicolo può avere più passeggeri e non identifica necessariamente la posizione di una persona. Usare GPS solo dopo le verifiche di liceità/autorizzazione, e conservare esclusivamente aggregati consentiti. Se il provider conserva dati in modo incompatibile, non attivare la raccolta per questa finalità. REQ-SEC-010, REQ-OPT-013.

Definire K = km veicolo; T_v = ore veicolo in viaggio; T_p = ore-persona in viaggio (solo se membri e intervalli noti); W = ore-persona di inattività operativa nel giro (non pausa); S_p = ore-persona di servizio. Una visita con due operatori per 30 minuti conta 30 minuti visita, 60 minuti persona; due persone sulla stessa tratta non raddoppiano K o T_v. I ritorni in sede sono arrivi a sede distinta da stop paziente, con distinzione finale/intermedio per blocco; un ritorno non si deduce dal solo ETA. Per i fatti che attraversano P, ritagliare tempi con intersezione; distanze aggregabili solo con misurazioni allineate o metodo esplicito, non ripartire per tempo presupponendo velocità costante.

| ID | Indicatore e formula | Unità | Fonte / condizioni |
|---|---|---|---|
| KPI-LOG-01 | Distanza percorsa prevista/effettiva = sum K. | km veicolo | F-P/F-L; tratte uniche, ritorni inclusi. |
| KPI-LOG-02 | Tempo viaggio previsto/effettivo = sum T_v. | ore veicolo | F-P/F-L; nominale separato da buffer. |
| KPI-LOG-03 | Tempo viaggio personale = sum T_p. | ore-persona | F-P/F-L più membership; base effettiva solo se verificabile. |
| KPI-LOG-04 | Inattività operativa = sum W. | ore-persona | F-P/F-L; esclusione pause, viaggio, servizio; attesa in sede nel giro inclusa. |
| KPI-LOG-05 | Rientri in sede = count distinct ritorno valido. | rientri | F-P/F-L o evento verificato; intermedio/finale. |
| KPI-LOG-06 | Rapporto viaggio/servizio = 100 × T_p/S_p. | % (può superare 100) | stessa base e stessi intervalli di persona; non usare T_v/S_p. |
| KPI-LOG-07 | Scostamento km = sum(K_eff − K_pian) su coppie comparabili. | km con segno | F-P/F-L; copertura abbinamenti; differenza positiva = più km. |
| KPI-LOG-08 | Scostamento tempo viaggio = sum(T_v_eff−T_v_pian) su coppie comparabili. | ore veicolo | F-P/F-L; buffer non tempo nominale, specificare. |
| KPI-LOG-09 | Scostamento inattività = sum(W_eff−W_pian) su coppie comparabili. | ore-persona | F-P/F-L; no sottrazione di serie disallineate. |
| KPI-LOG-10 | Costo logistico diretto medio per visita completata = quota costi viaggio personale + km + attesa allocati ai completamenti / numero completamenti con tutte le componenti valide. | EUR/visita | F-P/F-L/F-C; metodo §8; etichetta stimato; costi tentativi non riusciti separati. |

Non equiparare tempo non occupato da visite a inattività effettiva. I buchi fuori giro, pause e periodi senza osservazione sono distinti; KPI-LOG-04 misura l'attesa operativa nel giro, non il residuo dell'intero turno. Il buffer è una riserva prudenziale di pianificazione, non tempo di guida misurato e non automaticamente costo effettivo. Nel piano, classificare ogni segmento una sola volta (servizio, viaggio nominale, attesa, buffer/riserva, altra occupazione), in coerenza con HCM-06. Un indicatore di scostamento non sottrae il totale di due campioni differenti. La metodologia della misura effettiva GPS, intervalli mancanti, eventi di rientro e attese è TBD-STAT-03; il database HCM-07 non garantisce oggi tali misure, né è giustificato raccogliere ulteriori dati personali solo per completare un grafico.

## 7. Catalogo KPI — capacità e impiego delle risorse (REQ-REP-004)

**STAT-009 (D) — Capacità temporale.** Per ogni operatore o, disponibilità D_o = durata dell'unione dei segmenti di lavoro validi intersecati con P e con la sede effettiva, meno pause e indisponibilità. Non sottrarre gli impegni dalla capacità. Per ogni mezzo m, D_m = finestra di operatività autorizzata intersecata con P, meno guasti, manutenzioni e preparazioni. La finestra del mezzo deve essere storicamente conoscibile; altrimenti denominatore non disponibile. L'impegno pianificato I_x = unione degli intervalli correnti confermati della risorsa x, incluso viaggio, attesa impegnante, servizio e rientro; distinguere I_in = I∩D e I_out = I\D. Le sovrapposizioni di impegni sono anomalie, non ore additive. La distinzione CON-03 permette I_out >0 senza rendere la disponibilità negativa. Residuo R = D − I_in. Per misure effettive usare intervalli effettivamente osservabili: impegno effettivo non è identico a pianificato; le ore di straordinario/overrun osservate restano anomalie operative, non ore contrattuali aggiunte alla capacità.

**STAT-010 (D) — Multiqualifica.** Per categoria q, capacità potenziale D_q = tempo disponibile degli operatori in possesso della qualifica q alla data del segmento. I_q = tempo impegnato con attribuzione a q secondo posto della visita, e per i blocchi di viaggio condivisi secondo la regola documentata §8 (solo se qualifiche contestuali identificabili). Un singolo operatore multiqualifica può essere idoneo per più q; le D_q sono insiemi sovrapposti, non ripartizioni. La saturazione potenziale per q non rappresenta riserva indipendente: calcolare il totale aziendale dall'unione persone-intervalli, mai sommare D_q o le percentuali. In alternativa alla misura temporale, il carico per q in ore servizio è una metrica esplicitamente distinta, basata sui posti realmente coperti. Nessuna assegnazione di una qualifica primaria inventata. I periodi di qualifica o sede mancanti escludono il dettaglio interessato con segnalazione della copertura.

| ID | Indicatore e formula | Unità | Fonti / regola |
|---|---|---|---|
| KPI-RIS-01 | Operatori con capacità = count distinct o con D_o>0. | persone | F-H; trasferiti una sola volta nel totale. |
| KPI-RIS-02 | Ore lavorabili = sum D_o. | ore-persona | F-H; esclusione pause/assenze. |
| KPI-RIS-03 | Ore impegnate pianificate = sum I_o. | ore-persona | F-P; anche fuori disponibilità, esporre componente fuori. |
| KPI-RIS-04 | Ore residue pianificabili teoriche = sum(D_o − I_in,o). | ore-persona | F-H/P; non equivale a slot prenotabile, serve verifica viaggio e qualifiche. |
| KPI-RIS-05 | Utilizzo pianificato = 100 × sum I_in,o / sum D_o. | % | F-H/P; massimo 100 per definizione, anomalie fuori separatamente. |
| KPI-RIS-06 | Ore effettivamente impegnate osservabili e utilizzo = sum I_eff e 100 × sum(I_eff∩D)/sum D comparabile. | ore-persona e % | F-X/L/H; non stimare da sola durata visita; se copertura insufficiente non disponibile. |
| KPI-RIS-07 | Carico di servizio = sum ore-persona di servizio per qualifica del posto coperto. | ore-persona | F-OC/P/X; planned/actual separati; non contare una persona due volte nella stessa visita. |
| KPI-RIS-08 | Saturazione potenziale per qualifica = 100 × I_in,q/D_q. | % | F-H/P; denominatori non additivi, attribuzione viaggio/attesa §8, mostra copertura. |
| KPI-RIS-09 | Mezzi disponibili = count distinct m con D_m>0. | mezzi | F-M; capacità non desunta da conteggio anagrafico. |
| KPI-RIS-10 | Ore mezzi disponibili = sum D_m. | ore-veicolo | F-M; finestra e indisponibilità storiche. |
| KPI-RIS-11 | Ore mezzi impegnati = sum I_m; residuo = sum(D_m−I_in,m). | ore-veicolo | F-P/M; equipaggi non moltiplicano occupazione. |
| KPI-RIS-12 | Utilizzo veicoli pianificato/effettivo = 100 × sum I_in,m/sum D_m comparabile. | % | F-P/L/M; effettivo solo con fonte idonea. |
| KPI-RIS-13 | Impegno fuori disponibilità = sum I_out separato per persona e mezzo. | ore-persona / ore-veicolo | F-P/H/M o F-L/X per realtà; controllo metodologico, non KPI di valutazione individuale. |

Le tendenze utilizzano bucket di periodo e medesima versione del dizionario; non fanno previsioni. Un buco di 60 minuti nel turno può non contenere alcuna visita fattibile: non convertire ore residue in numero di slot teoricamente vendibili. Nessun confronto di produttività fra dipendenti, né analisi su assunzioni. La distribuzione aggregata per qualifica è ammessa solo senza disclosure in celle molto piccole secondo §10.

## 8. Catalogo KPI — economia diretta (REQ-REP-005)

**STAT-011 (V/D) — Natura economica.** Tutti i costi e i ricavi sono stime dirette basate su quantità operative e parametri configurati, non importi risultanti da cedolini, fatture o scritture contabili. Il costo del personale è un costo orario di riferimento, non la retribuzione del dipendente; non definire componenti fiscali o contributive per ricostruire stipendi. Direzione può configurare il costo orario per qualifica ed eventualmente individuale, costo chilometrico e ricavo unitario facoltativo per prestazione. Non introdurre costi fissi di struttura, ammortamenti, imposte o allocazioni contabili avanzate. I pesi di ottimizzazione HCM-06, compresa la penalità P, non sono costi diretti del reporting.

### 8.1 Tassi storici e classificazione dei tempi

Per un segmento e appartenente alla persona o, con intervallo [a,b), definire h_e = durata in ore della parte pertinente al periodo; r_e = costo orario efficace per l'intervallo. Se un tasso individuale applicabile è disponibile, esso prevale sul tasso per qualifica contestuale; altrimenti usare il tasso per la qualifica del posto effettivamente assegnato. Il tasso individuale è un input riservato, non un campo restituito come classifica. Se nessun tasso applicabile è disponibile, non inferirlo da un'altra persona o da uno stipendio medio. Lo stesso criterio vale per costo km e ricavo unitario nella rispettiva categoria. Spezzare i segmenti al cambio di tasso, sede e periodo; se la validità decorre da una data locale, normalizzare coerentemente con STAT-002. In caso di ambiguità fra tassi storici, errore dati e non scelta arbitraria. Conservare riferimento alla revisione usata e non sostituire quella storica con l'ultima tariffa corrente. Modifiche retroattive richiedono un procedimento di rettifica documentata, non automatico.

Per le attività di servizio il posto professionale determina q. Per viaggio/attesa che precedono o seguono una visita, e non hanno una qualifica contestuale univoca, attribuire il segmento alle visite del medesimo blocco/persona secondo la regola di allocazione §8.2, e applicare i relativi costi orari per quota. Se non vi è nessun destinatario valido e manca il tasso individuale o una qualifica contestuale documentata, il costo del segmento resta mancante: non scegliere la qualifica più cara o economica. Conservare sempre il totale fisico ore indipendentemente dal costo. La saturazione potenziale per qualifica usa lo stesso criterio di attribuzione (quote di tempo, non quote monetarie). Le ore attribuite a una qualifica non possono eccedere le ore della persona interessata.

Sia E_S l'insieme disgiunto dei segmenti di servizio, E_T dei viaggi del personale ed E_W dell'attesa operativa. E_B è l'eventuale buffer/riserva pianificata e non equivale a viaggio reale. Le pause e i buchi fuori giro non appartengono a E_W. La classificazione deve essere mutuamente esclusiva. Il costo diretto del giro è:

- C_servizio = Σ_{e∈E_S} h_e r_e;
- C_viaggio_personale = Σ_{e∈E_T} h_e r_e;
- C_attesa = Σ_{e∈E_W} h_e r_e;
- C_km = Σ_{l} km_l k_l, dove k_l è il costo EUR/km efficace e l una tratta di veicolo distinta;
- C_tot = C_servizio + C_viaggio_personale + C_attesa + C_km.

Per la base pianificata rendere visibile l'eventuale costo prudenziale di riserva C_buffer in un dettaglio separato, non sommato di default nel costo diretto nominale. Le quantità effettive possono generare una stima economica basata su fatti reali; anche in quel caso il denaro non è costo contabilizzato. Inattività non osservabile o viaggio effettivo senza misura impediscono un costo effettivo completo. Nessun fallback silenzioso alle distanze pianificate. Un costo orario parametrico pari a zero esplicitamente autorizzato è diverso da parametro assente.

### 8.2 Attribuzione dei costi condivisi a visita e prestazione

Il totale del giro è calcolato prima dell'allocazione. Per distribuire costi comuni senza doppio conteggio, adotto la seguente convenzione tecnica preliminare (D), da validare con gli esempi di prova; non modifica le assegnazioni di pianificazione.

1. Il costo di servizio individuale è assegnato alla visita cui il segmento appartiene direttamente, indipendentemente dall'esito. Una visita multiprofessionale riceve il costo di tutti i professionisti, ma il conteggio della visita e l'eventuale ricavo restano unici.
2. Per ogni persona nel blocco, i suoi segmenti viaggio/attesa sono attribuiti ai tentativi di visita pertinenti a quella persona, proporzionalmente alla durata concordata di ciascun posto da lei coperto nel blocco. I pesi sono positivi e normalizzati; per un solo tentativo tutto il costo gli è attribuito. La durata concordata è usata come peso allocativo anche per non eseguite, non come prova di tempo effettivo. Il costo effettivo è determinato solo dalle quantità realmente misurate. Se i tentativi non sono ricostruibili, il costo resta non attribuito.
3. Per ogni veicolo nel blocco, la distanza/costo chilometrico è assegnata una sola volta ai tentativi distinti serviti da quel mezzo, proporzionalmente alla durata concordata della visita (non al numero di passeggeri). Due mezzi che concorrono a una visita attribuiscono ciascuno la propria quota. Un rientro senza altra visita fa parte del costo del blocco; un blocco privo di visite mantiene costi non attribuiti.
4. Per i segmenti a cavallo dei periodi o delle sedi, la quota economica conserva il periodo e la sede del fatto di costo; l'aggregazione per visita utilizza una vista separata per coorte di appuntamento. Non sommare i due prospetti come se fossero fatti distinti; il confronto fra costo per periodo operativo e margine per coorte può legittimamente divergere ai confini. Conservare le regole di attribuzione e la versione del dizionario; non archiviare tragitti o coordinate personali per sostenere l'allocazione.
5. Il costo di visita è la somma delle quote che la riguardano. I costi di non eseguite, interrotte, annullate con viaggio già svolto o altri tentativi improduttivi non scompaiono, ma non gonfiano il denominatore dei completamenti. Il margine di servizio su completamenti è separato dal costo di tentativi non produttivi e dai residui non attribuiti. Se si presenta un margine diretto complessivo, tutti i costi di servizio del perimetro noto devono essere inclusi, con qualità e perimetro coerenti.

Questa convenzione è semplice e conservativa e non pretende di misurare il costo marginale causale di una singola visita. Per ogni componente e blocco deve valere l'invariante: somma quote attribuite + residuo non attribuito = totale noto della componente. L'attribuzione non può far sembrare noto un totale mancante. Per rendere esplicita la differenza, il costo medio delle sole visite completate non è denominato costo totale aziendale per visita se omette tentativi e residui. La Direzione può vedere i dettagli aggregati per prestazione, non ranking individuali.

### 8.3 Ricavo stimato e margine

Per una visita completata v, R_v = ricavo unitario della prestazione efficace alla data dell'esecuzione, applicato una sola volta alla visita. Base pianificata: ricavo potenziale delle visite confermate, con tasso efficace alla data concordata, separato da quello stimato su completamenti. Annullate, interrotte e non eseguite non generano ricavo stimato nel modello di riferimento (non implica che non esistano regole di fatturazione esterne). Nessuna tariffa implicita per durata, numero di persone o paziente. In caso di tasso non configurato, ricavo e margine null con motivo; non equipararlo a zero. La quota di prestazioni coperte da tassi deve essere indicata. Non sommare costi di un perimetro con ricavi di un altro. Il margine diretto stimato è M = R − C. Il margine percentuale è 100 M/R se R>0; se R=0 è non applicabile, pur restando computabile M se C noto. Un margine negativo non costituisce valutazione del personale e non è l'utile dell'azienda.

| ID | Indicatore e formula | Unità / base | Fonte e limiti |
|---|---|---|---|
| KPI-ECO-01 | Costo personale diretto stimato = C_servizio+C_viaggio_personale+C_attesa. | EUR | F-C/P/X/L; componenti complete, niente paghe. |
| KPI-ECO-02 | Costo personale di servizio = C_servizio. | EUR | F-C/P/X; somma ore-persona. |
| KPI-ECO-03 | Costo viaggio personale = C_viaggio_personale. | EUR | F-C/P/L; stessa base quantità. |
| KPI-ECO-04 | Costo inattività operativa = C_attesa. | EUR | F-C/P/L; pause escluse. |
| KPI-ECO-05 | Costo chilometrico = C_km. | EUR | F-C/P/L; mezzo una sola volta. |
| KPI-ECO-06 | Costo logistico = C_viaggio_personale+C_attesa+C_km. | EUR | F-C/P/L; non include P del solver. |
| KPI-ECO-07 | Costo diretto complessivo = C_tot. | EUR | somma disgiunta; tentativi e residui compresi se noti. |
| KPI-ECO-08 | Costo medio attribuito per completamento = sum C_v/n(completate con costo completo). | EUR/visita | F-V/X/C/P/L; copertura e residui separati. |
| KPI-ECO-09 | Costo attribuito per tipologia di prestazione = sum C_v per service revision comparabile; media su tentativi/completamenti esplicitata. | EUR e EUR/visita | F-OC/V/C/P/L; costo di tentativi distinti non perso. |
| KPI-ECO-10 | Ricavo stimato = sum R_v sui completamenti con tasso noto; completo solo con tassi per tutti. | EUR | F-V/X/C; niente fattura. |
| KPI-ECO-11 | Margine diretto stimato per prestazione = sum R_v−sum C_v sul medesimo insieme comparabile. | EUR | F-C e fatti attribuiti; esporre se solo completamenti o tutti i tentativi della tipologia. |
| KPI-ECO-12 | Margine diretto percentuale = 100×(R−C)/R. | % | stessa coorte/campione; R>0; aggregare importi prima di dividere. |
| KPI-ECO-13 | Costo dei tentativi non produttivi e residui non attribuiti, distinti. | EUR | F-C/P/L/X; prospetto di riconciliazione, non nuova voce di contabilità. |

Le componenti condivise fra KPI-LOG-10 e KPI-ECO-06/08 sono la stessa computazione metodologica, non duplicati di costo. Il catalogo serve le famiglie previste da REQ-REP-003 e REQ-REP-005; non è necessario creare 13 widget indipendenti. I dettagli di costo e qualità possono comparire nella stessa tabella o scheda.

## 9. Multisede, periodi e confronti

**STAT-012 (V/D) — Imputazione.** Una richiesta ricevuta è attribuita alla sede d'ingresso; un'eventuale statistica di domanda per occorrenza usa la sede responsabile secondo l'ultima attribuzione pertinente al cut-off, conservando identità stabile. Un trasferimento non crea una nuova richiesta. Una visita si attribuisce alla sede del proprio accordo/piano valido, non alla sede principale attuale dell'operatore. Ore di capacità seguono l'assegnazione temporale della persona, un solo sito per istante; ore e km seguono il blocco del mezzo, senza condivisione fra aziende. Per confronti di sede specificare che il numero di operatori attivi distinti non è additivo tra sedi. Le metriche possono cambiare dopo una rettifica o trasferimento legittimo; mostrare data as-of e regola di attribuzione, senza introdurre una doppia proprietà del fatto. REQ-REP-006, REQ-STA-002, REQ-HUB-032.

**STAT-013 (D) — Esempio di aggregazione.** Sede A 90 completamenti su 100 esiti chiusi; sede B 5 su 10. Totale 95/110 = 86,36%, non media dei tassi 70%. Se l'operatore o lavora 4 ore in A e 3 in B nello stesso periodo, le ore sono 7 e gli operatori distinti del totale sono uno. Un operatore abilitato a OSS e infermiere con 7 ore lavorabili contribuisce 7 ore alla capacità totale; capacità potenziale per le due qualifiche può riportare 7 e 7, ma non è una capacità additiva di 14 ore. Ogni vista multisede deve esporre la granularità pertinente.

**STAT-014 (D) — Confrontabilità.** Periodi di durata diversa mostrano la durata e il livello di completezza. Stesso set di definizioni, tassi storici e basi di misura; con modifiche di metodologia, segnalare rottura della serie invece di calcolare variazioni senza comparabilità. Indicatori rapportati a ore o esiti non devono usare denominatori di periodi diversi. Non introdurre normalizzazioni per obiettivi o pesi sulle persone. Per raggruppamenti temporali non additivi, la query totale è ricalcolata sull'unione, non sommata dalle celle. Filtri di servizio non attribuiscono automaticamente tutta la capacità a una tipologia: il denominatore di capacità per tipo di servizio non è definito dal prodotto, quindi non abilitare quel filtro sugli indicatori di capacità ove privo di significato.

## 10. Qualità, privacy e conservazione

**STAT-015 (V/D) — Minimizzazione e storico.** Rispettare HCM-04 e CON-07, conservazione per categoria e cancellazione/anonimizzazione lecita. Le statistiche anonime possono sopravvivere ai dati sorgente solo se realmente anonime e se le finalità lo consentono; pseudonimi, UUID o hash del paziente non rendono automaticamente anonima una serie. Se i dati originari non sono più lecitamente disponibili, il report storico può essere parziale o non disponibile. Non mantenere una copia dei fatti personali solo per ottenere confronti pluriennali. Non creare un archivio permanente di report. Le configurazioni dei template sono distinte dai risultati e possono essere conservate secondo finalità/retention. REQ-SEC-008, REQ-HIS-001, REQ-HIS-002, REQ-HIS-003.

**STAT-016 (D) — Protezione da ricostruzione e disclosure.** I filtri incrociati e le esportazioni possono rivelare dati riferibili a persone anche in assenza di nomi. Valutare granularità temporale, sedi piccole, categorie rare, differenze tra query e identificativi nelle righe di export. Prevedere regole di soppressione/aggregazione per celle esposte a reidentificazione, incluse celle complementari se necessarie, secondo valutazione privacy prima dell'attivazione; nessuna soglia arbitraria fissata qui. Non includere nominativi di pazienti e operatori negli output aggregati per default, coordinate, recapiti, contenuti chat o motivi testuali. I motivi di esito sono codici autorizzati. I report non diventano una scorciatoia rispetto ai permessi degli export operativi.

**STAT-017 (D) — Provenienza.** Ogni risultato riporta metric_key, versione, unità, base osservativa, scope, P, data_as_of, numerosità, copertura e stato qualità; indicare le revisioni dei tassi pertinenti nel contesto interno del report. A fronte di rettifiche, riaperture, nuovi turni e importazioni, i risultati successivi usano la proiezione valida al nuovo as-of; un risultato già prodotto resta riferito al proprio cut-off per il periodo di disponibilità e non va confuso con il dato corrente. Non promettere riproducibilità eterna in presenza di retention o correzione dei dati. Le note metodologiche non espongono dettagli personali o i valori individuali dei tassi a utenti non autorizzati.

## 11. Dashboard, report e contratto di comunicazione

**STAT-018 (V) — Modalità di utilizzo.** Dashboard direzionale personalizzabile, KPI predefiniti e grafici/tabelle; filtri, confronto e viste personali. Raggruppare catalogo in visite/domanda, logistica, capacità, economia. Per serie storiche privilegiare linea e tabella, per esiti barre e tabella, per confronti fra sedi barre con unità e denominatore, per margini valori assoluti e percentuali non confusi. Mostrare valori null senza trasformarli in grafici a zero. Il layout modificabile non cambia le definizioni delle metriche. Nessuna formula libera lato utente, BI esterna obbligatoria o soglia di performance. REQ-REP-001, REQ-REP-008, HCM-09 UI-REP-01–06.

**STAT-019 (V/D) — API.** Usare i contratti HCM-08 API-015: `T/reporting/metrics`, `T/reporting/queries`, `T/reporting/queries/{id}`, `T/reporting/rates`, `T/reporting/templates`, `T/reporting/exports` e preferenze dashboard. Registry server-side associa ogni KPI a definizione/versione, dimensioni supportate, unità, aggregatore, condizioni qualità, permesso. Schema logico risultato esemplificativo (non nuovo endpoint né OpenAPI già generato):

```json
{
  "metric_key": "KPI-VIS-09",
  "metric_version": "1.0.0-draft",
  "period": {"start": "2026-10-01", "end_exclusive": "2026-11-01"},
  "basis": "actual",
  "cohort": "agreed_appointment",
  "value": 86.363636,
  "unit": "percent",
  "numerator": 95,
  "denominator": 110,
  "quality": {"status": "complete", "valid_count": 110, "expected_count": 110},
  "data_as_of": "2026-11-29T12:00:00Z"
}
```

Il server calcola numeratore e denominatore sullo scope, con date e filtri validati; gli esempi sono sintetici. Il risultato include il riferimento di scope autorizzato nel contenitore della query. Le celle soppresse per privacy non devono esporre numeratori/denominatori che le ricostruiscano. Non consentire query SQL, espressioni libere o metriche non registrate. Nei casi senza denominatore restituire null e motivo, non un numero o errore generico. Rinvii a HCM-08 per autenticazione, idempotenza, errori, polling, WebSocket e download.

**STAT-020 (V) — Esportazioni.** Solo manuali, PDF/XLSX/CSV, con template riusabili e configurazioni personali. Salvare template non avvia report, non schedula invii né crea archivio di output. La rappresentazione esportata deve riportare periodo, filtri, versione, fonte/base, unità, denominatore/qualità pertinenti, note su importi stimati e data as-of. Per CSV, metadati rappresentati con colonne o schema allegato secondo il contratto fisico da definire; non modificare il significato di null per convenienza. Verificare permessi anche al download, non solo alla generazione. Proteggere storage temporaneo; nessuna notifica contenente dati personali o valore economico non autorizzato. REQ-REP-007, REQ-ARC-010.

## 12. Elaborazione on demand e protezione delle prestazioni

**STAT-021 (V/D) — Pipeline.** Richiesta esplicita → autorizzazione e validazione del registry → snapshot coerente del periodo e scope → query aggregata → calcolo/qualità → risultato temporaneo autorizzato → visualizzazione o export manuale. Le query rapide possono essere sincrone; quelle onerose P4 secondo HCM-05, HCM-08 e HCM-10. Le revisioni dei fatti e dei tassi pertinenti devono riferirsi a uno snapshot coerente; non tenere transazioni lunghe senza limiti solo per generare report. Dimensionare query, indici, granularità e limiti su benchmark; non creare aggregazioni materializzate sempre attive o nuovi servizi senza evidenza di necessità. Il dato logistico storico non induce nuove chiamate Google. REQ-REP-009, REQ-ARC-007, REQ-ARC-011.

**STAT-022 (D) — Cache e revoca.** Chiave concettuale = tenant + scope effettivo + autorizzazione rilevante + periodo e filtri canonici + versione metodo + revisioni/dati al cut-off. Riutilizzare soltanto risultato ancora valido e autorizzato, con TTL limitata e regola di invalidazione; rettifiche, import, cambi tassi, modifiche scope e cancellazioni possono rendere il risultato obsoleto o non disponibile. Non leggere cache di un altro tenant, né confidare nella sola chiave al posto del controllo accessi. Evitare cache di input personali; rispettare retention. Se un job termina dopo revoca, impedire lettura e download e trattare output secondo policy. Il contenuto cache non costituisce fonte ufficiale indipendente da PostgreSQL.

**STAT-023 (V/D) — Riserva per l'operatività.** Limitare concorrenza, memoria, I/O, connessioni e durata delle elaborazioni P4; riservare capacità P1 alle urgenze e P2/P3 alle operazioni. Una query lenta non deve bloccare transazioni di conferma; non usare lock esclusivi per generare statistiche. Monitorare durata, queue wait, errori, size output, p95 delle API sotto carico P4; log tecnici senza dati personali. Se risorse sature, job in coda, errore controllato o invito a restringere filtri; nessun risultato inventato o cambio algoritmo di pianificazione per far posto alle statistiche. I limiti concreti sono TBD e verificati in HCM-14.

## 13. Esempi di accettazione numerica (dati sintetici)

Gli esempi sono fixture di test; tariffe, orari e quantità non rappresentano condizioni aziendali reali né valori di configurazione approvati.

**E-01 — Coorti ed esiti.** Dieci occorrenze valide, con i seguenti esiti: O1–O6 completate, O7 interrotta poi non eseguita, O8 confermata aperta, O9 annullata, O10 mai pianificata; il totale visite è **10** (6+2+1+1), chiuse 9, aperta 1; copertura 8/10=80%, soddisfacimento 6/10=60%, tasso completamento 6/9=66,67%. Il prospetto di domanda e quello degli esiti non hanno lo stesso denominatore.

**E-02 — Ritardi e rettifiche.** Quattro visite con inizio misurabile e ritardi 0, 0, 10, 20 minuti; tre ulteriori visite mai iniziate o prive di timestamp. Puntualità 2/4=50%, ritardo medio 30/4=7,5 min, quota ritardi 50%, non 30/2=15 min. Distinguere le non iniziate da quelle con timestamp mancante ai fini della qualità; se un ritardo è corretto da 20 a 0, la nuova query restituisce puntualità 3/4 e ritardo medio 2,5 min. L'accordo non cambia. Se una delle prime due visite è partita in anticipo, l'anticipo compare separatamente; non si perde nel ritardo troncato a zero.

**E-03 — Equipaggio.** Due operatori sullo stesso veicolo per 12 km, viaggio 30 minuti, servizio sincronizzato 45 minuti. K=12 km, T_v=0,5 ore-veicolo, T_p=1 ora-persona, S_p=1,5 ore-persona; rapporto viaggio/servizio 66,67%. Non 24 km né due visite. Se manca la misura effettiva del viaggio, i numeri pianificati restano disponibili come tali, ma la metrica effettiva del viaggio e il relativo rapporto non sono completi.

**E-04 — Costi.** Due visite completate v1 e v2, durate di servizio 30 e 60 minuti; stesso operatore, costo orario 20 EUR/h, viaggio 30 min, attesa 15 min, 12 km a 0,40 EUR/km. C_servizio=30, C_viaggio_personale=10, C_attesa=5, C_km=4,80, C_tot=49,80 EUR. Quote logistiche 1/3 e 2/3 dei 19,80 EUR = 6,60 e 13,20; costi totali v1=16,60, v2=33,20; somma 49,80. Costo logistico medio 9,90 EUR/visita. Se ricavi unitari stimati 25 e 45 EUR, totale R=70 EUR, M=20,20 EUR, M%=28,86%. Se ricavo v2 assente, margine complessivo non computabile; un eventuale subtotale v1 deve escludere anche il costo v2 e indicare campione parziale. Se si cambia il tasso da 20 a 24 EUR/h dopo il periodo, il costo storico non cambia automaticamente.

**E-05 — Capacità e conflitto.** Turno 8 ore lorde, pausa 30 min, assenza un'ora senza sovrapposizione con pausa: D=6,5 ore. Impegni distinti 5 ore di cui una cade nell'assenza: I_in=4, I_out=1, residuo=2,5, utilizzo=4/6,5=61,54%. L'impegno non sparisce e la visita resta confermata/non fattibile finché risolta (CON-03). Non calcolare 5/6,5 come utilizzo ammissibile, né sottrarre l'impegno fuori disponibilità dal residuo.

**E-06 — Continuità.** Tre completamenti della stessa ricorrenza mono-OSS, A, A, B; prima visita non comparabile, una ripetizione su due transizioni: 50%. Due visite successive di equipaggio con OSS A e infermiere B, poi OSS A e infermiere C: un posto continuo su due, 50%. Il denominatore non è numero di pazienti o di tutte le visite. Se non sono verificabili le identità effettive, il KPI effettivo segnala mancanza; una misura pianificata separata è consentita.

## 14. Scenari di verifica e tracciabilità al testing

| ID | Scenario di prova | Risultato atteso | Riferimenti |
|---|---|---|---|
| ST-T01 | Richiesta con tre prestazioni, due professionisti nella prima | 1 richiesta, 3 occorrenze, nessuna duplicazione per posti | VIS-01/02/03 |
| ST-T02 | E-01: recupero, aperta e annullata | 80% copertura, 60% domanda, 66,67% completamento | VIS-03–11 |
| ST-T03 | Proposta non confermata | Non conta come visita pianificata, resta domanda | VIS-03/11 |
| ST-T04 | Riapertura di un completamento | Invalida fine e precedente esito; una sola visita | VIS-04/08/09 |
| ST-T05 | E-02, ritardi e rettifica | 50% e 7,5 min prima; 75% e 2,5 min dopo | VIS-12–15 |
| ST-T06 | Visita mai iniziata, interrotta e completata | Durata media completate esclude le altre; motivi corretti | VIS-06/07/16/19 |
| ST-T07 | Attesa di una ricorrenza e urgenza non soddisfatta | Coorti distinte; urgenza aperta senza falso tempo risposta | VIS-18/20/21 |
| ST-T08 | E-06, equipaggio con due qualifiche | 50% continuità, una sola transizione per coppia comparabile | VIS-22 |
| ST-T09 | E-03, veicolo con due persone | 12 km, 1 ora-persona viaggio, 1,5 servizio | LOG-01–06 |
| ST-T10 | GPS disattivato o perdita campioni | Nessuna distanza effettiva inventata, nessuna chiamata Google extra | LOG-01/07, STAT-008 |
| ST-T11 | Pausa e attesa in sede nel giro | Pausa esclusa, attesa pertinente inclusa | LOG-04 |
| ST-T12 | ETA rientro senza prova reale | Non conta come rientro effettivo | LOG-05 |
| ST-T13 | Campioni pianificati/effettivi non coincidenti | Scostamento solo su coppie comparabili e copertura | LOG-07–09 |
| ST-T14 | E-05, assenza dopo conferma | Residuo 2,5; fuori disponibilità 1; nessuna cancellazione | RIS-03–05/13 |
| ST-T15 | Persona con due qualifiche e 7 ore | Totale 7, capacità potenziale categorie non additiva | RIS-01/02/08 |
| ST-T16 | Trasferimento tra sedi nello stesso periodo | Ore disgiunte, distinct operator totale uno | STAT-012, RIS-01/02 |
| ST-T17 | Mezzo in manutenzione e finestra mancante | Manutenzione sottratta; denominatore ignoto se finestra mancante | RIS-09–12 |
| ST-T18 | Equipaggio multiplo sullo stesso mezzo | Un'occupazione del veicolo, non una per passeggero | RIS-11/12 |
| ST-T19 | E-04, allocazione di viaggio e attesa | 49,80 EUR totali; conservazione del costo | ECO-01–09 |
| ST-T20 | Costo non attribuito e visita non eseguita | Quote e residui espliciti, nessuna perdita del costo | ECO-13, STAT-011 |
| ST-T21 | Ricavo mancante oppure zero esplicito | Null se assente, margine % null con zero, niente fattura | ECO-10–12 |
| ST-T22 | Tasso nuovo dopo periodo / cambio durante intervallo | Storico invariato; segmentazione corretta se cambio in periodo | §8.1, STAT-017 |
| ST-T23 | Sedi 90/100 e 5/10 | Totale 95/110, non media delle percentuali | STAT-013 |
| ST-T24 | Periodo vuoto o denominatore nullo | Conteggio zero se fonte completa, tasso null | STAT-004 |
| ST-T25 | Passaggio ora legale e intervallo a mezzanotte | Calcolo istanti e ritaglio temporale corretti | STAT-002 |
| ST-T26 | A con delega GDPR/configurazione chiede report | Negato anche tramite template/export/API | STAT-001,020 |
| ST-T27 | Gestore piattaforma e tenant estraneo | Nessun accesso o aggregato interaziendale | STAT-001,012 |
| ST-T28 | Export PDF/XLSX/CSV su stesso snapshot | Stesse metriche, denominatori, basi e unità | STAT-019/020 |
| ST-T29 | Revoca durante generazione o prima download | Output non accessibile, cache non aggira autorizzazione | STAT-022 |
| ST-T30 | Cancellazione lecita e cella potenzialmente identificante | Retention rispettata, aggregato anonimo solo se verificato, soppressione coerente | STAT-015/016 |
| ST-T31 | Report pesante contemporaneo a urgenza/import | Capacità P1 protetta, P4 limitato, misura p95 | STAT-021/023 |
| ST-T32 | Template salvato senza nuova query | Nessun report automatico, invio o lavoro schedulato | STAT-020 |
| ST-T33 | Tentativo di formula libera, target o ranking | Non disponibile e API rifiuta input non registrato | STAT-018/019 |
| ST-T34 | Correzione dati e cache precedente | Nuova query riflette revisione, vecchia non presentata come corrente | STAT-017/022 |

Nelle righe di test, VIS/LOG/RIS/ECO sono abbreviazioni delle corrispondenti chiavi KPI. Nessuno scenario è stato ancora eseguito sul software. La verifica di conformità richiede fixture con fatti e revisioni, non soltanto un controllo della UI; HCM-14 erediterà gli ID stabili.

## 15. Questioni aperte e condizioni di attivazione

| ID | Questione | Chiusura tecnica necessaria | Blocco |
|---|---|---|---|
| TBD-STAT-01 | Coorti, ricorrenze revisionate, terminazioni e storico trasferimenti | Verificare con HCM-07 eventi/revisioni sufficienti e casi E-01; consolidare semantica dei fatti senza nuove funzionalità | KPI domanda e volumi storici interessati |
| TBD-STAT-02 | Esecuzione multioperatore e identità realmente esecutive | Formalizzare proiezione evento/visita con HCM-07–09; nessuna inferenza dal piano | Continuità e ore effettive per qualifica |
| TBD-STAT-03 | Metodologia GPS/viaggi/attese effettive, qualità e copertura | Verifica giuridica, compatibilità tracker e aggregazione autorizzata, benchmark e soglie qualità; nessuna storia completa coordinate | KPI logistici effettivi interessati |
| TBD-STAT-04 | Storico finestra operativa mezzi e classificazione buffer/riserva | Verificare dati HCM-07 e consistenza HCM-06 | Capacità mezzi e impiego |
| TBD-STAT-05 | Attribuzione economica e tassi | Validare conservazione quote, contesto qualifica, eventuali periodi a tassi multipli; definire comportamento di rettifiche autorizzate | KPI costi e margini |
| TBD-STAT-06 | Celle ridotte, anonimizzazione e retention | Verifica privacy formale, rischio differenze query, categorie rare, durata output | Attivazione reporting reale |
| TBD-STAT-07 | Contratto definitivo, registry e formati | Allineare schema OpenAPI, versioni, rappresentazione CSV e null, UI HCM-09 | Implementazione API/export |
| TBD-STAT-08 | Query/cache, concorrenza e limiti | Benchmark HCM-14 su carichi e volumi, riserva P1, invalidazione e TTL | Rilascio produzione |
| TBD-STAT-09 | Verifica semantica puntualità e attesa domanda | Validare definizione esatta di anticipo, ritardo e attesa delle ricorrenze in collaudo; non trasformarli in target o nuovi vincoli | Nomi finali e interpretazione KPI |

Non è richiesto un intervento decisionale dell'utente in questa fase: i metodi proposti derivano dalle funzionalità già approvate. È necessario coinvolgerlo se la verifica rende indispensabile modificare le funzionalità, introdurre nuova raccolta di dati, cambiare le responsabilità aziendali o sostenere costi significativi non previsti. In particolare, la mancanza di una fonte effettiva GPS non autorizza raccolta aggiuntiva automatica; l'attivazione è subordinata alle condizioni di HCM-04. I tassi di costo/ricavo reali saranno inseriti dalla Direzione, non dedotti da dati personali o inventati per il progetto.

## 16. Matrice decisioni 5.1.1–5.1.9

| Decisione | Requisito HCM-02 | Specifica HCM-11 | Verifiche |
|---|---|---|---|
| 5.1.1 | REQ-REP-001 | STAT-001/006/018/019; registry e dashboard | ST-T26/28/33 |
| 5.1.2 | REQ-REP-002 | §§4–5; KPI-VIS-01–22 | ST-T01–08 |
| 5.1.3 | REQ-REP-003 | §6; KPI-LOG-01–10; STAT-008 | ST-T09–13,19 |
| 5.1.4 | REQ-REP-004 | §7; KPI-RIS-01–13; STAT-009/010 | ST-T14–18 |
| 5.1.5 | REQ-REP-005 | §8; KPI-ECO-01–13; STAT-011 | ST-T19–22 |
| 5.1.6 | REQ-REP-006 | §9; STAT-012–014 | ST-T16/23/25/27 |
| 5.1.7 | REQ-REP-007 | STAT-020 | ST-T28/29/32 |
| 5.1.8 | REQ-REP-008 | §§1,7,10–11 | ST-T33 |
| 5.1.9 | REQ-REP-009 | §12; STAT-021–023 | ST-T31/34 |

Riconciliazioni: CON-01 → STAT-005 e KPI-VIS-12–17 (orari distinti); CON-02 → escludere duplicazione fra assegnazioni non eseguibili e visite valide, non usare consegna come prova dell'esecuzione; CON-03 → STAT-009 e KPI-RIS-13; CON-04 → §5.1 (continuità distinta dal costo del solver); CON-05 → KPI-VIS-20/21 non modifica ordine territoriale della ricerca; CON-06 → proiezione F-X accetta soltanto eventi riconciliati validamente, as-of e qualità espliciti; CON-07 → STAT-015/016. Le procedure di riconciliazione rimangono disciplinate da HCM-03/04/06/08, non da questo dizionario.

## 17. Registro revisioni e note di consegna

| Versione | Data | Descrizione |
|---|---|---|
| 1.0.0-draft | 2026-11-29 | Prima formalizzazione delle definizioni, formule, fonti, regole di aggregazione, qualità e scenari di verifica per le nove decisioni di reporting. |

Scelte tecniche effettuate autonomamente: grana e coorti, definizione dei denominatori, convenzione di puntualità, allocazione proporzionale dei costi comuni, separazione basi di misura, schema logico qualità e identificativi. Queste scelte sono sottoposte a verifica tecnica, non approvazioni storiche individuali. Il documento non implementa SQL, API, raccolta telemetrica o dashboard, né verifica legale o empirica delle misure. Resta il limite del recupero integrale della conversazione originale.
