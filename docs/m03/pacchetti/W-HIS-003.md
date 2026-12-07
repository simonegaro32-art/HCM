# W-HIS-003 — record di M03

Record del pacchetto, spostato senza modifiche da `docs/m03/README.md` il 2026-12-07. Indice di M03: [README.md](../README.md).

## W-HIS-003 — evidenze e residui (branch `w-his-003`)
REQ-HIS-003, CA-HIS-003-01 («la scadenza avvia il trattamento previsto; il legal hold impedisce la cancellazione non consentita»), SEC-POL-016, DAT-017/018/019, DEC-49. Base: W-SEC-008 (0021, `conservazione.py`). Solo backend.

| Evidenza | Esito |
|---|---|
| Rotte (DEC-31, `/api/v1/tenants/{tenant_id}/retention/legal-holds`): `POST` (crea, 201), `GET` (elenco a chiave, filtri `state`, `category`), `POST .../{hold_id}/release` (rilascio). Modulo `blocco_legale.py`; ambito: categoria e UN riferimento opaco (UUID di aggregato o di account) come legge il job | pytest PASS |
| Permesso: chiave `conservazione.blocco_legale` (nessuna riga PER propria: precisa PER-064/066), solo D; in `NON_DELEGABILI`, fuori da `ALLOW_AMMESSI` e dalle deleghe, `deny_ammesso` falso. Il servizio controlla il ruolo come primo atto, prima di ogni lettura | pytest PASS |
| CA end to end via API con il job di `hcm_retention`: D impone il blocco → il job conserva l'evento scaduto (un evento scaduto senza blocco è cancellato); D lo toglie → il job cancella; un blocco rilasciato non blocca più e se ne può imporre uno nuovo; vale anche per l'audit di sicurezza | pytest PASS |
| Negativi: A senza e con delega GDPR e O → 403 su tutte le rotte (corpo valido), nessuna riga cambia, audit di negazione; con corpo malformato 422, nessun effetto; altra azienda → 404 uniforme su tutte le rotte; D parziale fuori sede → 403 (creazione) e 404 (rilascio), elenco filtrato; corpo con campi extra, motivo o categoria fuori elenco, UUID malformato → 422; secondo blocco attivo e secondo rilascio → 409 | pytest PASS |
| Audit nella stessa transazione: `conservazione.blocco_legale.crea` e `.rilascia` (negazioni con lo stesso codice o `.elenca`): bersaglio = id del blocco, `object_code` = `<categoria>:<motivo>`; mai il riferimento né dati personali. Nessun avviso nuovo | pytest PASS |
| Migrazione 0022 (nessuna tabella nuova; RLS FORCE e policy con USING e WITH CHECK di 0021 invariate): al runtime solo `INSERT (tenant_id, category, aggregate_ref, basis_ref, authorized_by)` e `UPDATE (lifted_at, lifted_by)`; indice unico parziale sugli attivi; trigger che rifiuta `lifted_at` nel futuro (oltre 5 s). Il runtime non può DELETE, TRUNCATE, cambiare categoria, riferimento o autore, né togliere una revoca; il database rifiuta imposizione e revoca di un non-D e la scrittura fra aziende; `hcm_retention` resta senza scritture. Downgrade: toglie privilegi e indice, nessun blocco perso (restano attivi) | pytest PASS (`test_migrazione_0022.py`) |
| Suite locale: pytest backend con DB 1249 PASS, 20 SKIPPED (broker assente = NOT_RUN); `tests/harness` 118 PASS; `tests/rls` PASS; ruff, ruff format, mypy PASS; `check_baseline.sh` OK | PASS locale |
| Contratto: `openapi.json` e `schema.d.ts` rigenerati, `npm run verifica-tipi` PASS; guardie DEC-31 e test OpenAPI senza eccezioni nuove | PASS |

Nei test esistenti sono cambiati solo i riferimenti alla testa della catena (`0021` → `0022`) e, in `test_migrazione_0021.py`, la prova «il runtime non scrive blocchi»: ora vale per `hcm_retention`, mentre per il runtime resta il DELETE negato (INSERT e UPDATE di colonna sono provati in `test_migrazione_0022.py`, per decisione di DEC-49 «le rotte arrivano con W-HIS-003»).

### Valori PROVVISORI da confermare dal titolare
| Voce | Valore |
|---|---|
| L1. Motivi | Elenco chiuso: `contenzioso`, `richiesta_autorita`, `indagine_interna`, `conservazione_contrattuale` (nessun testo libero); salvato in `basis_ref`. Il database non limita i valori ammessi dal runtime oltre la forma di `basis_ref` (la lista è nel codice) |
| L2. Regola sulle sedi | Categoria storico: le sedi di un oggetto sono quelle degli eventi di storico con quell'aggregato più le sedi attive dell'account omonimo. Categoria `audit_sicurezza`: le sedi delle righe di audit coperte dal riferimento (attore, bersaglio o soggetto), non le sedi correnti dell'account; una riga senza sede o fuori mandato lascia agire solo la D piena (conseguenza: le azioni dell'account stesso senza sede, ad esempio un accesso, rendono l'oggetto di competenza della sola D piena). D che copre tutte le sedi: ogni oggetto, anche senza sede; D con mandato parziale: solo oggetti con almeno una sede, tutte nel mandato (fuori mandato o sconosciuto: 403 in creazione, 404 in rilascio, assente dall'elenco) |
| L3. Rilascio | Append-only (`lifted_at`, `lifted_by`), nessun motivo di rilascio; il secondo rilascio è 409 `transizione_non_valida` (come la risoluzione di un avviso), senza nuovo audit di successo |
| L4. Unicità | Un solo blocco attivo per categoria e riferimento; il secondo è 409 |
| L5. Lettura | L'elenco riuscito è registrato in audit (`conservazione.blocco_legale.elenca`, consentito, `object_code` `elenco`, solo codici, nessun bersaglio, come W-SEC-012); le negazioni hanno lo stesso codice; solo la Direzione lo legge |
| L6. Conflitto d'interesse | Nessuna Direzione, piena o parziale, impone o toglie un blocco il cui riferimento è il proprio account (403 `conflitto_interessi`, audit di negazione); lo fa un'altra Direzione. Con una sola D nell'azienda un blocco sul suo account non è gestibile da API (solo dal proprietario) |

### Residui (non PASS)
- TBD-13 / TV-SEC-008 restano al massimo PARZIALI (stessi della W-SEC-008): nessuna regola reale; il blocco è uno strumento senza regole validate.
- **Ordine 403/422:** nessuna dipendenza di ruolo di rotta, perché la guardia DEC-31 (`test_tenant_percorso`, `CONTROLLI_DI_RUOLO`) ammette un elenco chiuso di nomi e non l'ho modificata: un A o un O con corpo o query malformati riceve 422 prima del 403 (nessun effetto, nessun dato). Per il 403 sempre per primo basta aggiungere una dipendenza e il suo nome all'elenco (decisione del titolare).
- Il blocco è per UN riferimento: nessun blocco per intervallo, per persona su tutte le categorie o per intera azienda; un legal hold su un assistito richiede di conoscerne i riferimenti. Nessuna interfaccia nell'hub (W-HUB).
- La ricerca delle sedi di un aggregato legge lo storico per `aggregate_id`: nessun indice dedicato (da misurare con volumi reali).
- Il riferimento non è verificato contro l'esistenza dell'oggetto (un blocco preventivo su un UUID futuro è ammesso alla sola Direzione piena).
- Una Direzione sospesa o disattivata dopo l'imposizione non toglie il blocco; il rilascio richiede una Direzione attiva.
- **Identità nel database (residuo):** il database verifica il ruolo `direzione` di `authorized_by` e `lifted_by` ma non che coincidano con l'attore della sessione né che l'account sia attivo: un runtime compromesso potrebbe attribuire l'atto a un'altra Direzione. Mitigazione: solo il codice applicativo imposta l'attore dalla sessione.
- **Gara con una cancellazione in corso (residuo, READ COMMITTED):** un blocco imposto mentre la cancellazione del job è in corso e non ancora confermata non è visto dal lotto; l'API può rispondere 201 su righe già cancellate dal lotto in corso. Il blocco vale dal lotto successivo.
- Trigger `legal_hold_lifted_non_futuro` (0022): `lifted_at` oltre `clock_timestamp()` + 5 s è rifiutato (23514); provato con il ruolo runtime.
- Revisione indipendente (DEC-26): NOT_RUN (da rifare dopo queste correzioni). CI: NOT_RUN finché la PR non è aperta.
