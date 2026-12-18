# M05 — Report di gate G-M05

Data 2026-12-17 (Roma). Milestone M05 "Risorse". Baseline 1.1 integra. Riferimenti: HCM-15 §M05 (r.149-159, tabella r.413-437), indice di milestone [README.md](README.md), record per pacchetto in [pacchetti/](pacchetti/), DoR in [01_DoR_M05.md](01_DoR_M05.md). Decisioni del titolare in M05: DEC-72…86 (`docs/DECISIONI.md`).

**Firmato dal titolare il 2026-12-17: PASS con residui.**

## 1. Pacchetti W (21 di 21)

Tutte le PR sono state unite con `ci-ok` verde tramite `scripts/hcm_merge_pr.py`. I pacchetti che toccano RLS, permessi, migrazioni o dati hanno avuto la revisione indipendente di `domain-architect` (DEC-26), con le correzioni applicate prima del merge; le pagine dell'hub anche la revisione del codice. Evidenze, prove e residui: `pacchetti/W-xxx.md`.

| Ondata | W | Contenuto | PR | Implementazione | Verifica |
|---|---|---|---|---|---|
| 1 | W-STA-001 | Operatori con qualifiche multiple, hub Operatori | #116, #117 | IMPLEMENTED | PASS |
| 1 | W-STA-002 | Sede principale e trasferimenti a richiesta e risposta (DEC-72, DEC-73), pagina hub delle sedi | #118, #119 | IMPLEMENTED | PASS |
| 1 | W-STA-007 | Abilitazione alla guida | #120 | IMPLEMENTED | PASS |
| 1 | W-STA-009 | Nessuna preferenza individuale (solo prove) | #121 | IMPLEMENTED | PASS |
| 2 | W-VEH-002 | Anagrafica e calendario dei veicoli (DEC-74) | #122, #123 | IMPLEMENTED | PASS |
| 2 | W-VEH-008 | Indisponibilità manuale del veicolo | #124 | IMPLEMENTED | PASS |
| 2 | W-VEH-007 | Riutilizzo del mezzo al rientro (DEC-75) | #125 | IMPLEMENTED | PASS |
| 2 | W-VEH-006 | Dotazioni per operatore (DEC-76) | #126 | IMPLEMENTED | PASS; CA-VEH-006-01 parziale (assegnazione in M06) |
| 3 | W-STA-005 | Turni spezzati e pause | #127 | IMPLEMENTED | PASS |
| 3 | W-STA-003 | Turni da Excel con anteprima ed esito (DEC-77, DEC-78), issue #102 | #128 | IMPLEMENTED | PASS |
| 3 | W-STA-015 | Prevalenza dell'ultimo Excel | #128 | IMPLEMENTED | PASS |
| 3 | W-CFG-008 | Formati Excel configurabili (DEC-79) | #129 | IMPLEMENTED | PASS |
| 4 | W-STA-014 | Nuova importazione autorevole, import concorrente (DEC-80) | #130 | IMPLEMENTED | PASS; CA parziale (visite in M06) |
| 4 | W-STA-016 | Fattibilità entro il turno (DEC-80) | #130 | IMPLEMENTED | PASS; CA parziale (visite in M06) |
| 4 | W-STA-006 | Straordinari e sforamenti dall'hub (DEC-81) | #131 | IMPLEMENTED | PASS; CA parziale (visite in M06) |
| 4 | W-STA-011 | Idoneità per qualifica senza deroghe (DEC-82) | #131 | IMPLEMENTED | PASS; CA parziale (conferma vera in M06) |
| 5 | W-VEH-001 | Occupazioni esclusive e proposta del veicolo (DEC-83) | #132 | IMPLEMENTED | PASS; CA parziale (conferma delle visite in M06) |
| 5 | W-VEH-003 | Equipaggi dinamici (DEC-84, 15 min provvisori) | #132 | IMPLEMENTED | PASS; CA parziale (blocchi veri in M06) |
| 5 | W-VEH-004 | Stabilità del veicolo nel turno (DEC-84) | #132 | IMPLEMENTED | PASS; CA parziale (approvazione vera in M06) |
| 5 | W-STA-008 | Continuità operatore-paziente, regola pura (DEC-84) | #132 | IMPLEMENTED | PASS; CA parziale (uso nel motore in M06) |
| 6 | W-REQ-005 | Checklist delle attrezzature: hub e app (DEC-85); passi risorse dell'onboarding (DEC-86); logo e nome su emulatore | #134 | IMPLEMENTED | PASS; avviso in tempo reale e offline in M08 |

## 2. Criteri del gate (HCM-15 r.157)

| Criterio | Evidenza | Esito |
|---|---|---|
| Risorse e disponibilità autorevoli | Operatori, qualifiche, sedi e trasferimenti (W-STA-001/002), veicoli con calendario e indisponibilità (W-VEH-002/008), turni e pause (W-STA-005), tutto con RLS FORCE, storico di sola aggiunta e audit; inventario di isolamento esteso a ogni tabella nuova (0031-0043) | PASS |
| Import con anteprima, esito e conflitti | Excel per righe e calendario, formati propri con versioni, anteprima sincrona, conferma esplicita, prevalenza dell'ultimo import, import concorrente provato, conflitti con codici (W-STA-003/015, W-CFG-008, W-STA-014) | PASS |
| Regole di idoneità, intervalli e assegnazione testate | Idoneità per qualifica senza deroghe, fattibilità entro il turno con le pause, abilitazione alla guida, equipaggi, stabilità del veicolo, continuità, proposta del veicolo (W-STA-011/016/007, W-VEH-003/004/001, W-STA-008) come regole pure con test | PASS nel perimetro; uso con visite reali in M06 |
| Checklist dati pronte | Checklist della sede, extra per operatore e giorno, una voce per tipo con tutte le origini, spunta idempotente in app, mancanza segnalata e sempre visibile in sede (W-REQ-005, CA-REQ-005-01); passo dell'emulatore in CI | PASS; notifica in tempo reale e coda offline in M08 |
| Impossibile doppia occupazione | Vincolo `EXCLUDE` su operatori e veicoli senza la sede, provato anche col ruolo applicativo (W-VEH-001, TV-VEH-001) | PASS |
| Onboarding: verifica delle risorse (residuo n.2 di G-M04) | Passi operatori, veicoli e turni disponibili; minimi «almeno un operatore attivo con qualifica» e «almeno un veicolo attivo» (DEC-86) | PASS; collaudo in M11 |

La conferma end-to-end con le visite è per definizione di M06, l'app completa di M08 (HCM-15 r.157).

## 3. Strategia di prova (HCM-15 r.159)

| Livello | Evidenza | Esito |
|---|---|---|
| L02-L03 unità e proprietà | pytest delle regole pure (idoneità, fattibilità, equipaggi, stabilità, continuità, checklist); Vitest di hub e app | PASS |
| L04 persistenza | PostgreSQL reale in CI; migrazioni 0031-0043 con downgrade fail closed provato | PASS |
| L05 contratto | OpenAPI con `--check`, tipi dell'hub generati | PASS |
| L06 integrazione | `compose-integration` con PostgreSQL e RabbitMQ reali | PASS |
| L07 browser e Android | Playwright in CI (operatori, trasferimenti, sedi, onboarding); emulatore Android in CI con checklist, logo e nome dell'azienda | PASS |
| L09 matematica | Oracoli indipendenti sulle regole pure (equipaggi, occupazioni); motore e benchmark in M06 | PASS nel perimetro |
| L12 sicurezza | Revisioni DEC-26 su ogni pacchetto sensibile, correzioni applicate | PASS nel perimetro; pentest in M11/M12 |
| Split shift, multiqualifica, veicolo, rientro, trasferimenti, import concorrente | W-STA-005, W-STA-001, W-VEH-002/008, W-VEH-007, W-STA-002, W-STA-014 | PASS |
| UA-04 in integrazione | Parte risorse provata in integrazione: import, guasto e assenza rendono le risorse indisponibili con codici di non fattibilità (W-STA-014/016, W-VEH-008, W-STA-006). Visite che restano confermate ma infattibili, fino a tre proposte e riassegnazione: dipendono dalle visite | PARZIALE: completamento in M06; prova col titolare con la demo di fine M06 |

## 4. Residui principali (nessuno bloccante per M06)

| # | Residuo | Owner | Quando |
|---|---|---|---|
| 1 | CA parziali che richiedono le visite (W-VEH-006, W-STA-014/016/006/011, W-VEH-001/003/004, W-STA-008) e UA-04 completa | agente | M06 |
| 2 | Avviso in tempo reale delle mancanze della checklist e coda offline delle spunte; extra derivati dalle visite confermate (SC-03-27) | agente | M08 / M06 |
| 3 | Valori provvisori da confermare in blocco: motivi di stato dell'operatore e di indisponibilità del veicolo, 15 minuti degli equipaggi (D16), codici di non fattibilità (D14), finestre della checklist 60/30/7 giorni (DEC-85), limiti dell'Excel (2 MB, 5.000 righe) | titolare | Prima di dati reali |
| 4 | Telefono fisico per l'app (TBD-23) | titolare | Prima dell'uso con operatori |
| 5 | Prova guidata dell'hub (L13, UA-12, ora anche risorse e checklist) | titolare + agente | Fine M06, con la prima demo |
| 6 | Residui di G-M04 ancora aperti: n.5 (SC-03-25, TBD-18), n.6 (API-TBD-01, conservazione dei registri), n.8 (TBD-25, staging, email); spiegazioni dei parametri da far rileggere (n.9). Chiusi in M05: n.2 (DEC-86), n.3 (pagina sedi, PR #119), n.4 (issue #102, PR #128), n.7 (emulatore, PR #134), focus del riquadro credenziali (PR #117) | titolare / agente | Come in G-M04 |

## 5. Esito proposto

**G-M05: PASS con residui.** I cinque criteri del gate sono dimostrati con prove riproducibili in CI nel perimetro delle risorse; la conferma con le visite e l'app completa sono per definizione di M06 e M08. UA-04 è parziale e si completa in M06. Nessun residuo blocca M06 (visite e pianificazione).

Il passaggio di M05 **non** autorizza acquisti, servizi a pagamento, pubblicazioni, staging, dati reali o modifiche sostanziali (HCM-15).

## 6. Firma del titolare

**G-M05 PASS con residui**, firmato dal titolare il 2026-12-17 alle 22:57 (Roma) con «Vai firmo» in risposta alla richiesta di firma nel thread di M05 ondata 6. M05 è chiusa; M06 (visite e pianificazione) può partire, un'ondata per thread. La firma non autorizza spese, staging, dati reali o pubblicazioni.
