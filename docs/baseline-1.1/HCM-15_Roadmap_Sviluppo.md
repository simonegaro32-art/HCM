# HCM-15 — Roadmap di sviluppo

**Progetto:** HomeCare Management 2.0  
**Versione:** 1.0.0-draft.2  
**Data:** 1 dicembre 2026  
**Stato:** piano esecutivo preliminare per dipendenze; nessuna attività implementativa o spesa autorizzata.  
**Successivo:** HCM-16 — Configurazione e governance dell'Agent Harness.

## 1. Scopo e fonti

La roadmap concretizza la decisione 8.1.20 (REQ-ARC-020) e la strategia di verifica 8.1.19 (REQ-ARC-019). Mantiene le dodici milestone di HCM-13 §4, le assegnazioni W e i gate HCM-14 §13–16. HCM-02 draft.2 e HCM-12 governano requisiti e precedenze; HCM-03–11 sono le specifiche di supporto. Gli ID di lavoro sono una pianificazione, non nuove funzionalità né ticket realmente creati. HCM-16 deve essere predisposto e la configurazione verificata prima del dettaglio esecutivo condotto dagli agenti. Non iniziare lo sviluppo del prodotto sulla base di questa sola roadmap.

Non si prevede un MVP operativo incompleto. È lecito integrare in successione porzioni funzionanti in ambienti di test, ma nessuna è una release aziendale sostitutiva dell'intero perimetro. Il dimensionamento definitivo e l'investimento cloud seguono misure di carico e costo; non si rinviano sicurezza, offline, worker, integrazioni o funzioni previste. Le fasi non equivalgono a mesi né a percentuali di implementazione. Il numero di REQ non misura l'impegno.

### 1.1 Fotografia delle fonti

| Documento | File consultato | SHA-256 |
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
| HCM-13 | `HCM-13_Matrice_Tracciabilita_Requisiti.md` | `e2a1b5a811aadb5e34b97bf6b6e92ef719929f86899d04123bcb921691ef5b20` |
| HCM-14 | `HCM-14_Strategia_Testing_Validazione.md` | `6b579abf8299a5fb99afabfea20ec7edd1224483b6265efcf74adfca0d7ce17a` |

Gli hash identificano la revisione; non costituiscono firma, verifica giuridica o attestazione di correttezza semantica. La trascrizione originale resta non interamente verificata (TBD-16). Gli ID e i rinvii sono conservati da HCM-13 e HCM-14; il presente file non riscrive i precedenti.

## 2. Strategia di esecuzione e grafo delle dipendenze

La sequenza è ibrida: le fondazioni, la sicurezza e i confini dati sono prerequisiti; le attività possono sovrapporsi quando il contratto condiviso è stabile, i test di quel confine passano e non si introducono bypass. Le dipendenze elencate indicano l'integrazione/chiusura del flusso, non vietano lo studio anticipato, i mock o i test di contratto. Il coordinatore registra eventuali suddivisioni di ticket e dipendenze fra attività. Una modifica a un contratto già utilizzato richiede analisi impatto e regressione coordinata.

```mermaid
flowchart TD
  D[HCM-01–16 consolidati] --> H[Harness configurato e verificato]
  H --> M01[M01 Progettazione tecnica]
  M01 --> M02[M02 Fondazioni]
  M02 --> M03[M03 Sicurezza e multitenancy]
  M03 --> M04[M04 Configurazione aziendale]
  M04 --> M05[M05 Risorse]
  M05 --> M06[M06 Richieste e pianificazione ordinaria]
  M06 --> M07[M07 Ottimizzazione avanzata]
  M07 --> M08[M08 Esecuzione e logistica]
  M05 --> M09[M09 Comunicazioni]
  M08 -. contratti sync e notifiche .-> M09
  M08 --> M10[M10 Reporting]
  M08 --> M11[M11 Testing integrato e validazione]
  M09 --> M11
  M10 --> M11
  M11 --> M12[M12 Produzione]
```

Il grafo semplifica le dipendenze transitive: si applica anche la tabella seguente. La linea tratteggiata indica che si possono sviluppare parti di M09 prima della chiusura M08, ma non chiudere l'integrazione offline/realtime senza i relativi contratti e test. M10 può anticipare formule e fixture, non dichiarare collaudati KPI basati su fatti non ancora disponibili. M11 comprende l'integrazione dell'intera release, non è la prima fase di testing. Il percorso critico temporale non è determinabile senza stime e capacità reali.

| Milestone | Dipendenze di integrazione | REQ assegnati (HCM-13) | Gate |
|---|---|---:|---|
| M01 — Progettazione tecnica | — | 1 | G-M01 |
| M02 — Fondazioni | M01 | 15 | G-M02 |
| M03 — Sicurezza e multitenancy | M02 | 22 | G-M03 |
| M04 — Configurazione aziendale | M03 | 9 | G-M04 |
| M05 — Risorse | M04 | 21 | G-M05 |
| M06 — Richieste e pianificazione ordinaria | M03, M04, M05 | 39 | G-M06 |
| M07 — Ottimizzazione avanzata | M05, M06 | 29 | G-M07 |
| M08 — Esecuzione e logistica | M03, M05, M06, M07 | 43 | G-M08 |
| M09 — Comunicazioni | M03, M04, M05; integrazione M08 | 20 | G-M09 |
| M10 — Reporting | M03, M05, M06, M07, M08 | 10 | G-M10 |
| M11 — Testing integrato e validazione | M02–M10 | 2 | G-M11 |
| M12 — Produzione | M11 | 2 | G-M12 |

## 3. Regole di avvio e completamento

### 3.1 Definition of Ready (DoR)

Prima di autorizzare il codice di una singola attività: identificare REQ e CA, decisione vigente, owner logico, revisione delle specifiche, contratti coinvolti, dipendenze verificabili, criteri di prova e rischi. Verificare che il Harness e l'ambiente siano autorizzati. Classificare i TBD pertinenti in bloccanti/non bloccanti con motivazione; mock e fixture provvisori sono ammessi solo se non vengono promossi come valori definitivi. Se mancano informazioni sostanziali registrare BLOCKED e coinvolgere il titolare soltanto per la decisione necessaria. Non aggirare RLS, conferma amministrativa, isolamento o validatore con scorciatoie di sviluppo.

### 3.2 Definition of Done (DoD)

Per ogni attività applicabile: codice revisionato, interfacce/backend/database coerenti, migrazioni compatibili, autorizzazioni e isolamento anche nei job, input validati, errori comprensibili, gestione concorrenza e idempotenza, log minimizzati, test pertinenti passati su revisione identificabile, prestazioni verificate nella misura richiesta, documentazione e matrice aggiornate. Le prove critiche devono essere riproducibili. Non dichiarare IMPLEMENTED a partire da un mock o da un progetto documentale; distinguere stato di implementazione e stato di verifica. Per ASS/SUP non creare codice autonomo: documentare regressione contro la regola prevalente. Per CON associare l'evidenza ai flussi effettivi interessati, senza contarli come nuove feature. Una PR non coincide necessariamente con un requisito; può raggruppare lavori coerenti, ma ogni CA applicabile deve essere verificabile separatamente.

### 3.3 Gate di milestone

G-Mxx verifica gli elementi di uscita specificati in §4 e tutte le attività pertinenti effettivamente assegnate al perimetro chiuso. Se un requisito assegnato dipende da uno stadio successivo (ad esempio UI checklist in M08 per dati M05), registrare esplicitamente il residuo, l'owner e la prova finale. La chiusura del prerequisito tecnico non equivale alla chiusura del REQ end-to-end; nessun residuo funzionale ammesso al gate M11/M12. Una milestone può passare una revisione parziale dei contratti senza essere dichiarata completata. I gate di sicurezza, qualità e release non sono sostituibili da autorizzazioni verbali generiche.

## 4. Schede delle dodici milestone

### M01 — Progettazione tecnica

**Ingresso:** HCM-01–16; BOOT-01–11 conclusi e gate H0 autorizzato, Harness configurato prima della progettazione esecutiva.  
**Riferimenti:** HCM-12/13/14/16; REQ-ARC-020.  
**TBD da valutare:** TBD-16, 17, 25, 27. Non sono tutti bloccanti per ogni ticket; usare HCM-12 §7 e HCM-14 §15 per la condizione esatta.

**Pacchetto di lavoro:** Verificare e consolidare baseline e registro, evidenze H0 e configurazione Harness già effettuata in BOOT; riesaminare strumenti e licenze per le attività pertinenti; definire contratti, modelli e criteri per le prime fasi; preparare piano di lavoro Git e dati sintetici. Non duplicare il bootstrap o iniziare M01 prima di H0.

**Gate G-M01:** Baseline revisionata, configurazione Harness verificata, contratti pertinenti e DoR, CI plan e registro rischi disponibili; nessuna autorizzazione implicita a produrre codice o acquistare servizi.

**Strategia di prova:** Review documentale, prova a secco Harness, controllo riferimenti e permessi; L01, L12 per configurazione.

**Evidenze da consegnare:** PR e revisione, record CA/TV e prove aggiuntive pertinenti, decisioni/TBD aggiornati, report di gate con esiti e residui; per attività non implementative usare evidenze documentali e di ambiente, non inventare commit applicativi.

### M02 — Fondazioni

**Ingresso:** M01 conclusa per le specifiche interessate.  
**Riferimenti:** HCM-05/07/08/10/14.  
**TBD da valutare:** TBD-17, 25, 27. Non sono tutti bloccanti per ogni ticket; usare HCM-12 §7 e HCM-14 §15 per la condizione esatta.

**Pacchetto di lavoro:** Monorepo, backend FastAPI, UI React/TS/Vite, base app Android Expo, PostgreSQL, migrazioni, compose, broker/worker, outbox, adattatori mock e storage; pipeline, osservabilità e segreti separati.

**Gate G-M02:** Build riproducibili; dev/CI/staging separati; test DB e broker reali; migrazione da zero; artefatti versionati; errori/retry osservabili; nessun dato reale in test.

**Strategia di prova:** L01–06, L10–12; smoke web/mobile e isolamento ambienti; primi fixture generator.

**Evidenze da consegnare:** PR e revisione, record CA/TV e prove aggiuntive pertinenti, decisioni/TBD aggiornati, report di gate con esiti e residui; per attività non implementative usare evidenze documentali e di ambiente, non inventare commit applicativi.

### M03 — Sicurezza e multitenancy

**Ingresso:** M02: identità tecnica, DB e pipeline disponibili.  
**Riferimenti:** HCM-03/04/07/08/09/10/14; CON-06/07.  
**TBD da valutare:** TBD-09, 10, 11, 12, 13, 22. Non sono tutti bloccanti per ogni ticket; usare HCM-12 §7 e HCM-14 §15 per la condizione esatta.

**Pacchetto di lavoro:** Identità, login/password/2FA facoltativa, account, ruoli e deleghe, scope azienda/sede, RLS, audit, recupero, sessioni e revoche; policy privacy, cifratura e contratto offline; strumenti GDPR e protezioni dei dati.

**Gate G-M03:** Matrice permessi e negazioni dimostrate; RLS anche su job/eventi/export; revoca verificata; nessun accesso implicito del gestore; privacy e retention progettate; gate applicabile prima di esporre dati tenant.

**Strategia di prova:** L01–06, L08, L12; prove due aziende/due sedi, sessioni, wipe simulato, storico e cancellazione lecita; L13 per account.

**Evidenze da consegnare:** PR e revisione, record CA/TV e prove aggiuntive pertinenti, decisioni/TBD aggiornati, report di gate con esiti e residui; per attività non implementative usare evidenze documentali e di ambiente, non inventare commit applicativi.

### M04 — Configurazione aziendale

**Ingresso:** M03: confini tenant, permessi e audit verificati.  
**Riferimenti:** HCM-03/04/07/08/09/14.  
**TBD da valutare:** TBD-18, 21, 22. Non sono tutti bloccanti per ogni ticket; usare HCM-12 §7 e HCM-14 §15 per la condizione esatta.

**Pacchetto di lavoro:** Gestore piattaforma, attivazione tenant, prima Direzione, sedi, cataloghi, parametri ereditati e override, branding e wizard; configurazione guidata, storico e controlli di validità; azienda disattivata senza accesso operativo.

**Gate G-M04:** Onboarding riproducibile con tenant isolati; solo ruoli autorizzati modificano parametri; nuovi valori non cambiano silenziosamente le visite; cataloghi non distruggono lo storico. Il wizard completa la verifica di risorse in M05 e il collaudo M11.

**Strategia di prova:** L02–07, L12–13; UA-12; test deleghe, reset eredità, disattivazione e riattivazione.

**Evidenze da consegnare:** PR e revisione, record CA/TV e prove aggiuntive pertinenti, decisioni/TBD aggiornati, report di gate con esiti e residui; per attività non implementative usare evidenze documentali e di ambiente, non inventare commit applicativi.

### M05 — Risorse

**Ingresso:** M04: sedi, cataloghi e parametri utilizzabili.  
**Riferimenti:** HCM-02–04/06–09/14.  
**TBD da valutare:** TBD-14, 18, 20, 21, 23. Non sono tutti bloccanti per ogni ticket; usare HCM-12 §7 e HCM-14 §15 per la condizione esatta.

**Pacchetto di lavoro:** Anagrafiche operatori, qualifiche e assegnazioni di sede; turni Excel, pause e prevalenza dell’ultima importazione; disponibilità veicoli, dotazioni per operatore, occupazioni, equipaggi e vincoli di rientro.

**Gate G-M05:** Risorse e disponibilità autorevoli; import con anteprima, esito e conflitti; regole di idoneità, intervalli e assegnazione testate; checklist dati pronte; impossibile doppia occupazione. La conferma end-to-end con visite è completata in M06 e l’app in M08.

**Strategia di prova:** L02–07, L09, L12; test split shift, multiqualifica, veicolo, rientro, trasferimenti e import concorrente; UA-04 in integrazione.

**Evidenze da consegnare:** PR e revisione, record CA/TV e prove aggiuntive pertinenti, decisioni/TBD aggiornati, report di gate con esiti e residui; per attività non implementative usare evidenze documentali e di ambiente, non inventare commit applicativi.

### M06 — Richieste e pianificazione ordinaria

**Ingresso:** M03–05 per i contratti effettivamente utilizzati.  
**Riferimenti:** HCM-02/03/06/07/08/09/14; CON-03.  
**TBD da valutare:** TBD-02, 04, 05, 14, 18, 25. Non sono tutti bloccanti per ogni ticket; usare HCM-12 §7 e HCM-14 §15 per la condizione esatta.

**Pacchetto di lavoro:** Anagrafiche minime, richieste singole/multiple/ricorrenti, ciclo di vita, proposte e slot ordinari, conferme parziali, modifiche, cancellazioni, storico; hub calendario e tabella, bozze, filtri, concorrenza.

**Gate G-M06:** Flusso richiesta→slot→conferma atomica verificato con UI e API; solo risorse idonee; orario concordato distinto, nessuna conferma silenziosa, stati fattibilità separati; slot ricalcolati al commit. Gestione avanzata ricorrenze e urgenze integrata in M07.

**Strategia di prova:** L02–07, L09, L12–13; UA-01/02/05; prove primo commit valido, scadenze, retry, impossibilità e provider mock.

**Evidenze da consegnare:** PR e revisione, record CA/TV e prove aggiuntive pertinenti, decisioni/TBD aggiornati, report di gate con esiti e residui; per attività non implementative usare evidenze documentali e di ambiente, non inventare commit applicativi.

### M07 — Ottimizzazione avanzata

**Ingresso:** M05–06: risorse, vincoli e conferma disponibili.  
**Riferimenti:** HCM-03/05/06/07/08/14; CON-01/04/05.  
**TBD da valutare:** TBD-01, 06, 07, 08, 14, 18, 26. Non sono tutti bloccanti per ogni ticket; usare HCM-12 §7 e HCM-14 §15 per la condizione esatta.

**Pacchetto di lavoro:** Selettore adattivo, motore OR-Tools e algoritmi Python, validatore indipendente, urgenze con priorità territoriale, ricorrenze e continuità, ripianificazione per assenze/guasti/ritardi; job con priorità e timeout.

**Gate G-M07:** Soluzioni valide prima di esposizione; confronto con oracoli piccoli, esiti timeout distinti, scenari fino a tre ove previsto, costi e ritardi entro regole; niente modifica senza approvazione; benchmark ripetibili con metriche e parametri registrati.

**Strategia di prova:** L02–06, L09–11, L13; UA-03/04; MICRO, DENSE, LONG, FAIL; verifiche del validatore non dipendenti dal solver.

**Evidenze da consegnare:** PR e revisione, record CA/TV e prove aggiuntive pertinenti, decisioni/TBD aggiornati, report di gate con esiti e residui; per attività non implementative usare evidenze documentali e di ambiente, non inventare commit applicativi.

### M08 — Esecuzione e logistica

**Ingresso:** M03, M05–07 per i flussi integrati.  
**Riferimenti:** HCM-03/04/05/06/07/08/09/14; CON-01/02/06.  
**TBD da valutare:** TBD-03, 05, 09, 10, 13, 18, 19, 23, 25. Non sono tutti bloccanti per ogni ticket; usare HCM-12 §7 e HCM-14 §15 per la condizione esatta.

**Pacchetto di lavoro:** Agenda Android, mappa, checklist, navigazione, arrivo/inizio/fine/interruzione/non esecuzione, cache cifrata e sync, revoche, conflitti, consegna; ETA, mappa hub e GPS veicolare simulato; rettifiche, riaperture e anomalie.

**Gate G-M08:** Visite confermate visibili immediatamente; sync idempotente, nessuna doppia visita in riassegnazione critica; ETA separati, stato reale corretto, push on-shift e alert; GPS reale solo dopo gate giuridici/tecnici.

**Strategia di prova:** L02–09, L11–13; UA-06/07/08; profili OFFLINE/FAIL, dispositivi reali, revoca e update, clock e trasferimenti.

**Evidenze da consegnare:** PR e revisione, record CA/TV e prove aggiuntive pertinenti, decisioni/TBD aggiornati, report di gate con esiti e residui; per attività non implementative usare evidenze documentali e di ambiente, non inventare commit applicativi.

### M09 — Comunicazioni

**Ingresso:** M03–05; contratti di sync/notifica M08 stabilizzati per il lavoro parallelo.  
**Riferimenti:** HCM-03/04/05/07/08/09/14; CON-06/07.  
**TBD da valutare:** TBD-10, 13, 18, 22, 23. Non sono tutti bloccanti per ogni ticket; usare HCM-12 §7 e HCM-14 §15 per la condizione esatta.

**Pacchetto di lavoro:** Chat di sede e individuale, messaggi urgenti e presa in carico/riassegnazione, presenza, allegati con controllo e ricerca, annunci e archivio; coda offline e notifiche entro turno.

**Gate G-M09:** Autorizzazioni e retention anche su ricerca/OCR/allegati; messaggi immutabili ordinariamente, nessuna telefonia integrata; notifiche rispettano turni e assenze, annunci lettura/archivio, retry deduplicati.

**Strategia di prova:** L02–08, L11–13; UA-09; upload ostili, ricerca cross-tenant negata, chat urgente senza amministrativo disponibile, scope trasferimento.

**Evidenze da consegnare:** PR e revisione, record CA/TV e prove aggiuntive pertinenti, decisioni/TBD aggiornati, report di gate con esiti e residui; per attività non implementative usare evidenze documentali e di ambiente, non inventare commit applicativi.

### M10 — Reporting

**Ingresso:** M03, M05–08: dati operativi/storici e contratti affidabili.  
**Riferimenti:** HCM-03/04/07/08/09/11/14.  
**TBD da valutare:** TBD-06, 07, 13, 24, 25. Non sono tutti bloccanti per ogni ticket; usare HCM-12 §7 e HCM-14 §15 per la condizione esatta.

**Pacchetto di lavoro:** Statistiche Direzione non delegabili, KPI HCM-11, costi storici stimati, confronti multisede dello stesso tenant, report manuali, export autorizzati, cache e job P4 con limiti.

**Gate G-M10:** Calcolo indipendente e casi numerici ripetibili; dati mancanti non zero; stime/effettivi distinti, nessun ranking individuale; non penalizzare job urgenti; nessuna aggregazione cross-tenant.

**Strategia di prova:** L02–07, L10–13; UA-10; test dataset con qualifiche multiple, equipaggi, sede temporanea, denominatore zero, export.

**Evidenze da consegnare:** PR e revisione, record CA/TV e prove aggiuntive pertinenti, decisioni/TBD aggiornati, report di gate con esiti e residui; per attività non implementative usare evidenze documentali e di ambiente, non inventare commit applicativi.

### M11 — Testing integrato e validazione

**Ingresso:** M02–10: evidenze incrementali e integrazioni completate.  
**Riferimenti:** HCM-10/11/12/13/14; REQ-SEC-015 e REQ-ARC-019.  
**TBD da valutare:** TBD-13, 16, 17, 19, 23–27. Non sono tutti bloccanti per ogni ticket; usare HCM-12 §7 e HCM-14 §15 per la condizione esatta.

**Pacchetto di lavoro:** Suite completa, generatore sintetico, UAT, regressioni, prestazioni, stress/spike/soak, fault injection, pentest indipendente, restore, provider limitati e autorizzati; validazione delle formule e dei parametri.

**Gate G-M11:** Requisiti applicabili verificati; nessuna funzionalità approvata assente; ASS/SUP provati; evidenze sul candidato, nessun difetto bloccante; benchmark e sizing misurati; esiti negativi registrati e corretti.

**Strategia di prova:** L01–13; tutti i profili, UA-01–12, scenari TV/GX e preesistenti; review semantica dei collegamenti.

**Evidenze da consegnare:** PR e revisione, record CA/TV e prove aggiuntive pertinenti, decisioni/TBD aggiornati, report di gate con esiti e residui; per attività non implementative usare evidenze documentali e di ambiente, non inventare commit applicativi.

### M12 — Produzione

**Ingresso:** M11 conclusa; gate legali, tecnici, finanziari e aziendali.  
**Riferimenti:** HCM-04/05/08/10/14; REQ-SEC-016 e REQ-ARC-015.  
**TBD da valutare:** TBD-13, 19, 25, 27. Non sono tutti bloccanti per ogni ticket; usare HCM-12 §7 e HCM-14 §15 per la condizione esatta.

**Pacchetto di lavoro:** Selezione/configurazione cloud SEE e backup, provider e credenziali autorizzati, configurazione aziendale e Play release firmata, migrazioni, runbook, assistenza e monitoraggio; rilascio manualmente approvato.

**Gate G-M12:** Candidato effettivo verificato, restore e RPO/RTO misurati, sicurezza e privacy approvate, rollback compatibile, smoke test post-deploy e monitoraggio; nessuna attivazione reale GPS non autorizzata.

**Strategia di prova:** HCM-14 §14 e HCM-10 §17; L10–13, smoke controllato, verifica artefatti e tracciabilità versione reale.

**Evidenze da consegnare:** PR e revisione, record CA/TV e prove aggiuntive pertinenti, decisioni/TBD aggiornati, report di gate con esiti e residui; per attività non implementative usare evidenze documentali e di ambiente, non inventare commit applicativi.

## 5. Parallelizzazione controllata e integrazioni intermedie

| Filone | Anticipo ammesso | Dipendenza che non può essere elusa | Evidenza di integrazione |
|---|---|---|---|
| Hub e Android | Layout, navigazione, componenti, fixture sintetiche dopo M01/M02 | Contratti API e scope M03; dati e regole M04–08 | UI/E2E contro backend effettivo; mock non chiude CA |
| Motore matematico | Oracolo indipendente, simulatore e test di costo in M05–06 | Vincoli HCM-06 e risorse M05; commit M06 | Benchmark e validazione di soluzioni, conflitti di versione |
| Chat e file | Schema e UI dopo scope M03–05; lavoro parallelo a M06–08 | Sync, revoche, notifiche e sessioni integrati in M08 | Test offline, OCR/ricerca, ACL, cancellazione e retry |
| Reporting | Fixture e formule HCM-11; contratto letture | Dati storici effettivi M05–08 e accessi Direzione | Riconciliazione contabile interna delle stime, nessun doppio conteggio |
| Sicurezza e CI | Scansioni, test negazioni, migrazioni e segreti fin da M02 | Gate M03 prima di dati tenant; review continua | Report CI, pentest indipendente M11, evidenze release |
| Integrazioni | Adattatori e simulatori senza chiamate reali | Quote, licenze, autorizzazioni e trattamento dati | Test provider limitati; GPS reale solo dopo gate |
| Infrastruttura | Topologia logica e staging contenuto | Benchmark prima di capacità definitiva e costi | RPO/RTO, monitoraggio, sizing candidato, rollback |

Le fasi possono usare integrazioni dimostrative con dati sintetici; non abilitare dipendenti/pazienti reali o servizi a pagamento senza autorizzazione. Usare branch brevi e contratti versionati. Quando un prerequisito cambia, eseguire le regressioni interessate, non fare fork permanenti dei vincoli o duplicare il modello. P1 urgente resta protetta dalle elaborazioni P4; il carico dei test non usa servizi di produzione.

## 6. Backlog, workflow Git e responsabilità

Il registro delle attività in §10 è l'indice esecutivo preliminare. Importare in GitHub Issues/Projects solo dopo setup del repository e del Harness, senza creare 213 issue indistinte: raggruppare per outcome e dipendenza, conservando tutti gli ID. Una chiave W può apparire in più issue se suddivisa, ma deve avere un unico owner responsabile dell'esito. I due REQ storici restano verifiche. Le integrazioni CON devono essere checklist di più flussi o ticket trasversali esplicitamente giustificati; non raddoppiare le stime. Modello di scheda:

```yaml
work_key: W-XXX-001
milestone: Mxx
requirement_ids: []
acceptance_ids: []
verification_ids: []
source_revision: null
spec_refs: []
owner_logical: null
owner_person: null
prerequisites: []
blocking_tbd: []
nonblocking_tbd: []
implementation_status: NOT_STARTED
verification_status: NOT_RUN
estimate: null
actual_effort: null
pull_requests: []
evidence_refs: []
risks: []
```

Gli stati ereditano HCM-13: NOT_STARTED, IN_PROGRESS, IN_REVIEW, IMPLEMENTED, BLOCKED, NOT_APPLICABLE per l'implementazione; NOT_RUN, PASS, FAIL, BLOCKED, NOT_APPLICABLE per la verifica. Le transizioni richiedono evidenza e motivazione; il merge non implica PASS. I dati personali, segreti, indirizzi reali e dump non vanno in issue, PR o log. Revisione obbligatoria secondo le regole del Harness, separare sviluppo e approvazione di produzione. La granularità di ticket, le etichette e l'automazione saranno definite in HCM-16 senza cambiare ID.

| Responsabilità di progetto (non ruolo applicativo) | Compito |
|---|---|
| Titolare/referente aziendale | Decisioni sostanziali, validazione UAT, budget e approvazione aziendale di release |
| Coordinamento tecnico | Dipendenze, DoR/DoD, ADR, tracciabilità, analisi impatto e controllo dei gate |
| Implementatore/agente | Esegue attività autorizzate, propone modifiche, produce test e documentazione; non si auto-autorizza nuove funzionalità |
| Revisore tecnico | Controlla semantica, sicurezza, concorrenza e regressioni; non riduce requisiti per far passare test |
| Verifica matematica | Controllo indipendente dal generatore, corpus riproducibile e benchmark |
| Responsabili autorizzati sicurezza/privacy/infrastruttura | Gate specifici, incidenti, pentest, legalità, ripristino, accessi e rilascio |

Le persone concrete, la disponibilità e le eventuali forniture esterne non sono ancora assegnate. L'agente può ricoprire compiti tecnici nei limiti del suo ambiente ma non sostituisce le autorizzazioni umane o una verifica indipendente quando prevista.

## 7. Pianificazione di tempi, capacità e costi

Non sono fissate durate, date di consegna, budget o numero di sviluppatori. Definire in M01 il metodo di stima per ticket: scomporre analisi, implementazione, review, test, documentazione e integrazione; distinguere impegno (ore/persona) e durata calendario; identificare vincoli di capacità e dipendenze, rivalutare dopo i primi task misurati. Usare intervalli motivati, non sommare stime parallele come se fossero una sequenza. Non attribuire una capacità fittizia agli agenti AI: misurare anche il tempo umano di revisione, collaudo e decisione. Registrare dipendenze esterne e latenza di approvazione separatamente. Una previsione sarà attendibile solo con un backlog dimensionato e disponibilità verificate.

I costi sono distinti in sviluppo/review, strumenti/licenze consentite, provider di mappe/email/push/storage, test e sicurezza, hardware GPS/SIM, capacità cloud e manutenzione. Non si introduce un solver a pagamento. L'infrastruttura definitiva si dimensiona con HCM-10 §14 e HCM-14 §8; confrontare profili di carico e misure sulla configurazione candidata. Non selezionare un provider, acquistare risorse, attivare account a pagamento o accettare condizioni contrattuali per conto del titolare. Budget, scostamenti sostanziali, cambi di perimetro, geolocalizzazione e rischio residuo richiedono decisione esplicita quando maturi. Il TBD-27 resta aperto per tali parti e per HCM-16.

## 8. Registro di controllo, rischi e decisioni aperte

| Rischio/gate | Azione | Momento di controllo |
|---|---|---|
| Specifiche parziali o conflitti con fonte | Registrare discrepanza, applicare HCM-12, non inventare comportamento; TBD-16 | M01 e ogni DoR |
| Violazione isolamento o escalation | Bloccare esposizione dati, test RLS e autorizzazioni anche asincrone | M03 e regressioni |
| Doppia occupazione/visita | Commit atomico, versioni, exclusion constraints; blocco riassegnazione offline | M05–08, M11 |
| Modello troppo lento o non affidabile | Oracolo indipendente, ricerca adattiva e benchmark; non rilassare hard constraint | M07 e M11 |
| Dipendenza provider/limiti di licenza | Mock, circuit breaker, verifica condizioni e costi prima di uso reale | M01, M07–08, M11–12 |
| Scadenza/revoca offline | Autorizzazione limitata, verifica riconnessione, trattamento pendenti esplicito | M03, M08–09 |
| Privacy GPS e retention | Verifica giuridica e tecnica prima di attivazione; evitare raccolte non necessarie | M03, M08, M11–12 |
| Carico report e code | Priorità, risorse limitate, misure P4 vs P1 e carico concorrente | M02, M07, M10–11 |
| Backup/restore incompleto | Ripristino testato con dati coerenti, cancellazioni lecite e recovery | M02, M03, M11–12 |
| Harness con poteri eccessivi | Permessi minimi, sandbox e gate umani, niente credenziali produzione | M01/HCM-16, continuo |
| Mancanza evidenze test | Non chiudere REQ; classificare difetto o BLOCKED e rieseguire | Ogni milestone |

Le condizioni dettagliate restano in HCM-12 §7–8. Il registro non chiude TBD in modo implicito e non introduce ulteriori funzionalità. Gli aspetti puramente ingegneristici compatibili possono essere risolti autonomamente e tracciati; modifiche significative a costi, funzionalità, responsabilità o trattamento dati richiedono approvazione. La verifica letterale della conversazione originaria e dei prototipi resta aperta; non dichiarare completezza assoluta rispetto a fonti non disponibili.

## 9. Controllo avanzamento e release

Per ogni milestone pubblicare un record datato con prerequisiti, attività previste/effettive, stato implementazione, stato verifica, criteri non soddisfatti, evidenze, TBD e azioni residue. Contare distintamente requisiti vigenti numerati (190), riconciliazioni trasversali (21), voci storiche non autonome (2), test previsti ed eseguiti. Le percentuali documentali sono indipendenti da codice e validazione; non fare media dei progressi di fasi eterogenee. Per il go-live applicare la checklist TST-029 di HCM-14 integralmente: funzionalità vigenti, evidenze sul candidato, regressioni, sicurezza indipendente, privacy/fornitori, UAT, benchmark e sizing, backup e ripristino, compatibilità Android, integrazioni e approvazione umana. Un blocco legale GPS non autorizza l'attivazione, né la rimozione silenziosa del requisito: se permane, sottoporre la scelta al titolare. Gate M12 non sostituisce test effettivi. La roadmap non costituisce un'autorizzazione al deploy.

## 10. Indice dei pacchetti di lavoro per milestone

Le seguenti tabelle riprendono esattamente REQ, attività e milestone da HCM-13 §5, associandoli ai casi base TV e agli scenari aggiuntivi di HCM-14 §16. Per il comportamento, i vincoli e i CA completi consultare HCM-02; per i gate candidati consultare le righe HCM-13/14. Non sono date, ticket aperti, stati PASS o prove di implementazione. L'owner logico è quello originario HCM-13; non indica una persona. Stato iniziale per tutte le righe NOT_STARTED/NOT_RUN salvo le due storiche (NOT_APPLICABLE implementazione autonoma / NOT_RUN regressione). Le assegnazioni indicano il lavoro principale, non il primo o ultimo momento di applicazione del requisito.

### M01 — Progettazione tecnica

| Origine | Requisito e titolo | Attività HCM-13 | Owner logico | CA / caso base HCM-14 | Scenari aggiuntivi | TBD candidati |
|---|---|---|---|---|---|---|
| 8.1.20 | `REQ-ARC-020` — Sviluppo per milestone | W-ARC-020 | team tecnico / governance | `CA-ARC-020-01` / `TV-ARC-020` | GX-ARC-020 | TBD-17, TBD-25, TBD-26, TBD-27 |

### M02 — Fondazioni

| Origine | Requisito e titolo | Attività HCM-13 | Owner logico | CA / caso base HCM-14 | Scenari aggiuntivi | TBD candidati |
|---|---|---|---|---|---|---|
| 6.1.13 | `REQ-SEC-013` — Backup e ripristino | W-SEC-013 | infrastruttura; Audit & Privacy | `CA-SEC-013-01` / `TV-SEC-013` | HCM-02:INT-10; HCM-02:INT-17; HCM-04:SV-29 | TBD-13, TBD-25 |
| 6.1.14 | `REQ-SEC-014` — Cifratura e segreti | W-SEC-014 | Identity & Access; infrastruttura | `CA-SEC-014-01` / `TV-SEC-014` | HCM-04:SV-30 | TBD-09, TBD-10, TBD-11, TBD-12, TBD-13, TBD-22, TBD-25 |
| 8.1.1 | `REQ-ARC-001` — Architettura a monolite modulare e worker | W-ARC-001 | Jobs & Integration; backend/worker | `CA-ARC-001-01` / `TV-ARC-001` | HCM-05:ARCH-VAL-001; HCM-05:ARCH-VAL-002; HCM-05:ARCH-VAL-022 | TBD-17, TBD-25, TBD-26, TBD-27 |
| 8.1.2 | `REQ-ARC-002` — Stack backend | W-ARC-002 | backend FastAPI | `CA-ARC-002-01` / `TV-ARC-002` | HCM-05:ARCH-VAL-003; HCM-05:ARCH-VAL-025 | TBD-17, TBD-25, TBD-26, TBD-27 |
| 8.1.3 | `REQ-ARC-003` — Stack hub | W-ARC-003 | hub web React | `CA-ARC-003-01` / `TV-ARC-003` | HCM-05:ARCH-VAL-005; HCM-05:ARCH-VAL-010; HCM-05:ARCH-VAL-025 | TBD-17, TBD-25, TBD-26, TBD-27 |
| 8.1.4 | `REQ-ARC-004` — Stack Android | W-ARC-004 | Android | `CA-ARC-004-01` / `TV-ARC-004` | HCM-05:ARCH-VAL-011; HCM-05:ARCH-VAL-024 | TBD-17, TBD-25, TBD-26, TBD-27 |
| 8.1.7 | `REQ-ARC-007` — Code e priorità dei job | W-ARC-007 | Jobs & Integration | `CA-ARC-007-01` / `TV-ARC-007` | HCM-02:INT-14; HCM-05:ARCH-VAL-002; HCM-05:ARCH-VAL-009 | TBD-17, TBD-25, TBD-26, TBD-27 |
| 8.1.8 | `REQ-ARC-008` — Aggiornamenti in tempo reale | W-ARC-008 | Notification & Sync; Jobs & Integration | `CA-ARC-008-01` / `TV-ARC-008` | HCM-05:ARCH-VAL-008; HCM-05:ARCH-VAL-010; HCM-05:ARCH-VAL-014 | TBD-17, TBD-25, TBD-26, TBD-27 |
| 8.1.10 | `REQ-ARC-010` — Storage allegati | W-ARC-010 | Attachments & Search | `CA-ARC-010-01` / `TV-ARC-010` | HCM-04:SV-21; HCM-05:ARCH-VAL-015; HCM-05:ARCH-VAL-021 | TBD-17, TBD-25, TBD-26, TBD-27 |
| 8.1.11 | `REQ-ARC-011` — Cache selettiva | W-ARC-011 | Jobs & Integration; cache | `CA-ARC-011-01` / `TV-ARC-011` | HCM-05:ARCH-VAL-016 | TBD-17, TBD-25, TBD-26, TBD-27 |
| 8.1.12 | `REQ-ARC-012` — Osservabilità | W-ARC-012 | Jobs & Integration; osservabilità | `CA-ARC-012-01` / `TV-ARC-012` | HCM-05:ARCH-VAL-020 | TBD-17, TBD-25, TBD-26, TBD-27 |
| 8.1.13 | `REQ-ARC-013` — Distribuzione containerizzata | W-ARC-013 | infrastruttura / container | `CA-ARC-013-01` / `TV-ARC-013` | HCM-05:ARCH-VAL-022 | TBD-17, TBD-25, TBD-26, TBD-27 |
| 8.1.14 | `REQ-ARC-014` — Continuous Delivery controllata | W-ARC-014 | CI/CD; team tecnico | `CA-ARC-014-01` / `TV-ARC-014` | HCM-05:ARCH-VAL-023; HCM-05:ARCH-VAL-025 | TBD-17, TBD-25, TBD-26, TBD-27 |
| 8.1.16 | `REQ-ARC-016` — Adattatori integrazioni | W-ARC-016 | Jobs & Integration | `CA-ARC-016-01` / `TV-ARC-016` | HCM-02:INT-13; HCM-05:ARCH-VAL-017; HCM-05:ARCH-VAL-018 | TBD-17, TBD-25, TBD-26, TBD-27 |
| 8.1.17 | `REQ-ARC-017` — Integrità del database | W-ARC-017 | PostgreSQL; Scheduling; tutti i moduli | `CA-ARC-017-01` / `TV-ARC-017` | HCM-02:INT-01; HCM-02:INT-14; HCM-03:SC-03-02; HCM-03:SC-03-11; HCM-05:ARCH-VAL-003; HCM-05:ARCH-VAL-004; HCM-05:ARCH-VAL-006; HCM-05:ARCH-VAL-008 | TBD-17, TBD-25, TBD-26, TBD-27 |

### M03 — Sicurezza e multitenancy

| Origine | Requisito e titolo | Attività HCM-13 | Owner logico | CA / caso base HCM-14 | Scenari aggiuntivi | TBD candidati |
|---|---|---|---|---|---|---|
| 1.3.7 | `REQ-LIF-007` — Ruoli e autorizzazioni | W-LIF-007 | Identity & Access | `CA-LIF-007-01` / `TV-LIF-007` | HCM-04:SV-04 | TBD-04, TBD-05 |
| 1.3.8 | `REQ-LIF-008` — Storici separati | W-LIF-008 | Audit & Privacy | `CA-LIF-008-01` / `TV-LIF-008` | HCM-03:SC-03-23 | TBD-04, TBD-05 |
| 3.4.16 | `REQ-HUB-016` — Una sede operativa alla volta | W-HUB-016 | Identity & Access; hub web | `CA-HUB-016-01` / `TV-HUB-016` | HCM-03:SC-03-03 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| 3.5.11 | `REQ-APP-011` — Accesso persistente Android | W-APP-011 | Android; Identity & Access | `CA-APP-011-01` / `TV-APP-011` | GX-APP-011 | TBD-09, TBD-10, TBD-13, TBD-23 |
| 6.1.1 | `REQ-SEC-001` — RBAC e permessi individuali | W-SEC-001 | Identity & Access; Audit & Privacy | `CA-SEC-001-01` / `TV-SEC-001` | HCM-02:INT-11; HCM-03:SC-03-24; HCM-04:SV-03; HCM-04:SV-04; HCM-04:SV-06; HCM-04:SV-07; HCM-04:SV-08 | TBD-09, TBD-10, TBD-11, TBD-12, TBD-13, TBD-22, TBD-25 |
| 6.1.2 | `REQ-SEC-002` — Gestione account e risorse umane operative | W-SEC-002 | Identity & Access; Audit & Privacy | `CA-SEC-002-01` / `TV-SEC-002` | HCM-02:INT-11; HCM-03:SC-03-24; HCM-04:SV-02; HCM-04:SV-03; HCM-04:SV-09; HCM-04:SV-12 | TBD-09, TBD-10, TBD-11, TBD-12, TBD-13, TBD-22, TBD-25 |
| 6.1.3 | `REQ-SEC-003` — Autenticazione | W-SEC-003 | Identity & Access; Audit & Privacy | `CA-SEC-003-01` / `TV-SEC-003` | HCM-04:SV-10 | TBD-09, TBD-10, TBD-11, TBD-12, TBD-13, TBD-22, TBD-25 |
| 6.1.4 | `REQ-SEC-004` — Sessioni persistenti | W-SEC-004 | Identity & Access; Audit & Privacy | `CA-SEC-004-01` / `TV-SEC-004` | HCM-04:SV-13; HCM-04:SV-18 | TBD-09, TBD-10, TBD-11, TBD-12, TBD-13, TBD-22, TBD-25 |
| 6.1.5 | `REQ-SEC-005` — Recupero accesso | W-SEC-005 | Identity & Access; Audit & Privacy | `CA-SEC-005-01` / `TV-SEC-005` | HCM-04:SV-11 | TBD-09, TBD-10, TBD-11, TBD-12, TBD-13, TBD-22, TBD-25 |
| 6.1.6 | `REQ-SEC-006` — Sessioni simultanee | W-SEC-006 | Identity & Access; Audit & Privacy | `CA-SEC-006-01` / `TV-SEC-006` | HCM-02:INT-09; HCM-04:SV-13; HCM-04:SV-16 | TBD-09, TBD-10, TBD-11, TBD-12, TBD-13, TBD-22, TBD-25 |
| 6.1.7 | `REQ-SEC-007` — Protezione locale Android e cancellazione remota | W-SEC-007 | Identity & Access; Audit & Privacy | `CA-SEC-007-01` / `TV-SEC-007` | HCM-02:INT-09; HCM-03:SC-03-22; HCM-04:SV-18; HCM-04:SV-19; HCM-04:SV-32 | TBD-09, TBD-10, TBD-11, TBD-12, TBD-13, TBD-22, TBD-25 |
| 6.1.8 | `REQ-SEC-008` — Conservazione, cancellazione e anonimizzazione | W-SEC-008 | Identity & Access; Audit & Privacy | `CA-SEC-008-01` / `TV-SEC-008` | HCM-02:INT-10; HCM-03:SC-03-23; HCM-04:SV-23; HCM-04:SV-24; HCM-04:SV-29 | TBD-09, TBD-10, TBD-11, TBD-12, TBD-13, TBD-22, TBD-25 |
| 6.1.9 | `REQ-SEC-009` — Audit di sicurezza | W-SEC-009 | Identity & Access; Audit & Privacy | `CA-SEC-009-01` / `TV-SEC-009` | HCM-02:INT-11; HCM-03:SC-03-23; HCM-03:SC-03-24; HCM-04:SV-03; HCM-04:SV-06; HCM-04:SV-28 | TBD-09, TBD-10, TBD-11, TBD-12, TBD-13, TBD-22, TBD-25 |
| 6.1.11 | `REQ-SEC-011` — Strumenti GDPR delegabili | W-SEC-011 | Identity & Access; Audit & Privacy | `CA-SEC-011-01` / `TV-SEC-011` | HCM-02:INT-10; HCM-02:INT-11; HCM-03:SC-03-23; HCM-03:SC-03-24; HCM-04:SV-07; HCM-04:SV-22; HCM-04:SV-23 | TBD-09, TBD-10, TBD-11, TBD-12, TBD-13, TBD-22, TBD-25 |
| 6.1.12 | `REQ-SEC-012` — Risposta agli incidenti | W-SEC-012 | Identity & Access; Audit & Privacy | `CA-SEC-012-01` / `TV-SEC-012` | HCM-04:SV-19; HCM-04:SV-28 | TBD-09, TBD-10, TBD-11, TBD-12, TBD-13, TBD-22, TBD-25 |
| 8.1.5 | `REQ-ARC-005` — Isolamento multi-tenant | W-ARC-005 | Identity & Access; PostgreSQL/RLS; tutti i moduli | `CA-ARC-005-01` / `TV-ARC-005` | HCM-02:INT-16; HCM-04:SV-01; HCM-04:SV-04; HCM-04:SV-14; HCM-04:SV-15; HCM-05:ARCH-VAL-005; HCM-05:ARCH-VAL-006; HCM-05:ARCH-VAL-007; HCM-05:ARCH-VAL-015 | TBD-17, TBD-25, TBD-26, TBD-27 |
| CON-06 | `REQ-OFF-001` — Validità offline limitata | W-OFF-001 (integrazione CON) | Identity & Access; Notification & Sync; Android | `CA-OFF-001-01` / `TV-OFF-001` | HCM-02:INT-09; HCM-03:SC-03-14; HCM-03:SC-03-22; HCM-04:SV-18; HCM-04:SV-19; HCM-04:SV-31 | TBD-09, TBD-10 |
| CON-06 | `REQ-OFF-002` — Revoca alla riconnessione | W-OFF-002 (integrazione CON) | Identity & Access; Notification & Sync; Android | `CA-OFF-002-01` / `TV-OFF-002` | HCM-02:INT-09; HCM-03:SC-03-22; HCM-04:SV-18; HCM-04:SV-19; HCM-04:SV-31 | TBD-09, TBD-10 |
| CON-06 | `REQ-OFF-003` — Scadenza e revoca distinte | W-OFF-003 (integrazione CON) | Identity & Access; Notification & Sync; Android | `CA-OFF-003-01` / `TV-OFF-003` | HCM-02:INT-09; HCM-03:SC-03-22; HCM-04:SV-18; HCM-04:SV-19; HCM-04:SV-31 | TBD-09, TBD-10 |
| CON-07 | `REQ-HIS-001` — Immutabilità operativa | W-HIS-001 (integrazione CON) | Audit & Privacy; Messaging & Announcements | `CA-HIS-001-01` / `TV-HIS-001` | HCM-02:INT-10; HCM-03:SC-03-23; HCM-04:SV-22; HCM-04:SV-23; HCM-04:SV-24; HCM-04:SV-29 | TBD-11, TBD-12, TBD-13 |
| CON-07 | `REQ-HIS-002` — Cancellazione lecita | W-HIS-002 (integrazione CON) | Audit & Privacy; Messaging & Announcements | `CA-HIS-002-01` / `TV-HIS-002` | HCM-02:INT-10; HCM-03:SC-03-23; HCM-04:SV-22; HCM-04:SV-23; HCM-04:SV-24; HCM-04:SV-29 | TBD-11, TBD-12, TBD-13 |
| CON-07 | `REQ-HIS-003` — Conservazione lecita | W-HIS-003 (integrazione CON) | Audit & Privacy; Messaging & Announcements | `CA-HIS-003-01` / `TV-HIS-003` | HCM-02:INT-10; HCM-03:SC-03-23; HCM-04:SV-22; HCM-04:SV-23; HCM-04:SV-24; HCM-04:SV-29 | TBD-11, TBD-12, TBD-13 |

### M04 — Configurazione aziendale

| Origine | Requisito e titolo | Attività HCM-13 | Owner logico | CA / caso base HCM-14 | Scenari aggiuntivi | TBD candidati |
|---|---|---|---|---|---|---|
| 7.1.1 | `REQ-CFG-001` — Attivazione delle aziende | W-CFG-001 | Organization & Config; Workforce | `CA-CFG-001-01` / `TV-CFG-001` | HCM-02:INT-16; HCM-04:SV-01 | TBD-18, TBD-20, TBD-21, TBD-22 |
| 7.1.2 | `REQ-CFG-002` — Parametri azienda e sede | W-CFG-002 | Organization & Config; Workforce | `CA-CFG-002-01` / `TV-CFG-002` | HCM-02:INT-15; HCM-03:SC-03-25; HCM-03:SC-03-26 | TBD-18, TBD-20, TBD-21, TBD-22 |
| 7.1.3 | `REQ-CFG-003` — Delega configurazione | W-CFG-003 | Organization & Config; Workforce | `CA-CFG-003-01` / `TV-CFG-003` | HCM-02:INT-15; HCM-03:SC-03-24; HCM-04:SV-08 | TBD-18, TBD-20, TBD-21, TBD-22 |
| 7.1.4 | `REQ-CFG-004` — Configurazione guidata | W-CFG-004 | Organization & Config; Workforce | `CA-CFG-004-01` / `TV-CFG-004` | HCM-02:INT-15; HCM-03:SC-03-25 | TBD-18, TBD-20, TBD-21, TBD-22 |
| 7.1.5 | `REQ-CFG-005` — Personalizzazione del marchio | W-CFG-005 | Organization & Config; Workforce | `CA-CFG-005-01` / `TV-CFG-005` | GX-CFG-005 | TBD-18, TBD-20, TBD-21, TBD-22 |
| 7.1.6 | `REQ-CFG-006` — Prodotto unico completo | W-CFG-006 | Organization & Config; Workforce | `CA-CFG-006-01` / `TV-CFG-006` | HCM-02:INT-16 | TBD-18, TBD-20, TBD-21, TBD-22 |
| 7.1.7 | `REQ-CFG-007` — Cataloghi qualifiche e risorse | W-CFG-007 | Organization & Config; Workforce | `CA-CFG-007-01` / `TV-CFG-007` | GX-CFG-007 | TBD-18, TBD-20, TBD-21, TBD-22 |
| 7.1.9 | `REQ-CFG-009` — Disattivazione azienda | W-CFG-009 | Organization & Config; Workforce | `CA-CFG-009-01` / `TV-CFG-009` | HCM-04:SV-31 | TBD-18, TBD-20, TBD-21, TBD-22 |
| 7.1.10 | `REQ-CFG-010` — Onboarding guidato | W-CFG-010 | Organization & Config; Workforce | `CA-CFG-010-01` / `TV-CFG-010` | HCM-02:INT-16 | TBD-18, TBD-20, TBD-21, TBD-22 |

### M05 — Risorse

| Origine | Requisito e titolo | Attività HCM-13 | Owner logico | CA / caso base HCM-14 | Scenari aggiuntivi | TBD candidati |
|---|---|---|---|---|---|---|
| 1.2.5 | `REQ-REQ-005` — Checklist attrezzature | W-REQ-005 | Fleet & Equipment; Android | `CA-REQ-005-01` / `TV-REQ-005` | HCM-03:SC-03-27 | TBD-21, TBD-23 |
| 2.1.1 | `REQ-STA-001` — Qualifiche multiple | W-STA-001 | Workforce; Scheduling | `CA-STA-001-01` / `TV-STA-001` | GX-STA-001 | TBD-05, TBD-14, TBD-20 |
| 2.1.2 | `REQ-STA-002` — Sede principale e trasferimenti | W-STA-002 | Workforce; Scheduling | `CA-STA-002-01` / `TV-STA-002` | HCM-02:INT-09; HCM-03:SC-03-03; HCM-04:SV-05 | TBD-05, TBD-14, TBD-20 |
| 2.1.3 | `REQ-STA-003` — Turni da Excel | W-STA-003 | Workforce; Scheduling | `CA-STA-003-01` / `TV-STA-003` | GX-STA-003 | TBD-05, TBD-14, TBD-20 |
| 2.1.5 | `REQ-STA-005` — Turni spezzati e pause | W-STA-005 | Workforce; Scheduling | `CA-STA-005-01` / `TV-STA-005` | GX-STA-005 | TBD-05, TBD-14, TBD-20 |
| 2.1.6 | `REQ-STA-006` — Straordinari e sforamenti | W-STA-006 | Workforce; Scheduling | `CA-STA-006-01` / `TV-STA-006` | HCM-03:SC-03-02; HCM-03:SC-03-06 | TBD-05, TBD-14, TBD-20 |
| 2.1.7 | `REQ-STA-007` — Abilitazione alla guida | W-STA-007 | Workforce; Scheduling | `CA-STA-007-01` / `TV-STA-007` | GX-STA-007 | TBD-05, TBD-14, TBD-20 |
| 2.1.8 | `REQ-STA-008` — Continuità operatore-paziente | W-STA-008 | Workforce; Scheduling | `CA-STA-008-01` / `TV-STA-008` | HCM-03:SC-03-09 | TBD-05, TBD-14, TBD-20 |
| 2.1.9 | `REQ-STA-009` — Nessuna preferenza individuale | W-STA-009 | Workforce; Scheduling | `CA-STA-009-01` / `TV-STA-009` | GX-STA-009 | TBD-05, TBD-14, TBD-20 |
| 2.1.11 | `REQ-STA-011` — Idoneità per qualifica | W-STA-011 | Workforce; Scheduling | `CA-STA-011-01` / `TV-STA-011` | GX-STA-011 | TBD-05, TBD-14, TBD-20 |
| 2.1.14 | `REQ-STA-014` — Nuova importazione autorevole | W-STA-014 | Workforce; Scheduling | `CA-STA-014-01` / `TV-STA-014` | HCM-02:INT-02; HCM-03:SC-03-10; HCM-03:SC-03-25 | TBD-05, TBD-14, TBD-20 |
| 2.1.15 | `REQ-STA-015` — Prevalenza dell'ultimo Excel | W-STA-015 | Workforce; Scheduling | `CA-STA-015-01` / `TV-STA-015` | HCM-02:INT-02; HCM-03:SC-03-10 | TBD-05, TBD-14, TBD-20 |
| 2.1.16 | `REQ-STA-016` — Fattibilità entro il turno | W-STA-016 | Workforce; Scheduling | `CA-STA-016-01` / `TV-STA-016` | HCM-02:INT-02; HCM-02:INT-07; HCM-03:SC-03-01; HCM-03:SC-03-02; HCM-03:SC-03-11 | TBD-05, TBD-14, TBD-20 |
| 3.1.1 | `REQ-VEH-002` — Anagrafica e calendario veicoli | W-VEH-002 | Fleet & Equipment; Scheduling | `CA-VEH-002-01` / `TV-VEH-002` | GX-VEH-002 | TBD-14, TBD-18, TBD-19 |
| 3.1.2 | `REQ-VEH-001` — Assegnazione automatica dei veicoli | W-VEH-001 | Fleet & Equipment; Scheduling | `CA-VEH-001-01` / `TV-VEH-001` | HCM-02:INT-01; HCM-03:SC-03-02; HCM-03:SC-03-11 | TBD-14, TBD-18, TBD-19 |
| 3.1.3 | `REQ-VEH-003` — Equipaggi dinamici | W-VEH-003 | Fleet & Equipment; Scheduling | `CA-VEH-003-01` / `TV-VEH-003` | HCM-02:INT-07; HCM-03:SC-03-04 | TBD-14, TBD-18, TBD-19 |
| 3.1.4 | `REQ-VEH-004` — Stabilità del veicolo nel turno | W-VEH-004 | Fleet & Equipment; Scheduling | `CA-VEH-004-01` / `TV-VEH-004` | HCM-02:INT-07 | TBD-14, TBD-18, TBD-19 |
| 3.1.6 | `REQ-VEH-006` — Attrezzature per operatore | W-VEH-006 | Fleet & Equipment; Scheduling | `CA-VEH-006-01` / `TV-VEH-006` | GX-VEH-006 | TBD-14, TBD-18, TBD-19 |
| 3.1.7 | `REQ-VEH-007` — Riutilizzo del mezzo al rientro | W-VEH-007 | Fleet & Equipment; Scheduling | `CA-VEH-007-01` / `TV-VEH-007` | GX-VEH-007 | TBD-14, TBD-18, TBD-19 |
| 3.1.8 | `REQ-VEH-008` — Indisponibilità manuale veicolo | W-VEH-008 | Fleet & Equipment; Scheduling | `CA-VEH-008-01` / `TV-VEH-008` | HCM-03:SC-03-25 | TBD-14, TBD-18, TBD-19 |
| 7.1.8 | `REQ-CFG-008` — Importazione Excel configurabile | W-CFG-008 | Organization & Config; Workforce | `CA-CFG-008-01` / `TV-CFG-008` | GX-CFG-008 | TBD-18, TBD-20, TBD-21, TBD-22 |

### M06 — Richieste e pianificazione ordinaria

| Origine | Requisito e titolo | Attività HCM-13 | Owner logico | CA / caso base HCM-14 | Scenari aggiuntivi | TBD candidati |
|---|---|---|---|---|---|---|
| 1.2.1 | `REQ-REQ-001` — Anagrafica minima del paziente | W-REQ-001 | Patient & Requests; Scheduling | `CA-REQ-001-01` / `TV-REQ-001` | GX-REQ-001 | TBD-13, TBD-22 |
| 1.2.2 | `REQ-REQ-002` — Catalogo aziendale delle prestazioni | W-REQ-002 | Patient & Requests; Scheduling | `CA-REQ-002-01` / `TV-REQ-002` | HCM-03:SC-03-04 | TBD-21 |
| 1.2.3 | `REQ-REQ-003` — Prestazioni singole e ricorrenti | W-REQ-003 | Patient & Requests; Scheduling | `CA-REQ-003-01` / `TV-REQ-003` | HCM-03:SC-03-08 | TBD-04 |
| 1.2.4 | `REQ-REQ-004` — Priorità operativa | W-REQ-004 | Patient & Requests; Scheduling | `CA-REQ-004-01` / `TV-REQ-004` | GX-REQ-004 | TBD-01 |
| 1.2.6 | `REQ-REQ-006` — Scelta della sede | W-REQ-006 | Patient & Requests; Scheduling | `CA-REQ-006-01` / `TV-REQ-006` | HCM-03:SC-03-03 | TBD-22 |
| 1.2.7 | `REQ-REQ-007` — Domicilio e accesso | W-REQ-007 | Patient & Requests; Scheduling | `CA-REQ-007-01` / `TV-REQ-007` | GX-REQ-007 | TBD-13, TBD-25 |
| 1.2.8 | `REQ-REQ-008` — Richiesta multiprestazione | W-REQ-008 | Patient & Requests; Scheduling | `CA-REQ-008-01` / `TV-REQ-008` | GX-REQ-008 | TBD-14 |
| 1.2.9 | `REQ-REQ-009` — Modifiche alle visite confermate | W-REQ-009 | Scheduling | `CA-REQ-009-01` / `TV-REQ-009` | HCM-03:SC-03-16 | TBD-02, TBD-05 |
| 1.3.1 | `REQ-LIF-001` — Ciclo di vita delle richieste | W-LIF-001 | Patient & Requests; Scheduling; Notification & Sync | `CA-LIF-001-01` / `TV-LIF-001` | GX-LIF-001 | TBD-04, TBD-05 |
| 1.3.2 | `REQ-LIF-002` — Conferma parziale | W-LIF-002 | Patient & Requests; Scheduling; Notification & Sync | `CA-LIF-002-01` / `TV-LIF-002` | HCM-02:INT-06; HCM-03:SC-03-08 | TBD-04, TBD-05 |
| 1.3.3 | `REQ-LIF-003` — Alternative per richieste non pianificabili | W-LIF-003 | Patient & Requests; Scheduling; Notification & Sync | `CA-LIF-003-01` / `TV-LIF-003` | HCM-03:SC-03-28 | TBD-04, TBD-05 |
| 1.3.4 | `REQ-LIF-004` — Riesame delle richieste pendenti | W-LIF-004 | Patient & Requests; Scheduling; Notification & Sync | `CA-LIF-004-01` / `TV-LIF-004` | GX-LIF-004 | TBD-04, TBD-05 |
| 1.3.5 | `REQ-LIF-005` — Scadenze operative | W-LIF-005 | Patient & Requests; Scheduling; Notification & Sync | `CA-LIF-005-01` / `TV-LIF-005` | GX-LIF-005 | TBD-04, TBD-05 |
| 3.4.1 | `REQ-HUB-001` — Dashboard amministrativa | W-HUB-001 | hub web; Scheduling; Logistics; Notification & Sync | `CA-HUB-001-01` / `TV-HUB-001` | GX-HUB-001 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| 3.4.2 | `REQ-HUB-002` — Calendario e tabella visite | W-HUB-002 | Scheduling; Patient & Requests | `CA-HUB-002-01` / `TV-HUB-002` | GX-HUB-002 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| 3.4.3 | `REQ-HUB-003` — Modifica manuale assistita | W-HUB-003 | Scheduling; Patient & Requests | `CA-HUB-003-01` / `TV-HUB-003` | GX-HUB-003 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| 3.4.5 | `REQ-HUB-005` — Modifiche singole | W-HUB-005 | Scheduling; Patient & Requests | `CA-HUB-005-01` / `TV-HUB-005` | GX-HUB-005 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| 3.4.6 | `REQ-HUB-006` — Nessuna visita ordinaria confermata senza risorse | W-HUB-006 | Scheduling; Patient & Requests | `CA-HUB-006-01` / `TV-HUB-006` | GX-HUB-006 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| 3.4.7 | `REQ-HUB-007` — Modifica delle ricorrenze | W-HUB-007 | Scheduling; Patient & Requests | `CA-HUB-007-01` / `TV-HUB-007` | GX-HUB-007 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| 3.4.8 | `REQ-HUB-008` — Cancellazione semplice | W-HUB-008 | Scheduling; Patient & Requests | `CA-HUB-008-01` / `TV-HUB-008` | HCM-03:SC-03-16 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| 3.4.9 | `REQ-HUB-009` — Assegnazione manuale assistita | W-HUB-009 | Scheduling; Patient & Requests | `CA-HUB-009-01` / `TV-HUB-009` | GX-HUB-009 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| 3.4.10 | `REQ-HUB-010` — Bozze personali | W-HUB-010 | Scheduling; Patient & Requests | `CA-HUB-010-01` / `TV-HUB-010` | HCM-03:SC-03-11 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| 3.4.11 | `REQ-HUB-011` — Concorrenza di modifica | W-HUB-011 | Scheduling; Patient & Requests | `CA-HUB-011-01` / `TV-HUB-011` | HCM-02:INT-01; HCM-03:SC-03-11 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| 3.4.12 | `REQ-HUB-012` — Storico operativo | W-HUB-012 | Audit & Privacy; hub web | `CA-HUB-012-01` / `TV-HUB-012` | HCM-03:SC-03-23 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| 3.4.14 | `REQ-HUB-014` — Ricerca globale | W-HUB-014 | Attachments & Search; query dei domini; hub web | `CA-HUB-014-01` / `TV-HUB-014` | GX-HUB-014 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| 3.4.15 | `REQ-HUB-015` — Viste personali salvate | W-HUB-015 | hub web; Organization & Config | `CA-HUB-015-01` / `TV-HUB-015` | GX-HUB-015 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| 3.4.18 | `REQ-HUB-018` — Nessun passaggio consegne dedicato | W-HUB-018 | Scheduling; Patient & Requests | `CA-HUB-018-01` / `TV-HUB-018` | GX-HUB-018 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| 3.4.24 | `REQ-HUB-024` — Annullamento delle ricorrenze | W-HUB-024 | Scheduling; Patient & Requests | `CA-HUB-024-01` / `TV-HUB-024` | GX-HUB-024 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| 3.4.25 | `REQ-HUB-025` — Avviso duplicati | W-HUB-025 | Scheduling; Patient & Requests | `CA-HUB-025-01` / `TV-HUB-025` | GX-HUB-025 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| 3.4.26 | `REQ-HUB-026` — Disponibilità del paziente | W-HUB-026 | Scheduling; Patient & Requests | `CA-HUB-026-01` / `TV-HUB-026` | GX-HUB-026 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| 3.4.27 | `REQ-HUB-027` — Festività | W-HUB-027 | Scheduling; Patient & Requests | `CA-HUB-027-01` / `TV-HUB-027` | GX-HUB-027 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| 3.4.28 | `REQ-HUB-028` — Orario puntuale concordato | W-HUB-028 | Scheduling; Patient & Requests | `CA-HUB-028-01` / `TV-HUB-028` | HCM-03:SC-03-07; HCM-03:SC-03-13 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| 3.4.29 | `REQ-HUB-029` — Nessun archivio pazienti attivi/inattivi | W-HUB-029 | Scheduling; Patient & Requests | `CA-HUB-029-01` / `TV-HUB-029` | GX-HUB-029 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| 3.4.30 | `REQ-HUB-030` — Modifica del domicilio | W-HUB-030 | Scheduling; Patient & Requests | `CA-HUB-030-01` / `TV-HUB-030` | GX-HUB-030 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| 3.4.32 | `REQ-HUB-032` — Trasferimento richieste tra sedi | W-HUB-032 | Scheduling; Patient & Requests | `CA-HUB-032-01` / `TV-HUB-032` | GX-HUB-032 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| 3.4.33 | `REQ-HUB-033` — Origine amministrativa delle richieste | W-HUB-033 | Scheduling; Patient & Requests | `CA-HUB-033-01` / `TV-HUB-033` | GX-HUB-033 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| CON-03 | `REQ-VIS-001` — Stato di conferma | W-VIS-001 (integrazione CON) | Scheduling; Workforce; Fleet & Equipment | `CA-VIS-001-01` / `TV-VIS-001` | HCM-02:INT-02; HCM-03:SC-03-10; HCM-03:SC-03-25; HCM-04:SV-12 | TBD-04, TBD-05, TBD-14 |
| CON-03 | `REQ-VIS-002` — Fattibilità corrente | W-VIS-002 (integrazione CON) | Scheduling; Workforce; Fleet & Equipment | `CA-VIS-002-01` / `TV-VIS-002` | HCM-02:INT-02; HCM-03:SC-03-10; HCM-03:SC-03-25 | TBD-04, TBD-05, TBD-14 |
| CON-03 | `REQ-VIS-003` — Conferma e fattibilità indipendenti | W-VIS-003 (integrazione CON) | Scheduling; Workforce; Fleet & Equipment | `CA-VIS-003-01` / `TV-VIS-003` | HCM-02:INT-02; HCM-03:SC-03-10; HCM-03:SC-03-25 | TBD-04, TBD-05, TBD-14 |

### M07 — Ottimizzazione avanzata

| Origine | Requisito e titolo | Attività HCM-13 | Owner logico | CA / caso base HCM-14 | Scenari aggiuntivi | TBD candidati |
|---|---|---|---|---|---|---|
| 2.1.4 | `REQ-STA-004` — Assenza improvvisa | W-STA-004 | Workforce; Optimization; Scheduling | `CA-STA-004-01` / `TV-STA-004` | GX-STA-004 | TBD-05, TBD-14, TBD-20 |
| 2.1.10 | `REQ-STA-010` — Sostituzione locale | W-STA-010 | Workforce; Scheduling; Optimization | `CA-STA-010-01` / `TV-STA-010` | GX-STA-010 | TBD-05, TBD-14, TBD-20 |
| 3.1.5 | `REQ-VEH-005` — Guasto veicolo | W-VEH-005 | Fleet & Equipment; Optimization | `CA-VEH-005-01` / `TV-VEH-005` | GX-VEH-005 | TBD-14, TBD-18, TBD-19 |
| 3.4.34 | `REQ-HUB-034` — Controlli programmati del piano | W-HUB-034 | Jobs & Integration; Scheduling; Optimization | `CA-HUB-034-01` / `TV-HUB-034` | HCM-03:SC-03-26 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| 4.1.1 | `REQ-OPT-001` — Ottimizzazione gerarchica | W-OPT-001 | Optimization; Scheduling; Logistics | `CA-OPT-001-01` / `TV-OPT-001` | HCM-03:SC-03-05 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 |
| 4.1.2 | `REQ-OPT-002` — Gerarchia originaria (superata) | Review della gerarchia vigente; nessun task autonomo | Optimization; Scheduling; Logistics | `CA-OPT-002-01` / `TV-OPT-002` | GX-OPT-002 | — |
| 4.1.3 | `REQ-OPT-003` — Funzione obiettivo vigente | W-OPT-003 | Optimization; Scheduling; Logistics | `CA-OPT-003-01` / `TV-OPT-003` | HCM-03:SC-03-05 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 |
| 4.1.4 | `REQ-OPT-004` — Motore adattivo unico | W-OPT-004 | Optimization; Scheduling; Logistics | `CA-OPT-004-01` / `TV-OPT-004` | HCM-03:SC-03-28 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 |
| 4.1.5 | `REQ-OPT-005` — Prenotazione ordinaria e urgenze | W-OPT-005 | Optimization; Scheduling; Logistics | `CA-OPT-005-01` / `TV-OPT-005` | HCM-02:INT-01; HCM-02:INT-03; HCM-03:SC-03-01; HCM-03:SC-03-07 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 |
| 4.1.6 | `REQ-OPT-006` — Ammissibilità del ritardo urgente | W-OPT-006 | Optimization; Scheduling; Logistics | `CA-OPT-006-01` / `TV-OPT-006` | HCM-02:INT-03; HCM-03:SC-03-06 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 |
| 4.1.7 | `REQ-OPT-007` — Buffer tempi di percorrenza | W-OPT-007 | Optimization; Scheduling; Logistics | `CA-OPT-007-01` / `TV-OPT-007` | HCM-03:SC-03-01 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 |
| 4.1.8 | `REQ-OPT-008` — Griglia degli slot | W-OPT-008 | Optimization; Scheduling; Logistics | `CA-OPT-008-01` / `TV-OPT-008` | GX-OPT-008 | — |
| 4.1.9 | `REQ-OPT-009` — Scelta risorse a parità di slot | W-OPT-009 | Optimization; Scheduling; Logistics | `CA-OPT-009-01` / `TV-OPT-009` | GX-OPT-009 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 |
| 4.1.10 | `REQ-OPT-010` — Presentazione degli slot | W-OPT-010 | Optimization; Scheduling; Logistics | `CA-OPT-010-01` / `TV-OPT-010` | GX-OPT-010 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 |
| 4.1.11 | `REQ-OPT-011` — Continuità nelle ricorrenze | W-OPT-011 | Optimization; Scheduling; Logistics | `CA-OPT-011-01` / `TV-OPT-011` | HCM-02:INT-06; HCM-03:SC-03-09 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 |
| 4.1.12 | `REQ-OPT-012` — Orizzonti di pianificazione | W-OPT-012 | Optimization; Scheduling; Logistics | `CA-OPT-012-01` / `TV-OPT-012` | HCM-02:INT-06; HCM-03:SC-03-08 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 |
| 4.1.13 | `REQ-OPT-013` — Tempi di viaggio e Google Maps | W-OPT-013 | Optimization; Scheduling; Logistics | `CA-OPT-013-01` / `TV-OPT-013` | HCM-02:INT-13; HCM-03:SC-03-01; HCM-03:SC-03-19 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 |
| 4.1.14 | `REQ-OPT-014` — Trigger selettivi di ripianificazione | W-OPT-014 | Optimization; Scheduling; Logistics | `CA-OPT-014-01` / `TV-OPT-014` | HCM-03:SC-03-06; HCM-03:SC-03-13 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 |
| 4.1.15 | `REQ-OPT-015` — Tempi massimi e classificazione esiti | W-OPT-015 | Optimization; Scheduling; Logistics | `CA-OPT-015-01` / `TV-OPT-015` | HCM-03:SC-03-28 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 |
| 4.1.16 | `REQ-OPT-016` — Indisponibilità dei servizi esterni | W-OPT-016 | Optimization; Scheduling; Logistics | `CA-OPT-016-01` / `TV-OPT-016` | HCM-02:INT-13; HCM-03:SC-03-19 | TBD-01, TBD-06, TBD-07, TBD-08, TBD-14, TBD-18, TBD-26 |
| 8.1.6 | `REQ-ARC-006` — Solver e licenze | W-ARC-006 | Optimization | `CA-ARC-006-01` / `TV-ARC-006` | HCM-05:ARCH-VAL-019 | TBD-17, TBD-25, TBD-26, TBD-27 |
| 8.1.18 | `REQ-ARC-018` — Strategia algoritmica adattiva | W-ARC-018 | Optimization | `CA-ARC-018-01` / `TV-ARC-018` | HCM-03:SC-03-28; HCM-05:ARCH-VAL-019 | TBD-17, TBD-25, TBD-26, TBD-27 |
| CON-01 | `REQ-URG-001` — Soglia di ritardo urgente | W-URG-001 (integrazione CON) | Optimization; Scheduling | `CA-URG-001-01` / `TV-URG-001` | HCM-02:INT-03; HCM-03:SC-03-06 | TBD-01, TBD-02, TBD-08 |
| CON-01 | `REQ-URG-002` — Approvazione amministrativa del ritardo | W-URG-002 (integrazione CON) | Optimization; Scheduling | `CA-URG-002-01` / `TV-URG-002` | HCM-02:INT-03; HCM-03:SC-03-07 | TBD-01, TBD-02, TBD-08 |
| CON-04 | `REQ-ECO-001` — Contesto ricorrente | W-ECO-001 (integrazione CON) | Optimization; Scheduling | `CA-ECO-001-01` / `TV-ECO-001` | HCM-02:INT-06; HCM-03:SC-03-09 | TBD-06, TBD-07 |
| CON-04 | `REQ-ECO-002` — Tolleranza economica per continuità | W-ECO-002 (integrazione CON) | Optimization; Scheduling | `CA-ECO-002-01` / `TV-ECO-002` | HCM-02:INT-06; HCM-03:SC-03-09 | TBD-06, TBD-07 |
| CON-04 | `REQ-ECO-003` — Confronto e continuità | W-ECO-003 (integrazione CON) | Optimization; Scheduling | `CA-ECO-003-01` / `TV-ECO-003` | HCM-02:INT-06; HCM-03:SC-03-09 | TBD-06, TBD-07 |
| CON-05 | `REQ-TER-001` — Priorità operativa territoriale | W-TER-001 (integrazione CON) | Optimization; Logistics | `CA-TER-001-01` / `TV-TER-001` | HCM-02:INT-03; HCM-03:SC-03-05 | TBD-08 |
| CON-05 | `REQ-TER-002` — Progressione ricerca urgente | W-TER-002 (integrazione CON) | Optimization; Logistics | `CA-TER-002-01` / `TV-TER-002` | HCM-02:INT-03; HCM-03:SC-03-05 | TBD-08 |

### M08 — Esecuzione e logistica

| Origine | Requisito e titolo | Attività HCM-13 | Owner logico | CA / caso base HCM-14 | Scenari aggiuntivi | TBD candidati |
|---|---|---|---|---|---|---|
| 1.3.6 | `REQ-LIF-006` — Notifiche multilivello | W-LIF-006 | Notification & Sync | `CA-LIF-006-01` / `TV-LIF-006` | GX-LIF-006 | TBD-04, TBD-05 |
| 2.1.12 | `REQ-STA-012` — Fine turno anticipata | W-STA-012 | Field Operations; Workforce; Optimization | `CA-STA-012-01` / `TV-STA-012` | GX-STA-012 | TBD-05, TBD-14, TBD-20 |
| 2.1.13 | `REQ-STA-013` — Ritardi operativi | W-STA-013 | Field Operations; Logistics; Optimization | `CA-STA-013-01` / `TV-STA-013` | HCM-03:SC-03-13 | TBD-05, TBD-14, TBD-20 |
| 3.1.9 | `REQ-VEH-009` — Ritardo rientro veicolo | W-VEH-009 | Logistics; Fleet & Equipment; Optimization | `CA-VEH-009-01` / `TV-VEH-009` | GX-VEH-009 | TBD-14, TBD-18, TBD-19 |
| 3.2.1 | `REQ-OPS-001` — Aggiornamento dopo conclusione visita | W-OPS-001 | Field Operations; Logistics; Scheduling | `CA-OPS-001-01` / `TV-OPS-001` | HCM-03:SC-03-13 | TBD-03, TBD-05, TBD-10, TBD-13, TBD-18, TBD-19 |
| 3.2.2 | `REQ-OPS-002` — Rientri intermedi e finali | W-OPS-002 | Field Operations; Logistics; Scheduling | `CA-OPS-002-01` / `TV-OPS-002` | HCM-03:SC-03-02 | TBD-03, TBD-05, TBD-10, TBD-13, TBD-18, TBD-19 |
| 3.2.3 | `REQ-OPS-003` — Nessun modulo anticipo appuntamenti | W-OPS-003 | Field Operations; Logistics; Scheduling | `CA-OPS-003-01` / `TV-OPS-003` | HCM-03:SC-03-13 | TBD-03, TBD-05, TBD-10, TBD-13, TBD-18, TBD-19 |
| 3.2.4 | `REQ-OPS-004` — Eventi operativi (voce assorbita) | Verifica integrata; nessun task autonomo | Field Operations; Logistics; Scheduling | `CA-OPS-004-01` / `TV-OPS-004` | GX-OPS-004 | — |
| 3.2.5 | `REQ-OPS-005` — Visita non eseguita | W-OPS-005 | Field Operations; Logistics; Scheduling | `CA-OPS-005-01` / `TV-OPS-005` | HCM-02:INT-05; HCM-03:SC-03-15 | TBD-03, TBD-05, TBD-10, TBD-13, TBD-18, TBD-19 |
| 3.2.6 | `REQ-OPS-006` — Contatto paziente non riuscito | W-OPS-006 | Field Operations; Logistics; Scheduling | `CA-OPS-006-01` / `TV-OPS-006` | HCM-02:INT-05; HCM-03:SC-03-15 | TBD-03, TBD-05, TBD-10, TBD-13, TBD-18, TBD-19 |
| 3.2.7 | `REQ-OPS-007` — Operatività offline estesa | W-OPS-007 | Notification & Sync; Android; Field Operations | `CA-OPS-007-01` / `TV-OPS-007` | HCM-02:INT-04; HCM-02:INT-08; HCM-03:SC-03-14; HCM-04:SV-16 | TBD-03, TBD-05, TBD-10, TBD-13, TBD-18, TBD-19 |
| 3.2.8 | `REQ-OPS-008` — Piano modificato mentre operatore offline | W-OPS-008 | Notification & Sync; Scheduling | `CA-OPS-008-01` / `TV-OPS-008` | HCM-02:INT-04; HCM-03:SC-03-26 | TBD-03, TBD-05, TBD-10, TBD-13, TBD-18, TBD-19 |
| 3.2.9 | `REQ-OPS-009` — Posizione operativa dei veicoli | W-OPS-009 | Field Operations; Logistics; Scheduling | `CA-OPS-009-01` / `TV-OPS-009` | HCM-02:INT-12 | TBD-03, TBD-05, TBD-10, TBD-13, TBD-18, TBD-19 |
| 3.2.10 | `REQ-OPS-010` — GPS veicolare non aggiornato | W-OPS-010 | Field Operations; Logistics; Scheduling | `CA-OPS-010-01` / `TV-OPS-010` | HCM-02:INT-12; HCM-03:SC-03-18; HCM-04:SV-25 | TBD-03, TBD-05, TBD-10, TBD-13, TBD-18, TBD-19 |
| 3.2.11 | `REQ-OPS-011` — Arrivo mediante prossimità | W-OPS-011 | Field Operations; Logistics; Scheduling | `CA-OPS-011-01` / `TV-OPS-011` | HCM-02:INT-12; HCM-03:SC-03-18 | TBD-03, TBD-05, TBD-10, TBD-13, TBD-18, TBD-19 |
| 3.2.12 | `REQ-OPS-012` — Correzione indirizzi proposta da operatore | W-OPS-012 | Field Operations; Logistics; Scheduling | `CA-OPS-012-01` / `TV-OPS-012` | GX-OPS-012 | TBD-03, TBD-05, TBD-10, TBD-13, TBD-18, TBD-19 |
| 3.2.13 | `REQ-OPS-013` — Navigazione e deviazioni stradali | W-OPS-013 | Field Operations; Logistics; Scheduling | `CA-OPS-013-01` / `TV-OPS-013` | GX-OPS-013 | TBD-03, TBD-05, TBD-10, TBD-13, TBD-18, TBD-19 |
| 3.4.4 | `REQ-HUB-004` — Alert contestuali | W-HUB-004 | Notification & Sync; hub web | `CA-HUB-004-01` / `TV-HUB-004` | GX-HUB-004 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| 3.4.17 | `REQ-HUB-017` — Notifiche multisede autorizzate | W-HUB-017 | Notification & Sync; hub web | `CA-HUB-017-01` / `TV-HUB-017` | HCM-03:SC-03-03 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| 3.4.19 | `REQ-HUB-019` — Due campi note per visita | W-HUB-019 | Field Operations; Scheduling | `CA-HUB-019-01` / `TV-HUB-019` | HCM-04:SV-20 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| 3.4.20 | `REQ-HUB-020` — Modifiche durante una visita | W-HUB-020 | Field Operations; Scheduling; Logistics | `CA-HUB-020-01` / `TV-HUB-020` | GX-HUB-020 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| 3.4.21 | `REQ-HUB-021` — Rettifica tempi effettivi | W-HUB-021 | Field Operations; Audit & Privacy | `CA-HUB-021-01` / `TV-HUB-021` | GX-HUB-021 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| 3.4.22 | `REQ-HUB-022` — Riapertura di una visita erroneamente completata | W-HUB-022 | Field Operations; Scheduling | `CA-HUB-022-01` / `TV-HUB-022` | HCM-03:SC-03-17 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| 3.4.23 | `REQ-HUB-023` — Visita interrotta | W-HUB-023 | Field Operations | `CA-HUB-023-01` / `TV-HUB-023` | HCM-02:INT-05; HCM-03:SC-03-14 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| 3.4.31 | `REQ-HUB-031` — Pubblicazione immediata delle confermate | W-HUB-031 | Notification & Sync; Scheduling | `CA-HUB-031-01` / `TV-HUB-031` | HCM-02:INT-04; HCM-03:SC-03-26 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| 3.5.1 | `REQ-APP-001` — Home agenda e navigazione app | W-APP-001 | Field Operations; Notification & Sync; Android | `CA-APP-001-01` / `TV-APP-001` | GX-APP-001 | TBD-09, TBD-10, TBD-13, TBD-23 |
| 3.5.2 | `REQ-APP-002` — Dettaglio visita e azioni operative | W-APP-002 | Field Operations; Notification & Sync; Android | `CA-APP-002-01` / `TV-APP-002` | HCM-04:SV-20 | TBD-09, TBD-10, TBD-13, TBD-23 |
| 3.5.3 | `REQ-APP-003` — Agenda multiorizzonte | W-APP-003 | Field Operations; Notification & Sync; Android | `CA-APP-003-01` / `TV-APP-003` | GX-APP-003 | TBD-09, TBD-10, TBD-13, TBD-23 |
| 3.5.4 | `REQ-APP-004` — Mappa operatore | W-APP-004 | Android; Logistics | `CA-APP-004-01` / `TV-APP-004` | HCM-03:SC-03-18 | TBD-09, TBD-10, TBD-13, TBD-23 |
| 3.5.5 | `REQ-APP-005` — Checklist giornaliera unificata | W-APP-005 | Android; Fleet & Equipment | `CA-APP-005-01` / `TV-APP-005` | HCM-03:SC-03-27 | TBD-09, TBD-10, TBD-13, TBD-23 |
| 3.5.6 | `REQ-APP-006` — Profilo operatore | W-APP-006 | Field Operations; Notification & Sync; Android | `CA-APP-006-01` / `TV-APP-006` | GX-APP-006 | TBD-09, TBD-10, TBD-13, TBD-23 |
| 3.5.7 | `REQ-APP-007` — Segnalazione imprevisti | W-APP-007 | Field Operations; Notification & Sync; Android | `CA-APP-007-01` / `TV-APP-007` | GX-APP-007 | TBD-09, TBD-10, TBD-13, TBD-23 |
| 3.5.8 | `REQ-APP-008` — Centro notifiche app | W-APP-008 | Field Operations; Notification & Sync; Android | `CA-APP-008-01` / `TV-APP-008` | GX-APP-008 | TBD-09, TBD-10, TBD-13, TBD-23 |
| 3.5.9 | `REQ-APP-009` — Indicatore visita modificata | W-APP-009 | Field Operations; Notification & Sync; Android | `CA-APP-009-01` / `TV-APP-009` | GX-APP-009 | TBD-09, TBD-10, TBD-13, TBD-23 |
| 3.5.10 | `REQ-APP-010` — Indicazione sincronizzazione | W-APP-010 | Field Operations; Notification & Sync; Android | `CA-APP-010-01` / `TV-APP-010` | HCM-02:INT-08; HCM-03:SC-03-14 | TBD-09, TBD-10, TBD-13, TBD-23 |
| 3.5.12 | `REQ-APP-012` — Nessun riepilogo statistico operatore | W-APP-012 | Android; Reporting & Exports | `CA-APP-012-01` / `TV-APP-012` | GX-APP-012 | TBD-09, TBD-10, TBD-13, TBD-23 |
| 6.1.10 | `REQ-SEC-010` — Geolocalizzazione veicolare | W-SEC-010 | Logistics; Jobs & Integration; Audit & Privacy | `CA-SEC-010-01` / `TV-SEC-010` | HCM-02:INT-12; HCM-03:SC-03-18; HCM-04:SV-25; HCM-04:SV-27 | TBD-13, TBD-19, TBD-25 |
| 8.1.9 | `REQ-ARC-009` — Sincronizzazione offline-first | W-ARC-009 | Notification & Sync; Android | `CA-ARC-009-01` / `TV-ARC-009` | HCM-02:INT-08; HCM-03:SC-03-14; HCM-04:SV-16; HCM-05:ARCH-VAL-011; HCM-05:ARCH-VAL-012; HCM-05:ARCH-VAL-013 | TBD-17, TBD-25, TBD-26, TBD-27 |
| CON-01 | `REQ-SCH-001` — Orario concordato distinto | W-SCH-001 (integrazione CON) | Scheduling; Field Operations; Logistics | `CA-SCH-001-01` / `TV-SCH-001` | HCM-02:INT-03 | TBD-02, TBD-04, TBD-05 |
| CON-01 | `REQ-SCH-002` — Orario stimato distinto | W-SCH-002 (integrazione CON) | Scheduling; Field Operations; Logistics | `CA-SCH-002-01` / `TV-SCH-002` | HCM-02:INT-03 | TBD-02, TBD-04, TBD-05 |
| CON-01 | `REQ-SCH-003` — Orario effettivo distinto | W-SCH-003 (integrazione CON) | Scheduling; Field Operations; Logistics | `CA-SCH-003-01` / `TV-SCH-003` | HCM-02:INT-03 | TBD-02, TBD-04, TBD-05 |
| CON-02 | `REQ-COM-001` — Verifica amministrativa dell'avvenuta comunicazione | W-COM-001 (integrazione CON) | Scheduling; Notification & Sync; Field Operations | `CA-COM-001-01` / `TV-COM-001` | HCM-02:INT-04; HCM-03:SC-03-12; HCM-04:SV-17 | TBD-03, TBD-10 |
| CON-02 | `REQ-COM-002` — Blocco di eseguibilità della nuova assegnazione | W-COM-002 (integrazione CON) | Scheduling; Notification & Sync; Field Operations | `CA-COM-002-01` / `TV-COM-002` | HCM-02:INT-04; HCM-03:SC-03-12; HCM-03:SC-03-26; HCM-04:SV-17 | TBD-03, TBD-10 |

### M09 — Comunicazioni

| Origine | Requisito e titolo | Attività HCM-13 | Owner logico | CA / caso base HCM-14 | Scenari aggiuntivi | TBD candidati |
|---|---|---|---|---|---|---|
| 3.3.1 | `REQ-CHT-001` — Chat testuale integrata | W-CHT-001 | Messaging & Announcements; Notification & Sync | `CA-CHT-001-01` / `TV-CHT-001` | GX-CHT-001 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| 3.3.2 | `REQ-CHT-002` — Canali di sede e individuali | W-CHT-002 | Messaging & Announcements; Notification & Sync | `CA-CHT-002-01` / `TV-CHT-002` | GX-CHT-002 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| 3.3.3 | `REQ-CHT-003` — Allegati in chat | W-CHT-003 | Messaging & Announcements; Attachments & Search | `CA-CHT-003-01` / `TV-CHT-003` | HCM-04:SV-21 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| 3.3.4 | `REQ-CHT-004` — Messaggi urgenti | W-CHT-004 | Messaging & Announcements; Notification & Sync | `CA-CHT-004-01` / `TV-CHT-004` | GX-CHT-004 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| 3.3.5 | `REQ-CHT-005` — Riassegnazione delle urgenze chat | W-CHT-005 | Messaging & Announcements; Notification & Sync | `CA-CHT-005-01` / `TV-CHT-005` | HCM-03:SC-03-21 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| 3.3.6 | `REQ-CHT-006` — Disponibilità dell'amministrativo | W-CHT-006 | Messaging & Announcements; Notification & Sync | `CA-CHT-006-01` / `TV-CHT-006` | HCM-03:SC-03-21 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| 3.3.7 | `REQ-CHT-007` — Dashboard e archivio comunicazioni | W-CHT-007 | Messaging & Announcements; Notification & Sync | `CA-CHT-007-01` / `TV-CHT-007` | GX-CHT-007 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| 3.3.8 | `REQ-CHT-008` — Immutabilità dei messaggi | W-CHT-008 | Messaging & Announcements; Notification & Sync | `CA-CHT-008-01` / `TV-CHT-008` | HCM-04:SV-22 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| 3.3.9 | `REQ-CHT-009` — Nessun collegamento chat-visita | W-CHT-009 | Messaging & Announcements; Notification & Sync | `CA-CHT-009-01` / `TV-CHT-009` | GX-CHT-009 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| 3.3.10 | `REQ-CHT-010` — Annunci di sede | W-CHT-010 | Messaging & Announcements; Notification & Sync | `CA-CHT-010-01` / `TV-CHT-010` | GX-CHT-010 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| 3.3.11 | `REQ-CHT-011` — Visualizzazione degli annunci | W-CHT-011 | Messaging & Announcements; Notification & Sync | `CA-CHT-011-01` / `TV-CHT-011` | GX-CHT-011 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| 3.3.12 | `REQ-CHT-012` — Archiviazione degli annunci | W-CHT-012 | Messaging & Announcements; Notification & Sync | `CA-CHT-012-01` / `TV-CHT-012` | GX-CHT-012 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| 3.3.13 | `REQ-CHT-013` — Push limitate al turno | W-CHT-013 | Messaging & Announcements; Notification & Sync | `CA-CHT-013-01` / `TV-CHT-013` | HCM-03:SC-03-20; HCM-04:SV-26 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| 3.3.14 | `REQ-CHT-014` — Comunicazioni durante trasferimento | W-CHT-014 | Messaging & Announcements; Notification & Sync | `CA-CHT-014-01` / `TV-CHT-014` | HCM-02:INT-09; HCM-03:SC-03-03; HCM-04:SV-05 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| 3.3.15 | `REQ-CHT-015` — Notifiche durante visita e pausa | W-CHT-015 | Messaging & Announcements; Notification & Sync | `CA-CHT-015-01` / `TV-CHT-015` | HCM-03:SC-03-20 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| 3.3.16 | `REQ-CHT-016` — Esclusione della telefonia | W-CHT-016 | Messaging & Announcements; Notification & Sync | `CA-CHT-016-01` / `TV-CHT-016` | GX-CHT-016 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| 3.3.17 | `REQ-CHT-017` — Cessazione del rapporto | W-CHT-017 | Messaging & Announcements; Notification & Sync | `CA-CHT-017-01` / `TV-CHT-017` | GX-CHT-017 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| 3.3.18 | `REQ-CHT-018` — Assenza temporanea e chat | W-CHT-018 | Messaging & Announcements; Notification & Sync | `CA-CHT-018-01` / `TV-CHT-018` | GX-CHT-018 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| 3.3.19 | `REQ-CHT-019` — Invio affidabile | W-CHT-019 | Messaging & Announcements; Notification & Sync | `CA-CHT-019-01` / `TV-CHT-019` | HCM-02:INT-08 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |
| 3.3.20 | `REQ-CHT-020` — Ricerca avanzata delle comunicazioni | W-CHT-020 | Messaging & Announcements; Attachments & Search | `CA-CHT-020-01` / `TV-CHT-020` | HCM-02:INT-10; HCM-04:SV-24 | TBD-11, TBD-13, TBD-18, TBD-22, TBD-23 |

### M10 — Reporting

| Origine | Requisito e titolo | Attività HCM-13 | Owner logico | CA / caso base HCM-14 | Scenari aggiuntivi | TBD candidati |
|---|---|---|---|---|---|---|
| 3.4.13 | `REQ-HUB-013` — Esportazioni operative | W-HUB-013 | Reporting & Exports; hub web | `CA-HUB-013-01` / `TV-HUB-013` | GX-HUB-013 | TBD-02, TBD-03, TBD-04, TBD-05, TBD-11, TBD-22 |
| 5.1.1 | `REQ-REP-001` — Dashboard direzionale delle statistiche | W-REP-001 | Reporting & Exports | `CA-REP-001-01` / `TV-REP-001` | HCM-02:INT-11; HCM-03:SC-03-24; HCM-04:SV-06 | TBD-06, TBD-13, TBD-24 |
| 5.1.2 | `REQ-REP-002` — Indicatori sulle visite | W-REP-002 | Reporting & Exports | `CA-REP-002-01` / `TV-REP-002` | GX-REP-002 | TBD-06, TBD-13, TBD-24 |
| 5.1.3 | `REQ-REP-003` — Indicatori logistici | W-REP-003 | Reporting & Exports | `CA-REP-003-01` / `TV-REP-003` | GX-REP-003 | TBD-06, TBD-13, TBD-24 |
| 5.1.4 | `REQ-REP-004` — Indicatori di utilizzo risorse | W-REP-004 | Reporting & Exports | `CA-REP-004-01` / `TV-REP-004` | GX-REP-004 | TBD-06, TBD-13, TBD-24 |
| 5.1.5 | `REQ-REP-005` — Indicatori economici diretti | W-REP-005 | Reporting & Exports | `CA-REP-005-01` / `TV-REP-005` | GX-REP-005 | TBD-06, TBD-13, TBD-24 |
| 5.1.6 | `REQ-REP-006` — Statistiche multisede | W-REP-006 | Reporting & Exports | `CA-REP-006-01` / `TV-REP-006` | HCM-03:SC-03-03 | TBD-06, TBD-13, TBD-24 |
| 5.1.7 | `REQ-REP-007` — Report manuali riusabili | W-REP-007 | Reporting & Exports | `CA-REP-007-01` / `TV-REP-007` | GX-REP-007 | TBD-06, TBD-13, TBD-24 |
| 5.1.8 | `REQ-REP-008` — Esclusione obiettivi di performance | W-REP-008 | Reporting & Exports | `CA-REP-008-01` / `TV-REP-008` | GX-REP-008 | TBD-06, TBD-13, TBD-24 |
| 5.1.9 | `REQ-REP-009` — Elaborazione su richiesta | W-REP-009 | Reporting & Exports | `CA-REP-009-01` / `TV-REP-009` | HCM-02:INT-14 | TBD-06, TBD-13, TBD-24 |

### M11 — Testing integrato e validazione

| Origine | Requisito e titolo | Attività HCM-13 | Owner logico | CA / caso base HCM-14 | Scenari aggiuntivi | TBD candidati |
|---|---|---|---|---|---|---|
| 6.1.15 | `REQ-SEC-015` — Verifiche di sicurezza e rilascio | W-SEC-015 | team sicurezza / CI/CD | `CA-SEC-015-01` / `TV-SEC-015` | HCM-04:SV-30 | TBD-25 |
| 8.1.19 | `REQ-ARC-019` — Testing e validazione | W-ARC-019 | team qualità / tutti i moduli | `CA-ARC-019-01` / `TV-ARC-019` | HCM-02:INT-17; HCM-05:ARCH-VAL-001; HCM-05:ARCH-VAL-002; HCM-05:ARCH-VAL-003; HCM-05:ARCH-VAL-004; HCM-05:ARCH-VAL-005; HCM-05:ARCH-VAL-006; HCM-05:ARCH-VAL-007; HCM-05:ARCH-VAL-008; HCM-05:ARCH-VAL-009; HCM-05:ARCH-VAL-010; HCM-05:ARCH-VAL-011; HCM-05:ARCH-VAL-012; HCM-05:ARCH-VAL-013; HCM-05:ARCH-VAL-014; HCM-05:ARCH-VAL-015; HCM-05:ARCH-VAL-016; HCM-05:ARCH-VAL-017; HCM-05:ARCH-VAL-018; HCM-05:ARCH-VAL-019; HCM-05:ARCH-VAL-020; HCM-05:ARCH-VAL-021; HCM-05:ARCH-VAL-022; HCM-05:ARCH-VAL-023; HCM-05:ARCH-VAL-024; HCM-05:ARCH-VAL-025 | TBD-17, TBD-25, TBD-26, TBD-27 |

### M12 — Produzione

| Origine | Requisito e titolo | Attività HCM-13 | Owner logico | CA / caso base HCM-14 | Scenari aggiuntivi | TBD candidati |
|---|---|---|---|---|---|---|
| 6.1.16 | `REQ-SEC-016` — Localizzazione dati e servizi esterni | W-SEC-016 | infrastruttura; Jobs & Integration; Audit & Privacy | `CA-SEC-016-01` / `TV-SEC-016` | HCM-04:SV-26 | TBD-13, TBD-25 |
| 8.1.15 | `REQ-ARC-015` — Distribuzione e aggiornamento Android | W-ARC-015 | Android; pipeline release | `CA-ARC-015-01` / `TV-ARC-015` | HCM-04:SV-32; HCM-05:ARCH-VAL-024 | TBD-17, TBD-25, TBD-26, TBD-27 |

## 11. Verifica documentale e revisioni

Controlli strutturali effettuati durante la generazione: 213 ID REQ univoci e 213 righe abbinate a HCM-14; corrispondenza del set con HCM-02 e dei CA con HCM-14; conservazione della milestone e delle chiavi attività HCM-13; 12 milestone, 192 origini numerate e 21 CON. Le due voci storiche non hanno chiavi di implementazione autonome. Il controllo è sintattico e di copertura, non una revisione semantica integrale di tutti i documenti o degli scenari ereditati. Nessun test applicativo, configurazione Harness, ticket GitHub, codice prodotto o rilascio è stato eseguito. Le formalizzazioni su DoR, coordinamento, raggruppamento dei ticket, dipendenze di integrazione e monitoraggio avanzamento sono scelte organizzative reversibili, non nuove decisioni di prodotto. Restano aperti budget, capacità, calendario, compatibilità effettiva degli strumenti, gate legali e tecnici; nessuna scelta sostanziale è necessaria per la sola stesura di questo piano.

| Versione | Data | Revisione |
|---|---|---|
| 1.0.0-draft | 2026-11-29 | Prima roadmap per dipendenze, gate e indice attività, da consolidare con HCM-16 prima dello sviluppo. |
| 1.0.0-draft.2 | 2026-12-01 | §12 e M01: bootstrap ibrido, H0 precedente a M01, milestone e backlog invariati. |

## 12. Bootstrap aggiornato — ADR-DEV-01, Local-first ibrido

HCM-16 §16.17–18 governa BOOT-01–11 e H0 prima di M01. L'ambiente di sviluppo ibrido è approvato come strategia; nessuna milestone M01–M12, attività W, assegnazione REQ, criterio o gate applicativo viene aggiunto o rimosso. BOOT-01 ha fotografia strutturale aggiornata, revisione semantica residua aperta. BOOT-02 in corso: rilevato hardware/software e blocco disco; non iniziare installazioni pesanti finché non rivalutato lo spazio.

| Passo | Azione e condizione |
|---|---|
| BOOT-02.1 | Inventario e liberazione spazio da parte dell'utente; nuova misura, preservare demo e dati personali |
| BOOT-02.2 | Selezione runtime/ambiente isolato ARM64, prova risorse, rete e canary senza socket/credenziali host |
| BOOT-02.3 | Laboratorio sintetico e POC locale/cloud/CI secondo rapporto aggiornato; verifiche preliminari di capacità e confini prima degli strumenti attivi |
| BOOT-03–04 | Claude Code e strumenti base verificati, repository lab/privato e protezioni; account, trattamento codice, costo e permessi autorizzati |
| BOOT-05–07 | Istruzioni, quattro agenti, sei skills, hook e ammissione selettiva per ambiente; nessun plugin automaticamente fidato |
| BOOT-08–09 | Worktree/branch, handoff remoto, tracciabilità e CI su fixture; prova negativa di gate |
| BOOT-10 | Benchmark A/B replicato HCM-16; eventuale confronto locale/cloud separato e budget approvato |
| BOOT-11 | Chiusura prove pertinenti, registrazione residui e autorizzazione H0; M01 solo dopo |

Le prove POC che dipendono da BOOT-03–09 vengono completate nei rispettivi passi, non costituiscono una dipendenza circolare per la sola predisposizione di BOOT-02. L'ambiente locale isolato è preferito per task leggeri; se non idoneo o non disponibile, usare remoto autorizzato con le medesime condizioni di sicurezza e CI. Non acquistare VM, abbonamenti o hardware senza approvazione. Nessuna stima di durata, costo o produttività convalidata. Nessun ticket o codice prodotto.

**Fine HCM-15.**
