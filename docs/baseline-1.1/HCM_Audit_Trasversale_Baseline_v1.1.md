# HomeCare Management 2.0 — Verbale di audit trasversale e baseline preliminare

**Data:** 1 dicembre 2026  
**Versione verbale:** 1.1  
**Stato:** revisione ADR-DEV-01 della baseline candidata; verifica strutturale mirata; H0 non superato. Il verbale del 29/11 è conservato nello storico.  
**Ambito:** HCM-01–16. Il presente verbale è un allegato di governance, non un diciassettesimo documento funzionale e non una certificazione legale, tecnica o di sicurezza.

## 1. Esito e autorità

I sedici documenti sono disponibili come file effettivi. HCM-02 v1.0.0-draft.2 è la specifica di riferimento, non la bozza parziale v1.0.0-draft. HCM-12 definisce precedenze e stato delle decisioni; HCM-03/04 precisano operatività e autorizzazioni; HCM-13 è l'indice di tracciabilità e HCM-14 §16 ne integra i riferimenti di prova; HCM-15 organizza i lavori; HCM-16 regola il processo di sviluppo. Non si introduce alcuna funzionalità. Le regole di prevalenza di HCM-12 restano vigenti; il presente verbale non può sanare contrasti con le fonti originali mediante una nuova approvazione presunta.

Esito: **idoneità documentale strutturale per predisporre il bootstrap**, non autorizzazione a superare H0. La fotografia dei file è utilizzabile come baseline candidata e deve essere mantenuta immutata sino a revisione tracciata. Non si deve dichiarare chiusa la revisione semantica integrale, né lo stato H0. Le verifiche qui compiute non risolvono TBD-16 e HTBD-10.

## 2. Controlli riproducibili eseguiti nella fotografia del 29/11/2026

Metodo: lettura dei file Markdown disponibili, estrazione di ID e righe di matrice con espressioni regolari e confronto esatto dei valori, calcolo SHA-256, confronto dei riferimenti numerici di sezione e dei localizzatori degli scenari. Lettura mirata delle regole critiche e dei rispettivi contratti; nessuna esecuzione applicativa, verifica esterna di versioni o installazione. I conteggi per file sono quelli del contenuto corrente, non stime ricavate dalle consegne precedenti.

| ID | Controllo | Evidenza | Esito |
|---|---|---|---|
| AUD-C01 | File canonici | 16 file, esclusi i due HCM-02 parziali | PASS strutturale |
| AUD-C02 | Decisioni numerate HCM-02 §E e HCM-12 §3 | 192 corrispondenze esatte origine→REQ | PASS |
| AUD-C03 | Testo normativo delle 192 schede | Testo comportamento/decisione consolidata identico nelle due fonti | PASS |
| AUD-C04 | REQ e CA | 213 intestazioni REQ, 213 CA; set uguale HCM-13 §5/6 e HCM-14 §16 | PASS |
| AUD-C05 | Criteri di accettazione | 213 testi CA in HCM-14 identici a quelli HCM-02 | PASS |
| AUD-C06 | Riferimenti a sezioni HCM-03–11 | Tutte le sezioni numeriche riconosciute in HCM-13 §5 esistono nei file indicati | PASS strutturale |
| AUD-C07 | Catalogo HCM-13 §8 | 340 coppie documento/scenario; identificativo presente alla riga indicata in fonte per tutte | PASS strutturale |
| AUD-C08 | Riferimenti aggiuntivi HCM-13 §6 | 102 coppie distinte citate nelle righe, tutte nel catalogo §8 | PASS strutturale |
| AUD-C09 | Lacune di link HCM-13 §6 | 80 righe «Da collegare» corrispondono esattamente agli 80 GX di HCM-14 §16.1; altri link preservati | PASS |
| AUD-C10 | Roadmap HCM-15 §10 | Tutti i 213 REQ, stesse milestone, CA, TV e link aggiuntivi; 211 attività W, 2 verifiche senza attività autonoma | PASS |
| AUD-C11 | Riferimenti REQ nel corpus | Nessun identificativo REQ fuori dall'insieme dei 213, per il pattern REQ-DOMINIO-NNN | PASS |
| AUD-C12 | Integrità dei file | 65 confronti di hash documentali rilevati con nome file canonico; tutti uguali, inclusi i 15 in HCM-16 §16.18.5 | PASS |

Nota: PASS significa esclusivamente che il controllo documentale indicato è riuscito. La corrispondenza letterale di un CA non prova che sia sufficiente, che un caso aggiuntivo lo copra davvero o che l'implementazione lo rispetti. Il catalogo di 340 scenari comprende casi che non figurano ancora come collegamenti espliciti in §6 di HCM-13. Non confondere copertura REQ→scenario con mappatura completa di ogni scenario a uno o più REQ. Gli ID di riconciliazione sono vincoli trasversali e non nuove funzionalità indipendenti.

## 3. Revisione semantica mirata degli invarianti (fotografia del 29/11/2026)

| Invariante | Fonti di dettaglio effettivamente consultate | Esito della lettura mirata / verifica successiva |
|---|---|---|
| CON-01 — orari concordati/stimati/effettivi | HCM-02 §B/D, HCM-03 §6/7/16, HCM-06 §4/9, HCM-07 §9/19.1, HCM-11 STAT-005 | Separazione esplicita, ritardo previsto non è nuovo accordo. Test di commit e UI prima di M06/M07. |
| CON-02 — riassegnazione critica offline | HCM-03 BR-OFF-003, HCM-06 MAT-004, HCM-07 DAT-012/§9.1/19.1, HCM-09 FLOW-07, HCM-14 TST-012 | Pubblicazione distinta da eseguibilità; verifica amministrativa, non semplice ACK. Definire casi limite in TBD-03/10 e provare eventi tardivi. |
| CON-03 — conferma e fattibilità corrente | HCM-02 §B/D, HCM-03 §8/16, HCM-06 MAT-004, HCM-07 §9/19.1, HCM-14 TST-010 | Import/guasto possono rendere il piano non fattibile senza cancellare la conferma. Validare separazione nelle occupazioni, nei comandi e nella UI. |
| CON-04 — continuità ricorrente | HCM-03 §16, HCM-06 MAT-014/016, HCM-07 §19.1, HCM-12 ADR-DOC-14 | Tolleranza specifica subordinata a vincoli e copertura. Misura, coefficiente e tolleranza restano TBD-06/07. |
| CON-05 — priorità territoriale urgente | HCM-03 §7.2/16, HCM-06 §9, HCM-07 §19.1 | Ricerca progressiva, confronto economico entro livello; condizioni esatte di arresto restano TBD-08. |
| CON-06 — offline e revoca | HCM-03 §11.3/16, HCM-07 §19.1, HCM-08 API-018, HCM-14 TST-012/ST-08 | Revoca immediata lato server, consegna alla riconnessione, grant finito; non promettere wipe immediato offline. Eventi pendenti dopo revoca TBD-09/10. |
| CON-07 — storico e cancellazione lecita | HCM-03 §16, HCM-07 DAT-022/§19.1, HCM-10 INF-027, HCM-14 ST-12/13/14, HCM-11 STAT-015 | Immutabilità ordinaria compatibile con trattamento legittimo e riconciliazione dopo restore. Liceità/retention ancora da definire. |
| Isolamento multi-tenant e di sede | HCM-07 DAT-019, HCM-14 §9, HCM-16 CI-01–07 | RLS fail closed, ruolo non proprietario/no BYPASSRLS e test CI indipendenti dagli agenti; verificare anche file, job, eventi, ricerche, export, cache. |
| Reporting riservato | HCM-08 API-015/021, HCM-11 STAT-001/004/005/019/023, HCM-14 TST-024 | Direzione non delegabile, null distinto da zero, stime distinte da effettivi, P4 non deve degradare P1. |
| GPS e provider | HCM-01 §6–8, HCM-09 §7/16, HCM-11 STAT-008, HCM-14 TST-021/022 | Nessun GPS continuo smartphone; veicolo solo dopo gate legale, provider e cache subordinati ai termini. Nessuna posizione live inventata. |
| Continuità del servizio | HCM-04 §10, HCM-07 DAT-022, HCM-10 INF-025/026/027, HCM-14 TST-023 | RPO 5 min/RTO 2 ore obiettivi preliminari, non SLA; backup non equivale a restore provato. |
| Prima release completa, non MVP | HCM-01 §8, HCM-02 §B, HCM-09 §16, HCM-14 §1/14, HCM-15 §3/4 | Nessun residuo funzionale ammesso al rilascio; investimento cloud definitivo subordinato ai benchmark. |
| H0 e processo sicuro | HCM-15 §1/3/4, HCM-16 §16.14/16.16–18 | Harness e CI bootstrap su fixture prima del prodotto; test applicativi progressivi da M02/M03. Gate non ancora superati. |

Questi riscontri mostrano coerenza nelle regole esaminate; non sono una lettura semantica completa di ogni affermazione di 190 mila parole, di ogni endpoint o di tutti i 340 scenari. Non si può concludere assenza di contraddizioni residue.

## 4. Registro rilievi e risoluzioni documentali

| ID | Priorità/condizione | Rilievo e fonte | Trattamento |
|---|---|---|---|
| AUD-R01 | Alta prima del bootstrap | Due bozze HCM-02 precedenti esistono accanto a draft.2. Un agente che apre il file per nome generico può usare una specifica obsoleta. | Usare solo i nomi del manifest §7. In repository operativo escludere bozze obsolete dall'albero delle fonti attive; conservarle separatamente per storico. Non cancellate qui. |
| AUD-R02 | Media, prima di generare backlog | HCM-13 §6/9 contiene la fotografia precedente a HCM-14 (80 link mancanti); HCM-14 §16 li risolve senza modificare la matrice originale. | Leggere HCM-13 per ID/owner/milestone e HCM-14 §16 per stato e link di prova aggiornati. Non riportare 80 gap come ancora aperti. Conservare snapshot e hash. |
| AUD-R03 | Media prima del bootstrap | HCM-15 §1/§4 M01 richiede Harness già configurato all'ingresso ma elenca anche «installare/configurare Harness» nel pacchetto di M01. HCM-16 §16.17/18 chiarisce BOOT prima di M01. | Interpretazione vincolante per il piano: BOOT-01–11 e H0 precedono M01; M01 verifica il risultato e consolida la progettazione, non avvia il prodotto prima di H0. Preparazione CI su fixture in BOOT, CI effettiva in M02/M03. Nessun doppio gate o dipendenza circolare. |
| AUD-R04 | Bassa prima di creare AGENTS.md | HCM-16 §16.8 contiene riferimento incompleto «HCM-09 §» per mobile. | Rinvio preciso: HCM-09 §7 (catalogo Android), §10 FLOW-07/08/09/10/13/16, §11–13; HCM-14 §6/9 e prove specifiche in §16. Usare riferimenti selettivi per task. |
| AUD-R05 | Alta per la chiusura del test plan | HCM-13 §8 contiene 340 casi, §6 cita 102 coppie distinte; HCM-14 non ha riesaminato semanticamente tutti i 340. | Per ogni milestone mappare i casi pertinenti e scomporre i CA in asserzioni; per tutti i casi residui registrare applicabilità, REQ/CA, eventuale duplicato motivato o prova da integrare. Verificare che un esito negativo non sia un falso PASS. Non dichiarare test coverage reale. |
| AUD-R06 | Alta per la certezza della baseline | HCM-02 §A/G e HCM-12 TBD-16: origine integrale, numerazione e prototipi non verificati; 2.1.15 ha una numerazione storica discordante; prime ipotesi orari mezzi/pausa non assunte come obbligo globale. | Conservare esattamente la lettura consolidata e il limite, recuperare fonti/prototipi se disponibili. Se emergono contrasti operativi sostanziali, non modificare in autonomia. Non imporre orario/pausa globale sulla base del solo esempio storico. |
| AUD-R07 | Alta prima di M03 e del go-live | HCM-04 §5.2 e §14 conserva 2FA opzionale, sessioni persistenti e accessi amministrativi; HCM-04 §3/§14 e HCM-08 API-019 mantengono restrittiva la visibilità chat individuali. | Non ampliare i permessi; chiudere matrice per azione, timeout/grant, recupero account, sicurezza privilegiata. Valutare mitigazioni e sottoporre modifiche sostanziali al titolare se necessarie. |
| AUD-R08 | Alta prima di integrazioni reali | HCM-07/08/10/11: TTL URL firmati dopo revoca, fonte telemetria, coerenza restore DB/oggetti, qualità metriche effettive e mapping wire restano da dettagliare. | In M01/M02 definire confini, in milestone pertinenti collaudare proxy/TTL, inventario RLS, classificazione misure, restore/revoche. Nessun uso di GPS reale o dati personali prima dei gate. |
| AUD-R09 | Bloccante per H0 | HCM-16 HTBD-01–10: toolchain, isolamento, account, budget e ammissione plugin non verificati. | BOOT-02–11, prova canary filesystem/egress, nessun accesso prod, fixture e controlli CI. Plugin non ammessi disabilitati. Benchmark A/B previa autorizzazione risorse. |

R01–04 sono chiarimenti di utilizzo dei documenti, non modifiche delle funzionalità; registrati qui e da riportare nelle istruzioni operative al momento della configurazione. R05–09 rimangono aperti nei rispettivi gate. Nel verbale originario nessun file sorgente era stato riscritto. La revisione del 01/12 aggiorna i documenti indicati in §9, senza chiudere alcun TBD tecnico o giuridico. Le scelte di identificativi AUD, classificazione delle priorità e manifest sono formalizzazioni organizzative dell'assistente.

## 5. Condizioni di avanzamento

Non serve chiudere oggi tutti i parametri del motore, scegliere il cloud o certificare la privacy. Bisogna impedire che il prossimo passo presupponga tali condizioni già soddisfatte. In particolare:

- Prima di H0: completare verifica della baseline e registrare limiti, definire ambiente isolato e account minimi, condizioni servizio AI, budget/costi se pertinenti, responsabili umani, ammissione di ogni componente attivo, worktree/branch/CI, prove HT applicabili e benchmark bootstrap (HCM-16 §16.17–18). Il recupero integrale delle fonti non è attestato; non chiamare chiuso HTBD-10.
- Prima di M02: gate G-M01, contratti pertinenti e piano esecutivo versionato, ADR/TBD valutati, nessuna implementazione senza DoR. M03 e introduzione successiva di ogni componente tenant-scoped: RLS inventario e test positivi/negativi con ruolo reale, test scope e pool; mai considerare sufficiente un test in cui A non può vedere neanche A. Proteggere i test e la CI da modifiche non revisionate.
- M04–M10: chiusura dei TBD che impediscono il rispettivo task, asserzioni di accettazione e review; nessuna decisione algoritmica, KPI, URL o GPS introdotta come fatto operativo non validato. Prima di produzione: HCM-14 §14 e G-M11/M12, tutti i requisiti applicabili verificati, pen test, benchmark, restore, condizioni privacy e responsabilità, nessuna funzionalità mancante.

## 6. Prossimo passo pratico — BOOT-01 → BOOT-02

Il titolare ha approvato ADR-DEV-01: strategia Local-first ibrida, MacBook M1/8 GB per attività leggere isolate, cloud complementare, GitHub/CI indipendenti. BOOT-02 in corso; 6,4 GiB disponibili al rilevamento, quindi sospendere installazioni pesanti finché lo spazio non è rivalutato. Il runtime, le condizioni di servizio, il confine di isolamento, le prove di compatibilità e i costi non sono ancora validati. Usare il rapporto BOOT-02 Local-first ibrido e HCM-10 §19/HCM-16 §16.17.2. Non montare home, SSH agent, socket Docker o credenziali produttive. La sola strategia approvata non autorizza accessi cloud, acquisti, installazioni o M01. BOOT-01 mantiene baseline candidata e revisione semantica residua; BOOT-03–11 e H0 restano da completare.

## 7. Manifest dei sedici file canonici

I digest identificano la fotografia di lavoro, non un'approvazione della release. Non importare come fonti attive `HCM-02_Specifiche_Requisiti_Funzionali.md` e `HCM-02_Specifiche_Requisiti_Funzionali(1).md`. Le versioni precedenti sono preservate separatamente; importare soltanto la presente baseline candidata aggiornata.

| Documento | SHA-256 |
|---|---|
| `HCM-01_Visione_Obiettivi_Perimetro.md` | `4929bd830176ec267781aff9e43afed0e6ab97e7e445d30ee1df48cde46a1ab5` |
| `HCM-02_Specifiche_Requisiti_Funzionali_v1.0.0-draft.2.md` | `9f9c18054d8e18d3a849249e15e0bae95867f0001bd52df1eb3b9a802f013995` |
| `HCM-03_Regole_Operative_Vincoli_Aziendali.md` | `e0160956204c06b11648b231a26392724d3aabc0dbcfd7811a9dc2af68ae1f5e` |
| `HCM-04_Ruoli_Autorizzazioni_Sicurezza.md` | `048321c9c4f11a96301ce4a9782ee5e44d063bb56cf703811beaa8550f730bb9` |
| `HCM-05_Architettura_Tecnologica.md` | `c8180641af2cd12cb117bcaa48de6ba9f02fec9b33f902cc6b4c68a05b081ce6` |
| `HCM-06_Modello_Matematico_Algoritmi.md` | `850b8c756477c3e3a85ddd0e467d530a4ceb9345508a5ce67fbfc7f68a3a61d9` |
| `HCM-07_Modello_Dati_Database.md` | `0f1447874ecffe963ba1bfa2192c9ea30af2a6c51355f827f9ff529f6e8f35fe` |
| `HCM-08_API_Integrazioni.md` | `c3ed9c75fb85d2c143d9355a654de836b5e1b48daae3be0f2b7288780c622e32` |
| `HCM-09_Interfacce_Flussi_Utente.md` | `89e1bc4e303d3713b31ddeeed3428dab577f325a0f59acd0769b51c99dfb9f23` |
| `HCM-10_Infrastruttura_Deployment.md` | `4181c040780638c5eb78eb85dc91bf780aa10d498022fb7f7d81dede3fc503d2` |
| `HCM-11_Dizionario_Indicatori_Statistici.md` | `d41a63a9360fdcbf34a48e172779433252758aa5a37b218ee7b3f154da012936` |
| `HCM-12_Registro_Decisioni_Progettuali.md` | `40553c8dbaf5a76308ed0d186b8f8562614a2bc85268dd502bc45e6d4d0cfb89` |
| `HCM-13_Matrice_Tracciabilita_Requisiti.md` | `e2a1b5a811aadb5e34b97bf6b6e92ef719929f86899d04123bcb921691ef5b20` |
| `HCM-14_Strategia_Testing_Validazione.md` | `6b579abf8299a5fb99afabfea20ec7edd1224483b6265efcf74adfca0d7ce17a` |
| `HCM-15_Roadmap_Sviluppo.md` | `c480d55ed46ca0be1fb951f8c4b9c25d39a71ee85abf3180cbcdeaf7f5d7818a` |
| `HCM-16_Configurazione_Governance_Agent_Harness.md` | `f81ddc6b920c0307f1d132dec853a023cb7791d0f8a15b3377f520935e487fae` |

## 8. Limiti ed esito del gate

La verifica strutturale è passata e la revisione mirata delle regole ad alto rischio non ha evidenziato incompatibilità sostanziali tra i passaggi consultati. La revisione semantica esaustiva delle 16 fonti, la validazione delle conversazioni e prototipi originali e la verifica integrale degli scenari non sono state completate. Non sono state eseguite verifiche delle versioni dei tool, test applicativi, test CI, benchmark o collaudi di plugin; non sono stati creati repository remoti, account, configurazioni operative o infrastrutture. H0 rimane NOT_RUN/non autorizzato. Esito: proseguire con la preparazione controllata del bootstrap, senza dichiarare il progetto implementabile senza ulteriori verifiche o pronto alla produzione.

## 9. Revisione del 1 dicembre 2026 — ADR-DEV-01

Il titolare ha approvato la strategia ibrida e richiesto le modifiche documentali. Sono stati riaperti tutti i 16 file canonici disponibili, con verifica mirata dei passaggi pertinenti e delle dipendenze di integrità. HCM-05/10/12/14/15/16 revisionati nel contenuto di processo; HCM-13 aggiornato per hash e nota di applicabilità, senza modifiche alla matrice. Nove file canonici restano byte-identici. HCM-02 draft.2, requisiti, criteri, regole operative, modello, API, UX e KPI non cambiano. Le righe originarie HCM-05 e HCM-10 fino alla prima riga del registro revisioni conservano la posizione e il testo salvo metadati di versione/data; le aggiunte sono finali, per mantenere i locator HCM-13. Le righe REQ/CA/W/TV/GX dei registri e matrici HCM-12/13/14/15 sono state confrontate esattamente. Le correzioni AUD-R03 e R04 sono integrate in M01 e HCM-16.

La fotografia aggiornata in §7 sostituisce quella precedente per il lavoro corrente, non cancella la storia. I controlli §2 riportano i risultati del 29/11; le verifiche di questa revisione sono riportate nel changelog e nei controlli automatici allegati. Non costituiscono nuovo audit semantico completo, audit delle condizioni dei fornitori o test del prodotto. H0 rimane NOT_RUN.
