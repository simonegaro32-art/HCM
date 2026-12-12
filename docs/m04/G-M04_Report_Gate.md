# M04 — Report di gate G-M04

Data 2026-12-12 (Roma). Milestone M04 "Configurazione aziendale". Baseline 1.1 integra. Riferimenti: HCM-15 §M04 (r.135-143), indice di milestone [README.md](README.md), record per pacchetto in [pacchetti/](pacchetti/), DoR in [01_DoR_M04.md](01_DoR_M04.md). Decisioni del titolare in M04: DEC-55…71 (`docs/DECISIONI.md`).

**Firmato dal titolare il 2026-12-12: PASS con residui.**

## 1. Pacchetti W (9 di 9)

Tutte le PR sono state unite con `ci-ok` verde tramite `scripts/hcm_merge_pr.py`. I pacchetti che toccano RLS, permessi, accesso, migrazioni o dati hanno avuto la revisione indipendente di `domain-architect` (DEC-26). Evidenze, prove e residui per pacchetto: `pacchetti/W-xxx.md`.

| W | Contenuto | PR | Implementazione | Verifica |
|---|---|---|---|---|
| W-CFG-001 | Attivazione delle aziende dal pannello del gestore piattaforma, prima sede e prima Direzione, PDF delle credenziali lato browser | #97, #98 | IMPLEMENTED | PASS |
| W-CFG-009 | Disattivazione e riattivazione dell'azienda (DEC-62) | #99, #101 | IMPLEMENTED | PASS con residuo (issue #102, job vecchi alla riattivazione) |
| W-CFG-006 | Prodotto unico completo, nessun interruttore per azienda | #101 | IMPLEMENTED | PASS |
| W-CFG-002 | Parametri di azienda e sede, eredità, override e reset (DEC-63, DEC-64, DEC-66) | #103 | IMPLEMENTED | PASS |
| W-CFG-004 | Configurazione guidata: intervalli consigliati, conferma fuori dal consigliato, pagina Parametri | #104, #108 | IMPLEMENTED | PASS |
| W-CFG-003 | Delega della configurazione, account, permessi, sessioni e dispositivi nell'hub | #105-#108 | IMPLEMENTED (passi 1-4) | PASS in CI; L13 col titolare rimandata a fine M06 |
| W-CFG-007 | Cataloghi di qualifiche, dotazioni e prestazioni con revisioni (DEC-67) | #111 | IMPLEMENTED | PASS |
| W-CFG-005 | Logo e nome dell'azienda, hub e app (DEC-67, DEC-68), aggiornamento Expo | #110, #112 | IMPLEMENTED | PASS; Android su emulatore per il logo NOT_RUN |
| W-CFG-010 | Onboarding guidato (DEC-69, DEC-70) | #113 | IMPLEMENTED | PASS |

## 2. Criteri del gate (HCM-15 r.142)

| Criterio | Evidenza | Esito |
|---|---|---|
| Onboarding riproducibile con tenant isolati | Attivazione atomica di due aziende con rollback completo (W-CFG-001); onboarding interrotto, ripreso da una sessione nuova, bloccato con i minimi mancanti e completato, con due aziende indipendenti e 404 uniformi fra loro per D, A e O (TV-CFG-010, INT-16, W-CFG-010); inventario di isolamento su tutte le tabelle nuove (0025-0030) | PASS |
| Solo ruoli autorizzati modificano parametri | Valori aziendali solo dalla Direzione con mandato su tutte le sedi; override di sede anche dall'Amministrativo delegato su quella sede; deny e deleghe parziali provati; audit delle negazioni (W-CFG-002, W-CFG-004, W-CFG-003) | PASS |
| Nuovi valori non cambiano silenziosamente le visite | Ogni modifica crea una revisione di sola aggiunta; nessuna simulazione o ottimizzazione automatica; nessuna visita esiste ancora (M06) | PASS di progetto; prova sulle visite reali in M06 (SC-03-25) |
| Cataloghi non distruggono lo storico | Nessuna cancellazione, solo disattivazione; revisioni immutabili delle prestazioni; registro `catalog_event` di sola aggiunta; dipendenze mostrate prima di disattivare (W-CFG-007) | PASS |
| Il wizard completa la verifica di risorse in M05 e il collaudo in M11 | Passi operatori, veicoli e turni presenti come «in arrivo», non ancora prerequisiti (DEC-69) | Previsto: M05 e M11 |

## 3. Strategia di prova (HCM-15 r.143)

| Livello | Evidenza | Esito |
|---|---|---|
| L02-L03 unità e proprietà | pytest delle regole pure (parametri, margine di viaggio, PNG, minimi); Vitest dell'hub e dell'app | PASS |
| L04 persistenza | PostgreSQL reale in CI, migrazioni 0025-0030 con downgrade fail closed provato | PASS |
| L05 contratto | OpenAPI con `--check`, tipi dell'hub generati dal contratto | PASS |
| L06 integrazione | `compose-integration` con PostgreSQL e RabbitMQ reali | PASS |
| L07 browser | Playwright in CI (DEC-65): accesso, parametri, account, tastiera, cataloghi, marchio, onboarding | PASS |
| L12 sicurezza | Revisioni indipendenti DEC-26 su ogni pacchetto sensibile, correzioni applicate | PASS nel perimetro; pentest indipendente in M11/M12 |
| Deleghe, reset dell'eredità, disattivazione e riattivazione | W-CFG-003, W-CFG-002/004, W-CFG-009 | PASS |
| L13 e UA-12 col titolare | Prova guidata dell'hub (onboarding, cataloghi, parametri, attivazione) | NOT_RUN: rimandata dal titolare a fine M06 con le demo (scelta dell'11/12) |

## 4. Residui principali (nessuno bloccante per M05)

| # | Residuo | Owner | Quando |
|---|---|---|---|
| 1 | L13 e UA-12: prova guidata dell'hub col titolare | titolare + agente | Fine M06, con la prima demo |
| 2 | Passi operatori, veicoli e turni dell'onboarding e verifica delle risorse | agente | M05 |
| 3 | Pagina dell'hub per aggiungere sedi (il server ha già `POST T/sites`) | agente | M05 |
| 4 | Job vecchi non rivalidati alla riattivazione di un'azienda (issue #102) | agente | M05/M06 |
| 5 | Prova delle visite reali dopo un cambio di parametri (SC-03-25) e calibrazione dei valori provvisori (TBD-18) | agente + titolare | M06 |
| 6 | Catalogo provvisorio dei motivi (API-TBD-01); conservazione di `catalog_event` e `tenant_branding_event` da definire | titolare | Prima di dati reali |
| 7 | App Android: prova di logo e nome su emulatore; telefono fisico (TBD-23) | agente / titolare | M05 / prima dell'uso con operatori |
| 8 | Ruolo del gestore piattaforma in produzione (TBD-25), staging, provider email reale | titolare | Prima di M11/M12 |
| 9 | Piccoli residui di interfaccia: trappola del focus nel riquadro credenziali del GP; spiegazioni dei parametri da far rileggere al titolare | agente / titolare | M05 |

## 5. Esito proposto

**G-M04: PASS con residui.** Quattro criteri del gate su cinque sono dimostrati con prove riproducibili in CI; il quinto (risorse nel wizard e collaudo) è per definizione di M05 e M11. La prova guidata L13/UA-12 è NOT_RUN per scelta del titolare, che l'ha rimandata a fine M06. Nessun residuo blocca M05 (risorse).

Il passaggio di M04 **non** autorizza acquisti, servizi a pagamento, pubblicazioni, staging, dati reali o modifiche sostanziali (HCM-15).

## 6. Firma del titolare

**G-M04 PASS con residui**, firmato dal titolare il 2026-12-12 alle 11:54 (Roma) con «Ok avanti tutta» in risposta alla richiesta di firma nel thread di M04 ondata 4. M04 è chiusa; M05 (risorse) può partire, un'ondata per thread. La firma non autorizza spese, staging, dati reali o pubblicazioni.
