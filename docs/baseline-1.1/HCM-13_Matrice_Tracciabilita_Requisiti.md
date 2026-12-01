# HCM-13 — Matrice di tracciabilità dei requisiti

**Progetto:** HomeCare Management 2.0  
**Versione:** 1.0.0-draft.2  
**Data:** 1 dicembre 2026  
**Stato:** bozza consolidata di tracciabilità documentale; implementazione e collaudo non avviati  
**Precedenti:** HCM-01–12; **successivi:** HCM-14 (testing), HCM-15 (roadmap), HCM-16 (Agent Harness).

## 1. Obiettivo e autorità

Collegare bidirezionalmente decisione → requisito → specifica → modulo → attività → criterio di accettazione → evidenza, senza inventare nuove decisioni o dare per implementato ciò che è soltanto documentato. HCM-02 è la fonte dei requisiti e dei CA; HCM-12 è il registro delle decisioni, precedenze e ADR. HCM-03–11 dettagliano aspetti operativi e tecnici; i loro meccanismi D non modificano le decisioni vigenti. I riferimenti sono relativi alla fotografia esatta dei file in §2. Nessun commit, ticket GitHub o test eseguibile è stato creato.

La copertura 192/192 si riferisce al riepilogo consolidato, non alla trascrizione integrale. I 21 ID CON sono requisiti trasversali, non nuove funzionalità. Una voce assorbita e una superata sono conservate ma non costituiscono task di implementazione autonomi. Le attività proposte qui sono chiavi di pianificazione, non ticket aperti né stime di lavoro. La matrice ha granularità di requisito, mentre un ticket reale potrà coprire più requisiti o essere suddiviso in più sottoattività.

## 2. Fonti e integrità

| Documento | File | SHA-256 |
|---|---|---|
| HCM-01 | `HCM-01_Visione_Obiettivi_Perimetro.md` | `4929bd830176ec267781aff9e43afed0e6ab97e7e445d30ee1df48cde46a1ab5` |
| HCM-02 | `HCM-02_Specifiche_Requisiti_Funzionali_v1.0.0-draft.2.md` | `9f9c18054d8e18d3a849249e15e0bae95867f0001bd52df1eb3b9a802f013995` |
| HCM-03 | `HCM-03_Regole_Operative_Vincoli_Aziendali.md` | `e0160956204c06b11648b231a26392724d3aabc0dbcfd7811a9dc2af68ae1f5e` |
| HCM-04 | `HCM-04_Ruoli_Autorizzazioni_Sicurezza.md` | `048321c9c4f11a96301ce4a9782ee5e44d063bb56cf703811beaa8550f730bb9` |
| HCM-05 | `HCM-05_Architettura_Tecnologica.md` | `c8180641af2cd12cb117bcaa48de6ba9f02fec9b33f902cc6b4c68a05b081ce6` |
| HCM-06 | `HCM-06_Modello_Matematico_Algoritmi.md` | `850b8c756477c3e3a85ddd0e467d530a4ceb9345508a5ce67fbfc7f68a3a61d9` |
| HCM-07 | `HCM-07_Modello_Dati_Database.md` | `0f1447874ecffe963ba1bfa2192c9ea30af2a6c51355f827f9ff529f6e8f35fe` |
| HCM-08 | `HCM-08_API_Integrazioni.md` | `c3ed9c75fb85d2c143d9355a654de836b5e1b48daae3be0f2b7288780c622e32` |
| HCM-09 | `HCM-09_Interfacce_Flussi_Utente.md` | `89e1bc4e303d3713b31ddeeed3428dab577f325a0f59acd0769b51c99dfb9f23` |
| HCM-10 | `HCM-10_Infrastruttura_Deployment.md` | `4181c040780638c5eb78eb85dc91bf780aa10d498022fb7f7d81dede3fc503d2` |
| HCM-11 | `HCM-11_Dizionario_Indicatori_Statistici.md` | `d41a63a9360fdcbf34a48e172779433252758aa5a37b218ee7b3f154da012936` |
| HCM-12 | `HCM-12_Registro_Decisioni_Progettuali.md` | `40553c8dbaf5a76308ed0d186b8f8562614a2bc85268dd502bc45e6d4d0cfb89` |

Gli hash HCM-01–11 sono stati confrontati con quelli registrati in HCM-12 e coincidono. HCM-02 utilizzato è esclusivamente draft.2, non la bozza parziale. Le sezioni dei documenti citate nelle tabelle sono riferimenti espliciti alla stringa REQ in quella sezione: attestano presenza di un rinvio, **non** equivalenza semantica integrale o sufficienza della specifica. In §7 sono riportate le righe per ripetere la verifica. Un rinvio assente è un gap di collegamento esplicito, non prova dell'assenza del comportamento. Non si trasformano automaticamente le associazioni per dominio in vincoli di prodotto.

## 3. Convenzioni di gestione

| Campo | Semantica |
|---|---|
| Origine | Decisione numerata di HCM-12 o riconciliazione CON. |
| ID REQ | Identificativo stabile HCM-02; mai rinumerare. |
| Stato fonte | Testo effettivo HCM-02. Non confondere stato progettuale con esito test. |
| Rinvii tecnici | HCM-03–11, sezione contenente un riferimento REQ esplicito. I numeri 03–11 sono documenti HCM. |
| Owner logico | Moduli HCM-05 e/o superfici applicative suggeriti; non organigramma né assegnazione a persone. |
| Mxx / W-… | Milestone e chiave attività proposte, da raffinare in HCM-15. |
| CA | Criteri di accettazione letterali in HCM-02; nessun esito ancora disponibile. |
| Scenari collegati | Rinvii recuperati esplicitamente tramite ID, decisione o regola BR; associazioni non esaustive. |
| TBD associati | Gate di approfondimento suggeriti per dominio; non tutti sono bloccanti per ogni caso, classificare in HCM-14/15. |

Stati separati per implementazione: `NOT_STARTED`, `IN_PROGRESS`, `IN_REVIEW`, `IMPLEMENTED`, `BLOCKED`, `NOT_APPLICABLE` (solo motivato). Stati verifica: `NOT_RUN`, `PASS`, `FAIL`, `BLOCKED`, `NOT_APPLICABLE`. `IMPLEMENTED` non implica `PASS`; `PASS` è legato alla revisione, al caso e all'ambiente effettivamente verificati. Ogni riga parte da `NOT_STARTED / NOT_RUN`, salvo i due ID non autonomi, che partono da `NOT_APPLICABLE (implementazione autonoma) / NOT_RUN (verifica di non regressione)`. Nessun dato di produzione è necessario per questa matrice.

## 4. Milestone e responsabilità di pianificazione

| ID | Fase da 8.1.20 | Dipendenze logiche di avvio (proposta) |
|---|---|---|
| M01 | Progettazione tecnica | HCM-13–16 consolidati; Harness configurato prima del dettaglio |
| M02 | Fondazioni | M01; contratti base, ambienti, CI, schema, broker, adattatori |
| M03 | Sicurezza e multitenancy | M02; controlli positivi e negativi prima di funzioni tenant |
| M04 | Configurazione aziendale | M03; tenant, sedi, cataloghi e parametri |
| M05 | Risorse | M04; operatori, veicoli, turni, dotazioni |
| M06 | Richieste e pianificazione ordinaria | M03–05; dati, slot, conferme atomiche |
| M07 | Ottimizzazione avanzata | M05–06; regole, provider e validatore; benchmark |
| M08 | Esecuzione e logistica | M03, M05–07 per i flussi integrati; app e offline |
| M09 | Comunicazioni | M03–05; contratti sync/notifiche M08 in parallelo se stabili |
| M10 | Reporting | M03, M05–08; dati storici e formule, anche exports |
| M11 | Testing integrato e validazione | Evidenze incrementali M02–10; tutti i requisiti vigenti |
| M12 | Produzione | M11, gate giuridici, sicurezza e release umana |

La milestone indicata nella matrice rappresenta il lavoro principale, non il primo o ultimo momento in cui il requisito si applica. Sicurezza, test, migrazioni e documentazione attraversano tutte le milestone; M11 non rinvia il testing alla fine. Non è prevista una release operativa incompleta. Le dipendenze devono essere affinate in HCM-15 senza anticipare risorse, durate o spesa. Le fasi sono coerenti con 8.1.20; numerazione e assegnazioni di questa matrice sono proposte organizzative.

## 5. Matrice decisione → requisito → specifica → attività → accettazione

Ogni riga contiene il requisito canonico; tutti i CA devono essere letti nel testo originale HCM-02, non inferiti dal solo titolo. L'attività `W-<dominio>-<numero>` è una chiave preliminare. Per CON la chiave rappresenta una verifica/integrazione trasversale da associare alle attività primarie, non un nuovo modulo. Per ASS/SUP è una verifica senza codice autonomo. I TBD in §6 sono approfondimenti di pianificazione. Le celle con § sono riferimenti testuali verificabili e possono includere anche matrici interne di rinvio.

### 5.1 — Macrosezione 1

| Origine | Requisito e titolo | Stato fonte | Specifiche HCM | Owner logico · milestone | Attività proposta | CA HCM-02 |
|---|---|---|---|---|---|---|
| 1.2.1 | `REQ-REQ-001` — Anagrafica minima del paziente | Consolidato da riepilogo. | 03 §2, 5; 04 §3.3, 7.3; 07 §6; 08 §5; 09 §2, 15.1 | Patient & Requests; Scheduling · M06 | W-REQ-001 | CA-REQ-001-01 |
| 1.2.2 | `REQ-REQ-002` — Catalogo aziendale delle prestazioni | Consolidato da riepilogo. | 03 §4, 5, 6; 04 §3.5; 07 §4; 08 §5; 09 §15.1 | Patient & Requests; Scheduling · M06 | W-REQ-002 | CA-REQ-002-01 |
| 1.2.3 | `REQ-REQ-003` — Prestazioni singole e ricorrenti | Consolidato da riepilogo. | 03 §2, 5, 5.1, 8.2; 04 §3.3; 07 §6; 08 §5; 09 §15.1 | Patient & Requests; Scheduling · M06 | W-REQ-003 | CA-REQ-003-01 |
| 1.2.4 | `REQ-REQ-004` — Priorità operativa | Consolidato da riepilogo. | 03 §5; 07 §6; 08 §5; 09 §15.1 | Patient & Requests; Scheduling · M06 | W-REQ-004 | CA-REQ-004-01 |
| 1.2.5 | `REQ-REQ-005` — Checklist attrezzature | Consolidato da riepilogo. | 03 §4; 07 §8; 08 §8; 09 §15.1 | Fleet & Equipment; Android · M05 | W-REQ-005 | CA-REQ-005-01 |
| 1.2.6 | `REQ-REQ-006` — Scelta della sede | Consolidato da riepilogo. | 03 §2, 8.2; 07 §6; 08 §5; 09 §15.1 | Patient & Requests; Scheduling · M06 | W-REQ-006 | CA-REQ-006-01 |
| 1.2.7 | `REQ-REQ-007` — Domicilio e accesso | Consolidato da riepilogo. | 03 §5; 04 §3.3; 07 §6; 08 §5; 09 §15.1 | Patient & Requests; Scheduling · M06 | W-REQ-007 | CA-REQ-007-01 |
| 1.2.8 | `REQ-REQ-008` — Richiesta multiprestazione | Consolidato da riepilogo. | 03 §5; 07 §6; 08 §5; 09 §15.1 | Patient & Requests; Scheduling · M06 | W-REQ-008 | CA-REQ-008-01 |
| 1.2.9 | `REQ-REQ-009` — Modifiche alle visite confermate | Consolidato da riepilogo. | 03 §2, 8.2, 10; 09 §15.1 | Scheduling · M06 | W-REQ-009 | CA-REQ-009-01 |
| 1.3.1 | `REQ-LIF-001` — Ciclo di vita delle richieste | Consolidato da riepilogo. | 03 §8.2; 07 §6; 08 §5; 09 §15.1 | Patient & Requests; Scheduling; Notification & Sync · M06 | W-LIF-001 | CA-LIF-001-01 |
| 1.3.2 | `REQ-LIF-002` — Conferma parziale | Consolidato da riepilogo. | 03 §5, 5.1, 8.2; 06 §6.3, 10; 07 §6; 08 §5; 09 §15.1 | Patient & Requests; Scheduling; Notification & Sync · M06 | W-LIF-002 | CA-LIF-002-01 |
| 1.3.3 | `REQ-LIF-003` — Alternative per richieste non pianificabili | Consolidato da riepilogo. | 03 §5, 7.1, 7.2, 8.2; 04 §3.3; 07 §10; 09 §15.1 | Patient & Requests; Scheduling; Notification & Sync · M06 | W-LIF-003 | CA-LIF-003-01 |
| 1.3.4 | `REQ-LIF-004` — Riesame delle richieste pendenti | Consolidato da riepilogo. | 03 §5; 07 §10; 08 §5; 09 §15.1 | Patient & Requests; Scheduling; Notification & Sync · M06 | W-LIF-004 | CA-LIF-004-01 |
| 1.3.5 | `REQ-LIF-005` — Scadenze operative | Consolidato da riepilogo. | 03 §5; 07 §6; 09 §15.1 | Patient & Requests; Scheduling; Notification & Sync · M06 | W-LIF-005 | CA-LIF-005-01 |
| 1.3.6 | `REQ-LIF-006` — Notifiche multilivello | Consolidato da riepilogo. | 03 §5, 11.2; 07 §12; 08 §7, 11; 09 §15.1 | Notification & Sync · M08 | W-LIF-006 | CA-LIF-006-01 |
| 1.3.7 | `REQ-LIF-007` — Ruoli e autorizzazioni | Consolidato da riepilogo. | 03 §2; 04 §2.1, 12; 09 §15.1 | Identity & Access · M03 | W-LIF-007 | CA-LIF-007-01 |
| 1.3.8 | `REQ-LIF-008` — Storici separati | Consolidato da riepilogo. | 03 §2, 13; 04 §8.3; 09 §15.1 | Audit & Privacy · M03 | W-LIF-008 | CA-LIF-008-01 |

### 5.2 — Macrosezione 2

| Origine | Requisito e titolo | Stato fonte | Specifiche HCM | Owner logico · milestone | Attività proposta | CA HCM-02 |
|---|---|---|---|---|---|---|
| 2.1.1 | `REQ-STA-001` — Qualifiche multiple | Consolidato da riepilogo. | 03 §3; 04 §3.3; 06 §6.3; 07 §7; 08 §4; 09 §15.1 | Workforce; Scheduling · M05 | W-STA-001 | CA-STA-001-01 |
| 2.1.2 | `REQ-STA-002` — Sede principale e trasferimenti | Consolidato da riepilogo. | 03 §2; 04 §2.1, 12; 06 §2; 07 §7; 08 §4; 09 §2, 15.1; 11 §9 | Workforce; Scheduling · M05 | W-STA-002 | CA-STA-002-01 |
| 2.1.3 | `REQ-STA-003` — Turni da Excel | Consolidato da riepilogo. | 03 §3, 3.1; 04 §3.3; 07 §7; 08 §4, 13.4; 09 §15.1 | Workforce; Scheduling · M05 | W-STA-003 | CA-STA-003-01 |
| 2.1.4 | `REQ-STA-004` — Assenza improvvisa | Consolidato da riepilogo. | 03 §3, 9.1; 06 §11; 07 §7; 08 §6; 09 §15.1 | Workforce; Optimization; Scheduling · M07 | W-STA-004 | CA-STA-004-01 |
| 2.1.5 | `REQ-STA-005` — Turni spezzati e pause | Consolidato da riepilogo. | 03 §3; 06 §6.3; 07 §7; 08 §4; 09 §15.1 | Workforce; Scheduling · M05 | W-STA-005 | CA-STA-005-01 |
| 2.1.6 | `REQ-STA-006` — Straordinari e sforamenti | Consolidato da riepilogo. | 03 §3, 7.2; 06 §6.3; 07 §7; 09 §15.1 | Workforce; Scheduling · M05 | W-STA-006 | CA-STA-006-01 |
| 2.1.7 | `REQ-STA-007` — Abilitazione alla guida | Consolidato da riepilogo. | 03 §3; 07 §7; 09 §15.1 | Workforce; Scheduling · M05 | W-STA-007 | CA-STA-007-01 |
| 2.1.8 | `REQ-STA-008` — Continuità operatore-paziente | Consolidato da riepilogo. | 03 §5.1; 09 §15.1 | Workforce; Scheduling · M05 | W-STA-008 | CA-STA-008-01 |
| 2.1.9 | `REQ-STA-009` — Nessuna preferenza individuale | Consolidato da riepilogo. | 03 §3; 09 §15.1 | Workforce; Scheduling · M05 | W-STA-009 | CA-STA-009-01 |
| 2.1.10 | `REQ-STA-010` — Sostituzione locale | Consolidato da riepilogo. | 03 §3; 08 §6; 09 §15.1 | Workforce; Scheduling; Optimization · M07 | W-STA-010 | CA-STA-010-01 |
| 2.1.11 | `REQ-STA-011` — Idoneità per qualifica | Consolidato da riepilogo. | 03 §3; 06 §6.3; 07 §7; 09 §15.1 | Workforce; Scheduling · M05 | W-STA-011 | CA-STA-011-01 |
| 2.1.12 | `REQ-STA-012` — Fine turno anticipata | Consolidato da riepilogo. | 03 §3; 06 §11; 07 §7; 08 §8; 09 §15.1 | Field Operations; Workforce; Optimization · M08 | W-STA-012 | CA-STA-012-01 |
| 2.1.13 | `REQ-STA-013` — Ritardi operativi | Consolidato da riepilogo. | 03 §3, 9; 07 §7; 08 §6; 09 §15.1 | Field Operations; Logistics; Optimization · M08 | W-STA-013 | CA-STA-013-01 |
| 2.1.14 | `REQ-STA-014` — Nuova importazione autorevole | Consolidato da riepilogo. | 03 §2, 3.1; 06 §11; 07 §7; 08 §4; 09 §15.1 | Workforce; Scheduling · M05 | W-STA-014 | CA-STA-014-01 |
| 2.1.15 | `REQ-STA-015` — Prevalenza dell'ultimo Excel | Consolidato da riepilogo. | 03 §3.1; 07 §7; 08 §4; 09 §15.1 | Workforce; Scheduling · M05 | W-STA-015 | CA-STA-015-01 |
| 2.1.16 | `REQ-STA-016` — Fattibilità entro il turno | Consolidato da riepilogo. | 03 §3, 6; 06 §6.3, 6.4; 07 §7, 9.2; 08 §6; 09 §15.1 | Workforce; Scheduling · M05 | W-STA-016 | CA-STA-016-01 |

### 5.3 — Macrosezione 3

| Origine | Requisito e titolo | Stato fonte | Specifiche HCM | Owner logico · milestone | Attività proposta | CA HCM-02 |
|---|---|---|---|---|---|---|
| 3.1.1 | `REQ-VEH-002` — Anagrafica e calendario veicoli | Consolidato da riepilogo. | 03 §4; 04 §3.3; 07 §8; 08 §4; 09 §15.1 | Fleet & Equipment; Scheduling · M05 | W-VEH-002 | CA-VEH-002-01 |
| 3.1.2 | `REQ-VEH-001` — Assegnazione automatica dei veicoli | Consolidato da riepilogo. | 03 §4, 6; 06 §6.3; 07 §8; 08 §6; 09 §15.1 | Fleet & Equipment; Scheduling · M05 | W-VEH-001 | CA-VEH-001-01 |
| 3.1.3 | `REQ-VEH-003` — Equipaggi dinamici | Consolidato da riepilogo. | 03 §4, 6; 06 §6.3; 07 §8, 9.2; 08 §6; 09 §15.1 | Fleet & Equipment; Scheduling · M05 | W-VEH-003 | CA-VEH-003-01 |
| 3.1.4 | `REQ-VEH-004` — Stabilità del veicolo nel turno | Consolidato da riepilogo. | 03 §4; 06 §6.3; 07 §8, 9.2; 08 §6; 09 §15.1 | Fleet & Equipment; Scheduling · M05 | W-VEH-004 | CA-VEH-004-01 |
| 3.1.5 | `REQ-VEH-005` — Guasto veicolo | Consolidato da riepilogo. | 03 §4, 9.1; 06 §11; 07 §8; 08 §6; 09 §15.1 | Fleet & Equipment; Optimization · M07 | W-VEH-005 | CA-VEH-005-01 |
| 3.1.6 | `REQ-VEH-006` — Attrezzature per operatore | Consolidato da riepilogo. | 03 §2, 4; 06 §6.3; 07 §8; 08 §4; 09 §15.1 | Fleet & Equipment; Scheduling · M05 | W-VEH-006 | CA-VEH-006-01 |
| 3.1.7 | `REQ-VEH-007` — Riutilizzo del mezzo al rientro | Consolidato da riepilogo. | 03 §4; 06 §6.3; 07 §8; 08 §6; 09 §15.1 | Fleet & Equipment; Scheduling · M05 | W-VEH-007 | CA-VEH-007-01 |
| 3.1.8 | `REQ-VEH-008` — Indisponibilità manuale veicolo | Consolidato da riepilogo. | 03 §2, 4; 06 §11; 07 §8; 08 §4; 09 §15.1 | Fleet & Equipment; Scheduling · M05 | W-VEH-008 | CA-VEH-008-01 |
| 3.1.9 | `REQ-VEH-009` — Ritardo rientro veicolo | Consolidato da riepilogo. | 03 §4; 06 §6.3; 07 §8; 08 §6; 09 §15.1 | Logistics; Fleet & Equipment; Optimization · M08 | W-VEH-009 | CA-VEH-009-01 |
| 3.2.1 | `REQ-OPS-001` — Aggiornamento dopo conclusione visita | Consolidato da riepilogo. | 03 §8.2, 9, 9.1; 06 §11; 07 §11.1; 08 §8; 09 §15.1 | Field Operations; Logistics; Scheduling · M08 | W-OPS-001 | CA-OPS-001-01 |
| 3.2.2 | `REQ-OPS-002` — Rientri intermedi e finali | Consolidato da riepilogo. | 03 §3, 6; 06 §6.4; 08 §8; 09 §15.1 | Field Operations; Logistics; Scheduling · M08 | W-OPS-002 | CA-OPS-002-01 |
| 3.2.3 | `REQ-OPS-003` — Nessun modulo anticipo appuntamenti | Consolidato da riepilogo. | 03 §9; 08 §8; 09 §15.1 | Field Operations; Logistics; Scheduling · M08 | W-OPS-003 | CA-OPS-003-01 |
| 3.2.4 | `REQ-OPS-004` — Eventi operativi (voce assorbita) | Assorbito — nessuna implementazione autonoma. | 09 §15.1 | Field Operations; Logistics; Scheduling · M08 | Verifica integrata; nessun task autonomo | CA-OPS-004-01 |
| 3.2.5 | `REQ-OPS-005` — Visita non eseguita | Consolidato da riepilogo. | 03 §8.2, 9; 04 §3.3; 06 §11; 07 §11.1; 08 §8; 09 §15.1 | Field Operations; Logistics; Scheduling · M08 | W-OPS-005 | CA-OPS-005-01 |
| 3.2.6 | `REQ-OPS-006` — Contatto paziente non riuscito | Consolidato da riepilogo. | 03 §8.2, 9; 07 §11.1; 08 §8; 09 §15.1 | Field Operations; Logistics; Scheduling · M08 | W-OPS-006 | CA-OPS-006-01 |
| 3.2.7 | `REQ-OPS-007` — Operatività offline estesa | Consolidato da riepilogo. | 03 §11.3; 04 §6.2, 12; 05 §2; 07 §12; 08 §8; 09 §15.1 | Notification & Sync; Android; Field Operations · M08 | W-OPS-007 | CA-OPS-007-01 |
| 3.2.8 | `REQ-OPS-008` — Piano modificato mentre operatore offline | Consolidato da riepilogo. | 03 §8.2, 11.3; 07 §12; 08 §8; 09 §15.1 | Notification & Sync; Scheduling · M08 | W-OPS-008 | CA-OPS-008-01 |
| 3.2.9 | `REQ-OPS-009` — Posizione operativa dei veicoli | Consolidato da riepilogo. | 03 §9, 12; 04 §3.3, 9.2; 05 §2; 06 §5; 07 §10; 08 §13.2; 09 §15.1 | Field Operations; Logistics; Scheduling · M08 | W-OPS-009 | CA-OPS-009-01 |
| 3.2.10 | `REQ-OPS-010` — GPS veicolare non aggiornato | Consolidato da riepilogo. | 03 §12; 04 §12; 06 §5; 07 §10; 08 §13.2; 09 §2, 15.1 | Field Operations; Logistics; Scheduling · M08 | W-OPS-010 | CA-OPS-010-01 |
| 3.2.11 | `REQ-OPS-011` — Arrivo mediante prossimità | Consolidato da riepilogo. | 03 §8.2, 9, 12; 07 §11.1; 08 §8, 13.1; 09 §15.1 | Field Operations; Logistics; Scheduling · M08 | W-OPS-011 | CA-OPS-011-01 |
| 3.2.12 | `REQ-OPS-012` — Correzione indirizzi proposta da operatore | Consolidato da riepilogo. | 03 §5, 9; 04 §3.3; 07 §6; 08 §5, 8, 13.1; 09 §15.1 | Field Operations; Logistics; Scheduling · M08 | W-OPS-012 | CA-OPS-012-01 |
| 3.2.13 | `REQ-OPS-013` — Navigazione e deviazioni stradali | Consolidato da riepilogo. | 03 §9; 08 §8, 13.1; 09 §15.1 | Field Operations; Logistics; Scheduling · M08 | W-OPS-013 | CA-OPS-013-01 |
| 3.3.1 | `REQ-CHT-001` — Chat testuale integrata | Consolidato da riepilogo. | 03 §11.1; 07 §12; 08 §9; 09 §15 | Messaging & Announcements; Notification & Sync · M09 | W-CHT-001 | CA-CHT-001-01 |
| 3.3.2 | `REQ-CHT-002` — Canali di sede e individuali | Consolidato da riepilogo. | 03 §11.1; 04 §3.4; 07 §12; 08 §9; 09 §15 | Messaging & Announcements; Notification & Sync · M09 | W-CHT-002 | CA-CHT-002-01 |
| 3.3.3 | `REQ-CHT-003` — Allegati in chat | Consolidato da riepilogo. | 03 §11.1; 04 §3.4, 7.3, 9.2, 12; 07 §12; 08 §9, 10; 09 §15 | Messaging & Announcements; Attachments & Search · M09 | W-CHT-003 | CA-CHT-003-01 |
| 3.3.4 | `REQ-CHT-004` — Messaggi urgenti | Consolidato da riepilogo. | 03 §5, 11.1; 04 §3.4; 07 §12; 08 §9; 09 §15 | Messaging & Announcements; Notification & Sync · M09 | W-CHT-004 | CA-CHT-004-01 |
| 3.3.5 | `REQ-CHT-005` — Riassegnazione delle urgenze chat | Consolidato da riepilogo. | 03 §11.1; 07 §12; 08 §9; 09 §15 | Messaging & Announcements; Notification & Sync · M09 | W-CHT-005 | CA-CHT-005-01 |
| 3.3.6 | `REQ-CHT-006` — Disponibilità dell'amministrativo | Consolidato da riepilogo. | 03 §11.1; 04 §5.4; 07 §12; 08 §9; 09 §15 | Messaging & Announcements; Notification & Sync · M09 | W-CHT-006 | CA-CHT-006-01 |
| 3.3.7 | `REQ-CHT-007` — Dashboard e archivio comunicazioni | Consolidato da riepilogo. | 03 §11.1; 04 §3.4; 07 §12; 08 §9; 09 §15 | Messaging & Announcements; Notification & Sync · M09 | W-CHT-007 | CA-CHT-007-01 |
| 3.3.8 | `REQ-CHT-008` — Immutabilità dei messaggi | Consolidato da riepilogo. | 03 §11.1; 04 §3.4, 12; 07 §12; 08 §9, 10; 09 §15 | Messaging & Announcements; Notification & Sync · M09 | W-CHT-008 | CA-CHT-008-01 |
| 3.3.9 | `REQ-CHT-009` — Nessun collegamento chat-visita | Consolidato da riepilogo. | 03 §11.1; 07 §12; 08 §9; 09 §15 | Messaging & Announcements; Notification & Sync · M09 | W-CHT-009 | CA-CHT-009-01 |
| 3.3.10 | `REQ-CHT-010` — Annunci di sede | Consolidato da riepilogo. | 03 §11.1; 04 §3.4; 07 §12; 08 §9; 09 §15 | Messaging & Announcements; Notification & Sync · M09 | W-CHT-010 | CA-CHT-010-01 |
| 3.3.11 | `REQ-CHT-011` — Visualizzazione degli annunci | Consolidato da riepilogo. | 03 §11.1; 04 §3.4; 07 §12; 08 §9; 09 §15 | Messaging & Announcements; Notification & Sync · M09 | W-CHT-011 | CA-CHT-011-01 |
| 3.3.12 | `REQ-CHT-012` — Archiviazione degli annunci | Consolidato da riepilogo. | 03 §11.1; 07 §12; 08 §9; 09 §15 | Messaging & Announcements; Notification & Sync · M09 | W-CHT-012 | CA-CHT-012-01 |
| 3.3.13 | `REQ-CHT-013` — Push limitate al turno | Consolidato da riepilogo. | 03 §11.2, 15; 04 §12; 07 §12; 08 §9, 11, 13.3; 09 §15 | Messaging & Announcements; Notification & Sync · M09 | W-CHT-013 | CA-CHT-013-01 |
| 3.3.14 | `REQ-CHT-014` — Comunicazioni durante trasferimento | Consolidato da riepilogo. | 03 §2, 11.1; 04 §2.1, 6.2, 12; 07 §12; 08 §9; 09 §2, 15 | Messaging & Announcements; Notification & Sync · M09 | W-CHT-014 | CA-CHT-014-01 |
| 3.3.15 | `REQ-CHT-015` — Notifiche durante visita e pausa | Consolidato da riepilogo. | 03 §11.2, 15; 07 §12; 08 §9, 13.3; 09 §15 | Messaging & Announcements; Notification & Sync · M09 | W-CHT-015 | CA-CHT-015-01 |
| 3.3.16 | `REQ-CHT-016` — Esclusione della telefonia | Consolidato da riepilogo. | 03 §9, 11.1; 07 §12; 08 §9, 13.4; 09 §15 | Messaging & Announcements; Notification & Sync · M09 | W-CHT-016 | CA-CHT-016-01 |
| 3.3.17 | `REQ-CHT-017` — Cessazione del rapporto | Consolidato da riepilogo. | 03 §11.1; 04 §3.2; 07 §12; 08 §9; 09 §15 | Messaging & Announcements; Notification & Sync · M09 | W-CHT-017 | CA-CHT-017-01 |
| 3.3.18 | `REQ-CHT-018` — Assenza temporanea e chat | Consolidato da riepilogo. | 03 §11.1, 11.2; 07 §12; 08 §9; 09 §15 | Messaging & Announcements; Notification & Sync · M09 | W-CHT-018 | CA-CHT-018-01 |
| 3.3.19 | `REQ-CHT-019` — Invio affidabile | Consolidato da riepilogo. | 03 §11.1; 07 §12; 08 §9; 09 §15 | Messaging & Announcements; Notification & Sync · M09 | W-CHT-019 | CA-CHT-019-01 |
| 3.3.20 | `REQ-CHT-020` — Ricerca avanzata delle comunicazioni | Consolidato da riepilogo. | 03 §11.1; 04 §12; 07 §12; 08 §9, 10; 09 §15 | Messaging & Announcements; Attachments & Search · M09 | W-CHT-020 | CA-CHT-020-01 |
| 3.4.1 | `REQ-HUB-001` — Dashboard amministrativa | Consolidato da riepilogo. | 03 §10, 11.2, 12; 07 §13; 08 §7; 09 §15 | hub web; Scheduling; Logistics; Notification & Sync · M06 | W-HUB-001 | CA-HUB-001-01 |
| 3.4.2 | `REQ-HUB-002` — Calendario e tabella visite | Consolidato da riepilogo. | 03 §10; 04 §3.3; 07 §13; 08 §7; 09 §15 | Scheduling; Patient & Requests · M06 | W-HUB-002 | CA-HUB-002-01 |
| 3.4.3 | `REQ-HUB-003` — Modifica manuale assistita | Consolidato da riepilogo. | 03 §2, 10; 04 §3.3; 05 §2; 07 §9.2; 08 §6; 09 §2, 15 | Scheduling; Patient & Requests · M06 | W-HUB-003 | CA-HUB-003-01 |
| 3.4.4 | `REQ-HUB-004` — Alert contestuali | Consolidato da riepilogo. | 03 §10; 08 §7; 09 §15 | Notification & Sync; hub web · M08 | W-HUB-004 | CA-HUB-004-01 |
| 3.4.5 | `REQ-HUB-005` — Modifiche singole | Consolidato da riepilogo. | 03 §10; 08 §7; 09 §15 | Scheduling; Patient & Requests · M06 | W-HUB-005 | CA-HUB-005-01 |
| 3.4.6 | `REQ-HUB-006` — Nessuna visita ordinaria confermata senza risorse | Consolidato da riepilogo. | 03 §5, 7.1; 06 §6.3; 07 §9.2; 08 §6; 09 §15 | Scheduling; Patient & Requests · M06 | W-HUB-006 | CA-HUB-006-01 |
| 3.4.7 | `REQ-HUB-007` — Modifica delle ricorrenze | Consolidato da riepilogo. | 03 §5.1; 07 §6; 08 §5; 09 §15 | Scheduling; Patient & Requests · M06 | W-HUB-007 | CA-HUB-007-01 |
| 3.4.8 | `REQ-HUB-008` — Cancellazione semplice | Consolidato da riepilogo. | 03 §8.2, 10; 04 §3.3; 06 §11; 07 §9.2, 11.1; 08 §6; 09 §15 | Scheduling; Patient & Requests · M06 | W-HUB-008 | CA-HUB-008-01 |
| 3.4.9 | `REQ-HUB-009` — Assegnazione manuale assistita | Consolidato da riepilogo. | 03 §2, 7.1, 10; 04 §3.3; 06 §8; 07 §9.2; 08 §6; 09 §2, 15 | Scheduling; Patient & Requests · M06 | W-HUB-009 | CA-HUB-009-01 |
| 3.4.10 | `REQ-HUB-010` — Bozze personali | Consolidato da riepilogo. | 03 §10; 04 §3.3; 07 §13; 08 §2, 7; 09 §15 | Scheduling; Patient & Requests · M06 | W-HUB-010 | CA-HUB-010-01 |
| 3.4.11 | `REQ-HUB-011` — Concorrenza di modifica | Consolidato da riepilogo. | 03 §3.1, 10; 06 §8, 13; 07 §9.2, 13; 08 §2, 7; 09 §2, 15 | Scheduling; Patient & Requests · M06 | W-HUB-011 | CA-HUB-011-01 |
| 3.4.12 | `REQ-HUB-012` — Storico operativo | Consolidato da riepilogo. | 03 §2, 10, 13; 04 §3.3, 7.3, 8.3; 07 §11.1; 08 §7; 09 §15 | Audit & Privacy; hub web · M06 | W-HUB-012 | CA-HUB-012-01 |
| 3.4.13 | `REQ-HUB-013` — Esportazioni operative | Consolidato da riepilogo. | 03 §10; 04 §3.3; 07 §13; 08 §7; 09 §15 | Reporting & Exports; hub web · M10 | W-HUB-013 | CA-HUB-013-01 |
| 3.4.14 | `REQ-HUB-014` — Ricerca globale | Consolidato da riepilogo. | 03 §10; 07 §13; 08 §7; 09 §15 | Attachments & Search; query dei domini; hub web · M06 | W-HUB-014 | CA-HUB-014-01 |
| 3.4.15 | `REQ-HUB-015` — Viste personali salvate | Consolidato da riepilogo. | 03 §10; 07 §13; 08 §7; 09 §15 | hub web; Organization & Config · M06 | W-HUB-015 | CA-HUB-015-01 |
| 3.4.16 | `REQ-HUB-016` — Una sede operativa alla volta | Consolidato da riepilogo. | 03 §2; 04 §2.1; 05 §2; 06 §2; 07 §13; 08 §7; 09 §2, 15 | Identity & Access; hub web · M03 | W-HUB-016 | CA-HUB-016-01 |
| 3.4.17 | `REQ-HUB-017` — Notifiche multisede autorizzate | Consolidato da riepilogo. | 03 §2; 04 §2.1, 3.3; 07 §12; 08 §7; 09 §2, 15 | Notification & Sync; hub web · M08 | W-HUB-017 | CA-HUB-017-01 |
| 3.4.18 | `REQ-HUB-018` — Nessun passaggio consegne dedicato | Consolidato da riepilogo. | 03 §10; 08 §7; 09 §15 | Scheduling; Patient & Requests · M06 | W-HUB-018 | CA-HUB-018-01 |
| 3.4.19 | `REQ-HUB-019` — Due campi note per visita | Consolidato da riepilogo. | 03 §10; 04 §3.3, 12; 07 §9.2, 11.1; 08 §6; 09 §2, 15 | Field Operations; Scheduling · M08 | W-HUB-019 | CA-HUB-019-01 |
| 3.4.20 | `REQ-HUB-020` — Modifiche durante una visita | Consolidato da riepilogo. | 03 §10; 04 §3.3; 07 §9.2, 11.1; 08 §6; 09 §15 | Field Operations; Scheduling; Logistics · M08 | W-HUB-020 | CA-HUB-020-01 |
| 3.4.21 | `REQ-HUB-021` — Rettifica tempi effettivi | Consolidato da riepilogo. | 03 §10; 04 §3.3; 07 §11.1; 08 §6; 09 §15 | Field Operations; Audit & Privacy · M08 | W-HUB-021 | CA-HUB-021-01 |
| 3.4.22 | `REQ-HUB-022` — Riapertura di una visita erroneamente completata | Consolidato da riepilogo. | 03 §8.2, 10; 07 §11.1; 08 §6; 09 §15 | Field Operations; Scheduling · M08 | W-HUB-022 | CA-HUB-022-01 |
| 3.4.23 | `REQ-HUB-023` — Visita interrotta | Consolidato da riepilogo. | 03 §8.2, 9, 9.1; 04 §3.3; 06 §11; 07 §11.1; 08 §8; 09 §15 | Field Operations · M08 | W-HUB-023 | CA-HUB-023-01 |
| 3.4.24 | `REQ-HUB-024` — Annullamento delle ricorrenze | Consolidato da riepilogo. | 03 §5.1, 8.2; 04 §3.3; 07 §6; 08 §5; 09 §15 | Scheduling; Patient & Requests · M06 | W-HUB-024 | CA-HUB-024-01 |
| 3.4.25 | `REQ-HUB-025` — Avviso duplicati | Consolidato da riepilogo. | 03 §5; 07 §6; 08 §5; 09 §15 | Scheduling; Patient & Requests · M06 | W-HUB-025 | CA-HUB-025-01 |
| 3.4.26 | `REQ-HUB-026` — Disponibilità del paziente | Consolidato da riepilogo. | 03 §5; 07 §6; 08 §5; 09 §15 | Scheduling; Patient & Requests · M06 | W-HUB-026 | CA-HUB-026-01 |
| 3.4.27 | `REQ-HUB-027` — Festività | Consolidato da riepilogo. | 03 §3; 09 §15 | Scheduling; Patient & Requests · M06 | W-HUB-027 | CA-HUB-027-01 |
| 3.4.28 | `REQ-HUB-028` — Orario puntuale concordato | Consolidato da riepilogo. | 03 §6, 7.1, 7.2, 8.2, 9; 06 §4, 6.3, 9; 07 §9.2; 08 §6; 09 §15 | Scheduling; Patient & Requests · M06 | W-HUB-028 | CA-HUB-028-01 |
| 3.4.29 | `REQ-HUB-029` — Nessun archivio pazienti attivi/inattivi | Consolidato da riepilogo. | 03 §5; 07 §6; 08 §5; 09 §15 | Scheduling; Patient & Requests · M06 | W-HUB-029 | CA-HUB-029-01 |
| 3.4.30 | `REQ-HUB-030` — Modifica del domicilio | Consolidato da riepilogo. | 03 §5, 9; 07 §6; 08 §5; 09 §15 | Scheduling; Patient & Requests · M06 | W-HUB-030 | CA-HUB-030-01 |
| 3.4.31 | `REQ-HUB-031` — Pubblicazione immediata delle confermate | Consolidato da riepilogo. | 03 §8.2; 06 §13; 07 §9.2; 08 §6, 11; 09 §15 | Notification & Sync; Scheduling · M08 | W-HUB-031 | CA-HUB-031-01 |
| 3.4.32 | `REQ-HUB-032` — Trasferimento richieste tra sedi | Consolidato da riepilogo. | 03 §5; 04 §2.1, 3.3; 06 §2; 07 §6; 08 §5; 09 §15; 11 §9 | Scheduling; Patient & Requests · M06 | W-HUB-032 | CA-HUB-032-01 |
| 3.4.33 | `REQ-HUB-033` — Origine amministrativa delle richieste | Consolidato da riepilogo. | 03 §5; 04 §3.3; 08 §5, 13.4; 09 §15 | Scheduling; Patient & Requests · M06 | W-HUB-033 | CA-HUB-033-01 |
| 3.4.34 | `REQ-HUB-034` — Controlli programmati del piano | Consolidato da riepilogo. | 03 §8.2; 06 §11; 08 §6, 11; 09 §15 | Jobs & Integration; Scheduling; Optimization · M07 | W-HUB-034 | CA-HUB-034-01 |
| 3.5.1 | `REQ-APP-001` — Home agenda e navigazione app | Consolidato da riepilogo. | 03 §9; 04 §3.3; 08 §8; 09 §3.3, 15 | Field Operations; Notification & Sync; Android · M08 | W-APP-001 | CA-APP-001-01 |
| 3.5.2 | `REQ-APP-002` — Dettaglio visita e azioni operative | Consolidato da riepilogo. | 03 §8.2, 9; 04 §3.3, 12; 07 §11.1; 08 §8; 09 §15 | Field Operations; Notification & Sync; Android · M08 | W-APP-002 | CA-APP-002-01 |
| 3.5.3 | `REQ-APP-003` — Agenda multiorizzonte | Consolidato da riepilogo. | 03 §9; 04 §3.3; 08 §8; 09 §15 | Field Operations; Notification & Sync; Android · M08 | W-APP-003 | CA-APP-003-01 |
| 3.5.4 | `REQ-APP-004` — Mappa operatore | Consolidato da riepilogo. | 03 §9, 12; 04 §9.2; 08 §8, 13.1; 09 §15 | Android; Logistics · M08 | W-APP-004 | CA-APP-004-01 |
| 3.5.5 | `REQ-APP-005` — Checklist giornaliera unificata | Consolidato da riepilogo. | 03 §4; 04 §3.3; 06 §6.3; 07 §8; 08 §8; 09 §15 | Android; Fleet & Equipment · M08 | W-APP-005 | CA-APP-005-01 |
| 3.5.6 | `REQ-APP-006` — Profilo operatore | Consolidato da riepilogo. | 08 §8; 09 §15 | Field Operations; Notification & Sync; Android · M08 | W-APP-006 | CA-APP-006-01 |
| 3.5.7 | `REQ-APP-007` — Segnalazione imprevisti | Consolidato da riepilogo. | 03 §9; 04 §3.3; 08 §8; 09 §15 | Field Operations; Notification & Sync; Android · M08 | W-APP-007 | CA-APP-007-01 |
| 3.5.8 | `REQ-APP-008` — Centro notifiche app | Consolidato da riepilogo. | 03 §11.2; 04 §3.3; 07 §12; 08 §8, 13.3; 09 §15 | Field Operations; Notification & Sync; Android · M08 | W-APP-008 | CA-APP-008-01 |
| 3.5.9 | `REQ-APP-009` — Indicatore visita modificata | Consolidato da riepilogo. | 07 §12; 08 §8; 09 §15 | Field Operations; Notification & Sync; Android · M08 | W-APP-009 | CA-APP-009-01 |
| 3.5.10 | `REQ-APP-010` — Indicazione sincronizzazione | Consolidato da riepilogo. | 03 §11.3; 04 §6.2; 07 §12; 08 §8; 09 §15 | Field Operations; Notification & Sync; Android · M08 | W-APP-010 | CA-APP-010-01 |
| 3.5.11 | `REQ-APP-011` — Accesso persistente Android | Consolidato da riepilogo. | 04 §5.4; 07 §12; 08 §3, 8; 09 §15 | Android; Identity & Access · M03 | W-APP-011 | CA-APP-011-01 |
| 3.5.12 | `REQ-APP-012` — Nessun riepilogo statistico operatore | Consolidato da riepilogo. | 07 §13; 08 §7; 09 §15 | Android; Reporting & Exports · M08 | W-APP-012 | CA-APP-012-01 |

### 5.4 — Macrosezione 4

| Origine | Requisito e titolo | Stato fonte | Specifiche HCM | Owner logico · milestone | Attività proposta | CA HCM-02 |
|---|---|---|---|---|---|---|
| 4.1.1 | `REQ-OPT-001` — Ottimizzazione gerarchica | Consolidato da riepilogo. | 03 §2, 7.3; 05 §2; 06 §7, 17; 07 §10; 08 §6; 09 §15.1 | Optimization; Scheduling; Logistics · M07 | W-OPT-001 | CA-OPT-001-01 |
| 4.1.2 | `REQ-OPT-002` — Gerarchia originaria (superata) | Superato — solo tracciabilità. | 06 §17; 09 §15.1 | Optimization; Scheduling; Logistics · M07 | Review della gerarchia vigente; nessun task autonomo | CA-OPT-002-01 |
| 4.1.3 | `REQ-OPT-003` — Funzione obiettivo vigente | Consolidato / dettagli TBD. | 03 §7.3; 06 §7, 17; 07 §10; 08 §6; 09 §15.1 | Optimization; Scheduling; Logistics · M07 | W-OPT-003 | CA-OPT-003-01 |
| 4.1.4 | `REQ-OPT-004` — Motore adattivo unico | Consolidato da riepilogo. | 03 §7.3; 05 §2; 06 §17; 07 §10; 08 §6; 09 §15.1 | Optimization; Scheduling; Logistics · M07 | W-OPT-004 | CA-OPT-004-01 |
| 4.1.5 | `REQ-OPT-005` — Prenotazione ordinaria e urgenze | Consolidato da riepilogo. | 03 §6, 7.1, 7.2; 06 §8, 9, 17; 07 §10; 08 §6; 09 §15.1 | Optimization; Scheduling; Logistics · M07 | W-OPT-005 | CA-OPT-005-01 |
| 4.1.6 | `REQ-OPT-006` — Ammissibilità del ritardo urgente | Consolidato / dettagli TBD. | 03 §7.2; 06 §9, 17; 07 §10; 08 §6; 09 §15.1 | Optimization; Scheduling; Logistics · M07 | W-OPT-006 | CA-OPT-006-01 |
| 4.1.7 | `REQ-OPT-007` — Buffer tempi di percorrenza | Consolidato da riepilogo. | 03 §6; 06 §5, 17; 07 §10; 08 §6, 13.1; 09 §15.1 | Optimization; Scheduling; Logistics · M07 | W-OPT-007 | CA-OPT-007-01 |
| 4.1.8 | `REQ-OPT-008` — Griglia degli slot | Consolidato da riepilogo. | 03 §6; 06 §3.3, 17; 07 §10; 08 §6; 09 §2, 15.1 | Optimization; Scheduling; Logistics · M07 | W-OPT-008 | CA-OPT-008-01 |
| 4.1.9 | `REQ-OPT-009` — Scelta risorse a parità di slot | Consolidato / dettagli TBD. | 03 §7.1; 06 §7, 8, 17; 07 §10; 08 §6; 09 §15.1 | Optimization; Scheduling; Logistics · M07 | W-OPT-009 | CA-OPT-009-01 |
| 4.1.10 | `REQ-OPT-010` — Presentazione degli slot | Consolidato da riepilogo. | 03 §7.1; 04 §3.3; 06 §8, 17; 07 §10; 08 §6; 09 §15.1 | Optimization; Scheduling; Logistics · M07 | W-OPT-010 | CA-OPT-010-01 |
| 4.1.11 | `REQ-OPT-011` — Continuità nelle ricorrenze | Consolidato / dettagli TBD. | 03 §5.1, 7.3; 06 §7, 10, 17; 07 §10; 08 §6; 09 §15.1 | Optimization; Scheduling; Logistics · M07 | W-OPT-011 | CA-OPT-011-01 |
| 4.1.12 | `REQ-OPT-012` — Orizzonti di pianificazione | Consolidato da riepilogo. | 03 §5.1; 06 §10, 17; 07 §6, 10; 08 §5; 09 §15.1 | Optimization; Scheduling; Logistics · M07 | W-OPT-012 | CA-OPT-012-01 |
| 4.1.13 | `REQ-OPT-013` — Tempi di viaggio e Google Maps | Consolidato da riepilogo. | 03 §6, 7.1, 12; 04 §9.2; 06 §5, 17; 07 §10; 08 §6, 13.1; 09 §15.1; 11 §6 | Optimization; Scheduling; Logistics · M07 | W-OPT-013 | CA-OPT-013-01 |
| 4.1.14 | `REQ-OPT-014` — Trigger selettivi di ripianificazione | Consolidato da riepilogo. | 03 §7.2, 9, 9.1; 06 §7, 11, 17; 07 §10; 08 §6, 13.1; 09 §15.1 | Optimization; Scheduling; Logistics · M07 | W-OPT-014 | CA-OPT-014-01 |
| 4.1.15 | `REQ-OPT-015` — Tempi massimi e classificazione esiti | Consolidato da riepilogo. | 03 §7.2, 7.3, 8.2; 06 §7, 12, 13, 17; 07 §10; 08 §6; 09 §15.1 | Optimization; Scheduling; Logistics · M07 | W-OPT-015 | CA-OPT-015-01 |
| 4.1.16 | `REQ-OPT-016` — Indisponibilità dei servizi esterni | Consolidato da riepilogo. | 03 §6; 06 §5, 13, 17; 07 §10; 08 §6, 13.1, 14; 09 §15.1; 10 §7, 9 | Optimization; Scheduling; Logistics · M07 | W-OPT-016 | CA-OPT-016-01 |

### 5.5 — Macrosezione 5

| Origine | Requisito e titolo | Stato fonte | Specifiche HCM | Owner logico · milestone | Attività proposta | CA HCM-02 |
|---|---|---|---|---|---|---|
| 5.1.1 | `REQ-REP-001` — Dashboard direzionale delle statistiche | Consolidato da riepilogo. | 03 §10, 13; 04 §3.5, 7.3, 12; 07 §13; 08 §7; 09 §15.1; 11 §1, 2, 11, 16 | Reporting & Exports · M10 | W-REP-001 | CA-REP-001-01 |
| 5.1.2 | `REQ-REP-002` — Indicatori sulle visite | Consolidato da riepilogo. | 03 §13; 07 §13; 08 §7; 09 §15.1; 11 §5, 16 | Reporting & Exports · M10 | W-REP-002 | CA-REP-002-01 |
| 5.1.3 | `REQ-REP-003` — Indicatori logistici | Consolidato da riepilogo. | 03 §12, 13; 04 §9.2; 07 §13; 08 §7, 13.2; 09 §15.1; 11 §6, 8.3, 16 | Reporting & Exports · M10 | W-REP-003 | CA-REP-003-01 |
| 5.1.4 | `REQ-REP-004` — Indicatori di utilizzo risorse | Consolidato da riepilogo. | 03 §13; 07 §13; 08 §7; 09 §15.1; 11 §7, 16 | Reporting & Exports · M10 | W-REP-004 | CA-REP-004-01 |
| 5.1.5 | `REQ-REP-005` — Indicatori economici diretti | Consolidato da riepilogo. | 03 §2, 13; 04 §3.5; 07 §13; 08 §7; 09 §15.1; 11 §8, 8.3, 16 | Reporting & Exports · M10 | W-REP-005 | CA-REP-005-01 |
| 5.1.6 | `REQ-REP-006` — Statistiche multisede | Consolidato da riepilogo. | 03 §2, 13; 04 §2.1, 3.5; 07 §13; 08 §7; 09 §15.1; 11 §2, 9, 16 | Reporting & Exports · M10 | W-REP-006 | CA-REP-006-01 |
| 5.1.7 | `REQ-REP-007` — Report manuali riusabili | Consolidato da riepilogo. | 03 §13; 07 §13; 08 §7; 09 §15.1; 11 §11, 16 | Reporting & Exports · M10 | W-REP-007 | CA-REP-007-01 |
| 5.1.8 | `REQ-REP-008` — Esclusione obiettivi di performance | Consolidato da riepilogo. | 03 §13; 07 §13; 08 §7; 09 §2, 15.1; 11 §11, 16 | Reporting & Exports · M10 | W-REP-008 | CA-REP-008-01 |
| 5.1.9 | `REQ-REP-009` — Elaborazione su richiesta | Consolidato da riepilogo. | 03 §13; 05 §2; 07 §13; 08 §7; 09 §15.1; 11 §12, 16 | Reporting & Exports · M10 | W-REP-009 | CA-REP-009-01 |

### 5.6 — Macrosezione 6

| Origine | Requisito e titolo | Stato fonte | Specifiche HCM | Owner logico · milestone | Attività proposta | CA HCM-02 |
|---|---|---|---|---|---|---|
| 6.1.1 | `REQ-SEC-001` — RBAC e permessi individuali | Consolidato da riepilogo. | 03 §13; 04 §2.1, 3.2, 4.1, 12, 13; 05 §2; 07 §5; 08 §3, 12; 09 §2, 15.1; 10 §2; 11 §2 | Identity & Access; Audit & Privacy · M03 | W-SEC-001 | CA-SEC-001-01 |
| 6.1.2 | `REQ-SEC-002` — Gestione account e risorse umane operative | Consolidato da riepilogo. | 03 §13; 04 §3.2, 3.3, 5.4, 12, 13; 07 §5; 08 §3, 4, 13.3; 09 §15.1 | Identity & Access; Audit & Privacy · M03 | W-SEC-002 | CA-SEC-002-01 |
| 6.1.3 | `REQ-SEC-003` — Autenticazione | Consolidato da riepilogo. | 04 §3.2, 11.1, 12, 13; 07 §5; 08 §3; 09 §15.1; 10 §6 | Identity & Access; Audit & Privacy · M03 | W-SEC-003 | CA-SEC-003-01 |
| 6.1.4 | `REQ-SEC-004` — Sessioni persistenti | Consolidato da riepilogo. | 03 §11.1; 04 §12, 13; 07 §5; 08 §3; 09 §15.1 | Identity & Access; Audit & Privacy · M03 | W-SEC-004 | CA-SEC-004-01 |
| 6.1.5 | `REQ-SEC-005` — Recupero accesso | Consolidato / dettagli TBD. | 03 §13; 04 §3.2, 12, 13; 07 §5; 08 §3, 13.3; 09 §15.1; 10 §9 | Identity & Access; Audit & Privacy · M03 | W-SEC-005 | CA-SEC-005-01 |
| 6.1.6 | `REQ-SEC-006` — Sessioni simultanee | Consolidato da riepilogo. | 03 §13; 04 §3.2, 13; 07 §5; 08 §3; 09 §15.1 | Identity & Access; Audit & Privacy · M03 | W-SEC-006 | CA-SEC-006-01 |
| 6.1.7 | `REQ-SEC-007` — Protezione locale Android e cancellazione remota | Consolidato / dettagli TBD. | 03 §11.3; 04 §3.2, 6.2, 10.3, 12, 13; 07 §5; 08 §3; 09 §15.1; 10 §9, 17.1 | Identity & Access; Audit & Privacy · M03 | W-SEC-007 | CA-SEC-007-01 |
| 6.1.8 | `REQ-SEC-008` — Conservazione, cancellazione e anonimizzazione | Consolidato / dettagli TBD. | 03 §12, 13; 04 §3.5, 7.3, 9.2, 12, 13; 07 §14; 08 §10, 12; 09 §15.1; 10 §7, 13, 17.1; 11 §10 | Identity & Access; Audit & Privacy · M03 | W-SEC-008 | CA-SEC-008-01 |
| 6.1.9 | `REQ-SEC-009` — Audit di sicurezza | Consolidato / dettagli TBD. | 03 §2, 13; 04 §3.5, 8.3, 12, 13; 07 §14; 08 §12; 09 §15.1; 10 §6, 12, 17.1 | Identity & Access; Audit & Privacy · M03 | W-SEC-009 | CA-SEC-009-01 |
| 6.1.10 | `REQ-SEC-010` — Geolocalizzazione veicolare | Consolidato / dettagli TBD. | 03 §12; 04 §3.3, 12, 13; 05 §2; 06 §5; 07 §10; 08 §13.2; 09 §15.1; 10 §2, 9, 17.1; 11 §6 | Logistics; Jobs & Integration; Audit & Privacy · M08 | W-SEC-010 | CA-SEC-010-01 |
| 6.1.11 | `REQ-SEC-011` — Strumenti GDPR delegabili | Consolidato da riepilogo. | 03 §13; 04 §3.2, 3.5, 12, 13; 07 §5, 14; 08 §10, 12; 09 §15.1 | Identity & Access; Audit & Privacy · M03 | W-SEC-011 | CA-SEC-011-01 |
| 6.1.12 | `REQ-SEC-012` — Risposta agli incidenti | Consolidato da riepilogo. | 04 §13; 07 §14; 08 §12; 09 §15.1; 10 §6, 12, 13, 15, 17.1 | Identity & Access; Audit & Privacy · M03 | W-SEC-012 | CA-SEC-012-01 |
| 6.1.13 | `REQ-SEC-013` — Backup e ripristino | Consolidato da riepilogo. | 04 §3.5, 12, 13; 07 §16; 08 §12, 13.3, 14; 10 §6, 7, 11, 13, 14, 15, 17.1 | infrastruttura; Audit & Privacy · M02 | W-SEC-013 | CA-SEC-013-01 |
| 6.1.14 | `REQ-SEC-014` — Cifratura e segreti | Consolidato / dettagli TBD. | 04 §12, 13; 07 §16; 08 §13.3; 10 §2, 5, 6, 7, 12, 13, 14, 17.1 | Identity & Access; infrastruttura · M02 | W-SEC-014 | CA-SEC-014-01 |
| 6.1.15 | `REQ-SEC-015` — Verifiche di sicurezza e rilascio | Consolidato / dettagli TBD. | 04 §13; 08 §14; 10 §3, 5, 10, 14, 17.1 | team sicurezza / CI/CD · M11 | W-SEC-015 | CA-SEC-015-01 |
| 6.1.16 | `REQ-SEC-016` — Localizzazione dati e servizi esterni | Consolidato da riepilogo. | 03 §12; 04 §12, 13; 07 §16; 08 §13.1, 13.3; 10 §2, 9, 13, 14, 17.1 | infrastruttura; Jobs & Integration; Audit & Privacy · M12 | W-SEC-016 | CA-SEC-016-01 |

### 5.7 — Macrosezione 7

| Origine | Requisito e titolo | Stato fonte | Specifiche HCM | Owner logico · milestone | Attività proposta | CA HCM-02 |
|---|---|---|---|---|---|---|
| 7.1.1 | `REQ-CFG-001` — Attivazione delle aziende | Consolidato da riepilogo. | 03 §13, 14; 04 §2.1, 3.2, 12, 13; 07 §4; 08 §4; 09 §2, 15.1 | Organization & Config; Workforce · M04 | W-CFG-001 | CA-CFG-001-01 |
| 7.1.2 | `REQ-CFG-002` — Parametri azienda e sede | Consolidato / dettagli TBD. | 03 §8.2, 14; 04 §3.5; 07 §4; 08 §4; 09 §15.1; 10 §5 | Organization & Config; Workforce · M04 | W-CFG-002 | CA-CFG-002-01 |
| 7.1.3 | `REQ-CFG-003` — Delega configurazione | Consolidato da riepilogo. | 03 §13; 04 §3.2, 3.5, 12; 07 §4; 08 §4; 09 §15.1; 10 §5 | Organization & Config; Workforce · M04 | W-CFG-003 | CA-CFG-003-01 |
| 7.1.4 | `REQ-CFG-004` — Configurazione guidata | Consolidato da riepilogo. | 03 §14; 07 §4; 08 §4; 09 §15.1 | Organization & Config; Workforce · M04 | W-CFG-004 | CA-CFG-004-01 |
| 7.1.5 | `REQ-CFG-005` — Personalizzazione del marchio | Consolidato da riepilogo. | 03 §14; 04 §3.5; 07 §4; 08 §4; 09 §2, 15.1 | Organization & Config; Workforce · M04 | W-CFG-005 | CA-CFG-005-01 |
| 7.1.6 | `REQ-CFG-006` — Prodotto unico completo | Consolidato da riepilogo. | 03 §14; 07 §4; 08 §4; 09 §15.1; 10 §2 | Organization & Config; Workforce · M04 | W-CFG-006 | CA-CFG-006-01 |
| 7.1.7 | `REQ-CFG-007` — Cataloghi qualifiche e risorse | Consolidato / dettagli TBD. | 03 §14; 07 §4; 08 §4; 09 §15.1 | Organization & Config; Workforce · M04 | W-CFG-007 | CA-CFG-007-01 |
| 7.1.8 | `REQ-CFG-008` — Importazione Excel configurabile | Consolidato / dettagli TBD. | 03 §3.1; 04 §3.5; 07 §4, 7; 08 §4, 13.4; 09 §15.1 | Organization & Config; Workforce · M05 | W-CFG-008 | CA-CFG-008-01 |
| 7.1.9 | `REQ-CFG-009` — Disattivazione azienda | Consolidato da riepilogo. | 03 §14; 04 §3.2, 4.1, 6.2, 12; 07 §4; 08 §4, 14; 09 §15.1; 10 §8 | Organization & Config; Workforce · M04 | W-CFG-009 | CA-CFG-009-01 |
| 7.1.10 | `REQ-CFG-010` — Onboarding guidato | Consolidato / dettagli TBD. | 03 §14; 07 §4; 08 §4; 09 §15.1 | Organization & Config; Workforce · M04 | W-CFG-010 | CA-CFG-010-01 |

### 5.8 — Macrosezione 8

| Origine | Requisito e titolo | Stato fonte | Specifiche HCM | Owner logico · milestone | Attività proposta | CA HCM-02 |
|---|---|---|---|---|---|---|
| 8.1.1 | `REQ-ARC-001` — Architettura a monolite modulare e worker | Consolidato da riepilogo — vincolo tecnico/di processo. | 05 §2, 19; 10 §2, 4, 8, 17.1 | Jobs & Integration; backend/worker · M02 | W-ARC-001 | CA-ARC-001-01 |
| 8.1.2 | `REQ-ARC-002` — Stack backend | Consolidato da riepilogo — vincolo tecnico/di processo. | 05 §19; 07 §17; 10 §17.1 | backend FastAPI · M02 | W-ARC-002 | CA-ARC-002-01 |
| 8.1.3 | `REQ-ARC-003` — Stack hub | Consolidato da riepilogo — vincolo tecnico/di processo. | 05 §19; 09 §2, 15.1; 10 §17.1 | hub web React · M02 | W-ARC-003 | CA-ARC-003-01 |
| 8.1.4 | `REQ-ARC-004` — Stack Android | Consolidato da riepilogo — vincolo tecnico/di processo. | 05 §19; 09 §2, 15.1; 10 §9, 17.1 | Android · M02 | W-ARC-004 | CA-ARC-004-01 |
| 8.1.5 | `REQ-ARC-005` — Isolamento multi-tenant | Consolidato da riepilogo — vincolo tecnico/di processo. | 03 §2, 13; 04 §2.1, 4.1, 10.3, 12, 13; 05 §2, 19; 06 §2; 07 §5, 16, 19.2; 08 §2; 09 §2, 15.1; 10 §2, 6, 7, 17.1 | Identity & Access; PostgreSQL/RLS; tutti i moduli · M03 | W-ARC-005 | CA-ARC-005-01 |
| 8.1.6 | `REQ-ARC-006` — Solver e licenze | Consolidato da riepilogo — vincolo tecnico/di processo. | 05 §19; 06 §12; 10 §2, 17.1 | Optimization · M07 | W-ARC-006 | CA-ARC-006-01 |
| 8.1.7 | `REQ-ARC-007` — Code e priorità dei job | Consolidato da riepilogo — vincolo tecnico/di processo. | 05 §2, 19; 06 §12; 07 §14, 19.2; 08 §11, 14; 10 §4, 5, 8, 14, 15, 17.1; 11 §12 | Jobs & Integration · M02 | W-ARC-007 | CA-ARC-007-01 |
| 8.1.8 | `REQ-ARC-008` — Aggiornamenti in tempo reale | Consolidato da riepilogo — vincolo tecnico/di processo. | 04 §9.2; 05 §19; 07 §12, 14; 08 §11, 13.3, 14; 09 §15.1; 10 §4, 5, 6, 8, 9, 15, 17.1 | Notification & Sync; Jobs & Integration · M02 | W-ARC-008 | CA-ARC-008-01 |
| 8.1.9 | `REQ-ARC-009` — Sincronizzazione offline-first | Consolidato da riepilogo — vincolo tecnico/di processo. | 03 §11.3; 04 §6.2, 12; 05 §2, 19; 07 §12, 19.2; 08 §8, 11; 09 §15.1; 10 §9, 11, 13, 15, 17.1 | Notification & Sync; Android · M08 | W-ARC-009 | CA-ARC-009-01 |
| 8.1.10 | `REQ-ARC-010` — Storage allegati | Consolidato da riepilogo — vincolo tecnico/di processo. | 04 §3.4, 12; 05 §19; 07 §12, 19.2; 08 §10, 13.3; 09 §15.1; 10 §4, 7, 17.1; 11 §11 | Attachments & Search · M02 | W-ARC-010 | CA-ARC-010-01 |
| 8.1.11 | `REQ-ARC-011` — Cache selettiva | Consolidato da riepilogo — vincolo tecnico/di processo. | 05 §19; 07 §17; 08 §11, 14; 09 §15.1; 10 §7, 8, 17.1; 11 §12 | Jobs & Integration; cache · M02 | W-ARC-011 | CA-ARC-011-01 |
| 8.1.12 | `REQ-ARC-012` — Osservabilità | Consolidato da riepilogo — vincolo tecnico/di processo. | 04 §8.3; 05 §19; 08 §14; 10 §4, 12, 17.1 | Jobs & Integration; osservabilità · M02 | W-ARC-012 | CA-ARC-012-01 |
| 8.1.13 | `REQ-ARC-013` — Distribuzione containerizzata | Consolidato da riepilogo — vincolo tecnico/di processo. | 05 §2, 19; 07 §17; 10 §2, 3, 4, 5, 6, 14, 17.1 | infrastruttura / container · M02 | W-ARC-013 | CA-ARC-013-01 |
| 8.1.14 | `REQ-ARC-014` — Continuous Delivery controllata | Consolidato da riepilogo — vincolo tecnico/di processo. | 04 §11.1; 05 §19; 07 §17; 08 §14; 10 §3, 5, 10, 11, 17.1 | CI/CD; team tecnico · M02 | W-ARC-014 | CA-ARC-014-01 |
| 8.1.15 | `REQ-ARC-015` — Distribuzione e aggiornamento Android | Consolidato da riepilogo — vincolo tecnico/di processo. | 04 §12; 05 §19; 08 §14; 09 §15.1; 10 §3, 9, 11, 17.1 | Android; pipeline release · M12 | W-ARC-015 | CA-ARC-015-01 |
| 8.1.16 | `REQ-ARC-016` — Adattatori integrazioni | Consolidato da riepilogo — vincolo tecnico/di processo. | 05 §2, 19; 07 §14; 08 §13.2, 13.3, 13.4, 14; 10 §4, 9, 15, 17.1 | Jobs & Integration · M02 | W-ARC-016 | CA-ARC-016-01 |
| 8.1.17 | `REQ-ARC-017` — Integrità del database | Consolidato da riepilogo — vincolo tecnico/di processo. | 03 §2, 3.1, 5, 6, 10; 05 §2, 19; 06 §6.3, 13; 07 §9.2, 14, 16, 17, 19.2; 08 §2, 11; 09 §2, 15.1; 10 §2, 5, 6, 7, 8, 11, 13, 17.1 | PostgreSQL; Scheduling; tutti i moduli · M02 | W-ARC-017 | CA-ARC-017-01 |
| 8.1.18 | `REQ-ARC-018` — Strategia algoritmica adattiva | Consolidato / dettagli TBD — vincolo tecnico/di processo. | 03 §7.3; 05 §2, 19; 06 §12, 13, 17; 10 §8, 14, 17.1 | Optimization · M07 | W-ARC-018 | CA-ARC-018-01 |
| 8.1.19 | `REQ-ARC-019` — Testing e validazione | Consolidato da riepilogo — vincolo tecnico/di processo. | 05 §2, 18, 19; 06 §15, 17; 07 §17, 19.2; 10 §3, 10, 13, 14, 17.1 | team qualità / tutti i moduli · M11 | W-ARC-019 | CA-ARC-019-01 |
| 8.1.20 | `REQ-ARC-020` — Sviluppo per milestone | Consolidato / dettagli TBD — vincolo tecnico/di processo. | 05 §19; 06 §15; 10 §8, 10, 14, 17.1 | team tecnico / governance · M01 | W-ARC-020 | CA-ARC-020-01 |

### 5.9 — Riconciliazioni trasversali (21 ID)

| Origine | Requisito e titolo | Stato fonte | Specifiche HCM | Owner logico · milestone | Attività proposta | CA HCM-02 |
|---|---|---|---|---|---|---|
| CON-01 | `REQ-SCH-001` — Orario concordato distinto | Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD. | 03 §6; 06 §4; 07 §9.2; 08 §6; 09 §2, 12; 11 §2 | Scheduling; Field Operations; Logistics · M08 | W-SCH-001 (integrazione CON) | CA-SCH-001-01 |
| CON-01 | `REQ-SCH-002` — Orario stimato distinto | Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD. | 03 §6; 06 §4; 07 §9.2; 08 §6; 09 §2, 12; 11 §2 | Scheduling; Field Operations; Logistics · M08 | W-SCH-002 (integrazione CON) | CA-SCH-002-01 |
| CON-01 | `REQ-SCH-003` — Orario effettivo distinto | Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD. | 03 §6; 06 §4; 07 §9.2; 08 §6; 09 §2, 12; 11 §2 | Scheduling; Field Operations; Logistics · M08 | W-SCH-003 (integrazione CON) | CA-SCH-003-01 |
| CON-01 | `REQ-URG-001` — Soglia di ritardo urgente | Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD. | 03 §7.2; 06 §9; 07 §10; 08 §6; 09 §12 | Optimization; Scheduling · M07 | W-URG-001 (integrazione CON) | CA-URG-001-01 |
| CON-01 | `REQ-URG-002` — Approvazione amministrativa del ritardo | Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD. | 03 §7.2; 05 §2; 06 §9; 07 §10; 08 §6; 09 §12 | Optimization; Scheduling · M07 | W-URG-002 (integrazione CON) | CA-URG-002-01 |
| CON-02 | `REQ-COM-001` — Verifica amministrativa dell'avvenuta comunicazione | Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD. | 03 §11.3; 04 §6.2, 12, 13; 06 §4, 9; 07 §9.2; 08 §6; 09 §12 | Scheduling; Notification & Sync; Field Operations · M08 | W-COM-001 (integrazione CON) | CA-COM-001-01 |
| CON-02 | `REQ-COM-002` — Blocco di eseguibilità della nuova assegnazione | Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD. | 03 §8.2, 11.3; 04 §3.3; 06 §4, 9, 13; 07 §9.2; 08 §6; 09 §12 | Scheduling; Notification & Sync; Field Operations · M08 | W-COM-002 (integrazione CON) | CA-COM-002-01 |
| CON-03 | `REQ-VIS-001` — Stato di conferma | Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD. | 03 §2, 3.1, 8.2; 04 §12; 06 §4; 07 §9.2; 08 §2, 6; 09 §12 | Scheduling; Workforce; Fleet & Equipment · M06 | W-VIS-001 (integrazione CON) | CA-VIS-001-01 |
| CON-03 | `REQ-VIS-002` — Fattibilità corrente | Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD. | 03 §2, 3.1, 4, 8.2, 14; 06 §4; 07 §9.2; 08 §2, 6; 09 §12 | Scheduling; Workforce; Fleet & Equipment · M06 | W-VIS-002 (integrazione CON) | CA-VIS-002-01 |
| CON-03 | `REQ-VIS-003` — Conferma e fattibilità indipendenti | Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD. | 03 §2, 3.1, 8.2; 05 §2; 06 §4, 6.3; 07 §9.2; 08 §6; 09 §12 | Scheduling; Workforce; Fleet & Equipment · M06 | W-VIS-003 (integrazione CON) | CA-VIS-003-01 |
| CON-04 | `REQ-ECO-001` — Contesto ricorrente | Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD. | 03 §5.1; 06 §7; 07 §10; 08 §6; 09 §12 | Optimization; Scheduling · M07 | W-ECO-001 (integrazione CON) | CA-ECO-001-01 |
| CON-04 | `REQ-ECO-002` — Tolleranza economica per continuità | Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD. | 03 §5.1, 7.3; 06 §7; 07 §10; 08 §6; 09 §12 | Optimization; Scheduling · M07 | W-ECO-002 (integrazione CON) | CA-ECO-002-01 |
| CON-04 | `REQ-ECO-003` — Confronto e continuità | Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD. | 03 §5.1, 7.3; 06 §7; 07 §10; 08 §6; 09 §12 | Optimization; Scheduling · M07 | W-ECO-003 (integrazione CON) | CA-ECO-003-01 |
| CON-05 | `REQ-TER-001` — Priorità operativa territoriale | Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD. | 03 §7.2; 06 §9; 07 §10; 08 §6; 09 §12 | Optimization; Logistics · M07 | W-TER-001 (integrazione CON) | CA-TER-001-01 |
| CON-05 | `REQ-TER-002` — Progressione ricerca urgente | Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD. | 03 §7.2; 06 §9; 07 §10; 08 §6; 09 §12 | Optimization; Logistics · M07 | W-TER-002 (integrazione CON) | CA-TER-002-01 |
| CON-06 | `REQ-OFF-001` — Validità offline limitata | Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD. | 03 §11.3; 04 §5.4, 6.2, 12, 13; 05 §2; 07 §5; 08 §8; 09 §12 | Identity & Access; Notification & Sync; Android · M03 | W-OFF-001 (integrazione CON) | CA-OFF-001-01 |
| CON-06 | `REQ-OFF-002` — Revoca alla riconnessione | Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD. | 03 §11.3, 14; 04 §12; 07 §5; 08 §8; 09 §12 | Identity & Access; Notification & Sync; Android · M03 | W-OFF-002 (integrazione CON) | CA-OFF-002-01 |
| CON-06 | `REQ-OFF-003` — Scadenza e revoca distinte | Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD. | 03 §11.3; 07 §5; 08 §8; 09 §12 | Identity & Access; Notification & Sync; Android · M03 | W-OFF-003 (integrazione CON) | CA-OFF-003-01 |
| CON-07 | `REQ-HIS-001` — Immutabilità operativa | Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD. | 03 §11.1, 13; 04 §3.4, 3.5, 7.3, 8.3, 12, 13; 07 §11.1, 14; 08 §10, 12; 09 §12; 11 §10 | Audit & Privacy; Messaging & Announcements · M03 | W-HIS-001 (integrazione CON) | CA-HIS-001-01 |
| CON-07 | `REQ-HIS-002` — Cancellazione lecita | Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD. | 03 §11.1, 13; 04 §3.5, 10.3; 07 §11.1, 14; 08 §10, 12; 09 §12; 10 §13; 11 §10 | Audit & Privacy; Messaging & Announcements · M03 | W-HIS-002 (integrazione CON) | CA-HIS-002-01 |
| CON-07 | `REQ-HIS-003` — Conservazione lecita | Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD. | 03 §13; 04 §12; 07 §11.1, 14; 08 §10, 12; 09 §12; 10 §13; 11 §10 | Audit & Privacy; Messaging & Announcements · M03 | W-HIS-003 (integrazione CON) | CA-HIS-003-01 |

## 6. Matrice di verifica e gate aperti

Il CA è il collegamento obbligatorio per ciascuna riga, anche per ASS/SUP. I tipi di prova e i TBD sono una proposta di lavoro derivata dal dominio, non una nuova condizione funzionale. I casi trasversali si eseguono una sola volta per revisione/ambiente e si collegano a tutti i requisiti effettivamente verificati, senza gonfiare la copertura. Gli ID aggiuntivi delle specifiche HCM-03–11 sono rinvii già documentati; quando non esiste un collegamento esplicito si indica `da collegare`, che HCM-14 risolverà mediante revisione del contenuto e nuove prove se necessario. I riferimenti ai TBD sono indicativi e conservativi: prima di un task stabilire quali sono realmente bloccanti e riportarne l'esito. Il TBD-16 è trasversale alla provenienza, non ripetuto in tutte le righe.

| REQ | Prova proposta | Scenari esistenti con collegamento esplicito o derivato da rinvio | Gate TBD da valutare | Dipendenze CON esplicite |
|---|---|---|---|---|
| REQ-REQ-001 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-13, TBD-22 | — |
| REQ-REQ-002 | Unità dominio / API / integrazione / E2E se applicabile | HCM-03:SC-03-04 | TBD-21 | — |
| REQ-REQ-003 | Unità dominio / API / integrazione / E2E se applicabile | HCM-03:SC-03-08 | TBD-04 | REQ-ECO-001 |
| REQ-REQ-004 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-01 | — |
| REQ-REQ-005 | Unità dominio / API / integrazione / E2E se applicabile | HCM-03:SC-03-27 | TBD-21, TBD-23 | — |
| REQ-REQ-006 | Unità dominio / API / integrazione / E2E se applicabile | HCM-03:SC-03-03 | TBD-22 | — |
| REQ-REQ-007 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-13, TBD-25 | — |
| REQ-REQ-008 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-14 | — |
| REQ-REQ-009 | Unità dominio / API / integrazione / E2E se applicabile | HCM-03:SC-03-16 | TBD-02, TBD-05 | — |
| REQ-LIF-001 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-04, TBD-05 | REQ-VIS-001 |
| REQ-LIF-002 | Unità dominio / API / integrazione / E2E se applicabile | HCM-02:INT-06; HCM-03:SC-03-08 | TBD-04, TBD-05 | — |
| REQ-LIF-003 | Unità dominio / API / integrazione / E2E se applicabile | HCM-03:SC-03-28 | TBD-04, TBD-05 | REQ-TER-002 |
| REQ-LIF-004 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-04, TBD-05 | — |
| REQ-LIF-005 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-04, TBD-05 | — |
| REQ-LIF-006 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-04, TBD-05 | — |
| REQ-LIF-007 | Unità dominio / API / integrazione / E2E se applicabile | HCM-04:SV-04 | TBD-04, TBD-05 | — |
| REQ-LIF-008 | Unità dominio / API / integrazione / E2E se applicabile | HCM-03:SC-03-23 | TBD-04, TBD-05 | — |
| REQ-STA-001 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-05, TBD-14, TBD-20 | — |
| REQ-STA-002 | Unità dominio / API / integrazione / E2E se applicabile | HCM-02:INT-09; HCM-03:SC-03-03; HCM-04:SV-05 | TBD-05, TBD-14, TBD-20 | — |
| REQ-STA-003 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-05, TBD-14, TBD-20 | — |
| REQ-STA-004 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-05, TBD-14, TBD-20 | — |
| REQ-STA-005 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-05, TBD-14, TBD-20 | — |
| REQ-STA-006 | Unità dominio / API / integrazione / E2E se applicabile | HCM-03:SC-03-02; HCM-03:SC-03-06 | TBD-05, TBD-14, TBD-20 | — |
| REQ-STA-007 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-05, TBD-14, TBD-20 | — |
| REQ-STA-008 | Unità dominio / API / integrazione / E2E se applicabile | HCM-03:SC-03-09 | TBD-05, TBD-14, TBD-20 | REQ-ECO-003 |
| REQ-STA-009 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-05, TBD-14, TBD-20 | — |
| REQ-STA-010 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-05, TBD-14, TBD-20 | — |
| REQ-STA-011 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-05, TBD-14, TBD-20 | — |
| REQ-STA-012 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-05, TBD-14, TBD-20 | — |
| REQ-STA-013 | Unità dominio / API / integrazione / E2E se applicabile | HCM-03:SC-03-13 | TBD-05, TBD-14, TBD-20 | — |
| REQ-STA-014 | Unità dominio / API / integrazione / E2E se applicabile | HCM-02:INT-02; HCM-03:SC-03-10; HCM-03:SC-03-25 | TBD-05, TBD-14, TBD-20 | REQ-VIS-002 |
| REQ-STA-015 | Unità dominio / API / integrazione / E2E se applicabile | HCM-02:INT-02; HCM-03:SC-03-10 | TBD-05, TBD-14, TBD-20 | — |
| REQ-STA-016 | Unità dominio / API / integrazione / E2E se applicabile | HCM-02:INT-02; HCM-02:INT-07; HCM-03:SC-03-01; HCM-03:SC-03-02; HCM-03:SC-03-11 | TBD-05, TBD-14, TBD-20 | — |
| REQ-VEH-002 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-14, TBD-18, TBD-19 | — |
| REQ-VEH-001 | Unità dominio / API / integrazione / E2E se applicabile | HCM-02:INT-01; HCM-03:SC-03-02; HCM-03:SC-03-11 | TBD-14, TBD-18, TBD-19 | — |
| REQ-VEH-003 | Unità dominio / API / integrazione / E2E se applicabile | HCM-02:INT-07; HCM-03:SC-03-04 | TBD-14, TBD-18, TBD-19 | — |
| REQ-VEH-004 | Unità dominio / API / integrazione / E2E se applicabile | HCM-02:INT-07 | TBD-14, TBD-18, TBD-19 | — |
| REQ-VEH-005 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-14, TBD-18, TBD-19 | — |
| REQ-VEH-006 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-14, TBD-18, TBD-19 | — |
| REQ-VEH-007 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-14, TBD-18, TBD-19 | — |
| REQ-VEH-008 | Unità dominio / API / integrazione / E2E se applicabile | HCM-03:SC-03-25 | TBD-14, TBD-18, TBD-19 | REQ-VIS-002 |
| REQ-VEH-009 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-14, TBD-18, TBD-19 | — |
| REQ-OPS-001 | Unità dominio / API / integrazione / E2E se applicabile | HCM-03:SC-03-13 | TBD-03, TBD-05, TBD-10, TBD-13, TBD-18, TBD-19 | REQ-SCH-002 |
| REQ-OPS-002 | Unità dominio / API / integrazione / E2E se applicabile | HCM-03:SC-03-02 | TBD-03, TBD-05, TBD-10, TBD-13, TBD-18, TBD-19 | — |
| REQ-OPS-003 | Unità dominio / API / integrazione / E2E se applicabile | HCM-03:SC-03-13 | TBD-03, TBD-05, TBD-10, TBD-13, TBD-18, TBD-19 | — |
| REQ-OPS-004 | Review/integrazione negativa | Da collegare in HCM-14; CA presente | — | REQ-OPS-001/005/011, REQ-APP-002, REQ-OPT-014 (HCM-02) |
| REQ-OPS-005 | Unità dominio / API / integrazione / E2E se applicabile | HCM-02:INT-05; HCM-03:SC-03-15 | TBD-03, TBD-05, TBD-10, TBD-13, TBD-18, TBD-19 | — |
| REQ-OPS-006 | Unità dominio / API / integrazione / E2E se applicabile | HCM-02:INT-05; HCM-03:SC-03-15 | TBD-03, TBD-05, TBD-10, TBD-13, TBD-18, TBD-19 | — |
| REQ-OPS-007 | Unità dominio / API / integrazione / E2E se applicabile | HCM-02:INT-04; HCM-02:INT-08; HCM-03:SC-03-14; HCM-04:SV-16 | TBD-03, TBD-05, TBD-10, TBD-13, TBD-18, TBD-19 | — |
| REQ-OPS-008 | Unità dominio / API / integrazione / E2E se applicabile | HCM-02:INT-04; HCM-03:SC-03-26 | TBD-03, TBD-05, TBD-10, TBD-13, TBD-18, TBD-19 | REQ-COM-001, REQ-COM-002 |
| REQ-OPS-009 | Unità dominio / API / integrazione / E2E se applicabile | HCM-02:INT-12 | TBD-03, TBD-05, TBD-10, TBD-13, TBD-18, TBD-19 | — |
| REQ-OPS-010 | Unità dominio / API / integrazione / E2E se applicabile | HCM-02:INT-12; HCM-03:SC-03-18; HCM-04:SV-25 | TBD-03, TBD-05, TBD-10, TBD-13, TBD-18, TBD-19 | — |
| REQ-OPS-011 | Unità dominio / API / integrazione / E2E se applicabile | HCM-02:INT-12; HCM-03:SC-03-18 | TBD-03, TBD-05, TBD-10, TBD-13, TBD-18, TBD-19 | — |
| REQ-OPS-012 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-03, TBD-05, TBD-10, TBD-13, TBD-18, TBD-19 | — |
| REQ-OPS-013 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-03, TBD-05, TBD-10, TBD-13, TBD-18, TBD-19 | — |
| REQ-CHT-001 | API / E2E / offline se applicabile | Da collegare in HCM-14; CA presente | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 | — |
| REQ-CHT-002 | API / E2E / offline se applicabile | Da collegare in HCM-14; CA presente | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 | — |
| REQ-CHT-003 | API / E2E / offline se applicabile | HCM-04:SV-21 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 | — |
| REQ-CHT-004 | API / E2E / offline se applicabile | Da collegare in HCM-14; CA presente | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 | — |
| REQ-CHT-005 | API / E2E / offline se applicabile | HCM-03:SC-03-21 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 | — |
| REQ-CHT-006 | API / E2E / offline se applicabile | HCM-03:SC-03-21 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 | — |
| REQ-CHT-007 | API / E2E / offline se applicabile | Da collegare in HCM-14; CA presente | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 | — |
| REQ-CHT-008 | API / E2E / offline se applicabile | HCM-04:SV-22 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 | REQ-HIS-001 |
| REQ-CHT-009 | API / E2E / offline se applicabile | Da collegare in HCM-14; CA presente | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 | — |
| REQ-CHT-010 | API / E2E / offline se applicabile | Da collegare in HCM-14; CA presente | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 | — |
| REQ-CHT-011 | API / E2E / offline se applicabile | Da collegare in HCM-14; CA presente | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 | — |
| REQ-CHT-012 | API / E2E / offline se applicabile | Da collegare in HCM-14; CA presente | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 | — |
| REQ-CHT-013 | API / E2E / offline se applicabile | HCM-03:SC-03-20; HCM-04:SV-26 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 | — |
| REQ-CHT-014 | API / E2E / offline se applicabile | HCM-02:INT-09; HCM-03:SC-03-03; HCM-04:SV-05 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 | — |
| REQ-CHT-015 | API / E2E / offline se applicabile | HCM-03:SC-03-20 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 | — |
| REQ-CHT-016 | API / E2E / offline se applicabile | Da collegare in HCM-14; CA presente | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 | — |
| REQ-CHT-017 | API / E2E / offline se applicabile | Da collegare in HCM-14; CA presente | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 | — |
| REQ-CHT-018 | API / E2E / offline se applicabile | Da collegare in HCM-14; CA presente | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 | — |
| REQ-CHT-019 | API / E2E / offline se applicabile | HCM-02:INT-08 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 | — |
| REQ-CHT-020 | API / E2E / offline se applicabile | HCM-02:INT-10; HCM-04:SV-24 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 | — |
| REQ-HUB-001 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 | — |
| REQ-HUB-002 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 | — |
| REQ-HUB-003 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 | REQ-COM-001 |
| REQ-HUB-004 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 | — |
| REQ-HUB-005 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 | — |
| REQ-HUB-006 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 | REQ-VIS-001, REQ-VIS-003 |
| REQ-HUB-007 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 | — |
| REQ-HUB-008 | Unità dominio / API / integrazione / E2E se applicabile | HCM-03:SC-03-16 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 | — |
| REQ-HUB-009 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 | — |
| REQ-HUB-010 | Unità dominio / API / integrazione / E2E se applicabile | HCM-03:SC-03-11 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 | — |
| REQ-HUB-011 | Unità dominio / API / integrazione / E2E se applicabile | HCM-02:INT-01; HCM-03:SC-03-11 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 | — |
| REQ-HUB-012 | Unità dominio / API / integrazione / E2E se applicabile | HCM-03:SC-03-23 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 | REQ-HIS-001 |
| REQ-HUB-013 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 | — |
| REQ-HUB-014 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 | — |
| REQ-HUB-015 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 | — |
| REQ-HUB-016 | Unità dominio / API / integrazione / E2E se applicabile | HCM-03:SC-03-03 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 | — |
| REQ-HUB-017 | Unità dominio / API / integrazione / E2E se applicabile | HCM-03:SC-03-03 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 | — |
| REQ-HUB-018 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 | — |
| REQ-HUB-019 | Unità dominio / API / integrazione / E2E se applicabile | HCM-04:SV-20 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 | — |
| REQ-HUB-020 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 | REQ-SCH-001, REQ-SCH-002 |
| REQ-HUB-021 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 | REQ-SCH-003 |
| REQ-HUB-022 | Unità dominio / API / integrazione / E2E se applicabile | HCM-03:SC-03-17 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 | REQ-SCH-003 |
| REQ-HUB-023 | Unità dominio / API / integrazione / E2E se applicabile | HCM-02:INT-05; HCM-03:SC-03-14 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 | — |
| REQ-HUB-024 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 | — |
| REQ-HUB-025 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 | — |
| REQ-HUB-026 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 | — |
| REQ-HUB-027 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 | — |
| REQ-HUB-028 | Unità dominio / API / integrazione / E2E se applicabile | HCM-03:SC-03-07; HCM-03:SC-03-13 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 | REQ-SCH-001, REQ-URG-002 |
| REQ-HUB-029 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 | — |
| REQ-HUB-030 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 | — |
| REQ-HUB-031 | Unità dominio / API / integrazione / E2E se applicabile | HCM-02:INT-04; HCM-03:SC-03-26 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 | REQ-COM-002 |
| REQ-HUB-032 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 | — |
| REQ-HUB-033 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 | — |
| REQ-HUB-034 | Unità dominio / API / integrazione / E2E se applicabile | HCM-03:SC-03-26 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 | — |
| REQ-APP-001 | API / E2E / offline se applicabile | Da collegare in HCM-14; CA presente | TBD-09, TBD-10, TBD-13, TBD-23 | — |
| REQ-APP-002 | API / E2E / offline se applicabile | HCM-04:SV-20 | TBD-09, TBD-10, TBD-13, TBD-23 | REQ-SCH-003 |
| REQ-APP-003 | API / E2E / offline se applicabile | Da collegare in HCM-14; CA presente | TBD-09, TBD-10, TBD-13, TBD-23 | — |
| REQ-APP-004 | API / E2E / offline se applicabile | HCM-03:SC-03-18 | TBD-09, TBD-10, TBD-13, TBD-23 | — |
| REQ-APP-005 | API / E2E / offline se applicabile | HCM-03:SC-03-27 | TBD-09, TBD-10, TBD-13, TBD-23 | — |
| REQ-APP-006 | API / E2E / offline se applicabile | Da collegare in HCM-14; CA presente | TBD-09, TBD-10, TBD-13, TBD-23 | — |
| REQ-APP-007 | API / E2E / offline se applicabile | Da collegare in HCM-14; CA presente | TBD-09, TBD-10, TBD-13, TBD-23 | — |
| REQ-APP-008 | API / E2E / offline se applicabile | Da collegare in HCM-14; CA presente | TBD-09, TBD-10, TBD-13, TBD-23 | — |
| REQ-APP-009 | API / E2E / offline se applicabile | Da collegare in HCM-14; CA presente | TBD-09, TBD-10, TBD-13, TBD-23 | — |
| REQ-APP-010 | API / E2E / offline se applicabile | HCM-02:INT-08; HCM-03:SC-03-14 | TBD-09, TBD-10, TBD-13, TBD-23 | — |
| REQ-APP-011 | API / E2E / offline se applicabile | Da collegare in HCM-14; CA presente | TBD-09, TBD-10, TBD-13, TBD-23 | REQ-OFF-001 |
| REQ-APP-012 | API / E2E / offline se applicabile | Da collegare in HCM-14; CA presente | TBD-09, TBD-10, TBD-13, TBD-23 | — |
| REQ-OPT-001 | Unità / matematico / benchmark / integrazione | HCM-03:SC-03-05 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 | — |
| REQ-OPT-002 | Review/integrazione negativa | Da collegare in HCM-14; CA presente | — | REQ-OPT-003 (prevalente) |
| REQ-OPT-003 | Unità / matematico / benchmark / integrazione | HCM-03:SC-03-05 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 | REQ-ECO-002, REQ-ECO-003 |
| REQ-OPT-004 | Unità / matematico / benchmark / integrazione | HCM-03:SC-03-28 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 | — |
| REQ-OPT-005 | Unità / matematico / benchmark / integrazione | HCM-02:INT-01; HCM-02:INT-03; HCM-03:SC-03-01; HCM-03:SC-03-07 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 | REQ-URG-001, REQ-URG-002, REQ-TER-001, REQ-TER-002 |
| REQ-OPT-006 | Unità / matematico / benchmark / integrazione | HCM-02:INT-03; HCM-03:SC-03-06 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 | REQ-URG-001, REQ-TER-001 |
| REQ-OPT-007 | Unità / matematico / benchmark / integrazione | HCM-03:SC-03-01 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 | — |
| REQ-OPT-008 | Unità / matematico / benchmark / integrazione | Da collegare in HCM-14; CA presente | — | — |
| REQ-OPT-009 | Unità / matematico / benchmark / integrazione | Da collegare in HCM-14; CA presente | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 | — |
| REQ-OPT-010 | Unità / matematico / benchmark / integrazione | Da collegare in HCM-14; CA presente | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 | — |
| REQ-OPT-011 | Unità / matematico / benchmark / integrazione | HCM-02:INT-06; HCM-03:SC-03-09 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 | REQ-ECO-002, REQ-ECO-003 |
| REQ-OPT-012 | Unità / matematico / benchmark / integrazione | HCM-02:INT-06; HCM-03:SC-03-08 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 | REQ-ECO-001 |
| REQ-OPT-013 | Unità / matematico / benchmark / integrazione | HCM-02:INT-13; HCM-03:SC-03-01; HCM-03:SC-03-19 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 | — |
| REQ-OPT-014 | Unità / matematico / benchmark / integrazione | HCM-03:SC-03-06; HCM-03:SC-03-13 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 | REQ-SCH-002, REQ-URG-002, REQ-VIS-002 |
| REQ-OPT-015 | Unità / matematico / benchmark / integrazione | HCM-03:SC-03-28 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 | — |
| REQ-OPT-016 | Unità / matematico / benchmark / integrazione | HCM-02:INT-13; HCM-03:SC-03-19 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 | — |
| REQ-REP-001 | Unità formule / dati sintetici / permessi / E2E | HCM-02:INT-11; HCM-03:SC-03-24; HCM-04:SV-06 | TBD-06, TBD-13, TBD-24 | — |
| REQ-REP-002 | Unità formule / dati sintetici / permessi / E2E | Da collegare in HCM-14; CA presente | TBD-06, TBD-13, TBD-24 | — |
| REQ-REP-003 | Unità formule / dati sintetici / permessi / E2E | Da collegare in HCM-14; CA presente | TBD-06, TBD-13, TBD-24 | — |
| REQ-REP-004 | Unità formule / dati sintetici / permessi / E2E | Da collegare in HCM-14; CA presente | TBD-06, TBD-13, TBD-24 | — |
| REQ-REP-005 | Unità formule / dati sintetici / permessi / E2E | Da collegare in HCM-14; CA presente | TBD-06, TBD-13, TBD-24 | — |
| REQ-REP-006 | Unità formule / dati sintetici / permessi / E2E | HCM-03:SC-03-03 | TBD-06, TBD-13, TBD-24 | — |
| REQ-REP-007 | Unità formule / dati sintetici / permessi / E2E | Da collegare in HCM-14; CA presente | TBD-06, TBD-13, TBD-24 | — |
| REQ-REP-008 | Unità formule / dati sintetici / permessi / E2E | Da collegare in HCM-14; CA presente | TBD-06, TBD-13, TBD-24 | — |
| REQ-REP-009 | Unità formule / dati sintetici / permessi / E2E | HCM-02:INT-14 | TBD-06, TBD-13, TBD-24 | — |
| REQ-SEC-001 | Sicurezza positiva/negativa / integrazione / guasto | HCM-02:INT-11; HCM-03:SC-03-24; HCM-04:SV-03; HCM-04:SV-04; HCM-04:SV-06; HCM-04:SV-07; HCM-04:SV-08 | TBD-09, TBD-10, TBD-11, TBD-12, TBD-13, TBD-22, TBD-25 | — |
| REQ-SEC-002 | Sicurezza positiva/negativa / integrazione / guasto | HCM-02:INT-11; HCM-03:SC-03-24; HCM-04:SV-02; HCM-04:SV-03; HCM-04:SV-09; HCM-04:SV-12 | TBD-09, TBD-10, TBD-11, TBD-12, TBD-13, TBD-22, TBD-25 | — |
| REQ-SEC-003 | Sicurezza positiva/negativa / integrazione / guasto | HCM-04:SV-10 | TBD-09, TBD-10, TBD-11, TBD-12, TBD-13, TBD-22, TBD-25 | — |
| REQ-SEC-004 | Sicurezza positiva/negativa / integrazione / guasto | HCM-04:SV-13; HCM-04:SV-18 | TBD-09, TBD-10, TBD-11, TBD-12, TBD-13, TBD-22, TBD-25 | REQ-OFF-001, REQ-OFF-003 |
| REQ-SEC-005 | Sicurezza positiva/negativa / integrazione / guasto | HCM-04:SV-11 | TBD-09, TBD-10, TBD-11, TBD-12, TBD-13, TBD-22, TBD-25 | — |
| REQ-SEC-006 | Sicurezza positiva/negativa / integrazione / guasto | HCM-02:INT-09; HCM-04:SV-13; HCM-04:SV-16 | TBD-09, TBD-10, TBD-11, TBD-12, TBD-13, TBD-22, TBD-25 | REQ-OFF-002, REQ-OFF-003 |
| REQ-SEC-007 | Sicurezza positiva/negativa / integrazione / guasto | HCM-02:INT-09; HCM-03:SC-03-22; HCM-04:SV-18; HCM-04:SV-19; HCM-04:SV-32 | TBD-09, TBD-10, TBD-11, TBD-12, TBD-13, TBD-22, TBD-25 | REQ-OFF-001, REQ-OFF-002 |
| REQ-SEC-008 | Sicurezza positiva/negativa / integrazione / guasto | HCM-02:INT-10; HCM-03:SC-03-23; HCM-04:SV-23; HCM-04:SV-24; HCM-04:SV-29 | TBD-09, TBD-10, TBD-11, TBD-12, TBD-13, TBD-22, TBD-25 | REQ-HIS-002, REQ-HIS-003 |
| REQ-SEC-009 | Sicurezza positiva/negativa / integrazione / guasto | HCM-02:INT-11; HCM-03:SC-03-23; HCM-03:SC-03-24; HCM-04:SV-03; HCM-04:SV-06; HCM-04:SV-28 | TBD-09, TBD-10, TBD-11, TBD-12, TBD-13, TBD-22, TBD-25 | REQ-HIS-001 |
| REQ-SEC-010 | Sicurezza positiva/negativa / integrazione / guasto | HCM-02:INT-12; HCM-03:SC-03-18; HCM-04:SV-25; HCM-04:SV-27 | TBD-13, TBD-19, TBD-25 | — |
| REQ-SEC-011 | Sicurezza positiva/negativa / integrazione / guasto | HCM-02:INT-10; HCM-02:INT-11; HCM-03:SC-03-23; HCM-03:SC-03-24; HCM-04:SV-07; HCM-04:SV-22; HCM-04:SV-23 | TBD-09, TBD-10, TBD-11, TBD-12, TBD-13, TBD-22, TBD-25 | REQ-HIS-002 |
| REQ-SEC-012 | Sicurezza positiva/negativa / integrazione / guasto | HCM-04:SV-19; HCM-04:SV-28 | TBD-09, TBD-10, TBD-11, TBD-12, TBD-13, TBD-22, TBD-25 | — |
| REQ-SEC-013 | Sicurezza positiva/negativa / integrazione / guasto | HCM-02:INT-10; HCM-02:INT-17; HCM-04:SV-29 | TBD-13, TBD-25 | REQ-HIS-003 |
| REQ-SEC-014 | Sicurezza positiva/negativa / integrazione / guasto | HCM-04:SV-30 | TBD-09, TBD-10, TBD-11, TBD-12, TBD-13, TBD-22, TBD-25 | — |
| REQ-SEC-015 | Sicurezza positiva/negativa / integrazione / guasto | HCM-04:SV-30 | TBD-25 | — |
| REQ-SEC-016 | Sicurezza positiva/negativa / integrazione / guasto | HCM-04:SV-26 | TBD-13, TBD-25 | — |
| REQ-CFG-001 | Unità dominio / API / integrazione / E2E se applicabile | HCM-02:INT-16; HCM-04:SV-01 | TBD-18, TBD-20, TBD-21, TBD-22 | — |
| REQ-CFG-002 | Unità dominio / API / integrazione / E2E se applicabile | HCM-02:INT-15; HCM-03:SC-03-25; HCM-03:SC-03-26 | TBD-18, TBD-20, TBD-21, TBD-22 | — |
| REQ-CFG-003 | Unità dominio / API / integrazione / E2E se applicabile | HCM-02:INT-15; HCM-03:SC-03-24; HCM-04:SV-08 | TBD-18, TBD-20, TBD-21, TBD-22 | — |
| REQ-CFG-004 | Unità dominio / API / integrazione / E2E se applicabile | HCM-02:INT-15; HCM-03:SC-03-25 | TBD-18, TBD-20, TBD-21, TBD-22 | — |
| REQ-CFG-005 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-18, TBD-20, TBD-21, TBD-22 | — |
| REQ-CFG-006 | Unità dominio / API / integrazione / E2E se applicabile | HCM-02:INT-16 | TBD-18, TBD-20, TBD-21, TBD-22 | — |
| REQ-CFG-007 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-18, TBD-20, TBD-21, TBD-22 | — |
| REQ-CFG-008 | Unità dominio / API / integrazione / E2E se applicabile | Da collegare in HCM-14; CA presente | TBD-18, TBD-20, TBD-21, TBD-22 | — |
| REQ-CFG-009 | Unità dominio / API / integrazione / E2E se applicabile | HCM-04:SV-31 | TBD-18, TBD-20, TBD-21, TBD-22 | REQ-OFF-002 |
| REQ-CFG-010 | Unità dominio / API / integrazione / E2E se applicabile | HCM-02:INT-16 | TBD-18, TBD-20, TBD-21, TBD-22 | — |
| REQ-ARC-001 | Architettura / integrazione / CI / carico secondo caso | HCM-05:ARCH-VAL-001; HCM-05:ARCH-VAL-002; HCM-05:ARCH-VAL-022 | TBD-17, TBD-25, TBD-26, TBD-27 | — |
| REQ-ARC-002 | Architettura / integrazione / CI / carico secondo caso | HCM-05:ARCH-VAL-003; HCM-05:ARCH-VAL-025 | TBD-17, TBD-25, TBD-26, TBD-27 | — |
| REQ-ARC-003 | Architettura / integrazione / CI / carico secondo caso | HCM-05:ARCH-VAL-005; HCM-05:ARCH-VAL-010; HCM-05:ARCH-VAL-025 | TBD-17, TBD-25, TBD-26, TBD-27 | — |
| REQ-ARC-004 | Architettura / integrazione / CI / carico secondo caso | HCM-05:ARCH-VAL-011; HCM-05:ARCH-VAL-024 | TBD-17, TBD-25, TBD-26, TBD-27 | — |
| REQ-ARC-005 | Architettura / integrazione / CI / carico secondo caso | HCM-02:INT-16; HCM-04:SV-01; HCM-04:SV-04; HCM-04:SV-14; HCM-04:SV-15; HCM-05:ARCH-VAL-005; HCM-05:ARCH-VAL-006; HCM-05:ARCH-VAL-007; HCM-05:ARCH-VAL-015 | TBD-17, TBD-25, TBD-26, TBD-27 | — |
| REQ-ARC-006 | Architettura / integrazione / CI / carico secondo caso | HCM-05:ARCH-VAL-019 | TBD-17, TBD-25, TBD-26, TBD-27 | — |
| REQ-ARC-007 | Architettura / integrazione / CI / carico secondo caso | HCM-02:INT-14; HCM-05:ARCH-VAL-002; HCM-05:ARCH-VAL-009 | TBD-17, TBD-25, TBD-26, TBD-27 | — |
| REQ-ARC-008 | Architettura / integrazione / CI / carico secondo caso | HCM-05:ARCH-VAL-008; HCM-05:ARCH-VAL-010; HCM-05:ARCH-VAL-014 | TBD-17, TBD-25, TBD-26, TBD-27 | — |
| REQ-ARC-009 | Architettura / integrazione / CI / carico secondo caso | HCM-02:INT-08; HCM-03:SC-03-14; HCM-04:SV-16; HCM-05:ARCH-VAL-011; HCM-05:ARCH-VAL-012; HCM-05:ARCH-VAL-013 | TBD-17, TBD-25, TBD-26, TBD-27 | REQ-COM-002 |
| REQ-ARC-010 | Architettura / integrazione / CI / carico secondo caso | HCM-04:SV-21; HCM-05:ARCH-VAL-015; HCM-05:ARCH-VAL-021 | TBD-17, TBD-25, TBD-26, TBD-27 | — |
| REQ-ARC-011 | Architettura / integrazione / CI / carico secondo caso | HCM-05:ARCH-VAL-016 | TBD-17, TBD-25, TBD-26, TBD-27 | — |
| REQ-ARC-012 | Architettura / integrazione / CI / carico secondo caso | HCM-05:ARCH-VAL-020 | TBD-17, TBD-25, TBD-26, TBD-27 | — |
| REQ-ARC-013 | Architettura / integrazione / CI / carico secondo caso | HCM-05:ARCH-VAL-022 | TBD-17, TBD-25, TBD-26, TBD-27 | — |
| REQ-ARC-014 | Architettura / integrazione / CI / carico secondo caso | HCM-05:ARCH-VAL-023; HCM-05:ARCH-VAL-025 | TBD-17, TBD-25, TBD-26, TBD-27 | — |
| REQ-ARC-015 | Architettura / integrazione / CI / carico secondo caso | HCM-04:SV-32; HCM-05:ARCH-VAL-024 | TBD-17, TBD-25, TBD-26, TBD-27 | — |
| REQ-ARC-016 | Architettura / integrazione / CI / carico secondo caso | HCM-02:INT-13; HCM-05:ARCH-VAL-017; HCM-05:ARCH-VAL-018 | TBD-17, TBD-25, TBD-26, TBD-27 | — |
| REQ-ARC-017 | Architettura / integrazione / CI / carico secondo caso | HCM-02:INT-01; HCM-02:INT-14; HCM-03:SC-03-02; HCM-03:SC-03-11; HCM-05:ARCH-VAL-003; HCM-05:ARCH-VAL-004; HCM-05:ARCH-VAL-006; HCM-05:ARCH-VAL-008 | TBD-17, TBD-25, TBD-26, TBD-27 | REQ-VIS-003 |
| REQ-ARC-018 | Architettura / integrazione / CI / carico secondo caso | HCM-03:SC-03-28; HCM-05:ARCH-VAL-019 | TBD-17, TBD-25, TBD-26, TBD-27 | — |
| REQ-ARC-019 | Architettura / integrazione / CI / carico secondo caso | HCM-02:INT-17; HCM-05:ARCH-VAL-001; HCM-05:ARCH-VAL-002; HCM-05:ARCH-VAL-003; HCM-05:ARCH-VAL-004; HCM-05:ARCH-VAL-005; HCM-05:ARCH-VAL-006; HCM-05:ARCH-VAL-007; HCM-05:ARCH-VAL-008; HCM-05:ARCH-VAL-009; HCM-05:ARCH-VAL-010; HCM-05:ARCH-VAL-011; HCM-05:ARCH-VAL-012; HCM-05:ARCH-VAL-013; HCM-05:ARCH-VAL-014; HCM-05:ARCH-VAL-015; HCM-05:ARCH-VAL-016; HCM-05:ARCH-VAL-017; HCM-05:ARCH-VAL-018; HCM-05:ARCH-VAL-019; HCM-05:ARCH-VAL-020; HCM-05:ARCH-VAL-021; HCM-05:ARCH-VAL-022; HCM-05:ARCH-VAL-023; HCM-05:ARCH-VAL-024; HCM-05:ARCH-VAL-025 | TBD-17, TBD-25, TBD-26, TBD-27 | — |
| REQ-ARC-020 | Architettura / integrazione / CI / carico secondo caso | Da collegare in HCM-14; CA presente | TBD-17, TBD-25, TBD-26, TBD-27 | — |
| REQ-SCH-001 | Unità dominio / API / integrazione / E2E se applicabile | HCM-02:INT-03 | TBD-02, TBD-04, TBD-05 | REQ-HUB-028, REQ-HUB-020 |
| REQ-SCH-002 | Unità dominio / API / integrazione / E2E se applicabile | HCM-02:INT-03 | TBD-02, TBD-04, TBD-05 | REQ-OPS-001, REQ-HUB-020, REQ-OPT-014 |
| REQ-SCH-003 | Unità dominio / API / integrazione / E2E se applicabile | HCM-02:INT-03 | TBD-02, TBD-04, TBD-05 | REQ-APP-002, REQ-HUB-021, REQ-HUB-022 |
| REQ-URG-001 | Unità / matematico / benchmark / integrazione | HCM-02:INT-03; HCM-03:SC-03-06 | TBD-01, TBD-02, TBD-08 | REQ-OPT-005, REQ-OPT-006 |
| REQ-URG-002 | Unità / matematico / benchmark / integrazione | HCM-02:INT-03; HCM-03:SC-03-07 | TBD-01, TBD-02, TBD-08 | REQ-HUB-028, REQ-OPT-005, REQ-OPT-014 |
| REQ-COM-001 | API / E2E / offline se applicabile | HCM-02:INT-04; HCM-03:SC-03-12; HCM-04:SV-17 | TBD-03, TBD-10 | REQ-OPS-008, REQ-HUB-003 |
| REQ-COM-002 | API / E2E / offline se applicabile | HCM-02:INT-04; HCM-03:SC-03-12; HCM-03:SC-03-26; HCM-04:SV-17 | TBD-03, TBD-10 | REQ-OPS-008, REQ-HUB-031, REQ-ARC-009 |
| REQ-VIS-001 | Unità dominio / API / integrazione / E2E se applicabile | HCM-02:INT-02; HCM-03:SC-03-10; HCM-03:SC-03-25; HCM-04:SV-12 | TBD-04, TBD-05, TBD-14 | REQ-LIF-001, REQ-HUB-006 |
| REQ-VIS-002 | Unità dominio / API / integrazione / E2E se applicabile | HCM-02:INT-02; HCM-03:SC-03-10; HCM-03:SC-03-25 | TBD-04, TBD-05, TBD-14 | REQ-STA-014, REQ-VEH-008, REQ-OPT-014 |
| REQ-VIS-003 | Unità dominio / API / integrazione / E2E se applicabile | HCM-02:INT-02; HCM-03:SC-03-10; HCM-03:SC-03-25 | TBD-04, TBD-05, TBD-14 | REQ-HUB-006, REQ-ARC-017 |
| REQ-ECO-001 | Unità / matematico / benchmark / integrazione | HCM-02:INT-06; HCM-03:SC-03-09 | TBD-06, TBD-07 | REQ-REQ-003, REQ-OPT-012 |
| REQ-ECO-002 | Unità / matematico / benchmark / integrazione | HCM-02:INT-06; HCM-03:SC-03-09 | TBD-06, TBD-07 | REQ-OPT-003, REQ-OPT-011 |
| REQ-ECO-003 | Unità / matematico / benchmark / integrazione | HCM-02:INT-06; HCM-03:SC-03-09 | TBD-06, TBD-07 | REQ-STA-008, REQ-OPT-003, REQ-OPT-011 |
| REQ-TER-001 | Unità / matematico / benchmark / integrazione | HCM-02:INT-03; HCM-03:SC-03-05 | TBD-08 | REQ-OPT-005, REQ-OPT-006 |
| REQ-TER-002 | Unità / matematico / benchmark / integrazione | HCM-02:INT-03; HCM-03:SC-03-05 | TBD-08 | REQ-LIF-003, REQ-OPT-005 |
| REQ-OFF-001 | Sicurezza positiva/negativa / integrazione / guasto | HCM-02:INT-09; HCM-03:SC-03-14; HCM-03:SC-03-22; HCM-04:SV-18; HCM-04:SV-19; HCM-04:SV-31 | TBD-09, TBD-10 | REQ-APP-011, REQ-SEC-004, REQ-SEC-007 |
| REQ-OFF-002 | Sicurezza positiva/negativa / integrazione / guasto | HCM-02:INT-09; HCM-03:SC-03-22; HCM-04:SV-18; HCM-04:SV-19; HCM-04:SV-31 | TBD-09, TBD-10 | REQ-SEC-006, REQ-SEC-007, REQ-CFG-009 |
| REQ-OFF-003 | Sicurezza positiva/negativa / integrazione / guasto | HCM-02:INT-09; HCM-03:SC-03-22; HCM-04:SV-18; HCM-04:SV-19; HCM-04:SV-31 | TBD-09, TBD-10 | REQ-SEC-004, REQ-SEC-006 |
| REQ-HIS-001 | Sicurezza positiva/negativa / integrazione / guasto | HCM-02:INT-10; HCM-03:SC-03-23; HCM-04:SV-22; HCM-04:SV-23; HCM-04:SV-24; HCM-04:SV-29 | TBD-11, TBD-12, TBD-13 | REQ-CHT-008, REQ-HUB-012, REQ-SEC-009 |
| REQ-HIS-002 | Sicurezza positiva/negativa / integrazione / guasto | HCM-02:INT-10; HCM-03:SC-03-23; HCM-04:SV-22; HCM-04:SV-23; HCM-04:SV-24; HCM-04:SV-29 | TBD-11, TBD-12, TBD-13 | REQ-SEC-008, REQ-SEC-011 |
| REQ-HIS-003 | Sicurezza positiva/negativa / integrazione / guasto | HCM-02:INT-10; HCM-03:SC-03-23; HCM-04:SV-22; HCM-04:SV-23; HCM-04:SV-24; HCM-04:SV-29 | TBD-11, TBD-12, TBD-13 | REQ-SEC-008, REQ-SEC-013 |

### 6.1 Regole trasversali di accettazione

- Per ogni mutazione con effetto sul piano: autorizzazione, ambito, validatore indipendente ove applicabile, rivalidazione transazionale, idempotenza, versione, storico e assenza di modifiche silenti. Un test API positivo non dimostra l'isolamento RLS.
- Per dati e allegati: tenant A/B, sede, attore, autorizzazione negativa, oggetto revocato/scaduto, output esportato e indice di ricerca; verificare anche cache, code, notifiche e log. Per le funzioni non applicabili motivare il caso.
- Per offline e handover: perdita rete, ritrasmissione, revoca, scadenza, conflitto, duplicazione e mancata consegna; non assimilare consegna a lettura o eseguibilità.
- Per solver: hard constraints zero violazioni, orari concordati/stimati/effettivi separati, validazione indipendente, casi sintetici ripetibili; distinguere timeout da infattibilità provata; parametri non fissati senza benchmark.
- Per reporting: accesso non delegabile, conteggi senza duplicazione, valori null e denominatori zero, dati stimati/effettivi, parametri storici, impatto sui job urgenti. Per GPS solo fixture sintetiche fino ai gate applicabili.
- Per esclusioni (ad esempio telefonia integrata o classifiche individuali): verifica negativa dell'assenza della funzionalità e di eventuali percorsi/API che possano aggirare l'esclusione, non creare attività per implementarla.

## 7. Indice verificabile dei rinvii espliciti

Rinvio inverso per documento. Ogni cella indica `REQ → sezione [righe]` e, quando identificato nella stessa riga, l'ID della regola/specifica. Per mantenere il file leggibile sono elencate tutte le sezioni, con la prima riga rappresentativa di ciascuna e il numero di ulteriori righe; le occorrenze complete sono verificabili con ricerca letterale dell'ID sul file corrispondente. Non attribuire a una riga di tracciabilità il valore di prova semantica.

### 7.1 — HCM-03

| REQ | Sezione e riga di riferimento nel file congelato |
|---|---|
| REQ-REQ-001 | §2 r.39 [BR-ORG-007]; §5 r.96 [BR-REQ-002] |
| REQ-REQ-002 | §4 r.81 (+1 righe) [BR-VEH-003, BR-EQP-001]; §5 r.97 [BR-REQ-003]; §6 r.125 [BR-TIM-004] |
| REQ-REQ-003 | §2 r.36 [BR-ORG-004]; §5 r.95 [BR-REQ-001]; §5.1 r.112 [BR-REC-001]; §8.2 r.194 |
| REQ-REQ-004 | §5 r.98 [BR-REQ-004] |
| REQ-REQ-005 | §4 r.86 [BR-EQP-002] |
| REQ-REQ-006 | §2 r.34 [BR-ORG-002]; §8.2 r.194 |
| REQ-REQ-007 | §5 r.96 [BR-REQ-002] |
| REQ-REQ-008 | §5 r.99 [BR-REQ-005] |
| REQ-REQ-009 | §2 r.36 [BR-ORG-004]; §8.2 r.209 [BR-LIF-002]; §10 r.253 [BR-ADM-007] |
| REQ-LIF-001 | §8.2 r.194 (+1 righe) [BR-LIF-001] |
| REQ-LIF-002 | §5 r.99 [BR-REQ-005]; §5.1 r.112 [BR-REC-001]; §8.2 r.208 [BR-LIF-001] |
| REQ-LIF-003 | §5 r.100 [BR-REQ-006]; §7.1 r.145 [BR-PLN-005]; §7.2 r.164 [BR-URG-005]; §8.2 r.195 |
| REQ-LIF-004 | §5 r.101 [BR-REQ-007] |
| REQ-LIF-005 | §5 r.102 [BR-REQ-008] |
| REQ-LIF-006 | §5 r.102 [BR-REQ-008]; §11.2 r.282 |
| REQ-LIF-007 | §2 r.33 [BR-ORG-001] |
| REQ-LIF-008 | §2 r.40 [BR-ORG-008]; §13 r.318 [BR-HIS-001] |
| REQ-STA-001 | §3 r.55 [BR-RES-001] |
| REQ-STA-002 | §2 r.35 [BR-ORG-003] |
| REQ-STA-003 | §3 r.56 [BR-RES-002]; §3.1 r.68 [BR-IMP-001] |
| REQ-STA-004 | §3 r.60 [BR-RES-006]; §9.1 r.241 |
| REQ-STA-005 | §3 r.56 [BR-RES-002] |
| REQ-STA-006 | §3 r.57 (+1 righe) [BR-RES-003, BR-RES-004]; §7.2 r.163 [BR-URG-004] |
| REQ-STA-007 | §3 r.59 [BR-RES-005] |
| REQ-STA-008 | §5.1 r.113 [BR-REC-002] |
| REQ-STA-009 | §3 r.55 [BR-RES-001] |
| REQ-STA-010 | §3 r.60 [BR-RES-006] |
| REQ-STA-011 | §3 r.55 [BR-RES-001] |
| REQ-STA-012 | §3 r.61 [BR-RES-007] |
| REQ-STA-013 | §3 r.58 [BR-RES-004]; §9 r.219 [BR-EXE-003] |
| REQ-STA-014 | §2 r.38 [BR-ORG-006]; §3.1 r.69 (+1 righe) [BR-IMP-002, BR-IMP-003] |
| REQ-STA-015 | §3.1 r.69 [BR-IMP-002] |
| REQ-STA-016 | §3 r.57 [BR-RES-003]; §6 r.126 (+2 righe) [BR-TIM-005, BR-TIM-006, BR-TIM-007] |
| REQ-VEH-002 | §4 r.79 [BR-VEH-001] |
| REQ-VEH-001 | §4 r.79 [BR-VEH-001]; §6 r.128 [BR-TIM-007] |
| REQ-VEH-003 | §4 r.80 (+1 righe) [BR-VEH-002, BR-VEH-003]; §6 r.125 [BR-TIM-004] |
| REQ-VEH-004 | §4 r.80 [BR-VEH-002] |
| REQ-VEH-005 | §4 r.83 [BR-VEH-005]; §9.1 r.241 |
| REQ-VEH-006 | §2 r.39 [BR-ORG-007]; §4 r.85 (+1 righe) [BR-EQP-001, BR-EQP-003] |
| REQ-VEH-007 | §4 r.82 [BR-VEH-004] |
| REQ-VEH-008 | §2 r.38 [BR-ORG-006]; §4 r.83 [BR-VEH-005] |
| REQ-VEH-009 | §4 r.82 (+1 righe) [BR-VEH-004, BR-VEH-006] |
| REQ-OPS-001 | §8.2 r.200; §9 r.219 [BR-EXE-003]; §9.1 r.241 |
| REQ-OPS-002 | §3 r.57 [BR-RES-003]; §6 r.127 [BR-TIM-006] |
| REQ-OPS-003 | §9 r.225 [BR-EXE-009] |
| REQ-OPS-005 | §8.2 r.201; §9 r.220 (+1 righe) [BR-EXE-004, BR-EXE-005] |
| REQ-OPS-006 | §8.2 r.201; §9 r.220 [BR-EXE-004] |
| REQ-OPS-007 | §11.3 r.288 (+1 righe) [BR-OFF-001, BR-OFF-006] |
| REQ-OPS-008 | §8.2 r.210 [BR-LIF-003]; §11.3 r.289 [BR-OFF-002] |
| REQ-OPS-009 | §9 r.217 [BR-EXE-001]; §12 r.301 [BR-GPS-001] |
| REQ-OPS-010 | §12 r.303 [BR-GPS-003] |
| REQ-OPS-011 | §8.2 r.198; §9 r.218 [BR-EXE-002]; §12 r.302 [BR-GPS-002] |
| REQ-OPS-012 | §5 r.106 [BR-REQ-012]; §9 r.224 [BR-EXE-008] |
| REQ-OPS-013 | §9 r.218 [BR-EXE-002] |
| REQ-CHT-001 | §11.1 r.263 [BR-COM-001] |
| REQ-CHT-002 | §11.1 r.263 [BR-COM-001] |
| REQ-CHT-003 | §11.1 r.264 [BR-COM-002] |
| REQ-CHT-004 | §5 r.98 [BR-REQ-004]; §11.1 r.265 [BR-COM-003] |
| REQ-CHT-005 | §11.1 r.266 [BR-COM-004] |
| REQ-CHT-006 | §11.1 r.266 (+1 righe) [BR-COM-004, BR-COM-005] |
| REQ-CHT-007 | §11.1 r.269 [BR-COM-007] |
| REQ-CHT-008 | §11.1 r.269 [BR-COM-007] |
| REQ-CHT-009 | §11.1 r.264 [BR-COM-002] |
| REQ-CHT-010 | §11.1 r.268 [BR-COM-006] |
| REQ-CHT-011 | §11.1 r.268 [BR-COM-006] |
| REQ-CHT-012 | §11.1 r.268 [BR-COM-006] |
| REQ-CHT-013 | §11.2 r.282; §15 r.387 [SC-03-20] |
| REQ-CHT-014 | §2 r.35 [BR-ORG-003]; §11.1 r.263 [BR-COM-001] |
| REQ-CHT-015 | §11.2 r.282; §15 r.387 [SC-03-20] |
| REQ-CHT-016 | §9 r.223 [BR-EXE-007]; §11.1 r.264 [BR-COM-002] |
| REQ-CHT-017 | §11.1 r.270 [BR-COM-008] |
| REQ-CHT-018 | §11.1 r.270 [BR-COM-008]; §11.2 r.282 |
| REQ-CHT-019 | §11.1 r.270 [BR-COM-008] |
| REQ-CHT-020 | §11.1 r.269 [BR-COM-007] |
| REQ-HUB-001 | §10 r.254 [BR-ADM-008]; §11.2 r.282; §12 r.305 [BR-GPS-005] |
| REQ-HUB-002 | §10 r.254 [BR-ADM-008] |
| REQ-HUB-003 | §2 r.36 [BR-ORG-004]; §10 r.247 [BR-ADM-001] |
| REQ-HUB-004 | §10 r.254 [BR-ADM-008] |
| REQ-HUB-005 | §10 r.247 [BR-ADM-001] |
| REQ-HUB-006 | §5 r.100 [BR-REQ-006]; §7.1 r.145 [BR-PLN-005] |
| REQ-HUB-007 | §5.1 r.114 [BR-REC-003] |
| REQ-HUB-008 | §8.2 r.203; §10 r.253 [BR-ADM-007] |
| REQ-HUB-009 | §2 r.36 (+1 righe) [BR-ORG-004, BR-ORG-005]; §7.1 r.144 [BR-PLN-004]; §10 r.247 [BR-ADM-001] |
| REQ-HUB-010 | §10 r.248 [BR-ADM-002] |
| REQ-HUB-011 | §3.1 r.71 [BR-IMP-004]; §10 r.248 [BR-ADM-002] |
| REQ-HUB-012 | §2 r.40 [BR-ORG-008]; §10 r.255 [BR-ADM-009]; §13 r.318 [BR-HIS-001] |
| REQ-HUB-013 | §10 r.255 [BR-ADM-009] |
| REQ-HUB-014 | §10 r.254 [BR-ADM-008] |
| REQ-HUB-015 | §10 r.254 [BR-ADM-008] |
| REQ-HUB-016 | §2 r.34 [BR-ORG-002] |
| REQ-HUB-017 | §2 r.34 [BR-ORG-002] |
| REQ-HUB-018 | §10 r.254 [BR-ADM-008] |
| REQ-HUB-019 | §10 r.249 [BR-ADM-003] |
| REQ-HUB-020 | §10 r.250 [BR-ADM-004] |
| REQ-HUB-021 | §10 r.251 [BR-ADM-005] |
| REQ-HUB-022 | §8.2 r.204; §10 r.252 [BR-ADM-006] |
| REQ-HUB-023 | §8.2 r.202; §9 r.222 [BR-EXE-006]; §9.1 r.241 |
| REQ-HUB-024 | §5.1 r.115 [BR-REC-004]; §8.2 r.203 |
| REQ-HUB-025 | §5 r.103 [BR-REQ-009] |
| REQ-HUB-026 | §5 r.105 [BR-REQ-011] |
| REQ-HUB-027 | §3 r.62 [BR-RES-008] |
| REQ-HUB-028 | §6 r.122 [BR-TIM-001]; §7.1 r.144 [BR-PLN-004]; §7.2 r.162 [BR-URG-003]; §8.2 r.196; §9 r.225 [BR-EXE-009] |
| REQ-HUB-029 | §5 r.105 [BR-REQ-011] |
| REQ-HUB-030 | §5 r.106 [BR-REQ-012]; §9 r.224 [BR-EXE-008] |
| REQ-HUB-031 | §8.2 r.196 (+1 righe) [BR-LIF-003] |
| REQ-HUB-032 | §5 r.104 [BR-REQ-010] |
| REQ-HUB-033 | §5 r.95 [BR-REQ-001] |
| REQ-HUB-034 | §8.2 r.211 [BR-LIF-004] |
| REQ-APP-001 | §9 r.217 [BR-EXE-001] |
| REQ-APP-002 | §8.2 r.198 (+2 righe); §9 r.217 [BR-EXE-001] |
| REQ-APP-003 | §9 r.217 [BR-EXE-001] |
| REQ-APP-004 | §9 r.218 [BR-EXE-002]; §12 r.302 (+1 righe) [BR-GPS-002, BR-GPS-005] |
| REQ-APP-005 | §4 r.86 (+1 righe) [BR-EQP-002, BR-EQP-003] |
| REQ-APP-007 | §9 r.223 [BR-EXE-007] |
| REQ-APP-008 | §11.2 r.282 |
| REQ-APP-010 | §11.3 r.288 (+1 righe) [BR-OFF-001, BR-OFF-006] |
| REQ-OPT-001 | §2 r.37 [BR-ORG-005]; §7.3 r.170 [BR-OPT-001] |
| REQ-OPT-003 | §7.3 r.170 (+1 righe) [BR-OPT-001, BR-OPT-002] |
| REQ-OPT-004 | §7.3 r.173 [BR-OPT-004] |
| REQ-OPT-005 | §6 r.126 [BR-TIM-005]; §7.1 r.141 (+1 righe) [BR-PLN-001, BR-PLN-003]; §7.2 r.156 (+1 righe) [BR-URG-003] |
| REQ-OPT-006 | §7.2 r.156 (+1 righe) [BR-URG-002] |
| REQ-OPT-007 | §6 r.126 [BR-TIM-005] |
| REQ-OPT-008 | §6 r.124 [BR-TIM-003] |
| REQ-OPT-009 | §7.1 r.142 [BR-PLN-002] |
| REQ-OPT-010 | §7.1 r.143 (+1 righe) [BR-PLN-003, BR-PLN-004] |
| REQ-OPT-011 | §5.1 r.113 [BR-REC-002]; §7.3 r.172 [BR-OPT-003] |
| REQ-OPT-012 | §5.1 r.112 (+1 righe) [BR-REC-001, BR-REC-005] |
| REQ-OPT-013 | §6 r.129 [BR-TIM-008]; §7.1 r.141 [BR-PLN-001]; §12 r.305 [BR-GPS-005] |
| REQ-OPT-014 | §7.2 r.163 [BR-URG-004]; §9 r.219 [BR-EXE-003]; §9.1 r.241 |
| REQ-OPT-015 | §7.2 r.164 [BR-URG-005]; §7.3 r.173 [BR-OPT-004]; §8.2 r.195 |
| REQ-OPT-016 | §6 r.129 [BR-TIM-008] |
| REQ-REP-001 | §10 r.255 [BR-ADM-009]; §13 r.316 (+1 righe) [BR-AUT-003, BR-REP-001] |
| REQ-REP-002 | §13 r.321 [BR-REP-002] |
| REQ-REP-003 | §12 r.304 [BR-GPS-004]; §13 r.321 [BR-REP-002] |
| REQ-REP-004 | §13 r.321 [BR-REP-002] |
| REQ-REP-005 | §2 r.39 [BR-ORG-007]; §13 r.321 (+1 righe) [BR-REP-002, BR-REP-003] |
| REQ-REP-006 | §2 r.34 [BR-ORG-002]; §13 r.320 (+1 righe) [BR-REP-001, BR-REP-002] |
| REQ-REP-007 | §13 r.320 (+1 righe) [BR-REP-001, BR-REP-003] |
| REQ-REP-008 | §13 r.322 [BR-REP-003] |
| REQ-REP-009 | §13 r.322 [BR-REP-003] |
| REQ-SEC-001 | §13 r.314 (+1 righe) [BR-AUT-001, BR-AUT-003] |
| REQ-SEC-002 | §13 r.315 (+1 righe) [BR-AUT-002, BR-AUT-003] |
| REQ-SEC-004 | §11.1 r.267 [BR-COM-005] |
| REQ-SEC-005 | §13 r.315 [BR-AUT-002] |
| REQ-SEC-006 | §13 r.315 [BR-AUT-002] |
| REQ-SEC-007 | §11.3 r.292 [BR-OFF-005] |
| REQ-SEC-008 | §12 r.304 [BR-GPS-004]; §13 r.319 [BR-HIS-002] |
| REQ-SEC-009 | §2 r.40 [BR-ORG-008]; §13 r.316 (+1 righe) [BR-AUT-003, BR-HIS-001] |
| REQ-SEC-010 | §12 r.301 (+3 righe) [BR-GPS-001, BR-GPS-002, BR-GPS-004, BR-GPS-006] |
| REQ-SEC-011 | §13 r.317 (+1 righe) [BR-AUT-004, BR-HIS-002] |
| REQ-SEC-016 | §12 r.306 [BR-GPS-006] |
| REQ-CFG-001 | §13 r.314 [BR-AUT-001]; §14 r.330 [BR-CFG-001] |
| REQ-CFG-002 | §8.2 r.211 [BR-LIF-004]; §14 r.331 (+1 righe) [BR-CFG-002, BR-CFG-003] |
| REQ-CFG-003 | §13 r.317 [BR-AUT-004] |
| REQ-CFG-004 | §14 r.331 (+1 righe) [BR-CFG-002, BR-CFG-003] |
| REQ-CFG-005 | §14 r.334 [BR-CFG-005] |
| REQ-CFG-006 | §14 r.334 [BR-CFG-005] |
| REQ-CFG-007 | §14 r.333 [BR-CFG-004] |
| REQ-CFG-008 | §3.1 r.68 [BR-IMP-001] |
| REQ-CFG-009 | §14 r.335 [BR-CFG-006] |
| REQ-CFG-010 | §14 r.330 [BR-CFG-001] |
| REQ-ARC-005 | §2 r.33 [BR-ORG-001]; §13 r.314 [BR-AUT-001] |
| REQ-ARC-009 | §11.3 r.288 (+1 righe) [BR-OFF-001, BR-OFF-006] |
| REQ-ARC-017 | §2 r.37 [BR-ORG-005]; §3.1 r.71 [BR-IMP-004]; §5 r.103 [BR-REQ-009]; §6 r.128 [BR-TIM-007]; §10 r.248 [BR-ADM-002] |
| REQ-ARC-018 | §7.3 r.173 [BR-OPT-004] |
| REQ-SCH-001 | §6 r.123 [BR-TIM-002] |
| REQ-SCH-002 | §6 r.123 [BR-TIM-002] |
| REQ-SCH-003 | §6 r.123 [BR-TIM-002] |
| REQ-URG-001 | §7.2 r.161 (+1 righe) [BR-URG-002, BR-URG-004] |
| REQ-URG-002 | §7.2 r.162 [BR-URG-003] |
| REQ-COM-001 | §11.3 r.290 (+1 righe) [BR-OFF-003, BR-OFF-004] |
| REQ-COM-002 | §8.2 r.196 (+1 righe) [BR-LIF-003]; §11.3 r.290 (+1 righe) [BR-OFF-003, BR-OFF-004] |
| REQ-VIS-001 | §2 r.38 [BR-ORG-006]; §3.1 r.70 [BR-IMP-003]; §8.2 r.197 (+1 righe) [BR-LIF-001] |
| REQ-VIS-002 | §2 r.38 [BR-ORG-006]; §3.1 r.70 [BR-IMP-003]; §4 r.83 [BR-VEH-005]; §8.2 r.197 (+1 righe) [BR-LIF-002]; §14 r.332 [BR-CFG-003] |
| REQ-VIS-003 | §2 r.38 [BR-ORG-006]; §3.1 r.70 [BR-IMP-003]; §8.2 r.197 (+1 righe) [BR-LIF-001] |
| REQ-ECO-001 | §5.1 r.113 [BR-REC-002] |
| REQ-ECO-002 | §5.1 r.113 [BR-REC-002]; §7.3 r.172 [BR-OPT-003] |
| REQ-ECO-003 | §5.1 r.113 [BR-REC-002]; §7.3 r.172 [BR-OPT-003] |
| REQ-TER-001 | §7.2 r.156 (+1 righe) [BR-URG-001] |
| REQ-TER-002 | §7.2 r.160 [BR-URG-001] |
| REQ-OFF-001 | §11.3 r.288 (+1 righe) [BR-OFF-001, BR-OFF-005] |
| REQ-OFF-002 | §11.3 r.292 [BR-OFF-005]; §14 r.335 [BR-CFG-006] |
| REQ-OFF-003 | §11.3 r.292 [BR-OFF-005] |
| REQ-HIS-001 | §11.1 r.269 [BR-COM-007]; §13 r.318 [BR-HIS-001] |
| REQ-HIS-002 | §11.1 r.269 [BR-COM-007]; §13 r.319 [BR-HIS-002] |
| REQ-HIS-003 | §13 r.319 [BR-HIS-002] |
### 7.2 — HCM-04

| REQ | Sezione e riga di riferimento nel file congelato |
|---|---|
| REQ-REQ-001 | §3.3 r.84 [PER-021]; §7.3 r.285 |
| REQ-REQ-002 | §3.5 r.127 [PER-054] |
| REQ-REQ-003 | §3.3 r.85 [PER-022] |
| REQ-REQ-007 | §3.3 r.84 [PER-021] |
| REQ-LIF-003 | §3.3 r.86 [PER-023] |
| REQ-LIF-007 | §2.1 r.45; §12 r.420 [SV-04] |
| REQ-LIF-008 | §8.3 r.330 |
| REQ-STA-001 | §3.3 r.92 [PER-029] |
| REQ-STA-002 | §2.1 r.45; §12 r.421 [SV-05] |
| REQ-STA-003 | §3.3 r.93 [PER-030] |
| REQ-VEH-002 | §3.3 r.94 [PER-031] |
| REQ-OPS-005 | §3.3 r.97 [PER-034] |
| REQ-OPS-007 | §6.2 r.242; §12 r.432 [SV-16] |
| REQ-OPS-009 | §3.3 r.95 [PER-032]; §9.2 r.357 |
| REQ-OPS-010 | §12 r.441 [SV-25] |
| REQ-OPS-012 | §3.3 r.99 (+1 righe) [PER-036, PER-037] |
| REQ-CHT-002 | §3.4 r.110 (+1 righe) [PER-042, PER-043] |
| REQ-CHT-003 | §3.4 r.119 [PER-051]; §7.3 r.285; §9.2 r.357; §12 r.437 [SV-21] |
| REQ-CHT-004 | §3.4 r.112 (+1 righe) [PER-044, PER-045] |
| REQ-CHT-006 | §5.4 r.214 |
| REQ-CHT-007 | §3.4 r.114 [PER-046] |
| REQ-CHT-008 | §3.4 r.118 [PER-050]; §12 r.438 [SV-22] |
| REQ-CHT-010 | §3.4 r.115 (+1 righe) [PER-047, PER-048] |
| REQ-CHT-011 | §3.4 r.117 [PER-049] |
| REQ-CHT-013 | §12 r.442 [SV-26] |
| REQ-CHT-014 | §2.1 r.45; §6.2 r.242; §12 r.421 [SV-05] |
| REQ-CHT-017 | §3.2 r.65 [PER-007] |
| REQ-CHT-020 | §12 r.440 [SV-24] |
| REQ-HUB-002 | §3.3 r.91 [PER-028] |
| REQ-HUB-003 | §3.3 r.87 [PER-024] |
| REQ-HUB-008 | §3.3 r.88 [PER-025] |
| REQ-HUB-009 | §3.3 r.87 [PER-024] |
| REQ-HUB-010 | §3.3 r.103 [PER-040] |
| REQ-HUB-012 | §3.3 r.91 [PER-028]; §7.3 r.285; §8.3 r.330 |
| REQ-HUB-013 | §3.3 r.102 [PER-039] |
| REQ-HUB-016 | §2.1 r.45 |
| REQ-HUB-017 | §2.1 r.45; §3.3 r.104 [PER-041] |
| REQ-HUB-019 | §3.3 r.89 [PER-026]; §12 r.436 [SV-20] |
| REQ-HUB-020 | §3.3 r.89 [PER-026] |
| REQ-HUB-021 | §3.3 r.90 [PER-027] |
| REQ-HUB-023 | §3.3 r.97 [PER-034] |
| REQ-HUB-024 | §3.3 r.88 [PER-025] |
| REQ-HUB-032 | §2.1 r.45; §3.3 r.101 [PER-038] |
| REQ-HUB-033 | §3.3 r.85 [PER-022] |
| REQ-APP-001 | §3.3 r.96 [PER-033] |
| REQ-APP-002 | §3.3 r.97 [PER-034]; §12 r.436 [SV-20] |
| REQ-APP-003 | §3.3 r.91 [PER-028] |
| REQ-APP-004 | §9.2 r.357 |
| REQ-APP-005 | §3.3 r.98 [PER-035] |
| REQ-APP-007 | §3.3 r.99 [PER-036] |
| REQ-APP-008 | §3.3 r.104 [PER-041] |
| REQ-APP-010 | §6.2 r.242 |
| REQ-APP-011 | §5.4 r.214 |
| REQ-OPT-010 | §3.3 r.86 [PER-023] |
| REQ-OPT-013 | §9.2 r.357 |
| REQ-REP-001 | §3.5 r.130 [PER-057]; §7.3 r.285; §12 r.422 [SV-06] |
| REQ-REP-003 | §9.2 r.357 |
| REQ-REP-005 | §3.5 r.131 [PER-058] |
| REQ-REP-006 | §2.1 r.45; §3.5 r.132 [PER-059] |
| REQ-SEC-001 | §2.1 r.45; §3.2 r.73 (+1 righe) [PER-015, PER-019]; §4.1 r.171; §12 r.419 [SV-03]; §13 r.454 |
| REQ-SEC-002 | §3.2 r.62 (+3 righe) [PER-004, PER-005, PER-006, PER-007]; §3.3 r.92 [PER-029]; §5.4 r.214; §12 r.418 (+2 righe) [SV-02, SV-09, SV-12]; §13 r.455 |
| REQ-SEC-003 | §3.2 r.78 [PER-020]; §11.1 r.409; §12 r.426 [SV-10]; §13 r.456 |
| REQ-SEC-004 | §12 r.429 [SV-13]; §13 r.457 |
| REQ-SEC-005 | §3.2 r.66 (+4 righe) [PER-008, PER-009, PER-010, PER-014, PER-020]; §12 r.427 [SV-11]; §13 r.458 |
| REQ-SEC-006 | §3.2 r.69 (+2 righe) [PER-011, PER-012, PER-013]; §13 r.459 |
| REQ-SEC-007 | §3.2 r.76 [PER-018]; §6.2 r.242; §10.3 r.385; §12 r.435 (+1 righe) [SV-19, SV-32]; §13 r.460 |
| REQ-SEC-008 | §3.5 r.136 (+1 righe) [PER-063, PER-066]; §7.3 r.285; §9.2 r.357; §12 r.439 (+1 righe) [SV-23, SV-24]; §13 r.461 |
| REQ-SEC-009 | §3.5 r.133 (+1 righe) [PER-060, PER-064]; §8.3 r.330; §12 r.422 (+1 righe) [SV-06, SV-28]; §13 r.462 |
| REQ-SEC-010 | §3.3 r.95 [PER-032]; §12 r.441 (+1 righe) [SV-25, SV-27]; §13 r.463 |
| REQ-SEC-011 | §3.2 r.74 [PER-016]; §3.5 r.134 (+1 righe) [PER-061, PER-062]; §12 r.423 [SV-07]; §13 r.464 |
| REQ-SEC-012 | §13 r.465 |
| REQ-SEC-013 | §3.5 r.138 [PER-065]; §12 r.445 [SV-29]; §13 r.466 |
| REQ-SEC-014 | §12 r.446 [SV-30]; §13 r.467 |
| REQ-SEC-015 | §13 r.468 |
| REQ-SEC-016 | §12 r.442 [SV-26]; §13 r.469 |
| REQ-CFG-001 | §2.1 r.45; §3.2 r.59 (+1 righe) [PER-001, PER-003]; §12 r.417 [SV-01]; §13 r.474 |
| REQ-CFG-002 | §3.5 r.125 (+2 righe) [PER-052, PER-053, PER-066] |
| REQ-CFG-003 | §3.2 r.75 (+1 righe) [PER-017, PER-019]; §3.5 r.127 (+1 righe) [PER-054, PER-055]; §12 r.424 [SV-08] |
| REQ-CFG-005 | §3.5 r.129 [PER-056] |
| REQ-CFG-008 | §3.5 r.128 [PER-055] |
| REQ-CFG-009 | §3.2 r.60 [PER-002]; §4.1 r.171; §6.2 r.242; §12 r.447 [SV-31] |
| REQ-ARC-005 | §2.1 r.45; §4.1 r.171; §10.3 r.385; §12 r.417 (+3 righe) [SV-01, SV-04, SV-14, SV-15]; §13 r.474 |
| REQ-ARC-008 | §9.2 r.357 |
| REQ-ARC-009 | §6.2 r.242; §12 r.432 [SV-16] |
| REQ-ARC-010 | §3.4 r.119 [PER-051]; §12 r.437 [SV-21] |
| REQ-ARC-012 | §8.3 r.330 |
| REQ-ARC-014 | §11.1 r.409 |
| REQ-ARC-015 | §12 r.448 [SV-32] |
| REQ-COM-001 | §6.2 r.242; §12 r.433 [SV-17]; §13 r.470 [CON-02] |
| REQ-COM-002 | §3.3 r.87 [PER-024] |
| REQ-VIS-001 | §12 r.428 [SV-12] |
| REQ-OFF-001 | §5.4 r.214; §6.2 r.242; §12 r.434 [SV-18]; §13 r.471 [CON-06] |
| REQ-OFF-002 | §12 r.447 [SV-31] |
| REQ-HIS-001 | §3.4 r.118 [PER-050]; §3.5 r.137 [PER-064]; §7.3 r.285; §8.3 r.330; §12 r.438 [SV-22]; §13 r.472 [CON-07] |
| REQ-HIS-002 | §3.5 r.136 [PER-063]; §10.3 r.385 |
| REQ-HIS-003 | §12 r.439 [SV-23] |
### 7.3 — HCM-05

| REQ | Sezione e riga di riferimento nel file congelato |
|---|---|
| REQ-OPS-007 | §2 r.25 |
| REQ-OPS-009 | §2 r.28 |
| REQ-HUB-003 | §2 r.24 |
| REQ-HUB-016 | §2 r.26 |
| REQ-OPT-001 | §2 r.23 |
| REQ-OPT-004 | §2 r.23 |
| REQ-REP-009 | §2 r.29 |
| REQ-SEC-001 | §2 r.26 |
| REQ-SEC-010 | §2 r.28 |
| REQ-ARC-001 | §2 r.23 (+1 righe); §19 r.418 |
| REQ-ARC-002 | §19 r.419 |
| REQ-ARC-003 | §19 r.420 |
| REQ-ARC-004 | §19 r.421 |
| REQ-ARC-005 | §2 r.26; §19 r.422 |
| REQ-ARC-006 | §19 r.423 |
| REQ-ARC-007 | §2 r.29; §19 r.424 |
| REQ-ARC-008 | §19 r.425 |
| REQ-ARC-009 | §2 r.25; §19 r.426 |
| REQ-ARC-010 | §19 r.427 |
| REQ-ARC-011 | §19 r.428 |
| REQ-ARC-012 | §19 r.429 |
| REQ-ARC-013 | §2 r.27; §19 r.430 |
| REQ-ARC-014 | §19 r.431 |
| REQ-ARC-015 | §19 r.432 |
| REQ-ARC-016 | §2 r.30; §19 r.433 |
| REQ-ARC-017 | §2 r.30; §19 r.434 |
| REQ-ARC-018 | §2 r.23; §19 r.435 |
| REQ-ARC-019 | §2 r.27; §18 r.412; §19 r.436 |
| REQ-ARC-020 | §19 r.437 |
| REQ-URG-002 | §2 r.24 |
| REQ-VIS-003 | §2 r.24 |
| REQ-OFF-001 | §2 r.25 |
### 7.4 — HCM-06

| REQ | Sezione e riga di riferimento nel file congelato |
|---|---|
| REQ-LIF-002 | §6.3 r.135; §10 r.289 |
| REQ-STA-001 | §6.3 r.135 |
| REQ-STA-002 | §2 r.23 [MAT-001] |
| REQ-STA-004 | §11 r.309 |
| REQ-STA-005 | §6.3 r.141 |
| REQ-STA-006 | §6.3 r.141 |
| REQ-STA-011 | §6.3 r.135 |
| REQ-STA-012 | §11 r.309 |
| REQ-STA-014 | §11 r.309 |
| REQ-STA-016 | §6.3 r.141; §6.4 r.170 |
| REQ-VEH-001 | §6.3 r.141 |
| REQ-VEH-003 | §6.3 r.135 |
| REQ-VEH-004 | §6.3 r.143 [MAT-009] |
| REQ-VEH-005 | §11 r.309 |
| REQ-VEH-006 | §6.3 r.149 |
| REQ-VEH-007 | §6.3 r.143 [MAT-009] |
| REQ-VEH-008 | §11 r.309 |
| REQ-VEH-009 | §6.3 r.143 [MAT-009] |
| REQ-OPS-001 | §11 r.309 |
| REQ-OPS-002 | §6.4 r.170 |
| REQ-OPS-005 | §11 r.309 |
| REQ-OPS-009 | §5 r.98 [MAT-006] |
| REQ-OPS-010 | §5 r.98 [MAT-006] |
| REQ-HUB-006 | §6.3 r.151 [MAT-011] |
| REQ-HUB-008 | §11 r.309 |
| REQ-HUB-009 | §8 r.246 |
| REQ-HUB-011 | §8 r.246; §13 r.352 [MAT-028] |
| REQ-HUB-016 | §2 r.23 [MAT-001] |
| REQ-HUB-023 | §11 r.309 |
| REQ-HUB-028 | §4 r.85 [MAT-003]; §6.3 r.151 [MAT-011]; §9 r.283 [MAT-020] |
| REQ-HUB-031 | §13 r.352 [MAT-028] |
| REQ-HUB-032 | §2 r.23 [MAT-001] |
| REQ-HUB-034 | §11 r.309 |
| REQ-APP-005 | §6.3 r.149 |
| REQ-OPT-001 | §7 r.184; §17 r.431 |
| REQ-OPT-002 | §17 r.432 |
| REQ-OPT-003 | §7 r.184; §17 r.433 |
| REQ-OPT-004 | §17 r.434 |
| REQ-OPT-005 | §8 r.246; §9 r.259; §17 r.435 |
| REQ-OPT-006 | §9 r.279; §17 r.436 |
| REQ-OPT-007 | §5 r.96; §17 r.437 |
| REQ-OPT-008 | §3.3 r.77; §17 r.438 |
| REQ-OPT-009 | §7 r.204; §8 r.246; §17 r.439 |
| REQ-OPT-010 | §8 r.246; §17 r.440 |
| REQ-OPT-011 | §7 r.212; §10 r.289; §17 r.441 |
| REQ-OPT-012 | §10 r.289; §17 r.442 |
| REQ-OPT-013 | §5 r.96; §17 r.443 |
| REQ-OPT-014 | §7 r.204; §11 r.309; §17 r.444 |
| REQ-OPT-015 | §7 r.204; §12 r.332; §13 r.350; §17 r.445 |
| REQ-OPT-016 | §5 r.98 [MAT-006]; §13 r.350; §17 r.446 |
| REQ-SEC-010 | §5 r.98 [MAT-006] |
| REQ-ARC-005 | §2 r.23 [MAT-001] |
| REQ-ARC-006 | §12 r.317 [MAT-025] |
| REQ-ARC-007 | §12 r.332 |
| REQ-ARC-017 | §6.3 r.141; §13 r.352 [MAT-028] |
| REQ-ARC-018 | §12 r.317 [MAT-025]; §13 r.350; §17 r.447 |
| REQ-ARC-019 | §15 r.403; §17 r.448 |
| REQ-ARC-020 | §15 r.403 |
| REQ-SCH-001 | §4 r.85 [MAT-003] |
| REQ-SCH-002 | §4 r.85 [MAT-003] |
| REQ-SCH-003 | §4 r.85 [MAT-003] |
| REQ-URG-001 | §9 r.279 |
| REQ-URG-002 | §9 r.279 |
| REQ-COM-001 | §4 r.87 [MAT-004]; §9 r.283 [MAT-020] |
| REQ-COM-002 | §4 r.87 [MAT-004]; §9 r.283 [MAT-020]; §13 r.352 [MAT-028] |
| REQ-VIS-001 | §4 r.87 [MAT-004] |
| REQ-VIS-002 | §4 r.87 [MAT-004] |
| REQ-VIS-003 | §4 r.87 [MAT-004]; §6.3 r.151 [MAT-011] |
| REQ-ECO-001 | §7 r.212 |
| REQ-ECO-002 | §7 r.212 |
| REQ-ECO-003 | §7 r.212 |
| REQ-TER-001 | §9 r.259 |
| REQ-TER-002 | §9 r.259 |
### 7.5 — HCM-07

| REQ | Sezione e riga di riferimento nel file congelato |
|---|---|
| REQ-REQ-001 | §6 r.116 |
| REQ-REQ-002 | §4 r.73 |
| REQ-REQ-003 | §6 r.116 |
| REQ-REQ-004 | §6 r.116 |
| REQ-REQ-005 | §8 r.149 [DAT-011] |
| REQ-REQ-006 | §6 r.116 |
| REQ-REQ-007 | §6 r.116 |
| REQ-REQ-008 | §6 r.116 |
| REQ-LIF-001 | §6 r.116 |
| REQ-LIF-002 | §6 r.116 |
| REQ-LIF-003 | §10 r.209 |
| REQ-LIF-004 | §10 r.209 |
| REQ-LIF-005 | §6 r.116 |
| REQ-LIF-006 | §12 r.276 |
| REQ-STA-001 | §7 r.134 |
| REQ-STA-002 | §7 r.134 |
| REQ-STA-003 | §7 r.134 |
| REQ-STA-004 | §7 r.134 |
| REQ-STA-005 | §7 r.134 |
| REQ-STA-006 | §7 r.134 |
| REQ-STA-007 | §7 r.134 |
| REQ-STA-011 | §7 r.134 |
| REQ-STA-012 | §7 r.134 |
| REQ-STA-013 | §7 r.134 |
| REQ-STA-014 | §7 r.134 |
| REQ-STA-015 | §7 r.134 |
| REQ-STA-016 | §7 r.134; §9.2 r.188 |
| REQ-VEH-002 | §8 r.149 [DAT-011] |
| REQ-VEH-001 | §8 r.149 [DAT-011] |
| REQ-VEH-003 | §8 r.149 [DAT-011]; §9.2 r.188 |
| REQ-VEH-004 | §8 r.149 [DAT-011]; §9.2 r.188 |
| REQ-VEH-005 | §8 r.149 [DAT-011] |
| REQ-VEH-006 | §8 r.149 [DAT-011] |
| REQ-VEH-007 | §8 r.149 [DAT-011] |
| REQ-VEH-008 | §8 r.149 [DAT-011] |
| REQ-VEH-009 | §8 r.149 [DAT-011] |
| REQ-OPS-001 | §11.1 r.242 |
| REQ-OPS-005 | §11.1 r.242 |
| REQ-OPS-006 | §11.1 r.242 |
| REQ-OPS-007 | §12 r.276 |
| REQ-OPS-008 | §12 r.276 |
| REQ-OPS-009 | §10 r.209 |
| REQ-OPS-010 | §10 r.209 |
| REQ-OPS-011 | §11.1 r.242 |
| REQ-OPS-012 | §6 r.116 |
| REQ-CHT-001 | §12 r.276 |
| REQ-CHT-002 | §12 r.276 |
| REQ-CHT-003 | §12 r.276 |
| REQ-CHT-004 | §12 r.276 |
| REQ-CHT-005 | §12 r.276 |
| REQ-CHT-006 | §12 r.276 |
| REQ-CHT-007 | §12 r.276 |
| REQ-CHT-008 | §12 r.276 |
| REQ-CHT-009 | §12 r.276 |
| REQ-CHT-010 | §12 r.276 |
| REQ-CHT-011 | §12 r.276 |
| REQ-CHT-012 | §12 r.276 |
| REQ-CHT-013 | §12 r.276 |
| REQ-CHT-014 | §12 r.276 |
| REQ-CHT-015 | §12 r.276 |
| REQ-CHT-016 | §12 r.276 |
| REQ-CHT-017 | §12 r.276 |
| REQ-CHT-018 | §12 r.276 |
| REQ-CHT-019 | §12 r.276 |
| REQ-CHT-020 | §12 r.276 |
| REQ-HUB-001 | §13 r.295 |
| REQ-HUB-002 | §13 r.295 |
| REQ-HUB-003 | §9.2 r.188 |
| REQ-HUB-006 | §9.2 r.188 |
| REQ-HUB-007 | §6 r.116 |
| REQ-HUB-008 | §9.2 r.188; §11.1 r.242 |
| REQ-HUB-009 | §9.2 r.188 |
| REQ-HUB-010 | §13 r.295 |
| REQ-HUB-011 | §9.2 r.188; §13 r.295 |
| REQ-HUB-012 | §11.1 r.242 |
| REQ-HUB-013 | §13 r.295 |
| REQ-HUB-014 | §13 r.295 |
| REQ-HUB-015 | §13 r.295 |
| REQ-HUB-016 | §13 r.295 |
| REQ-HUB-017 | §12 r.276 |
| REQ-HUB-019 | §9.2 r.188; §11.1 r.242 |
| REQ-HUB-020 | §9.2 r.188; §11.1 r.242 |
| REQ-HUB-021 | §11.1 r.242 |
| REQ-HUB-022 | §11.1 r.242 |
| REQ-HUB-023 | §11.1 r.242 |
| REQ-HUB-024 | §6 r.116 |
| REQ-HUB-025 | §6 r.116 |
| REQ-HUB-026 | §6 r.116 |
| REQ-HUB-028 | §9.2 r.188 |
| REQ-HUB-029 | §6 r.116 |
| REQ-HUB-030 | §6 r.116 |
| REQ-HUB-031 | §9.2 r.188 |
| REQ-HUB-032 | §6 r.116 |
| REQ-APP-002 | §11.1 r.242 |
| REQ-APP-005 | §8 r.149 [DAT-011] |
| REQ-APP-008 | §12 r.276 |
| REQ-APP-009 | §12 r.276 |
| REQ-APP-010 | §12 r.276 |
| REQ-APP-011 | §12 r.276 |
| REQ-APP-012 | §13 r.295 |
| REQ-OPT-001 | §10 r.209 |
| REQ-OPT-003 | §10 r.209 |
| REQ-OPT-004 | §10 r.209 |
| REQ-OPT-005 | §10 r.209 |
| REQ-OPT-006 | §10 r.209 |
| REQ-OPT-007 | §10 r.209 |
| REQ-OPT-008 | §10 r.209 |
| REQ-OPT-009 | §10 r.209 |
| REQ-OPT-010 | §10 r.209 |
| REQ-OPT-011 | §10 r.209 |
| REQ-OPT-012 | §6 r.116; §10 r.209 |
| REQ-OPT-013 | §10 r.209 |
| REQ-OPT-014 | §10 r.209 |
| REQ-OPT-015 | §10 r.209 |
| REQ-OPT-016 | §10 r.209 |
| REQ-REP-001 | §13 r.295 |
| REQ-REP-002 | §13 r.295 |
| REQ-REP-003 | §13 r.295 |
| REQ-REP-004 | §13 r.295 |
| REQ-REP-005 | §13 r.295 |
| REQ-REP-006 | §13 r.295 |
| REQ-REP-007 | §13 r.295 |
| REQ-REP-008 | §13 r.295 |
| REQ-REP-009 | §13 r.295 |
| REQ-SEC-001 | §5 r.95 |
| REQ-SEC-002 | §5 r.95 |
| REQ-SEC-003 | §5 r.95 |
| REQ-SEC-004 | §5 r.95 |
| REQ-SEC-005 | §5 r.95 |
| REQ-SEC-006 | §5 r.95 |
| REQ-SEC-007 | §5 r.95 |
| REQ-SEC-008 | §14 r.315 [DAT-018] |
| REQ-SEC-009 | §14 r.313 [DAT-017] |
| REQ-SEC-010 | §10 r.209 |
| REQ-SEC-011 | §5 r.95; §14 r.313 (+1 righe) [DAT-017, DAT-018] |
| REQ-SEC-012 | §14 r.313 [DAT-017] |
| REQ-SEC-013 | §16 r.409 [DAT-022] |
| REQ-SEC-014 | §16 r.409 [DAT-022] |
| REQ-SEC-016 | §16 r.409 [DAT-022] |
| REQ-CFG-001 | §4 r.73 |
| REQ-CFG-002 | §4 r.73 |
| REQ-CFG-003 | §4 r.73 |
| REQ-CFG-004 | §4 r.73 |
| REQ-CFG-005 | §4 r.73 |
| REQ-CFG-006 | §4 r.73 |
| REQ-CFG-007 | §4 r.73 |
| REQ-CFG-008 | §4 r.73; §7 r.134 |
| REQ-CFG-009 | §4 r.73 |
| REQ-CFG-010 | §4 r.73 |
| REQ-ARC-002 | §17 r.430 [DAT-024] |
| REQ-ARC-005 | §5 r.95; §16 r.409 [DAT-022]; §19.2 r.512 |
| REQ-ARC-007 | §14 r.313 [DAT-017]; §19.2 r.512 |
| REQ-ARC-008 | §12 r.276; §14 r.313 [DAT-017] |
| REQ-ARC-009 | §12 r.276; §19.2 r.512 |
| REQ-ARC-010 | §12 r.276; §19.2 r.512 |
| REQ-ARC-011 | §17 r.430 [DAT-024] |
| REQ-ARC-013 | §17 r.430 [DAT-024] |
| REQ-ARC-014 | §17 r.430 [DAT-024] |
| REQ-ARC-016 | §14 r.313 [DAT-017] |
| REQ-ARC-017 | §9.2 r.188; §14 r.313 [DAT-017]; §16 r.409 [DAT-022]; §17 r.430 [DAT-024]; §19.2 r.512 |
| REQ-ARC-019 | §17 r.430 [DAT-024]; §19.2 r.512 |
| REQ-SCH-001 | §9.2 r.188 |
| REQ-SCH-002 | §9.2 r.188 |
| REQ-SCH-003 | §9.2 r.188 |
| REQ-URG-001 | §10 r.209 |
| REQ-URG-002 | §10 r.209 |
| REQ-COM-001 | §9.2 r.188 |
| REQ-COM-002 | §9.2 r.188 |
| REQ-VIS-001 | §9.2 r.188 |
| REQ-VIS-002 | §9.2 r.188 |
| REQ-VIS-003 | §9.2 r.188 |
| REQ-ECO-001 | §10 r.209 |
| REQ-ECO-002 | §10 r.209 |
| REQ-ECO-003 | §10 r.209 |
| REQ-TER-001 | §10 r.209 |
| REQ-TER-002 | §10 r.209 |
| REQ-OFF-001 | §5 r.95 |
| REQ-OFF-002 | §5 r.95 |
| REQ-OFF-003 | §5 r.95 |
| REQ-HIS-001 | §11.1 r.242; §14 r.315 [DAT-018] |
| REQ-HIS-002 | §11.1 r.242; §14 r.315 [DAT-018] |
| REQ-HIS-003 | §11.1 r.242; §14 r.315 [DAT-018] |
### 7.6 — HCM-08

| REQ | Sezione e riga di riferimento nel file congelato |
|---|---|
| REQ-REQ-001 | §5 r.164 |
| REQ-REQ-002 | §5 r.164 |
| REQ-REQ-003 | §5 r.164 |
| REQ-REQ-004 | §5 r.164 |
| REQ-REQ-005 | §8 r.345 |
| REQ-REQ-006 | §5 r.164 |
| REQ-REQ-007 | §5 r.164 |
| REQ-REQ-008 | §5 r.164 |
| REQ-LIF-001 | §5 r.164 |
| REQ-LIF-002 | §5 r.164 |
| REQ-LIF-004 | §5 r.164 |
| REQ-LIF-006 | §7 r.276; §11 r.438 |
| REQ-STA-001 | §4 r.140 |
| REQ-STA-002 | §4 r.140 |
| REQ-STA-003 | §4 r.140; §13.4 r.504 [API-031] |
| REQ-STA-004 | §6 r.239 |
| REQ-STA-005 | §4 r.140 |
| REQ-STA-010 | §6 r.239 |
| REQ-STA-012 | §8 r.345 |
| REQ-STA-013 | §6 r.239 |
| REQ-STA-014 | §4 r.140 |
| REQ-STA-015 | §4 r.140 |
| REQ-STA-016 | §6 r.239 |
| REQ-VEH-002 | §4 r.140 |
| REQ-VEH-001 | §6 r.239 |
| REQ-VEH-003 | §6 r.239 |
| REQ-VEH-004 | §6 r.239 |
| REQ-VEH-005 | §6 r.239 |
| REQ-VEH-006 | §4 r.140 |
| REQ-VEH-007 | §6 r.239 |
| REQ-VEH-008 | §4 r.140 |
| REQ-VEH-009 | §6 r.239 |
| REQ-OPS-001 | §8 r.345 |
| REQ-OPS-002 | §8 r.345 |
| REQ-OPS-003 | §8 r.345 |
| REQ-OPS-005 | §8 r.345 |
| REQ-OPS-006 | §8 r.345 |
| REQ-OPS-007 | §8 r.345 |
| REQ-OPS-008 | §8 r.345 |
| REQ-OPS-009 | §13.2 r.492 |
| REQ-OPS-010 | §13.2 r.492 |
| REQ-OPS-011 | §8 r.345; §13.1 r.475 |
| REQ-OPS-012 | §5 r.164; §8 r.345; §13.1 r.475 |
| REQ-OPS-013 | §8 r.345; §13.1 r.475 |
| REQ-CHT-001 | §9 r.378 |
| REQ-CHT-002 | §9 r.378 |
| REQ-CHT-003 | §9 r.378; §10 r.392 |
| REQ-CHT-004 | §9 r.378 |
| REQ-CHT-005 | §9 r.378 |
| REQ-CHT-006 | §9 r.378 |
| REQ-CHT-007 | §9 r.378 |
| REQ-CHT-008 | §9 r.378; §10 r.392 |
| REQ-CHT-009 | §9 r.378 |
| REQ-CHT-010 | §9 r.378 |
| REQ-CHT-011 | §9 r.378 |
| REQ-CHT-012 | §9 r.378 |
| REQ-CHT-013 | §9 r.378; §11 r.438; §13.3 r.496 [API-028] |
| REQ-CHT-014 | §9 r.378 |
| REQ-CHT-015 | §9 r.378; §13.3 r.496 [API-028] |
| REQ-CHT-016 | §9 r.378; §13.4 r.504 [API-031] |
| REQ-CHT-017 | §9 r.378 |
| REQ-CHT-018 | §9 r.378 |
| REQ-CHT-019 | §9 r.378 |
| REQ-CHT-020 | §9 r.378; §10 r.392 |
| REQ-HUB-001 | §7 r.276 |
| REQ-HUB-002 | §7 r.276 |
| REQ-HUB-003 | §6 r.239 |
| REQ-HUB-004 | §7 r.276 |
| REQ-HUB-005 | §7 r.276 |
| REQ-HUB-006 | §6 r.239 |
| REQ-HUB-007 | §5 r.164 |
| REQ-HUB-008 | §6 r.239 |
| REQ-HUB-009 | §6 r.239 |
| REQ-HUB-010 | §2 r.40 [API-005]; §7 r.276 |
| REQ-HUB-011 | §2 r.40 [API-005]; §7 r.276 |
| REQ-HUB-012 | §7 r.276 |
| REQ-HUB-013 | §7 r.276 |
| REQ-HUB-014 | §7 r.276 |
| REQ-HUB-015 | §7 r.276 |
| REQ-HUB-016 | §7 r.276 |
| REQ-HUB-017 | §7 r.276 |
| REQ-HUB-018 | §7 r.276 |
| REQ-HUB-019 | §6 r.239 |
| REQ-HUB-020 | §6 r.239 |
| REQ-HUB-021 | §6 r.239 |
| REQ-HUB-022 | §6 r.239 |
| REQ-HUB-023 | §8 r.345 |
| REQ-HUB-024 | §5 r.164 |
| REQ-HUB-025 | §5 r.164 |
| REQ-HUB-026 | §5 r.164 |
| REQ-HUB-028 | §6 r.239 |
| REQ-HUB-029 | §5 r.164 |
| REQ-HUB-030 | §5 r.164 |
| REQ-HUB-031 | §6 r.239; §11 r.438 |
| REQ-HUB-032 | §5 r.164 |
| REQ-HUB-033 | §5 r.164; §13.4 r.504 [API-031] |
| REQ-HUB-034 | §6 r.239; §11 r.438 |
| REQ-APP-001 | §8 r.345 |
| REQ-APP-002 | §8 r.345 |
| REQ-APP-003 | §8 r.345 |
| REQ-APP-004 | §8 r.345; §13.1 r.475 |
| REQ-APP-005 | §8 r.345 |
| REQ-APP-006 | §8 r.345 |
| REQ-APP-007 | §8 r.345 |
| REQ-APP-008 | §8 r.345; §13.3 r.496 [API-028] |
| REQ-APP-009 | §8 r.345 |
| REQ-APP-010 | §8 r.345 |
| REQ-APP-011 | §3 r.84; §8 r.345 |
| REQ-APP-012 | §7 r.276 |
| REQ-OPT-001 | §6 r.239 |
| REQ-OPT-003 | §6 r.239 |
| REQ-OPT-004 | §6 r.239 |
| REQ-OPT-005 | §6 r.239 |
| REQ-OPT-006 | §6 r.239 |
| REQ-OPT-007 | §6 r.239; §13.1 r.475 |
| REQ-OPT-008 | §6 r.239 |
| REQ-OPT-009 | §6 r.239 |
| REQ-OPT-010 | §6 r.239 |
| REQ-OPT-011 | §6 r.239 |
| REQ-OPT-012 | §5 r.164 |
| REQ-OPT-013 | §6 r.239; §13.1 r.475 |
| REQ-OPT-014 | §6 r.239; §13.1 r.475 |
| REQ-OPT-015 | §6 r.239 |
| REQ-OPT-016 | §6 r.239; §13.1 r.475; §14 r.525 |
| REQ-REP-001 | §7 r.276 |
| REQ-REP-002 | §7 r.276 |
| REQ-REP-003 | §7 r.276; §13.2 r.492 |
| REQ-REP-004 | §7 r.276 |
| REQ-REP-005 | §7 r.276 |
| REQ-REP-006 | §7 r.276 |
| REQ-REP-007 | §7 r.276 |
| REQ-REP-008 | §7 r.276 |
| REQ-REP-009 | §7 r.276 |
| REQ-SEC-001 | §3 r.84; §12 r.454 |
| REQ-SEC-002 | §3 r.84; §4 r.140; §13.3 r.498 [API-029] |
| REQ-SEC-003 | §3 r.84 |
| REQ-SEC-004 | §3 r.84 |
| REQ-SEC-005 | §3 r.84; §13.3 r.498 [API-029] |
| REQ-SEC-006 | §3 r.84 |
| REQ-SEC-007 | §3 r.84 |
| REQ-SEC-008 | §10 r.392; §12 r.454 |
| REQ-SEC-009 | §12 r.454 |
| REQ-SEC-010 | §13.2 r.492 |
| REQ-SEC-011 | §10 r.392; §12 r.454 |
| REQ-SEC-012 | §12 r.454 |
| REQ-SEC-013 | §12 r.454; §13.3 r.500 [API-030]; §14 r.525 |
| REQ-SEC-014 | §13.3 r.500 [API-030] |
| REQ-SEC-015 | §14 r.525 |
| REQ-SEC-016 | §13.1 r.475; §13.3 r.500 [API-030] |
| REQ-CFG-001 | §4 r.140 |
| REQ-CFG-002 | §4 r.140 |
| REQ-CFG-003 | §4 r.140 |
| REQ-CFG-004 | §4 r.140 |
| REQ-CFG-005 | §4 r.140 |
| REQ-CFG-006 | §4 r.140 |
| REQ-CFG-007 | §4 r.140 |
| REQ-CFG-008 | §4 r.140; §13.4 r.504 [API-031] |
| REQ-CFG-009 | §4 r.140; §14 r.525 |
| REQ-CFG-010 | §4 r.140 |
| REQ-ARC-005 | §2 r.40 [API-005] |
| REQ-ARC-007 | §11 r.438; §14 r.525 |
| REQ-ARC-008 | §11 r.438; §13.3 r.496 [API-028]; §14 r.525 |
| REQ-ARC-009 | §8 r.345; §11 r.438 |
| REQ-ARC-010 | §10 r.392; §13.3 r.500 [API-030] |
| REQ-ARC-011 | §11 r.438; §14 r.525 |
| REQ-ARC-012 | §14 r.525 |
| REQ-ARC-014 | §14 r.525 |
| REQ-ARC-015 | §14 r.525 |
| REQ-ARC-016 | §13.2 r.492; §13.3 r.498 (+1 righe) [API-029, API-030]; §13.4 r.504 [API-031]; §14 r.525 |
| REQ-ARC-017 | §2 r.40 [API-005]; §11 r.438 |
| REQ-SCH-001 | §6 r.239 |
| REQ-SCH-002 | §6 r.239 |
| REQ-SCH-003 | §6 r.239 |
| REQ-URG-001 | §6 r.239 |
| REQ-URG-002 | §6 r.239 |
| REQ-COM-001 | §6 r.239 |
| REQ-COM-002 | §6 r.239 |
| REQ-VIS-001 | §2 r.40 [API-005]; §6 r.239 |
| REQ-VIS-002 | §2 r.40 [API-005]; §6 r.239 |
| REQ-VIS-003 | §6 r.239 |
| REQ-ECO-001 | §6 r.239 |
| REQ-ECO-002 | §6 r.239 |
| REQ-ECO-003 | §6 r.239 |
| REQ-TER-001 | §6 r.239 |
| REQ-TER-002 | §6 r.239 |
| REQ-OFF-001 | §8 r.345 |
| REQ-OFF-002 | §8 r.345 |
| REQ-OFF-003 | §8 r.345 |
| REQ-HIS-001 | §10 r.392; §12 r.454 |
| REQ-HIS-002 | §10 r.392; §12 r.454 |
| REQ-HIS-003 | §10 r.392; §12 r.454 |
### 7.7 — HCM-09

| REQ | Sezione e riga di riferimento nel file congelato |
|---|---|
| REQ-REQ-001 | §2 r.27 [UI-PR-05]; §15.1 r.639 |
| REQ-REQ-002 | §15.1 r.639 |
| REQ-REQ-003 | §15.1 r.639 |
| REQ-REQ-004 | §15.1 r.639 |
| REQ-REQ-005 | §15.1 r.639 |
| REQ-REQ-006 | §15.1 r.639 |
| REQ-REQ-007 | §15.1 r.639 |
| REQ-REQ-008 | §15.1 r.639 |
| REQ-REQ-009 | §15.1 r.639 |
| REQ-LIF-001 | §15.1 r.640 |
| REQ-LIF-002 | §15.1 r.640 |
| REQ-LIF-003 | §15.1 r.640 |
| REQ-LIF-004 | §15.1 r.640 |
| REQ-LIF-005 | §15.1 r.640 |
| REQ-LIF-006 | §15.1 r.640 |
| REQ-LIF-007 | §15.1 r.640 |
| REQ-LIF-008 | §15.1 r.640 |
| REQ-STA-001 | §15.1 r.641 |
| REQ-STA-002 | §2 r.19 [UI-PR-01]; §15.1 r.641 |
| REQ-STA-003 | §15.1 r.641 |
| REQ-STA-004 | §15.1 r.641 |
| REQ-STA-005 | §15.1 r.641 |
| REQ-STA-006 | §15.1 r.641 |
| REQ-STA-007 | §15.1 r.641 |
| REQ-STA-008 | §15.1 r.641 |
| REQ-STA-009 | §15.1 r.641 |
| REQ-STA-010 | §15.1 r.641 |
| REQ-STA-011 | §15.1 r.641 |
| REQ-STA-012 | §15.1 r.641 |
| REQ-STA-013 | §15.1 r.641 |
| REQ-STA-014 | §15.1 r.641 |
| REQ-STA-015 | §15.1 r.641 |
| REQ-STA-016 | §15.1 r.641 |
| REQ-VEH-002 | §15.1 r.642 |
| REQ-VEH-001 | §15.1 r.642 |
| REQ-VEH-003 | §15.1 r.642 |
| REQ-VEH-004 | §15.1 r.642 |
| REQ-VEH-005 | §15.1 r.642 |
| REQ-VEH-006 | §15.1 r.642 |
| REQ-VEH-007 | §15.1 r.642 |
| REQ-VEH-008 | §15.1 r.642 |
| REQ-VEH-009 | §15.1 r.642 |
| REQ-OPS-001 | §15.1 r.643 |
| REQ-OPS-002 | §15.1 r.643 |
| REQ-OPS-003 | §15.1 r.643 |
| REQ-OPS-004 | §15.1 r.643 |
| REQ-OPS-005 | §15.1 r.643 |
| REQ-OPS-006 | §15.1 r.643 |
| REQ-OPS-007 | §15.1 r.643 |
| REQ-OPS-008 | §15.1 r.643 |
| REQ-OPS-009 | §15.1 r.643 |
| REQ-OPS-010 | §2 r.29 [UI-PR-06]; §15.1 r.643 |
| REQ-OPS-011 | §15.1 r.643 |
| REQ-OPS-012 | §15.1 r.643 |
| REQ-OPS-013 | §15.1 r.643 |
| REQ-CHT-001 | §15 r.568 |
| REQ-CHT-002 | §15 r.569 |
| REQ-CHT-003 | §15 r.570 |
| REQ-CHT-004 | §15 r.571 |
| REQ-CHT-005 | §15 r.572 |
| REQ-CHT-006 | §15 r.573 |
| REQ-CHT-007 | §15 r.574 |
| REQ-CHT-008 | §15 r.575 |
| REQ-CHT-009 | §15 r.576 |
| REQ-CHT-010 | §15 r.577 |
| REQ-CHT-011 | §15 r.578 |
| REQ-CHT-012 | §15 r.579 |
| REQ-CHT-013 | §15 r.580 |
| REQ-CHT-014 | §2 r.19 [UI-PR-01]; §15 r.581 |
| REQ-CHT-015 | §15 r.582 |
| REQ-CHT-016 | §15 r.583 |
| REQ-CHT-017 | §15 r.584 |
| REQ-CHT-018 | §15 r.585 |
| REQ-CHT-019 | §15 r.586 |
| REQ-CHT-020 | §15 r.587 |
| REQ-HUB-001 | §15 r.588 |
| REQ-HUB-002 | §15 r.589 |
| REQ-HUB-003 | §2 r.21 [UI-PR-02]; §15 r.590 |
| REQ-HUB-004 | §15 r.591 |
| REQ-HUB-005 | §15 r.592 |
| REQ-HUB-006 | §15 r.593 |
| REQ-HUB-007 | §15 r.594 |
| REQ-HUB-008 | §15 r.595 |
| REQ-HUB-009 | §2 r.21 [UI-PR-02]; §15 r.596 |
| REQ-HUB-010 | §15 r.597 |
| REQ-HUB-011 | §2 r.21 [UI-PR-02]; §15 r.598 |
| REQ-HUB-012 | §15 r.599 |
| REQ-HUB-013 | §15 r.600 |
| REQ-HUB-014 | §15 r.601 |
| REQ-HUB-015 | §15 r.602 |
| REQ-HUB-016 | §2 r.19 [UI-PR-01]; §15 r.603 |
| REQ-HUB-017 | §2 r.19 [UI-PR-01]; §15 r.604 |
| REQ-HUB-018 | §15 r.605 |
| REQ-HUB-019 | §2 r.27 [UI-PR-05]; §15 r.606 |
| REQ-HUB-020 | §15 r.607 |
| REQ-HUB-021 | §15 r.608 |
| REQ-HUB-022 | §15 r.609 |
| REQ-HUB-023 | §15 r.610 |
| REQ-HUB-024 | §15 r.611 |
| REQ-HUB-025 | §15 r.612 |
| REQ-HUB-026 | §15 r.613 |
| REQ-HUB-027 | §15 r.614 |
| REQ-HUB-028 | §15 r.615 |
| REQ-HUB-029 | §15 r.616 |
| REQ-HUB-030 | §15 r.617 |
| REQ-HUB-031 | §15 r.618 |
| REQ-HUB-032 | §15 r.619 |
| REQ-HUB-033 | §15 r.620 |
| REQ-HUB-034 | §15 r.621 |
| REQ-APP-001 | §3.3 r.53; §15 r.622 |
| REQ-APP-002 | §15 r.623 |
| REQ-APP-003 | §15 r.624 |
| REQ-APP-004 | §15 r.625 |
| REQ-APP-005 | §15 r.626 |
| REQ-APP-006 | §15 r.627 |
| REQ-APP-007 | §15 r.628 |
| REQ-APP-008 | §15 r.629 |
| REQ-APP-009 | §15 r.630 |
| REQ-APP-010 | §15 r.631 |
| REQ-APP-011 | §15 r.632 |
| REQ-APP-012 | §15 r.633 |
| REQ-OPT-001 | §15.1 r.644 |
| REQ-OPT-002 | §15.1 r.644 |
| REQ-OPT-003 | §15.1 r.644 |
| REQ-OPT-004 | §15.1 r.644 |
| REQ-OPT-005 | §15.1 r.644 |
| REQ-OPT-006 | §15.1 r.644 |
| REQ-OPT-007 | §15.1 r.644 |
| REQ-OPT-008 | §2 r.29 [UI-PR-06]; §15.1 r.644 |
| REQ-OPT-009 | §15.1 r.644 |
| REQ-OPT-010 | §15.1 r.644 |
| REQ-OPT-011 | §15.1 r.644 |
| REQ-OPT-012 | §15.1 r.644 |
| REQ-OPT-013 | §15.1 r.644 |
| REQ-OPT-014 | §15.1 r.644 |
| REQ-OPT-015 | §15.1 r.644 |
| REQ-OPT-016 | §15.1 r.644 |
| REQ-REP-001 | §15.1 r.645 |
| REQ-REP-002 | §15.1 r.645 |
| REQ-REP-003 | §15.1 r.645 |
| REQ-REP-004 | §15.1 r.645 |
| REQ-REP-005 | §15.1 r.645 |
| REQ-REP-006 | §15.1 r.645 |
| REQ-REP-007 | §15.1 r.645 |
| REQ-REP-008 | §2 r.27 [UI-PR-05]; §15.1 r.645 |
| REQ-REP-009 | §15.1 r.645 |
| REQ-SEC-001 | §2 r.27 [UI-PR-05]; §15.1 r.646 |
| REQ-SEC-002 | §15.1 r.646 |
| REQ-SEC-003 | §15.1 r.646 |
| REQ-SEC-004 | §15.1 r.646 |
| REQ-SEC-005 | §15.1 r.646 |
| REQ-SEC-006 | §15.1 r.646 |
| REQ-SEC-007 | §15.1 r.646 |
| REQ-SEC-008 | §15.1 r.646 |
| REQ-SEC-009 | §15.1 r.646 |
| REQ-SEC-010 | §15.1 r.646 |
| REQ-SEC-011 | §15.1 r.646 |
| REQ-SEC-012 | §15.1 r.646 |
| REQ-CFG-001 | §2 r.19 [UI-PR-01]; §15.1 r.647 |
| REQ-CFG-002 | §15.1 r.647 |
| REQ-CFG-003 | §15.1 r.647 |
| REQ-CFG-004 | §15.1 r.647 |
| REQ-CFG-005 | §2 r.23 [UI-PR-03]; §15.1 r.647 |
| REQ-CFG-006 | §15.1 r.647 |
| REQ-CFG-007 | §15.1 r.647 |
| REQ-CFG-008 | §15.1 r.647 |
| REQ-CFG-009 | §15.1 r.647 |
| REQ-CFG-010 | §15.1 r.647 |
| REQ-ARC-003 | §2 r.23 [UI-PR-03]; §15.1 r.648 |
| REQ-ARC-004 | §2 r.23 [UI-PR-03]; §15.1 r.648 |
| REQ-ARC-005 | §2 r.19 (+1 righe) [UI-PR-01, UI-PR-05]; §15.1 r.648 |
| REQ-ARC-008 | §15.1 r.648 |
| REQ-ARC-009 | §15.1 r.648 |
| REQ-ARC-010 | §15.1 r.648 |
| REQ-ARC-011 | §15.1 r.648 |
| REQ-ARC-015 | §15.1 r.648 |
| REQ-ARC-017 | §2 r.21 [UI-PR-02]; §15.1 r.648 |
| REQ-SCH-001 | §2 r.29 [UI-PR-06]; §12 r.471 [CON-01] |
| REQ-SCH-002 | §2 r.29 [UI-PR-06]; §12 r.471 [CON-01] |
| REQ-SCH-003 | §2 r.29 [UI-PR-06]; §12 r.471 [CON-01] |
| REQ-URG-001 | §12 r.471 [CON-01] |
| REQ-URG-002 | §12 r.471 [CON-01] |
| REQ-COM-001 | §12 r.472 [CON-02] |
| REQ-COM-002 | §12 r.472 [CON-02] |
| REQ-VIS-001 | §12 r.473 [CON-03] |
| REQ-VIS-002 | §12 r.473 [CON-03] |
| REQ-VIS-003 | §12 r.473 [CON-03] |
| REQ-ECO-001 | §12 r.474 [CON-04] |
| REQ-ECO-002 | §12 r.474 [CON-04] |
| REQ-ECO-003 | §12 r.474 [CON-04] |
| REQ-TER-001 | §12 r.475 [CON-05] |
| REQ-TER-002 | §12 r.475 [CON-05] |
| REQ-OFF-001 | §12 r.476 [CON-06] |
| REQ-OFF-002 | §12 r.476 [CON-06] |
| REQ-OFF-003 | §12 r.476 [CON-06] |
| REQ-HIS-001 | §12 r.477 [CON-07] |
| REQ-HIS-002 | §12 r.477 [CON-07] |
| REQ-HIS-003 | §12 r.477 [CON-07] |
### 7.8 — HCM-10

| REQ | Sezione e riga di riferimento nel file congelato |
|---|---|
| REQ-OPT-016 | §7 r.114 [INF-013]; §9 r.134 [INF-017] |
| REQ-SEC-001 | §2 r.21 [INF-002] |
| REQ-SEC-003 | §6 r.106 [INF-010] |
| REQ-SEC-005 | §9 r.134 [INF-017] |
| REQ-SEC-007 | §9 r.136 [INF-018]; §17.1 r.332 |
| REQ-SEC-008 | §7 r.112 [INF-012]; §13 r.199 [INF-025]; §17.1 r.333 |
| REQ-SEC-009 | §6 r.106 [INF-010]; §12 r.180 (+1 righe) [INF-023, INF-024]; §17.1 r.334 |
| REQ-SEC-010 | §2 r.23 [INF-003]; §9 r.134 [INF-017]; §17.1 r.335 |
| REQ-SEC-012 | §6 r.104 [INF-009]; §12 r.195 [INF-024]; §13 r.212 [INF-027]; §15 r.249 [INF-031]; §17.1 r.336 |
| REQ-SEC-013 | §6 r.106 [INF-010]; §7 r.110 [INF-011]; §11 r.176 [INF-022]; §13 r.199 (+2 righe) [INF-025, INF-026, INF-027]; §14 r.231 [INF-029]; §15 r.249 [INF-031]; §17.1 r.337 |
| REQ-SEC-014 | §2 r.21 [INF-002]; §5 r.96 (+1 righe) [INF-006, INF-007]; §6 r.104 (+1 righe) [INF-009, INF-010]; §7 r.112 [INF-012]; §12 r.180 [INF-023]; §13 r.199 [INF-025]; §14 r.233 [INF-030]; §17.1 r.338 |
| REQ-SEC-015 | §3 r.41; §5 r.96 [INF-006]; §10 r.140 (+1 righe) [INF-019]; §14 r.231 [INF-029]; §17.1 r.339 |
| REQ-SEC-016 | §2 r.23 [INF-003]; §9 r.134 [INF-017]; §13 r.199 [INF-025]; §14 r.233 [INF-030]; §17.1 r.340 |
| REQ-CFG-002 | §5 r.98 [INF-007] |
| REQ-CFG-003 | §5 r.98 [INF-007] |
| REQ-CFG-006 | §2 r.19 [INF-001] |
| REQ-CFG-009 | §8 r.128 [INF-015] |
| REQ-ARC-001 | §2 r.19 [INF-001]; §4 r.92; §8 r.130 [INF-016]; §17.1 r.312 |
| REQ-ARC-002 | §17.1 r.313 |
| REQ-ARC-003 | §17.1 r.314 |
| REQ-ARC-004 | §9 r.136 [INF-018]; §17.1 r.315 |
| REQ-ARC-005 | §2 r.21 [INF-002]; §6 r.106 [INF-010]; §7 r.110 [INF-011]; §17.1 r.316 |
| REQ-ARC-006 | §2 r.19 [INF-001]; §17.1 r.317 |
| REQ-ARC-007 | §4 r.92; §5 r.100 [INF-008]; §8 r.118 (+2 righe) [INF-014, INF-015, INF-016]; §14 r.216 [INF-028]; §15 r.249 [INF-031]; §17.1 r.318 |
| REQ-ARC-008 | §4 r.92; §5 r.100 [INF-008]; §6 r.104 [INF-009]; §8 r.130 [INF-016]; §9 r.134 [INF-017]; §15 r.249 [INF-031]; §17.1 r.319 |
| REQ-ARC-009 | §9 r.136 [INF-018]; §11 r.176 [INF-022]; §13 r.212 [INF-027]; §15 r.249 [INF-031]; §17.1 r.320 |
| REQ-ARC-010 | §4 r.92; §7 r.112 [INF-012]; §17.1 r.321 |
| REQ-ARC-011 | §7 r.110 (+1 righe) [INF-011, INF-013]; §8 r.130 [INF-016]; §17.1 r.322 |
| REQ-ARC-012 | §4 r.92; §12 r.180 (+1 righe) [INF-023, INF-024]; §17.1 r.323 |
| REQ-ARC-013 | §2 r.19 [INF-001]; §3 r.41; §4 r.92; §5 r.96 (+1 righe) [INF-006, INF-008]; §6 r.104 [INF-009]; §14 r.233 [INF-030]; §17.1 r.324 |
| REQ-ARC-014 | §3 r.41; §5 r.98 (+1 righe) [INF-007, INF-008]; §10 r.140 (+1 righe) [INF-019]; §11 r.174 (+1 righe) [INF-021, INF-022]; §17.1 r.325 |
| REQ-ARC-015 | §3 r.41; §9 r.136 [INF-018]; §11 r.174 (+1 righe) [INF-021, INF-022]; §17.1 r.326 |
| REQ-ARC-016 | §4 r.92; §9 r.134 [INF-017]; §15 r.249 [INF-031]; §17.1 r.327 |
| REQ-ARC-017 | §2 r.21 [INF-002]; §5 r.100 [INF-008]; §6 r.106 [INF-010]; §7 r.110 (+1 righe) [INF-011, INF-013]; §8 r.118 [INF-014]; §11 r.174 [INF-021]; §13 r.199 (+1 righe) [INF-025, INF-027]; §17.1 r.328 |
| REQ-ARC-018 | §8 r.118 (+1 righe) [INF-014, INF-016]; §14 r.216 (+1 righe) [INF-028, INF-029]; §17.1 r.329 |
| REQ-ARC-019 | §3 r.41; §10 r.170; §13 r.210 [INF-026]; §14 r.216 (+1 righe) [INF-028, INF-029]; §17.1 r.330 |
| REQ-ARC-020 | §8 r.128 [INF-015]; §10 r.140 [INF-019]; §14 r.233 [INF-030]; §17.1 r.331 |
| REQ-HIS-002 | §13 r.212 [INF-027] |
| REQ-HIS-003 | §13 r.212 [INF-027] |
### 7.9 — HCM-11

| REQ | Sezione e riga di riferimento nel file congelato |
|---|---|
| REQ-STA-002 | §9 r.198 [STAT-012] |
| REQ-HUB-032 | §9 r.198 [STAT-012] |
| REQ-OPT-013 | §6 r.99 [STAT-008] |
| REQ-REP-001 | §1 r.13; §2 r.19 [STAT-001]; §11 r.214 [STAT-018]; §16 r.323 |
| REQ-REP-002 | §5 r.60; §16 r.324 |
| REQ-REP-003 | §6 r.97; §8.3 r.194; §16 r.325 |
| REQ-REP-004 | §7 r.118; §16 r.326 |
| REQ-REP-005 | §8 r.142; §8.3 r.194; §16 r.327 |
| REQ-REP-006 | §2 r.19 [STAT-001]; §9 r.198 [STAT-012]; §16 r.328 |
| REQ-REP-007 | §11 r.236 [STAT-020]; §16 r.329 |
| REQ-REP-008 | §11 r.214 [STAT-018]; §16 r.330 |
| REQ-REP-009 | §12 r.240 [STAT-021]; §16 r.331 |
| REQ-SEC-001 | §2 r.19 [STAT-001] |
| REQ-SEC-008 | §10 r.206 [STAT-015] |
| REQ-SEC-010 | §6 r.99 [STAT-008] |
| REQ-ARC-007 | §12 r.240 [STAT-021] |
| REQ-ARC-010 | §11 r.236 [STAT-020] |
| REQ-ARC-011 | §12 r.240 [STAT-021] |
| REQ-SCH-001 | §2 r.27 [STAT-005] |
| REQ-SCH-002 | §2 r.27 [STAT-005] |
| REQ-SCH-003 | §2 r.27 [STAT-005] |
| REQ-HIS-001 | §10 r.206 [STAT-015] |
| REQ-HIS-002 | §10 r.206 [STAT-015] |
| REQ-HIS-003 | §10 r.206 [STAT-015] |

## 8. Inventario degli scenari già documentati

Il catalogo riporta gli identificativi e la posizione delle prove esistenti. Non si attribuiscono esiti. Il testo completo e i risultati attesi risiedono nelle fonti; HCM-14 dovrà derivarne fixture e casi eseguibili con mapping esplicito ai CA. Le associazioni qui indicate sono solo quelle estratte dalle fonti tramite ID, regole BR o origine, non l'intera copertura potenziale. Gli scenari senza collegamento saranno revisionati, non ignorati.

| Fonte | Scenario | Righe | Requisiti collegati nella matrice |
|---|---|---|---|
| HCM-02 | INT-01 | 1831 | REQ-VEH-001, REQ-HUB-011, REQ-OPT-005, REQ-ARC-017 |
| HCM-02 | INT-02 | 1832 | REQ-STA-014, REQ-STA-015, REQ-STA-016, REQ-VIS-001, REQ-VIS-002, REQ-VIS-003 |
| HCM-02 | INT-03 | 1833 | REQ-OPT-005, REQ-OPT-006, REQ-SCH-001, REQ-SCH-002, REQ-SCH-003, REQ-URG-001, REQ-URG-002, REQ-TER-001, REQ-TER-002 |
| HCM-02 | INT-04 | 1834 | REQ-OPS-007, REQ-OPS-008, REQ-HUB-031, REQ-COM-001, REQ-COM-002 |
| HCM-02 | INT-05 | 1835 | REQ-OPS-005, REQ-OPS-006, REQ-HUB-023 |
| HCM-02 | INT-06 | 1836 | REQ-LIF-002, REQ-OPT-011, REQ-OPT-012, REQ-ECO-001, REQ-ECO-002, REQ-ECO-003 |
| HCM-02 | INT-07 | 1837 | REQ-STA-016, REQ-VEH-003, REQ-VEH-004 |
| HCM-02 | INT-08 | 1838 | REQ-OPS-007, REQ-CHT-019, REQ-APP-010, REQ-ARC-009 |
| HCM-02 | INT-09 | 1839 | REQ-STA-002, REQ-CHT-014, REQ-SEC-006, REQ-SEC-007, REQ-OFF-001, REQ-OFF-002, REQ-OFF-003 |
| HCM-02 | INT-10 | 1840 | REQ-CHT-020, REQ-SEC-008, REQ-SEC-011, REQ-SEC-013, REQ-HIS-001, REQ-HIS-002, REQ-HIS-003 |
| HCM-02 | INT-11 | 1841 | REQ-REP-001, REQ-SEC-001, REQ-SEC-002, REQ-SEC-009, REQ-SEC-011 |
| HCM-02 | INT-12 | 1842 | REQ-OPS-009, REQ-OPS-010, REQ-OPS-011, REQ-SEC-010 |
| HCM-02 | INT-13 | 1843 | REQ-OPT-013, REQ-OPT-016, REQ-ARC-016 |
| HCM-02 | INT-14 | 1844 | REQ-REP-009, REQ-ARC-007, REQ-ARC-017 |
| HCM-02 | INT-15 | 1845 | REQ-CFG-002, REQ-CFG-003, REQ-CFG-004 |
| HCM-02 | INT-16 | 1846 | REQ-CFG-001, REQ-CFG-006, REQ-CFG-010, REQ-ARC-005 |
| HCM-02 | INT-17 | 1847 | REQ-SEC-013, REQ-ARC-019 |
| HCM-03 | SC-03-01 | 368 | REQ-STA-016, REQ-OPT-005, REQ-OPT-007, REQ-OPT-013 |
| HCM-03 | SC-03-02 | 369 | REQ-STA-006, REQ-STA-016, REQ-VEH-001, REQ-OPS-002, REQ-ARC-017 |
| HCM-03 | SC-03-03 | 370 | REQ-REQ-006, REQ-STA-002, REQ-CHT-014, REQ-HUB-016, REQ-HUB-017, REQ-REP-006 |
| HCM-03 | SC-03-04 | 371 | REQ-REQ-002, REQ-VEH-003 |
| HCM-03 | SC-03-05 | 372 | REQ-OPT-001, REQ-OPT-003, REQ-TER-001, REQ-TER-002 |
| HCM-03 | SC-03-06 | 373 | REQ-STA-006, REQ-OPT-006, REQ-OPT-014, REQ-URG-001 |
| HCM-03 | SC-03-07 | 374 | REQ-HUB-028, REQ-OPT-005, REQ-URG-002 |
| HCM-03 | SC-03-08 | 375 | REQ-REQ-003, REQ-LIF-002, REQ-OPT-012 |
| HCM-03 | SC-03-09 | 376 | REQ-STA-008, REQ-OPT-011, REQ-ECO-001, REQ-ECO-002, REQ-ECO-003 |
| HCM-03 | SC-03-10 | 377 | REQ-STA-014, REQ-STA-015, REQ-VIS-001, REQ-VIS-002, REQ-VIS-003 |
| HCM-03 | SC-03-11 | 378 | REQ-STA-016, REQ-VEH-001, REQ-HUB-010, REQ-HUB-011, REQ-ARC-017 |
| HCM-03 | SC-03-12 | 379 | REQ-COM-001, REQ-COM-002 |
| HCM-03 | SC-03-13 | 380 | REQ-STA-013, REQ-OPS-001, REQ-OPS-003, REQ-HUB-028, REQ-OPT-014 |
| HCM-03 | SC-03-14 | 381 | REQ-OPS-007, REQ-HUB-023, REQ-APP-010, REQ-ARC-009, REQ-OFF-001 |
| HCM-03 | SC-03-15 | 382 | REQ-OPS-005, REQ-OPS-006 |
| HCM-03 | SC-03-16 | 383 | REQ-REQ-009, REQ-HUB-008 |
| HCM-03 | SC-03-17 | 384 | REQ-HUB-022 |
| HCM-03 | SC-03-18 | 385 | REQ-OPS-010, REQ-OPS-011, REQ-APP-004, REQ-SEC-010 |
| HCM-03 | SC-03-19 | 386 | REQ-OPT-013, REQ-OPT-016 |
| HCM-03 | SC-03-20 | 387 | REQ-CHT-013, REQ-CHT-015 |
| HCM-03 | SC-03-21 | 388 | REQ-CHT-005, REQ-CHT-006 |
| HCM-03 | SC-03-22 | 389 | REQ-SEC-007, REQ-OFF-001, REQ-OFF-002, REQ-OFF-003 |
| HCM-03 | SC-03-23 | 390 | REQ-LIF-008, REQ-HUB-012, REQ-SEC-008, REQ-SEC-009, REQ-SEC-011, REQ-HIS-001, REQ-HIS-002, REQ-HIS-003 |
| HCM-03 | SC-03-24 | 391 | REQ-REP-001, REQ-SEC-001, REQ-SEC-002, REQ-SEC-009, REQ-SEC-011, REQ-CFG-003 |
| HCM-03 | SC-03-25 | 392 | REQ-STA-014, REQ-VEH-008, REQ-CFG-002, REQ-CFG-004, REQ-VIS-001, REQ-VIS-002, REQ-VIS-003 |
| HCM-03 | SC-03-26 | 393 | REQ-OPS-008, REQ-HUB-031, REQ-HUB-034, REQ-CFG-002, REQ-COM-002 |
| HCM-03 | SC-03-27 | 394 | REQ-REQ-005, REQ-APP-005 |
| HCM-03 | SC-03-28 | 395 | REQ-LIF-003, REQ-OPT-004, REQ-OPT-015, REQ-ARC-018 |
| HCM-04 | SV-01 | 417 | REQ-CFG-001, REQ-ARC-005 |
| HCM-04 | SV-02 | 418 | REQ-SEC-002 |
| HCM-04 | SV-03 | 419 | REQ-SEC-001, REQ-SEC-002, REQ-SEC-009 |
| HCM-04 | SV-04 | 420 | REQ-LIF-007, REQ-SEC-001, REQ-ARC-005 |
| HCM-04 | SV-05 | 421 | REQ-STA-002, REQ-CHT-014 |
| HCM-04 | SV-06 | 422 | REQ-REP-001, REQ-SEC-001, REQ-SEC-009 |
| HCM-04 | SV-07 | 423 | REQ-SEC-001, REQ-SEC-011 |
| HCM-04 | SV-08 | 424 | REQ-SEC-001, REQ-CFG-003 |
| HCM-04 | SV-09 | 425 | REQ-SEC-002 |
| HCM-04 | SV-10 | 426 | REQ-SEC-003 |
| HCM-04 | SV-11 | 427 | REQ-SEC-005 |
| HCM-04 | SV-12 | 428 | REQ-SEC-002, REQ-VIS-001 |
| HCM-04 | SV-13 | 429 | REQ-SEC-004, REQ-SEC-006 |
| HCM-04 | SV-14 | 430 | REQ-ARC-005 |
| HCM-04 | SV-15 | 431 | REQ-ARC-005 |
| HCM-04 | SV-16 | 432 | REQ-OPS-007, REQ-SEC-006, REQ-ARC-009 |
| HCM-04 | SV-17 | 433 | REQ-COM-001, REQ-COM-002 |
| HCM-04 | SV-18 | 434 | REQ-SEC-004, REQ-SEC-007, REQ-OFF-001, REQ-OFF-002, REQ-OFF-003 |
| HCM-04 | SV-19 | 435 | REQ-SEC-007, REQ-SEC-012, REQ-OFF-001, REQ-OFF-002, REQ-OFF-003 |
| HCM-04 | SV-20 | 436 | REQ-HUB-019, REQ-APP-002 |
| HCM-04 | SV-21 | 437 | REQ-CHT-003, REQ-ARC-010 |
| HCM-04 | SV-22 | 438 | REQ-CHT-008, REQ-SEC-011, REQ-HIS-001, REQ-HIS-002, REQ-HIS-003 |
| HCM-04 | SV-23 | 439 | REQ-SEC-008, REQ-SEC-011, REQ-HIS-001, REQ-HIS-002, REQ-HIS-003 |
| HCM-04 | SV-24 | 440 | REQ-CHT-020, REQ-SEC-008, REQ-HIS-001, REQ-HIS-002, REQ-HIS-003 |
| HCM-04 | SV-25 | 441 | REQ-OPS-010, REQ-SEC-010 |
| HCM-04 | SV-26 | 442 | REQ-CHT-013, REQ-SEC-016 |
| HCM-04 | SV-27 | 443 | REQ-SEC-010 |
| HCM-04 | SV-28 | 444 | REQ-SEC-009, REQ-SEC-012 |
| HCM-04 | SV-29 | 445 | REQ-SEC-008, REQ-SEC-013, REQ-HIS-001, REQ-HIS-002, REQ-HIS-003 |
| HCM-04 | SV-30 | 446 | REQ-SEC-014, REQ-SEC-015 |
| HCM-04 | SV-31 | 447 | REQ-CFG-009, REQ-OFF-001, REQ-OFF-002, REQ-OFF-003 |
| HCM-04 | SV-32 | 448 | REQ-SEC-007, REQ-ARC-015 |
| HCM-05 | ARCH-VAL-001 | 386 | REQ-ARC-001, REQ-ARC-019 |
| HCM-05 | ARCH-VAL-002 | 387 | REQ-ARC-001, REQ-ARC-007, REQ-ARC-019 |
| HCM-05 | ARCH-VAL-003 | 388 | REQ-ARC-002, REQ-ARC-017, REQ-ARC-019 |
| HCM-05 | ARCH-VAL-004 | 389 | REQ-ARC-017, REQ-ARC-019 |
| HCM-05 | ARCH-VAL-005 | 390 | REQ-ARC-003, REQ-ARC-005, REQ-ARC-019 |
| HCM-05 | ARCH-VAL-006 | 391 | REQ-ARC-005, REQ-ARC-017, REQ-ARC-019 |
| HCM-05 | ARCH-VAL-007 | 392 | REQ-ARC-005, REQ-ARC-019 |
| HCM-05 | ARCH-VAL-008 | 393 | REQ-ARC-008, REQ-ARC-017, REQ-ARC-019 |
| HCM-05 | ARCH-VAL-009 | 394 | REQ-ARC-007, REQ-ARC-019 |
| HCM-05 | ARCH-VAL-010 | 395 | REQ-ARC-003, REQ-ARC-008, REQ-ARC-019 |
| HCM-05 | ARCH-VAL-011 | 396 | REQ-ARC-004, REQ-ARC-009, REQ-ARC-019 |
| HCM-05 | ARCH-VAL-012 | 397 | REQ-ARC-009, REQ-ARC-019 |
| HCM-05 | ARCH-VAL-013 | 398 | REQ-ARC-009, REQ-ARC-019 |
| HCM-05 | ARCH-VAL-014 | 399 | REQ-ARC-008, REQ-ARC-019 |
| HCM-05 | ARCH-VAL-015 | 400 | REQ-ARC-005, REQ-ARC-010, REQ-ARC-019 |
| HCM-05 | ARCH-VAL-016 | 401 | REQ-ARC-011, REQ-ARC-019 |
| HCM-05 | ARCH-VAL-017 | 402 | REQ-ARC-016, REQ-ARC-019 |
| HCM-05 | ARCH-VAL-018 | 403 | REQ-ARC-016, REQ-ARC-019 |
| HCM-05 | ARCH-VAL-019 | 404 | REQ-ARC-006, REQ-ARC-018, REQ-ARC-019 |
| HCM-05 | ARCH-VAL-020 | 405 | REQ-ARC-012, REQ-ARC-019 |
| HCM-05 | ARCH-VAL-021 | 406 | REQ-ARC-010, REQ-ARC-019 |
| HCM-05 | ARCH-VAL-022 | 407 | REQ-ARC-001, REQ-ARC-013, REQ-ARC-019 |
| HCM-05 | ARCH-VAL-023 | 408 | REQ-ARC-014, REQ-ARC-019 |
| HCM-05 | ARCH-VAL-024 | 409 | REQ-ARC-004, REQ-ARC-015, REQ-ARC-019 |
| HCM-05 | ARCH-VAL-025 | 410 | REQ-ARC-002, REQ-ARC-003, REQ-ARC-014, REQ-ARC-019 |
| HCM-06 | MT-01 | 360 | Da collegare semanticamente in HCM-14 |
| HCM-06 | MT-02 | 361 | Da collegare semanticamente in HCM-14 |
| HCM-06 | MT-03 | 362 | Da collegare semanticamente in HCM-14 |
| HCM-06 | MT-04 | 363 | Da collegare semanticamente in HCM-14 |
| HCM-06 | MT-05 | 364 | Da collegare semanticamente in HCM-14 |
| HCM-06 | MT-06 | 365 | Da collegare semanticamente in HCM-14 |
| HCM-06 | MT-07 | 366 | Da collegare semanticamente in HCM-14 |
| HCM-06 | MT-08 | 367 | Da collegare semanticamente in HCM-14 |
| HCM-06 | MT-09 | 368 | Da collegare semanticamente in HCM-14 |
| HCM-06 | MT-10 | 369 | Da collegare semanticamente in HCM-14 |
| HCM-06 | MT-11 | 370 | Da collegare semanticamente in HCM-14 |
| HCM-06 | MT-12 | 371 | Da collegare semanticamente in HCM-14 |
| HCM-06 | MT-13 | 372 | Da collegare semanticamente in HCM-14 |
| HCM-06 | MT-14 | 373 | Da collegare semanticamente in HCM-14 |
| HCM-06 | MT-15 | 374 | Da collegare semanticamente in HCM-14 |
| HCM-06 | MT-16 | 375 | Da collegare semanticamente in HCM-14 |
| HCM-06 | MT-17 | 376 | Da collegare semanticamente in HCM-14 |
| HCM-06 | MT-18 | 377 | Da collegare semanticamente in HCM-14 |
| HCM-06 | MT-19 | 378 | Da collegare semanticamente in HCM-14 |
| HCM-06 | MT-20 | 379 | Da collegare semanticamente in HCM-14 |
| HCM-06 | MT-21 | 380 | Da collegare semanticamente in HCM-14 |
| HCM-06 | MT-22 | 381 | Da collegare semanticamente in HCM-14 |
| HCM-06 | MT-23 | 382 | Da collegare semanticamente in HCM-14 |
| HCM-06 | MT-24 | 383 | Da collegare semanticamente in HCM-14 |
| HCM-06 | MT-25 | 384 | Da collegare semanticamente in HCM-14 |
| HCM-06 | MT-26 | 385 | Da collegare semanticamente in HCM-14 |
| HCM-06 | MT-27 | 386 | Da collegare semanticamente in HCM-14 |
| HCM-06 | MT-28 | 387 | Da collegare semanticamente in HCM-14 |
| HCM-06 | MT-29 | 388 | Da collegare semanticamente in HCM-14 |
| HCM-06 | MT-30 | 389 | Da collegare semanticamente in HCM-14 |
| HCM-06 | MT-31 | 390 | Da collegare semanticamente in HCM-14 |
| HCM-06 | MT-32 | 391 | Da collegare semanticamente in HCM-14 |
| HCM-06 | MT-33 | 392 | Da collegare semanticamente in HCM-14 |
| HCM-06 | MT-34 | 393 | Da collegare semanticamente in HCM-14 |
| HCM-06 | MT-35 | 394 | Da collegare semanticamente in HCM-14 |
| HCM-06 | MT-36 | 395 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-01 | 438 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-02 | 439 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-03 | 440 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-04 | 441 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-05 | 442 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-06 | 443 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-07 | 444 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-08 | 445 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-09 | 446 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-10 | 447 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-11 | 448 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-12 | 449 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-13 | 450 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-14 | 451 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-15 | 452 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-16 | 453 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-17 | 454 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-18 | 455 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-19 | 456 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-20 | 457 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-21 | 458 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-22 | 459 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-23 | 460 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-24 | 461 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-25 | 462 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-26 | 463 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-27 | 464 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-28 | 465 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-29 | 466 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-30 | 467 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-31 | 468 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-32 | 469 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-33 | 470 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-34 | 471 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-35 | 472 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-36 | 473 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-37 | 474 | Da collegare semanticamente in HCM-14 |
| HCM-07 | DBT-38 | 475 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T01 | 533 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T02 | 534 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T03 | 535 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T04 | 536 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T05 | 537 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T06 | 538 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T07 | 539 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T08 | 540 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T09 | 541 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T10 | 542 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T11 | 543 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T12 | 544 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T13 | 545 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T14 | 546 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T15 | 547 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T16 | 548 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T17 | 549 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T18 | 550 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T19 | 551 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T20 | 552 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T21 | 553 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T22 | 554 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T23 | 555 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T24 | 556 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T25 | 557 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T26 | 558 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T27 | 559 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T28 | 560 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T29 | 561 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T30 | 562 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T31 | 563 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T32 | 564 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T33 | 565 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T34 | 566 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T35 | 567 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T36 | 568 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T37 | 569 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T38 | 570 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T39 | 571 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T40 | 572 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T41 | 573 | Da collegare semanticamente in HCM-14 |
| HCM-08 | API-T42 | 574 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-001 | 485 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-002 | 486 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-003 | 487 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-004 | 488 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-005 | 489 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-006 | 490 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-007 | 491 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-008 | 492 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-009 | 493 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-010 | 494 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-011 | 495 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-012 | 496 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-013 | 497 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-014 | 498 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-015 | 499 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-016 | 500 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-017 | 501 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-018 | 502 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-019 | 503 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-020 | 504 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-021 | 505 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-022 | 506 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-023 | 507 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-024 | 508 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-025 | 509 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-026 | 510 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-027 | 511 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-028 | 512 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-029 | 513 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-030 | 514 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-031 | 515 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-032 | 516 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-033 | 517 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-034 | 518 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-035 | 519 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-036 | 520 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-037 | 521 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-038 | 522 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-039 | 523 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-040 | 524 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-041 | 525 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-042 | 526 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-043 | 527 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-044 | 528 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-045 | 529 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-046 | 530 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-047 | 531 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-048 | 532 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-049 | 533 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-050 | 534 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-051 | 535 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-052 | 536 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-053 | 537 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-054 | 538 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-055 | 539 | Da collegare semanticamente in HCM-14 |
| HCM-09 | UXT-056 | 540 | Da collegare semanticamente in HCM-14 |
| HCM-10 | INF-T01 | 273 | Da collegare semanticamente in HCM-14 |
| HCM-10 | INF-T02 | 274 | Da collegare semanticamente in HCM-14 |
| HCM-10 | INF-T03 | 275 | Da collegare semanticamente in HCM-14 |
| HCM-10 | INF-T04 | 276 | Da collegare semanticamente in HCM-14 |
| HCM-10 | INF-T05 | 277 | Da collegare semanticamente in HCM-14 |
| HCM-10 | INF-T06 | 278 | Da collegare semanticamente in HCM-14 |
| HCM-10 | INF-T07 | 279 | Da collegare semanticamente in HCM-14 |
| HCM-10 | INF-T08 | 280 | Da collegare semanticamente in HCM-14 |
| HCM-10 | INF-T09 | 281 | Da collegare semanticamente in HCM-14 |
| HCM-10 | INF-T10 | 282 | Da collegare semanticamente in HCM-14 |
| HCM-10 | INF-T11 | 283 | Da collegare semanticamente in HCM-14 |
| HCM-10 | INF-T12 | 284 | Da collegare semanticamente in HCM-14 |
| HCM-10 | INF-T13 | 285 | Da collegare semanticamente in HCM-14 |
| HCM-10 | INF-T14 | 286 | Da collegare semanticamente in HCM-14 |
| HCM-10 | INF-T15 | 287 | Da collegare semanticamente in HCM-14 |
| HCM-10 | INF-T16 | 288 | Da collegare semanticamente in HCM-14 |
| HCM-10 | INF-T17 | 289 | Da collegare semanticamente in HCM-14 |
| HCM-10 | INF-T18 | 290 | Da collegare semanticamente in HCM-14 |
| HCM-10 | INF-T19 | 291 | Da collegare semanticamente in HCM-14 |
| HCM-10 | INF-T20 | 292 | Da collegare semanticamente in HCM-14 |
| HCM-10 | INF-T21 | 293 | Da collegare semanticamente in HCM-14 |
| HCM-10 | INF-T22 | 294 | Da collegare semanticamente in HCM-14 |
| HCM-10 | INF-T23 | 295 | Da collegare semanticamente in HCM-14 |
| HCM-10 | INF-T24 | 296 | Da collegare semanticamente in HCM-14 |
| HCM-10 | INF-T25 | 297 | Da collegare semanticamente in HCM-14 |
| HCM-10 | INF-T26 | 298 | Da collegare semanticamente in HCM-14 |
| HCM-10 | INF-T27 | 299 | Da collegare semanticamente in HCM-14 |
| HCM-10 | INF-T28 | 300 | Da collegare semanticamente in HCM-14 |
| HCM-10 | INF-T29 | 301 | Da collegare semanticamente in HCM-14 |
| HCM-10 | INF-T30 | 302 | Da collegare semanticamente in HCM-14 |
| HCM-10 | INF-T31 | 303 | Da collegare semanticamente in HCM-14 |
| HCM-10 | INF-T32 | 304 | Da collegare semanticamente in HCM-14 |
| HCM-11 | ST-T01 | 266 | Da collegare semanticamente in HCM-14 |
| HCM-11 | ST-T02 | 267 | Da collegare semanticamente in HCM-14 |
| HCM-11 | ST-T03 | 268 | Da collegare semanticamente in HCM-14 |
| HCM-11 | ST-T04 | 269 | Da collegare semanticamente in HCM-14 |
| HCM-11 | ST-T05 | 270 | Da collegare semanticamente in HCM-14 |
| HCM-11 | ST-T06 | 271 | Da collegare semanticamente in HCM-14 |
| HCM-11 | ST-T07 | 272 | Da collegare semanticamente in HCM-14 |
| HCM-11 | ST-T08 | 273 | Da collegare semanticamente in HCM-14 |
| HCM-11 | ST-T09 | 274 | Da collegare semanticamente in HCM-14 |
| HCM-11 | ST-T10 | 275 | Da collegare semanticamente in HCM-14 |
| HCM-11 | ST-T11 | 276 | Da collegare semanticamente in HCM-14 |
| HCM-11 | ST-T12 | 277 | Da collegare semanticamente in HCM-14 |
| HCM-11 | ST-T13 | 278 | Da collegare semanticamente in HCM-14 |
| HCM-11 | ST-T14 | 279 | Da collegare semanticamente in HCM-14 |
| HCM-11 | ST-T15 | 280 | Da collegare semanticamente in HCM-14 |
| HCM-11 | ST-T16 | 281 | Da collegare semanticamente in HCM-14 |
| HCM-11 | ST-T17 | 282 | Da collegare semanticamente in HCM-14 |
| HCM-11 | ST-T18 | 283 | Da collegare semanticamente in HCM-14 |
| HCM-11 | ST-T19 | 284 | Da collegare semanticamente in HCM-14 |
| HCM-11 | ST-T20 | 285 | Da collegare semanticamente in HCM-14 |
| HCM-11 | ST-T21 | 286 | Da collegare semanticamente in HCM-14 |
| HCM-11 | ST-T22 | 287 | Da collegare semanticamente in HCM-14 |
| HCM-11 | ST-T23 | 288 | Da collegare semanticamente in HCM-14 |
| HCM-11 | ST-T24 | 289 | Da collegare semanticamente in HCM-14 |
| HCM-11 | ST-T25 | 290 | Da collegare semanticamente in HCM-14 |
| HCM-11 | ST-T26 | 291 | Da collegare semanticamente in HCM-14 |
| HCM-11 | ST-T27 | 292 | Da collegare semanticamente in HCM-14 |
| HCM-11 | ST-T28 | 293 | Da collegare semanticamente in HCM-14 |
| HCM-11 | ST-T29 | 294 | Da collegare semanticamente in HCM-14 |
| HCM-11 | ST-T30 | 295 | Da collegare semanticamente in HCM-14 |
| HCM-11 | ST-T31 | 296 | Da collegare semanticamente in HCM-14 |
| HCM-11 | ST-T32 | 297 | Da collegare semanticamente in HCM-14 |
| HCM-11 | ST-T33 | 298 | Da collegare semanticamente in HCM-14 |
| HCM-11 | ST-T34 | 299 | Da collegare semanticamente in HCM-14 |

## 9. Controlli di copertura, gap e condizioni di avanzamento

| Controllo | Esito documentale |
|---|---|
| Voci numerate HCM-02 e HCM-12 | 192/192; corrispondenza esatta numero → ID |
| ID REQ univoci | 213 (192 originari + 21 CON) |
| ID dotati di CA | 213/213 |
| ID CA distinti | 213 |
| Voci numerate vigenti / assorbite / superate | 190 / 1 / 1 |
| ID con almeno un rinvio esplicito HCM-03–11 | 213/213 |
| ID con almeno uno scenario collegato oltre al CA | 133/213 |
| Scenari catalogati nelle fonti | 340 (distinti per documento e ID) |
| ID con evidenza di codice implementato | 0/213 — nessuna implementazione verificata |
| ID con test eseguito e PASS verificato | 0/213 — nessuna esecuzione verificata |

Rinvio tecnico esplicito assente: nessuno. La ricerca è testuale; non certifica che le sezioni individuate esauriscano i vincoli. Per i casi senza rinvio esplicito, HCM-14/15 devono individuare il documento di dettaglio pertinente o registrare l'attività di formalizzazione. Le righe di §6 che riportano `Da collegare` sono 80: possiedono comunque CA, e non sono automaticamente requisiti senza test progettato. I test già descritti ma senza link devono essere mappati durante HCM-14, con revisione semantica. Non si accetta un requisito solo perché ha un riferimento testuale, un ticket o una schermata.

Tutti i 27 TBD originari sono conservati in HCM-02 §G; HCM-12 §7 ne registra l'evoluzione, incluso TBD-15 chiuso limitatamente al recupero/coerenza di HCM-01 e TBD-16 ancora aperto. Non chiudere per deduzione gli altri TBD; HCM-14/15 devono recepire i blocchi e i gate, incluso il trattamento GPS reale, le verifiche di sicurezza, le dipendenze e le licenze. I numeri di copertura misurano il registro disponibile, non la ricostruzione delle fonti originali. Le attribuzioni owner/milestone/TBD di §5–6 sono mie formalizzazioni di coordinamento da convalidare nel piano, senza modifiche al perimetro.

### 9.1 Gate di accettazione di una riga

Un requisito vigente è completato soltanto quando il comportamento normativo è implementato (oppure, per un'esclusione, verificato assente), tutti i CA sono coperti, i test pertinenti hanno evidenze sulla versione corretta, i TBD bloccanti sono chiusi, i difetti bloccanti risolti e la revisione autorizzata. I requisiti tecnici/processo richiedono evidenze appropriate (ad esempio configurazione, pipeline, misurazione o verbale), non necessariamente una schermata. Per ASS/SUP si conserva il link alla decisione prevalente e si verifica l'assenza di doppia implementazione. La conclusione della documentazione non equivale al gate di rilascio del prodotto.

## 10. Governance per Claude Code, Git e controllo di avanzamento

### 10.1 Identificativi, ticket e dipendenze

Non creare automaticamente 213 ticket separati. HCM-15 raggruppa W per deliverable coesi; ogni ticket riporta tutti gli ID REQ e CA, ADR pertinenti, milestone, dipendenze e TBD. Le task trasversali CON si legano ai ticket primari; nessun ticket implementativo autonomo per REQ-OPS-004 o REQ-OPT-002. L'identificativo GitHub reale si registra dopo la creazione, non viene anticipato. La copertura inversa è obbligatoria: ogni ticket funzionale ha almeno un REQ, ogni test ha uno o più CA o una giustificazione di verifica trasversale, ogni PR ha ticket e REQ, ogni REQ può trovare le relative prove. Refactoring tecnici senza nuovo comportamento devono collegarsi a un ADR o vincolo architetturale, senza inventare requisiti funzionali.

### 10.2 Schema record di evidenza (proposto, non implementato)

```yaml
requirement_id: REQ-VEH-001
origin: 3.1.2
requirement_revision: HCM-02@1.0.0-draft.2
activity_keys: [W-VEH-001]
issue_ids: []
component_owners: [Fleet & Equipment, Scheduling]
implementation_state: NOT_STARTED
pull_requests: []
commit_sha: null
acceptance_ids: [CA-VEH-001-01]
test_case_ids: []
verification_state: NOT_RUN
runs: []  # test ID, commit, ambiente, fixture, esito, evidenza, data
blocking_tbd: []  # ancora da valutare, non significa assenza di blocchi
reviewer: null
approved_at: null
```

Il record di esempio non è un risultato né una decisione nuova. In HCM-16 definire un controllo automatico delle chiavi REQ/CA, un manifest versionato degli artefatti, l'aggiornamento della matrice in ogni PR pertinente e il divieto di marcare PASS in assenza di evidenze. Registrare incidenti, scostamenti e cambi di scope. L'agente può proporre rettifiche tecniche e aggiornare tracciabilità senza alterare requisiti approvati; per decisioni sostanziali occorre escalation al titolare. Non inserire dati personali, credenziali o payload reali nelle evidenze Git.

### 10.3 Regole di revisione e indicatori di avanzamento

Ad ogni revisione: verificare hash o commit della baseline, aggiungere/rimuovere link solo con motivazione, mantenere ID ritirati, rieseguire i controlli di univocità e copertura. Per una modifica sostanziale aggiornare HCM-12 prima di HCM-02 e degli artefatti dipendenti, mantenendo lo storico. Le metriche di avanzamento devono avere denominatori espliciti: copertura documentale 213 ID; copertura implementativa 190 voci numerate vigenti (distinguere quelle di processo dalle feature) con 21 verifiche CON separatamente, ASS/SUP esclusi dall'implementazione autonoma; copertura CA = criteri con evidenza PASS / criteri applicabili; nessuna aggregazione di percentuali non omogenee. Il dashboard di progetto non è una nuova funzione del gestionale HomeCare.

## 11. Verifica e revisioni

Sono stati letti i file HCM-01–12 disponibili; confrontati gli hash HCM-01–11 con il registro HCM-12; estratti i 213 titoli, origini, stati e CA da HCM-02; confrontati gli indici delle 192 decisioni; controllati i riferimenti letterali nelle specifiche e gli scenari riconoscibili. L'associazione tra specifica e requisito è un controllo strutturale, non una validazione completa del contenuto tecnico. Non sono stati verificati i messaggi originali integrali, eseguiti test software, acquistati servizi o aperti ticket. La matrice non richiede una nuova decisione dell'utente in questo momento. Le eventuali modifiche sostanziali emerse in collaudo devono essere sottoposte al titolare.

| Versione | Data | Modifica |
|---|---|---|
| 1.0.0-draft | 2026-11-29 | Prima matrice su baseline HCM-01–12; link testuali e proposta di pianificazione, CA conservati, evidenze ancora assenti. |
| 1.0.0-draft.2 | 2026-12-01 | Aggiornamento hash e nota ADR-DEV-01; nessuna variazione di matrice o scenari. |

## 12. Allineamento della matrice alla revisione ADR-DEV-01

La scelta Local-first ibrida è una decisione di governance registrata in HCM-12 §12, non un nuovo REQ o una modifica dei criteri di accettazione. La fotografia SHA-256 di §2 viene aggiornata ai file canonici revisionati; le sezioni aggiunte a HCM-05 e HCM-10 sono poste dopo le sezioni originarie, preservando la numerazione delle righe richiamate in §7–8. Il contenuto delle 213 righe, delle attività W, dei CA, delle associazioni agli scenari e delle milestone non cambia. Per i link aggiuntivi delle 80 righe storicamente mancanti vale sempre HCM-14 §16.1; la presente matrice non ricrea tali ID. Nessuna evidenza di esecuzione è introdotta. Le prove BOOT-02 dell'ambiente sono gestite separatamente nel rapporto aggiornato e HCM-16; non aumentano il denominatore dei requisiti applicativi.
