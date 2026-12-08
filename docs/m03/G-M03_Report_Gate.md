# M03 — Report di gate G-M03

Data 2026-12-08 (Roma). Milestone M03 "Sicurezza e multitenancy". Baseline 1.1 integra. Riferimenti: HCM-15 §M03 (r.121-133), indice di milestone [README.md](README.md), record per pacchetto in [pacchetti/](pacchetti/), DoR in [01_DoR_M03.md](01_DoR_M03.md). Decisioni del titolare in M03: DEC-27…54 (`docs/DECISIONI.md`).

**Firmato dal titolare il 2026-12-08: PASS con residui.**

## 1. Pacchetti W (22 di 22)

Tutte le PR sono state unite con `ci-ok` verde tramite `scripts/hcm_merge_pr.py`; i pacchetti che toccano RLS, permessi, accesso, migrazioni o dati personali hanno avuto la revisione indipendente di `domain-architect` (DEC-26). Evidenze, prove e residui per pacchetto: `pacchetti/W-xxx.md`.

| W | Contenuto | PR | Implementazione | Verifica |
|---|---|---|---|---|
| W-ARC-005 | Isolamento multi-tenant (RLS FORCE, FK composte, tenant solo nel percorso, DEC-31) | #54 | IMPLEMENTED | PASS nel perimetro M03 |
| W-SEC-002 | Account, password temporanea (DEC-53), sempre una Direzione attiva | #58 | IMPLEMENTED | PASS parziale: visite impattate dalla sospensione in M06 |
| W-SEC-001 | RBAC, deny individuali (DEC-32), deleghe | #60 | IMPLEMENTED | PASS parziale: rotte che consumano le deleghe in M04/M10 |
| W-LIF-007 | Ruoli e autorizzazioni (prove di accettazione) | #61 | IMPLEMENTED | PASS |
| W-SEC-003 | Accesso: codice azienda + username + password (DEC-35), TOTP, limiti di tentativi | #63 | IMPLEMENTED | PASS |
| W-SEC-004 | Sessioni persistenti (DEC-36) | #65 | IMPLEMENTED | PASS |
| W-SEC-006 | Sessioni simultanee e di altri account | #67 | IMPLEMENTED | PASS parziale: evento offline da due dispositivi sul dato reale in M06 |
| W-SEC-009 | Registro di sicurezza e alert | #68 | IMPLEMENTED | PASS |
| W-SEC-005 | Recupero accesso con codice azienda + email (DEC-38, DEC-52) | #73, #94 | IMPLEMENTED | PASS con posta finta (DEC-27) |
| W-LIF-008 | Storici separati | #74 | IMPLEMENTED | PASS parziale: cambio visita reale in M06 |
| W-HIS-001 | Immutabilità operativa e rettifica tracciata | #75 | IMPLEMENTED | PASS parziale: visite reali M06, messaggi M09 |
| W-HUB-016 | Una sede operativa alla volta, hub di accesso (DEC-40) | #76, #77 | IMPLEMENTED | PASS server e Vitest; L07 su browser NOT_RUN (DEC-16) |
| W-APP-011 | Accesso persistente Android, biometria facoltativa (DEC-45) | #78 | IMPLEMENTED | PASS su emulatore CI con server di prova |
| W-OFF-003 | Scadenza e revoca distinte (handshake, titolo offline) | #79, #80 | IMPLEMENTED | PASS |
| W-OFF-001 | Validità offline 24 h (DEC-28), tetto di chiusura 2 h (DEC-41) | #81 | IMPLEMENTED | PASS |
| W-OFF-002 | Revoca alla riconnessione (DEC-42) | #82 | IMPLEMENTED | PASS |
| W-SEC-007 | Protezione locale e cancellazione remota (DEC-43, 44, 46, 47) | #83-#86 | IMPLEMENTED | PASS su emulatore; telefono fisico NOT_RUN (TBD-23) |
| W-SEC-012 | Risposta agli incidenti (export anomalo, intervento sul dispositivo) | #87 | IMPLEMENTED | PASS |
| W-SEC-008 | Conservazione, ruolo `hcm_retention` (DEC-48) | #88 | IMPLEMENTED | PASS; validazione legale delle regole (TBD-13) al titolare |
| W-HIS-003 | Conservazione lecita, blocco legale (DEC-49) | #89 | IMPLEMENTED | PASS |
| W-HIS-002 | Cancellazione lecita, anonimizzazione vera (DEC-50) | #92 | IMPLEMENTED | PASS |
| W-SEC-011 | Strumenti GDPR delegabili (DEC-51) | #93 | IMPLEMENTED | PASS nel perimetro (account; pazienti e operatori da M05) |

I valori provvisori di tutti i pacchetti sono stati confermati dal titolare il 2026-12-08 (DEC-54), con due modifiche (DEC-52 recupero senza tetto di invii, DEC-53 password temporanea di 8 caratteri).

## 2. Criteri del gate (HCM-15 r.129)

| Criterio | Evidenza | Esito |
|---|---|---|
| Matrice permessi e negazioni dimostrate | Matrici ruolo × azione × sede in pytest con API vera (W-SEC-001, W-SEC-002, W-LIF-007, W-SEC-011); deny individuali e di sede (DEC-32, DEC-34); audit dei tentativi negati (W-SEC-009) | PASS |
| RLS anche su job, eventi, export | RLS FORCE con USING e WITH CHECK su ogni tabella di tenant, guardie AST sul contesto (W-ARC-005); job con contesto di tenant (`retention.applica`, `completa_anonimizzazioni`); outbox e frame WebSocket per tenant; export privacy sotto RLS e alert `export_anomalo` (W-SEC-011, W-SEC-012) | PASS |
| Revoca verificata | Revoca di sessione, di dispositivo e cancellazione remota con prove server e app; handshake prima di ogni invio offline (W-SEC-004, 006, 007, W-OFF-002, 003); emulatore CI con accesso vero e schermata blocco schermo | PASS (telefono fisico NOT_RUN) |
| Nessun accesso implicito del gestore | Nessun ruolo di piattaforma con accesso ai dati di tenant; ruoli DB applicativi e di manutenzione NOBYPASSRLS (la migrazione 0021 rifiuta un `hcm_retention` con attributi speciali); nessuna funzione SECURITY DEFINER (DEC-48); `hcm_retention` con privilegi elencati e provati | PASS |
| Privacy e retention progettate | Regole di conservazione versionate, blocco legale, anonimizzazione con marcatori di riconciliazione dopo ripristino, export e anteprima delle azioni privacy (W-SEC-008, W-HIS-002, W-HIS-003, W-SEC-011) | PASS di progetto; validazione legale (TBD-12, TBD-13) al titolare |
| Gate applicabile prima di esporre dati tenant | Nessun dato reale; ambiente solo locale e CI (DEC-27); gitleaks su ogni PR | PASS |

## 3. Strategia di prova (HCM-15 r.131)

| Livello | Evidenza | Esito |
|---|---|---|
| L01 statico | ruff, mypy, tsc, gitleaks, audit e registro dipendenze in ogni PR | PASS |
| L02-L03 unità e proprietà | pytest e Vitest sulle regole pure (`*-pura.ts`, `conservazione.decidi`, password) | PASS |
| L04 persistenza | PostgreSQL reale in CI (`rls-postgres`, `backend-checks`), migrazioni 0006-0024 con downgrade provato | PASS |
| L05 contratto | OpenAPI con controllo `--check`, errori uniformi, frame WebSocket | PASS |
| L06 integrazione | `compose-integration` con PostgreSQL e RabbitMQ reali | PASS |
| L08 Android | Vitest dell'app ed emulatore CI con server di prova (accesso, blocco schermo) | PASS su emulatore; telefono fisico NOT_RUN |
| L12 sicurezza | `/security-review` e revisione indipendente (DEC-26) sui diff sensibili; prove difetto rosse (PR #55, #69) | PASS nel perimetro; pentest indipendente in M11/M12 |
| Due aziende / due sedi | Prove di isolamento su ogni tabella e rotta nuova | PASS |
| Sessioni, wipe simulato | Server ed emulatore | PASS |
| Storico e cancellazione lecita | W-HIS-001, W-HIS-002, W-HIS-003 | PASS |
| L13 UAT per gli account | Sessione guidata col titolare non ancora fatta | NOT_RUN (residuo 1) |

## 4. Residui principali (nessuno bloccante per M04)

| # | Residuo | Owner | Quando |
|---|---|---|---|
| 1 | L13 UAT degli account con il titolare (creazione, sospensione, recupero, TOTP sull'hub) | titolare + agente | Con le prime schermate di M04 |
| 2 | Prove su browser reale dell'hub (Playwright non registrato, DEC-16) e accessibilità AA | agente (scelta dello strumento al titolare) | M04 |
| 3 | Telefono Android fisico: Keystore, biometria, blocco schermo reale (TBD-23) | titolare | Prima dell'uso con operatori |
| 4 | Provider email reale (oggi solo posta finta, DEC-27; TBD-25) | titolare | Prima di M11 |
| 5 | Validazione legale delle regole di conservazione e delle procedure privacy (TBD-12, TBD-13) | titolare | Prima di dati reali |
| 6 | Dati di dominio reali per storico, rettifica, revoca e offline (visite M06, messaggi M09, pazienti e operatori M05) | agente | M05, M06, M09 |
| 7 | Schermate dell'hub per account, permessi e dispositivi; provisioning della prima Direzione da piattaforma (REQ-CFG-001) | agente | M04 |
| 8 | Chiusura delle sottoscrizioni realtime al cambio di sede (`scope_changed`) | agente | M04/M06 |
| 9 | Eccezioni npm audit dell'app (cross-spawn) | agente | Aggiornare Expo entro il 2026-12-20 |
| 10 | Staging, KMS, branch protection (residui di G-M02) | titolare | Prima di M11/M12 |

## 5. Esito proposto

**G-M03: PASS con residui.** I sei criteri del gate sono dimostrati con prove riproducibili in CI. I residui riguardano strumenti o dati che arrivano nelle fasi successive (M04-M09), il telefono fisico e le scelte di fornitori e validazioni legali che spettano al titolare. Nessuno blocca M04 (configurazione aziendale).

Il passaggio di M03 **non** autorizza acquisti, servizi a pagamento, pubblicazioni, staging, dati reali o modifiche sostanziali (HCM-15).

## 6. Firma del titolare

**G-M03 PASS con residui**, firmato dal titolare il 2026-12-08 alle 09:07 (Roma) con la scheda "Sì, firmo G-M03" nel thread di progetto di M03. M03 è chiusa; M04 (configurazione aziendale) può partire, un'ondata per thread. La firma non autorizza spese, staging, dati reali o pubblicazioni.
