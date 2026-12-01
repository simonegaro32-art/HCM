# HCM-07 — Modello dati e database

**Progetto:** HomeCare Management 2.0  
**Versione:** 1.0.0-draft  
**Data:** 29 novembre 2026  
**Stato:** specifica logica preliminare; da validare mediante progettazione fisica, migrazioni e test  
**Destinatari:** progettazione backend, database, motore matematico, sicurezza, integrazioni, Claude Code  
**Dipendenze:** HCM-01, HCM-02 v1.0.0-draft.2, HCM-03, HCM-04, HCM-05, HCM-06.

## 1. Scopo, fonti e autorità

Il documento traduce le decisioni funzionali e operative in un modello relazionale PostgreSQL utilizzabile per la successiva progettazione tecnica. Stabilisce il significato delle entità, la proprietà dei dati, le cardinalità, le chiavi, le protezioni di integrità, la concorrenza, il ciclo di vita dei dati e i confini di persistenza. Non è uno script di migrazione né uno schema fisico eseguito. Non costituisce autorizzazione allo sviluppo o all'attivazione della geolocalizzazione.

Sono stati consultati i sei documenti precedenti disponibili nella conversazione, in particolare HCM-02 (requisiti con ID stabili), HCM-03 §8 (stati indipendenti), HCM-04 §§3–10 (autorizzazioni e protezione), HCM-05 §§5–6 (confini dei moduli e integrità) e HCM-06 §§3–6 (input, giri, posti e occupazioni). I riferimenti ai requisiti utilizzano gli identificativi della versione draft.2, non della prima bozza incompleta.

Le regole funzionali vigenti prevalgono su ogni scelta tecnica qui proposta. I nomi delle relazioni, la suddivisione in tabelle, i tipi logici, le chiavi e la strategia di lock sono scelte di formalizzazione ingegneristica (D); non sono nuove funzionalità aziendali. Gli aspetti marcati TBD sono condizioni da chiudere nella progettazione esecutiva. Il riepilogo storico delle decisioni non equivale alla trascrizione integrale di tutti i messaggi originali. Se emerge un conflitto con una fonte più autorevole, aggiornare HCM-07 senza alterare unilateralmente HCM-02/03.

## 2. Principi e convenzioni di persistenza

**DAT-001 — Fonte autoritativa.** PostgreSQL è la fonte ufficiale per anagrafiche, disponibilità, conferme, assegnazioni, esecuzione e autorizzazioni. RabbitMQ trasporta eventi, il filesystem/object storage contiene i file, la cache e l'app sono copie non autoritative. Non usare messaggi o cache come prova definitiva di disponibilità. Il solver non scrive nel piano.

**DAT-002 — Normalizzazione.** Modello in terza forma normale per le relazioni correnti; tabelle associative per N:M; aggregazioni calcolate. Snapshot immutabili circoscritti giustificati da necessità di ricostruzione dell'accordo, storia, costi e riproducibilità tecnica. Non duplicare automaticamente l'intera anagrafica in ogni visita. JSONB ammesso per configurazioni UI, diagnostica tipizzata e snapshot con schema/versione, non come sostituto di FK, ruoli, disponibilità, assegnazioni o campi di ricerca centrali. Nessun event sourcing integrale.

**DAT-003 — Identità.** UUID proposti per identificatori tecnici stabili, anche per deduplicazione offline; identificativi operativi (targa, codice operatore) distinti, unici nello scope appropriato. Non riutilizzare ID di cataloghi disattivati. Tabelle tenant-scoped: chiave primaria `id` più `UNIQUE (tenant_id,id)` o PK composita; ogni FK verso oggetto tenant-scoped include `tenant_id`. Quando la sede è parte del vincolo, aggiungere una chiave composta coerente con la sede o una verifica temporale esplicita. Un UUID non è un'autorizzazione.

**DAT-004 — Tempo.** Istanti reali in `timestamptz` (UTC a riposo, conversione secondo timezone della sede); data civile locale per giorno operativo/ricorrenza/checklist. Intervalli semiaperti `[inizio,fine)` con inizio < fine, anche nei cambi ora legale e nei turni spezzati. Il fuso orario della sede è un dato tecnico da verificare (default Italia candidato, non fissare per tutte le aziende future). Durate di servizio, viaggio, buffer e attesa in secondi interi non negativi; griglia di 15 minuti per gli slot di prenotazione, non per eventi effettivi. Numerici `numeric` per costi e coefficienti; importi con valuta esplicita, niente float per valori monetari. Coordinate e accuratezza con validazione di range e provenienza.

**DAT-005 — Metadati comuni.** Nelle tabelle seguenti `T` indica `tenant_id NOT NULL`; `S` indica `site_id` con FK nello stesso tenant; `V` versione monotona di concorrenza; `A` timestamp creazione/aggiornamento e attore ove pertinente. Gli attributi elencati si aggiungono a `id`, T/S/V/A quando indicati. Tutti gli attributi sono obbligatori salvo indicazione `?` o condizione descritta. Le tabelle di associazione possono avere PK composta naturale. Per eventi append-only usare `recorded_at`, autore/identità tecnica, correlazione, senza `updated_at` arbitrario. La cancellazione fisica segue la politica di retention, non il semplice cambio di stato. Preferire FK RESTRICT per dati operativi storicizzati; cascade solo su figli tecnici privi di significato autonomo dopo verifica privacy.

**DAT-006 — Dati minimi.** Escludere cartella clinica, PAI, diagnosi, terapia, dati sanitari di dettaglio, inventario a quantità, paghe e fatturazione. Prestazione, domicilio e appuntamento possono comunque rivelare dati personali sensibili: proteggere anche metadati, log, allegati e indici di ricerca. Non introdurre GPS continuo dello smartphone. Le informazioni per il solver sono identificativi e vincoli logistici, non nome e telefono del paziente.

## 3. Mappa dei domini e proprietà dei dati

| Dominio proprietario (HCM-05 §5) | Aggregati e scritture | Interazioni |
|---|---|---|
| Identity & Access | account, scope, eccezioni, deleghe, sessioni, credenziali | audit e revoche; nessuna assegnazione visite |
| Organization & Config | tenant, sede, cataloghi, parametri e onboarding | risorse, richieste, configurazione efficace |
| Patient & Requests | pazienti, domicili, richieste, righe e ricorrenze | pianificazione tramite comandi |
| Workforce | operatori, qualifiche, trasferimenti, turni, Excel, assenze | impatti di fattibilità |
| Fleet & Equipment | veicoli, disponibilità, dotazioni, checklist | eventi e pianificazione |
| Scheduling | visite, accordi, versioni, giri, impegni, proposte e conferme | chiama validatore, unico proprietario del piano |
| Optimization | snapshot, job di calcolo e alternative | produce risultati, non conferma |
| Field Operations | eventi di visita, rettifiche, segnalazioni e correzioni domicilio | transizioni autorizzate con Scheduling |
| Logistics | stime tratta, ETA, posizione veicolo e metriche lecite | provider adapter, planner |
| Messaging & Announcements | conversazioni, messaggi, presa in carico, annunci | allegati e notifiche |
| Notification & Sync | consegna, push, replay, idempotenza e autorizzazione offline | propaga eventi senza modificare direttamente il piano |
| Attachments & Search | metadati oggetti, quarantena, OCR e indice autorizzato | object storage, chat, report |
| Reporting & Exports | configurazioni report, parametri economici, output temporanei | query autorizzate e snapshot |
| Audit & Privacy | storico protetto, audit sicurezza, azioni privacy e retention | procedure autorizzate e backup |
| Jobs & Integration | job, outbox, deduplica provider e monitoraggio | servizi applicativi e broker |

I confini sono logici, non impongono quindici database o servizi distribuiti. Le transazioni locali possono coinvolgere più domini tramite orchestratore; ogni scrittura mantiene la responsabilità del dominio. HCM-08 dettaglierà i contratti REST/evento.

## 4. Organizzazione, cataloghi e configurazione

**DAT-007 — Organizzazione e configurazione gerarchica.** Una azienda possiede N sedi; le risorse e i cataloghi appartengono a un solo tenant. Una risorsa temporaneamente trasferita rimane nel medesimo tenant. La sede è obbligatoria nell'intake e nei comandi operativi. I parametri applicabili si risolvono a livello azienda e override per sede, con revisione auditabile; non alterano retroattivamente l'accordo.

| Entità logica | Scope | Attributi e chiavi specifici | Vincoli e relazioni |
|---|---|---|---|
| `tenant` | piattaforma | code, name, status, logo_object_id?, V,A | code univoco; attivo/disattivo, non eliminazione automatica; accesso tecnico limitato |
| `site` | T,V,A | code, name, address, coordinates?, timezone | unique T+code; 1:N dal tenant; punto di partenza/rientro |
| `qualification` | T,V,A | code, label, active | unique T+code; ID stabile anche dopo rinomina |
| `equipment_type` | T,V,A | code, label, active | nessuna quantità di magazzino |
| `service_catalog` | T,V,A | code, name, active, current_revision_id? | unique T+code; riferimento revisione dello stesso catalogo |
| `service_revision` | T,A | service_id, revision_no, duration_s, effective_at | unique T+service+revision; durata positiva; versione immutabile |
| `service_role_requirement` | T | service_revision_id, qualification_id, count | count > 0; nessun ruolo gerarchico implicito |
| `service_equipment_requirement` | T | service_revision_id, equipment_type_id, role_requirement_id? | requisito comune o per ruolo; FK ruolo appartenente alla stessa revisione |
| `parameter_definition` | tecnica | key, datatype, unit?, validation_spec, configurable_scope, version | allowlist codificata; vincoli di sicurezza e hard constraint non disattivabili |
| `parameter_revision` | T,A | parameter_key, site_id?, typed_value, effective_at, revision_no, reset_to_inherited | distinguere default aziendale e override; non due revisioni attive per stessa chiave/scope/istante |
| `onboarding_progress` | T,V,A | step_key, state, completed_at?, validation_summary? | progressi salvati; prontezza ricalcolata dalle entità ufficiali |
| `import_mapping` | T,V,A | name, format_kind, mapping_spec, schema_version | mapping Excel riusabile; più formati per azienda, senza parser universale AI |

La relazione parametro-revisione rende ricostruibili i valori effettivi usati da un job; `site_id NULL` rappresenta il default solo nelle tabelle che ammettono esplicitamente scope aziendale. Vincoli univoci per default e override distinti (indici parziali o `NULLS NOT DISTINCT` dopo verifica versione PostgreSQL). Non usare NULL come wildcard di sicurezza. Parametri economici storici separati (§13). Il marchio è limitato a logo e nome; nessun flag per vendere moduli separati. Riferimenti: REQ-CFG-001, REQ-CFG-002, REQ-CFG-003, REQ-CFG-004, REQ-CFG-005, REQ-CFG-006, REQ-CFG-007, REQ-CFG-008, REQ-CFG-009, REQ-CFG-010, REQ-REQ-002.

## 5. Identità e autorizzazioni

**DAT-008 — Contesto di accesso indipendente dal ruolo.** I tre ruoli aziendali sono Direzione/Admin, Amministrativo, Operatore; gestore piattaforma separato dal tenant e privo di accesso operativo implicito. Il ruolo non sostituisce gli scope di sede, le deleghe individuali e le autorizzazioni per singola risorsa. Statistiche e audit di sicurezza non delegabili. Nessuna tabella di ruoli personalizzati. Il server determina lo scope da dati verificati, non dall'input client.

| Entità | Scope | Attributi principali | Relazioni e invarianti |
|---|---|---|---|
| `account` | T,V,A | username_normalized, verified_email?, email_verified_at?, role_code, status, operator_id? | username univoco nello scope di login; email verificata univoca secondo contratto di recupero; operatore associato al più a un account attivo, nello stesso tenant |
| `account_site_scope` | T | account_id, site_id, granted_at, granted_by, revoked_at? | autorizzazione sito; non duplicare scope attivo; una variazione non amplia implicitamente altre sedi |
| `permission_exception` | T,A | account_id, permission_key, scope_site_id?, effect, effective_from, revoked_at? | solo eccezioni ammesse per ruolo, Direzione; nessun potere non delegabile |
| `delegation` | T,A | account_id, kind, site_id?, granted_by, granted_at, revoked_at? | tipi GDPR/configurazione ammessi; non auto-concessione; scope non più ampio del mandato |
| `credential` | T | account_id, password_hash, algorithm_params, must_change, changed_at | una credenziale corrente; mai password in chiaro; accesso limitato al servizio identità |
| `totp_credential` | T | account_id, encrypted_secret, enabled_at?, last_accepted_counter? | opzionale, segreto cifrato, protezione replay; non biometria |
| `recovery_challenge` | T | account_id, token_digest, expires_at, consumed_at?, purpose | monouso, limitato, invalidazione precedente secondo policy; mai token in chiaro |
| `device` | T,A | account_id, app_instance_id, platform, last_seen_at?, revoked_at?, wipe_requested_at?, wipe_ack_at? | installazione, non fingerprint invasivo; wipe solo HomeCare alla connessione |
| `session` | T,V,A | account_id, device_id?, refresh_digest, issued_at, expires_at, last_activity_at?, revoked_at?, scope_revision | sessioni multiple; scadenza assoluta, rotazione/revoca; attività non equivale a turno |
| `offline_grant` | T | account_id, device_id, scope_site_id, issued_at, expires_at, revocation_version, revoked_at? | autorizzazione offline limitata, distinta dalla sessione online; niente rinnovo arbitrario locale |
| `platform_identity` | piattaforma | principal_id, status, role, credential_ref | dominio separato, non FK verso dati paziente; audit tecnico dedicato |

Lo scope dell'identificativo di login deve essere reso non ambiguo da HCM-08: in presenza di username identici in tenant diversi, l'autenticazione richiede anche identificativo aziendale o un identificativo globale garantito. Non assumere login unificato tra aziende. Dati di autenticazione non replicati nelle proiezioni operative. Credenziali, segreti e token digest non compaiono negli eventi o nelle esportazioni. Non dedurre disponibilità dell'amministrativo dalla durata della sessione: presenza applicativa e manuale non disponibile sono dati separati (§12).

La disattivazione tenant/account e la revoca incrementano revisioni di autorizzazione e invalidano sessioni, richieste e job pertinenti; non cancellano i fatti operativi. Gli effetti globali su account multisede restano subordinati all'autorità sull'intero account (HCM-04 §3.6); mapping delle eccezioni e visibilità chat individuali TBD, default restrittivo. Riferimenti: REQ-SEC-001, REQ-SEC-002, REQ-SEC-003, REQ-SEC-004, REQ-SEC-005, REQ-SEC-006, REQ-SEC-007, REQ-SEC-011, REQ-OFF-001, REQ-OFF-002, REQ-OFF-003, REQ-ARC-005.

## 6. Pazienti, richieste, prestazioni e ricorrenze

**DAT-009 — Separare anagrafica, richiesta, occorrenza e visita.** Un paziente ha una scheda minima per tenant; non introdurre fusione automatica di persone sulla base di nomi/telefono. La visibilità del paziente dipende dal legame autorizzato con le sedi pertinenti, non dall'intero tenant automaticamente. Una richiesta ha una sede operativa e N righe di prestazione. Ogni riga genera N occorrenze da pianificare (una sola se non ricorrente). Ogni occorrenza è unità indivisibile, con tutti i posti necessari; può avere una visita confermata corrente e visite storiche, per esempio recupero approvato. Le occorrenze residue senza turni rimangono in attesa, non sono visite confermate senza risorse.

| Entità | Scope | Attributi | Invarianti |
|---|---|---|---|
| `patient` | T,V,A | first_name, last_name, phone | anagrafica minima; niente dati clinici né stato attivo/inattivo commerciale |
| `patient_site_access` | T,S,A | patient_id, access_basis | relazione derivata o gestita dal servizio autorizzato; non autorizzazione indipendente da HCM-04; definizione esatta TBD |
| `patient_address` | T,V,A | patient_id, street, civic, city, postal_code?, coordinates?, geocode_quality?, contact_name?, contact_phone?, floor?, lift?, parking?, intercom?, access_notes?, effective_from, superseded_at? | nessuna modifica retroattiva del domicilio storico; accesso ristretto; coordinate e indirizzo coerenti |
| `service_request` | T,S,V,A | patient_id, priority, intake_at, deadline?, state, transfer_revision | ordinaria/urgente; sede manuale; stato aggregato da occorrenze e processo di ricerca |
| `request_line` | T | request_id, service_revision_id, authorized_duration_s, window_spec, recurrence_revision_id? | durata positiva unica per visita; finestra strutturata locale, validata; non modificare catalogo per override |
| `recurrence_rule` | T,V,A | request_line_id, current_revision_id? | 0:1 per riga; nessuna sospensione/riattivazione come modulo |
| `recurrence_revision` | T,A | rule_id, revision_no, frequency_spec, start_date, end_date?, occurrence_count?, effective_from, terminated_at? | regola con conteggio/orizzonte esplicito; validazione frequenza e fine; storia immutabile |
| `occurrence` | T,S,V,A | request_line_id, recurrence_revision_id?, occurrence_key, intended_date, window_start, window_end, planning_state, deadline? | unique T+request_line+occurrence_key stabile; una sola occorrenza per chiave semantica; una data non è automaticamente confermata |
| `occurrence_role_slot` | T | occurrence_id, slot_no, qualification_id, origin | unique T+occurrence+slot_no; posti addizionali autorizzati senza duplicare catalogo |
| `occurrence_equipment_requirement` | T | occurrence_id, equipment_type_id, role_slot_id?, origin | requisiti comuni o associati al posto; extra per visita; non inventario |
| `request_transfer` | T,A | request_id, from_site_id, to_site_id, author, transferred_at, reason? | stesso tenant, sedi distinte; solo non confermate/porzioni trasferibili secondo regola HCM-03; richiesta ricevente da prendere in carico |
| `address_correction_proposal` | T,S,V,A | patient_address_id, proposed_address?, proposed_coordinates?, note?, operator_id, state, resolved_by?, resolved_at? | modifica permanente solo dopo approvazione; geocoding e proposta non riscrivono la visita passata |

La relazione paziente-sede non abilita automaticamente tutte le schede del tenant; alla chiusura/trasferimento delle richieste la visibilità va rivalidata, anche offline e nella ricerca. Una revisione di ricorrenza agisce sulle occorrenze future interessate; mantenere chiavi stabili per evitare duplicati in generazioni concorrenti. Nessuna cancellazione in cascata di visite già eseguite. L'avviso di duplicato stesso paziente/prestazione/giorno è un controllo non bloccante; l'idempotenza tecnica del comando è invece bloccante. Non trasformare il duplicato funzionale in UNIQUE. Riferimenti: REQ-REQ-001, REQ-REQ-003, REQ-REQ-004, REQ-REQ-006, REQ-REQ-007, REQ-REQ-008, REQ-LIF-001, REQ-LIF-002, REQ-LIF-005, REQ-HUB-007, REQ-HUB-024, REQ-HUB-025, REQ-HUB-026, REQ-HUB-029, REQ-HUB-030, REQ-HUB-032, REQ-OPS-012, REQ-OPT-012.

## 7. Operatori, qualifiche, turni e importazioni

**DAT-010 — Disponibilità reale indipendente dalle prenotazioni.** Il personale ha qualifiche multiple e una sede principale. Le assegnazioni temporanee sono intervalli esclusivi all'interno del tenant, non risorse contemporanee di più sedi. I turni importati sono versionati, così il nuovo Excel può prevalere anche se rende infattibili impegni confermati. Registrare assenze, fine anticipata e sforamenti come fatti o anomalie, non cancellare implicitamente le visite.

| Entità | Scope | Attributi | Invarianti |
|---|---|---|---|
| `operator` | T,V,A | code, first_name, last_name, main_site_id, status, driving_eligible | unique T+code; tutti abilitati secondo scelta operativa, nessun modulo patenti/scadenze |
| `operator_qualification` | T | operator_id, qualification_id, valid_from, valid_to? | N:M, no doppia associazione attiva; disattivazione non altera gli storici |
| `operator_site_assignment` | T,S,V,A | operator_id, interval, kind, approved_by | non sovrapposizioni di trasferimenti; sede principale fallback; risoluzione temporale unica |
| `shift_import_batch` | T,S,V,A | mapping_id?, source_object_id?, coverage_start, coverage_end, status, content_digest, confirmed_by?, confirmed_at? | idempotenza tecnica; scope e periodo espliciti; ultimo import confermato prevale |
| `shift_import_row` | T | batch_id, row_key, parsed_fields, validation_status, error_codes? | staging transitorio minimizzato; unique T+batch+row; retention distinta dall'orario ufficiale |
| `shift_revision` | T,S,A | operator_id, service_date, revision_no, source_kind, import_batch_id?, supersedes_id?, activated_at | una revisione corrente per operatore/giorno e scope effettivo; no cancellazione revisione usata da impegno |
| `shift_segment` | T | shift_revision_id, interval, kind | segmenti lavoro o pausa; normalizzati e non sovrapposti nella stessa revisione |
| `operator_unavailability` | T,S,V,A | operator_id, interval, reason_code, source, reported_at, resolved_at? | fatto di indisponibilità; può sovrapporsi a impegni confermati, non a vincolo di esclusione degli impegni |
| `operator_operational_event` | T,S,A | operator_id, type, occurred_at, reported_at, related_visit_id?, structured_reason?, note? | fine anticipata, imprevisto, ecc.; nessun dato clinico; idempotenza evento |

L'intervallo lavorabile è la sottrazione di pause, assenze e vincoli effettivi dal turno della sede corretta. Non confondere indisponibilità reale con impegno di pianificazione. Le pause interne registrate ai fini dei turni non generano una disponibilità del veicolo sul territorio; i push possono essere consentiti durante la pausa interna ma non nelle lacune tra turni spezzati. L'import confermato è una transazione per lo scope/periodo definito, invalida le revisioni precedenti di quel perimetro (anche correzioni manuali) e attiva controllo piano; il formato di copertura parziale e il trattamento dei giorni assenti sono da formalizzare prima di importare dati veri. Nessuna doppia contabilizzazione di un operatore multiquali. Riferimenti: REQ-STA-001, REQ-STA-002, REQ-STA-003, REQ-STA-004, REQ-STA-005, REQ-STA-006, REQ-STA-007, REQ-STA-011, REQ-STA-012, REQ-STA-013, REQ-STA-014, REQ-STA-015, REQ-STA-016, REQ-CFG-008.

## 8. Veicoli, dotazioni e checklist

| Entità | Scope | Attributi | Invarianti |
|---|---|---|---|
| `vehicle` | T,S,V,A | code, plate_normalized, status | unique T+code, T+plate; sede non intercambiabile; nessun modulo polizze/scadenze assicurative |
| `vehicle_unavailability` | T,S,V,A | vehicle_id, interval, reason_code, source, resolved_at? | manutenzione, guasto, prep; fatto reale distinto dall'impegno; accettare conflitto e alert |
| `vehicle_operational_event` | T,S,A | vehicle_id, type, occurred_at, recorded_at, reason? | rientro, guasto, cambio autorizzato; non inferire rientro fisico da ETA |
| `operator_equipment` | T,V,A | operator_id, equipment_type_id, active, origin | associazione tipo di dotazione a operatore; nessun numero seriale/stock richiesto |
| `daily_checklist` | T,S,V,A | operator_id, service_date | unique T+operator+sede+giorno; checklist unificata; trasferimento nello stesso giorno gestito con nuovo scope |
| `daily_checklist_item` | T | checklist_id, equipment_type_id, current_status, last_checked_at? | unique T+checklist+equipment; non duplicare standard ed extra; stato non controllato/disponibile/non disponibile |
| `checklist_item_origin` | T | checklist_item_id, origin_kind, occurrence_id?, manual_reference? | distingue standard, extra derivato da visite e aggiunta amministrativa; non duplica la spunta |
| `checklist_event` | T,A | checklist_item_id, actor, previous_status?, new_status, occurred_at, client_event_id? | sincronizzazione idempotente; rettifica tracciata, non modifica retroattiva del fatto |

**DAT-011 — Checklist e vincoli.** Gli extra derivano dalle visite correnti e da integrazioni autorizzate, preservando spunte esistenti; una rimozione della causa non distrugge lo storico. Lo stato negativo genera alert e nuova valutazione, mai annullamento automatico. Il modello non gestisce acquisti, magazzino, quantità né associazione esclusiva attrezzatura-veicolo. Il veicolo può essere riutilizzato al rientro fisico se non ci sono indisponibilità/preparazioni; la pianificazione futura può usare stima di rientro, ma l'eseguibilità verifica situazione reale. Riferimenti: REQ-VEH-001, REQ-VEH-002, REQ-VEH-003, REQ-VEH-004, REQ-VEH-005, REQ-VEH-006, REQ-VEH-007, REQ-VEH-008, REQ-VEH-009, REQ-APP-005, REQ-REQ-005.

## 9. Pianificazione, accordi, giri e allocazioni

**DAT-012 — Piano nominale e realtà distinti.** La visita confermata rappresenta l'accordo operativo; ETA, fattibilità, eseguibilità e consegna sono dimensioni separate. La nuova versione non cancella la precedente; l'impegno corrente è una proiezione transazionale delle allocazioni impegnate, non una raccolta di tutte le versioni storiche. Una riassegnazione critica offline non rende eseguibile il nuovo incarico prima dell'avvenuta comunicazione verificata dall'amministrativo (CON-02). Una proposta non costituisce prenotazione.

| Entità | Scope | Attributi | Vincoli / cardinalità |
|---|---|---|---|
| `visit` | T,S,V,A | occurrence_id, lifecycle_state, confirmed_at, current_agreement_id, current_plan_revision_id?, current_execution_revision_id? | occorrenza 1:N storico; al più una visita corrente impegnante per occorrenza; non confermata senza risorse |
| `visit_agreement_revision` | T,S,A | visit_id, revision_no, agreed_start, duration_s, confirmed_by, confirmed_at, patient_verified_at, address_snapshot_id, service_revision_id, reason? | accordo storico immutabile; modifica orario/domicilio richiede condizioni approvate; ETA non riscrive l'accordo |
| `visit_address_snapshot` | T | source_address_id?, address_fields, coordinates?, geocode_quality?, captured_at | copia minima necessaria per accordo, audit e storia; soggetta a retention e rettifica lecita |
| `plan_revision` | T,S,A | revision_no, based_on_revision?, approved_by, approved_at, cause, parameter_snapshot_id?, source_proposal_id? | revisione di una modifica atomicamente confermata; non copia globale dell'intero tenant |
| `visit_plan_revision` | T,S,A | visit_id, plan_revision_id, agreement_revision_id, feasibility_at_commit, state, supersedes_id? | storico delle assegnazioni/versioni; current pointer in `visit` aggiornato atomico |
| `visit_role_assignment` | T,S | visit_plan_revision_id, occurrence_role_slot_id, operator_id, route_block_id | ogni posto una volta, un operatore non copre due posti della stessa visita; sincronizzazione |
| `route_block` | T,S,A | plan_revision_id, vehicle_id, planned_departure, planned_return, start_anchor_kind, end_anchor_kind, previous_block_id? | blocco veicolo con equipaggio fisso per il blocco; rientro necessario per ricomposizione; prefisso reale gestito senza fingere partenza da sede |
| `route_block_member` | T,S | route_block_id, operator_id, shift_revision_id, member_role | unique T+block+operator; qualifica distinta dal ruolo nel mezzo; almeno guida abilitata se necessario |
| `route_stop` | T,S | route_block_id, stop_order, kind, visit_plan_revision_id?, location_ref?, planned_arrival, planned_start?, planned_departure | unique T+block+stop_order; sede, visita, attesa o ancora; visite multi-mezzo sincronizzate |
| `route_leg` | T,S | route_block_id, from_stop_id, to_stop_id, travel_estimate_id?, planned_interval, planned_distance_m?, nominal_travel_s?, buffer_s | ordine e appartenenza coerenti, tratta non nulla richiede dato valido; nessuna falsa distanza effettiva |
| `operator_commitment` | T,S,V | operator_id, route_block_id, interval, kind, active, source_plan_revision_id | intervalli esclusivi correnti, includono viaggio/attesa/servizio/rientro; esclusione globale per operatore nel tenant |
| `vehicle_commitment` | T,S,V | vehicle_id, route_block_id, interval, kind, active, source_plan_revision_id | una occupazione per mezzo/segmento, non una per passeggero; esclusione tenant+veicolo |
| `operator_vehicle_binding` | T,S,V,A | operator_id, shift_revision_id, vehicle_id, interval, authorized_change_event_id?, active | stabilità mezzo nel turno; cambio solo necessario in sede e approvato; vincolo temporale oltre i singoli blocchi |
| `visit_feasibility_current` | T,S,V | visit_id, evaluated_plan_revision_id, evaluation_state, evaluated_at, reasons, source_event_id? | unique T+visit; stato tecnico fattibile/non fattibile/da verificare; non sovrascrivere conferma |
| `operational_conflict` | T,S,V,A | visit_id?, resource_kind, resource_id?, cause_code, source_event_id?, state, detected_at, resolved_at? | deduplica per causa e impatto; chiusura solo con risoluzione o verifica, non con lettura notifica |
| `assignment_handover` | T,S,V,A | visit_id, old_plan_revision_id, proposed_plan_revision_id, affected_operator_id, state, verified_by?, verified_at?, verification_note? | blocco eseguibilità per ogni destinatario critico offline; registrazione verifica distinta da delivery/read |
| `appointment_change_verification` | T,S,A | visit_id, proposed_agreement_id?, patient_contact_verified_by, verified_at, outcome | prova operativa minima di verifica col paziente; non registrazione telefonica, niente VoIP |
| `planning_scope_revision` | T,S,V | service_date, change_counter | contatore tecnico per invalidazione; unique T+site+data, copertura di tutti i giorni coinvolti |

Gli impegni esclusivi non duplicano la stessa occupazione in `route_block_member`, `route_stop` e `visit_role_assignment`: queste ultime descrivono semantica, i commitment sono la proiezione canonica di occupazione usata per integrità. Un blocco può produrre più segmenti disgiunti quando l'intervallo di risorsa lo consente; non liberare il veicolo in un'attesa o una pausa sul territorio. Un blocco multioperatore occupa il mezzo una volta. Una visita multidisciplinare può avere più blocchi veicolo con lo stesso istante e durata. Nessuna suddivisione della prestazione in sottointervalli. Il validatore verifica copertura di tutti i posti e tutte le tratte, sincronizzazione, rientro, qualifiche, dotazioni e stabilità del mezzo; gli intervalli da soli non verificano tali condizioni.

### 9.1 Eseguibilità durante la riassegnazione offline

La nuova versione può essere proposta o registrata come modifica approvata condizionata, ma non è consegnata come incarico eseguibile prima della verifica critica. La rappresentazione proposta distingue versione operativamente attiva e candidata condizionata, mantenendo le occupazioni precedenti fino a passaggio sicuro. La candidata condizionata non prenota automaticamente le nuove risorse: quando viene sbloccata, rivalidare e sostituire vecchie occupazioni e nuove nella stessa transazione. Se il vecchio operatore è effettivamente impossibilitato a proseguire, registrare il fatto e l'infattibilità, senza assumere che la mancata ricezione della modifica sia cessata. Se la nuova soluzione nel frattempo non è più fattibile, l'approvazione precedente non autorizza sovrapposizioni. La scelta della rappresentazione tecnica evita due versioni attive e non modifica il requisito CON-02; i dettagli di UX, durata della condizione e gestione dei casi irrisolvibili sono da validare in HCM-08/09. Nessuna telefonia integrata, la comunicazione può essere verificata fuori dal software.

### 9.2 Vincoli transazionali esprimibili in PostgreSQL

Esempio concettuale, non DDL di migrazione eseguito: per `operator_commitment` e `vehicle_commitment` usare `EXCLUDE USING gist` rispettivamente su `(tenant_id WITH =, operator_id WITH =, occupied_range WITH &&)` e `(tenant_id WITH =, vehicle_id WITH =, occupied_range WITH &&)` con predicato `WHERE (active)`. `occupied_range` è `tstzrange` semiaperto non vuoto; l'estensione candidata `btree_gist` va validata nel deployment. Non includere `site_id` nella chiave di esclusione: il trasferimento non deve permettere due impegni simultanei in sedi diverse. Non includere gli impegni storici, le proposte o le indisponibilità reali nel vincolo di esclusione.

In una conferma che sostituisce più blocchi, disattivare gli impegni superati e inserire i nuovi nella stessa transazione, senza rendere visibile lo stato intermedio; in caso di errore rollback ripristina gli originali. Un vincolo di unicità parziale impedisce più versioni operative attive della stessa visita; vincoli di riferimento composti garantiscono che l'operatore/slot/blocco appartengano all'aggregato corretto. La sede nel blocco è una proprietà temporalmente verificata; non assumere che `operator.main_site_id` sia la sede operativa del giorno.

Riferimenti: REQ-HUB-003, REQ-HUB-006, REQ-HUB-008, REQ-HUB-009, REQ-HUB-011, REQ-HUB-019, REQ-HUB-020, REQ-HUB-028, REQ-HUB-031, REQ-STA-016, REQ-VEH-003, REQ-VEH-004, REQ-ARC-017, REQ-SCH-001, REQ-SCH-002, REQ-SCH-003, REQ-COM-001, REQ-COM-002, REQ-VIS-001, REQ-VIS-002, REQ-VIS-003.

## 10. Proposte, ottimizzazione e logistica

**DAT-013 — Calcolo riproducibile e non autoritativo.** Uno snapshot di calcolo è immutabile e tenant-scoped: raccoglie revisioni, parametri efficaci e stime autorizzate, non i recapiti. Gli output sono candidati senza effetto sulle prenotazioni. Non conservare indefinitamente ogni combinazione esplorata dal solver. Le cinque proposte di slot ordinari, le alternative e gli scenari (fino a tre dove previsto) sono proiezioni di output, non nuovi stati dell'accordo.

| Entità | Scope | Attributi | Invarianti |
|---|---|---|---|
| `parameter_snapshot` | T,S | captured_at, schema_version, resolved_parameter_refs, normalized_values | riferimenti alle revisioni effettive; minimizzazione; non contiene segreti |
| `optimization_run` | T,S,V,A | job_id, run_kind, reference_at, input_snapshot_ref, input_digest, parameter_snapshot_id, algorithm_version, solver_version?, result_class?, started_at?, finished_at?, diagnostic_codes? | esito ottimo/ammissibile/infattibile provato/timeout con o senza soluzione/errore, come HCM-06; timeout non prova infattibilità |
| `optimization_input_revision` | T | run_id, resource_kind, resource_id, revision, effective_interval? | revisioni minime usate nel calcolo; gli ID polimorfici sono convalidati dal servizio, non autorizzano accessi |
| `planning_proposal` | T,S,V,A | run_id, rank, kind, candidate_start?, feasibility_result, metric_u, metric_n, metric_l?, metric_c?, expires_at?, state, digest | non è impegno; confronto economico e continuità specifica ricorrente; stato e motivo di obsolescenza |
| `proposal_change` | T | proposal_id, occurrence_id?, visit_id?, proposed_delta, schema_version, impact_summary | descrive aggiunte, riassegnazioni, stime e impatti, non scrive la visita; formato tipizzato, validato |
| `proposal_acceptance` | T,S,A | proposal_id, approver, verified_at, committed_plan_revision_id?, result | una conferma riuscita idempotente; rivalidazione transazionale; eventuale condizione offline distinta |
| `urgent_impact` | T,S | proposal_id, affected_visit_id, agreed_start, predicted_start, predicted_delay_s, threshold_result, assessment | ogni visita successiva interessata; condizione limiti ammissibili e verifica amministrativa/paziente ove pertinente |
| `travel_estimate` | T,S | origin_ref, destination_ref, departure_bucket_or_at, nominal_duration_s, distance_m, source, requested_at, valid_until?, quality, reuse_policy_version | direzionale; traffico predittivo; riuso solo consentito dal provider; nessun dato mancante equivalente a zero |
| `visit_eta` | T,S,V | visit_id, plan_revision_id, estimated_arrival?, estimated_start?, estimated_end?, calculated_at, source, quality | unique T+visit corrente; distinguere stima nominale e effettivo; flag obsolescenza |
| `vehicle_tracker_binding` | T,S,A | vehicle_id, provider_device_ref, valid_from, valid_to? | solo dopo prerequisiti giuridici; un tracker corrente per mezzo, nessun link continuo smartphone-operatore |
| `vehicle_position_current` | T,S,V | vehicle_id, observed_at, received_at, latitude, longitude, accuracy_m?, provider_ref, quality | unique T+vehicle; sovrascrittura monotona per osservazione valida; stale = ultima nota, non live; nessuno storico completo coordinate |
| `logistics_measure` | T,S,A | vehicle_id?, route_block_id?, visit_id?, period_start, period_end, measure_kind, value?, unit, basis, quality, methodology_version | aggregati leciti, previsti/effettivi/stimati separati; valore sconosciuto non zero; vietate traiettorie personali |

Non salvare il payload integrale di Google o Traccar senza necessità, autorizzazione e condizioni di riuso. Per le stime soggette a restrizioni, memorizzare solo contenuto e durata di conservazione consentiti; il riferimento storico può conservare metadati propri e informazioni lecite, senza rendere eterno un contenuto non riutilizzabile. Anche nella piattaforma GPS esterna applicare minimizzazione e retention, non soltanto in HomeCare. L'input snapshot non può reintrodurre una cronologia GPS cancellata. La chiave temporale e il criterio di freschezza delle stime sono ancora TBD; nessun fallback manuale o secondo provider in v1. Riferimenti: REQ-LIF-003, REQ-LIF-004, REQ-OPT-001, REQ-OPT-003, REQ-OPT-004, REQ-OPT-005, REQ-OPT-006, REQ-OPT-007, REQ-OPT-008, REQ-OPT-009, REQ-OPT-010, REQ-OPT-011, REQ-OPT-012, REQ-OPT-013, REQ-OPT-014, REQ-OPT-015, REQ-OPT-016, REQ-TER-001, REQ-TER-002, REQ-ECO-001, REQ-ECO-002, REQ-ECO-003, REQ-URG-001, REQ-URG-002, REQ-OPS-009, REQ-OPS-010, REQ-SEC-010.

## 11. Esecuzione della visita e storico operativo

**DAT-014 — Eventi reali con proiezione corrente.** L'orario effettivo proviene dalle azioni operative ammesse, non dalla posizione GPS o dal solver. Distinguere istante dichiarato/registrato, dispositivo o attore e versione di incarico. La prossimità suggerisce conferma arrivo e non vale come avvio visita. Nessuna azione manuale obbligatoria di partenza. Le rettifiche preservano il fatto originario e l'autorizzazione, non cambiano retroattivamente il piano. L'ordine cronologico effettivo è validato anche in presenza di sincronizzazione differita.

| Entità | Scope | Attributi | Invarianti |
|---|---|---|---|
| `visit_execution` | T,S,V | visit_id, execution_revision, arrived_at?, started_at?, ended_at?, outcome?, reason_code?, reason_note?, active | proiezione effettiva corrente; unique T+visit+revision; una revisione attiva; non inferire orari mancanti |
| `visit_execution_event` | T,S,A | visit_id, assignment_revision_id, actor_id, device_id?, event_type, occurred_at, received_at, client_event_id?, reason_code?, note?, source | arrivo, inizio, fine, non eseguita, interrotta; append-only ordinario; riferimenti alla versione realmente usata |
| `visit_execution_correction` | T,S,A | visit_id, previous_execution_revision, resulting_execution_revision, changed_fields, reason, authorized_by | rettifica motivata dei tempi effettivi; validazione ordine; non retro-pianificazione |
| `visit_reopen_event` | T,S,A | visit_id, invalidated_end_event_id, authorized_by, reason, checked_plan_revision_id | solo completamento erroneo, preservare inizio originario, verificare risorse, conteggiare una volta |
| `visit_internal_note` | T,S,V,A | visit_id, body | accesso solo amministrativo autorizzato; non spedire nell'app o nello snapshot solver |
| `visit_operator_instruction` | T,S,V,A | visit_id, body | visibile agli operatori assegnati; versione e sincronizzazione, niente clinica |
| `visit_note_revision` | T,S,A | visit_id, note_kind, previous_value?, new_value?, change_reason? | scope distinto; contenuti minimizzati e retention; storico operativo, non audit security generico |
| `operational_history_event` | T,S,A | aggregate_type, aggregate_id, event_type, before_after_minimal, reason?, correlation_id | storico per visita/sede; immutabile per utenti ordinari, cancellazione/anonimizzazione legittima separata |

### 11.1 Stati e transizioni

La rappresentazione tecnica proposta non sostituisce le regole HCM-03 §8. La richiesta ha un processo di ricerca e una copertura aggregata; una conferma parziale riguarda occorrenze intere, non singoli posti. Per la richiesta, le etichette funzionali bozza, da pianificare, in elaborazione, proposta disponibile e non pianificabile descrivono il processo; parzialmente pianificata/confermata/in corso/completata/annullata possono essere derivate da copertura ed esiti. La precedenza esatta nei casi misti rimane da formalizzare prima della codifica UI/API, non creare visite fittizie per mostrare lo stato aggregato.

| Visita: transizione o evento | Guardia e scritture minime |
|---|---|
| Nessuna visita corrente → confermata | Occorrenza esistente, dati validi, copertura integrale dei posti, risorse, verifica col paziente, approvazione; accordo, piano, impegni, storico e outbox atomici |
| Confermata → arrivo registrato | Operatore della versione eseguibile; arrivo esplicito, non cambia automaticamente lo stato in corso |
| Confermata → in corso | Autorizzazione, versione eseguibile, azione inizio; prerequisito arrivo/fallback secondo UI HCM-09, nessun istante inventato |
| In corso → completata | Evento fine, ordine temporale valido, aggiornamento proiezione, trigger controllo ETA, nessuna riprogrammazione silenziosa |
| Confermata → non eseguita | Motivo strutturato, visita non iniziata; eventuale proposta di recupero manualmente approvata; originale resta storico |
| In corso → interrotta | Motivo obbligatorio (nota se altro), fine effettiva, alert, nessuna ripresa automatica |
| Confermata → annullata | Autorizzazione, motivazione, conferma, rilascio degli impegni inutilizzati; nessuna proposta automatica di ottimizzazione per il solo annullamento |
| Completata → in corso | Riapertura amministrativa per errore, risorse rivalidate, fine invalidata nello storico, inizio conservato; una visita contata una volta |
| Qualsiasi stato pertinente + evento di conflitto | Cambia fattibilità e alert, non cancella la conferma |

Per una visita multiprofessionale, registrare eventi con autore e versione; il modo esatto in cui gli eventi individuali concorrono a uno stato unico di visita richiede la definizione del flusso HCM-09 (non completare automaticamente alla prima azione di un membro senza regola). Un evento offline incompatibile non si scarta o si applica silenziosamente: conservare in area di riconciliazione protetta quanto necessario, segnalare e far verificare l'esito legittimo. Riferimenti: REQ-APP-002, REQ-OPS-001, REQ-OPS-005, REQ-OPS-006, REQ-OPS-011, REQ-HUB-008, REQ-HUB-012, REQ-HUB-019, REQ-HUB-020, REQ-HUB-021, REQ-HUB-022, REQ-HUB-023, REQ-HIS-001, REQ-HIS-002, REQ-HIS-003.

## 12. Comunicazioni, allegati, notifiche e sincronizzazione

**DAT-015 — Chat per sede o individuale, senza collegamento visita.** I messaggi inviati sono immutabili ordinariamente, ma soggetti a conservazione e cancellazione lecita. Le urgenze chat non sono urgenze di pianificazione; non associare automaticamente un messaggio a una visita. L'accesso viene risolto dal tipo di canale, partecipanti, sede e permessi correnti. La riassegnazione della presa in carico preserva la storia.

| Entità | Scope | Attributi | Vincoli |
|---|---|---|---|
| `conversation` | T,S,V,A | kind, operator_id?, selected_admin_id?, state | canale amministrazione di sede o individuale; chiave funzionale da validare; nessun visit_id |
| `conversation_participant` | T | conversation_id, account_id, joined_at, left_at? | per individuale, partecipanti autorizzati; accesso di sede dinamico da policy, non copia permanente dei permessi |
| `chat_message` | T,S,A | conversation_id, author_id, body?, sent_at, client_message_id, urgent_flag | unique T+author+client_message_id; immutabile ordinario; almeno testo o allegato valido |
| `chat_message_attachment` | T | message_id, object_id | oggetto nello stesso tenant e scope, quarantena prima dell'accesso |
| `conversation_read_cursor` | T,V | conversation_id, account_id, last_seen_sequence, updated_at | dashboard non letti e archivio; non prova comprensione né obbligo di lettura |
| `chat_urgent_case` | T,S,V,A | message_id, state, assigned_admin_id?, claimed_at?, resolved_at? | un incaricato per volta; pending/in carico/risolta, nessuna escalation temporizzata |
| `chat_urgent_assignment_event` | T,S,A | urgent_case_id, old_admin_id?, new_admin_id?, reason, assigned_at | tracciamento, riassegnazione in assenza di presenza disponibile; se nessuno, aperta non assegnata |
| `admin_presence` | T,V | account_id, availability_state, heartbeat_at, manual_unavailable | presenza attiva distinta da login persistente; TTL e aggregazione multisessione TBD |
| `announcement` | T,S,V,A | author_id, title?, body, published_at?, expires_at?, archived_at? | canale di sola lettura per operatori, archiviazione non eliminazione |
| `announcement_attachment` | T | announcement_id, object_id | relazione con file autorizzato |
| `announcement_view` | T | announcement_id, account_id, first_opened_at | unique T+announcement+account; apertura ≠ lettura cosciente |
| `file_object` | T,S?,V,A | object_key, original_name, content_type, size_bytes, checksum, state, storage_class, expires_at?, created_by | object key univoco senza dati personali nel path; quarantena, scan e autorizzazione; S nullable solo per casi aziendali consentiti |
| `file_scan` | T | object_id, scanner_version, scanned_at, result, diagnostic_code? | separato da contenuto; scaricabile solo se stato sicuro e diritto corrente |
| `file_search_document` | T,S?,V | object_id, source_kind, extracted_text?, search_vector?, indexed_at, extraction_version | accesso condizionato all'oggetto sorgente; cancellazione insieme all'oggetto/indice e rispetto della retention |
| `notification` | T,S?,A | category, severity, source_kind, source_id, dedup_key, body_summary, state | alert applicativo distinto dal task; minimizzare testo, niente dettagli paziente in push |
| `notification_recipient` | T,V | notification_id, account_id, created_at, seen_at?, delivery_status | unique T+notification+account; accesso corrente e link profondo autorizzato |
| `push_registration` | T,V,A | device_id, encrypted_token, platform, valid_until?, revoked_at? | token protetto; push operatori solo dentro turno effettivo, pause interne incluse, lacune escluse |
| `push_delivery_attempt` | T,A | notification_recipient_id, device_id, attempted_at, outcome, provider_ref?, next_retry_at? | no duplicazione logica; successo provider non prova lettura |
| `sync_event` | T,S?,A | stream_sequence, aggregate_type, aggregate_id, aggregate_version, event_type, safe_payload, audience_policy | sequenza monotona nello stream tenant; recupero filtrato per accesso corrente; non esporre dati di altre sedi via cursore |
| `sync_checkpoint` | T,V | device_id, scope_site_id, last_processed_sequence, last_sync_at | cursor server con rivalidazione; invalidare se cambia scope/revoca |
| `assignment_delivery` | T,S,V | visit_plan_revision_id, account_id, device_id?, delivery_state, delivered_at?, detail_opened_at?, modified_indicator_version? | pubblicazione immediata online; pending offline; nessuna ricevuta di lettura obbligatoria; apertura dettaglio toglie indicatore versione corretta |
| `client_command_receipt` | T,A | account_id, device_id, client_event_id, payload_digest, outcome, response_ref?, received_at | unique T+account+client_event_id; stessa chiave e payload restituiscono stesso esito, payload diverso conflitto |
| `sync_conflict` | T,S,V,A | receipt_id, aggregate_type, aggregate_id, observed_version, current_version, reason, resolution_state, resolved_by? | nessuna sovrascrittura silenziosa; dato minimo per riconciliazione, accesso ristretto |

Per l'app Android, cache locale cifrata (SQLite/SQLCipher candidato e chiave protetta Android Keystore), tabelle/proiezioni minime di agenda, indirizzi e istruzioni assegnate, checklist, chat autorizzate, annunci, notifiche, autorizzazione offline e coda persistente dei comandi. Non replicare audit, note amministrative, password, listini economici o dati di altri operatori. Il client genera UUID stabili e conserva i pendenti fino ad ack duraturo; la coda eventi è ordinata per dipendenze semantiche, non soltanto timestamp del telefono. Al ritorno online verificare account/tenant/sede/scadenza e revoche prima di servire nuovi dati; gli eventi reali pregressi da dispositivo revocato non devono diventare un canale per aggirare l'accesso, né essere persi senza gestione: procedura di riconciliazione protetta e autorizzata TBD. Il wipe remoto richiede riconnessione e può perdere pendenti non trasferiti: dichiarare tale rischio, nessuna promessa di cancellazione offline istantanea.

Riferimenti: REQ-CHT-001, REQ-CHT-002, REQ-CHT-003, REQ-CHT-004, REQ-CHT-005, REQ-CHT-006, REQ-CHT-007, REQ-CHT-008, REQ-CHT-009, REQ-CHT-010, REQ-CHT-011, REQ-CHT-012, REQ-CHT-013, REQ-CHT-014, REQ-CHT-015, REQ-CHT-016, REQ-CHT-017, REQ-CHT-018, REQ-CHT-019, REQ-CHT-020, REQ-OPS-007, REQ-OPS-008, REQ-APP-008, REQ-APP-009, REQ-APP-010, REQ-APP-011, REQ-LIF-006, REQ-HUB-017, REQ-ARC-008, REQ-ARC-009, REQ-ARC-010.

## 13. Hub, statistiche e reporting

**DAT-016 — Proiezioni e configurazioni personali.** La UI usa query e viste autorizzate, non duplicati della visita per calendario e tabella. Bozze e viste personali restano dell'autore e della sede; la bozza non riserva risorse, e alla ripresa richiede rivalidazione. Presenza in modifica indica concorrenza ma non lock esclusivo. Non introdurre condivisione di viste o handover dedicato.

| Entità | Scope | Attributi | Invarianti |
|---|---|---|---|
| `personal_draft` | T,S,V,A | account_id, draft_kind, target_id?, base_version?, body, schema_version | autore e scope; nessuna riserva risorse; recupero/discard e revalidazione |
| `edit_presence` | T,S | account_id, aggregate_type, aggregate_id, expires_at | effimera, solo informativa; candidabile a storage temporaneo se misurato |
| `dashboard_preference` | T,S?,V,A | account_id, dashboard_kind, layout_spec, schema_version | operative vs direzionali, critical alert non occultabili |
| `saved_view` | T,S,V,A | account_id, section, label, filter_spec, column_spec, sort_spec, default_flag | personale; chiavi e filtri allowlist; date dinamiche, no SQL dal client |
| `export_template` | T,S?,V,A | owner_id, template_kind, dataset_key, column_spec, filter_spec, format | operativa o direzionale; template non conferisce diritto al dataset |
| `economic_rate_revision` | T,A | rate_kind, qualification_id?, operator_id?, service_id?, currency, unit, value, effective_from, superseded_at? | solo Direzione; tariffa oraria, km e ricavo unitario facoltativo; nessuna contabilità né cedolino; no sovrapposizioni per chiave semantica |
| `report_run` | T,V,A | owner_id, template_id?, scope_spec, period_start, period_end, metric_version, data_as_of, state, result_object_id? | solo Direzione per statistiche; esportazioni operative in scope A; output temporaneo protetto; nessun invio periodico |
| `anonymous_statistics` | T?,A | aggregation_level, period_bucket, metric_key, value?, quality, method_version | solo se anonimizzazione verificata; tenere tenant soltanto se compatibile con finalità e non reidentificazione; accesso direzionale |

Le metriche di servizio, km, tempi, occupazione, saturazione, continuità, costo e margine provengono da query con denominatori e versione metodologica (HCM-11), non sono colonne arbitrarie aggiornate ad ogni evento. Per periodi multisede aggregare i numeratori/denominatori, deduplicare operatori e veicoli trasferiti, visite riaperte e qualifiche multiple. Non fare ranking individuale; nessuna statistica all'operatore. Valori mancanti espliciti. Un report economico conserva la revisione dei tassi applicati al periodo, non ricalcola automaticamente dati storici con listino corrente. Precisare le regole di imputazione ai confini dei periodi prima di implementare KPI. L'output è generato su richiesta, cancellato secondo retention; non scansionare indiscriminatamente il database in foreground. I worker P4 non bloccano P1.

Riferimenti: REQ-HUB-001, REQ-HUB-002, REQ-HUB-010, REQ-HUB-011, REQ-HUB-013, REQ-HUB-014, REQ-HUB-015, REQ-HUB-016, REQ-REP-001, REQ-REP-002, REQ-REP-003, REQ-REP-004, REQ-REP-005, REQ-REP-006, REQ-REP-007, REQ-REP-008, REQ-REP-009, REQ-APP-012.

## 14. Job, outbox, audit e privacy

| Entità | Scope | Attributi | Invarianti |
|---|---|---|---|
| `job` | T,S?,V,A | kind, priority_class, requested_by?, state, dedup_key, input_ref, run_after?, started_at?, heartbeat_at?, result_ref?, attempt_count, error_code? | P1–P4 come HCM-05; deduplica attiva; contesto tecnico/utente verificato, no segreti nella coda |
| `job_attempt` | T,A | job_id, attempt_no, worker_ref, started_at, ended_at?, outcome, diagnostic_code? | tentativi distinti, timeout/retry controllati |
| `outbox_event` | T,S?,A | aggregate_type, aggregate_id, aggregate_version, event_type, payload_schema_version, safe_payload, publish_state, attempts | inserito nel commit dei fatti; delivery at-least-once, non esattamente una consegna; no payload indiscriminati |
| `consumer_receipt` | T | consumer_key, event_id, processed_at | unique T+consumer+event; effetto idempotente nello stesso commit del receipt |
| `integration_operation` | T,S?,A | provider_key, purpose, correlation_id, idempotency_key?, outcome, latency_ms?, cost_units?, diagnostic_code? | dati minimi senza coordinate, credenziali, indirizzi nei log; riconciliazione effetti esterni ove possibile |
| `security_audit_event` | T?,A | actor_ref?, actor_kind, action_code, target_type?, target_ref?, scope_site_id?, outcome, correlation_id, source_context_minimal | T assente solo evento piattaforma/non attribuibile in dominio protetto; accesso Direzione nel proprio tenant, non amministrativo; separato dallo storico operativo |
| `security_alert` | T?,V,A | rule_code, event_ref?, severity, state, detected_at, resolved_at? | anomalie certe blocco tecnico, dubbie alert; niente SOC esterno o registro incidenti dedicato |
| `retention_rule_revision` | tecnica/tenant | category, basis_ref, trigger_kind, duration_or_condition, effective_from, version | policy autorizzata e giuridicamente validata, non configurazione arbitraria da hub |
| `legal_hold` | T,A | data_scope_ref, basis_ref, imposed_at, lifted_at?, authorized_by | eccezione di conservazione circoscritta, non registry di istanze GDPR |
| `privacy_action_event` | T,A | actor_id, action_kind, minimal_target_ref, legal_basis_ref, authorized_scope, performed_at, outcome | audit delle azioni privacy, non duplica dati cancellati; strumenti GDPR delegati in scope |
| `deletion_reconciliation_marker` | T,A | opaque_target_ref, action_kind, applied_at, retention_until? | minimo dato per riapplicare cancellazioni dopo restore; retention e sicurezza da validare |

**DAT-017 — Eventi e side effects.** Conferma, storico operativo e outbox devono essere atomici. Il publisher estrae solo record committati; se fallisce dopo invio e prima di marcare, ritenta e il consumer deduplica. Per effetti esterni non transazionali utilizzare idempotency key quando il provider la supporta e riconciliazione esplicita, non promettere exactly-once. Nessun aggiornamento silenzioso del piano da messaggi di coda; il job produce proposte. I job non conservano credenziali degli utenti; rivalidano tenant, scope, revisioni e diritto al download dei risultati. Requisiti: REQ-ARC-007, REQ-ARC-008, REQ-ARC-016, REQ-ARC-017, REQ-SEC-009, REQ-SEC-011, REQ-SEC-012.

**DAT-018 — Politica di conservazione.** Classificare anagrafiche e accordi, storico operativo, chat e allegati, dati GPS, stime provider, audit, file di import, snapshot e output, sessioni e reset, eventi e cache. Per ogni categoria determinare base giuridica, finalità, durata, regola di cancellazione/anonimizzazione e backup. Non decidere una durata legale qui. Una procedura autorizzata può rettificare, limitare o cancellare quando lecito, incluse copie derivate e indice OCR; l'immutabilità vale per gli utenti ordinari. Legal hold prevale solo nello scope legittimo, non conserva tutto indefinitamente. Un report anonimo va verificato contro possibilità ragionevole di reidentificazione; pseudonimi stabili non sono anonimizzazione. Non introdurre portale, registro richieste GDPR o notifiche automatiche agli interessati. Riferimenti: REQ-SEC-008, REQ-SEC-011, REQ-HIS-001, REQ-HIS-002, REQ-HIS-003.

## 15. Diagrammi logici e cardinalità

I diagrammi Mermaid rappresentano le relazioni principali, non tutte le tabelle accessorie. Le cardinalità più restrittive (un solo record attivo, obbligo di copertura, intervalli) sono specificate nei paragrafi precedenti.

```mermaid
erDiagram
    TENANT ||--o{ SITE : possiede
    TENANT ||--o{ ACCOUNT : contiene
    ACCOUNT ||--o{ ACCOUNT_SITE_SCOPE : autorizza
    SITE ||--o{ ACCOUNT_SITE_SCOPE : delimita
    TENANT ||--o{ PATIENT : contiene
    PATIENT ||--o{ PATIENT_ADDRESS : domicilia
    PATIENT ||--o{ SERVICE_REQUEST : riguarda
    SITE ||--o{ SERVICE_REQUEST : gestisce
    SERVICE_REQUEST ||--|{ REQUEST_LINE : comprende
    SERVICE_CATALOG ||--|{ SERVICE_REVISION : versiona
    SERVICE_REVISION ||--o{ REQUEST_LINE : definisce
    REQUEST_LINE ||--o| RECURRENCE_RULE : ricorre
    RECURRENCE_RULE ||--|{ RECURRENCE_REVISION : versiona
    REQUEST_LINE ||--o{ OCCURRENCE : genera
    OCCURRENCE ||--|{ OCCURRENCE_ROLE_SLOT : richiede
    OCCURRENCE ||--o{ VISIT : conferme_storiche
    VISIT ||--|{ VISIT_AGREEMENT_REVISION : concorda
    VISIT ||--|{ VISIT_PLAN_REVISION : assegna
    PLAN_REVISION ||--o{ VISIT_PLAN_REVISION : raggruppa
    VISIT_PLAN_REVISION ||--|{ VISIT_ROLE_ASSIGNMENT : copre
    OCCURRENCE_ROLE_SLOT ||--o{ VISIT_ROLE_ASSIGNMENT : soddisfa
    VISIT ||--o{ VISIT_EXECUTION_EVENT : registra
```

```mermaid
erDiagram
    OPERATOR ||--o{ OPERATOR_QUALIFICATION : possiede
    QUALIFICATION ||--o{ OPERATOR_QUALIFICATION : classifica
    OPERATOR ||--o{ OPERATOR_SITE_ASSIGNMENT : trasferisce
    OPERATOR ||--o{ SHIFT_REVISION : lavora
    SHIFT_REVISION ||--|{ SHIFT_SEGMENT : contiene
    OPERATOR ||--o{ OPERATOR_UNAVAILABILITY : indisponibile
    VEHICLE ||--o{ VEHICLE_UNAVAILABILITY : indisponibile
    PLAN_REVISION ||--o{ ROUTE_BLOCK : pianifica
    VEHICLE ||--o{ ROUTE_BLOCK : percorre
    ROUTE_BLOCK ||--|{ ROUTE_BLOCK_MEMBER : equipaggio
    OPERATOR ||--o{ ROUTE_BLOCK_MEMBER : partecipa
    ROUTE_BLOCK ||--|{ ROUTE_STOP : sequenza
    ROUTE_BLOCK ||--o{ ROUTE_LEG : spostamenti
    ROUTE_BLOCK ||--o{ OPERATOR_COMMITMENT : occupa
    ROUTE_BLOCK ||--o{ VEHICLE_COMMITMENT : occupa
    OPERATOR ||--o{ OPERATOR_COMMITMENT : riserva
    VEHICLE ||--o{ VEHICLE_COMMITMENT : riserva
    ROUTE_BLOCK ||--o{ VISIT_ROLE_ASSIGNMENT : esegue
```

Il paziente non è un aggregato clinico. Le richieste in bozza possono non avere ancora tutte le righe obbligatorie; le cardinalità minime dei diagrammi si riferiscono agli aggregati validati, non alle bozze. Le visite non iniziate annullate o non eseguite possono avere una storia di recupero, senza duplicare la copertura corrente.

## 16. Integrità transazionale, isolamento e sicurezza a riposo

**DAT-019 — RLS fail closed.** Applicare RLS a ogni tabella tenant-scoped, incluse join, audit tenant, file, job, outbox, proposte e indici derivati. Policy con `USING` per lettura/modifica e `WITH CHECK` per inserimento/aggiornamento; in assenza di contesto valido nessuna riga. Impostare `SET LOCAL` o meccanismo equivalente nel perimetro di una transazione soltanto dopo autenticazione/autorizzazione applicativa. Non permettere SQL arbitrario client. Ruoli applicativi non proprietari, senza BYPASSRLS, nessuna credenziale di migrazione/backup nel runtime. Valutare `FORCE ROW LEVEL SECURITY` e garantire policy per ruoli di manutenzione autorizzati. Non usare security definer generalizzato; se indispensabile, search_path fisso, permessi stretti e test. RLS non risolve tutte le regole di sede, ruolo, relazione con paziente o visita, che devono essere applicate anche in query, esportazioni, WebSocket, storage e worker. I FK composti impediscono associazioni cross-tenant anche se una query ha un errore. Testare connessione riusata dopo rollback, pool e job concorrenti.

**DAT-020 — Concorrenza delle prenotazioni.** Proposta preliminare di protocollo: lock della revisione di scope e delle risorse coinvolte in ordine stabile (tenant, tipo risorsa, UUID), rivalidazione di versioni, calendari, disponibilità e tratte pertinenti, poi sostituzione atomica degli impegni. Il protocollo deve essere applicato anche a importazioni Excel, trasferimenti e aggiornamenti configurazione, altrimenti il lock lato conferma non è sufficiente. Valutare isolamento SERIALIZABLE con retry oppure lock espliciti sui record di guardia; non assumere che un `SELECT FOR UPDATE` su impegni inesistenti protegga l'inserimento concorrente. Gli exclusion constraints costituiscono l'ultima barriera per le sovrapposizioni rappresentate; il validatore indipendente protegge vincoli combinati che non sono riducibili a una FK. Non trattenere lock durante Google Routes o calcolo lungo. Se una stima scade prima del commit, interrompere e ricalcolare fuori transazione. La prima conferma valida prevale; la seconda riceve conflitto motivato, senza modifica parziale.

```mermaid
sequenceDiagram
    participant UI as Hub
    participant API as Scheduling
    participant DB as PostgreSQL
    UI->>API: conferma + versione + chiave idempotenza
    API->>DB: begin, contesto tenant, lock ordinati
    API->>DB: verifica autorizzazione, scope e revisioni
    API->>DB: rivalida risorse e impegni con dati correnti
    alt fattibile e autorizzato
        API->>DB: accordo + piano + allocazioni + storia + outbox
        API->>DB: commit
        API-->>UI: confermata o condizionata secondo CON-02
    else conflitto, scadenza, revoca o vincolo violato
        API->>DB: rollback
        API-->>UI: esito motivato, nessun aggiornamento parziale
    end
```

Per modifica critica offline, la fase condizionata di §9.1 conserva il piano attivo e non crea nuova prenotazione; il commit di passaggio effettivo richiede verifica della comunicazione. Per import Excel, la registrazione di un fatto di indisponibilità deve riuscire anche se confligge con un impegno: aggiornare revisione e segnare l'anomalia, senza far fallire l'intero import per un exclusion constraint progettato sulle prenotazioni.

**DAT-021 — Integrità e vincoli per livello.**

| Livello | Esempi | Esito se violato |
|---|---|---|
| Tipo/CHECK/NOT NULL | durata positiva, range non vuoto, stati, limiti coordinate, currency | rifiuto dati malformati |
| UNIQUE/FK composte | ID cataloghi, occorrenza idempotente, tenant/sito, associazione allo stesso aggregato | rifiuto associazione o duplicato tecnico |
| EXCLUDE / vincoli transazionali | impegno simultaneo di operatore/mezzo, trasferimenti esclusivi, versioni correnti | rollback modifica non valida |
| Validatore applicativo indipendente | intero viaggio-rientro nel turno, posti completi e sincronizzati, attrezzature, sequenza, ritardi | proposta non confermabile; motivo esplicito |
| Autorizzazione e policy | ruolo, sito, verifica col paziente, verifica offline, no modifica note interne da app | accesso/azione negati, audit pertinente |
| Consistenza dei fatti | guasto o assenza su visita esistente | fatto registrato, conflitto evidenziato, proposta se prevista |

**DAT-022 — Protezione a riposo e ripristino.** Cifratura managed di database, file, backup, segreti in secret manager e chiavi KMS controllate dall'organizzazione secondo HCM-04; credenziali hash/segretI protetti; cifratura applicativa selettiva solo dopo analisi del rischio. Backup giornaliero e PITR con copie isolate; RPO 5 minuti/RTO 2 ore obiettivi preliminari, non risultati. Restore verificato in ambiente isolato e autorizzato; prima di riaprire accesso riconciliare revoche, cancellazioni pregresse, stati di job e outbox già consegnati, copie app e aggiornamenti avvenuti dopo il punto ripristinato. Non riattivare account revocati o pubblicare nuovamente appuntamenti annullati senza verifica. Prove reali periodiche e registrazione esito tecnico, senza pannello restore per utenti ordinari. Residenza primaria e backup SEE; servizi esterni e condizioni secondo HCM-04 e verifica legale. Riferimenti: REQ-ARC-005, REQ-ARC-017, REQ-SEC-013, REQ-SEC-014, REQ-SEC-016.

## 17. Indici, query, migrazioni e scalabilità

**DAT-023 — Indici a partire dalle query effettive.** Le seguenti sono strategie iniziali, non DDL definitivo. Verificare piani e tempi con dati sintetici rappresentativi e `EXPLAIN (ANALYZE, BUFFERS)` in ambiente di test, con carico concorrente.

| Query | Indice o strategia candidata |
|---|---|
| Agenda hub per sede e data/ora | B-tree T,S,agreed_start su proiezione corrente autorizzata; ordinamento stabile con ID |
| Agenda operatore | T,operator_id, intervallo su impegni; join versione attiva e assegnazioni; GiST per overlap |
| Calendario veicolo | GiST T,vehicle_id,range; B-tree per finestre e stati pertinenti |
| Turni e trasferimenti | T,operator_id,data/revisione, range; indici per relazioni attive |
| Richieste pendenti e urgenze | T,S,state,priority,deadline con indice parziale sugli stati pertinenti |
| Ultima posizione GPS | PK/UNIQUE T,vehicle_id; aggiornamento monotono; niente indice storico per traiettorie |
| Chat e annunci | T,S,conversation_id,sent_at,ID; T,account_id per non letti; indici testuali autorizzati |
| Audit e storico | T,S/target,event_time,id; permessi distinti, nessuna query audit ordinario |
| Job e outbox | indice parziale su stati pronti, priorità e run_after; claim concorrente con lock a riga, retry |
| Export e KPI | T,S,periodo e join a versioni; query paginate, snapshot di lettura; viste materializzate solo se benchmark |

Ricerca globale semplice per paziente, visita, operatore e veicolo nella sede corrente. Normalizzazione case-insensitive, paginazione keyset dove utile, `pg_trgm` candidato per ricerca parziale misurata; full text PostgreSQL per messaggi e contenuti allegati autorizzati. Non introdurre motore di ricerca esterno. Limitare query senza filtri, N+1, carico OCR e report. RLS va verificata anche su viste e funzioni; nessun bypass per ottimizzazione. PostGIS/PgBouncer candidati, non prerequisiti definitivi. Per i risultati materializzati, scope e invalidazione obbligatori; non esporre risultati dopo revoca. Partizionamento solo con beneficio dimostrato e senza perdere vincoli di unicità/esclusione globali.

**DAT-024 — Migrazioni.** SQLAlchemy/Alembic candidati confermati come stack di riferimento di HCM-05, con migrazioni versionate in Git. Ogni migrazione contiene revisione, forward/backward ove realmente reversibile, precondizioni, backfill, verifica e procedura di recupero. Usare espansione/contrazione compatibile con API e app precedenti; evitare rimozioni distruttive e lock prolungati senza piano. Modifiche RLS, indici parziali, exclusion constraints ed estensioni verificate su PostgreSQL reale in CI/staging. Dati sintetici per seed, niente produzione in dev. Non fare `create_all` automatico in produzione né modifiche manuali non versionate. Backup e prova di restore prima di migrazioni rischiose. La rollback di schema non è sempre sicura o possibile: valutare forward-fix o restore con riconciliazione secondo rischio. HCM-10 dettaglierà ambienti, backup e deployment, HCM-14 i test. Riferimenti: REQ-ARC-002, REQ-ARC-011, REQ-ARC-013, REQ-ARC-014, REQ-ARC-017, REQ-ARC-019.

## 18. Scenari di verifica del modello

Sono criteri da automatizzare in HCM-14 su database reale di test, non risultati di esecuzione. Il dato sintetico deve includere almeno due tenant, più sedi, turni sovrapposti, ricorrenze, eventi fuori ordine, account multisede e operatori multiquali.

| ID | Scenario | Risultato atteso |
|---|---|---|
| DBT-01 | Inserire assegnazione con operatore del tenant B su visita A | FK composta impedisce associazione |
| DBT-02 | Query tenant A con contesto B, o contesto mancante | nessuna riga non autorizzata, fallimento chiuso |
| DBT-03 | Connessione pool riusata dopo rollback di A | nessun dato A visibile a B |
| DBT-04 | Due conferme parallele sullo stesso operatore con intervalli sovrapposti | una sola valida; rollback integrale della seconda |
| DBT-05 | Due conferme parallele sullo stesso mezzo, anche sedi diverse | nessuna doppia allocazione |
| DBT-06 | Due prenotazioni con servizi disgiunti ma viaggio/rientro sovrapposti | overlap di occupazione impedito o validatore rifiuta |
| DBT-07 | Visite contigue con intervalli semiaperti e viaggio realmente nullo | nessun falso conflitto; verificare fattibilità reale |
| DBT-08 | Nuovo Excel accorcia turno già prenotato | turno autorevole registrato, conferma conservata, alert/valutazione |
| DBT-09 | Guasto veicolo in itinerario confermato | fatto registrato senza cancellazione; conflitto evidenziato |
| DBT-10 | Operatore temporaneamente in altra sede | nessuna allocazione simultanea, accesso esclusivo corrente |
| DBT-11 | Una persona multiquali prova a coprire due posti della stessa visita | validatore rifiuta; conteggio non doppio |
| DBT-12 | Due professionisti su due mezzi nello stesso appuntamento | stessa visita e istante; due occupazioni distinte |
| DBT-13 | Due professionisti sullo stesso mezzo | una occupazione veicolo e due occupazioni operatori |
| DBT-14 | Modifica ricorrente da data futura e import ripetuto | passato invariato, niente duplicati di occorrenza |
| DBT-15 | Duplicato funzionale autorizzato vs replay comando identico | primo warning non bloccante; secondo idempotente |
| DBT-16 | Guasto provider senza stima valida | nessuna nuova conferma interessata, confermate preservate |
| DBT-17 | ETA supera concordato per urgenza | orari distinti; limiti e verifica amministrativa applicati |
| DBT-18 | Riassegnazione offline senza verifica | nuova versione non eseguibile; nessuna doppia assegnazione attiva |
| DBT-19 | Nuova risorsa occupata mentre la riassegnazione attende verifica | nuovo controllo prima del passaggio, conflitto gestito |
| DBT-20 | Fine visita inviata due volte dal dispositivo | un effetto operativo, un conteggio |
| DBT-21 | Eventi di inizio/fine arrivano fuori ordine o da versione superata | nessuna sovrascrittura; applicazione solo se compatibile, altrimenti riconciliazione |
| DBT-22 | Riapertura di visita completata per errore | inizio conservato, fine invalidata, conteggio unico |
| DBT-23 | Spunta checklist standard + extra dello stesso tipo | un solo item, origine multipla, spunta preservata |
| DBT-24 | App richiede nota interna o costo economico | negato; dato non appare in cache/sync |
| DBT-25 | Revoca account mentre device offline | titolo a tempo limitato; alla riconnessione revoca applicata, nessun nuovo accesso |
| DBT-26 | Allegato in quarantena e OCR indicizzato | download e ricerca non autorizzati finché non sicuro; accesso scope corrente |
| DBT-27 | Due admin prendono in carico la stessa urgenza chat | unico assegnatario; storico coerente |
| DBT-28 | Push durante pausa interna e tra turni spezzati | prima ammessa se altre condizioni rispettate, seconda soppressa |
| DBT-29 | Revoca delega prima di scaricare report già generato | download negato; URL a scadenza limitata come da policy |
| DBT-30 | Operatore spostato tra sedi nella stessa settimana | statistica multisede senza doppio conteggio |
| DBT-31 | Pubblicazione outbox seguita da crash prima di ack | replay idempotente, nessuna seconda conferma |
| DBT-32 | Aggiornamento GPS più vecchio dell'ultima posizione valida | non sovrascrive posizione più recente; stale esposto correttamente |
| DBT-33 | Diritto cancellazione validato dopo precedente backup | dati e indici cancellati secondo policy; restore riapplica regola prima accesso |
| DBT-34 | Amministrativo tenta grant, audit security o report direzionale | negato anche se può gestire account ordinari |
| DBT-35 | Interruzione transazione tra piano e outbox | rollback di tutto, nessuna visita pubblicata senza commit |
| DBT-36 | Import concorrente con conferma e trasferimento | ordine transazionale coerente; nessuna conferma inconsistente silenziosa |
| DBT-37 | Disattivazione tenant mentre job elabora | output non divulgato, processi operativi bloccati, dati conservati |
| DBT-38 | Modifica configurazione sede e reset a default | revisione efficace corretta, vecchio snapshot invariato, controllo piano |

## 19. Decisioni aperte e tracciabilità tecnica

Non adottare numeri o regole aziendali soltanto per semplificare una migrazione. I punti sottostanti sono aperti di progettazione, salvo indicazione espressa; non richiedono adesso la ripetizione delle decisioni già consolidate.

| ID | Oggetto | Condizione di chiusura / documento |
|---|---|---|
| DAT-TBD-01 | Formato definitivo identità login, email unica, lifecycle account multisede | contratto IAM HCM-08; no self escalation |
| DAT-TBD-02 | Stati aggregati richiesta in casi misti e completion multiprofessionale | matrice transizioni HCM-08/09, verifica con HCM-03 |
| DAT-TBD-03 | Policy paziente-sede, chat individuale e deleghe per azioni non esplicitate | minimo privilegio HCM-04; escalation se ampliamento accesso |
| DAT-TBD-04 | Rappresentazione finestre e frequenza ricorrenze, timezone e generazione chiavi | HCM-06/08, test DST, retry e modifiche future |
| DAT-TBD-05 | Scope import Excel (giorni assenti, periodi sovrapposti, righe errate, formato pause) | HCM-08/09, test batch autorevole |
| DAT-TBD-06 | Granularità impegni, lock, isolamento, revisioni piano e gestione deadlock | benchmark e test transazioni PostgreSQL |
| DAT-TBD-07 | Validità proposta, modifica critica condizionata, gestione handover non concluso | HCM-08/09; non rendere due piani eseguibili |
| DAT-TBD-08 | Parametri matematici, stime, durata lecita contenuto provider e criteri stale | HCM-06, contratti provider e benchmark |
| DAT-TBD-09 | Protocollo versioni offline, scadenza grant, comandi dopo revoca e wipe | HCM-04/08, test dispositivo e gestione aziendale |
| DAT-TBD-10 | Durate retention, legal hold, minimizzazione audit, anonimizzazione | valutazione giuridica/privacy prima produzione |
| DAT-TBD-11 | Metodologia KPI, arrotondamenti e periodi tariffari | HCM-11, non confondere stima ed effettivo |
| DAT-TBD-12 | DDL, estensioni, versione PostgreSQL, indici, pool e capacità | HCM-10/14, test carico e migrazioni |
| DAT-TBD-13 | RPO/RTO, backup, regioni, KMS e restore reconciliation | HCM-10, prova reale e verifica giuridica |
| DAT-TBD-14 | Scope e visibilità dei log tecnici e dei report temporanei | HCM-04/08/10, test isolamento |

### 19.1 Collegamento alle sette riconciliazioni

| CON | Realizzazione nel modello |
|---|---|
| CON-01 | `visit_agreement_revision`, `visit_eta`, `visit_execution`, `urgent_impact` e approvazione della proposta: tre riferimenti temporali distinti e soglie controllate |
| CON-02 | `assignment_handover`, versione eseguibile e verifica amministrativa, atomicità del passaggio |
| CON-03 | `visit_feasibility_current`, `operational_conflict`, disponibilità separate dagli impegni |
| CON-04 | `recurrence_rule`, `parameter_snapshot`, metriche di `planning_proposal`; tolleranza specifica secondo HCM-06 |
| CON-05 | `optimization_run` e candidati urgenti con strategia progressiva, distinta dalla scelta economica generale |
| CON-06 | `offline_grant`, `session`, `device`, `client_command_receipt` e riconciliazione |
| CON-07 | `operational_history_event`, `security_audit_event`, `privacy_action_event`, retention e restore reconciliation |

### 19.2 Collegamento alle specifiche architetturali e ai documenti successivi

REQ-ARC-017 è il riferimento principale; REQ-ARC-005 impone isolamento, REQ-ARC-009 la sincronizzazione, REQ-ARC-010 lo storage, REQ-ARC-007/008 gli eventi, REQ-ARC-019 il collaudo. Il modello non introduce un requisito funzionale ulteriore per ogni tabella. Le relazioni temporali di HCM-06 MAT-007–011 sono espresse da posti, giri, membri, impegni, stime e validatore. HCM-08 utilizzerà questi aggregati per endpoint/comandi/eventi, senza esporre direttamente le tabelle; HCM-09 definirà flussi UI e casi misti; HCM-10 realizzerà deployment; HCM-11 formalizzerà indicatori; HCM-13 collegherà requisiti, specifiche e test; HCM-14 conterrà i test di accettazione. HCM-16 farà rispettare la proprietà delle scritture, le FK tenant-scoped, RLS e la regola di non alterare unilateralmente gli accordi.

## 20. Esito documentale, limiti e revisioni

La struttura relazionale e gli scenari di verifica sono scelte tecniche preliminari, derivate dalle decisioni consolidate. I nomi fisici, la tassonomia dei tipi, l'ordine dei lock, i meccanismi di idempotenza e le proiezioni sono candidati da confermare in progettazione e test. Non è stato eseguito DDL, non esiste un database creato da questo documento, non sono stati eseguiti test RLS/concorrenza o verifiche legali. La revisione integrale dei messaggi originali non è disponibile; la verifica si riferisce ai sei documenti e al riepilogo consolidato.

Non risultano decisioni aziendali nuove indispensabili alla produzione di questa bozza. Sono da sottoporre alla Direzione, prima di implementazione/rilascio, eventuali ampliamenti di visibilità o privilegi, cambiamenti delle modalità operative di riassegnazione, policy di autenticazione più restrittive se richieste dal rischio, verifica giuridica di GPS e retention, e investimenti infrastrutturali sostanziali. In assenza di conferma non ampliare l'accesso o attivare raccolte di dati aggiuntive.

| Versione | Data | Esito |
|---|---|---|
| 1.0.0-draft | 2026-11-29 | Prima specifica logica, 24 principi tecnici DAT, entità per dominio, diagrammi, 38 scenari e registro TBD. |

**Fine HCM-07.**
