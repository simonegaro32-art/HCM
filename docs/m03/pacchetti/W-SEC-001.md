# W-SEC-001 — record di M03

Record del pacchetto, spostato senza modifiche da `docs/m03/README.md` il 2026-12-07. Indice di M03: [README.md](../README.md).

## W-SEC-001 — evidenze e residui (branch `claude/w-sec-001-permessi`)

Stato: implementazione IN_REVIEW; verifica NOT_RUN finché non girano la CI (`ci-ok`), `/security-review` e la revisione di `domain-architect` (DEC-26). REQ-SEC-001, CA-SEC-001-01, TV-SEC-001, issue #59. TBD-22 resta aperto (catalogo delle chiavi provvisorio): al massimo PASS parziale. Gli esiti locali non sostituiscono la CI.

### Cosa è stato fatto

| Voce | Dove |
|---|---|
| Minori della revisione di W-SEC-002: m1 identità prima della validazione (401 senza ticket; 404 uniforme e audit con `tenant_id` malformato), m2 testo del lock, m3 audit di ogni negazione (401 con attore non verificato, 409, 412, username duplicato) registrato fuori dalla transazione annullata, m4 bersaglio non gestibile = 404 con audit `bersaglio_non_gestibile` (cambio deliberato più restrittivo: prima 403), m5 `EventoAudit.tenant_ref` obbligatorio dall'identità, m6 test AST su tutto `src/hcm_backend/` | commit separati; `main.py`, `errori.py`, `account.py`, `audit.py`, `tests/test_tenant_ast.py`, `test_account_audit_negazioni.py` |
| Catalogo dei permessi (una chiave per ogni PER-004…066 tenant; PER-001…003 fuori tenant), valutazione `consentito(attore, chiave, sede)`, ambiti `ambito_consentito` | `backend/src/hcm_backend/permessi.py` |
| Migrazione 0008: `permission_exception`, `delegation` (RLS forzata, una policy FOR ALL con USING e WITH CHECK, FK composte, CHECK, trigger, REVOKE DELETE, downgrade provato) | `migrations/versions/0008_permessi.py` |
| Servizio e 3 rotte solo-D: `GET …/accounts/{id}/permissions`, `PUT …/permission-exceptions`, `PUT …/delegations` | `permessi_servizio.py`, `main.py` |
| Attore con eccezioni e deleghe riletti a ogni richiesta; `Hub.rivaluta_account`; ambiti `tenant`, `site:<uuid>`, `account:<uuid>` su WebSocket e `/api/v1/eventi` | `identita.py`, `realtime.py`, `main.py` |
| Contratto e tipi rigenerati | `backend/openapi.json`, `packages/api-types/schema.d.ts` |
| Revisione indipendente della PR #60 (2 importanti, 9 minori, nessun bloccante) | I1, I2, m-a…m-i come descritto nelle scelte; commit `W-SEC-001 (revisione)` |
| Prove | `test_permessi_catalogo.py` (confronto con la tabella reale di HCM-04), `test_permessi_db.py`, `test_permessi_api.py`; inventario RLS (`ATTESE` +2) |

### Scelte tecniche

- Decisioni del titolare: DEC-32 (nessuna eccezione `allow`: `permessi.ALLOW_AMMESSI` vuoto; l'`allow` è rifiutato con 403 e, se scritto a mano nel DB, non ha effetto) e DEC-33 (nessun cambio di ruolo sullo stesso account: `permessi.CAMBIO_RUOLO_AMMESSO = False`; il trigger di 0007 resta).
- Valutazione: vero se e solo se l'attore è attivo con revisione coincidente (`carica_attore`), la sede è fra i suoi ambiti attivi, il ruolo ha la chiave di base (S, C, P; A* solo per D) o è un A con delega attiva del tipo giusto su quella sede, e nessun `deny` attivo sulla chiave per quella sede o per tutte. Default nega. C e P restano al codice di dominio.
- Non delegabili: PER 4, 8, 13, 15, 16, 17, 19, 57–60 e le operazioni vietate (050, 064–066): 403 `non_delegabile` con qualunque effetto. La delega configurazione copre solo PER 52–56, GDPR solo 61–63 (invariante testato).
- `deny` solo su chiavi che il ruolo del bersaglio ha di base, esclusi recupero, sessioni e credenziali proprie (422 `deny_non_ammesso`, nome del campo fisso). Un A con `deny` su `account.ordinari.gestire` riceve 403 su tutte le rotte account (per sede: le sedi con deny escono dall'ambito di gestione); la tabella di verità di W-SEC-002 è invariata.
- Regole di concessione: solo D (A e O: 403 `ruolo_non_consentito` prima di leggere il bersaglio); mai su se stessi (`auto_escalation`); eccezioni solo su A e O, deleghe solo su A, D bersaglio 403 `bersaglio_non_ammesso`; sedi negli ambiti di bersaglio e D (`ambito_insufficiente`); bersaglio multisede coperto in parte: 403 (nessun potere cross-scope, come W-SEC-002); nessuna sede in comune: 404; disattivato 409, sospeso ammesso; `If-Match` sulla `version` dell'account (428/412) con lock `FOR NO KEY UPDATE`. I PUT sostituiscono l'insieme attivo (diff, idempotenti), max 100 voci, duplicati e chiavi ignote 422 senza valori.
- Revoca effettiva: una riduzione (deny aggiunto, delega revocata, sede tolta) incrementa `auth_revision` e `version` nella stessa transazione: vecchi ticket 401 su REST, `/eventi` e nuove connessioni WebSocket; una concessione incrementa solo `version`. Dopo il commit le connessioni locali dell'account il cui ticket ha una revisione precedente si chiudono (`session_revoked`, come `revoca_account`): il vecchio ticket non vale più nemmeno per la connessione aperta (I2). `Hub.rivaluta_account` resta per le riduzioni senza avanzamento di revisione (toglie gli ambiti non più consentiti con `scope_changed`). Anche la PATCH che cambia le sedi rivaluta il WebSocket (chiude il residuo di W-SEC-002). Una sottoscrizione verifica l'ambito due volte, la seconda sotto il lock della connessione subito prima di aggiungerlo: la rivalutazione prende lo stesso lock dopo il commit, quindi non resta alcuna finestra fra controllo e aggiunta.
- Ambiti: `tenant` solo il D che copre tutte le sedi dell'azienda (m-d; `Attore.sedi_azienda`, fail closed se non caricate); `site:` D e A con quella sede attiva; `account:` solo il proprio; il resto negato; forma canonica dell'UUID. L'autenticatore resta in AND (per le sessioni con account vale anche `permessi.ambito_consentito` sull'attore riletto dal DB).
- Sede tolta (PATCH): nella stessa transazione si revocano le deleghe e gli `allow` su quella sede; riassegnarla non li fa rivivere. **Deviazione dal piano (più restrittiva):** i `deny` NON si revocano alla rimozione della sede, altrimenti un A pari grado potrebbe cancellare un limite imposto dalla Direzione togliendo e riassegnando la sede; il D li toglie con la sostituzione dell'insieme.
- Audit per voce: `permessi.eccezione.concessa|revocata`, `permessi.delega.concessa|revocata`, `permessi.lettura`, con `object_code` (tipo di delega, oppure `<chiave>:<allow|deny>` per le eccezioni: l'effetto non è un motivo, `reason_code` resta vuoto, m-e); negazioni con `reason_code` fisso (`sessione_non_valida` con `attore_verificato=False`, `ruolo_non_consentito`, `auto_escalation`, `bersaglio_non_ammesso`, `non_delegabile`, `eccezione_non_ammessa`, `deny_non_ammesso`, `ambito_insufficiente`, `permesso_negato`, `bersaglio_disattivato`). Sempre `tenant_ref` dall'identità.
- Trigger di 0008: all'INSERT il bersaglio è un A (per le eccezioni anche un O, mai un D), non disattivato, con la sede fra i suoi ambiti attivi, e chi concede è un D attivo, nessun inizio futuro; all'UPDATE è ammessa solo la revoca, con `revoked_by` un D attivo oppure un A attivo (solo per una riduzione: delega o `allow`, mai un `deny`; mai un O) e `revoked_at` non futuro (m-b; `_revoca_per_sede` usa `now()` del database). Il rifiuto 23514 del trigger non è un 500: concedente non più D attivo = 401, altra invariante = 409 `stato_cambiato` (m-g). Nessuna funzione SECURITY DEFINER.
- Deny su sede fuori mandato (I1): il PUT tocca solo le righe senza sede o con sede negli ambiti del D che lo esegue; un D con mandato su S1 che invia `[]` non revoca né vede un deny su S2 (sede tolta al bersaglio), che resta attivo anche se S2 viene riassegnata. Il D che vede quel deny nel GET può rinviarlo tale e quale (200, nessun cambio); una voce NUOVA resta limitata alle sedi del bersaglio (403 `ambito_insufficiente`).
- Revisione 2 (6 minori, OK al merge): (1) il trigger ammette a un A la revoca di una delega o di un `allow` solo se il bersaglio non ha più un ambito attivo su quella sede (la PATCH revoca prima l'ambito, poi i permessi); (2) il rifiuto per «concedente o revocante non più attivo» porta `HINT = 'concedente_non_attivo'` e il backend lo mappa a 401 senza leggere il testo del messaggio (`account.esegui_protetto`), ogni altra invariante 409 `stato_cambiato`; (3) `_revoca_per_sede` usa la stessa mappatura: durante la PATCH mai 500; (4) gli eventi `permessi.eccezione.revocata` della PATCH hanno `object_code` `<chiave>:allow`, come il PUT; (5) `Hub.rivaluta_account` prende `c.lock` anche nel ramo che chiude per revisione superata; (6) CHECK `revoked_at >= effective_from` (eccezioni) e `>= granted_at` (deleghe). Test DB diretti e API per ognuno (tranne il lock del punto 5, senza test dedicato).
- Un A che toglie una sede può revocare con la PATCH le deleghe Direzione su quella sede e gli `allow` (m-f): è solo una riduzione, voluta; non può mai togliere un `deny` né concedere.
- `permessi.eccezioni.gestire` si verifica anche con corpo vuoto e le deleghe in revoca richiedono la chiave della loro delega (m-a).
- Tenant del percorso diverso con ticket valido: 404 uniforme e audit `tenant_diverso` anche con JSON malformato (m-c); resta 422 solo con il proprio tenant e un ticket di revisione precedente o sospeso (nessun accesso al database nel gestore).
- Modulo `permessi_servizio.py` aggiunto accanto a `permessi.py` (il servizio importa `account`, che a sua volta usa il catalogo: un solo file avrebbe creato un ciclo di import).

### Cambi agli attesi dei test esistenti (nessun indebolimento)

| Test | Cambio | Motivo |
|---|---|---|
| `test_a_non_gestisce_i_direzione` | 403 → 404 uniforme (+ audit `bersaglio_non_gestibile`, controllo positivo D e creazione di un D da A ancora 403) | m4, cambio deliberato più restrittivo |
| `test_i5_audit_negato_…` | motivo atteso `bersaglio_non_gestibile` (e 404) al posto di `ruolo_non_consentito` per A su D | m4 |
| `test_audit_successi_e_negazioni_senza_dati_personali` | insieme dei campi + `tenant_ref`, `attore_verificato`, `object_code` (e asserzione su `tenant_ref`) | m3, m5, W-SEC-001 |
| `test_sospensione_ha_effetto_subito_sessione_e_websocket` | ambito di un O: `account:<sé>` al posto di `tenant` | `tenant` è riservato a D (piano); stesso significato (sospensione immediata) |
| `AutenticatoreProva.consentito` (tests) | accetta anche `site:` e `account:` | l'autorizzazione degli ambiti è ora in `permessi` |
| `test_revoca_della_sede_riduce_il_websocket…` (rinominato `…chiude_il_websocket…`) | dopo la PATCH l'evento atteso è `session_revoked` e non `scope_changed` | I2: la revisione avanza, la connessione con il vecchio ticket si chiude |
| `test_ambiti_ws_ed_eventi_…` | `tenant` per un D con una sola sede di due: 403 (prima 200); D con tutte le sedi: 200 (test nuovo) | m-d |
| `test_sostituzione_e_un_diff_…` | `object_code` `<chiave>:deny` al posto di `reason_code` `deny` | m-e |
| `test_integrity`, `test_migrazione_0007` | ultima migrazione 0008; 0007 risale a `0007` invece di `head` | nuova migrazione |
| `test_isolamento_inventario` | `ATTESE` +2 tabelle | solo aggiunta |

### Prove eseguite in locale (PostgreSQL 16 e RabbitMQ locali)

| Comando | Esito |
|---|---|
| `ruff check .`, `ruff format --check .`, `mypy` (da `backend/`) | PASS |
| `python -m pytest -q` con `HCM_PG_ADMIN_DSN`, `HCM_BROKER_URL`, `HCM_DB_REQUIRED=1`, `HCM_BROKER_REQUIRED=1` | PASS, 480 test |
| `python -m hcm_backend.openapi --write` poi `--check` | PASS |
| Node 22.23.5, `npm ci --ignore-scripts`, `genera-tipi`, `verifica-tipi`, `npm test` | PASS (5 test) |
| `python -m pytest -q tests/rls` (`HCM_RLS_REQUIRED=1`) | PASS, 17 test |
| `tests/harness`, `scripts/check_baseline.sh`, gitleaks | PASS (118 test; baseline OK; nessuna fuga) |
| Mutazioni locali: deny ignorato in `consentito`; controllo `non_delegabile` tolto | i test diventano rossi (5 e 30 fallimenti), poi ripristinati |

### Residui (non PASS)

| Residuo | Owner |
|---|---|
| Catalogo delle chiavi e composizione dei permessi ordinari D (TBD-22); TV-SEC-001 al massimo PASS parziale | titolare / HCM-07/08 |
| Matrice sulla UI | M04 / W-HUB-016 |
| Statistiche, GDPR e configurazione delegate reali (oggi solo la valutazione `consentito`, nessuna rotta) | M10, W-SEC-011, M04 |
| L13 col titolare | titolare |
| Revoca dei WebSocket fra repliche (oggi solo la replica che serve la richiesta, più l'aumento di revisione) | W-SEC-004 |
| Job ed esportazioni dell'utente (non esistono ancora) | M04, M10 |
| ~~`deny` per sede rimasto attivo dopo la rimozione della sede (deviazione sopra): conferma~~ **CHIUSO da DEC-34** (2026-12-03): i `deny` restano e tornano in vigore con la sede riassegnata; li toglie solo una Direzione con mandato su quella sede | chiuso |
| Ticket di revisione precedente o account sospeso, tenant del percorso uguale e JSON malformato: 422 invece di 401 (nessun dato esce) | W-SEC-004 |
| Nessuna rilettura del database a ogni consegna di evento fra repliche (la docstring ora lo dice): le altre repliche rivalutano a ogni richiesta REST, collegamento e sottoscrizione | W-SEC-004 |
| Audit ancora su log (non protetto né append-only) | W-SEC-009 |
