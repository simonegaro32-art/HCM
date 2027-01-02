# M08 — Report di gate G-M08

Data 2026-12-27 (Roma). Milestone M08 "Esecuzione e logistica". Baseline 1.1 integra. Riferimenti: HCM-15 §M08 (r.191-199, tabella r.517-564), indice di milestone [README.md](README.md), record in [pacchetti/](pacchetti/), DoR in [01_DoR_M08.md](01_DoR_M08.md). Decisioni prese in M08: DEC-143…170 (`docs/DECISIONI.md`), scelte dall'agente su delega del titolare.

**Firmato dal titolare il 2027-01-02: PASS con residui** (§8). La prova guidata L13 non risulta superata: provando la demo il titolare ha trovato diverse cose da sistemare, non ancora elencate, che restano un residuo.

## 1. Requisiti (43 di 43)

42 pacchetti W più REQ-OPS-004, assorbito: nessun codice suo, solo la verifica integrata (HCM-15). Ogni PR è unita solo con `ci-ok` verde tramite `scripts/hcm_merge_pr.py`; per l'ondata 7 e questo report vale la stessa condizione, e le prove di `operatore.spec.ts` devono risultare eseguite, non saltate. Ogni ondata ha avuto revisioni indipendenti, con esiti nei record.

| Ondata | W | Contenuto | PR | Implementazione | Verifica |
|---|---|---|---|---|---|
| 1 | W-HUB-031, 023, W-APP-001, 002, 003, 012, W-OPS-005, 006, 013, W-SCH-003 | Agenda e scheda della visita, arrivo, inizio, fine, interrotta, non eseguita, navigazione esterna | #161 | IMPLEMENTED; W-APP-001 in parte | PASS; CA-APP-001-01 parziale: Chat in M09 |
| 2 | W-OPS-007, W-ARC-009, W-APP-010, 005, 009 | Lavoro senza rete, invio e conflitti, checklist, visita modificata | #162 | IMPLEMENTED; W-ARC-009 con la deroga di DEC-148 | PASS |
| 3 | W-OPS-001, 002, 003, W-STA-013, W-SCH-001, 002, W-HUB-020, 019 | Orari previsti ricalcolati, giro già partito, note, recupero in giornata | #163 | IMPLEMENTED | PASS |
| 4 | W-HUB-021, 022, W-OPS-008, W-COM-001, 002 | Correzione degli orari veri, riapertura, passaggio con l'operatore senza rete | #164 | IMPLEMENTED | PASS; indicatori ricalcolati in M10 |
| 5 | W-LIF-006, W-HUB-004, 017, W-APP-006, 007, 008, W-STA-012 | Avvisi nell'ufficio e nell'app, imprevisti, fine turno, profilo | #165 | IMPLEMENTED in parte | PASS per gli avvisi dentro hub e app; notifica ad app chiusa **non realizzata** (TBD-23) |
| 6 | W-APP-004, W-OPS-009, 010, 011, 012, W-SEC-010, W-VEH-009 | Mappa, posizione simulata, rientro in ritardo, correzione degli indirizzi | #166 | IMPLEMENTED con sorgente simulata | PASS per la parte simulata; sfondo Google e GPS vero **non realizzati** |
| 7 | Verifica integrata di REQ-OPS-004, demo, guida | Ufficio e telefono sullo stesso server | PR di questo report | IMPLEMENTED | PASS solo con `ci-ok` verde della PR e con UA-06, UA-07 e UA-08 eseguite (di sera si saltano: NOT_RUN) |

## 2. Criteri del gate (HCM-15, §M08)

| Criterio | Evidenza | Esito |
|---|---|---|
| Visite confermate visibili subito | `test_agenda_api.py` (CA-HUB-031-01); contro il server vero, `operatore.spec.ts` trova sul telefono le visite appena confermate | PASS |
| Invio dal telefono ripetibile senza doppioni | `test_sincronizzazione_api.py` (ripetuti, fuori ordine, due telefoni, CA-OPS-004-01 da due strade); `operatore.spec.ts` manda ogni registrazione due volte; app vera sull'emulatore con rete tolta e ridata | PASS |
| Nessuna doppia visita in una riassegnazione critica | `test_passaggi_api.py`: il blocco vero, anche nel database; `operatore.spec.ts` (UA-08): lo stato sul telefono e il percorso dell'ufficio che avvisa chi è senza rete | PASS |
| Orari previsti separati dai concordati | `test_giro_in_corso_api.py`, `test_previsioni.py` | PASS |
| Stato reale corretto | `test_agenda_api.py`, `test_rettifiche_api.py`; ufficio e telefono leggono lo stesso stato | PASS |
| Notifiche in turno e avvisi | Avvisi nell'hub e nell'app aperta, striscia solo in turno (`test_notifiche_api.py`, `mobile/test/avvisi.test.ts`) | **PASS parziale**: ad app chiusa il telefono non suona. Serve un fornitore esterno, scelta del titolare |
| GPS vero solo dopo i gate giuridici e tecnici | Il database accetta solo la sorgente simulata (`test_migrazione_0064.py`); l'app non legge la posizione (`nessuna-posizione.test.ts`) | PASS: il GPS vero è spento |

## 3. Che cosa non dimostrano queste prove

- La posizione dei mezzi e i minuti di strada sono inventati: non dicono se la mappa e i ritardi sarebbero utili nella realtà.
- `operatore.spec.ts` usa un telefono simulato: parla col server come l'app, ma non è l'app. L'app vera è provata a parte, su un emulatore e con una visita sola.
- Nessuna prova su un telefono vero, con molte persone insieme o per una giornata intera.
- La sera le prove con le visite di oggi si saltano (dopo le 22, il passaggio dopo le 19): in quelle corse della CI risultano NOT_RUN.

## 4. Strategia di prova

| Livello | Evidenza | Esito |
|---|---|---|
| L02-L03 unità e proprietà | pytest, Vitest di hub e app | PASS |
| L04-L06 persistenza, contratto, integrazione | PostgreSQL vero, migrazioni 0059-0064 con RLS e ritorno indietro, OpenAPI, `compose-integration` | PASS |
| L07 hub nel browser | Prove simulate e contro il server vero (`hub-reale`), da questa ondata anche le parti di UA-06, UA-07 e UA-08 fra telefono (simulato) e ufficio; checklist e mappa dell'app sono in L08, «interrotta» senza rete è in `test_sincronizzazione_api.py` | PASS |
| L08 app Android | APK vero su emulatore in CI: accesso, mappa, visita, senza rete, riavvio, invio | PASS su emulatore; telefono vero NOT_RUN |
| L09 matematica | Solo per gli orari previsti, con regole pure (`test_previsioni.py`); il motore non è cambiato | PASS |
| L11 resilienza | Ricalcolo che fallisce, risposta persa, rete che cade e torna, telefono revocato (`test_giro_in_corso_api.py`, `test_sincronizzazione_api.py`) | PASS nelle prove; aggiornamento dell'app su telefoni veri NOT_RUN |
| L12 sicurezza | Due aziende e due sedi sulle rotte nuove; revisioni DEC-26 | PASS nel perimetro; pentest in M11/M12 |
| L13 UAT | Guide di M06, M07 e M08 | **NOT_RUN** |

## 5. Questioni aperte (TBD) indicate da HCM-15

| TBD | Oggi | Chi decide |
|---|---|---|
| TBD-03 riassegnazione con operatore senza rete | DEC-159, DEC-160: provvisorie | titolare, dopo la prova 7 della guida |
| TBD-05 cause e priorità degli avvisi | DEC-161, DEC-162 | titolare |
| TBD-09 durata del lavoro senza rete | 24 ore, più 2 per chiudere una visita aperta (DEC-28, DEC-41, DEC-148) | titolare |
| TBD-10 ordine di invio, revoca e cancellazione | DEC-148, DEC-150 | titolare |
| TBD-13 GPS e controllo dei lavoratori | Solo simulazione. Prima serve la verifica giuridica (SV-27) | titolare, con un consulente |
| TBD-18 soglie | 15 minuti di ritardo, 10 di segnale vecchio, 60 per il rientro intermedio: parametri modificabili | titolare |
| TBD-19 apparecchi GPS | Nessuno scelto | titolare, dopo TBD-13 |
| TBD-23 notifiche ad app chiusa, Android minimo | Non realizzate (DEC-162) | titolare (fornitore) |
| TBD-25 fornitori e costi | Google non è attivo: né sfondo della mappa né tempi di viaggio | titolare (costi) |

Nessuna blocca M09. Tutte vanno chiuse prima di dati reali.

## 6. Residui principali

| # | Residuo | Owner | Quando |
|---|---|---|---|
| 1 | Prove guidate L13 di M06, M07 e M08; firme di G-M06, G-M07 e G-M08 | titolare | Appena può; il lavoro prosegue su sua richiesta |
| 2 | Notifica del telefono ad app chiusa | titolare, poi agente | Dopo la scelta del fornitore |
| 3 | GPS vero, posizione vera nell'app, sfondo di Google Maps | titolare, poi agente | Dopo verifica giuridica e scelta dei costi |
| 4 | Chat nel menu dell'app | agente | M09 |
| 5 | Indicatori ricalcolati dopo una correzione; note, avvisi e proposte di indirizzo in conservazione ed esportazione dei dati personali | agente | M10, prima di dati reali |
| 6 | Pulsante «rientro in sede» nell'app per i rientri non previsti (DEC-75): oggi li registra l'ufficio | agente | Da pianificare |
| 7 | Una visita fatta davvero dalla persona di prima, dopo un passaggio, non si può registrare come eseguita da lei | agente | Da pianificare |
| 8 | Caratteri molto grandi nell'app, contrasto e audit WCAG, telefoni veri, carico | agente | M11 |
| 9 | Prove rimandate da M02 a M08 (scala in staging, tracce, canale degli allarmi): non fatte, perché non esiste uno staging (DEC-17) | titolare (fornitore), poi agente | M11/M12 |
| 10 | Residui di G-M06 e G-M07 ancora aperti | come lì | come lì; il n.3 di G-M07 è chiuso salvo il GPS vero |

I residui minori stanno nei record delle ondate.

## 7. Esito proposto

**G-M08: PASS con residui**, condizionato alla prova guidata L13 senza difetti bloccanti e all'accettazione del residuo n.2: una parte del criterio sulle notifiche non è realizzata. Se il titolare firma prima di fare la prova, L13 resta un residuo NOT_RUN dichiarato.

Il passaggio di M08 **non** autorizza acquisti, servizi a pagamento, GPS vero, pubblicazioni, staging, dati reali o modifiche sostanziali (HCM-15).

## 8. Firma del titolare

**G-M08 PASS con residui**, firmato dal titolare il 2027-01-02 alle 10:17 (Roma) con «intanto ti firmo tutto», insieme agli altri gate in attesa (G-M06, G-M07, G-M08, G-M09 e G-M10).

Prima ha provato la demo e ha trovato diverse cose da sistemare. Non le ha ancora elencate e ha scelto di vederle a sviluppo finito: «io direi di farli alla fine finisci tutto e poi ne parliamo». Sono quindi un **residuo dichiarato**, la cui gravità non si conosce ancora, e la prova guidata L13 **non risulta superata**.

La firma vale per questo gate con i residui scritti sopra. Non vale per G-M11 e G-M12, che non ci sono ancora, e non autorizza rilascio, spese, staging, dati reali o durate di conservazione.
