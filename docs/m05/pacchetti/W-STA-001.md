# W-STA-001 — record di M05

## W-STA-001 — piano

Data 2026-12-12, commit di partenza `f926a5a`, baseline 1.1 integrità OK. Esito `hcm-plan`: **READY** sulle opzioni consigliate D0-D6 (DoR §4.1, scheda inviata al titolare; se cambia una scelta si corregge prima del merge).

```yaml
stato: READY
work_key: W-STA-001
requisiti: [REQ-STA-001]
accettazione: [CA-STA-001-01]
riferimenti: [HCM-02:201-206, HCM-03:55 BR-RES-001, HCM-07:118-134 DAT-010, HCM-07:81, HCM-08:110-118 API-008, HCM-09:160-164 UI-RES-01/02, HCM-14:558 GX-STA-001, HCM-13:354]
perimetro_scrittura: [backend/src/hcm_backend/ (migrazione 0031, operatori.py, idoneita, main.py, cataloghi.py dipendenze, account.py collegamento), backend/tests/, packages/ (OpenAPI), frontend/ (UI-RES-01/02 e focus GP, PR separata), docs/m05/]
prove_previste: [TV-STA-001, GX-STA-001, L02-L03 idoneità, L04 migrazione e inventario isolamento, INT-16 due aziende due sedi, L05 OpenAPI --check, L07 hub, L12 nomi assenti da log/audit/outbox/errori]
tbd_bloccanti: []
rischi: [dati personali degli operatori, collegamento account tra aziende, enumerazione codici, qualifica disattivata ancora assegnabile, ambito per sede (W-STA-002)]
```

Piano: DoR §5 (`docs/m05/01_DoR_M05.md`). Due PR, una alla volta: (1) server, migrazione, idoneità e test, con `backend-data` e revisione DEC-26 di `domain-architect`; (2) hub UI-RES-01/02 e correzione della trappola del focus nel riquadro credenziali del GP, con `frontend-mobile` e `hcm-design`.

## W-STA-001 — evidenze e residui

Parte SERVER (PR 1 di 2), branch `claude/w-sta-001-operatori`, sulle scelte provvisorie D1, D2, D5, D6 della DoR (se il titolare ne cambia una, si corregge prima del merge). Implementazione: IMPLEMENTED lato server; la parte hub (UI-RES-01/02 e focus del riquadro GP) e **IMPLEMENTED** nel branch `claude/w-sta-001-hub` (PR 2, sezione «Parte HUB» sotto), non ancora in PR. Revisione indipendente DEC-26 di `domain-architect`: **OK con correzioni, applicate** (vedi «Correzioni della revisione DEC-26»); nuova verifica CI `ci-ok`: NOT_RUN.

### Cosa c'e

- Migrazione `0031_operatori`: `operator`, `operator_qualification`, `operator_event` (sola aggiunta), `account.operator_id`; RLS ENABLE + FORCE con policy unica USING e WITH CHECK; FK composte; privilegi a colonne (REVOKE ALL poi GRANT; niente DELETE); downgrade fail closed con righe (provato).
- `operatori.py` e rotte `GET/POST S/operators`, `GET/PATCH S/operators/{id}` (If-Match), `PUT S/operators/{id}/qualifications`, `POST S/operators/{id}/account` (If-Match); permesso PER-029 sulla sede del percorso; 404 uniforme fuori ambito; 409 uniforme sul codice duplicato (senza maiuscole); omonimi segnalati (solo UUID della stessa sede) e mai uniti; codice e sede principale immutabili.
- Account (D1): collegamento di un account Operatore esistente della stessa azienda **con ambito esattamente la sede dell'operatore** (altrimenti 422 `account_non_collegabile`, nessun effetto), o creazione nella stessa transazione con `ServizioAccount.crea_in` (stesse regole e stesso audit, password temporanea DEC-53 mostrata una volta); operatore senza account ammesso. Creare o collegare un account richiede **PER-029 e `account.ordinari.gestire`** sulla sede (deny compresi; 403 senza effetti). Alla creazione o dopo, con `POST S/operators/{id}/account` (If-Match = versione dell'operatore): ammessa solo se l'operatore non ha un account non disattivato (409 `operatore_con_account`); dopo la disattivazione dell'account si puo collegare o creare un nuovo account (nessun cambio di schema: il trigger consente NULL->valore una sola volta per account, l'indice unico parziale esclude i disattivati); evento `account_collegato` e audit `operatori.account_collega`. Concorrenza: riga dell'operatore bloccata, indice unico (23505) e trigger (23514) mappati a 409.
- `idoneita.py` (funzioni pure): qualifiche attive a una data (estremo finale escluso), idoneita al ruolo e alla prestazione, copertura dei posti per accoppiamento massimo (GX-STA-001). `GET S/operators?service_id=&on=` ne applica la regola **in SQL** (filtro sulle associazioni attive alla data delle qualifiche richieste, pagina di `limit`+1 righe: costo indipendente dagli scartati) alla revisione corrente di una prestazione **attiva**; una prestazione disattivata e come inesistente (404 `prestazione_non_disponibile`, scelta provvisoria).
- Cataloghi: `used_by_operators` (solo il numero degli operatori con associazione aperta) nelle voci delle qualifiche; nuova assegnazione di una qualifica disattivata rifiutata in API (422 `qualifica_non_disponibile`) e dal trigger del database (23514).
- Contratto `backend/openapi.json` e `packages/api-types/schema.d.ts` rigenerati con gli script del repo (`--write`, `npm run genera-tipi`).

### Prove (ambiente locale: PostgreSQL 16.15 usa e getta su porta 5455, ruoli non superutente e senza BYPASSRLS, dipendenze dal lockfile con Python 3.12)

| Prova | Esito |
|---|---|
| `ruff check backend`, `ruff format --check backend` | PASS |
| `mypy` (202 file) | PASS |
| `python -m hcm_backend.openapi --check openapi.json` | PASS |
| `npm run genera-tipi` (tipi allineati al contratto) | PASS (schema.d.ts rigenerato nel commit) |
| `tests/test_idoneita.py` (L02-L03: confini delle date, CA-STA-001-01, GX-STA-001, ordine indifferente, 300 istanze casuali contro ricerca esaustiva) | PASS |
| `tests/test_migrazione_0031.py` (L04: RLS FORCE, privilegi, cross-tenant col ruolo applicativo, FK composte, vincoli, eventi di sola aggiunta, `account.operator_id`, downgrade rifiutato con righe e pulito senza, nuovo upgrade) | PASS |
| `tests/test_operatori_api.py` (TV-STA-001, INT-16 con due aziende e due sedi: D, A, A con deny, O negato; If-Match, 404/409 uniformi, omonimi, account nella stessa transazione, rollback, L12 nomi assenti da log, audit, eventi, outbox, job ed errori) | PASS (16 prove, dopo le correzioni DEC-26) |
| `tests/test_isolamento_inventario.py` (aggiunte le tre tabelle), `tests/test_sede_architettura.py` (aggiunte le nuove rotte `S` all'elenco esatto), `tests/test_tenant_ast.py` | PASS |
| Suite completa del backend dopo le correzioni DEC-26 | PASS (1723 passed, 20 skipped senza broker) |
| Prove con broker RabbitMQ (`HCM_BROKER_URL`) | NOT_RUN (20 SKIPPED: nessun broker locale; fa fede la CI) |
| `scripts/check_baseline.sh`, `tests/harness` | PASS |
| Revisione DEC-26 di `domain-architect`, CI (`ci-ok`) | NOT_RUN |

Cambi ai test esistenti (nessuno indebolito): versione di testa 0030 -> 0031 negli asserti di molte prove di migrazione; elenco `ATTESE` dell'inventario di isolamento e elenco esatto delle rotte `S`.

### Correzioni della revisione DEC-26 (applicate)

1. Collegamento di un account solo con ambito esattamente `{sede}` dell'operatore (422 `account_non_collegabile`, nessun effetto); prova con D su s1+s2 che collega un Operatore di s2 o di s1+s2.
2. Nuova azione `POST S/operators/{id}/account` (If-Match, PER-029 + `account.ordinari.gestire`; 409 se l'operatore ha un account non disattivato; collega o crea; evento e audit `account_collegato`); OpenAPI e tipi rigenerati; elenco esatto delle rotte `S` aggiornato.
3. Motivo di non attivo: elenco chiuso provvisorio (Literal in API, CHECK IN in 0031, anche su `operator_event`), nessun testo libero.
4. 23514 distinti per `constraint_name`: `operator_qualification_intervallo` -> 409 `stato_cambiato`; trigger (qualifica non attiva) -> 422.
5. Prova della 0031: `has_column_privilege` su `account.operator_id` (runtime INSERT/UPDATE; nessun privilegio per manutenzione, retention e piattaforma) e il ruolo applicativo non cambia ne toglie un collegamento gia impostato.
6. Negativi: Amministrativo con deny su `account.ordinari.gestire` che collega un account esistente -> 403 e nessun operatore; 23505 e 23514 di collegamenti concorrenti simulati in modo deterministico -> 409.
7. Tolto l'asserto debole `in (412, 422)` (ora 412).
8. Elenco con `service_id`: filtro in SQL, nessun ciclo a lotti senza tetto.
9. Documentati `used_by_operators` e prestazioni disattivate (residui).
10. Questo record allineato (PER-029 + `account.ordinari.gestire`, `display_name`, elenco motivi provvisorio).

### Scelte da far rivedere

1. `operator_event` ha colonne tipizzate (stato, motivo, guida, account collegato, qualifiche aggiunte e tolte): niente testo libero; il motivo di non attivita e un **elenco CHIUSO PROVVISORIO** (API e CHECK IN nella migrazione 0031, nessun testo libero): `cessazione_rapporto`, `sospensione_temporanea`, `errore_inserimento`, `altro`. Da confermare dal titolare (stile API-TBD-01); cambiarlo dopo il merge richiede una migrazione.
2. Le qualifiche valgono per **date** `[valid_from, valid_to)` nel fuso della sede (non per istante); `PUT` sostituisce l'insieme e chiude le tolte con la data di oggi.
3. Il collegamento di un account a un operatore non si cambia (trigger, NULL->valore una sola volta per account); un operatore senza account non disattivato ne puo ricevere uno nuovo con `POST S/operators/{id}/account`. Sganciare un account (NULL) resta impossibile: si disattiva l'account.
4. Gli omonimi sono segnalati solo se nella **stessa sede** (gli omonimi di un'altra sede non si rivelano: isolamento per sede).
5. `GET S/operators?service_id=` filtra gli operatori attivi che coprono almeno un ruolo della revisione corrente; la copertura completa dei posti e la sola funzione pura (uso reale in M06).
6. Per creare **o collegare** un account (alla creazione o con `POST .../account`) servono PER-029 **e** `account.ordinari.gestire` sulla sede; senza il secondo, solo l'operatore senza account.
7. `display_name` dell'account creato di default **duplica nome e cognome** dell'operatore (modificabile con `new_account.display_name`).

### Residui

- Hub UI-RES-01/02 e correzione della trappola del focus del riquadro credenziali del GP: fatti nel branch `claude/w-sta-001-hub` (vedi «Parte HUB»); restano da fare la PR, la revisione e la CI.
- Ambito dell'operatore per sede e trasferimenti (W-STA-002): fino ad allora un operatore e visibile solo dalla sede principale.
- Sospensione o disattivazione dell'account non tocca l'operatore e viceversa; impatti su visite e piano (HCM-08 «cambi che impattano piano evidenziati»): M06.
- Prestazioni e visite reali: la proposta con visite vere resta residuo M06 (DoR §1.2 punto 10).
- W-STA-002: `account.modifica` puo cambiare l'ambito di sedi di un account GIA collegato (oggi il collegamento richiede ambito = `{sede}`, ma l'ambito non e bloccato dopo): da vietare o rivalutare con l'ambito dell'operatore.
- `used_by_operators` (cataloghi) conta gli operatori con associazione aperta su **tutta l'azienda**, anche di sedi fuori dall'ambito dell'attore: e solo un numero, mai nomi.
- I requisiti della prestazione non controllano se la prestazione e attiva: il filtro di idoneita la tratta come inesistente se disattivata (comportamento piu sicuro, provvisorio).
- `display_name` di default dell'account creato = nome e cognome dell'operatore: dato personale duplicato, da trattare con l'anonimizzazione (TBD-11/12).
- Anonimizzazione/cancellazione dell'account (`cancellazione_account.py`) non considera ancora `operator_id`; i nomi dell'operatore non rientrano nelle esportazioni privacy: da trattare con le regole di conservazione (TBD-11/12).
- Il passo `operatori` dell'onboarding resta «in arrivo» (ondata 6, D19).

## W-STA-001 — Parte HUB (PR 2 di 2)

Branch `claude/w-sta-001-hub`, dal commit `024db4e` (server, PR #116). Implementazione: IMPLEMENTED (hub e correzione G-M04); revisione indipendente e CI (`ci-ok`): NOT_RUN. Perimetro: solo `frontend/`; nessun cambio a backend, contratto, CI, baseline o test negativi.

### Cosa c'e

- Voce «Operatori» nel menu dell'hub (UI hint per Direzione e Amministrativo con sede attiva): `frontend/src/pagine/Operatori.tsx` e `frontend/src/operatori/` (`api.ts`, `testi.ts`, `contesto.ts`, `Elenco.tsx`, `Dettaglio.tsx`, `Nuovo.tsx`). Tipi solo da `packages/api-types/schema.d.ts`.
- UI-RES-01 elenco della sede: filtri sempre visibili di stato, qualifica (solo attive) e idoneita a una prestazione con giorno (vuoto = oggi); colonne codice, cognome e nome, stato con motivo, guida, qualifiche, account; «aggiornato alle» nel fuso della sede; paginazione con cursore; stato vuoto che dice cosa fare. Nessun ordinamento, ranking o indicatore di prestazione.
- UI-RES-02 dettaglio: codice immutabile (solo lettura), nome, cognome, guida, stato con motivo dall'**elenco chiuso provvisorio** e passo di conferma; qualifiche multiple (insieme completo con `PUT`, le disattivate gia assegnate restano visibili e si possono togliere, quelle disattivate non assegnate non si offrono); account collegato (nome utente e stato, best effort) oppure collegamento di un account Operatore libero con ambito esattamente la sede, oppure creazione con password temporanea mostrata una sola volta (`RiquadroPassword`); cronologia (azione, esito, conteggi) senza nomi di terzi.
- Creazione: dati, qualifiche, account facoltativo. Il contratto non accetta le qualifiche nella creazione: `POST` e poi `PUT` con la versione restituita; se il `PUT` fallisce l'operatore esiste e la UI lo dice. Omonimi (solo stessa sede) segnalati e mai uniti.
- Errori: 401 esce; 404 `sede_non_disponibile` e 409 `contesto_sede_diverso` tornano alla scelta della sede; 403 sull'elenco chiude la pagina e nasconde la voce di menu per quella sede, 403 su una scrittura (es. manca `account.ordinari.gestire`) resta un messaggio; 404 uniforme, 409 (`codice_operatore_esistente`, `operatore_con_account`, `account_gia_collegato`, `stato_cambiato`), 412 e 428 (ricarica i dati), 422 per campo o `qualifica_non_disponibile`, `account_non_collegabile`; rete e 503 con messaggio chiaro. Nessun «fatto» prima della risposta del server; pulsanti disabilitati durante l'invio.
- G-M04: `RiquadroCredenziali` e ora un dialogo modale: focus sul titolo, Tab e Maiusc+Tab restano nel riquadro, il resto della pagina e `inert`, il focus che esce rientra, `aria-modal`, Esc equivale a «Chiudi e dimentica la password»; alla chiusura (Esc o pulsante) il focus torna al pulsante d'origine, o a un pulsante alternativo se l'origine non c'e piu (`gp-crea-azienda`, `gp-rigenera-<id>`).

### Prove

| Prova | Esito |
|---|---|
| `npx tsc --noEmit -p frontend` (`npm run verifica-tipi`) | PASS |
| Lint dell'hub | NOT_APPLICABLE (nessun linter configurato in `frontend/`; il controllo statico e `tsc` strict) |
| `npm test` (Vitest, progetto unit: 218 prove, di cui 21 nuove in `operatori.test.tsx` e 3 nuove in `piattaforma.test.tsx`) | PASS |
| `npm run build` | PASS |
| Playwright (DEC-65), 10 scenari su Chromium (Google Chrome locale via `HCM_CHROMIUM`), incluso «operatori: la Direzione crea un operatore con due qualifiche» su API simulata | PASS |
| `npm run test:integrazione` (contro l'API vera) | NOT_RUN (serve `HCM_API_URL`; nessun server avviato) |
| Prova contro il server reale della PR #116 | NOT_RUN (l'hub e provato su API simulata costruita dal contratto) |
| Contrasto AA, focus visibile con tastiera su browser reale, lettore di schermo, UX-TBD-12 | NOT_RUN (nessun audit; si usano solo token e classi esistenti, nessun colore nuovo) |

### Scelte da far rivedere (hub)

1. Voce di menu: la visibilita per Direzione e Amministrativo e solo un suggerimento; la prova vera e il 403 dell'elenco, che nasconde la voce per la sede. Non si legge il permesso dall'API dei permessi (riservata alla Direzione) per non dedurre permessi che il server non concede. Un Amministrativo con deny vede quindi la voce finche non apre la pagina una volta (e il server registra quella negazione).
2. Il motivo di non attivita usa l'elenco chiuso provvisorio del server (stile API-TBD-01): a titolare confermare testi ed elenco.
3. Cronologia: mostra solo azione ed esito, non l'autore (il contratto da' solo l'identificativo dell'account).
4. L'elenco account candidati al collegamento si filtra nel client (ruolo Operatore, non disattivato, ambito esattamente la sede); il server resta autoritativo (422 `account_non_collegabile`). Richiede il permesso sugli account: senza, resta la sola creazione.
5. Esc chiude il riquadro delle credenziali GP e cancella la password: coerente con la richiesta, ma e un modo rapido di perdere una password mai scaricata; l'avviso del riquadro lo dice.

### Residui (hub)

- Sede principale/effettiva, trasferimenti, turni, dotazioni e indisponibilita di UI-RES-02: fuori da W-STA-001 (W-STA-002 e M06).
- Audit di accessibilita (UX-TBD-12).
- Selettore degli account candidati: legge fino a 20 pagine da 100 account e filtra nel client; un filtro lato server per ruolo e sede sarebbe meglio (contratto attuale senza filtro).

### Revisione del codice della parte hub (PR #117, `code-reviewer`, 2026-12-12)

Esito: nessun bloccante; quattro rilievi, corretti.
1. «Mostra altri operatori» poteva aggiungere righe di un filtro superato: contatore di generazione in `Elenco.tsx`, le risposte vecchie si scartano.
2. Un ricaricamento fallito del dettaglio dopo la creazione dell'account smontava il riquadro della password temporanea: ora il dettaglio gia mostrato resta, con un avviso; prova nuova in `operatori.test.tsx`.
3. Candidati al collegamento solo dalla prima pagina di account: ora si seguono le pagine (tetto 20 x 100).
4. Prova 412/409: verifica anche il ricaricamento dei dati.
Esiti dopo le correzioni: `tsc --noEmit` PASS, `npm test` PASS (15 file, 219 prove). Osservazione: in 1 avvio a freddo su 4 la prova «qualifica non piu disponibile (422)» e fallita anche senza le correzioni (tempi del primo avvio); ripetuta, PASS: da tenere d'occhio.
