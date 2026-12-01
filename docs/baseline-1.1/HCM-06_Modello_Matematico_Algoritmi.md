# HCM-06 — Modello matematico e algoritmi

**Progetto:** HomeCare Management 2.0  
**Versione:** 1.0.0-draft  
**Data:** 29 novembre 2026  
**Stato:** specifica matematica preliminare; formulazioni ingegneristiche da verificare mediante prototipi e benchmark  
**Dipendenze:** HCM-01, HCM-02 v1.0.0-draft.2, HCM-03, HCM-04, HCM-05. Destinatari successivi: HCM-07, HCM-08, HCM-09, HCM-10, HCM-11, HCM-13, HCM-14, HCM-16.

## 1. Scopo, autorità e convenzioni

Il motore trasforma richieste di assistenza domiciliare e disponibilità operative in proposte di pianificazione verificabili. Il suo obiettivo non è risolvere sempre un problema globale di vehicle routing all'ottimo, ma individuare tempestivamente soluzioni ammissibili e convenienti, adattando il metodo alla complessità del caso. Non prende decisioni cliniche, non modifica autonomamente le conferme e non costituisce un sistema di valutazione individuale del personale.

Fonti direttamente consultate: HCM-02 §§ 4.1, 8.1 e requisiti trasversali CON-01–07; HCM-03 §§ 2–10, 14–17; HCM-05 §§ 6–8, con riscontro del perimetro HCM-01 e del documento HCM-04. Sono prevalenti i requisiti consolidati in HCM-02 e le regole operative in HCM-03. La precedente decisione 4.1.2 è superata. La numerazione originaria è conservata nella matrice finale. Il riepilogo storico da cui derivano i documenti non equivale alla verifica integrale della conversazione originale.

Convenzioni: **V** = vincolo o comportamento consolidato; **D** = formalizzazione matematica/algoritmica proposta in attuazione di tali vincoli; **TBD** = valore, dettaglio o criterio ancora da determinare. Le formule seguenti sono D salvo dove esprimono una regola V già esplicita. Non sono codice né attestazione di fattibilità computazionale. Nessuna formula può autorizzare una violazione dei vincoli aziendali. Gli esempi numerici sono sintetici e non valori di produzione.

## 2. Classificazione del problema

Il problema combina scheduling con finestre temporali, routing con tempi dipendenti dall'ora, assegnazione di personale qualificato, disponibilità di veicoli e sincronizzazione di equipaggi. Le visite possono richiedere più professionisti e più veicoli; i giri sono vincolati alla sede e al turno. Sono inoltre presenti impegni già concordati, ricorrenze, indisponibilità sopravvenute ed eventi reali. Un VRPTW standard con un solo operatore per veicolo non rappresenta l'intero dominio.

Il modello distingue quattro tipi di calcolo: ricerca ordinaria di slot, inserimento urgente, aggiornamento/rettifica operativa, ripianificazione di un insieme circoscritto o complesso. Le ricorrenze usano una costruzione su giorni con disponibilità nota. Il motore è unico, ma può impiegare algoritmi distinti su una rappresentazione comune. Un risultato non deve essere dichiarato ottimo globalmente se si è esplorato solo un sottoinsieme del problema.

**MAT-001 (V/D) — Dominio autorizzato.** Ogni istanza operativa riguarda una sola azienda e sede. L'aggregazione di statistiche multisede non autorizza ottimizzazione intersede. Un trasferimento manuale di richiesta o operatore entro azienda è un evento autorizzato che modifica l'istanza; non è una variabile libera del solver. Niente cross-tenant o geografia preferenziale personale. Riferimenti: REQ-STA-002, REQ-HUB-016, REQ-HUB-032, REQ-ARC-005.

## 3. Insiemi, dati e notazione

### 3.1 Insiemi

| Simbolo | Descrizione |
|---|---|
| $s$ | Sede corrente, deposito operativo. |
| $I$ | Occorrenze di visita candidate, ciascuna con prestazione e dati autorizzati. |
| $I^U$, $I^O$ | Occorrenze urgenti e ordinarie; partizione di $I$. |
| $F$ | Impegni confermati inclusi nel contesto; non candidati liberamente eliminabili. |
| $E$ | Attività già iniziate o concluse e impegni effettivi non riscrivibili dal solver. |
| $O$, $M$ | Operatori e veicoli della sede nel periodo considerato. |
| $Q$, $B$ | Qualifiche e tipi di attrezzatura. |
| $R_i$ | Posti professionali distinti da coprire per la visita $i$ (es. OSS 1, OSS 2, infermiere 1). |
| $D$ | Date considerate, con disponibilità conosciuta. |
| $W_o$ | Intervalli di disponibilità dell'operatore, ottenuti dai turni effettivi e dalle pause. |
| $W_m$ | Intervalli di disponibilità del veicolo, escluse indisponibilità. |
| $G_i$ | Istanti di inizio candidati su griglia di 15 min entro la finestra autorizzata. |
| $H$ | Intervallo temporale dello specifico calcolo, non necessariamente coincidente con sette giorni. |
| $\mathcal K$ | Insieme di blocchi di giro ammissibili, descritti nella sezione 6. |

Un'occorrenza è la singola prestazione programmabile, non l'intera richiesta multiprestazione e non necessariamente un paziente distinto. Le occorrenze non ancora databili per turni ignoti rimangono pendenti. Definire in HCM-07 la chiave stabile della singola occorrenza per impedire duplicazioni.

### 3.2 Parametri

| Simbolo | Significato / unità |
|---|---|
| $p_i$ | Durata autorizzata della visita, minuti, non comprimibile. |
| $[a_i,b_i]$ | Finestra di disponibilità autorizzata per la ricerca; qui estremi dell'inizio ammissibile dopo normalizzazione. |
| $h_i$ | Orario puntuale concordato, se presente. |
| $\ell_i$ | Localizzazione operativa della visita; non richiede nominativo del paziente. |
| $q_{or}$ | 1 se l'operatore $o$ possiede la qualifica del posto professionale $r$, altrimenti 0. |
| $b_{ob}$ | Disponibilità prevista di attrezzatura tipo $b$ associata all'operatore; non quantità d'inventario. |
| $e_{ib}$ | Requisito di attrezzatura tipo $b$ per la visita (quando richiesto). |
| $\tau_{uv}(t)$ | Durata stimata di percorrenza da $u$ a $v$ per partenza prevista a $t$, minuti. |
| $d_{uv}(t)$ | Distanza stimata della tratta pertinente, km. |
| $\hat\tau_{uv}(t)$ | Durata prudenziale utilizzata per fattibilità dopo buffer, minuti. |
| $g_{\min},g_{\max},\rho$ | Limiti e proporzione del buffer; TBD. |
| $\theta_{ret}$ | Soglia configurabile di vuoto per valutare rientro intermedio. |
| $\pi_m$ | Intervallo di preparazione veicolo, se impostato. |
| $c_k,c_v,c_a$ | Coefficienti economici rispettivamente per km, minuto di viaggio e minuto di inattività. |
| $D_{max}$ | Ritardo massimo assoluto per l'inserimento urgente; configurabile, valore TBD. |
| $\epsilon_{rec}$ | Tolleranza di costo per ricorrenze; metrica e valore da calibrare. |

La finestra originale deve specificare se limita l'inizio o l'intero servizio. Nel secondo caso la normalizzazione è $b_i=\text{fine finestra}-p_i$; non allargarla per convenienza. Se l'interpretazione manca nei dati, richiedere verifica, non scegliere in modo silenzioso. $q_{or}$ rappresenta l'idoneità, non un livello di bravura. L'attrezzatura dichiarata mancante prevale sulla dotazione teorica per la disponibilità operativa pertinente. Assenze, trasferimenti e revisioni dei cataloghi sono recepiti tramite snapshot versionati, non inferiti dal solver.

### 3.3 Tempo e griglia

L'implementazione può usare secondi interi (CP-SAT richiede aritmetica intera) e mantenere la presentazione in ora locale. Gli istanti devono avere un riferimento non ambiguo, con timezone della sede e trattamento delle transizioni legali dell'ora. Intervalli occupati semiaperti $[u,v)$: due intervalli adiacenti non sono sovrapposti, ma il viaggio/preparazione necessaria deve comunque essere incluso. Non arrotondare durata, ETA, distanza o tempi effettivi alla griglia. Se la conversione interna richiede discretizzazione, arrotondare cautelativamente la durata verso l'alto alla minima unità rappresentabile, documentandola e verificando i dati originali.

$$G_i=\{t\in[a_i,b_i]:t \text{ corrisponde a un quarto d'ora locale valido}\}.$$

Su giorno ordinario, da primo istante fattibile $t_0$ espresso in minuti dalla mezzanotte, $t_{slot}=15\lceil t_0/15\rceil$. Dopo l'arrotondamento rivalidare viaggi, disponibilità e rientro. Per tempi concordati esistenti o effettivi non forzare un arrotondamento retroattivo. Per nuove urgenze vale la stessa griglia in assenza di eccezione autorizzata. Riferimento: REQ-OPT-008.

## 4. Input, stato e contratto del motore

**MAT-002 (D) — Snapshot immutabile.** Input minimo: identificativi tenant/sede e autorizzazione, classe del job, data/ora di riferimento, occorrenze e finestre, impegni confermati e attività in corso, ruoli richiesti, durate, sedi, turni con revisioni, assegnazioni e stato veicoli, dotazioni, posizioni operative autorizzate con qualità/timestamp, stime viaggio con validità/provenienza, parametri efficaci per sede, versioni delle risorse e identificativo del calcolo. Dati clinici e recapiti esclusi dal modello. La posizione di un veicolo non dimostra l'identità o la posizione individuale del suo conducente. Fonte: HCM-05 ARC-DES-010/011.

Un evento reale produce un nuovo stato operativo; non modifica retroattivamente l'input di un job in esecuzione. Il risultato riporta le revisioni usate, gli eventuali dati mancanti, i candidati, le metriche e i motivi di esclusione. Il backend prepara le stime di viaggio mediante adattatore; nessun accesso diretto del solver a Google, Traccar o al database produttivo.

**MAT-003 (V) — Tre riferimenti temporali.** Per ciascuna confermata tenere separati $h_i$ concordato, $\eta_i$ stimato e $r_i$ effettivo (con arrivo/inizio/fine ove pertinenti). $h_i$ è protetto e non è una variabile liberamente modificabile. L'ETA può evolvere e superare $h_i$; registrarlo e segnalare, non alterare l'accordo. L'istante effettivo non viene ricostruito dal GPS o dal solver. Una proposta di nuovo orario si rende accordo soltanto dopo verifica del paziente e conferma autorizzata. Riferimenti: REQ-SCH-001, REQ-SCH-002, REQ-SCH-003, REQ-HUB-028.

**MAT-004 (V) — Eseguibilità distinta dalla fattibilità.** Una soluzione matematica fattibile è solo una proposta. Stato confermato, fattibilità corrente, operatività della versione assegnata e consegna della modifica sono dimensioni distinte. L'importazione Excel, il guasto o l'assenza possono rendere una confermata non fattibile: mantenere l'impegno nello storico e nel quadro operativo, evidenziarne l'anomalia, proporre rimedi, non cancellarlo o considerarlo automaticamente servito. Un risultato che lascia obblighi irrisolti è parziale e non autorizza l'esecuzione di un piano globalmente incompatibile. CON-02/03: REQ-COM-001, REQ-COM-002, REQ-VIS-001, REQ-VIS-002, REQ-VIS-003.

## 5. Stime di viaggio, attese e posizioni

**MAT-005 (D/V) — Tratte direzionali dipendenti dal tempo.** $\tau_{uv}(t)$ e $d_{uv}(t)$ non sono necessariamente simmetriche né costanti; includono la partenza attesa e il traffico predittivo di Google Routes. Calcolare solo dopo aver filtrato incompatibilità certe. L'eventuale suddivisione in fasce, arrotondamento temporale, conservatività delle stime e riuso lecito sono TBD; non assumere un tempo di viaggio zero quando mancano dati, non usare distanza euclidea come durata certificata. Una soluzione può richiedere aggiornamento selettivo dei tratti perché l'inizio della tratta dipende dalla sequenza proposta. L'iterazione deve avere budget finito; la conferma verifica le stime pertinenti ancora valide.

$$\hat\tau_{uv}(t)=\tau_{uv}(t)+\beta_{uv}(t),\quad
\beta_{uv}(t)=\begin{cases}\min(g_{\max},\max(g_{\min},\rho\tau_{uv}(t)))&\text{buffer attivo e tratta reale}\\0&\text{buffer disattivato o nessun viaggio.}\end{cases}$$

Richiedere $0\le g_{\min}\le g_{\max}$, $\rho\ge0$. Applicare il buffer una sola volta. Distinguerlo dal tempo nominale di viaggio e dal tempo di attesa osservato; non contabilizzarlo come percorrenza effettiva. Tratta nulla solo se assenza di spostamento accertata. Stime nominali per distanza/viaggio nel costo, riserva prudenziale per fattibilità; l'eventuale uso economico della riserva va valutato in benchmark senza doppio conteggio. Buffer disattivabile secondo configurazione autorizzata. REQ-OPT-007, REQ-OPT-013.

**MAT-006 (V/D) — Qualità delle stime.** Per ogni tratta restituire `valid`, `missing` o `stale/not-reusable` come semantica interna proposta, con orario previsto, revisione e provenienza. Il GPS veicolare autorizzato può aggiornare il punto di partenza operativo; dato obsoleto significa ultima posizione nota e timestamp, non posizione live. Senza GPS si usano i punti operativi noti e gli eventi con stime valide, senza fabbricare una posizione esatta. La navigazione esterna Google Maps non restituisce automaticamente ETA live a HomeCare. Se i dati di viaggio necessari non sono sufficienti, bloccare la nuova conferma interessata, preservare le confermate, segnalare e ritentare selettivamente. Nessun secondo provider o stima manuale di fallback v1. REQ-OPT-016, REQ-OPS-009, REQ-OPS-010, REQ-SEC-010.

## 6. Formulazione combinatoria di riferimento

### 6.1 Scelta della rappresentazione

Per rendere esplicita la sincronizzazione operatore/mezzo, si propone una formulazione di riferimento a blocchi di giro e slot. Non è obbligatorio enumerare tutti i giri; la rappresentazione serve a definire la semantica e può essere tradotta in intervalli CP-SAT, ricerca costruttiva o routing specializzato. Una colonna $k\in\mathcal K$ descrive un blocco di itinerario per **un veicolo e un equipaggio fisso per quel blocco**, partenza/rientro in sede (oppure posizione e attività già in corso per un prefisso reale), sequenza di visite con orari, tempi di viaggio e attese, occupazioni delle risorse. Un equipaggio si ricompone solo in sede; più blocchi dello stesso turno possono avere equipaggi diversi ma il mezzo di un operatore resta normalmente invariato. Si ammettono cambi necessari in sede autorizzati, non come normale scelta per diminuire il costo. Nessun pick-up/drop-off di operatori sul territorio.

Una visita multidisciplinare può essere presente in blocchi differenti, simultanei, con veicoli distinti, oppure in un unico blocco con più operatori. Ogni blocco di nuova pianificazione deve essere completo nei viaggi e nel rientro pertinente, coerente con le pause e gli intervalli di disponibilità. Un giro già in corso deve rispettare il prefisso reale; per una situazione anomala esistente non si presume un rientro in sede già avvenuto. Il blocco contiene anche eventuali occupazioni di un mezzo durante soste; una pausa del personale non rende automaticamente libero un mezzo lontano dalla sede.

### 6.2 Variabili e coefficienti

| Simbolo | Tipo | Descrizione |
|---|---|---|
| $z_k$ | binaria | selezione del blocco di giro $k$. |
| $y_i$ | binaria | visita candidata coperta completamente. |
| $x_{it}$ | binaria | visita $i$ pianificata all'istante $t$. |
| $u_{ir o}$ | binaria | posto $r$ della visita $i$ coperto dall'operatore $o$. |
| $w_{o m}$ | binaria per turno | associazione ordinaria tra operatore e mezzo, se usata nella rappresentazione. |
| $A_{ki t o}$ | dato binario | blocco $k$ fornisce operatore $o$ alla visita $i$ all'istante $t$. |
| $\mathcal P_k$ | dato | occupazioni temporali di operatori/mezzo generate da $k$. |
| $K_k,V_k,A_k,P_k$ | dati | km, minuti nominali di viaggio veicolare, inattività persona-minuto, penalità di attese lunghe del blocco. |

Per esigenze di leggibilità $A_{ki t o}$ ha quattro indici e non coincide con $A_k$, misura d'inattività. Si può usare un coefficiente equivalente che registra la qualifica coperta, purché non si conti due volte un operatore multiquali. Gli operatori che viaggiano ma non eseguono un posto professionale sono comunque occupati nel blocco; non introdurre accompagnatori non necessari come politica di pianificazione. Le richieste esplicite di operatori aggiuntivi diventano posti autorizzati prima della ricerca.

### 6.3 Vincoli fondamentali

**MAT-007 (V/D) — Copertura e sincronizzazione.** Ogni visita coperta ha un solo inizio e tutti i posti professionali occupati esattamente una volta; uno stesso operatore non può coprire due posti della stessa visita.

$$\sum_{t\in G_i}x_{it}=y_i,\qquad \sum_{o\in O}u_{iro}=y_i\quad\forall r\in R_i,$$
$$u_{iro}\le q_{or},\qquad \sum_{r\in R_i}u_{iro}\le y_i.$$

Accoppiamento fra posti professionali e giri:

$$\sum_{k,t} A_{kito}z_k=\sum_{r\in R_i}u_{iro}\quad\forall i,o,$$
$$\sum_{k,o} A_{kito}z_k=|R_i|x_{it}\quad\forall i,t.$$

Gli indici si estendono alle visite confermate trattate come obblighi, con dominio temporale fisso o autorizzato. I coefficienti descrivono gli operatori **prestatori** per quella visita, non tutti i passeggeri del mezzo. Vincolare nei blocchi la presenza per l'intera durata $p_i$ (nessuna copertura per frazioni). Per una normale visita $|R_i|=1$ e il giro con l'operatore include un veicolo; in multidisciplinare più operatori possono condividere il mezzo o raggiungere in sincrono con mezzi distinti. Non premiare coperture incomplete: $y_i=0$ se manca anche un solo posto. La conferma parziale riguarda occorrenze intere, non posti professionali della stessa visita. REQ-STA-001, REQ-STA-011, REQ-VEH-003, REQ-LIF-002.

**MAT-008 (V/D) — Disponibilità e occupazione.** Ogni blocco è generato con occupazioni ammesse dalle disponibilità effettive; nessuna attività (servizio, viaggio o impegno incompatibile) invade una pausa o un turno non lavorabile. Attese operative necessarie e spostamenti di rientro sono inclusi. Per una risorsa $a\in O\cup M$ e istante $t$ in cui possono cambiare le occupazioni, porre $P_{kat}=1$ se $k$ la occupa; $f_{at}=1$ se un impegno fisso non modellato nei blocchi la occupa.

$$\sum_k P_{kat}z_k+f_{at}\le1.$$

Il controllo a tutti gli estremi degli intervalli semiaperti è sufficiente con occupazioni fissate; in un modello a tempi variabili usare vincoli no-overlap o equivalenti, senza confondere visita e occupazione dell'itinerario. Un impegno fisso non si conta anche in $z_k$. In caso di conflitto preesistente fra impegni reali, separare il componente irrisolvibile e dichiarare la non fattibilità corrente: non inserire $f_{at}>1$ per poi fingere di aver risolto l'intero problema. Nessun nuovo conflitto. REQ-STA-005, REQ-STA-006, REQ-STA-016, REQ-VEH-001, REQ-ARC-017.

**MAT-009 (V/D) — Stabilità del mezzo e sede.** Filtrare risorse non appartenenti/temporaneamente assegnate alla sede al tempo corretto. Per turno e operatore, in assenza di cambio approvato, $\sum_m w_{om}\le1$; se $k$ impiega $o$ sul mezzo $m$, $z_k\le w_{om}$. Qualora sia autorizzato un cambio necessario in sede, suddividere in segmenti di associazione con evento e rientro verificati; non rimuovere indiscriminatamente il vincolo. Nessun riuso contemporaneo del mezzo, anche se condiviso da più persone nello stesso blocco (occupazione veicolo conteggiata una volta). Il mezzo deve essere realmente rientrato prima del nuovo affidamento eseguibile; le prenotazioni future possono essere proposte in base al rientro prudenzialmente previsto, segnalando ogni conflitto. REQ-VEH-004, REQ-VEH-007, REQ-VEH-009.

**MAT-010 (V/D) — Attrezzature.** Per ogni tipo richiesto dalla visita, verificare disponibilità presso il personale assegnato, secondo regola del catalogo. Nel semplice caso di requisito di almeno un dispositivo accessibile all'equipaggio durante il servizio:

$$\sum_{o,r\in R_i} b_{ob}u_{iro}\ge e_{ib} y_i\quad(e_{ib}\in\{0,1\}).$$

Se l'attrezzatura è richiesta per uno specifico posto professionale, applicare invece il filtro $u_{iro}\le b_{ob}$ per quel posto e tipo. La mappatura requisito-visita/requisito-ruolo va esplicitata in HCM-07; non sostituire automaticamente il dispositivo, non inventare unità contabili né inventario. Verificare che il personale e la dotazione risultino presenti nel luogo e momento del servizio. Spunta giornaliera negativa: alert e verifica di fattibilità, nessuna cancellazione automatica; approvvigionamento fuori dal software. REQ-VEH-006, REQ-APP-005.

**MAT-011 (V/D) — Impegni già concordati.** In ricerca ordinaria inserire gli impegni confermati come ancore: $t_i=h_i$ nel piano nominale, sequenza/risorse protette, copertura preservata. Per aggiornamenti ETA la stima può differire senza sostituire $h_i$. In ripianificazione di guasto/assenza gli obblighi irrealizzabili non sono candidati eliminabili tramite $y_i$; generare proposte di riassegnazione o di nuova verifica dell'accordo, con indicazione esplicita di ogni obbligo che rimane irrisolto. Si può usare variabile diagnostica $d_i^{unres}$ con $y_i+d_i^{unres}=1$ esclusivamente in modalità di riparazione e senza attribuirle valore di cancellazione: un piano con $d_i^{unres}=1$ non è interamente eseguibile. Non penalizzare tale variabile in modo da comprare arbitrariamente la violazione dei vincoli. REQ-HUB-006, REQ-HUB-028, REQ-VIS-003.

### 6.4 Precedenze temporali e rientri

**MAT-012 (V/D) — Sequenza.** Per visite consecutive $i,j$ sullo stesso blocco, con partenza da $i$ all'istante $t_i+p_i$ se immediata:

$$t_j\ge t_i+p_i+\hat\tau_{ij}(t_i+p_i).$$

Se attesa prima della partenza o rientro intermedio, rappresentare esplicitamente le soste e le tratte, valutando la percorrenza all'effettivo istante previsto di partenza. Per ogni blocco con inizio $\alpha$, fine $\omega$ e intervallo di turno $[a_o,b_o)$, la partenza deve essere compatibile con disponibilità, e per l'ultima visita $l$ deve esistere un rientro prudenziale entro fine turno:

$$\alpha\ge a_o,\qquad t_{first}\ge\alpha+\hat\tau_{s,first}(\alpha),\qquad t_l+p_l+\hat\tau_{l,s}(t_l+p_l)\le b_o.$$

Eventuali attese, pause e interruzioni del giro non sono omesse dalle occupazioni. Il rientro effettivo o stimato del blocco è l'istante $\omega$; per due blocchi successivi dello stesso mezzo, $\alpha_{next}\ge\omega+\pi_m$, salvo disponibilità successiva più restrittiva. Calcolare il viaggio dalla posizione/prefisso attuale quando il blocco è già in servizio, senza imporre una partenza fittizia dalla sede. Una posizione non affidabile non autorizza una nuova conferma non verificabile.

**MAT-013 (V/D) — Rientro intermedio.** Per due impegni separati da un vuoto operativo, verificare prima fattibilità delle tratte $i\to s$ e $s\to j$. Se il vuoto supera $\theta_{ret}$ e il ritorno è fattibile, includerlo secondo regola HCM-03, con eventuali modifiche amministrative ammissibili. Una formulazione è:

$$v=t_j-(t_i+p_i),$$
$$\exists u:\quad u\ge t_i+p_i+\hat\tau_{is}(t_i+p_i),\quad u+\hat\tau_{sj}(u)\le t_j.$$

Verificare anche la durata di permanenza/preparazione eventualmente necessaria, la disponibilità di tutte le risorse e le pause. Se il rientro intermedio non è fattibile, l'attesa sul territorio è la modalità ordinaria compatibile, salvo cambio equipaggio/mezzo o attrezzatura che lo renda necessario; in tal caso scartare il candidato non fattibile. Il rientro finale è invece un vincolo inderogabile in pianificazione. La scelta di usare il vuoto lordo o residuo dopo viaggio diretto nella soglia è un dettaglio da calibrare; non applicare una soglia incoerente fra algoritmi. REQ-OPS-002, REQ-STA-016.

### 6.5 Limiti della formulazione di riferimento

La formulazione a blocchi presuppone che orari, tratte e occupazioni di ciascun blocco siano già determinati e verificati. L'enumerazione esaustiva può essere esponenziale: una ricerca con colonne limitate può provare l'infattibilità soltanto rispetto al sottoinsieme esplorato, non rispetto al dominio completo. Non si autorizza un approccio di column generation complesso né un solver commerciale. Il modello di riferimento permette di confrontare le soluzioni e costruire istanze piccole esaustive; per problemi grandi si usano strategie mirate. Il modello effettivo CP-SAT può invece rappresentare intervalli e assegnazioni opzionali, vincoli reificati di precedenza e compatibilità di giri. Se tempi viaggio dipendono dalla partenza, usare valori precomputati per fasce o vincoli tabellari conservativi, poi rivalidare le tratte reali. Un arco a tempo statico senza controllo successivo non è sufficiente.

## 7. Funzione obiettivo e confronto delle soluzioni

**MAT-014 (V/D) — Gerarchia generale.** Dato l'insieme $\mathcal F$ delle soluzioni ammissibili per il problema e gli impegni protetti, l'obiettivo generale vigente è:

$$\operatorname{lexmax}_{X\in\mathcal F}(U(X),N(X),-L(X),C(X)),$$
$$U=\sum_{i\in I^U}y_i,\qquad N=\sum_{i\in I}y_i,$$
$$L=c_kK+c_vV+c_aA+P.$$

Le visite già effettuate non contribuiscono alla differenza tra soluzioni; quelle confermate protette e mantenute contribuiscono come costanti o come obblighi, senza possibilità di sostituirle con nuove visite per aumentare il conteggio. Le occorrenze urgenti fanno parte anche del totale: non è un doppio costo, bensì una precedenza lessicografica. Nei problemi di riparazione si proteggono gli impegni esistenti prima della ricerca di nuovo carico; se non tutti risultano ripristinabili, mostrare gli obblighi irrisolti. La scelta tra due riparazioni parziali con diversi obblighi irrisolti richiede esplicitazione e supervisione amministrativa: non equiparare automaticamente tali obblighi alle nuove richieste. REQ-OPT-001, REQ-OPT-003.

| Metrica | Convenzione proposta | Unità |
|---|---|---|
| $K$ | Somma delle tratte effettivamente previste per veicolo, inclusi rientri. | km |
| $V$ | Tempo nominale di viaggio per veicolo, senza conteggiare due volte lo stesso mezzo condiviso. | veicolo-min |
| $A$ | Attesa operativa evitabile per operatore; esclude pause contrattuali, servizio e viaggio, inclusa attesa in sede se parte del giro. | persona-min |
| $P$ | Penalità crescente per attese operative lunghe, oltre il termine lineare. | unità di costo |
| $C$ | Continuità di assegnazione operatore-paziente, in particolare ricorrente. | punteggio da formalizzare |

Nella formulazione a blocchi $K=\sum_kK_kz_k$, e analogamente per $V,A,P$, purché si contino solo occupazioni distinte e non si segmenti artificialmente una stessa attesa per ridurre $P$. La separazione veicolo-min/persona-min è una convenzione D: se il benchmark o l'analisi dei costi mostrerà necessità di valutare il tempo di viaggio del personale, adottare una rappresentazione coerente e ricalibrare $c_v$ prima del rilascio, senza doppio conteggio. Le metriche economiche gestionali e contabili di HCM-11 non coincidono necessariamente con i pesi di ottimizzazione. Non esporre punteggi individuali di performance. Nessun bilanciamento carico tra operatori come obiettivo nascosto.

Un esempio di penalità D calcolabile con termini lineari a tratti è:

$$P=\sum_{g\in\mathcal G}\sum_{j=1}^{J} \lambda_j\max(0,a_g-h_j),$$

con $a_g$ durata di un'attesa, soglie $h_j$ crescenti, coefficienti $\lambda_j\ge0$. I pesi e le soglie sono TBD: non introdurre limiti rigidi alle attese a partire dalla sola penalità. Se una pausa obbligatoria cade nell'intervallo, la si esclude dalla misura; la definizione dei buchi esterni al giro e della riserva prudenziale resta da validare. L'esempio dimostra che l'attesa lunga può avere costo marginale crescente senza introdurre nuove preferenze individuali.

**MAT-015 (D) — Esecuzione lessicografica.** Una procedura esatta teorica risolve in sequenza: (1) massimizzare $U$; (2) fissare l'ottimo di $U$ e massimizzare $N$; (3) fissare gli ottimi di $U,N$ e minimizzare $L$; (4) fissare il costo ottenuto e massimizzare $C$. Non serve eseguire quattro solver se il confronto diretto o una ricerca costruttiva sono sufficienti. In tempo limitato, si fissano livelli sulla migliore soluzione valida conosciuta senza chiamarli ottimi se non provati; si conserva il miglior incumbent secondo gerarchia e si segnala il livello effettivamente provato. Un solver scalare con pesi arbitrari può invertire la precedenza e non è consentito. Se si adottano pesi dominanti matematicamente provati, dimostrare i bound, la scala intera e l'assenza di overflow; preferire confronto lessicografico esplicito.

La stabilità del piano limita il dominio delle modifiche consentite; miglioramenti piccoli non attivano automaticamente una ripianificazione. Il costo può guidare confronti tra alternative autorizzabili, ma non autorizza in sé cambi di personale/orario già concordati. Per la prenotazione ordinaria singola, vale il minimo costo incrementale esatto tra i candidati fattibili esaminati allo stesso slot (senza tolleranza generale). In generale, limiti di ricerca e soglie di miglioramento restano TBD. Riferimenti: REQ-OPT-009, REQ-OPT-014, REQ-OPT-015.

**MAT-016 (V/D) — Continuità ricorrente, CON-04.** Una metrica candidata è il numero di assegnazioni di occorrenze a operatori di riferimento per paziente/prestazione; per una serie nuova si può valutare la ripetizione del medesimo operatore in occorrenze successive. La scelta dell'operatore di riferimento (storia valida o prima assegnazione della serie), la normalizzazione nelle visite multiprofessionali e la misura finale sono TBD. Non contare come continuità la sola ripetizione del mezzo o dell'orario.

A parità di $U,N$ e di tutela degli impegni, sia $L^*$ il costo minimo valido conosciuto nel dominio ricorrente pertinente. La formulazione proposta è:

$$\max C(X)\quad\text{s.t.}\quad L(X)\le L^*+\epsilon_{rec},$$

con ulteriore spareggio a minor costo. Il margine può essere assoluto o relativo, purché deterministico, limitato, calibrato e riferito a un dominio confrontabile. Se il riferimento è solo un incumbent, chiamarlo tale e non attribuirgli ottimalità. Non applicare la tolleranza a richieste ordinarie non ricorrenti. La continuità non giustifica minore copertura, ritardi oltre soglia o cambi di accordi senza consenso. REQ-OPT-011, REQ-ECO-001, REQ-ECO-002, REQ-ECO-003.

## 8. Algoritmo A — ricerca ordinaria di slot

**MAT-017 (V/D) — Inserimento senza spostare confermate.** L'istanza parte da una sede, data richiesta, prestazione e finestra autorizzata. Pre-filtrare risorse per qualifica, dotazione, sede, turni e veicoli; scartare intervalli incompatibili prima di calcolare tratte. Considerare i buchi fra impegni protetti, incluse partenza/rientro e ricomposizione equipaggi in sede. Se più professionisti sono richiesti, intersecare le disponibilità e verificare la sincronizzazione di tutti i giri; non limitarsi al primo operatore disponibile.

Per una semplice inserzione fra visite $i$ e $j$, mantenendo ancore fisse e senza rientro intermedio, lo slot $t$ della nuova visita $n$ richiede:

$$t\ge t_i+p_i+\hat\tau_{in}(t_i+p_i),$$
$$t_j\ge t+p_n+\hat\tau_{nj}(t+p_n).$$

Le disuguaglianze sono solo il controllo locale necessario, non sufficiente quando cambiano attesa, rientro, mezzo o disponibilità di altri membri dell'equipaggio. Per estremi del turno usare sede o prefisso reale come predecessore e rientro finale come successore. Il costo incrementale per il candidato $a$ è

$$\Delta L(a)=L(\text{piano con inserimento }a)-L(\text{piano invariato}),$$

sulle porzioni realmente modificate, inclusi rientri e attese; può essere negativo se l'inserimento elimina attese costose. Confrontare costi sullo stesso snapshot. Non moltiplicare nuovamente distanza per passeggeri. La stima del viaggio precedente-succesivo prima dell'inserimento deve essere quella del piano di riferimento, non un valore arbitrario.

Procedura proposta (pseudocodice, non codice di progetto):

```text
INPUT richiesta, snapshot, parametri, budget
seleziona risorse potenzialmente idonee nella sede e data
per ogni slot e combinazione non esclusi con controlli certi:
    costruisci inserzione su piano protetto
    acquisisci soltanto stime necessarie, tramite adattatore backend
    verifica occupazioni, tratte, rientri, sincronizzazione
    se valido: calcola DeltaL e conserva candidato
per ogni orario distinto conserva la combinazione a minimo DeltaL
ordina orari per DeltaL, poi per orario crescente
restituisci i primi cinque, se disponibili, e paginazione degli altri
se data non soddisfatta: ricerca date future ordinate per prossimità
se nessuna soluzione nota: mantieni richiesta pendente con motivazione
```

Il budget è condiviso da ricerca, preparazione delle tratte e validazione: se scade prima dell'esame completo, etichettare le alternative come migliori note e segnalare la ricerca incompleta senza dichiarare minimi globali. Lo spareggio fra combinazioni di identico costo e stesso slot resta TBD; proposta tecnica: ordinamento canonico su identificativi stabili e criteri non discriminatori, senza valore di preferenza del personale. Non mostrare più volte lo stesso orario per risorse differenti. Le alternative di data possono essere precedenti alla data richiesta ma mai retroattive rispetto al momento di prenotazione. Il paziente verifica l'orario, l'amministrativo sceglie e il server rivalida alla conferma. La proposta non riserva risorse. REQ-OPT-005, REQ-OPT-009, REQ-OPT-010, REQ-HUB-009, REQ-HUB-011.

## 9. Algoritmo B — urgenze: ricerca progressiva e ritardi

**MAT-018 (V/D) — Precedenza del territorio, CON-05.** La priorità territoriale è una strategia di ricerca specifica dell'urgenza, non un nuovo termine del costo generale. I livelli sono sequenziali e operano sulla stessa sede. Il criterio economico confronta candidati all'interno del livello applicabile. Una soluzione a basso costo in sede non annulla automaticamente la precedenza territoriale. In assenza di soluzione ammissibile nota entro budget, proseguire secondo criterio di avanzamento e dichiarare se il livello è stato esaurito o soltanto esplorato parzialmente.

| Livello | Procedura | Vincoli e risultato |
|---|---|---|
| 1 — territorio/slot | Cercare uno slot o inserire in un giro di operatore già in servizio; propagare ritardi ai giri connessi. | Non spostare implicitamente accordi; ritardi entro soglie; tutti i viaggi e rientri fattibili. |
| 2 — sede | Cercare personale qualificato e mezzo libero in sede, con percorso completo. | Partenza da sede, servizio e rientro interamente disponibili. |
| 3 — riorganizzazione | Allargare localmente il problema; provare alternative di assegnazione/ordine autorizzabili. | Fino a tre scenari comparabili quando previsto, nessuna deroga ai vincoli duri. |
| 4 — fallback | Supervisione dell'amministrativo sulla richiesta non pianificabile o ricerca inconclusa. | Nessun trasferimento automatico intersede/azienda, nessuno straordinario pianificato. |

Distinzione interna fra slot libero e inserimento con ritardo, condizioni precise di avanzamento/arresto del livello 3 e distribuzione dei budget restano TBD-08. La proposta di procedere appena si trova una soluzione ammissibile del livello prioritario va validata rispetto al limite di tempo e alle alternative richieste. REQ-TER-001, REQ-TER-002, REQ-OPT-005.

**MAT-019 (V/D) — Propagazione del ritardo, CON-01.** Dato un piano di riferimento e una nuova urgenza, calcolare la nuova sequenza operativa prevista per ciascun giro. Nel caso semplice con visite protette e partenza immediata, per $j$ successiva a $i$:

$$\eta_j'=\max(h_j,\eta_i'+p_i+\hat\tau_{ij}(\eta_i'+p_i)).$$

Questa ricorrenza descrive l'arrivo/inizio operativo prudenziale senza anticipare un appuntamento concordato; si usa durata residua stimata per attività in corso, non durata standard già trascorsa. Per equipaggi multipli, l'inizio prudenziale è il massimo delle disponibilità/arrivi dei professionisti necessari; la propagazione continua anche negli altri giri o nei riutilizzi del mezzo dipendenti. Non arrestarsi alla prima visita successiva. L'attesa può assorbire ritardi, ma un vincolo di rientro, una pausa o un conflitto veicolo non si assorbono ignorandoli. Separare ETA nominale e stima prudenziale ove necessario; non presentare una riserva come certezza del ritardo. Il calcolo di conferma deve usare una semantica uniforme delle soglie, da validare.

Per ogni visita confermata interessata $j$:

$$d_j=\max(0,\eta_j'-h_j),\qquad d_j^0=\max(0,\eta_j^0-h_j),\qquad \Delta d_j=\max(0,d_j-d_j^0).$$

Il ritardo totale rispetto all'accordo e l'aggravamento attribuibile all'urgenza sono entrambi registrati; un ritardo già presente non viene cancellato e non è un permesso per aggravarne altri. Per la proposta urgente, applicare prudenzialmente il massimo assoluto al ritardo complessivo di ogni visita interessata, non soltanto al delta; anomalie già fuori soglia devono restare esplicite e non essere presentate come un nuovo scenario conforme. La gestione di urgenza in presenza di ritardi pregressi non risolvibili è oggetto di scenario diagnostico, non deroga automatica.

$$d_{peak}=\max_j d_j,\quad d_{sum}=\sum_jd_j,\quad n_d=\sum_j\mathbf1[d_j>0].$$

Una regola parametrica proposta, non definitiva:

$$\mathrm{AmmissibileUrg}=\mathrm{HardOK}\land(d_{peak}\le D_{max})\land\Psi(d_{sum},n_d,\Delta d,\text{assorbimento},\text{geografia},\text{risorse sede},\text{fine turno}),$$

con $\Psi$ deterministica, calibrata e verificabile. Nessun valore numerico viene fissato. I fattori di $\Psi$ non possono rilassare $D_{max}$ o HardOK. Definire per benchmark soglie assolute, cumulative e casi limite, senza inventare un punteggio opaco o utilizzare dati clinici per classificare l'urgenza. L'uguaglianza al limite è proposta tecnica inclusiva da confermare in chiusura TBD-01, non una nuova soglia aziendale. I ritardi reali si registrano anche oltre limite; la soglia è vincolo di ammissibilità della proposta, non vincolo sui dati osservati. REQ-OPT-006, REQ-URG-001, REQ-URG-002.

Esempio sintetico: visita successiva concordata alle 11:00, inizio operativo già stimato 11:05; dopo urgenza si stima 11:17. Il ritardo totale è 17 min, l'aggravamento è 12 min. Se la successiva visita alle 12:00 non subisce ritardo grazie al vuoto, il suo contributo è 0. Se l'ultima visita termina alle 13:15 e il ritorno prudenziale richiede 20 min ma il turno finisce 13:30, il candidato è non ammissibile indipendentemente da qualunque soglia di ritardo. I numeri non rappresentano parametri HomeCare approvati.

**MAT-020 (V) — Approvazione e accordo paziente.** Ogni scenario di urgenza che produce ritardi mostra visite interessate, ETA prima/dopo, motivi, rientri, eventuali limiti e risorse; richiede verifica amministrativa con i pazienti interessati e approvazione. La verifica non autorizza il motore a riscrivere l'orario concordato. Una reale modifica di tale orario è una distinta modifica amministrativa con nuovo accordo. Riassegnazione critica verso/da operatore offline: non rendere operativa la nuova assegnazione prima della verifica della comunicazione CON-02. REQ-HUB-028, REQ-COM-001, REQ-COM-002.

## 10. Algoritmo C — ricorrenze e richieste multiprestazione

**MAT-021 (V/D) — Pianificazione sulle disponibilità conosciute.** Espandere la richiesta in occorrenze secondo frequenza, numero o periodo autorizzati; ciascuna prestazione mantiene durata, qualifiche, attrezzature e vincoli propri. Conservare identificativo stabile della serie e dell'occorrenza. I sette giorni sono l'orizzonte di ottimizzazione operativa generale, non la durata massima della serie né il limite per le prenotazioni. Un programma a 30 giorni può avere proposte oltre il settimo giorno se i dati sono disponibili. Non supporre turni futuri non caricati. Non creare visite confermate senza risorse.

Procedura: generare occorrenze → identificare date con dati sufficienti → riutilizzare ricerca giornaliera di slot → costruire un primo programma fattibile e confrontare alternative di continuità entro tolleranza → validare l'intero insieme contro occupazioni comuni → proporre conferma anche parziale → conservare residue pendenti con motivazione. Il riferimento economico è confrontabile a uguale copertura e sul medesimo dominio di giorni, non costo medio calcolato su meno visite. Una costruzione greedy può perdere soluzioni globali; misurare qualità e, se necessario, applicare ricerca locale su giorni interessati, senza obbligo di solver globale settimanale. Non fissare stesso orario se non richiesto dalla finestra del paziente. REQ-OPT-011, REQ-OPT-012, REQ-LIF-002.

Alla nuova importazione turni riesaminare residue e confermate coinvolte, senza alterare automaticamente quelle confermate. Le modifiche singola occorrenza/questa e successive e le cessazioni definitive rispettano HCM-03 § 5.1; il passato è immutabile operativamente. Nessuna sospensione/riattivazione dedicata. L'idempotenza impedisce che una nuova importazione produca due occorrenze per la stessa regola. Gli esatti criteri di espansione calendario, date eccezionali e limiti di generazione restano per HCM-07/08.

## 11. Algoritmo D — eventi, ripianificazione locale e scenari

**MAT-022 (V/D) — Aggiornamento reattivo senza solver superfluo.** Ogni fine visita, variazione significativa di posizione autorizzata, assenza, guasto, modifica disponibilità, importazione Excel o richiesta manuale produce un controllo coerente con l'impatto. Per un ritardo assorbito aggiornare ETA e verificare accordi/rientri; nessun solver pesante. Un ritardo contenuto ma che manca l'orario concordato produce comunque segnalazione; non sopprimerlo perché inferiore alla soglia del solver. Se emergono rischio significativo, violazione futura o risorse incompatibili, costruire un sottoproblema con le visite, giri e mezzi effettivamente connessi e produrre proposte localizzate. Allargare il dominio solo se necessario, senza coinvolgere sedi diverse. Conclusioni e alert vanno deduplicati per evento/revisione, non persi in modo silenzioso.

| Evento | Prima risposta | Quando usare ricerca più ampia |
|---|---|---|
| Fine visita / ritardo assorbito | Aggiorna ETA a partire da evento reale; verifica viaggi. | Solo se impatto significativo o incompatibilità. |
| Ritardo con rischio sul prossimo impegno | Mostra ritardo previsto; ricalcola tratte pertinenti. | Se la sequenza protetta non è sostenibile. |
| Assenza / fine anticipata | Registra indisponibilità e obblighi a rischio. | Sostituzione locale; fino a tre scenari comparabili per assenza. |
| Guasto mezzo | Invalida disponibilità, registra eventuale immobilizzazione. | Verifica recupero in sede/mezzo/operatore e giri dipendenti; fino a tre scenari. |
| Import Excel / indisponibilità manuale | Nuovo snapshot autorevole; rileva conflitti. | Riparazioni per gli obblighi interessati; non modificare conferme. |
| Cancellazione semplice | Libera risorse e aggiorna previsioni/storico. | Nessuna proposta automatica di ottimizzazione per la sola cancellazione. |
| Visita non eseguita | Motivo e alert; verifica opportunità di recupero in giornata. | Proposta fattibile previa verifica paziente e approvazione. |
| Visita interrotta | Registra tempi e motivo; aggiorna ETA e alert. | Nessun recupero/ripresa automatici; nuova prenotazione manuale. |
| Controllo D-1 e pre-avvio | Verifica piano consolidato e dati nuovi; riferimento D-1 ore 16 configurabile. | Scenari per anomalie concrete, non ricalcolo completo obbligatorio. |

Riferimenti: REQ-OPS-001, REQ-OPS-005, REQ-STA-004, REQ-STA-012, REQ-STA-014, REQ-VEH-005, REQ-VEH-008, REQ-HUB-008, REQ-HUB-023, REQ-HUB-034, REQ-OPT-014.

**MAT-023 (D) — Costruzione del sottoproblema.** Partire dagli impegni a rischio; includere predecessori e successori necessari, disponibilità e veicoli alternativi nel perimetro autorizzato, dipendenze multioperatore e rientri/preparazione. Congelare attività iniziate, storia ed elementi non modificabili. Costruire una soluzione rapida con inserzione/sostituzione; confrontare scambi locali, spostamenti di assegnazione autorizzabili e, se necessario, CP-SAT. Le nuove stime di viaggio vengono richieste selettivamente dall'adattatore. Rivalidare ciascun candidato sull'intero contesto coinvolto, non solo sul sottoproblema. Una soluzione più economica che cambia inutilmente una confermata non prevale automaticamente.

**MAT-024 (V/D) — Scenari comparativi.** Restituire fino a tre alternative realmente distinte nei flussi che le prevedono (assenze, guasti, ripianificazioni significative e richieste non schedulabili). Non obbligare a produrne tre se meno disponibili. Ogni scenario contiene visite ripristinate/irrisolte, modifiche di risorse e accordi richieste, ETA, indicatori logistici e motivazioni. Deduplicare proposte equivalenti (firma canonica delle assegnazioni/slot e modifiche), non inventare scenari diversi solo nel punteggio. Il criterio tecnico di diversità e la gestione delle parità restano da calibrare; non introdurre un nuovo obiettivo di business. L'amministrativo sceglie e conferma; eventuale mancata reperibilità del paziente/operatore blocca la modifica che ne richiede la verifica. Non sostituire la verifica con la sola emissione di una notifica.

## 12. Selettore adattivo, solver e limiti computazionali

**MAT-025 (V/D) — Portafoglio algoritmico.** Il sistema seleziona automaticamente metodo e budget in funzione della classe, dimensione del dominio e criticità, senza UI di scelta del solver. OR-Tools CP-SAT e Routing sono strumenti candidati per le rispettive classi nell'ambito dello stack approvato; algoritmi Python per controlli, inserzioni e ricerca locale. HiGHS è opzionale se una formulazione MILP risulta utile e la licenza è idonea; non necessario per la prima realizzazione. Nessun Gurobi/licenza solver commerciale a pagamento. Non trattare un Routing standard come soluzione completa per sincronizzazione di equipaggi e vincoli di mezzi condivisi senza modello esplicito. REQ-ARC-006, REQ-ARC-018.

| Classe | Strategia iniziale | Escalation |
|---|---|---|
| Slot singolo ordinario | Enumerazione su griglia, filtro, inserzione e costo. | Intersezioni e ricerca combinatoria locale se multioperatore. |
| Urgenza | Inserzione progressiva e propagazione ETA/soglie. | Ricerca locale e CP-SAT per riorganizzazione del livello previsto. |
| Aggiornamento assorbito | Controllo diretto. | Nessuna escalation senza impatto. |
| Assenza/guasto | Sostituzione greedy, ricerca locale. | CP-SAT su sottoproblema, se utile entro budget. |
| Ricorrenza | Costruzione per giorno e continuità. | Ricerca locale selettiva su programma. |
| Problema esteso | Euristica con incumbent valido. | CP-SAT o formulazione Routing limitata ai casi rappresentabili; eventuale MILP libero. |

Criteri di scelta proposti: numero di visite mobili, cardinalità combinazioni qualifiche, numero di giri dipendenti, dimensione finestre, quantità di dati mancanti, livello di criticità, budget residuo. Soglie numeriche non ancora determinate. Un warm start da euristica è utile solo se realmente compatibile con lo snapshot. Fissare seed nei benchmark, definire tie-break deterministici e controllare effetti di multithreading. Non promettere output identico bit per bit da un solver parallelo se non verificato; rendere riproducibili input, parametri, versione solver e risultato.

**MAT-026 (V/D) — Tempi massimi e arresto anticipato.** Ogni job ha deadline complessiva e budget separabili per acquisizione dati, costruzione, solver, validazione e presentazione del risultato; il solver non consuma il tempo riservato alla validazione. Limiti differenziati e arresto quando il miglioramento ulteriore è irrilevante secondo criteri calibrati. I precedenti esempi di 5 s singolo slot, 10 s urgenza, 15 s riparazione locale, 30 s assenza, 60 s giornaliero e 120 s ricorrenza complessa sono ipotesi da benchmark, non SLA né configurazione fissata. Specificare anche coda e latenza end-to-end; non confondere runtime solver e tempo percepito. La scadenza del budget non autorizza risultati non validati.

Code P1 urgenze/assenze/guasti significativi, P2 slot e ripianificazione ordinaria, P3 controlli/ricorrenze/importazioni, P4 statistiche/report. Proteggere capacità P1 e un servizio minimo delle altre classi con pool e limiti, non soltanto priorità numerica del broker. Isolamento dei carichi per tenant e anti-starvation, valori in HCM-10/14. Ripetizioni di eventi equivalenti non generano job duplicati; job su versione superata possono essere annullati o marcati obsoleti. REQ-ARC-007, REQ-OPT-015.

## 13. Validatore indipendente, esiti e conferma

**MAT-027 (V/D) — Validazione.** Il validatore indipendente non si limita a leggere lo stato dichiarato dal solver; ricostruisce occupazioni temporali, qualifiche/posti, presenza sincrona, sede, attrezzatura, veicoli, tratte direzionali, pause, preparazione e rientro. Controlla accordi protetti, griglia delle nuove visite, modalità di urgenza e relativi limiti, revisioni e qualità delle stime. Condivide semantica e dati del modello, non la stessa assunzione implicita di fattibilità. Restituisce violazioni strutturate con ID requisito e risorsa/occorrerenza autorizzata. Se la proposta presenta violazioni, non viene restituita come fattibile; log tecnico senza dati clinici o posizioni non necessarie. Proposta e validazione non equivalgono a prenotazione.

| Esito matematico | Significato autorizzato |
|---|---|
| `OPTIMAL` | Soluzione valida e ottimalità dimostrata sul dominio e gerarchia dichiarati. |
| `FEASIBLE` | Soluzione valida; ottimalità non dimostrata. |
| `INFEASIBLE_PROVEN` | Dimostrazione valida di infattibilità sul dominio completo dichiarato, dati sufficienti. |
| `TIME_LIMIT_FEASIBLE` | Deadline raggiunta, incumbent valido; presentabile come soluzione nota. |
| `TIME_LIMIT_NO_SOLUTION` | Nessun incumbent valido entro limite; ricerca inconclusa. |
| `SEARCH_EXHAUSTED_SUBDOMAIN` | Nessuna soluzione nel sottoinsieme esplorato; non prova infattibilità globale. |
| `DATA_UNAVAILABLE` | Dati necessari mancanti o non riutilizzabili; conferma interessata bloccata. |
| `STALE_RESULT` | Revisioni input superate; richiede rivalidazione/nuova ricerca. |
| `ERROR` | Fallimento tecnico; non costituisce impossibilità matematica. |

I nomi sopra sono proposte di contratto HCM-08, non enum già implementati. Esito matematico è distinto da stato job, fattibilità corrente della visita e conferma. Un piano parziale di riparazione deve indicare gli obblighi irrisolti; non classificarlo come piano globale interamente fattibile. Non chiamare `INFEASIBLE_PROVEN` un fallimento dovuto a filtro euristico, dati insufficienti o vincoli mal rappresentati. REQ-OPT-015, REQ-OPT-016, REQ-ARC-018.

**MAT-028 (V/D) — Conferma atomica.** La conferma è operazione backend autorizzata, non del worker. Rileggere revisioni correnti e ambito permessi; verificare orario/paziente e comunicazione critica ove richiesti; eseguire validatore su risorse e dati aggiornati; proteggere il controllo e il commit da concorrenti tramite transazione e serializzazione/lock pertinenti, incluso intero itinerario interessato, non solo singole finestre visita. Se un altro amministrativo conferma per primo o importa nuovi turni, la proposta obsoleta viene rivalidata; nessuna sovrascrittura silenziosa. Solo commit valido pubblica visita e storico/outbox coerenti. La notifica non è transazione di conferma; l'offline non riserva risorse. REQ-HUB-011, REQ-HUB-031, REQ-ARC-017, REQ-COM-002.

## 14. Esempi di verifica matematica e operativa

I seguenti casi sono dati sintetici per futura implementazione, non test già eseguiti. Le durate/soglie sono esclusivamente input di prova.

| ID | Caso | Risultato atteso |
|---|---|---|
| MT-01 | Nuovo inizio possibile 10:07; prossimo vincolo consente 10:15. | Slot 10:15; nessun arrotondamento del viaggio o durata. |
| MT-02 | Primo istante 10:07, ma 10:15 non consente il viaggio successivo. | Nessuno slot 10:15. |
| MT-03 | Visita finisce 12:50, turno 13:00, rientro prudenziale 15 min. | Scarto, nonostante servizio entro turno. |
| MT-04 | Turno spezzato con pausa 12–14; proposta di servizio o viaggio che attraversa pausa. | Scarto; nessuna pausa automaticamente spostata. |
| MT-05 | Visita richiede due OSS; un solo OSS con doppia qualifica. | Copertura insufficiente; non conteggiare due posti allo stesso operatore. |
| MT-06 | Visita richiede OSS e infermiere; due mezzi arrivano a istanti differenti. | Inizio comune compatibile per entrambi o scarto. |
| MT-07 | Due persone viaggiano sullo stesso veicolo e stesso blocco. | Una sola percorrenza veicolare, occupazione di entrambi gli operatori. |
| MT-08 | Due blocchi distinti dello stesso mezzo si sovrappongono di un minuto. | Scarto anche se visite non si sovrappongono. |
| MT-09 | Due blocchi adiacenti in sede con preparazione di 10 min. | Secondo blocco non fattibile se parte prima dei 10 min. |
| MT-10 | Operatore cambia mezzo sul territorio per guadagnare tempo. | Scarto. |
| MT-11 | Risorsa qualificata ma appartenente a sede diversa non trasferita. | Esclusa prima delle chiamate viaggio. |
| MT-12 | Dotazione necessaria dichiarata mancante. | Candidato non verificato come disponibile; alert, non cancellazione automatica. |
| MT-13 | Due slot dello stesso orario, DeltaL 3 e 5. | Mostrare una sola combinazione a costo 3 (caso ordinario). |
| MT-14 | Sei slot unici fattibili con costi noti. | Cinque migliori, altri accessibili; parità di costo per orario. |
| MT-15 | Data desiderata senza slot; giorno precedente ancora futuro disponibile. | Proporre alternativa per prossimità, non solo date successive. |
| MT-16 | Urgenza territoriale ammissibile, sede meno costosa. | Applicare precedenza livello territoriale, non confronto economico globale tra livelli. |
| MT-17 | Urgenza produce ritardo oltre soglia su seconda visita successiva. | Scarto anche se la prima è entro soglia. |
| MT-18 | Ritardo urgente entro soglia, ma rientro fuori turno. | Scarto per vincolo duro. |
| MT-19 | Urgenza entro soglia senza approvazione/verifica pazienti. | Proposta non confermata; accordi invariati. |
| MT-20 | Ritardo effettivo maggiore della soglia. | Registrare realtà e alert; non scartare l'evento reale. |
| MT-21 | Due programmi ricorrenti con uguale copertura; migliore continuità entro tolleranza. | Favorire continuità secondo regola, senza richiedere stesso orario. |
| MT-22 | Programma più continuo ma copre una visita in meno. | Non prevale per continuità. |
| MT-23 | Serie 30 giorni, turni disponibili 20 giorni. | Proposte anche oltre giorno 7, residue pendenti. |
| MT-24 | Import Excel rende incompatibile visita già confermata. | Conservare conferma, fattibilità negativa e proposta, non cancellazione. |
| MT-25 | Fine visita in ritardo, interamente assorbito dal vuoto. | ETA aggiornato e verifica; nessun solver pesante. |
| MT-26 | Ritardo lieve sotto soglia solver ma oltre orario concordato. | Segnalazione comunque. |
| MT-27 | Annullamento semplice libera un buco. | Nessun nuovo scenario di ottimizzazione per il solo annullamento. |
| MT-28 | Provider indisponibile, dati validi mancanti. | Nessuna nuova conferma interessata; piani confermati preservati. |
| MT-29 | Timeout con incumbent valido. | Soluzione nota, nessuna attestazione di ottimalità. |
| MT-30 | Timeout senza incumbent o ricerca limitata esaurita. | Inconclusa sul dominio globale. |
| MT-31 | Riassegnazione critica a seguito di modifica mentre operatore offline. | Verifica amministrativa prima di rendere eseguibile nuova assegnazione. |
| MT-32 | Due amministrativi confermano proposte sul medesimo mezzo. | Prima valida prevale; seconda rivalidata/respinta. |
| MT-33 | Evento ripetuto e revisione identica. | Dedup; nessuna duplicazione di visita o ricalcoli equivalenti. |
| MT-34 | Stessa visita stimata in ritardo e poi conclusa. | Concordato, stimato, effettivo distinti; storico coerente. |
| MT-35 | Intervallo di rientro intermedio sopra soglia ma viaggio via sede non fattibile. | Attesa sul territorio se altrimenti ammessa; mai violare prossima visita. |
| MT-36 | Già in corso un giro con posizione veicolo non aggiornata. | Nessuna falsa posizione live; nuova assegnazione solo se stime sufficienti. |

## 15. Benchmark, metriche e piano di calibrazione

**MAT-029 (V/D) — Benchmark riproducibile.** Generatore sintetico in dev/staging con seed, date, sede, disponibilità, finestre, qualifiche multiple, equipaggi, veicoli, attrezzature e matrici viaggio note. Simulare giornata/settimana/mese ed eventi (assenza, guasto, ritardo, cancellazione, nuove importazioni, perdita rete/provider). Dati clinici e personali reali esclusi. Confrontare strategie sullo stesso input e budget; costruire istanze piccole con soluzione esaustiva o provata, istanze grandi per qualità/tempo. Eseguire validazione indipendente anche sull'oracolo, con casi deliberatamente impossibili. Per traffico e provider usare simulazioni riproducibili e test reali limitati; benchmark non autorizza uso non conforme dei dati o GPS.

Metriche: percentuale di proposte valide, violazioni dure (obiettivo zero), copertura urgente e totale, costo logistico e componenti $K,V,A,P$, continuità, stabilità del piano (numero modifiche e impatti, come metrica diagnostica), numero di alternative utili, percentuale di timeout con/senza incumbent, qualità rispetto a bound/ottimo quando disponibili, latenza p50/p95/p99 end-to-end e solver, tempo coda, CPU/RAM, chiamate provider e costo stimato, validità dei dati e scarti per indisponibilità. Confronti per dimensione e classe, non media unica; documentare hardware, versioni, seed, thread, parametri, dati e durata. L'indice di gap va mostrato solo quando il bound è valido per il livello obiettivo e dominio dichiarati.

Sequenza di calibrazione: (1) validatore e casi minimi; (2) filtro e inserzione ordinaria; (3) buffer e sensibilità ai tempi; (4) urgenza e impatto cumulativo; (5) equipaggi/guasti/ricorrenze; (6) funzione costo/penalità/continuità; (7) time limit, soglie di escalation e pool; (8) prove carico/failure e conferme concorrenti. Se i requisiti non sono soddisfatti, modificare algoritmo o infrastruttura proposta senza ridurre arbitrariamente qualità, copertura o sicurezza. Le scelte che cambiano regole operative, costi sostanziali o responsabilità vengono sottoposte all'utente. HCM-14 definisce test e criteri di rilascio; HCM-10 il dimensionamento dopo benchmark. REQ-ARC-019, REQ-ARC-020.

## 16. Registro parametri e decisioni aperte

| Parametro o decisione | Stato | Modalità di chiusura |
|---|---|---|
| Due priorità; griglia 15 min; cinque slot; fino a tre scenari; orizzonte generale 7 gg | V | Verificare comportamento, non ricalibrare. |
| Buffer: attivo/disattivo, percentuale/min/max | TBD-18 | Benchmark stime e fattibilità; configurazione azienda/sede secondo HCM-03. |
| Rientro intermedio e vuoto rilevante; preparazione mezzo | TBD-18 | Casi di turno e riutilizzo; verifica regole operative. |
| Limite assoluto urgente, funzione Psi, ritardi pregressi e confini | TBD-01/08 | Scenari riproducibili e validazione operativa; nessuna deroga automatica. |
| Fattori per escalation ritardi e miglioramento significativo | TBD-18/26 | Benchmark; alert mancato accordo resta obbligatorio. |
| Coefficienti c_k,c_v,c_a, penalità P e unità | TBD-07 | Calibrare su dati autorizzati; separare metriche contabili. |
| Continuità, tolleranza specifica, riferimento del costo | TBD-06/07 | Prove a uguale copertura e casi multiquali/ricorrenze. |
| Spareggio fra risorse allo stesso slot; diversità scenari | TBD-07/26 | Determinismo, stabilità e assenza di preferenze individuali. |
| Regole precise di avanzamento ricerca urgente, budget per livello | TBD-08 | Valutare casi di dominio non esaurito e fallback. |
| Orizzonti di ricerca alternative, limiti per ricorrenza | TBD | Progettare senza imporre limite prenotazioni 7 giorni. |
| Fasce tempo viaggio, cache lecita, budget chiamate, freschezza GPS | TBD-18/19 | HCM-08/10, verifiche provider, privacy e test. |
| Secondi/unità interne, scala costi CP-SAT, limiti overflow | D/TBD | Prototipo e prove di casi limite; nessuna approssimazione che renda fattibile una violazione. |
| Modello effettivo CP-SAT/Routing, soglie selettore, thread/time limit | TBD-26 | Benchmark per classe, mantenere validatore indipendente. |
| Gestione vincoli diagnostici e confronto di riparazioni parziali | TBD | Test con obblighi irrisolvibili; presentare esplicitamente impatti all'amministrativo. |
| Regole di input per finestre, pause, attrezzatura per ruolo e stati eseguibili | D/TBD | HCM-07/08/09, senza introdurre nuove autorizzazioni o inventario. |

I riferimenti TBD numerati riprendono HCM-02/HCM-03; le righe non numerate sono dettagli ingegneristici di HCM-06. Configurabilità non significa libertà di alterare vincoli duri; la delega di configurazione prevista da HCM-04 resta necessaria. Non fissare limiti di costo o di runtime di produzione senza misurazione. Non attivare GPS prima delle verifiche giuridiche e tecniche pertinenti. Non imporre all'utente di scegliere il solver o le unità interne; coinvolgerlo solo se i benchmark richiedono cambiamenti sostanziali.

## 17. Tracciabilità delle decisioni matematiche

| Decisione HCM-02 | Stato | Formalizzazione HCM-06 |
|---|---|---|
| 4.1.1 — REQ-OPT-001 | vigente | MAT-007–015; vincoli duri prima degli obiettivi. |
| 4.1.2 — REQ-OPT-002 | superata | Nessuna gerarchia alternativa; § 7. |
| 4.1.3 — REQ-OPT-003 | vigente / TBD | MAT-014–016, costo e gerarchia. |
| 4.1.4 — REQ-OPT-004 | vigente | MAT-025–027, selettore adattivo. |
| 4.1.5 — REQ-OPT-005 | vigente | MAT-017–020, ordinaria e urgenze. |
| 4.1.6 — REQ-OPT-006 | vigente / TBD | MAT-019, propagazione e soglie. |
| 4.1.7 — REQ-OPT-007 | vigente / TBD | MAT-005, buffer. |
| 4.1.8 — REQ-OPT-008 | vigente | § 3.3, griglia. |
| 4.1.9 — REQ-OPT-009 | vigente / TBD | MAT-017, costo per slot. |
| 4.1.10 — REQ-OPT-010 | vigente | MAT-017, cinque slot. |
| 4.1.11 — REQ-OPT-011 | vigente / TBD | MAT-016, MAT-021, ricorrenze. |
| 4.1.12 — REQ-OPT-012 | vigente | MAT-021, orizzonti e residue. |
| 4.1.13 — REQ-OPT-013 | vigente / verifiche | MAT-005/006, provider e traffico. |
| 4.1.14 — REQ-OPT-014 | vigente | MAT-022–024, trigger e scenari. |
| 4.1.15 — REQ-OPT-015 | vigente / TBD | MAT-026/027, budget ed esiti. |
| 4.1.16 — REQ-OPT-016 | vigente | MAT-006/027, dati mancanti. |
| 8.1.18 — REQ-ARC-018 | vigente / TBD | MAT-025–028, portafoglio algoritmico. |
| 8.1.19 — REQ-ARC-019 | vigente | MAT-029, benchmark e test. |
| CON-01 | vigente | MAT-003, MAT-019/020, orario e ritardo. |
| CON-02 | vigente | MAT-004, MAT-020/028, offline. |
| CON-03 | vigente | MAT-004, MAT-011/028, fattibilità. |
| CON-04 | vigente | MAT-016/021, continuità. |
| CON-05 | vigente | MAT-018, territorio. |
| CON-06 | vigente | HCM-04; MAT-004/028, nessuna eseguibilità senza autorizzazione. |
| CON-07 | vigente | HCM-04; MAT-003/028, storico e conservazione separati dal solver. |

## 18. Esito della formalizzazione, limiti e revisioni

La specifica conserva il modello generale lessicografico, la particolarità delle ricorrenze e la strategia progressiva delle urgenze. Introduce come decisioni di progettazione preliminare la rappresentazione a blocchi con sincronizzazione, i vincoli di occupazione, le formule di propagazione del ritardo e costo, i contratti del validatore e i casi di verifica. La scelta della rappresentazione non impone un solver globale né implica nuova funzionalità. Le convenzioni D possono essere raffinate durante la progettazione tecnica purché preservino i requisiti; i dettagli TBD non sono autorizzazioni a decidere nuovi comportamenti sostanziali senza confronto.

Limiti: i documenti consolidati disponibili non costituiscono una trascrizione verificata di ogni decisione originale; le formule sono di riferimento e non sono state ancora implementate o risolte con OR-Tools; i benchmark, le prove di concorrenza, la verifica delle licenze e delle API e l'accertamento giuridico della geolocalizzazione devono ancora essere svolti. In particolare i valori economici, le soglie e i time limit non sono stati scelti. La valutazione degli scenari parziali e il trattamento dei ritardi pregressi richiedono specifiche applicative e test. Non risultano decisioni aziendali sostanziali da sottoporre immediatamente all'utente; eventuali modifiche necessarie dopo prototipi e benchmark saranno segnalate.

| Versione | Data | Revisione |
|---|---|---|
| 1.0.0-draft | 29 novembre 2026 | Prima formalizzazione matematica e algoritmica, basata sui documenti consolidati HCM-01–05. |

**Fine del documento HCM-06.**
