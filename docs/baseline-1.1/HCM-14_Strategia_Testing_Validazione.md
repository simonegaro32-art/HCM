# HCM-14 — Strategia di testing e validazione

**Progetto:** HomeCare Management 2.0  
**Versione:** 1.0.0-draft.2  
**Data:** 1 dicembre 2026  
**Stato:** specifica di collaudo preliminare; nessun test applicativo eseguito.  
**Autorità:** HCM-02 draft.2, HCM-12 e HCM-13; dettagli tecnici HCM-03–11.  
**Successivi:** HCM-15 (roadmap), HCM-16 (Agent Harness).

## 1. Scopo, precedenze e criteri di validazione

La decisione 8.1.19 (REQ-ARC-019) impone un processo di verifica multilivello, riproducibile, con dati sintetici, clock simulato, prove matematiche, carico, guasto, sicurezza, integrazioni limitate e UAT. La decisione 8.1.20 (REQ-ARC-020) richiede test durante tutte le milestone, non solo al termine. Non è previsto un MVP operativo incompleto. La scelta e l'investimento nella cloud definitiva seguono i benchmark, non precedono la realizzazione completa.

Questo documento definisce **come verificare**, non modifica i requisiti. Le prove e i meccanismi di collaudo qui introdotti sono formalizzazioni tecniche D. I valori esemplificativi delle fixture non costituiscono configurazioni aziendali. Gli obiettivi numerici preliminari sono trattati separatamente dai vincoli duri e non sono SLA dimostrati. La trascrizione integrale originaria resta da verificare (TBD-16); la baseline disponibile è HCM-02 draft.2, 192 decisioni numerate e 21 requisiti CON. Una voce assorbita e una superata non diventano feature autonome ma conservano prove di non regressione.

La fonte normativa di ogni comportamento è HCM-02, interpretata secondo le precedenze HCM-12. HCM-03 precisa regole, HCM-04 sicurezza, HCM-05 architettura, HCM-06 matematica, HCM-07 dati, HCM-08 contratti, HCM-09 UX, HCM-10 rilascio, HCM-11 KPI. HCM-13 resta la matrice di riferimento: l'appendice di HCM-14 ne integra i collegamenti mancanti senza riscrivere gli ID già assegnati. In caso di discordanza non cambiare un requisito per far passare il test: aprire una discrepanza documentale, risolverla secondo HCM-12 e aggiornare le fonti pertinenti.

## 2. Livelli di test e responsabilità

| Livello | Perimetro e oracolo | Strumenti candidati | Frequenza proposta |
|---|---|---|---|
| L01 — statico | Formattazione, tipi, lint, import, segreti, licenze, integrità riferimenti documentali | Ruff/mypy, ESLint/TypeScript, Gitleaks, analisi dipendenze | Ogni PR |
| L02 — unità | Regole pure di dominio, intervalli, stati, costi, buffer, conversioni, calcolo KPI | Pytest, Vitest/Jest | Ogni PR |
| L03 — proprietà | Generazione vincolata, invarianti e metamorfismi; input deliberatamente invalido | Hypothesis, generatori deterministici | Ogni PR, corpus esteso periodico |
| L04 — persistenza | PostgreSQL reale, RLS, FK, exclusion constraint, transazioni, migrazioni | Pytest con container dedicati | Ogni PR pertinente |
| L05 — contratto | REST/OpenAPI, errori, WS, eventi, adattatori, idempotenza | Pytest, client generati, mock controllati | Ogni PR pertinente |
| L06 — integrazione | Moduli, DB, RabbitMQ/Celery, outbox, storage, autorizzazioni e retry | Ambiente compose di test | Ogni integrazione |
| L07 — UI hub | Flussi reali e stati di errore, navigazione e accessibilità | Playwright, test componenti | Ogni PR pertinente e staging |
| L08 — Android | Agenda, mappa, checklist, chat, cache, revoca, OS e aggiornamento | Test RN, emulatori e dispositivi reali, Maestro/Detox candidati | Integrazione e release |
| L09 — matematica | Oracolo indipendente, istanze esatte piccole, benchmark grandi | Python, OR-Tools, enumerazione indipendente | Modifiche al motore e benchmark release |
| L10 — prestazioni | Load, stress, spike, soak, fairness e saturazione | k6/Locust candidati e telemetria | Milestone pertinenti e release |
| L11 — resilienza | Timeout, perdita connessione, arresto worker, restore, compatibilità | fault injection isolata, strumenti provider/DB | Staging e release |
| L12 — sicurezza | SAST/SCA/DAST, permessi, audit, isolamento, pentest indipendente | CodeQL/Dependabot/Trivy/ZAP candidati | Continuo; pentest prima del go-live e periodico |
| L13 — UAT | Scenari operativi con ruoli reali ma dati sintetici | Sessioni guidate con checklist e feedback | Milestone e M11 |

Le librerie e gli strumenti sono candidati da confermare in HCM-16/M01 per compatibilità, licenze e costi; non autorizzano acquisti. Non serve un ambiente aggiuntivo permanente se CI effimera e staging separato soddisfano i test. Il responsabile della modifica scrive le prove, un revisore controlla la semantica dei casi; la validazione matematica deve essere indipendente dal generatore di soluzioni. La Direzione o il referente aziendale valida i flussi operativi; i responsabili autorizzati di sicurezza/privacy e infrastruttura attestano i rispettivi gate. Questi sono incarichi di progetto, non nuovi ruoli applicativi. L'approvazione umana del rilascio rimane obbligatoria.

## 3. Ambienti e gestione dei dati

**TST-001 — Separazione.** Dev, CI e staging usano credenziali, storage, code e database distinti da produzione; le suite non devono poter risolvere credenziali produttive. CI usa database e broker effimeri dove possibile, con schema applicato da migrazioni vere. Usare PostgreSQL reale per RLS e vincoli temporali, non SQLite come sostituto. Android usa SQLite cifrato secondo HCM-04/07/08; i test di cifratura e Keystore avvengono anche su dispositivo/emulatore adeguato. Staging usa la stessa architettura logica del candidato produttivo, senza richiedere uguale dimensione iniziale.

**TST-002 — Dataset.** Generare persone fittizie, indirizzi sintetici o coordinate artificiali con matrice di viaggio mock; non usare indirizzi reali associati a identità, PAI, dati clinici o allegati di pazienti. Email verso sink controllato, push verso dispositivi di test, storage isolato, nessuna telefonata. Dati realmente anonimizzati solo quando autorizzati e valutati; la pseudonimizzazione non basta. Non esportare payload personali in CI, log, issue, screenshot o artefatti. I dataset di carico si eliminano dopo la prova secondo regole di ambiente. I test su GPS reale richiedono preventiva autorizzazione giuridica e tecnica; mock e simulazione restano disponibili senza tale attivazione.

**TST-003 — Clock.** Iniettare un clock applicativo controllabile per date, scadenze, timeout logici, turni, ricorrenze, annunci, retry, revoche e controlli D-1. Usare timestamp UTC e interpretazione locale della sede, con test su ora legale/solare, mezzanotte, fine mese, anno bisestile, intervalli esattamente adiacenti e scadenza esatta. Il clock monotono reale misura prestazioni e timeout tecnici: non confondere accelerazione della simulazione con latenza misurata. Verificare anche la divergenza orologio dispositivo/server e manipolazione orologio offline; la decisione tecnica sulla validità offline resta TBD-09.

## 4. Generatore sintetico riproducibile

**TST-004 — Contratto del generatore.** CLI/script in `tests/fixtures` o `scripts/` secondo struttura HCM-05, solo dev/staging, nessuna GUI del prodotto. Parametri proposti: seed intero, data base, zona oraria, numero tenant, sedi per tenant, operatori, veicoli, distribuzione qualifiche, turni e pause, finestre, durate, frequenza ricorrenze, quote urgenze, equipaggi multipli, attrezzature mancanti, matrice tempi/distanze, eventi, profilo guasti e orizzonte simulato. Il seed governa tutti i sorteggi, con ordine deterministico e sub-seed distinti per risorse, richieste, rete e guasti. Versionare il formato; registrare versione generatore, seed e parametri. Il caricamento deve usare le normali invarianti del dominio per le fixture valide; le fixture volutamente corrotte entrano soltanto nei test negativi dedicati, non come dataset operativo apparentemente corretto.

| Entità | Generazione | Controllo |
|---|---|---|
| Tenant e sedi | Almeno due tenant e due sedi nei profili di isolamento | Risorse omonime e identificativi noti, scope esclusivi |
| Operatori | Qualifiche singole/multiple, sede principale e trasferimento, turni interi/spezzati | Nessun overlap nei validi; violazioni create intenzionalmente nei negativi |
| Veicoli | Calendari, guasti e indisponibilità; rientri | Nessun trasferimento implicito, occupazioni separate dagli stati |
| Cataloghi | Durata, qualifiche/count, extra e attrezzature | Cataloghi aziendali indipendenti, modifiche per singola visita |
| Pazienti/richieste | Identità fittizie, accesso domicilio, finestre, priorità, ricorrenze, multiprestazione | Nessun dato clinico; orizzonti oltre 7 giorni |
| Viaggi | Matrice asimmetrica con fasce orarie e percorsi sintetici, errori e freschezza | Leggi di viaggio dichiarate, no simmetria assunta, ritorni espliciti |
| Eventi | Assenze, guasti, ritardi, import Excel, fine visita, nuove urgenze, revoche | Sequenza e timestamp stabili, duplicati e fuori ordine controllati |
| Chat/file | Messaggi, annunci, piccoli documenti sintetici, errori OCR e allegati di test | Nessun dato reale; quarantena, scope e retention |

**TST-005 — Profili di riferimento.** Le scale seguenti sono fixture indicative, non stime del carico aziendale né impegni di capacità. Il dimensionamento reale deriva da misurazioni e dati operativi aggregati autorizzati.

| Profilo | Finalità | Configurazione indicativa |
|---|---|---|
| MICRO | Oracolo esaustivo e casi limite | 1 sede, 1–3 operatori, 1–3 mezzi, 1–8 visite; minuti di viaggio noti |
| BASE | Flussi end-to-end | 2 tenant, 2 sedi ciascuno, 4 operatori/sede, 3 mezzi/sede, 12 visite/sede/giorno |
| DENSE | Saturazione, urgenze, qualifiche rare | BASE, finestre strette, risorse scarse, più urgenze concorrenti |
| LONG | Ricorrenze e import | Calendario simulato di 30 giorni, turni spezzati, richieste che eccedono 7 giorni |
| OFFLINE | Sync, revoca e coda | BASE, almeno due device per account e interruzioni controllate |
| SCALE | Benchmark | Aumento a gradini di tenant/sedi/operatori/visite/utenti simultanei; arresto controllato secondo capacità |
| FAIL | Continuità | BASE o SCALE, eventi e indisponibilità deterministici |

Creare famiglie fattibili mediante costruzione di un piano-test noto, poi derivare richieste e disponibilità. Il piano noto è un testimone, non necessariamente ottimo. Per famiglie infattibili introdurre incompatibilità dimostrabili (nessuna qualifica richiesta, nessun veicolo per l'intervallo, durata + viaggio > turno, equipaggio impossibile, finestra vuota); l'oracolo deve dimostrare la contraddizione, non assumere che un timeout sia una prova. Le istanze casuali non etichettate rimangono a esito incerto finché il validatore/oracolo non fornisce evidenza. Conservare casi minimi riproducibili per regressione con seed, mutazione e causa.

**TST-006 — Manifest.** Ogni dataset ha identificativo, hash input canonico, versione del generatore/schema, seed, parametri, clock base, matrice viaggio e profilo, tipo di fattibilità noto/ignoto, vincoli e valori fixture. Rieseguire la stessa versione con stesso input per ottenere contenuto canonico identico (escludere metadati non deterministici dichiarati). Per solver con parallelismo non promettere percorso interno identico: confrontare validità e obiettivi, registrando thread/seed/parametri; per oracolo usare esecuzione deterministica se possibile.

## 5. Verifica funzionale, integrazione e concorrenza

**TST-007 — Criteri e transizioni.** Per ciascun CA definire almeno una prova osservabile e, quando applicabile, negativa, boundary e regressione. Verificare stato iniziale, evento, risultato, side effect e assenza di side effect proibiti. Testare per ogni transizione autorizzata anche soggetti non autorizzati, versioni obsolete e retry. Una richiesta pendente non è una visita confermata; un piano proposto non riserva risorse, una conferma non dimostra fattibilità corrente, una consegna non equivale a lettura. Cancellazione semplice libera risorse senza generare ottimizzazione non richiesta; modifiche e imprevisti non cambiano silenziosamente gli appuntamenti. Per ricorrenze testare conferma parziale, modifica singola vs future, interruzione definitiva, mantenimento storico, ripianificazione da nuovo Excel senza limite di prenotazione a sette giorni.

**TST-008 — DB.** L'oracolo non è soltanto risposta HTTP: leggere snapshot autorizzato del DB e verificare invarianti, versioni, audit, outbox e occupazioni. Usare transazioni simultanee con barriera controllata, non semplici chiamate seriali. Due conferme sovrapposte per la stessa risorsa: al più una riesce; quella perdente riceve conflitto e proposta obsoleta. Conferme non sovrapposte devono poter procedere, senza blocco globale ingiustificato. Testare contemporaneamente import Excel, guasti, cambi sede, revoca di account, modifica durata e conferma; nuova disponibilità può invalidare fattibilità esistente senza eliminare conferma. Ripetere race con operatori, veicoli, itinerari e gruppi multidisciplinari; verificare vincoli di rientro e trasferimento. Rollback lascia né assegnazioni parziali né eventi pubblicati per transazioni fallite. Il dispatcher deve poter ripetere la pubblicazione, il consumer deduplicare; non pretendere exactly-once del broker. Revalidare connessioni e contesto tenant riusati dopo eccezione e rollback.

**TST-009 — API e realtime.** Validare schema richiesta/risposta, errori, ETag/versione se previsti dal contratto HCM-08, paginazione, filtri, permessi per oggetto e azione, idempotenza stesso payload e rifiuto della stessa chiave per comando incompatibile. Simulare risposta persa dopo commit; retry non duplica visita, allegato, chat o evento. Testare subscribe WS non autorizzata, cambio scope, revoca, riconnessione, cursor gap, duplicate e ordine inverso: riallineamento attraverso REST e fonte DB. I messaggi di notifica non contengono dati eccedenti; fuori turno non inviare push nemmeno urgente, memorizzare messaggio e riepilogo al turno successivo. Verificare pausa interna vs intervallo tra turni separati. Testare contratti OpenAPI generati e backward compatibility con versione Android supportata; non vincolare test a dettagli privati di libreria.

**TST-010 — Import Excel.** Dataset con formato standard e mapping salvati, righe e calendari, settimane e mesi, turni spezzati, pause, duplicati, celle vuote, codici errati, date locali, file non supportato e import ripetuto. Anteprima evidenzia errori bloccanti e nessun commit parziale; l'ultimo Excel confermato prevale nell'ambito coperto, non su sedi/periodi estranei. Le visite non fattibili restano confermate e segnalate; il sistema propone alternative e richiede conferma. Testare mapping, matching e confini quando TBD-20 formalizzato. L'input da Excel e futuro adapter API devono condividere modello interno; nessun parser universale inventato.

**TST-011 — Verifica UI.** L'hub e l'app sono verificati sui comportamenti HCM-09, non pixel identici a prototipi non recuperati. Test positivi e negativi per selezione sede, filtri condivisi, bozze, dashboard personali, visibilità alert obbligatori, stati di disponibilità e conflitto, loading, rete assente, errore autorizzazione, annullamento senza modifiche, conferma esplicita e feedback. Verificare tastiera e focus nell'hub, contrasto, etichette accessibili e dimensioni schermo ragionevoli; per Android interazioni touch, font ingrandito, permessi OS e navigazione esterna. Non trattare un pulsante nascosto come controllo di sicurezza: il backend deve negare il comando diretto. Testare su dispositivi Android reali rappresentativi dopo definizione min OS, inclusa applicazione in background, processo terminato, perdita rete e riavvio. Non pretendere iOS nel primo rilascio.

## 6. Offline, eventi e revoche

**TST-012 — Matrice sincronizzazione.** Ogni flusso offline è provato con cache valida, rete persa prima/dopo commit, processo Android terminato prima/dopo persistenza locale, crash dopo ACK, duplicato, ordine invertito, cambio piano da hub, riassegnazione critica, nuovo turno e scadenza. Registrare UUID comando, stato outbox locale, receipt server e versione. Le azioni eseguite e correttamente registrate nel normale funzionamento non devono perdersi né essere applicate due volte. Eventi incompatibili sono segnalati, non sovrascritti silenziosamente. Riassegnazione critica non è resa eseguibile senza verifica dell'avvenuta comunicazione; se la verifica non è possibile, resta bloccata. Cache vecchia non certifica un nuovo piano e non consente una conferma offline. Verificare protezione dei dati a riposo e accessibilità minima, anche dopo switch sede/account.

| Caso | Iniezione | Invariante |
|---|---|---|
| SY-01 | Crash prima/dopo inserimento evento locale | Azione confermata localmente ha record persistente; azione non confermata non viene simulata come registrata |
| SY-02 | Server commit, risposta persa | Ritrasmissione produce unica applicazione e receipt coerente |
| SY-03 | Due dispositivi, ordine opposto degli eventi | Duplicati scartati; conflitti reali rilevati senza falsa conclusione |
| SY-04 | Riassegnazione operatore offline | Nuovo assegnatario non eseguibile prima della verifica amministrativa |
| SY-05 | Scadenza titolo offline | Nessuna ulteriore operazione protetta usando titolo scaduto; gestione sicura visita in corso da formalizzare |
| SY-06 | Revoca durante disconnessione | Alla riconnessione revoca applicata prima di nuove operazioni protette; eventi pendenti trattati secondo policy |
| SY-07 | Wipe remoto | Solo dati HomeCare; richiede connettività; evidenziare eventuale perdita non sincronizzata; nessun effetto su dati già ufficiali |
| SY-08 | Aggiornamento obbligatorio durante visita | Salvaguardia eventi pendenti e percorso sicuro; comportamento definitivo secondo TBD-10/23 |
| SY-09 | Cambio temporaneo di sede | Vecchi scope non accessibili oltre regole autorizzate; no perdita dei dati ufficiali |
| SY-10 | Ripristino DB con device ancora offline | Riconciliare cursori/receipt senza replay cieco o perdita silenziosa |

La prova della revoca offline non può dimostrare cancellazione istantanea senza connessione. Distinguere limite intrinseco, perdita eccezionale conseguente a wipe/guasto e perdita anomala nel funzionamento normale. Definire i casi esatti di conservazione e trattamento degli eventi pendenti prima dell'accettazione finale; non usare la necessità di sync come motivo per riaprire accesso revocato. TBD-09/10 e CON-02/06.

## 7. Validazione matematica e algoritmica

**TST-013 — Oracolo e indipendenza.** Il validatore HCM-06 ricostruisce occupazioni, itinerari, assegnazioni, requisiti e costi dalla soluzione e da snapshot immutabile. Non deve usare come prova della fattibilità lo stesso flag del solver né chiamare il selettore della strategia. Per MICRO costruire enumerazione indipendente di sequenze/risorse/slot (finito e limitato) o formulazione di riferimento verificabile; confrontare con testimoni e bound validi. Un ottimo dichiarato dal solver non rende corretto un modello errato. Iniettare soluzioni corrotte deliberate, una violazione per volta: qualifica, count, disponibilità, attrezzatura, sovrapposizione, rientro, pausa, finestra, sede, equipaggio, ritardo assoluto, modifica confermata non autorizzata, viaggio non coperto. Il validatore deve rifiutarle tutte. Riesaminare il calcolo dei costi con implementazione indipendente e valori piccoli calcolati a mano.

**TST-014 — Regole di ordinamento.** Confrontare in ordine lessicografico (U,N,-L,C), salvo regola specifica di continuità ricorrente entro tolleranza e priorità territoriale nelle urgenze, come definite HCM-06. La tolleranza non riduce copertura o infrange vincoli. L è costo logistico = c_k K + c_v V + c_a A + P; verificare unità, km veicolo non duplicati per passeggero, tempo-persona di viaggio/attesa senza pause, penalità crescente per attese lunghe e conservazione dei parametri storici. Non appiattire gli obiettivi in somma con pesi arbitrari. Confrontare soltanto soluzioni con stesso input, scenario, obiettivo e condizioni di ammissibilità. L'ETA di ritardo da urgenza non riscrive l'orario concordato; il limite assoluto e il controllo individuale/cumulativo si applicano a tutte le visite toccate; serve approvazione e verifica paziente.

| ID | Fixture / perturbazione | Oracolo |
|---|---|---|
| MT-01 | Operatore qualificato vs non qualificato più vicino | Il secondo non compare come soluzione valida |
| MT-02 | Due operatori e un veicolo sovrapposto | Nessuna doppia occupazione |
| MT-03 | Fine visita entro turno, ritorno oltre fine turno | Inammissibile |
| MT-04 | Pausa spezzata, durata a cavallo della pausa | Non attraversare pausa; niente straordinario pianificato |
| MT-05 | Due equipaggi sincronizzati allo stesso paziente | Conteggi esatti, inizio comune e vincoli per ogni risorsa |
| MT-06 | Tempo di ritorno pari alla soglia intermedia e appena oltre | Applicare criterio di confine approvato; rientro finale sempre |
| MT-07 | Viaggi asimmetrici, partenza su cambio fascia | Usa direzione e fascia corretta; buffer secondo configurazione |
| MT-08 | Slot grezzo 08:31 con griglia 15 min | Arrotondamento avanti e nuova verifica; nessun arrotondamento dell'effettivo |
| MT-09 | Due risorse a stessa ora, costi diversi | Migliore costo incrementale, nessuna preferenza individuale |
| MT-10 | Più di cinque slot, data richiesta satura in variante | Cinque migliori secondo ordinamento, più risultati su richiesta, alternative date per prossimità |
| MT-11 | Urgenza sul territorio fattibile, sede meno costosa | Applicare strategia progressiva HCM-06 e ordinamento interno al livello |
| MT-12 | Urgenza con ritardi su più visite e gap di assorbimento | Propagare correttamente e rifiutare se una soglia dura è violata |
| MT-13 | Ricorrente entro/fuori tolleranza economica | Continuità favorita entro limite, senza ridurre copertura |
| MT-14 | Finestre future oltre 7 giorni, Excel parziale | Pianificare secondo disponibilità turni, pendenti auto proposti in seguito |
| MT-15 | Assenza improvvisa, guasto o cambio turni | Fino a 3 alternative fattibili e motivate; conferma umana |
| MT-16 | Ritardo assorbito interamente | Aggiornamento ETA; nessun solver non necessario |
| MT-17 | Ritardo piccolo ma appuntamento concordato mancato | Alert comunque; nessuna modifica automatica |
| MT-18 | Provider indisponibile e stima valida/assente | Riuso solo dato lecito e valido; senza dato bloccare nuova conferma interessata |
| MT-19 | Solver timeout con incumbent | Soluzione valida se verificata, non dichiarata ottima senza prova |
| MT-20 | Timeout senza incumbent vs infeasibilità provata | Esiti distinti; nessun falso 'impossibile' |
| MT-21 | Proposta obsoleta dopo evento/commit concorrente | Rivalidare e non confermare se non più fattibile |
| MT-22 | Costi o durate estremi, precisione e overflow | Rifiuto input fuori dominio o trattamento numerico sicuro; mai falsa fattibilità |
| MT-23 | Evento ripetuto e cascata di ETA | Dedup; nessuna elaborazione inutile o loop |
| MT-24 | Istanze note con stessa copertura, costi diversi | Valore obiettivo e ordinamento confrontati con oracolo |

**TST-015 — Proprietà e metamorfismi.** Su input valido: tutte le proposte confermabili superano il validatore; aggiungere risorsa compatibile senza togliere vincoli non riduce l'ottimo teorico di copertura, ma un'euristica con budget finito può produrre risultato peggiore e va misurato come qualità, non confuso con errore di fattibilità. Rinominare identificativi senza cambiare dati non cambia obiettivo teorico; parità esatta può cambiare l'alternativa equivalente. Ridurre finestre non aumenta l'insieme delle soluzioni teoriche. Aumentare durata o tempo viaggio non migliora la fattibilità della medesima soluzione; ricalcolare i costi correttamente. Verificare invarianza rispetto a permutazione input quando il tie-break è definito; nessun affidamento sull'ordine DB. Controesempi ridotti e conservati.

**TST-016 — Benchmark e calibrazione.** Confrontare strategie deterministica, inserimento euristico, ricerca locale, CP-SAT/Routing e combinazioni adattive per le classi pertinenti. HiGHS è candidato opzionale, non obbligo. Niente solver a pagamento. Usare corpus con seed identici, fixture separate per calibrazione e validazione, stesso hardware/configurazione/budget per confronti equi; registrare condizioni e numero di ripetizioni, warm/cold cache separati, consumo CPU, RAM e chiamate. Per piccoli casi confrontare ottimo provato; per grandi confrontare qualità con best-known chiaramente etichettato e bound solo quando valido per il livello obiettivo. Non pubblicare un gap fittizio per soluzioni lessicografiche incomparabili. Misurare robustezza a variazioni di traffico e domanda, continuità ricorrente, stabilità del piano, numero visite recuperate, utilità/diversità alternative, attese e rientri. Testare che urgenze e richieste semplici non richiedano solver inutili.

| Metrica | Misurazione |
|---|---|
| Violazioni hard | Numero e tipo rilevato dal validatore indipendente; obiettivo zero proposte confermabili invalide |
| U,N | Occorrenze urgenti e totali coperte, denominatore richieste eleggibili dichiarato |
| L e componenti | Costo e K,V,A,P, separatamente; stessa versione parametri |
| Continuità | Metrica HCM-06/11, distinta per ricorrenza e copertura comparabile |
| Qualità | Delta assoluto/relativo rispetto a riferimento valido per livello; gap solo se bound valido |
| Stabilità | Visite/risorse cambiate, impatti temporali, ripianificazioni inutili |
| Esiti | Ottimo, fattibile, infeasibilità provata, timeout con/senza incumbent, errore |
| Latenza | p50/p95/p99 end-to-end e solver; coda/provider/validazione separati |
| Risorse | CPU-seconds, memoria picco, thread, chiamate provider, costo stimato con tariffa versionata |

Sequenza calibrazione: validatore → slot → viaggio/buffer → urgenze → equipaggi/guasti → costo/continuità → selettore/time limit → carico e failure. Bloccare benchmark se l'oracolo rileva violazioni dure; non scegliere la strategia più veloce a scapito delle regole. I valori di soglie, buffer, penalità, tolleranza, timeout, thread e miglioramento minimo rimangono TBD-01/06/07/08/18/26. Sperimentare valori esplicitamente marcati come fixture; se il compromesso richiesto cambia modalità aziendali o budget sostanziale, escalare.

## 8. Prestazioni, carico e capacità

**TST-017 — Modello di carico.** Descrivere esplicitamente numero di tenant e sedi, operatori e veicoli, utenti concorrenti, visite e ricorrenze, ritmo dei comandi e letture, job P1–P4, distribuzioni per tipo, GPS sintetico, file/OCR, riconnessioni e durata. Non derivare concorrenza dal numero totale di account. Rappresentare picchi a inizio turno e D-1, import mensili, report concomitanti e urgenze improvvise. Usare arrivi a ritmo controllato e, quando appropriato, sessioni concorrenti con think time; distinguere throughput offerto, completato e respinto. Misurare anche richieste lente/non completate, timeout e errori, per non distorcere i percentili escludendo fallimenti. Verificare che il generatore di carico non sia il collo di bottiglia. Il profilo operativo finale va determinato con il dimensionamento HCM-10; scale, durata e soglie di carico qui non sono SLA.

| Prova | Protocollo proposto | Evidenza |
|---|---|---|
| LD-01 Baseline | Singole operazioni, cold/warm, riscaldamento dichiarato | Tempo API/DB/provider/solver, CPU, memoria |
| LD-02 Load | Gradini crescenti, mix rappresentativo, regime stabile | Percentili per classe, throughput, errori, code |
| LD-03 Stress | Aumento controllato oltre capacità nominale candidata | Punto di saturazione, comportamento di rifiuto, recupero |
| LD-04 Spike | Burst urgenze, login, notifiche e sync | P1 non bloccata da P4, backlog e tempo di smaltimento |
| LD-05 Soak | Sessione prolungata, cicli turni e job | Leak, crescita storage/queue, connessioni, retention |
| LD-06 Isolamento capacità | Report/OCR/import pesanti simultanei a P1 | Misure riserva, fairness, nessuna starvation |
| LD-07 Recupero | Ripristino rete di molti dispositivi | Controllo retry, duplicati, saturazione, dati riconciliati |
| LD-08 Scalabilità | Confrontare topologia compatta e worker separati | Efficienza, capacità, costi e margine |
| LD-09 Failure sotto carico | Provider lento, worker interrotto, broker non disponibile | Degrado circoscritto, alert e recupero; integrità invariata |

**TST-018 — Obiettivi e metodo.** Riportare esiti sia sui riferimenti preliminari sia sul profilo effettivamente verificato. Misurare dal client o dal job submitted fino a risultato disponibile e validato; riportare anche separatamente tempo in coda, puro calcolo e provider. Per API asincrona distinguere latenza di accettazione dal tempo di completamento. Percentili per classe, distribuzione, campioni, configurazione, hardware e revisioni; non mescolare classi con latenze diverse. Una ripetizione può cambiare per concorrenza; dichiarare dispersione. Non ottimizzare cache a scapito della conferma su dati aggiornati.

| Indicatore | Riferimento approvato/preliminare | Applicazione proposta |
|---|---|---|
| Violazioni hard in soluzioni confermabili | 0 — vincolo inderogabile | Ogni caso matematico/integrazione/carico; un solo caso blocca |
| Doppie assegnazioni | 0 — vincolo inderogabile | Transazioni, retry, race e revisione snapshot |
| Accessi cross-tenant non autorizzati | 0 — vincolo inderogabile | API, RLS, WS, job, file, cache, report, ricerca, offline |
| Perdita nel normale sync | 0 eventi applicativi correttamente registrati persi nei casi normali provati | Distinguere wipe/guasto eccezionale e azioni non registrate |
| Vulnerabilità critiche note irrisolte | 0 — gate di sicurezza | Scansioni, review e pentest indipendente |
| API ordinaria p95 | 500 ms — preliminare | Letture/comandi ordinari sincroni, sotto mix e carico dichiarati |
| Ricerca slot | 5 s — preliminare | Latenza end-to-end delle ricerche, p95 proposto e distribuzione completa |
| Ripianificazione locale | 15 s — preliminare | Job locale end-to-end; p95 proposto, distinto dal time limit solver |
| Elaborazione giornata | 60 s — preliminare | Job giornata end-to-end; p95 proposto e qualità comparabile |
| RPO / RTO | 5 min / 2 h — preliminari | Restore coerente, metodo HCM-10; valori misurati |

I riferimenti slot/locale/giornata sono target preliminari non promesse, e l'attribuzione p95 è scelta di misurazione proposta. Un superamento non autorizza automaticamente un rilascio o una riduzione del perimetro: analizzare causa, riprovare, proporre modifiche tecniche e se serve approvazione dello scostamento sostanziale. I time limit differenziati e i valori illustrativi citati in HCM-06 non sono automaticamente target di servizio. Registrare anche p99 e massimi osservati per urgenze; non introdurre qui target obbligatori nuovi.

## 9. Sicurezza e protezione dei dati

**TST-019 — Matrice negativa.** Derivare da HCM-04 le combinazioni di ruolo, delega, tenant, sede, azione, oggetto e stato account. Per ciascuna operazione sensibile eseguire almeno caso autorizzato e negato pertinente; eseguire controlli direttamente sul backend, non solo UI. Usare account di test con stessa qualifica/scope diverso, utenti disattivati, amministrativo delegato e revocato, Direzione e gestore piattaforma. Verificare audit senza dati eccedenti, impossibilità di auto-escalation, statistiche e audit sicurezza non delegabili, delega GDPR revocabile. Testare accessi indiretti per ID, file, url firmato, cache, WS, report, ricerca full-text e OCR, notifiche, job, export, backup ripristinato. Controllare scambio di tenant su stessa connessione dopo errori; ruolo DB applicativo non deve aggirare RLS. Nessuna implicita visibilità di dati operativi al gestore piattaforma.

| ID | Minaccia/caso | Evidenza richiesta |
|---|---|---|
| ST-01 | Account di A chiede record noto di B | Negazione coerente, nessuna fuga di contenuto o metadata significativi |
| ST-02 | Sede diversa stesso tenant, admin senza scope | Negazione azione operativa; scope direzionale e notifiche secondo HCM-04 |
| ST-03 | Connessione DB riusata dopo rollback | Nessun residuo contesto tenant; verifiche RLS dirette |
| ST-04 | Escalation e modifiche ruoli/deleghe | Solo operazioni ammesse; grant/revoke tracciati |
| ST-05 | Login, brute force, reset token, enumeration | Rate limit, nessuna password recuperabile, link monouso/scadenza, no fuga account |
| ST-06 | TOTP disattivata/attivata e recupero | Regola facoltativa vigente; reset non aggira il secondo fattore |
| ST-07 | Sessioni simultanee, revoca selettiva e sospensione | Sessione revocata non valida; altre secondo policy |
| ST-08 | Token scaduto, dispositivo perso/offline, wipe | Limiti autorizzativi e cache; impossibilità di revoca immediata offline documentata |
| ST-09 | Upload non supportato, test antivirus innocuo, OCR/anteprima | Quarantena, accessi corretti, no esecuzione pericolosa |
| ST-10 | URL file/WS/export ottenuto prima di revoca | Rispetto policy scadenza/revoca e assenza accesso ulteriore illecito |
| ST-11 | Log e audit, anomalia esportazioni | Eventi protetti, minimizzazione, alert e accessi Direzione soltanto |
| ST-12 | Diritto di accesso/rectifica/cancellazione con legal hold | Procedura autorizzata, terzi protetti, audit, retention applicata |
| ST-13 | Ripristino con cancellazioni/revoche posteriori | Non riaprire accesso né riesporre dati eliminati lecitamente |
| ST-14 | Tentativo modifica/eliminazione storico ordinario | Blocco, rettifica tramite flusso previsto e storico preservato |
| ST-15 | Iniezioni e parametri invalidi, allegati e input Excel | Validazione, nessun accesso o modifica fuori contratto |
| ST-16 | Segreti nei log, artefatti, container e client | Nessun segreto produttivo; scope e rotazione secondo HCM-04/10 |
| ST-17 | GPS veicolo simulato fuori turno, stale e retention | Minimizzazione, no tracciamento telefono continuo, nessuna posizione live inventata |
| ST-18 | Tenant sospeso e dispositivi/sessioni ancora attivi | Accessi e nuovi job bloccati, continuità sicura nei limiti offline |

**TST-020 — Scansioni e pentest.** Pipeline con analisi statica, dipendenze/lockfile, segreti, container, configurazione e test dinamici solo su ambienti autorizzati, isolati e con dati sintetici. Strumenti citati sono candidati. Eseguire penetration test indipendente prima del go-live e periodicamente, con ambito formalizzato web, API, app, offline, storage, integrazioni, multitenancy e infrastruttura. Triage con evidenza, severità e impatto contestuale, correzione, riesecuzione e revisione. Criticità note irrisolte e fallimenti di isolamento bloccano rilascio; altri rischi richiedono trattamento documentato in base a gravità e responsabilità, senza derogare a requisiti duri. Le scansioni non provano assenza assoluta di vulnerabilità. La 2FA opzionale e la persistenza sessione restano scelte vigenti; esaminare rischi residui e se la valutazione rende necessaria modifica sostanziale sottoporla al titolare. Non modificare la policy per far passare il pentest.

**TST-021 — Privacy e GPS.** Verificare solo simulazioni finché non siano documentati liceità, adempimenti applicabili, autorizzazioni e valutazioni privacy richieste (TBD-13/19). La verifica del software non costituisce parere legale. Controllare minimizzazione nei payload a Google, FCM, storage, email e Traccar; nessun nome paziente o prestazione inviato a servizi mappe se non necessario/approvato. Posizione mezzo non equivale automaticamente a posizione persona; no storico completo di coordinate, no tracking continuo smartphone; retention deve valere anche su provider e copie. Misurare errori, freschezza, disconnessione, rientro, pause, clock, accessi, wipe e policy di conservazione con dati fittizi. Nessun test con dipendenti o pazienti reali prima del gate giuridico e operativo. Verificare anche la reale anonimizzazione degli aggregati prima di definirli anonimi; il semplice hash di identificativi non basta.

## 10. Resilienza, integrazioni e disaster recovery

**TST-022 — Adattatori.** Mock deterministici per Google Geocoding, Routes e Maps, Traccar candidato, FCM, storage, email e input Excel. Usare payload e risposte sintetiche; provare timeout, rate limit, credenziali non valide, errori transitori/permanenti, risposta parziale, schema invalido, risposta duplicata, circuito aperto e ripristino. Confermare che retry abbia budget, backoff e dedup, senza bypassare permessi o moltiplicare fatturazione. Nessuna scelta automatica di provider alternativo non approvato. Routes: dato valido e lecito riusabile solo entro condizioni applicabili; in assenza dato affidabile non confermare nuova visita interessata, preservare visite confermate e funzioni non coinvolte. Push perso non è prova di mancata scrittura né notifica ricevuta prova di lettura. Test reale limitato in staging con credenziali/scope dedicati e budget approvato, solo dopo verifica documentazione provider, licenze e privacy. Le chiamate reali e i costi non sono ancora eseguiti né quantificati.

| Caso | Iniezione | Risultato atteso |
|---|---|---|
| FT-01 | Worker arrestato prima/dopo commit | Job ripreso in modo idempotente; nessuna doppia conferma |
| FT-02 | Broker down, outbox pendente | Stato autorevole DB coerente, retry e recupero controllato |
| FT-03 | WS scollegato e messaggi fuori ordine | Catch-up REST, niente stato fantasma |
| FT-04 | Routes timeout, 429 o risposta malformata | Fallback lecito o blocco nuova conferma interessata, alert |
| FT-05 | Traccar stale | Ultima posizione/timestamp chiaramente indicati, no tracking fittizio |
| FT-06 | FCM/email non disponibile | Ritentare secondo policy, nessun messaggio fuori scope, stato consegna veritiero |
| FT-07 | Storage upload incompleto o scansione fallita | Nessun accesso a oggetto non autorizzato/non sicuro; recupero controllato |
| FT-08 | DB indisponibile durante conferma | Nessuna conferma parziale, client mostra stato incerto finché riconciliato |
| FT-09 | Migrazione incompatibile o release errata | Gate fallisce, rollback/forward fix compatibile secondo HCM-10 |
| FT-10 | Backup incompleto/WAL arretrato | Alert tecnico e rischio RPO, verifica restore |
| FT-11 | Restore DB/oggetti/chiavi | Coerenza, decifrabilità, autorizzazioni e receipt verificati |
| FT-12 | Guasto lungo con dispositivi offline | Operatività locale limitata al piano noto e titolo valido; riconciliazione post ripristino |

**TST-023 — Prova DR.** Simulare incidente isolato in ambiente rappresentativo; scegliere punto di ripristino coerente DB, oggetti, configurazioni e chiavi; disabilitare egress/notifiche di test non volute. Registrare l'istante del guasto, ultimo punto coerente recuperato, istante ripresa verificata, integrità e differenze rispetto allo stato precedente. RPO = tempo fra guasto e ultimo punto coerente recuperato; RTO = tempo fra indisponibilità rilevata e ripresa verificata funzioni essenziali, includendo provisioning, restore, chiavi, controlli, riconciliazione. HCM-10 definisce obiettivi preliminari 5 minuti e 2 ore e backup completo giornaliero + PITR. Verificare ogni giorno esito/freschezza; prova reale periodica (mensile candidata, da validare). Testare revoche, cancellazioni legittime, legal hold, outbox, cursori e sincronizzazione successivi al punto di restore prima di riaprire accessi. Nessun restore self-service nell'hub, nessun failover automatico iniziale. Il backup riuscito non basta come evidenza: serve prova di recupero consistente e di utilizzo effettivo.

## 11. Verifica degli indicatori e dei report

**TST-024 — Oracolo KPI.** Usare i sei esempi numerici di HCM-11, ampliare con casi limite e calcolo indipendente. Verificare periodo/coorte/stato, numeratore e denominatore, trattamento dati assenti (non zero), null per denominatore zero dove previsto, parametri economici storici, revisioni di tempi effettivi, dedup per multiqualifiche e veicoli condivisi. Confrontare aggregazione multisede con somma numeratori/denominatori, non media di percentuali non pesata. Includere trasferimenti di operatori, attività a cavallo dei periodi, visite annullate/interrotte/non eseguite, ricorrenze e rientri. Testare valore costo logistico e costo diretto gestionale come indicatori distinti, margine con ricavo mancante/non positivo secondo HCM-11, nessuna ricostruzione contabile. Dati stimati, pianificati e effettivi sempre distinguibili; GPS mancante non diventa distanza zero. Verificare export PDF/XLSX/CSV con stessi filtri e autorizzazioni, nessuna statistica ad amministrativo ordinario, nessun ranking individuale, nessun calcolo continuo o obiettivo di performance. Richieste P4 non degradano P1; cache lecita invalidata quando cambia dato pertinente.

## 12. UAT e validazione delle attività operative

**TST-025 — Collaudo umano.** Eseguire in staging su dataset BASE/LONG/OFFLINE sintetici, con ruoli applicativi separati, istruzioni scenario e risultati attesi. Il partecipante può operare senza conoscere l'algoritmo interno. Registrare eventuali ostacoli, passaggi e tempi osservati, errori e feedback; non raccogliere informazioni personali inutili. Il collaudo non è addestramento clinico né autorizzazione ad avviare trattamento reale. Ogni difetto deve avere requisito, severità, riproduzione, revisione e verifica di chiusura. La Direzione/referente aziendale può validare i flussi con un campione di utenti operativi; non si chiede approvazione ripetuta di decisioni già consolidate. Una variazione di perimetro richiesta durante UAT passa da HCM-12.

| ID | Attore | Scenario e risultato osservabile |
|---|---|---|
| UA-01 | Amministrativo | Prenota una visita ordinaria da richiesta; vede cinque slot ordinati, verifica paziente, conferma atomica e agenda immediata |
| UA-02 | Amministrativo | Ricorrenza e multiprestazione con turni futuri parziali; conferma parte e gestisce pendenti senza blocco a sette giorni |
| UA-03 | Amministrativo | Urgenza sul territorio con ritardi su più pazienti; vede impatti, verifica disponibilità pazienti, conferma o rifiuta |
| UA-04 | Amministrativo | Assenza/guasto/import; visite restano confermate ma infattibili, confronto fino a tre proposte e controllo riassegnazione |
| UA-05 | Due amministrativi | Bozze e conferme concorrenti, conflitto leggibile, nessun overwrite silenzioso |
| UA-06 | Operatore | Agenda, mappa, checklist, navigazione, arrivo, inizio/fine e aggiornamento ETA |
| UA-07 | Operatore | Visita non eseguita/interrotta, motivo corretto, sync e notifica all'hub |
| UA-08 | Operatore + amministrativo | Riassegnazione con operatore offline; blocco eseguibilità fino a comunicazione verificata |
| UA-09 | Operatore + amministrativo | Chat urgente, presa in carico, riassegnazione, annunci, push on-shift |
| UA-10 | Direzione | Dashboard KPI, filtri multisede stesso tenant, report manuale ed esportazione, nessun ranking |
| UA-11 | Direzione/admin autorizzato | Account, revoca, delega, GDPR e audit secondo scope; prove di negazione |
| UA-12 | Gestore piattaforma/Direzione | Onboarding, cataloghi, parametri, attivazione tenant senza accesso implicito ai dati |

## 13. Pipeline, evidenze e gestione delle anomalie

**TST-026 — Esecuzione progressiva.** HCM-05/10 prescrivono Continuous Delivery controllata. Su PR eseguire check statici, suite veloce, controlli di isolamento/contratti e test pertinenti; merge dopo revisione. Su integrazione eseguire suite con DB/broker/storage isolati, migrazioni e UI rilevanti. Su staging eseguire corpus completo, mobile reale, benchmark, fault injection, security e restore; pianificare esecuzioni pesanti in modo da non saturare gli ambienti. La frequenza esatta e i tool si definiscono in HCM-16 senza ridurre copertura. Rilascio umano dopo gate, build immutabile/versionata, esecuzione smoke test autorizzati post-deploy con dati di test dedicati, nessuna prova distruttiva in produzione. Ogni hotfix mantiene tracciabilità e regressione pertinente; nessuna bypass di controlli critici.

| Milestone HCM-13 | Gate di verifica incrementale |
|---|---|
| M01 | Specifiche pertinenti, CA, TBD bloccanti, Harness e contratto di evidenza |
| M02 | Build riproducibili, ambienti isolati, CI, schema/migrazione, broker e adapter mock |
| M03 | Matrice accessi, RLS, revoche e audit verificati prima di funzioni tenant |
| M04 | Configurazione e onboarding, isolamento cataloghi/sedi, parametri validati |
| M05 | Operatori, veicoli, turni, pause, qualifiche, import Excel, invarianti occupazioni |
| M06 | Richieste e slot, conferme atomiche, concorrenza e flussi hub |
| M07 | Validatore, oracoli, benchmark, ricorrenze e urgenze con esiti distinti |
| M08 | App, GPS simulato, offline, esecuzione, conflitti, revoche |
| M09 | Chat/annunci/notifiche, allegati, ricerca, scope e retention |
| M10 | KPI, aggregazioni e costi, export autorizzato, priorità P4 |
| M11 | Suite integrata, UAT, carico, security indipendente, restore e provider limitati |
| M12 | Gate rilascio/legali, evidenze versione effettiva, approvazione umana e smoke/recovery |

**TST-027 — Record di evidenza.** Estendere il record HCM-13 §10.2, senza cambiare ID. Ogni esecuzione riporta `test_id`, `requirement_ids`, `acceptance_ids`, `source_revision`, `commit_sha`, `artifact_digest`, `environment`, `fixture_id`, `seed`, `config_hash`, `started_at`, `duration`, `result`, `assertions`, `evidence_uri`, `failure_ref`, `reviewer`, `limitations`. Per benchmark aggiungere hardware, versioni, mix, thread, parametri, numero campioni, provider mock/reale e metriche. Per sicurezza/DR aggiungere ambito autorizzato e riferimento protetto alle evidenze, non credenziali o dati personali. I record possono risiedere come artefatti CI/test report con riferimenti Git; la scelta implementativa è HCM-16. `NOT_RUN`, `PASS`, `FAIL`, `BLOCKED`, `NOT_APPLICABLE` hanno semantica HCM-13. `PASS` è legato alla revisione e all'ambiente: cambi di requisito/codice/configurazione invalidano evidenze pertinenti. `BLOCKED` include dipendenza o TBD con motivazione; non viene contato come pass. Test flaky non sono accettabili come evidenza critica: riprodurre, isolare causa e correggere senza nascondere fallimenti mediante retry indiscriminati. Per voci assorbite/superate non aprire feature autonome, ma verificare non regressione della decisione prevalente.

**TST-028 — Classificazione difetti.** Proposta di governance: critico/bloccante se hard constraint violato, accesso illegittimo, perdita normale sync, sicurezza critica, conferma non autorizzata, grave integrità o impossibilità di flusso indispensabile; maggiore se requisito vigente non soddisfatto o regressione significativa; minore se difetto non sostanziale che non compromette criteri; osservazione se miglioramento non richiesto. Una feature approvata assente non è minore. Definire priorità di correzione e ownership nel ticket; registrare passi riproducibili, atteso, osservato, commit, seed, ambiente e CA; nessun dato sensibile. Rieseguire caso originale e regressioni correlate. Il trattamento di problemi non bloccanti è documentato e approvato dal responsabile del rilascio; non può derogare a requisiti duri. Tempi di correzione e responsabilità nominative TBD-27.

## 14. Condizioni di messa in produzione

**TST-029 — Gate di release.** Tutti i punti seguenti richiedono evidenze, non semplici spunte automatiche. Un blocco giuridico relativo a una funzionalità non autorizza attivarla; se necessario differire attivazione o release secondo una decisione esplicita, senza presentare la funzionalità come collaudata o rimuoverla unilateralmente dal perimetro.

- [ ] Baseline coerente, requisiti vigenti e criteri di accettazione tracciati; nessuna feature approvata mancante. Riconciliazioni CON-01–07 verificate.
- [ ] Test applicabili eseguiti sul candidato di rilascio e superati; regressioni ASS/SUP verificate, nessun BLOCKED critico; evidenze archiviate.
- [ ] Nessuna violazione hard, doppia assegnazione, accesso cross-tenant non autorizzato o perdita anomala nel normale sync provato.
- [ ] Scansioni e penetration test indipendente con criticità note irrisolte pari a zero; rischi residui esaminati.
- [ ] Verifiche privacy/GPS, conservazione, fornitori, licenze e trasferimenti completate per i trattamenti effettivamente attivati.
- [ ] UAT su scenari sintetici completata e accettazione operativa documentata.
- [ ] Benchmark e dimensionamento sulla configurazione produttiva candidata; target preliminari misurati e definitivi esplicitati; scostamenti sostanziali sottoposti al titolare.
- [ ] Backup completi e PITR, restore coerente verificato, RPO/RTO misurati, runbook e responsabilità disponibili.
- [ ] Versioni Android supportate, aggiornamenti, dati pendenti, migrazioni e rollback/forward fix verificati.
- [ ] Provider e configurazioni reali collaudati in modo limitato e autorizzato; costi/quote e limiti registrati.
- [ ] Approvazione umana tecnica e aziendale, piano di rilascio, monitoraggio e smoke test post-deployment.

## 15. TBD e gestione delle verifiche condizionali

I TBD di HCM-02 §G e l'evoluzione HCM-12 non sono chiusi dalla sola presenza di un test. È possibile preparare fixture con valori provvisori per prove di struttura; non dichiarare completato un criterio dipendente da una regola ancora incerta. Le condizioni sono da valutare sul caso e la milestone specifica, non blocchi indiscriminati dell'intero sviluppo.

| TBD | Verifica prevista / condizione |
|---|---|
| 01, 07, 08, 18, 26 | Benchmark matematico e soglie approvate; test boundary e confronti ripetibili prima di accettare algoritmo definitivo |
| 02, 03, 04, 05 | Flussi approvazione/comunicazione, stati e conflitti; integrazione/E2E e UAT |
| 06, 14 | Continuità ed equipaggi; oracoli, conteggi e integrazione risorse |
| 09, 10 | Scadenze, revoca e gestione pendenti; suite offline e review rischio prima di rilascio |
| 11, 12, 13 | Audit, GDPR, retention/backup e verifica legale; test negativi e restore; non attivare GPS reale senza autorizzazione |
| 15 | Chiuso limitatamente ad accesso/coerenza HCM-01 secondo HCM-12 |
| 16 | Provenienza integrale e prototipi non verificati: nessuna chiusura implicita; gap documentale tracciato |
| 17 | Dettagli tecnici/benchmark: evidenze reali in M01–12 secondo dipendenze |
| 19, 25 | GPS/provider/hardware, licenze, cloud e costi: test mock anticipabili, integrazioni reali condizionate |
| 20, 21 | Import e cataloghi/minimi onboarding: formati e minimi formalizzati prima del collaudo specifico |
| 22, 23 | Permessi/account e Android/file: matrice scope, sicurezza e device reali |
| 24 | KPI: esempi HCM-11, calcolo indipendente e confronto con Direzione |
| 27 | Roadmap, budget e Harness: HCM-15/16; approvazione per scelte sostanziali |

## 16. Integrazione della matrice HCM-13 e catalogo prove

La matrice seguente deriva dal testo effettivo di HCM-02 draft.2 e dalle righe §6 di HCM-13. Per ciascun ID REQ mantiene il CA letterale e gli scenari già associati. Introduce un caso di base `TV-<dominio>-<numero>` per ogni CA, da trasformare in test eseguibile; i casi aggiuntivi `GX-…` della sezione seguente completano le 80 righe prima prive di collegamento aggiuntivo. Tutti sono allo stato NOT_RUN. Le associazioni ereditate non costituiscono una nuova verifica semantica integrale dei 340 scenari; prima di esecuzione il revisore conferma che l'oracolo dello scenario copra davvero i CA dichiarati. Un caso può verificare più requisiti, ma l'evidenza va associata per asserzione, non soltanto per affinità del dominio. Questa appendice integra HCM-13 senza modificarne il file o gli hash. I riferimenti ai nuovi GX sono specifiche di prova aggiuntive, non duplicazione di decisioni o implementazione.

| Requisito / CA | Caso base | Criterio di accettazione (HCM-02) | Scenari aggiuntivi (HCM-13 o nuovi GX) | Gate candidati HCM-13 |
|---|---|---|---|---|
| REQ-REQ-001 / CA-REQ-001-01 | TV-REQ-001 | Creare un paziente con i dati operativi; verificare che la richiesta non necessiti di dati clinici e che un utente di altra azienda non acceda all'anagrafica. | GX-REQ-001 | TBD-13, TBD-22 |
| REQ-REQ-002 / CA-REQ-002-01 | TV-REQ-002 | Creare una prestazione con due qualifiche e attrezzatura; aggiungere un ulteriore operatore e un extra a una visita; verificare che il catalogo e le altre visite restino invariati e che la fattibilità sia rivalutata. | HCM-03:SC-03-04 | TBD-21 |
| REQ-REQ-003 / CA-REQ-003-01 | TV-REQ-003 | Inserire una richiesta singola e una ricorrente; verificare che nessuna occorrenza sia confermata senza azione autorizzata. | HCM-03:SC-03-08 | TBD-04 |
| REQ-REQ-004 / CA-REQ-004-01 | TV-REQ-004 | Verificare che siano selezionabili le due priorità; generare un'urgenza conflittuale e verificare che il piano confermato non cambi senza approvazione. | GX-REQ-004 | TBD-01 |
| REQ-REQ-005 / CA-REQ-005-01 | TV-REQ-005 | Assegnare una checklist a una sede e un extra a un operatore; verificare destinatari corretti, spunta in app e segnalazione della mancanza. | HCM-03:SC-03-27 | TBD-21, TBD-23 |
| REQ-REQ-006 / CA-REQ-006-01 | TV-REQ-006 | Tentare inserimento senza sede: impedito; selezionare una sede e verificare che le proposte usino esclusivamente risorse disponibili per quella sede. | HCM-03:SC-03-03 | TBD-22 |
| REQ-REQ-007 / CA-REQ-007-01 | TV-REQ-007 | Registrare un domicilio con coordinate e istruzioni; verificare che l'operatore assegnato possa consultarle e che altro tenant non possa farlo. | GX-REQ-007 | TBD-13, TBD-25 |
| REQ-REQ-008 / CA-REQ-008-01 | TV-REQ-008 | Creare una richiesta con due prestazioni di diversa frequenza; verificare pianificazione e criteri di fattibilità indipendenti, mantenendo il riferimento alla richiesta unica. | GX-REQ-008 | TBD-14 |
| REQ-REQ-009 / CA-REQ-009-01 | TV-REQ-009 | Cambiare durata di una visita confermata e verificare impatti prima del commit; cancellarne una con motivo e verificare liberazione delle risorse senza ripianificazione automatica. | HCM-03:SC-03-16 | TBD-02, TBD-05 |
| REQ-LIF-001 / CA-LIF-001-01 | TV-LIF-001 | Salvare bozza, elaborare, confermare una parte e completare una visita; verificare che richiesta e occorrenza mantengano informazioni coerenti, senza confondere proposta e conferma. | GX-LIF-001 | TBD-04, TBD-05 |
| REQ-LIF-002 / CA-LIF-002-01 | TV-LIF-002 | Richiesta con tre occorrenze di cui due fattibili: confermare due e mantenere una pendente; il retry non modifica le due confermate. | HCM-02:INT-06; HCM-03:SC-03-08 | TBD-04, TBD-05 |
| REQ-LIF-003 / CA-LIF-003-01 | TV-LIF-003 | Con risorse insufficienti ottenere motivazione; con due alternative fattibili mostrarne due, entrambe verificate, senza forzare una terza. | HCM-03:SC-03-28 | TBD-04, TBD-05 |
| REQ-LIF-004 / CA-LIF-004-01 | TV-LIF-004 | Generare variazione di disponibilità e trigger periodico simultanei; verificare un riesame non duplicato, priorità urgente e proposta da approvare. | GX-LIF-004 | TBD-04, TBD-05 |
| REQ-LIF-005 / CA-LIF-005-01 | TV-LIF-005 | Impostare un programma con occorrenza in scadenza non pianificata; verificare segnalazione e assenza di conferma automatica. | GX-LIF-005 | TBD-04, TBD-05 |
| REQ-LIF-006 / CA-LIF-006-01 | TV-LIF-006 | Provocare un conflitto veicolo; verificarne presenza nel contesto e nel centro notifiche, raggruppamento e persistenza dopo sola lettura. | GX-LIF-006 | TBD-04, TBD-05 |
| REQ-LIF-007 / CA-LIF-007-01 | TV-LIF-007 | Tentare accesso o modifica fuori sede/azienda e delega di statistiche: negati; verificare un'eccezione consentita e la sua revoca. | HCM-04:SV-04 | TBD-04, TBD-05 |
| REQ-LIF-008 / CA-LIF-008-01 | TV-LIF-008 | Eseguire cambio visita e revoca permessi; verificare eventi distinti e accessi conformi ai ruoli. | HCM-03:SC-03-23 | TBD-04, TBD-05 |
| REQ-STA-001 / CA-STA-001-01 | TV-STA-001 | Assegnare due qualifiche allo stesso operatore; proporlo per prestazioni idonee ed escluderlo per una qualifica mancante. | GX-STA-001 | TBD-05, TBD-14, TBD-20 |
| REQ-STA-002 / CA-STA-002-01 | TV-STA-002 | Trasferire temporaneamente un operatore; verificare che non sia contemporaneamente disponibile nella sede originaria, e rifiutare un trasferimento interaziendale. | HCM-02:INT-09; HCM-03:SC-03-03; HCM-04:SV-05 | TBD-05, TBD-14, TBD-20 |
| REQ-STA-003 / CA-STA-003-01 | TV-STA-003 | Importare una settimana e un mese, modificare un turno e verificare i nuovi intervalli nel piano; l'importazione non richiede un servizio di turnazione esterno. | GX-STA-003 | TBD-05, TBD-14, TBD-20 |
| REQ-STA-004 / CA-STA-004-01 | TV-STA-004 | Rendere indisponibile un operatore con visite confermate; verificare segnalazione e alternative fattibili senza modifica silente. | GX-STA-004 | TBD-05, TBD-14, TBD-20 |
| REQ-STA-005 / CA-STA-005-01 | TV-STA-005 | Importare due intervalli con pausa; escludere una visita che li attraversa e recepire una pausa manuale. Non inferire turni standard in assenza di dati. | GX-STA-005 | TBD-05, TBD-14, TBD-20 |
| REQ-STA-006 / CA-STA-006-01 | TV-STA-006 | Rifiutare una nuova visita che termina dopo il turno includendo ritorno; registrare uno sforamento reale mantenendo i tempi effettivi e segnalando il conflitto. | HCM-03:SC-03-02; HCM-03:SC-03-06 | TBD-05, TBD-14, TBD-20 |
| REQ-STA-007 / CA-STA-007-01 | TV-STA-007 | Con operatori idonei alla prestazione, verificare che non vi sia un filtro aggiuntivo per preferenza di guida; una risorsa non autorizzata dall'azienda non deve essere resa disponibile come conducente. | GX-STA-007 | TBD-05, TBD-14, TBD-20 |
| REQ-STA-008 / CA-STA-008-01 | TV-STA-008 | Con due soluzioni generali equivalenti nei criteri precedenti favorire la continuità; con ricorrenza entro tolleranza applicare la regola specifica senza violare vincoli o ridurre copertura. | HCM-03:SC-03-09 | TBD-05, TBD-14, TBD-20 |
| REQ-STA-009 / CA-STA-009-01 | TV-STA-009 | Verificare che la ricerca di un operatore non dipenda da un campo preferenza personale o zona preferita. | GX-STA-009 | TBD-05, TBD-14, TBD-20 |
| REQ-STA-010 / CA-STA-010-01 | TV-STA-010 | Selezionare un sostituto incompatibile: blocco; selezionare uno fattibile: mostrare impatto e confermare solo su azione autorizzata. | GX-STA-010 | TBD-05, TBD-14, TBD-20 |
| REQ-STA-011 / CA-STA-011-01 | TV-STA-011 | Provare a sostituire un operatore con uno privo della qualifica necessaria; il sistema impedisce la conferma anche manuale. | GX-STA-011 | TBD-05, TBD-14, TBD-20 |
| REQ-STA-012 / CA-STA-012-01 | TV-STA-012 | Segnalare fine turno con due visite residue; verificare alert e proposte; nessuna assegnazione cambia prima dell'approvazione. | GX-STA-012 | TBD-05, TBD-14, TBD-20 |
| REQ-STA-013 / CA-STA-013-01 | TV-STA-013 | Simulare un ritardo assorbito e uno non assorbito; il primo aggiorna ETA, il secondo attiva verifica e, se necessario, proposta non duplicata. | HCM-03:SC-03-13 | TBD-05, TBD-14, TBD-20 |
| REQ-STA-014 / CA-STA-014-01 | TV-STA-014 | Importare un turno ridotto che confligge con una visita; verificare nuovo turno, visita ancora confermata ma non fattibile, alert e proposta. | HCM-02:INT-02; HCM-03:SC-03-10; HCM-03:SC-03-25 | TBD-05, TBD-14, TBD-20 |
| REQ-STA-015 / CA-STA-015-01 | TV-STA-015 | Modificare manualmente un turno, importare un nuovo Excel per lo stesso periodo e verificare prevalenza e storico; turno fuori ambito invariato. | HCM-02:INT-02; HCM-03:SC-03-10 | TBD-05, TBD-14, TBD-20 |
| REQ-STA-016 / CA-STA-016-01 | TV-STA-016 | Proporre una visita che termina in turno ma richiede rientro oltre turno: rifiuto; una visita con rientro entro turno e pause rispettate: ammissibile se gli altri vincoli lo sono. | HCM-02:INT-02; HCM-02:INT-07; HCM-03:SC-03-01; HCM-03:SC-03-02; HCM-03:SC-03-11 | TBD-05, TBD-14, TBD-20 |
| REQ-VEH-002 / CA-VEH-002-01 | TV-VEH-002 | Creare veicolo e bloccare manutenzione; verificare esclusione nelle fasce bloccate e disponibilità in quelle libere. | GX-VEH-002 | TBD-14, TBD-18, TBD-19 |
| REQ-VEH-001 / CA-VEH-001-01 | TV-VEH-001 | Con due visite simultanee e un veicolo, non confermare entrambe sullo stesso veicolo; con due veicoli disponibili proporre una soluzione e richiedere conferma. Un veicolo di altra sede non è usato automaticamente. | HCM-02:INT-01; HCM-03:SC-03-02; HCM-03:SC-03-11 | TBD-14, TBD-18, TBD-19 |
| REQ-VEH-003 / CA-VEH-003-01 | TV-VEH-003 | Pianificare una visita a due professionisti con un equipaggio comune oppure due mezzi sincronizzati; verificare contemporaneità, ritorno e impossibilità di ricomposizione fuori sede. | HCM-02:INT-07; HCM-03:SC-03-04 | TBD-14, TBD-18, TBD-19 |
| REQ-VEH-004 / CA-VEH-004-01 | TV-VEH-004 | Proporre cambio sul territorio: non consentito; proporre cambio in sede con risorse disponibili: confermabile previa verifica e approvazione. | HCM-02:INT-07 | TBD-14, TBD-18, TBD-19 |
| REQ-VEH-005 / CA-VEH-005-01 | TV-VEH-005 | Simulare guasto con mezzo immobilizzato e visita residua; verificare che il piano non riutilizzi il mezzo e che le proposte considerino il recupero. | GX-VEH-005 | TBD-14, TBD-18, TBD-19 |
| REQ-VEH-006 / CA-VEH-006-01 | TV-VEH-006 | Inserire attrezzatura richiesta e mancante; verificare segnalazione e controllo dell'assegnazione senza decremento inventariale. | GX-VEH-006 | TBD-14, TBD-18, TBD-19 |
| REQ-VEH-007 / CA-VEH-007-01 | TV-VEH-007 | Registrare rientro senza blocco: nuovo utilizzo possibile; impostare intervallo di preparazione e verificare indisponibilità fino alla sua fine. | GX-VEH-007 | TBD-14, TBD-18, TBD-19 |
| REQ-VEH-008 / CA-VEH-008-01 | TV-VEH-008 | Bloccare un veicolo già prenotato; verificare aggiornamento disponibilità, conflitto evidente e alternative da approvare. | HCM-03:SC-03-25 | TBD-14, TBD-18, TBD-19 |
| REQ-VEH-009 / CA-VEH-009-01 | TV-VEH-009 | Simulare ETA sotto soglia ma incompatibile con visita successiva: alert comunque; simulare ritardo assorbito senza conflitto e verificare comportamento della soglia. | GX-VEH-009 | TBD-14, TBD-18, TBD-19 |
| REQ-OPS-001 / CA-OPS-001-01 | TV-OPS-001 | Concludere in anticipo e poi in ritardo due visite di prova; verificare ETA aggiornate e che eventuale riordino resti proposta. | HCM-03:SC-03-13 | TBD-03, TBD-05, TBD-10, TBD-13, TBD-18, TBD-19 |
| REQ-OPS-002 / CA-OPS-002-01 | TV-OPS-002 | Con buco lungo ma viaggio incompatibile, non imporre rientro; con buco compatibile e sopra soglia proporlo; verificare sempre il rientro finale. | HCM-03:SC-03-02 | TBD-03, TBD-05, TBD-10, TBD-13, TBD-18, TBD-19 |
| REQ-OPS-003 / CA-OPS-003-01 | TV-OPS-003 | Registrare conclusione anticipata; non anticipare automaticamente l'appuntamento successivo né proporre un orario fuori finestra senza nuova verifica. | HCM-03:SC-03-13 | TBD-03, TBD-05, TBD-10, TBD-13, TBD-18, TBD-19 |
| REQ-OPS-004 / CA-OPS-004-01 | TV-OPS-004 | Verificare in integrazione che arrivo, inizio, fine ed esiti generino gli aggiornamenti pertinenti senza un secondo flusso concorrente. | GX-OPS-004 | — |
| REQ-OPS-005 / CA-OPS-005-01 | TV-OPS-005 | Registrare paziente assente; verificare stato non eseguita, motivo e proposta eventuale; nessuna riprogrammazione automatica. | HCM-02:INT-05; HCM-03:SC-03-15 | TBD-03, TBD-05, TBD-10, TBD-13, TBD-18, TBD-19 |
| REQ-OPS-006 / CA-OPS-006-01 | TV-OPS-006 | Registrare mancato contatto senza timer obbligatorio o conteggio chiamate; verificare accettazione del motivo e segnalazione. | HCM-02:INT-05; HCM-03:SC-03-15 | TBD-03, TBD-05, TBD-10, TBD-13, TBD-18, TBD-19 |
| REQ-OPS-007 / CA-OPS-007-01 | TV-OPS-007 | Disconnettere durante una visita, registrare eventi e checklist, riavviare app e riconnettere; verificare persistenza, sincronizzazione una sola volta e segnalazione di eventuali conflitti. | HCM-02:INT-04; HCM-02:INT-08; HCM-03:SC-03-14; HCM-04:SV-16 | TBD-03, TBD-05, TBD-10, TBD-13, TBD-18, TBD-19 |
| REQ-OPS-008 / CA-OPS-008-01 | TV-OPS-008 | Riassegnare una visita da un operatore offline; verificare avviso e blocco di eseguibilità finché l'amministrativo accerta la comunicazione; al ritorno online sincronizzare lo stato. | HCM-02:INT-04; HCM-03:SC-03-26 | TBD-03, TBD-05, TBD-10, TBD-13, TBD-18, TBD-19 |
| REQ-OPS-009 / CA-OPS-009-01 | TV-OPS-009 | In ambiente di test, ricevere posizione simulata del mezzo e mostrarla in hub; non acquisire flussi GPS continui da telefono né richiedere evento partenza. | HCM-02:INT-12 | TBD-03, TBD-05, TBD-10, TBD-13, TBD-18, TBD-19 |
| REQ-OPS-010 / CA-OPS-010-01 | TV-OPS-010 | Sospendere invio GPS oltre soglia; verificare dato marcato obsoleto e alert, quindi ripristinare invio e verificarne risoluzione. | HCM-02:INT-12; HCM-03:SC-03-18; HCM-04:SV-25 | TBD-03, TBD-05, TBD-10, TBD-13, TBD-18, TBD-19 |
| REQ-OPS-011 / CA-OPS-011-01 | TV-OPS-011 | Simulare prossimità: prompt, non arrivo automatico; disattivare GPS: conferma manuale disponibile e sincronizzabile. | HCM-02:INT-12; HCM-03:SC-03-18 | TBD-03, TBD-05, TBD-10, TBD-13, TBD-18, TBD-19 |
| REQ-OPS-012 / CA-OPS-012-01 | TV-OPS-012 | Proporre un pin corretto offline; sincronizzare e verificare che anagrafica non cambi fino ad approvazione; rifiuto mantiene il dato precedente. | GX-OPS-012 | TBD-03, TBD-05, TBD-10, TBD-13, TBD-18, TBD-19 |
| REQ-OPS-013 / CA-OPS-013-01 | TV-OPS-013 | Aprire navigazione esterna; verificare che HomeCare non richieda gestione manuale delle deviazioni e che ETA/alert restino indipendenti dal navigatore. | GX-OPS-013 | TBD-03, TBD-05, TBD-10, TBD-13, TBD-18, TBD-19 |
| REQ-CHT-001 / CA-CHT-001-01 | TV-CHT-001 | Inviare e ricevere messaggio; verificare assenza di chiamate VoIP, registro chiamate o integrazione dialer nel gestionale. | GX-CHT-001 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| REQ-CHT-002 / CA-CHT-002-01 | TV-CHT-002 | Inviare messaggio al canale e uno individuale; verificare visibilità condivisa solo nel primo e assenza di accesso fuori ambito. | GX-CHT-002 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| REQ-CHT-003 / CA-CHT-003-01 | TV-CHT-003 | Inviare un PDF offline e sincronizzarlo; verificare autorizzazioni, anteprima/download, rifiuto di formato o dimensione non ammessi. | HCM-04:SV-21 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| REQ-CHT-004 / CA-CHT-004-01 | TV-CHT-004 | Due amministrativi tentano presa in carico contemporanea: unico responsabile; l'operatore vede assegnatario e risoluzione; il messaggio non modifica visite. | GX-CHT-004 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| REQ-CHT-005 / CA-CHT-005-01 | TV-CHT-005 | Rendere indisponibile responsabile con un altro presente: riassegnazione; senza altri presenti: richiesta aperta non assegnata e alert. | HCM-03:SC-03-21 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| REQ-CHT-006 / CA-CHT-006-01 | TV-CHT-006 | Dichiarare non disponibile un amministrativo con login valido; escluderlo dalle riassegnazioni senza disconnetterlo; verificare inattività oltre soglia. | HCM-03:SC-03-21 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| REQ-CHT-007 / CA-CHT-007-01 | TV-CHT-007 | Creare messaggi letti/non letti e urgenze risolte; verificare riepilogo operativo e filtri archivio. | GX-CHT-007 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| REQ-CHT-008 / CA-CHT-008-01 | TV-CHT-008 | Tentare modifica o cancellazione ordinaria di messaggio inviato: negata; verificare che una correzione aggiunga un messaggio senza riscrivere il precedente. | HCM-04:SV-22 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| REQ-CHT-009 / CA-CHT-009-01 | TV-CHT-009 | Aprire una conversazione e verificare che non sia obbligatorio associarla a una visita né creato un legame automatico. | GX-CHT-009 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| REQ-CHT-010 / CA-CHT-010-01 | TV-CHT-010 | Pubblicare un annuncio; verificarne visibilità ai destinatari, assenza di risposte o modifica da operatore e consultazione offline. | GX-CHT-010 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| REQ-CHT-011 / CA-CHT-011-01 | TV-CHT-011 | Aprire offline un annuncio e sincronizzare; verificare singolo evento e conteggio; non indicare comprensione o richiesta di conferma. | GX-CHT-011 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| REQ-CHT-012 / CA-CHT-012-01 | TV-CHT-012 | Pubblicare annunci con e senza scadenza; alla scadenza archiviare solo il primo; entrambi consultabili secondo autorizzazione e conservazione. | GX-CHT-012 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| REQ-CHT-013 / CA-CHT-013-01 | TV-CHT-013 | Inviare messaggio urgente fuori turno e durante turno: niente push nel primo caso, push nel secondo; riepilogo disponibile al rientro. | HCM-03:SC-03-20; HCM-04:SV-26 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| REQ-CHT-014 / CA-CHT-014-01 | TV-CHT-014 | Trasferire temporaneamente operatore, verificare ambito chat e annunci dopo sincronizzazione, poi ritorno alla sede originaria; nessuna consultazione non autorizzata. | HCM-02:INT-09; HCM-03:SC-03-03; HCM-04:SV-05 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| REQ-CHT-015 / CA-CHT-015-01 | TV-CHT-015 | Inviare messaggi durante visita, pausa interna e intervallo tra turni; verificare regola push senza imporre risposta durante visita o guida. | HCM-03:SC-03-20 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| REQ-CHT-016 / CA-CHT-016-01 | TV-CHT-016 | Verificare che il numero possa essere consultato nella visita, senza flusso di chiamata o registrazione in HomeCare. | GX-CHT-016 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| REQ-CHT-017 / CA-CHT-017-01 | TV-CHT-017 | Disattivare operatore; impedire nuovi accessi e messaggi diretti, mantenere storico autorizzato e applicare revoca al dispositivo quando raggiungibile. | GX-CHT-017 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| REQ-CHT-018 / CA-CHT-018-01 | TV-CHT-018 | Segnare assenza e inviare messaggio; conservarlo senza push fuori turno, consentendone lettura successiva autorizzata. | GX-CHT-018 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| REQ-CHT-019 / CA-CHT-019-01 | TV-CHT-019 | Simulare errore temporaneo, riavvio e invii ripetuti; un solo messaggio ricevuto; errore permanente segnalato. | HCM-02:INT-08 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| REQ-CHT-020 / CA-CHT-020-01 | TV-CHT-020 | Cercare testo noto in messaggio, PDF testuale e scansione di prova; limitare risultati agli autorizzati e rimuovere dall'indice contenuti cancellati legittimamente. | HCM-02:INT-10; HCM-04:SV-24 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| REQ-HUB-001 / CA-HUB-001-01 | TV-HUB-001 | Personalizzare dashboard e riaprire sessione; verificare layout persistente e alert critico visibile anche se si nasconde un modulo ordinario. | GX-HUB-001 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| REQ-HUB-002 / CA-HUB-002-01 | TV-HUB-002 | Applicare filtro in calendario e selezionare visita; verificare tabella coerente e modifica filtro riflessa in entrambe le viste. | GX-HUB-002 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| REQ-HUB-003 / CA-HUB-003-01 | TV-HUB-003 | Cambiare risorsa o orario; visualizzare effetti e alternative fattibili; confermare esplicitamente e bloccare se risorse nel frattempo non più disponibili. | GX-HUB-003 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| REQ-HUB-004 / CA-HUB-004-01 | TV-HUB-004 | Generare conflitto turno; accedere alla visita dall'alert contestuale e centrale senza dover usare modulo crisi dedicato. | GX-HUB-004 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| REQ-HUB-005 / CA-HUB-005-01 | TV-HUB-005 | Modificare manualmente una visita e verificare assenza di azione bulk; simulare assenza e verificare proposta coordinata multi-visita. | GX-HUB-005 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| REQ-HUB-006 / CA-HUB-006-01 | TV-HUB-006 | Inserire richiesta senza risorse: nessuna visita confermata; con risorse disponibili e approvazione: visita confermata completa. | GX-HUB-006 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| REQ-HUB-007 / CA-HUB-007-01 | TV-HUB-007 | Modificare singola occorrenza e poi regola futura; verificare rispetto del perimetro e assenza di alterazione delle occorrenze passate. | GX-HUB-007 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| REQ-HUB-008 / CA-HUB-008-01 | TV-HUB-008 | Cancellare un'occorrenza futura; verificare risorse libere, motivo, nessuna proposta di riordino per la sola cancellazione e altre occorrenze immutate. | HCM-03:SC-03-16 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| REQ-HUB-009 / CA-HUB-009-01 | TV-HUB-009 | Sostituire con operatore non qualificato: conferma negata; con risorse compatibili: conferma dopo verifica finale. | GX-HUB-009 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| REQ-HUB-010 / CA-HUB-010-01 | TV-HUB-010 | Aprire bozza, uscire, riaprire; verificare recupero e assenza di riserva. Se altra visita occupa la risorsa, rifiutare conferma obsoleta. | HCM-03:SC-03-11 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| REQ-HUB-011 / CA-HUB-011-01 | TV-HUB-011 | Due amministrativi aprono stessa versione, confermano modifiche concorrenti; solo primo commit valido, il secondo riceve conflitto e deve aggiornare/rivalutare. | HCM-02:INT-01; HCM-03:SC-03-11 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| REQ-HUB-012 / CA-HUB-012-01 | TV-HUB-012 | Modificare durata con motivo; verificare storico individuale e filtro centralizzato, accesso negato a sede non autorizzata e assenza di modifica diretta. | HCM-03:SC-03-23 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| REQ-HUB-013 / CA-HUB-013-01 | TV-HUB-013 | Esportare visite filtrate con colonne scelte, riusare configurazione e verificare audit; tentare export fuori sede: negato. | GX-HUB-013 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| REQ-HUB-014 / CA-HUB-014-01 | TV-HUB-014 | Cercare frammento di cognome e targa con maiuscole diverse; risultati raggruppati solo nella sede corrente. | GX-HUB-014 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| REQ-HUB-015 / CA-HUB-015-01 | TV-HUB-015 | Salvare vista con data relativa, riaprire giorno seguente; verificare nuova data, impostazioni personali e criticità visibili. | GX-HUB-015 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| REQ-HUB-016 / CA-HUB-016-01 | TV-HUB-016 | Passare da una sede a un'altra; verificare dati e bozze separati, rifiuto modifica con ID di sede diversa. | HCM-03:SC-03-03 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| REQ-HUB-017 / CA-HUB-017-01 | TV-HUB-017 | Ricevere alert sede B mentre si opera in A; aprirlo e cambiare sede se autorizzato; nessun alert interaziendale. | HCM-03:SC-03-03 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| REQ-HUB-018 / CA-HUB-018-01 | TV-HUB-018 | Cambiare amministrativo disponibile; verificare criticità condivise e bozze non trasferite, senza procedura di consegna obbligatoria. | GX-HUB-018 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| REQ-HUB-019 / CA-HUB-019-01 | TV-HUB-019 | Scrivere entrambe le note; verificare che app operatore riceva solo istruzioni e che siano accessibili offline nel proprio ambito. | HCM-04:SV-20 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| REQ-HUB-020 / CA-HUB-020-01 | TV-HUB-020 | Avviare visita; modificare nota e stima fine con aggiornamento ETA; tentare modifica operatore o indirizzo: negata. | GX-HUB-020 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| REQ-HUB-021 / CA-HUB-021-01 | TV-HUB-021 | Correggere fine effettiva con motivo; rifiutare fine prima di inizio, preservare valori originali e verificare KPI aggiornato. | GX-HUB-021 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| REQ-HUB-022 / CA-HUB-022-01 | TV-HUB-022 | Completare erroneamente e riaprire; verificare inizio originario, precedente fine storicizzata e nuovo completamento contato una sola volta. | HCM-03:SC-03-17 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| REQ-HUB-023 / CA-HUB-023-01 | TV-HUB-023 | Interrompere visita iniziata offline con motivo; sincronizzare, avvisare hub e preservare tempi; nessuna nuova visita generata automaticamente. | HCM-02:INT-05; HCM-03:SC-03-14 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| REQ-HUB-024 / CA-HUB-024-01 | TV-HUB-024 | Terminare serie da data futura e verificare preservazione delle precedenti/iniziate; per nuova ricorrenza creare una nuova regola. | GX-HUB-024 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| REQ-HUB-025 / CA-HUB-025-01 | TV-HUB-025 | Inserire due prestazioni identiche intenzionali: alert non bloccante; ripetere identica richiesta tecnica con stesso ID: nessun duplicato tecnico. | GX-HUB-025 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| REQ-HUB-026 / CA-HUB-026-01 | TV-HUB-026 | Pianificare ricorrenza con finestra e verifica amministrativa; nessun calendario paziente obbligatorio. | GX-HUB-026 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| REQ-HUB-027 / CA-HUB-027-01 | TV-HUB-027 | Con turno e mezzo disponibili in giorno festivo, ottenere slot; senza disponibilità, nessuno slot. | GX-HUB-027 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| REQ-HUB-028 / CA-HUB-028-01 | TV-HUB-028 | Confermare orario A; aggiornare ETA a B senza riscrivere A; tentare modifica dell'accordo senza verifica amministrativa col paziente: non confermabile. | HCM-03:SC-03-07; HCM-03:SC-03-13 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| REQ-HUB-029 / CA-HUB-029-01 | TV-HUB-029 | Verificare assenza di stato operativo attivo/inattivo obbligatorio e possibilità di applicare regole di conservazione. | GX-HUB-029 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| REQ-HUB-030 / CA-HUB-030-01 | TV-HUB-030 | Cambiare domicilio anagrafico; verificare indirizzo storico e confermate non riscritte; modifica di visita futura passa da verifica assistita. | GX-HUB-030 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| REQ-HUB-031 / CA-HUB-031-01 | TV-HUB-031 | Confermare visita futura dopo le 16 e verificarne presenza online senza pubblicazione; disconnettere operatore e verificare aggiornamento al ritorno. | HCM-02:INT-04; HCM-03:SC-03-26 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| REQ-HUB-032 / CA-HUB-032-01 | TV-HUB-032 | Trasferire richiesta pendente da A a B con autorizzazione e verificare storico e presa in carico; rifiutare trasferimento interaziendale o uso su confermata come se pendente. | GX-HUB-032 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| REQ-HUB-033 / CA-HUB-033-01 | TV-HUB-033 | Tentare creazione dall'app operatore: non disponibile/negata; amministrativo può creare richiesta dopo comunicazione. | GX-HUB-033 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| REQ-HUB-034 / CA-HUB-034-01 | TV-HUB-034 | Con hub chiuso simulare D-1 e pre-avvio; verificare controlli, alert e proposte persistenti senza alterazione delle confermate o ritardo pubblicazione. | HCM-03:SC-03-26 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| REQ-APP-001 / CA-APP-001-01 | TV-APP-001 | Aprire app con visite assegnate; verificare prossima visita evidente e accesso alle cinque sezioni dal dock. | GX-APP-001 | TBD-09, TBD-10, TBD-13, TBD-23 |
| REQ-APP-002 / CA-APP-002-01 | TV-APP-002 | Aprire visita e verificare informazioni e istruzioni autorizzate; registrare arrivo-inizio-fine, verificare ordine; consentire alternativa non eseguita o interruzione pertinente. | HCM-04:SV-20 | TBD-09, TBD-10, TBD-13, TBD-23 |
| REQ-APP-003 / CA-APP-003-01 | TV-APP-003 | Cambiare vista e cercare una visita assegnata futura; verificarne consultazione offline se sincronizzata e impossibilità di cambiare appuntamento dall'agenda. | GX-APP-003 | TBD-09, TBD-10, TBD-13, TBD-23 |
| REQ-APP-004 / CA-APP-004-01 | TV-APP-004 | Aprire mappa per giorno selezionato; verificare marker, percorso, legenda, riepilogo, collegamento navigazione e assenza posizione colleghi. | HCM-03:SC-03-18 | TBD-09, TBD-10, TBD-13, TBD-23 |
| REQ-APP-005 / CA-APP-005-01 | TV-APP-005 | Spuntare dotazione e aggiungere visita con extra; verificare nuova voce senza perdita delle spunte, una sola voce per attrezzatura duplicata e alert per mancanza. | HCM-03:SC-03-27 | TBD-09, TBD-10, TBD-13, TBD-23 |
| REQ-APP-006 / CA-APP-006-01 | TV-APP-006 | Aprire profilo durante trasferimento; verificare sedi e turni aggiornati, assenza statistiche e modifica qualifiche o veicolo. | GX-APP-006 | TBD-09, TBD-10, TBD-13, TBD-23 |
| REQ-APP-007 / CA-APP-007-01 | TV-APP-007 | Inviare segnalazione offline, riconnettere e verificare notifica hub una sola volta; non avviare chiamata né modificare piano. | GX-APP-007 | TBD-09, TBD-10, TBD-13, TBD-23 |
| REQ-APP-008 / CA-APP-008-01 | TV-APP-008 | Ricevere notifiche ordinarie/urgenti e verificarne ordine, deep link e conteggio, anche consultando quelle già sincronizzate offline. | GX-APP-008 | TBD-09, TBD-10, TBD-13, TBD-23 |
| REQ-APP-009 / CA-APP-009-01 | TV-APP-009 | Modificare visita, aprire dettaglio e verificare scomparsa badge; modificarla nuovamente e verificare riapparizione. | GX-APP-009 | TBD-09, TBD-10, TBD-13, TBD-23 |
| REQ-APP-010 / CA-APP-010-01 | TV-APP-010 | Registrare evento offline, verificare badge pendente, poi ritorno online e rimozione dopo conferma server; in conflitto non sovrascrivere silenziosamente. | HCM-02:INT-08; HCM-03:SC-03-14 | TBD-09, TBD-10, TBD-13, TBD-23 |
| REQ-APP-011 / CA-APP-011-01 | TV-APP-011 | Riavviare app con sessione valida e biometria facoltativa; revocare sessione e verificare blocco quando noto; nessun flusso GPS continuo. | GX-APP-011 | TBD-09, TBD-10, TBD-13, TBD-23 |
| REQ-APP-012 / CA-APP-012-01 | TV-APP-012 | Verificare che profilo e home non presentino indicatori individuali di performance o riepilogo statistico di fine turno. | GX-APP-012 | TBD-09, TBD-10, TBD-13, TBD-23 |
| REQ-OPT-001 / CA-OPT-001-01 | TV-OPT-001 | Confrontare soluzione economica ma non fattibile con una fattibile; escludere la prima; a parità di fattibilità rispettare gerarchia di 4.1.3. | HCM-03:SC-03-05 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 |
| REQ-OPT-002 / CA-OPT-002-01 | TV-OPT-002 | Verificare che ogni confronto generale richiami la gerarchia vigente 4.1.3 e non l'ordinamento originario. | GX-OPT-002 | — |
| REQ-OPT-003 / CA-OPT-003-01 | TV-OPT-003 | Due soluzioni con diversa copertura: prevale copertura secondo gerarchia, non costo inferiore. A parità di copertura, ridurre L e usare C secondo regola; verificare che una soluzione non fattibile sia esclusa e che un timeout sia classificato correttamente. | HCM-03:SC-03-05 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 |
| REQ-OPT-004 / CA-OPT-004-01 | TV-OPT-004 | Eseguire casi singolo slot e ripianificazione complessa; verificare stesso contratto funzionale e validatore, senza chiedere all'utente algoritmo da usare. | HCM-03:SC-03-28 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 |
| REQ-OPT-005 / CA-OPT-005-01 | TV-OPT-005 | Con richiesta ordinaria senza slot, proporre date vicine fattibili; con urgenza, simulare soluzione territoriale entro soglie e una fuori soglia, scartare quest'ultima e cercare alternativa, mostrando impatti e richiedendo approvazione. | HCM-02:INT-01; HCM-02:INT-03; HCM-03:SC-03-01; HCM-03:SC-03-07 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 |
| REQ-OPT-006 / CA-OPT-006-01 | TV-OPT-006 | Simulare due scenari con stesso ritardo urgente iniziale ma diverso impatto residuo; verificare applicazione della regola approvata a tutte le visite, scarto fuori massimo e rispetto rientro. | HCM-02:INT-03; HCM-03:SC-03-06 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 |
| REQ-OPT-007 / CA-OPT-007-01 | TV-OPT-007 | Per viaggi brevi/lunghi verificare applicazione dei limiti del buffer configurato e che il buffer possa essere escluso solo secondo la configurazione autorizzata; ricontrollare fattibilità. | HCM-03:SC-03-01 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 |
| REQ-OPT-008 / CA-OPT-008-01 | TV-OPT-008 | Con primo istante fattibile 10:07, proporre 10:15 se ancora fattibile; non proporre 10:15 se viola prossimo impegno; mantenere tempi reali non arrotondati. | GX-OPT-008 | — |
| REQ-OPT-009 / CA-OPT-009-01 | TV-OPT-009 | Con due operatori fattibili allo stesso orario e costi incrementali differenti, selezionare il meno costoso nel caso ordinario non ricorrente; scartare candidato non fattibile. | GX-OPT-009 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 |
| REQ-OPT-010 / CA-OPT-010-01 | TV-OPT-010 | Con più di cinque slot, visualizzare i cinque migliori, consentire altri risultati; a ogni orario associare la migliore risorsa fattibile secondo la regola e rivalidare alla scelta. | GX-OPT-010 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 |
| REQ-OPT-011 / CA-OPT-011-01 | TV-OPT-011 | Confrontare due programmi a uguale copertura, uno più continuo entro soglia e uno meno continuo; favorire il primo. Se il primo eccede soglia o viola vincoli, non privilegiarlo per sola continuità. | HCM-02:INT-06; HCM-03:SC-03-09 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 |
| REQ-OPT-012 / CA-OPT-012-01 | TV-OPT-012 | Richiesta a 30 giorni con turni noti: consentire pianificazione oltre sette giorni; senza turni per ultima settimana mantenerla pendente e proporla dopo importazione. | HCM-02:INT-06; HCM-03:SC-03-08 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 |
| REQ-OPT-013 / CA-OPT-013-01 | TV-OPT-013 | Con provider simulato verificare richieste su tratte filtrate, dati minimi senza nominativi e uso di orario atteso; navigazione esterna funziona senza attribuire al navigatore dati live non forniti; app mostra mappa e stime corrette. | HCM-02:INT-13; HCM-03:SC-03-01; HCM-03:SC-03-19 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 |
| REQ-OPT-014 / CA-OPT-014-01 | TV-OPT-014 | Simulare ritardo assorbito, mancato orario lieve e rischio di violazione turno; verificare rispettivamente aggiornamento, alert e proposta locale quando fattibile, senza trigger ripetuti equivalenti. | HCM-03:SC-03-06; HCM-03:SC-03-13 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 |
| REQ-OPT-015 / CA-OPT-015-01 | TV-OPT-015 | Forzare timeout con soluzione valida e senza soluzione; restituire rispettivamente fattibile e ricerca inconclusa, senza etichettare quest'ultima come impossibilità provata. | HCM-03:SC-03-28 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 |
| REQ-OPT-016 / CA-OPT-016-01 | TV-OPT-016 | Simulare errore provider con cache valida e senza dati validi; nel secondo caso nessuna nuova conferma non verificata, confermate preservate e alert/retry. | HCM-02:INT-13; HCM-03:SC-03-19 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 |
| REQ-REP-001 / CA-REP-001-01 | TV-REP-001 | Accedere come Direzione e personalizzare dashboard; tentare accesso statistiche via UI/API come amministrativo anche con eccezioni: negato; dashboard operativa ordinaria resta disponibile. | HCM-02:INT-11; HCM-03:SC-03-24; HCM-04:SV-06 | TBD-06, TBD-13, TBD-24 |
| REQ-REP-002 / CA-REP-002-01 | TV-REP-002 | Su dataset sintetico con tutti gli esiti, verificare conteggi distinti e indicatori contro dizionario KPI; nessuna classificazione di qualità clinica. | GX-REP-002 | TBD-06, TBD-13, TBD-24 |
| REQ-REP-003 / CA-REP-003-01 | TV-REP-003 | Calcolare KPI con pause e GPS mancante; escludere pause dall'inattività, distinguere stimato/effettivo e segnalare mancante senza richieste aggiuntive al provider. | GX-REP-003 | TBD-06, TBD-13, TBD-24 |
| REQ-REP-004 / CA-REP-004-01 | TV-REP-004 | Con operatore multiqualifica e turno di prova, verificare totale ore non duplicato; controllare attribuzione per qualifica secondo dizionario e assenza ranking dipendenti. | GX-REP-004 | TBD-06, TBD-13, TBD-24 |
| REQ-REP-005 / CA-REP-005-01 | TV-REP-005 | Configurare costo orario e chilometrico e ricavo; calcolare costo/margine stimato su dati prova, indicare margine non calcolabile se ricavo manca, senza generare scritture contabili. | GX-REP-005 | TBD-06, TBD-13, TBD-24 |
| REQ-REP-006 / CA-REP-006-01 | TV-REP-006 | Con operatore trasferito e KPI su due sedi, aggregare correttamente e impedire selezione di un'altra azienda; verificare rapporto ponderato anziché media impropria delle percentuali. | HCM-03:SC-03-03 | TBD-06, TBD-13, TBD-24 |
| REQ-REP-007 / CA-REP-007-01 | TV-REP-007 | Salvare modello, generare report per due periodi ed esportare; non avviare produzione automatica periodica o invio email. | GX-REP-007 | TBD-06, TBD-13, TBD-24 |
| REQ-REP-008 / CA-REP-008-01 | TV-REP-008 | Verificare assenza di assegnazione obiettivi a operatori e giudizi di performance; mantenere alert operativi su conflitti. | GX-REP-008 | TBD-06, TBD-13, TBD-24 |
| REQ-REP-009 / CA-REP-009-01 | TV-REP-009 | Avviare report pesante contemporaneamente a urgenza: verificare precedenza operativa e limite concorrenza; cambiare parametro economico e verificare corretta attribuzione storica. | HCM-02:INT-14 | TBD-06, TBD-13, TBD-24 |
| REQ-SEC-001 / CA-SEC-001-01 | TV-SEC-001 | Verificare matrice dei permessi su API/UI, tentativo auto-escalation negato, revoca effettiva e impossibilità di delegare statistiche. | HCM-02:INT-11; HCM-03:SC-03-24; HCM-04:SV-03; HCM-04:SV-04; HCM-04:SV-06; HCM-04:SV-07; HCM-04:SV-08 | TBD-09, TBD-10, TBD-11, TBD-12, TBD-13, TBD-22, TBD-25 |
| REQ-SEC-002 / CA-SEC-002-01 | TV-SEC-002 | Come amministrativo creare/modificare operatore e amministrativo ordinario autorizzati, tentare creazione direzionale e modifica permessi: negate; sospendere operatore con visite e verificare revoca e proposta di gestione. | HCM-02:INT-11; HCM-03:SC-03-24; HCM-04:SV-02; HCM-04:SV-03; HCM-04:SV-09; HCM-04:SV-12 | TBD-09, TBD-10, TBD-11, TBD-12, TBD-13, TBD-22, TBD-25 |
| REQ-SEC-003 / CA-SEC-003-01 | TV-SEC-003 | Testare login con 2FA attiva e disattiva, password debole rifiutata, ripetuti tentativi limitati e audit senza credenziali in chiaro; biometria non sostituisce TOTP server. | HCM-04:SV-10 | TBD-09, TBD-10, TBD-11, TBD-12, TBD-13, TBD-22, TBD-25 |
| REQ-SEC-004 / CA-SEC-004-01 | TV-SEC-004 | Chiudere e riaprire browser con sessione valida, verificare accesso; alla scadenza massima o revoca richiedere autenticazione. Inattività chat non termina da sola la sessione. | HCM-04:SV-13; HCM-04:SV-18 | TBD-09, TBD-10, TBD-11, TBD-12, TBD-13, TBD-22, TBD-25 |
| REQ-SEC-005 / CA-SEC-005-01 | TV-SEC-005 | Usare link una volta, ripeterlo: rifiuto; reset account sospeso non lo riattiva; con TOTP attiva email reset non bypassa secondo fattore; reset fuori ambito negato. | HCM-04:SV-11 | TBD-09, TBD-10, TBD-11, TBD-12, TBD-13, TBD-22, TBD-25 |
| REQ-SEC-006 / CA-SEC-006-01 | TV-SEC-006 | Accedere da più dispositivi, revocare uno senza interrompere gli altri e verificare aggiornamento; ripetere evento offline da due dispositivi senza duplicare esecuzione. | HCM-02:INT-09; HCM-04:SV-13; HCM-04:SV-16 | TBD-09, TBD-10, TBD-11, TBD-12, TBD-13, TBD-22, TBD-25 |
| REQ-SEC-007 / CA-SEC-007-01 | TV-SEC-007 | Testare cache cifrata e blocco schermo, revocare/cancellare dispositivo online e offline; al reconnect applicare, verificare dati server intatti e indicazione del rischio su attività non sincronizzate. | HCM-02:INT-09; HCM-03:SC-03-22; HCM-04:SV-18; HCM-04:SV-19; HCM-04:SV-32 | TBD-09, TBD-10, TBD-11, TBD-12, TBD-13, TBD-22, TBD-25 |
| REQ-SEC-008 / CA-SEC-008-01 | TV-SEC-008 | Con record scaduto, uno vincolato e uno utile per aggregato anonimo, verificare rispettivamente cancellazione, conservazione e anonimizzazione non reversibile secondo regola validata; audit senza copie inutili. | HCM-02:INT-10; HCM-03:SC-03-23; HCM-04:SV-23; HCM-04:SV-24; HCM-04:SV-29 | TBD-09, TBD-10, TBD-11, TBD-12, TBD-13, TBD-22, TBD-25 |
| REQ-SEC-009 / CA-SEC-009-01 | TV-SEC-009 | Simulare accesso cross-tenant e cambio permesso; generare evento protetto e alert Direzione; amministrativo non consulta audit, log non contiene credenziali. | HCM-02:INT-11; HCM-03:SC-03-23; HCM-03:SC-03-24; HCM-04:SV-03; HCM-04:SV-06; HCM-04:SV-28 | TBD-09, TBD-10, TBD-11, TBD-12, TBD-13, TBD-22, TBD-25 |
| REQ-SEC-010 / CA-SEC-010-01 | TV-SEC-010 | Con sorgente simulata verificare posizione e timestamp, assenza raccolta telefonica continua e assenza storico completo anche nel servizio intermedio; non abilitare monitoraggio reale prima della verifica e autorizzazione applicabili. | HCM-02:INT-12; HCM-03:SC-03-18; HCM-04:SV-25; HCM-04:SV-27 | TBD-13, TBD-19, TBD-25 |
| REQ-SEC-011 / CA-SEC-011-01 | TV-SEC-011 | Delegare autorizzazione, eseguire operazione lecita su dati in scope e verificare audit; tentare dati fuori sede, cancellazione in legal hold o uso dopo revoca: negati. | HCM-02:INT-10; HCM-02:INT-11; HCM-03:SC-03-23; HCM-03:SC-03-24; HCM-04:SV-07; HCM-04:SV-22; HCM-04:SV-23 | TBD-09, TBD-10, TBD-11, TBD-12, TBD-13, TBD-22, TBD-25 |
| REQ-SEC-012 / CA-SEC-012-01 | TV-SEC-012 | Simulare accesso invalido: blocco; export anomalo incerto: alert senza sospensione arbitraria; dispositivo perso: revoca/wipe autorizzati e audit. | HCM-04:SV-19; HCM-04:SV-28 | TBD-09, TBD-10, TBD-11, TBD-12, TBD-13, TBD-22, TBD-25 |
| REQ-SEC-013 / CA-SEC-013-01 | TV-SEC-013 | Simulare perdita e ripristino in staging con DB e allegati coerenti; misurare RPO/RTO, riconciliare coda offline e impedire riapparizione dei dati cancellati; allertare per backup fallito. | HCM-02:INT-10; HCM-02:INT-17; HCM-04:SV-29 | TBD-13, TBD-25 |
| REQ-SEC-014 / CA-SEC-014-01 | TV-SEC-014 | Verificare connessioni cifrate e storage protetto, accessi KMS autorizzati e recupero documentato; nessun segreto in repository/log; rotazione senza perdita dei dati. | HCM-04:SV-30 | TBD-09, TBD-10, TBD-11, TBD-12, TBD-13, TBD-22, TBD-25 |
| REQ-SEC-015 / CA-SEC-015-01 | TV-SEC-015 | Inserire vulnerabilità critica o test isolamento fallito in pipeline: impedire rilascio; verificare evidenze pentest e dati non produttivi in staging. | HCM-04:SV-30 | TBD-25 |
| REQ-SEC-016 / CA-SEC-016-01 | TV-SEC-016 | Verificare regioni di DB e backup e payload di integrazioni; bloccare attivazione del fornitore senza verifica privacy/contrattuale pertinente. | HCM-04:SV-26 | TBD-13, TBD-25 |
| REQ-CFG-001 / CA-CFG-001-01 | TV-CFG-001 | Attivare due aziende da pannello e verificare isolamento, credenziali iniziali sicure e assenza di accesso del gestore ai dati operativi senza autorizzazione distinta. | HCM-02:INT-16; HCM-04:SV-01 | TBD-18, TBD-20, TBD-21, TBD-22 |
| REQ-CFG-002 / CA-CFG-002-01 | TV-CFG-002 | Modificare parametro aziendale, verificare ereditarietà e override sede, reset e storico; accettare modifica valida senza simulazione preventiva, segnalando eventuali conflitti al normale controllo. | HCM-02:INT-15; HCM-03:SC-03-25; HCM-03:SC-03-26 | TBD-18, TBD-20, TBD-21, TBD-22 |
| REQ-CFG-003 / CA-CFG-003-01 | TV-CFG-003 | Delegare amministrativo a configurare sede A, negare sede B e concessione di delega a terzi; revocare e verificare blocco. | HCM-02:INT-15; HCM-03:SC-03-24; HCM-04:SV-08 | TBD-18, TBD-20, TBD-21, TBD-22 |
| REQ-CFG-004 / CA-CFG-004-01 | TV-CFG-004 | Inserire valore fuori range consentito: rifiuto; confermare valido, verificare storico e reset, senza suggerire automaticamente nuovo parametro da una simulazione. | HCM-02:INT-15; HCM-03:SC-03-25 | TBD-18, TBD-20, TBD-21, TBD-22 |
| REQ-CFG-005 / CA-CFG-005-01 | TV-CFG-005 | Configurare loghi diversi per due aziende e verificare visualizzazione corretta senza modifica di codice o palette separata. | GX-CFG-005 | TBD-18, TBD-20, TBD-21, TBD-22 |
| REQ-CFG-006 / CA-CFG-006-01 | TV-CFG-006 | Attivare due tenant con medesime funzioni; nessun pannello per disabilitare moduli commercialmente, mantenendo blocco GPS non autorizzato. | HCM-02:INT-16 | TBD-18, TBD-20, TBD-21, TBD-22 |
| REQ-CFG-007 / CA-CFG-007-01 | TV-CFG-007 | Rinominare e disattivare qualifica in uso; verificare ID e storico preservati, dipendenze visibili e nessuna nuova assegnazione incompatibile. | GX-CFG-007 | TBD-18, TBD-20, TBD-21, TBD-22 |
| REQ-CFG-008 / CA-CFG-008-01 | TV-CFG-008 | Mappare due formati e riusare mapping; bloccare import con errore, confermare import valida e verificare prevalenza, storico e gestione conflitto. | GX-CFG-008 | TBD-18, TBD-20, TBD-21, TBD-22 |
| REQ-CFG-009 / CA-CFG-009-01 | TV-CFG-009 | Disattivare tenant in test: accessi online e job bloccati, dati preservati, altri tenant attivi; verificare revoca al reconnect e audit, poi riattivazione autorizzata. | HCM-04:SV-31 | TBD-18, TBD-20, TBD-21, TBD-22 |
| REQ-CFG-010 / CA-CFG-010-01 | TV-CFG-010 | Interrompere wizard e riprendere; impedire avvio con prerequisiti mancanti secondo regole definite; completare e verificare passaggio all'interfaccia ordinaria. | HCM-02:INT-16 | TBD-18, TBD-20, TBD-21, TBD-22 |
| REQ-ARC-001 / CA-ARC-001-01 | TV-ARC-001 | Verificare che un lavoro pesante non blocchi API e che worker possa essere scalato indipendentemente; conferme rivalidate sul DB. | HCM-05:ARCH-VAL-001; HCM-05:ARCH-VAL-002; HCM-05:ARCH-VAL-022 | TBD-17, TBD-25, TBD-26, TBD-27 |
| REQ-ARC-002 / CA-ARC-002-01 | TV-ARC-002 | Verificare contratto OpenAPI, API e worker testabili e accesso DB coerente; registrare versioni validate in HCM-05/HCM-08. | HCM-05:ARCH-VAL-003; HCM-05:ARCH-VAL-025 | TBD-17, TBD-25, TBD-26, TBD-27 |
| REQ-ARC-003 / CA-ARC-003-01 | TV-ARC-003 | Compilare app di prova con tipi generati; testare caricamento e verifica backend dei permessi senza affidarsi alla sola UI. | HCM-05:ARCH-VAL-005; HCM-05:ARCH-VAL-010; HCM-05:ARCH-VAL-025 | TBD-17, TBD-25, TBD-26, TBD-27 |
| REQ-ARC-004 / CA-ARC-004-01 | TV-ARC-004 | Build Android installabile senza Expo Go; testare cache cifrata, navigazione e sync offline su dispositivi supportati. | HCM-05:ARCH-VAL-011; HCM-05:ARCH-VAL-024 | TBD-17, TBD-25, TBD-26, TBD-27 |
| REQ-ARC-005 / CA-ARC-005-01 | TV-ARC-005 | Eseguire test negativi cross-tenant su DB/API, code, oggetti, cache e notifiche; nessuna lettura/scrittura o fuga di dati tra aziende. | HCM-02:INT-16; HCM-04:SV-01; HCM-04:SV-04; HCM-04:SV-14; HCM-04:SV-15; HCM-05:ARCH-VAL-005; HCM-05:ARCH-VAL-006; HCM-05:ARCH-VAL-007; HCM-05:ARCH-VAL-015 | TBD-17, TBD-25, TBD-26, TBD-27 |
| REQ-ARC-006 / CA-ARC-006-01 | TV-ARC-006 | Verificare esecuzione dei casi di ottimizzazione con librerie autorizzate all'uso commerciale senza licenza solver a pagamento e validatore indipendente. | HCM-05:ARCH-VAL-019 | TBD-17, TBD-25, TBD-26, TBD-27 |
| REQ-ARC-007 / CA-ARC-007-01 | TV-ARC-007 | Saturare P4 in test e avviare P1; verificare servizio prioritario senza starvation indefinita, retry deduplicato e stato persistente. | HCM-02:INT-14; HCM-05:ARCH-VAL-002; HCM-05:ARCH-VAL-009 | TBD-17, TBD-25, TBD-26, TBD-27 |
| REQ-ARC-008 / CA-ARC-008-01 | TV-ARC-008 | Interrompere WebSocket mentre si modifica piano; riconnettere e recuperare eventi mancanti senza duplicazioni; revocare scope e impedire ulteriori eventi non autorizzati. | HCM-05:ARCH-VAL-008; HCM-05:ARCH-VAL-010; HCM-05:ARCH-VAL-014 | TBD-17, TBD-25, TBD-26, TBD-27 |
| REQ-ARC-009 / CA-ARC-009-01 | TV-ARC-009 | Registrare eventi offline da più dispositivi, ripetere invii e forzare conflitti; una sola applicazione di evento idempotente, conflitti incompatibili visibili e accesso revocato al reconnect. | HCM-02:INT-08; HCM-03:SC-03-14; HCM-04:SV-16; HCM-05:ARCH-VAL-011; HCM-05:ARCH-VAL-012; HCM-05:ARCH-VAL-013 | TBD-17, TBD-25, TBD-26, TBD-27 |
| REQ-ARC-010 / CA-ARC-010-01 | TV-ARC-010 | Caricare file valido e file di test antivirus, verificare quarantena del secondo e rifiuto di URL scaduto o non autorizzato; verificare rimozione coordinata indice/storage. | HCM-04:SV-21; HCM-05:ARCH-VAL-015; HCM-05:ARCH-VAL-021 | TBD-17, TBD-25, TBD-26, TBD-27 |
| REQ-ARC-011 / CA-ARC-011-01 | TV-ARC-011 | Con cache obsoleta dopo prenotazione concorrente, la conferma usa dati aggiornati e impedisce conflitto; guasto cache non autorizza uso di dati non validi. | HCM-05:ARCH-VAL-016 | TBD-17, TBD-25, TBD-26, TBD-27 |
| REQ-ARC-012 / CA-ARC-012-01 | TV-ARC-012 | Simulare coda bloccata e backup fallito; verificare metrica/alert e correlazione tecnica senza payload personali superflui. | HCM-05:ARCH-VAL-020 | TBD-17, TBD-25, TBD-26, TBD-27 |
| REQ-ARC-013 / CA-ARC-013-01 | TV-ARC-013 | Ricreare container staging conservando dati e scalare worker; verificare scansione immagini e ambienti separati. | HCM-05:ARCH-VAL-022 | TBD-17, TBD-25, TBD-26, TBD-27 |
| REQ-ARC-014 / CA-ARC-014-01 | TV-ARC-014 | Forzare test fallito: release bloccata; con test superati richiedere approvazione umana e verificare migrazione/rollback con app precedente compatibile. | HCM-05:ARCH-VAL-023; HCM-05:ARCH-VAL-025 | TBD-17, TBD-25, TBD-26, TBD-27 |
| REQ-ARC-015 / CA-ARC-015-01 | TV-ARC-015 | Installare build con ID distinti e simulare update facoltativo e obbligatorio, verificando accesso autenticato e preservazione degli eventi pendenti secondo politica di sicurezza. | HCM-04:SV-32; HCM-05:ARCH-VAL-024 | TBD-17, TBD-25, TBD-26, TBD-27 |
| REQ-ARC-016 / CA-ARC-016-01 | TV-ARC-016 | Simulare indisponibilità e aumento costi di provider; generare alert e degradare solo funzioni interessate, senza cambio automatico fornitore o cutoff economico arbitrario. | HCM-02:INT-13; HCM-05:ARCH-VAL-017; HCM-05:ARCH-VAL-018 | TBD-17, TBD-25, TBD-26, TBD-27 |
| REQ-ARC-017 / CA-ARC-017-01 | TV-ARC-017 | Conferme concorrenti su stesso mezzo: al più una valida; import turno incompatibile conserva visita confermata e segnala non fattibilità, senza creare nuova assegnazione invalida. | HCM-02:INT-01; HCM-02:INT-14; HCM-03:SC-03-02; HCM-03:SC-03-11; HCM-05:ARCH-VAL-003; HCM-05:ARCH-VAL-004; HCM-05:ARCH-VAL-006; HCM-05:ARCH-VAL-008 | TBD-17, TBD-25, TBD-26, TBD-27 |
| REQ-ARC-018 / CA-ARC-018-01 | TV-ARC-018 | Eseguire benchmark riproducibili su casi semplici e complessi; verificare scelta automatica del metodo, validità indipendente e classificazione timeout/infeasibilità. | HCM-03:SC-03-28; HCM-05:ARCH-VAL-019 | TBD-17, TBD-25, TBD-26, TBD-27 |
| REQ-ARC-019 / CA-ARC-019-01 | TV-ARC-019 | Verificare suite riproducibile e evidenze per ogni classe di test; bloccare rilascio con violazioni hard o isolamento; misurare e documentare target preliminari prima di renderli definitivi. | HCM-02:INT-17; HCM-05:ARCH-VAL-001; HCM-05:ARCH-VAL-002; HCM-05:ARCH-VAL-003; HCM-05:ARCH-VAL-004; HCM-05:ARCH-VAL-005; HCM-05:ARCH-VAL-006; HCM-05:ARCH-VAL-007; HCM-05:ARCH-VAL-008; HCM-05:ARCH-VAL-009; HCM-05:ARCH-VAL-010; HCM-05:ARCH-VAL-011; HCM-05:ARCH-VAL-012; HCM-05:ARCH-VAL-013; HCM-05:ARCH-VAL-014; HCM-05:ARCH-VAL-015; HCM-05:ARCH-VAL-016; HCM-05:ARCH-VAL-017; HCM-05:ARCH-VAL-018; HCM-05:ARCH-VAL-019; HCM-05:ARCH-VAL-020; HCM-05:ARCH-VAL-021; HCM-05:ARCH-VAL-022; HCM-05:ARCH-VAL-023; HCM-05:ARCH-VAL-024; HCM-05:ARCH-VAL-025 | TBD-17, TBD-25, TBD-26, TBD-27 |
| REQ-ARC-020 / CA-ARC-020-01 | TV-ARC-020 | Campionare attività e verificarne dipendenze, requisito, test ed evidenze DoD; non dichiarare pronta una release con funzionalità approvate non implementate o test bloccanti aperti. | GX-ARC-020 | TBD-17, TBD-25, TBD-26, TBD-27 |
| REQ-SCH-001 / CA-SCH-001-01 | TV-SCH-001 | Con concordato A e stima B, verificare che A rimanga tale anche dopo nuovo ETA C. | HCM-02:INT-03 | TBD-02, TBD-04, TBD-05 |
| REQ-SCH-002 / CA-SCH-002-01 | TV-SCH-002 | Generare ritardo e nuova stima; concordato ed effettivo restano invariati. | HCM-02:INT-03 | TBD-02, TBD-04, TBD-05 |
| REQ-SCH-003 / CA-SCH-003-01 | TV-SCH-003 | Registrare eventi reali diversi dal concordato e rettificarne uno con motivo; conservare originale e revisione. | HCM-02:INT-03 | TBD-02, TBD-04, TBD-05 |
| REQ-URG-001 / CA-URG-001-01 | TV-URG-001 | Scartare proposta oltre massimo anche con approvazione; accettare verifica soglia per caso entro limite, ferme altre condizioni. | HCM-02:INT-03; HCM-03:SC-03-06 | TBD-01, TBD-02, TBD-08 |
| REQ-URG-002 / CA-URG-002-01 | TV-URG-002 | Proposta entro soglia senza verifica/approvazione resta non operativa; oltre soglia non può essere approvata come deroga ordinaria. | HCM-02:INT-03; HCM-03:SC-03-07 | TBD-01, TBD-02, TBD-08 |
| REQ-COM-001 / CA-COM-001-01 | TV-COM-001 | Riassegnare da operatore offline; solo dopo accertamento amministrativo può proseguire il flusso di eseguibilità. | HCM-02:INT-04; HCM-03:SC-03-12; HCM-04:SV-17 | TBD-03, TBD-10 |
| REQ-COM-002 / CA-COM-002-01 | TV-COM-002 | Con vecchia assegnazione offline e nuovo operatore online, impedire esecuzione del nuovo piano prima della verifica; dopo verifica rivalidare altri vincoli. | HCM-02:INT-04; HCM-03:SC-03-12; HCM-03:SC-03-26; HCM-04:SV-17 | TBD-03, TBD-10 |
| REQ-VIS-001 / CA-VIS-001-01 | TV-VIS-001 | Import turno incompatibile non annulla automaticamente la confermata. | HCM-02:INT-02; HCM-03:SC-03-10; HCM-03:SC-03-25; HCM-04:SV-12 | TBD-04, TBD-05, TBD-14 |
| REQ-VIS-002 / CA-VIS-002-01 | TV-VIS-002 | Rendere indisponibile mezzo e verificare stato non fattibile corrente, motivazione e alternative senza cancellazione. | HCM-02:INT-02; HCM-03:SC-03-10; HCM-03:SC-03-25 | TBD-04, TBD-05, TBD-14 |
| REQ-VIS-003 / CA-VIS-003-01 | TV-VIS-003 | Eseguire nuova conferma incompatibile (blocco), poi importazione reale incompatibile con visita preesistente (registrata e segnalata). | HCM-02:INT-02; HCM-03:SC-03-10; HCM-03:SC-03-25 | TBD-04, TBD-05, TBD-14 |
| REQ-ECO-001 / CA-ECO-001-01 | TV-ECO-001 | Confrontare richiesta singola e ricorrente: la tolleranza specifica non si applica automaticamente alla singola. | HCM-02:INT-06; HCM-03:SC-03-09 | TBD-06, TBD-07 |
| REQ-ECO-002 / CA-ECO-002-01 | TV-ECO-002 | A uguale copertura, soluzione più continua entro tolleranza è favorita; fuori tolleranza non è privilegiata per sola continuità. | HCM-02:INT-06; HCM-03:SC-03-09 | TBD-06, TBD-07 |
| REQ-ECO-003 / CA-ECO-003-01 | TV-ECO-003 | Con due piani equivalenti e ricorrenti, favorire stesso operatore anche a orario differente se ammissibile. | HCM-02:INT-06; HCM-03:SC-03-09 | TBD-06, TBD-07 |
| REQ-TER-001 / CA-TER-001-01 | TV-TER-001 | Con una soluzione territoriale ammissibile e una in sede più economica, applicare prima il livello territoriale; caso non urgente segue ricerca ordinaria. | HCM-02:INT-03; HCM-03:SC-03-05 | TBD-08 |
| REQ-TER-002 / CA-TER-002-01 | TV-TER-002 | Scartare tutte le soluzioni territoriali fuori soglia; passare a sede; se nessuna alternativa fattibile, mostrare motivi senza falsa conferma. | HCM-02:INT-03; HCM-03:SC-03-05 | TBD-08 |
| REQ-OFF-001 / CA-OFF-001-01 | TV-OFF-001 | Con titolo scaduto offline, impedire ulteriori accessi non autorizzati; verificare protezione della coda pendente secondo regola tecnica. | HCM-02:INT-09; HCM-03:SC-03-14; HCM-03:SC-03-22; HCM-04:SV-18; HCM-04:SV-19; HCM-04:SV-31 | TBD-09, TBD-10 |
| REQ-OFF-002 / CA-OFF-002-01 | TV-OFF-002 | Revocare durante offline e riconnettere; applicare revoca e impedire nuovi accessi, dati server preservati. | HCM-02:INT-09; HCM-03:SC-03-22; HCM-04:SV-18; HCM-04:SV-19; HCM-04:SV-31 | TBD-09, TBD-10 |
| REQ-OFF-003 / CA-OFF-003-01 | TV-OFF-003 | Titolo scaduto non riattivato dal reconnect, titolo non scaduto ma revocato non accettato. | HCM-02:INT-09; HCM-03:SC-03-22; HCM-04:SV-18; HCM-04:SV-19; HCM-04:SV-31 | TBD-09, TBD-10 |
| REQ-HIS-001 / CA-HIS-001-01 | TV-HIS-001 | Tentare modifica diretta a storico: negata; rettifica consentita produce nuovo evento. | HCM-02:INT-10; HCM-03:SC-03-23; HCM-04:SV-22; HCM-04:SV-23; HCM-04:SV-24; HCM-04:SV-29 | TBD-11, TBD-12, TBD-13 |
| REQ-HIS-002 / CA-HIS-002-01 | TV-HIS-002 | Richiesta lecita e autorizzata applicata secondo politica validata, tentativo ordinario o record soggetto a blocco negati. | HCM-02:INT-10; HCM-03:SC-03-23; HCM-04:SV-22; HCM-04:SV-23; HCM-04:SV-24; HCM-04:SV-29 | TBD-11, TBD-12, TBD-13 |
| REQ-HIS-003 / CA-HIS-003-01 | TV-HIS-003 | Scadenza di dato non più necessario avvia trattamento previsto; legal hold impedisce cancellazione non consentita. | HCM-02:INT-10; HCM-03:SC-03-23; HCM-04:SV-22; HCM-04:SV-23; HCM-04:SV-24; HCM-04:SV-29 | TBD-11, TBD-12, TBD-13 |

### 16.1 — Nuovi scenari specifici per le 80 lacune di collegamento

Ogni caso va eseguito con fixture deterministica e asserzioni su risultati e side effect; i CA della tabella precedente restano obbligatori. Per ogni prova che dipende da una regola ancora TBD, fissare una fixture provvisoria e mantenere il gate finale aperto. I casi ASS/SUP sono regressioni, non feature.

| Caso | REQ | Stimolo / precondizione | Esito atteso |
|---|---|---|---|
| GX-REQ-001 | REQ-REQ-001 | Creare due omonimi in aziende distinte; cercare ed esportare come amministrativo di A. | Solo A è visibile; nessun campo clinico obbligatorio nei contratti di creazione. |
| GX-REQ-004 | REQ-REQ-004 | Tentare terza priorità tramite API e poi inserire urgenza senza confermare la proposta. | Valore fuori catalogo rifiutato; visite confermate invariate. |
| GX-REQ-007 | REQ-REQ-007 | Cambiare pin e note di accesso del paziente; consultare dettaglio visita da operatore assegnato e non assegnato. | Dati secondo snapshot e scope; nessuna esposizione fuori assegnazione autorizzata. |
| GX-REQ-008 | REQ-REQ-008 | Un servizio ha risorse, il secondo è privo della qualifica necessaria; confermare il primo. | Richiesta unica, esiti distinti; il secondo resta pendente. |
| GX-LIF-001 | REQ-LIF-001 | Provare transizioni incoerenti (completare proposta non confermata, confermare una richiesta non fattibile). | Comandi invalidi bloccati, stato e storico coerenti secondo matrice definitiva. |
| GX-LIF-004 | REQ-LIF-004 | Rendere disponibile una risorsa durante retry pianificato e ripetere lo stesso evento. | Un solo riesame utile per versione; urgente prioritario, nessuna conferma automatica. |
| GX-LIF-005 | REQ-LIF-005 | Avanzare clock prima, al confine e dopo scadenza operativa. | Segnalazione in base alla regola approvata; nessun appuntamento creato senza conferma. |
| GX-LIF-006 | REQ-LIF-006 | Aprire un alert e poi risolvere la causa; ritrasmettere il medesimo evento. | Lettura non equivale a risoluzione; dedup e aggiornamento contestuale. |
| GX-STA-001 | REQ-STA-001 | Due qualifiche del medesimo operatore richieste nello stesso intervallo come due professionisti distinti. | Il professionista non è duplicato per soddisfare due posti simultanei. |
| GX-STA-003 | REQ-STA-003 | Importare file valido, poi modificarne intervallo manualmente e rileggere piano. | Intervallo aggiornato e storico; nessuna integrazione esterna necessaria. |
| GX-STA-004 | REQ-STA-004 | Assenza a metà giornata con visita iniziata e due future. | Stato reale preservato, conflitti segnalati; alternative solo se ammissibili e approvate. |
| GX-STA-005 | REQ-STA-005 | Turni adiacenti e pausa manuale; provare prestazione che termina nella pausa o richiede ritorno oltre turno. | Nessuna proposta che viola intervallo disponibile; pausa non spostata autonomamente. |
| GX-STA-007 | REQ-STA-007 | Operatore qualificato, altro idoneo in sede diversa; testare candidati senza preferenza guida. | Nessuna preferenza individuale aggiunta; abilitazione e sede rispettate. |
| GX-STA-009 | REQ-STA-009 | Permutare ordine degli operatori con costi diversi, stesso profilo qualifiche. | La selezione segue costo e fattibilità, non l'ordine o preferenze personali. |
| GX-STA-010 | REQ-STA-010 | Aprire proposta di sostituzione, poi occupare la risorsa in altra conferma. | Conferma obsoleta respinta; piano precedente non alterato. |
| GX-STA-011 | REQ-STA-011 | Inviare comando diretto bypassando UI con sostituto non qualificato. | Il backend nega e il DB non registra assegnazione. |
| GX-STA-012 | REQ-STA-012 | Ritrasmettere offline una segnalazione fine turno anticipata. | Un evento operativo e alert; proposte senza sostituzione automatica. |
| GX-VEH-002 | REQ-VEH-002 | Indisponibilità veicolo confinante con un intervallo libero; ripetere con sovrapposizione. | Confini secondo regola intervalli; sovrapposizione esclusa. |
| GX-VEH-005 | REQ-VEH-005 | Guasto fuori sede; veicolo ancora immobilizzato e altro in sede. | Nessun riuso del mezzo guasto; recupero considerato senza teleport o scambio fuori sede. |
| GX-VEH-006 | REQ-VEH-006 | Due visite richiedono attrezzatura; operatore segnala indisponibile nel checklist. | Alert pertinente e controllo fattibilità; nessun inventario decrementato. |
| GX-VEH-007 | REQ-VEH-007 | Rientro registrato con ritardo rispetto alla previsione; successivo mezzo prenotato. | Conflitto corrente segnalato; riuso solo dopo rientro e preparazione se prevista. |
| GX-VEH-009 | REQ-VEH-009 | ETA di rientro oltre soglia ma senza impegno successivo; poi aggiornamento rientro. | Alert secondo soglia e aggiornamento; nessuna cancellazione automatica. |
| GX-OPS-004 | REQ-OPS-004 | Ripetere evento fine visita su due canali e confrontare storico. | Una sola transizione effettiva; non esiste flusso concorrente autonomo. |
| GX-OPS-012 | REQ-OPS-012 | Inviare correzione pin offline, respingerla e ripetere con approvazione. | Solo approvazione modifica l'anagrafica futura; storico della visita preservato. |
| GX-OPS-013 | REQ-OPS-013 | Simulare navigatore esterno non disponibile e poi deviazione simulata. | HomeCare resta operativo per agenda e alert; nessun proprio motore deviazioni. |
| GX-CHT-001 | REQ-CHT-001 | Aprire chat, inviare testo e tentare ricerca di azioni di chiamata in UI/API. | Testo disponibile; nessuna telefonia gestita. |
| GX-CHT-002 | REQ-CHT-002 | Admin autorizzato al canale sede tenta apertura chat individuale non propria. | Visibilità secondo matrice HCM-04; nessuna estensione automatica da canale condiviso. |
| GX-CHT-004 | REQ-CHT-004 | Due richieste simultanee di presa in carico con barriera DB. | Un solo responsabile; stato e notifiche coerenti; nessuna modifica alla pianificazione. |
| GX-CHT-007 | REQ-CHT-007 | Archiviare un'urgenza risolta e filtrare conversazioni per periodo e operatore. | Dashboard mostra aperte/non lette; archivio restituisce storico pertinente. |
| GX-CHT-009 | REQ-CHT-009 | Avviare chat senza visita e confrontare schema dei messaggi dopo invio. | Nessuna associazione automatica od obbligatoria a visita. |
| GX-CHT-010 | REQ-CHT-010 | Tentare pubblicazione/risposta da operatore e leggere annuncio da sede estranea. | Comandi e accessi negati; lettura per destinatario autorizzato. |
| GX-CHT-011 | REQ-CHT-011 | Aprire lo stesso annuncio su due dispositivi, uno offline. | Conteggio individuale non duplicato; nessun obbligo di conferma manuale. |
| GX-CHT-012 | REQ-CHT-012 | Scadenza pianificata durante offline, poi sincronizzare; archivio manuale senza scadenza. | Stato di archiviazione coerente; non equivale a cancellazione. |
| GX-CHT-016 | REQ-CHT-016 | Consultare telefono nel dettaglio visita e verificare contratti/capacità app. | Nessuna azione VoIP, dialer integrato o registro chiamate. |
| GX-CHT-017 | REQ-CHT-017 | Disattivare account con conversazione esistente e sessione attiva. | Nessun nuovo accesso o invio diretto all'inattivo; storico autorizzato conservato. |
| GX-CHT-018 | REQ-CHT-018 | Inviare durante assenza temporanea, poi al primo turno successivo. | Messaggio conservato, nessun push fuori turno; consultabile secondo scope. |
| GX-HUB-001 | REQ-HUB-001 | Nascondere modulo calendario e generare alert critico; aprire da altra sessione. | Layout personale persistente e alert critico non occultato. |
| GX-HUB-002 | REQ-HUB-002 | Cambiare data e filtro in tabella, poi calendario; selezionare visita. | Due viste sincronizzate e selezione coerente. |
| GX-HUB-003 | REQ-HUB-003 | Modificare durata/orario e lasciare proposta aperta mentre cambia disponibilità. | Impatto mostrato; conferma stale respinta e nessuna mutazione silente. |
| GX-HUB-004 | REQ-HUB-004 | Generare conflitto, navigare da alert di contesto alla visita e risolvere. | Stesso evento risolto nelle viste; nessun centro crisi obbligatorio. |
| GX-HUB-005 | REQ-HUB-005 | Tentare azione manuale multipla; simulare invece un'assenza che coinvolge più visite. | Nessuna UI bulk manuale; proposta coordinata ammessa con conferma. |
| GX-HUB-006 | REQ-HUB-006 | Mancanza temporanea di veicolo, poi disponibilità ripristinata. | Pendente fino a risorse e approvazione, non visita confermata senza risorse. |
| GX-HUB-007 | REQ-HUB-007 | Modificare regola da occorrenza futura mentre una visita passata è completata. | La passata resta invariata; solo ambito autorizzato modificato. |
| GX-HUB-009 | REQ-HUB-009 | Forzare via API assegnazione sovrapposta o qualifica incompatibile. | Blocco hard anche da comando manuale; nessuna eccezione arbitraria. |
| GX-HUB-013 | REQ-HUB-013 | Generare export con colonne e filtri riusati dopo cambio sede. | Dati limitati allo scope, audit e configurazione coerenti; niente invio programmato. |
| GX-HUB-014 | REQ-HUB-014 | Ricercare cognome con maiuscole diverse e targa parziale presenti in due sedi. | Solo sede corrente; nessun risultato cross-tenant. |
| GX-HUB-015 | REQ-HUB-015 | Due admin salvano viste differenti e cambiano data; generare criticità. | Preferenze personali e date dinamiche, criticità non nascoste. |
| GX-HUB-018 | REQ-HUB-018 | Admin A termina disponibilità con bozza privata e urgente aperta. | Nessun trasferimento bozza; urgente trattato secondo regola di presa in carico, senza modulo consegne. |
| GX-HUB-020 | REQ-HUB-020 | Visita iniziata: cambiare nota/stima, poi tentare cambio prestazione e mezzo. | Solo campi autorizzati; tempi effettivi e accordo non riscritti. |
| GX-HUB-021 | REQ-HUB-021 | Rettifica fine valida e rettifica cronologicamente impossibile. | Prima tracciata con valori originali, seconda negata; KPI ricalcolato su valore corretto. |
| GX-HUB-024 | REQ-HUB-024 | Annullare serie futura e tentare riattivare la stessa regola conclusa. | Passate/iniziate preservate, nessuna sospensione/riattivazione impropria. |
| GX-HUB-025 | REQ-HUB-025 | Due prestazioni volutamente duplicate e retry con chiave idempotente. | Avviso non bloccante business; retry tecnico non produce seconda occorrenza. |
| GX-HUB-026 | REQ-HUB-026 | Ricerca slot con finestra paziente, senza calendario dedicato. | Flusso possibile previa verifica amministrativa, nessun calendario richiesto. |
| GX-HUB-027 | REQ-HUB-027 | Stessa festività con risorse presenti e assenti; confrontare giorno feriale equivalente. | Fattibilità dipende da disponibilità effettive, nessuna esclusione festiva implicita. |
| GX-HUB-029 | REQ-HUB-029 | Applicare retention lecita su paziente storico, controllare anagrafica operativa. | Nessun archivio attivo/inattivo imposto; retention non aggirata. |
| GX-HUB-030 | REQ-HUB-030 | Aggiornare domicilio dopo conferma; confrontare visite passate e future già confermate. | Snapshot non riscritti; eventuale cambio confermata passa da verifica assistita. |
| GX-HUB-032 | REQ-HUB-032 | Trasferire pendente tra sedi autorizzate, poi tentare cross-tenant e confermata. | Solo primo flusso ammesso; storico e presa in carico coerenti. |
| GX-HUB-033 | REQ-HUB-033 | Operatore tenta comando di creazione via API; admin crea dopo messaggio. | Operatore negato, admin autorizzato; chat non crea automaticamente richiesta. |
| GX-APP-001 | REQ-APP-001 | Aprire app in giornata senza visite e poi con visita successiva assegnata. | Stato vuoto chiaro e dock presente; prossima visita evidenziata quando esiste. |
| GX-APP-003 | REQ-APP-003 | Cache sincronizzata con visita futura e filtro status; togliere rete. | Agenda leggibile entro titolo valido, filtri coerenti, nessuna modifica appuntamento. |
| GX-APP-006 | REQ-APP-006 | Trasferimento temporaneo sede; tentare modifica qualifica da app. | Profilo aggiornato e sola lettura; nessuna statistica o veicolo assegnato nel profilo. |
| GX-APP-007 | REQ-APP-007 | Segnalazione offline, crash dopo persistenza, retry alla connessione. | Un alert hub; nessuna chiamata o ripianificazione automatica. |
| GX-APP-008 | REQ-APP-008 | Notifica urgente e ordinaria, deep link a oggetto non più autorizzato dopo trasferimento. | Urgente evidenziata; deep link non aggira scope; cache conforme. |
| GX-APP-009 | REQ-APP-009 | Due modifiche alla medesima visita, lettura dettaglio tra le due. | Indicatore si azzera alla lettura e ricompare con nuova versione. |
| GX-APP-011 | REQ-APP-011 | Riavvio con sessione valida e poi dopo revoca nota al dispositivo. | Accesso persistente valido, revocato negato; biometria facoltativa e no tracking continuo. |
| GX-APP-012 | REQ-APP-012 | Fine turno con visite completate; navigare home e profilo. | Nessun riepilogo statistico o ranking individuale; agenda e mappa restano accessibili secondo scope. |
| GX-OPT-002 | REQ-OPT-002 | Due soluzioni a pari copertura ma costo/continuità divergenti, caso generale non ricorrente. | Prevale ordinamento 4.1.3, non la gerarchia superata; nessuna feature autonoma. |
| GX-OPT-008 | REQ-OPT-008 | Primo slot fattibile prima del confine di griglia, arrotondato oltre prossimo impegno. | Slot eliminato se non più fattibile; effettivi non arrotondati. |
| GX-OPT-009 | REQ-OPT-009 | Due candidati a stesso orario con costo differente; rendere il più economico incompatibile. | Migliore tra fattibili; nessun candidato economico invalido. |
| GX-OPT-010 | REQ-OPT-010 | Generare sette slot con costi non monotoni rispetto al tempo. | Cinque migliori per costo, non cronologia; espansione e rivalidazione disponibili. |
| GX-REP-002 | REQ-REP-002 | Fixture con una visita per esito e una rettifica effettivi. | Conteggi disgiunti, tassi secondo HCM-11, nessuna valutazione clinica. |
| GX-REP-003 | REQ-REP-003 | Viaggio stimato, GPS mancante e pausa nota. | Nessuna distanza reale inventata, pausa esclusa da idle, nessuna chiamata provider aggiuntiva. |
| GX-REP-004 | REQ-REP-004 | Operatore multiqualifica e temporaneamente trasferito tra sedi. | Ore uniche nei totali aggregati; filtri e attribuzione conformi al dizionario. |
| GX-REP-005 | REQ-REP-005 | Due visite condividono un viaggio, una senza ricavo; variare tariffa in periodo successivo. | Costo km contato una volta, margine mancante non zero, parametri storici preservati. |
| GX-REP-007 | REQ-REP-007 | Salvare template, riusarlo con date diverse, avanzare clock oltre periodo. | Report manuale coerente, nessuna schedulazione o invio email. |
| GX-REP-008 | REQ-REP-008 | Controllare UI/API per obiettivi e classifiche, poi generare alert di conflitto. | Obiettivi/ranking assenti; alert operativo non soppresso. |
| GX-CFG-005 | REQ-CFG-005 | Due tenant con logo diverso, passare tra sessioni e cache client. | Logo corretto per tenant; palette e codice comuni, nessuna contaminazione cache. |
| GX-CFG-007 | REQ-CFG-007 | Rinominare e disattivare qualifica referenziata in visite storiche. | ID e snapshot preservati; nuove assegnazioni incompatibili escluse; dipendenze visibili. |
| GX-CFG-008 | REQ-CFG-008 | Mapping A e B salvati, file con errore e import valida successiva su periodo limitato. | Errore senza commit, prevalenza solo per ambito coperto, conflitti segnalati. |
| GX-ARC-020 | REQ-ARC-020 | Simulare gate milestone con test bloccante e feature approvata incompleta. | Release negata; tracciabilità DoD espone lacuna e dipendenze, non considera MVP sufficiente. |

## 17. Provenienza, verifica documentale e revisioni

| Fonte | SHA-256 della versione consultabile nella sessione |
|---|---|
| HCM-01_Visione_Obiettivi_Perimetro.md | `4929bd830176ec267781aff9e43afed0e6ab97e7e445d30ee1df48cde46a1ab5` |
| HCM-02_Specifiche_Requisiti_Funzionali_v1.0.0-draft.2.md | `9f9c18054d8e18d3a849249e15e0bae95867f0001bd52df1eb3b9a802f013995` |
| HCM-03_Regole_Operative_Vincoli_Aziendali.md | `e0160956204c06b11648b231a26392724d3aabc0dbcfd7811a9dc2af68ae1f5e` |
| HCM-04_Ruoli_Autorizzazioni_Sicurezza.md | `048321c9c4f11a96301ce4a9782ee5e44d063bb56cf703811beaa8550f730bb9` |
| HCM-05_Architettura_Tecnologica.md | `c8180641af2cd12cb117bcaa48de6ba9f02fec9b33f902cc6b4c68a05b081ce6` |
| HCM-06_Modello_Matematico_Algoritmi.md | `850b8c756477c3e3a85ddd0e467d530a4ceb9345508a5ce67fbfc7f68a3a61d9` |
| HCM-07_Modello_Dati_Database.md | `0f1447874ecffe963ba1bfa2192c9ea30af2a6c51355f827f9ff529f6e8f35fe` |
| HCM-08_API_Integrazioni.md | `c3ed9c75fb85d2c143d9355a654de836b5e1b48daae3be0f2b7288780c622e32` |
| HCM-09_Interfacce_Flussi_Utente.md | `89e1bc4e303d3713b31ddeeed3428dab577f325a0f59acd0769b51c99dfb9f23` |
| HCM-10_Infrastruttura_Deployment.md | `4181c040780638c5eb78eb85dc91bf780aa10d498022fb7f7d81dede3fc503d2` |
| HCM-11_Dizionario_Indicatori_Statistici.md | `d41a63a9360fdcbf34a48e172779433252758aa5a37b218ee7b3f154da012936` |
| HCM-12_Registro_Decisioni_Progettuali.md | `40553c8dbaf5a76308ed0d186b8f8562614a2bc85268dd502bc45e6d4d0cfb89` |
| HCM-13_Matrice_Tracciabilita_Requisiti.md | `e2a1b5a811aadb5e34b97bf6b6e92ef719929f86899d04123bcb921691ef5b20` |

La verifica automatica di questo documento controlla l'univocità e la corrispondenza delle 213 righe REQ e CA con HCM-02 e HCM-13, e la corrispondenza esatta dei nuovi GX alle 80 righe prima prive di scenario aggiuntivo. Gli hash identificano la fotografia di riferimento; non attestano una revisione semantica integrale di tutti i documenti. Le sezioni pertinenti di HCM-02, 04, 06, 10 e 13 sono state riaperte direttamente; gli altri documenti restano fonti richiamate mediante i loro riferimenti nella matrice. I 340 scenari catalogati in HCM-13 sono ereditati, non riscritti né validati uno per uno. I nuovi 80 scenari sono specifiche, non codice di test. Non è stato eseguito alcun test applicativo, pentest o benchmark; non sono stati scelti provider o acquistate risorse. Le frequenze, gli strumenti, le fixture, le convenzioni di test e le modalità di misura sono formalizzazioni D/candidate. La validazione legale e tecnica e la verifica integrale delle conversazioni originarie restano aperte.

| Revisione | Data | Contenuto |
|---|---|---|
| 1.0.0-draft | 2026-11-29 | Strategia multilivello, generatore sintetico, benchmark, sicurezza, resilienza e UAT; integrazione 213 CA e 80 nuovi scenari GX. |
| 1.0.0-draft.2 | 2026-12-01 | §18: ripartizione prove locale/CI/cloud e metodo di confronto; CA e scenari invariati. |

## 18. Distribuzione delle prove nell'ambiente Local-first ibrido

Applicazione di ADR-DEV-01; non modifica TST-001–029, i 213 CA, gli 80 GX o i gate di §14. I dati sintetici e le protezioni sono obbligatori in ogni ambiente; gli agenti non accedono alla produzione. Non confondere verifiche locali di sviluppo con l'evidenza indipendente di CI.

| Tipologia | Mac isolato (8 GB) | CI / remoto autorizzato |
|---|---|---|
| L01–03 statici/unit/property-based | Esecuzione rapida mirata, output breve e log completo conservato | Suite completa e required checks |
| L04–06 DB/API/integrazione | PostgreSQL e broker selettivi se sostenibili; mock per dipendenze non pertinenti | PostgreSQL reale, RLS positivo/negativo, pooling, race e broker reale; nessun mock sostitutivo delle garanzie |
| L07 web | Flussi piccoli, browser di test isolato | Playwright e regressione completa |
| L08 Android | Dispositivo fisico, rete di test, debug controllato; evitare emulatore simultaneo con servizi pesanti | Build/lint/unit test, APK debug quando autorizzato, prove native sul dispositivo; nessun EAS obbligatorio |
| L09 matematica | MICRO e prove rapide, validatore indipendente | BASE/DENSE/LONG e benchmark controllati; risorse stabili dedicate se necessarie |
| L10–11 carico/resilienza | Smoke, piccole fixture | Load/stress/spike/soak, restore e failure con risorse dichiarate; pre-produzione su configurazione rappresentativa |
| L12 sicurezza | Lint e controlli rapidi, plugin ammessi | Gate obbligatori, scansioni, test accessi e pentest indipendente prima del rilascio |
| L13 UAT | Supervisione e dispositivo fisico | Staging separato con dataset sintetici e evidenze autorizzate |

La CI è autoritativa per merge/rilascio, anche se il Mac o il cloud hanno già dato PASS. Da M02/M03 testare in CI la rimozione deliberata di una policy su branch sintetico, ruolo applicativo non proprietario/no BYPASSRLS, controlli consentiti e negati, pooling/worker/WS/storage; proteggere test, workflow e regole. Le prove H0 usano fixture prima dell'applicazione, non sostituiscono le prove successive. Per benchmark matematici registrare architettura CPU (ARM64/x86_64), OS, RAM, CPU/thread, limiti container, seed, versioni, commit, tempo monotono, pressione memoria/swap e concorrenza. Separare risultati tra hardware diversi, carico CI variabile e profili di produzione; non derivare SLA produttivi dal Mac. Se spazio o memoria insufficienti, trasferire la prova a CI/remoto ammesso, non saltarla. HCM-16 disciplina il benchmark AI A/B; un confronto locale/cloud è una campagna separata a profilo, modello, task e criteri controllati. Token, durata, costo e correttezza distinti. Nessun test eseguito in questa revisione.

**Fine HCM-14.**
