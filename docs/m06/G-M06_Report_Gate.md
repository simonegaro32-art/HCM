# M06 — Report di gate G-M06

Data 2026-12-25 (Roma). Milestone M06 "Richieste e pianificazione ordinaria". Baseline 1.1 integra. Riferimenti: HCM-15 §M06 (r.163-171, tabella r.439-482), indice di milestone [README.md](README.md), record in [pacchetti/](pacchetti/), DoR in [01_DoR_M06.md](01_DoR_M06.md). Decisioni prese in M06: DEC-87…118 (`docs/DECISIONI.md`), scelte dall'agente fra le consigliate su delega del titolare (2026-12-17), tranne DEC-93 p.5 decisa da lui.

**Firmato dal titolare il 2027-01-02: PASS con residui** (§6). La prova guidata L13 non risulta superata: provando la demo il titolare ha trovato diverse cose da sistemare, non ancora elencate, che restano un residuo.

## 1. Pacchetti W (39 di 39)

Ogni PR è unita solo con `ci-ok` verde tramite `scripts/hcm_merge_pr.py`; per la #153 (ondata 7 e questo report) vale la stessa condizione. Ogni ondata ha avuto la revisione indipendente di `domain-architect` (DEC-26) e, sull'hub, di `code-reviewer`; rilievi corretti o motivati nei record.

| Ondata | W | Contenuto | PR | Implementazione | Verifica |
|---|---|---|---|---|---|
| 1 | W-REQ-001, W-REQ-007, W-HUB-029 | Pazienti, domicilio e accesso, nessun archivio attivi/inattivi | #138 (W-HUB-029 anche #153) | IMPLEMENTED | PASS; applicazione della conservazione in M11 |
| 2 | W-REQ-006, 003, 008, 004, 002, W-HUB-033, 025, 026 | Richieste singole, ricorrenti e multiprestazione, priorità, duplicati, disponibilità del paziente | #140 | IMPLEMENTED | PASS |
| 3 | W-HUB-006, 028, 027, 011, W-LIF-002, W-LIF-001, W-VIS-003 | Slot, viaggi stimati, conferma atomica e parziale, stati | #143, #144, #145, #146 (presenza in #153) | IMPLEMENTED | PASS; «completare» una visita in M08 |
| 4 | W-VIS-001, W-VIS-002, W-LIF-003, 004, 005 | Conflitti, rimedi, riesame dei pendenti, scadenze | #148, #149, #150 | IMPLEMENTED | PASS |
| 5 | W-HUB-009, 003, 030 | Modifica assistita, effetti prima della conferma, cambio di domicilio | #151 | IMPLEMENTED | PASS |
| 5 | W-REQ-009 | Modifica dopo la conferma | #151, #152 | IMPLEMENTED in parte | PASS; CA parziale: durata e cancellazione sì, attrezzatura aggiunta non ammessa |
| 5 | W-HUB-005 | Nessuna azione massiva | #151 | IMPLEMENTED in parte | PASS; CA parziale: proposta su più visite in M07 |
| 6 | W-HUB-008, 007, 024, 032 | Cancellazione con motivo, modifica e termine della ricorrenza, trasferimento fra sedi | #152 | IMPLEMENTED | PASS |
| 7 | W-HUB-002, 001, 010, 015, 014, 012, 018 | Calendario e tabella, pagina iniziale, bozze, viste, ricerca, storico, nessun passaggio di consegne | #153 | IMPLEMENTED | PASS (ci-ok PR #153); mappa in M08 |

## 2. Criteri del gate (HCM-15, §M06)

| Criterio | Evidenza | Esito |
|---|---|---|
| Flusso richiesta → slot → conferma atomica con UI e API | `test_pianificazione_api.py` (visita completa o nessuna scrittura); UA-01 in Chromium contro API e PostgreSQL veri, job `hub-reale` in CI | PASS |
| Solo risorse idonee | Validatore unico al commit: qualifica, turno, pausa, guida, veicolo (`test_validatore.py`, `test_idoneita_conferma.py`) | PASS |
| Orario concordato distinto | Accordo immutabile e mai senza verifica col paziente (`test_hub_028_…`); la modifica chiede una nuova verifica | PASS |
| Nessuna conferma silenziosa | Proposta mai trattata come conferma (`test_lif_001_…`); un conflitto o un import non cambia la visita (`test_vis_003_…`, `test_conflitti_api.py`) | PASS |
| Stati di fattibilità separati | Stato della visita e fattibilità sono campi diversi; conflitti aperti, risolti, verificati | PASS |
| Slot ricalcolati al commit | Risorsa occupata dopo la ricerca: rifiuto senza scritture; proposta scaduta o superata; 10 ripetizioni con un solo vincitore (`test_hub_011_…`) | PASS |

Ricorrenze avanzate e urgenze sono per definizione di M07 (HCM-15, §M06).

## 3. Strategia di prova

| Livello | Evidenza | Esito |
|---|---|---|
| L02-L03 unità e proprietà | pytest di slot, viaggi e validatore; Vitest dell'hub, 453 PASS | PASS |
| L04 persistenza | PostgreSQL reale; migrazioni di M06 con prove di RLS e di ritorno indietro | PASS |
| L05 contratto | OpenAPI `--check` e tipi dell'hub generati | PASS |
| L06 integrazione | `compose-integration` con PostgreSQL e RabbitMQ; riesame col broker | PASS |
| L07 browser | Playwright: 22 scenari simulati e 6 contro il server vero (UA-01, UA-02, UA-05, UA-12, pagina iniziale, viste e storico) | PASS |
| L09 matematica | Generatore confrontato con l'enumerazione completa (`test_slot_oracolo.py`) | PASS |
| L12 sicurezza | Due aziende e due sedi su tutte le rotte nuove, permessi negati, nessun dato personale in log ed errori; revisioni DEC-26 | PASS nel perimetro; pentest in M11/M12 |
| L13 UAT | Guida passo passo; i passi sono provati da un browser automatico, ma la prova è del titolare | **NOT_RUN** |
| Primo commit valido, scadenze, retry, impossibilità, provider finto | `test_pianificazione_api.py`, `test_conflitti_scadenze_riesame.py`, `test_riesame_api.py`, `test_viaggi.py` | PASS |
| UA-04 | Guasto e import: visita confermata ma non fattibile, fino a tre rimedi, applicazione con conferma | PARZIALE: assenza che tocca più visite in M07 |

Suite completa del server in locale: 2.554 PASS e 22 saltati prima delle ultime correzioni; dopo, rieseguiti solo i file toccati. La suite intera sulla versione finale è quella della CI della PR #153.

## 4. Residui principali (nessuno bloccante per M07)

| # | Residuo | Owner | Quando |
|---|---|---|---|
| 1 | Prova guidata L13 (UA-01/02/05, UA-12, account, residui di G-M03 e G-M04) | titolare + agente | Prima della firma, o come residuo se il titolare preferisce firmare prima |
| 2 | UA-04 completa e proposta su più visite (W-HUB-005); ricorrenze avanzate, urgenze | agente | M07 |
| 3 | Attrezzatura aggiunta a una visita già confermata (W-REQ-009) | agente; il titolare decide se serve | M07 |
| 4 | Visita in corso, completata, non eseguita; mappa nella pagina iniziale; avvisi in tempo reale | agente | M08 |
| 5 | Tempi di viaggio e coordinate finti, mai Google (DEC-88, TBD-25) | titolare (costi) | Prima di dati reali |
| 6 | Valori provvisori da confermare in blocco: matrice degli stati (DEC-96), motivi, finestre e limiti (DEC-93, 98, 99, 104, 106, 108, 111…116) | titolare | Prima di dati reali |
| 7 | Scelte aperte: esportazione dei pazienti, traccia delle consultazioni dell'anagrafica, avviso alla sede che riceve una richiesta, storico del paziente leggibile senza il permesso sull'anagrafica | titolare | M07-M10 |
| 8 | Conservazione dei pazienti e dei dati tecnici (TBD-11/12/13, DEC-118) | titolare / agente | M11 |
| 9 | Contrasto AA misurato e audit WCAG delle pagine (UX-TBD-12): NOT_RUN | agente | M11 |
| 10 | Residui di G-M05 ancora aperti: n.2 (avvisi e coda offline), n.3 (valori provvisori), n.4 (telefono fisico) | titolare / agente | Come in G-M05 |

## 5. Esito proposto

**G-M06: PASS con residui**, condizionato alla prova guidata L13 senza difetti bloccanti. Se il titolare firma prima di farla, L13 resta un residuo NOT_RUN dichiarato.

Il passaggio di M06 **non** autorizza acquisti, servizi a pagamento, pubblicazioni, staging, dati reali o modifiche sostanziali (HCM-15).

## 6. Firma del titolare

**G-M06 PASS con residui**, firmato dal titolare il 2027-01-02 alle 10:17 (Roma) con «intanto ti firmo tutto», insieme agli altri gate in attesa (G-M06, G-M07, G-M08, G-M09 e G-M10).

Prima ha provato la demo e ha trovato diverse cose da sistemare. Non le ha ancora elencate e ha scelto di vederle a sviluppo finito: «io direi di farli alla fine finisci tutto e poi ne parliamo». Sono quindi un **residuo dichiarato**, la cui gravità non si conosce ancora, e la prova guidata L13 **non risulta superata**.

La firma vale per questo gate con i residui scritti sopra. Non vale per G-M11 e G-M12, che non ci sono ancora, e non autorizza rilascio, spese, staging, dati reali o durate di conservazione.
