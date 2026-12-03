# M02 — Report di gate G-M02

Data 2026-12-03, aggiornato alle 13:20 (firmato dal titolare). Milestone M02 "Fondazioni". Baseline 1.1 integra. Riferimenti: HCM-15 §M02 (r.107-115 e tabella r.352), record di milestone [README.md](README.md), decisioni DEC-17 (M02 solo locale e CI), DEC-19 (Android senza store), DEC-20 (merge dell'agente con CI verde).

## 1. Pacchetti W (15 di 15)

Tutte le PR sono state unite con `ci-ok` verde tramite `scripts/hcm_merge_pr.py`. I dettagli (piano, prove, residui) sono in [README.md](README.md).

| W | Requisito / CA | PR | Implementazione | Verifica |
|---|---|---|---|---|
| W-ARC-014 Continuous Delivery | REQ-ARC-014 / CA-ARC-014-01 | #16 | IMPLEMENTED | PASS parte CI (release verde e rossa provate); staging residuo (DEC-17) |
| W-ARC-002 Stack backend | REQ-ARC-002 / CA-ARC-002-01 | #19 | IMPLEMENTED | PASS |
| W-ARC-013 Distribuzione containerizzata | REQ-ARC-013 / CA-ARC-013-01 | #21 | IMPLEMENTED | PASS locale/CI; staging residuo |
| W-ARC-017 Integrità del database | REQ-ARC-017 / CA-ARC-017-01 | #23 | IMPLEMENTED | PASS nel perimetro M02 |
| W-ARC-007 Code e priorità dei job | REQ-ARC-007 / CA-ARC-007-01 | #25 | IMPLEMENTED | PASS (RabbitMQ e PostgreSQL reali) |
| W-ARC-001 Monolite modulare e worker | REQ-ARC-001 / CA-ARC-001-01 | #27 | IMPLEMENTED | PASS nel perimetro M02 |
| W-ARC-012 Osservabilità | REQ-ARC-012 / CA-ARC-012-01 | #29 | IMPLEMENTED | PASS nel perimetro M02 |
| W-ARC-011 Cache selettiva | REQ-ARC-011 / CA-ARC-011-01 | #31 | IMPLEMENTED | PASS nel perimetro M02 |
| W-ARC-016 Adattatori integrazioni | REQ-ARC-016 / CA-ARC-016-01 | #33 | IMPLEMENTED | PASS con provider finti; provider reali residuo (TBD-25) |
| W-ARC-008 Aggiornamenti in tempo reale | REQ-ARC-008 / CA-ARC-008-01 | #35 | IMPLEMENTED | PASS nel perimetro M02 |
| W-ARC-010 Storage allegati | REQ-ARC-010 / CA-ARC-010-01 | #37 | IMPLEMENTED | PASS (SeaweedFS e ClamAV reali in CI) |
| W-SEC-014 Cifratura e segreti | REQ-SEC-014 / CA-SEC-014-01 | #39 | IMPLEMENTED | PASS locale/CI; KMS residuo (DEC-17) |
| W-SEC-013 Backup e ripristino | REQ-SEC-013 / CA-SEC-013-01 | #41 | IMPLEMENTED | PASS locale/CI (RPO 1 s, RTO 14-15 s su dati sintetici minimi); staging residuo |
| W-ARC-003 Stack hub | REQ-ARC-003 / CA-ARC-003-01 | #43 | IMPLEMENTED | PASS nel perimetro M02 |
| W-ARC-004 Stack Android | REQ-ARC-004 / CA-ARC-004-01 | #45 | IMPLEMENTED | PASS: CI (APK standalone) e prova del titolare sull'emulatore Android Studio (2026-12-03, dopo la correzione della PR #50) |

## 2. Criteri del gate (HCM-15 r.115)

| Criterio | Evidenza | Esito |
|---|---|---|
| Build riproducibili | Lockfile con hash (pip) e package-lock (`npm ci`); immagini per digest; Node e Gradle verificati con SHA-256; modello Android fissato nel lockfile; registro di 87 dipendenze con firme di provenienza, Scorecard e licenze controllate in CI | PASS |
| dev/CI/staging separati | dev e CI separati (progetti Compose distinti, segreti per ambiente, `Settings.verifica()` blocca configurazioni insicure in staging/produzione) | PASS per dev/CI; **staging NOT_RUN** (nessun provider, DEC-17) |
| Test DB e broker reali | Job `rls-postgres`, `backend-checks` e `compose-integration` con PostgreSQL 17 e RabbitMQ reali; nessuno SKIPPED nella CI | PASS |
| Migrazione da zero | Servizio `migrazioni` in compose: database vuoto → 0005 a ogni esecuzione della prova compose; downgrade provato nei test | PASS |
| Artefatti versionati | Immagini taggate per revisione; workflow release con evidenza `release-evidence.json`; APK come artefatto CI con SHA-256 | PASS; registry protetto e firma delle immagini residui |
| Errori e retry osservabili | Metriche Prometheus e allarmi (W-ARC-012), stato dei job e tentativi in `tec_job` (W-ARC-007), esito backup in metriche (W-SEC-013), coda offline Android con tentativi e conflitti visibili | PASS |
| Nessun dato reale in test | Solo fixture sintetiche; gitleaks su ogni PR; nessuna credenziale nel repository (inventario segreti W-SEC-014) | PASS |

## 3. GX-ARC-020: gate con test bloccante e funzione incompleta

Rinviato da G-M01 al primo gate con codice. Eseguito in M02 con due prove reali:

| Prova | Evidenza | Esito |
|---|---|---|
| Release con test fallito voluto | Run [46857718946](https://github.com/simonegaro32-art/hcm/actions/runs/46857718946): `harness-tests` rosso → `ci-ok` rosso → `release-gate` rosso | PASS: release bloccata |
| Merge di una funzione incompleta | PR #45 con `npm audit` dell'app rosso (commit `74399a2`, `ci-ok` failure). `hcm_merge_pr.py 45` il 2026-12-02 verso le 23:50 UTC: "PR #45 NON unita" | PASS: merge rifiutato finché la CI non è verde |

## 4. Residui principali (nessuno bloccante per M03)

| # | Residuo | Owner | Quando |
|---|---|---|---|
| 1 | Staging, KMS, copie cifrate in area separata, prova RPO/RTO su volume rappresentativo, registry protetto (DEC-17, TBD-25) | titolare (scelta del provider) | Prima di M11 |
| 2 | Prova su un telefono Android fisico (oggi solo emulatore: il titolare non ha un telefono Android; TBD-23) | titolare | Prima dell'uso con operatori |
| 3 | 5 eccezioni npm audit negli strumenti di build Expo, scadenza 2026-12-20 | agente | Aggiornare Expo tra il 4 e il 20 dicembre |
| 4 | ESLint nell'hub (vulnerabilità senza correzione nella catena) | agente | Alla correzione |
| 5 | Ruoli DB per processo, account e login, ticket reali, permessi per ruolo e sede | agente | M03 |
| 6 | Endpoint di sincronizzazione Android con deduplica per ID; chiave di firma vera dell'APK | agente + titolare (chiave) | M04+ / prima dell'uso con operatori |
| 7 | Provider reali (mappe, email, FCM), soglie e dimensionamenti definitivi (TBD-17, TBD-25) | titolare | Con la scelta dei provider |
| 8 | Hook di progetto non caricati nei thread (DEC-12) | titolare | Da rivalutare |
| 9 | Nessuna branch protection (DEC-08): regola "niente merge con CI rossa" applicata dallo script | titolare | Prima di M12 o con altri collaboratori |

L'elenco completo per pacchetto è nelle sezioni "Residui attesi" di [README.md](README.md).

## 5. Esito proposto

**G-M02: PASS con residui.** Nessun residuo blocca l'ingresso in M03 (sicurezza e multitenancy), che si basa su DB, pipeline e identità tecnica già disponibili. CA-ARC-004-01 è PASS sull'emulatore del titolare (2026-12-03), dopo la correzione del difetto che lui stesso ha trovato (PR #50); manca solo la prova su un telefono fisico (residuo 2).

Il passaggio di M02 **non** autorizza acquisti, servizi a pagamento, pubblicazioni, staging o modifiche sostanziali (HCM-15).

## 6. Firma del titolare

**G-M02 PASS con residui**, firmato dal titolare il 2026-12-03 alle 13:17 (Roma) con la scheda "Sì, firmo G-M02" nel thread di progetto di M02. M02 è chiusa; M03 (sicurezza e multitenancy) può partire, un pacchetto W alla volta. La firma non autorizza spese, staging o pubblicazioni.
