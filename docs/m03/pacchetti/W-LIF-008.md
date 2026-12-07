# W-LIF-008 — record di M03

Record del pacchetto, spostato senza modifiche da `docs/m03/README.md` il 2026-12-07. Indice di M03: [README.md](../README.md).

## W-LIF-008 — evidenze e residui (branch `claude/project-thread-20xlia`)

Storico operativo di sede, separato dall'audit di sicurezza. REQ-LIF-008, CA-LIF-008-01 («cambio visita e revoca permessi: eventi distinti e accessi conformi ai ruoli»), HCM-07 `operational_history_event` e DAT-017, HCM-04 PER-028, HCM-08 `GET S/operational-history`. Migrazione `0014_storico_operativo`. TBD-11 (schema audit/storico) non bloccante: si è partiti da HCM-07.

### Scelte PROVVISORIE da confermare dal titolare
| Id | Valore adottato | Nota |
|---|---|---|
| L1 | `aggregate_type` è un elenco chiuso (`account_permessi`, `visita`), esteso solo con una migrazione | L'elenco completo degli aggregati arriva con i pacchetti di dominio (M06) |
| L2 | `before_after_minimal`: oggetto JSON con le sole chiavi `before` e `after`, al massimo 512 byte, solo codici e id (la forma la garantisce il CHECK, il contenuto la funzione `storico.registra`) | Nessun dato personale né testo libero |
| L3 | Lettura: D e A sulle sedi in cui la chiave `operativo.calendario.consultare` è consentita (deny per sede rispettato); O sempre 403 `ruolo_non_consentito`, prima della validazione dei parametri; nessuna sede consentita: 403 `permesso_negato`; filtro su una sede fuori ambito: pagina vuota | PER-028: l'operatore non consulta lo storico centralizzato, solo proprie visite (M06) |
| L4 | Periodo obbligatorio, al massimo 31 giorni; pagina massima 100; filtri sede, aggregato (tipo e id), evento, attore | Come l'audit (W-SEC-009), provvisori |
| L5 | Il filtro per attore è una ricerca puntuale e si registra nell'audit di sicurezza (`storico.consultazione`, `object_code = eventi_per_attore`); le altre letture non generano eventi | Coerente con D4 di W-SEC-009 |
| L6 | Un evento operativo per ogni sede interessata dalla modifica dei permessi: la sede della voce, oppure le sedi del bersaglio coperte dalla Direzione che agisce se il deny vale per tutte | Concessioni e revoche di eccezioni e deleghe |
| L7 | Lo storico dice solo che i permessi dell'account sono stati `ridotti` o `ampliati` (evento `account.permessi_modificati`); chiave, effetto e tipo di delega restano nell'audit di sicurezza, che legge solo la Direzione | Scelta restrittiva dopo la revisione indipendente: l'Amministrativo non deve leggere attraverso lo storico i contenuti dell'audit (BR-HIS-001, PER-060) |

### Cosa è stato fatto
- **Tabella** `operational_history_event` (0014): RLS abilitata e FORCE, una policy `FOR ALL` con USING e WITH CHECK su `tenant_id`, FK composte `(tenant_id, site_id)` e `(tenant_id, actor_account_id)`, `UNIQUE (tenant_id, id)`. Il runtime ha solo SELECT e INSERT per colonne (senza `id` e `occurred_at`); la manutenzione nessun privilegio; nessuna `SECURITY DEFINER`.
- **Scrittura** (`storico.py`, `registra`): nella stessa transazione della modifica (DAT-017); se fallisce, la modifica torna indietro (prova con scrittura forzata in errore).
- **Revoca e concessione di permessi** (`permessi_servizio.py`): oltre all'audit di sicurezza (un evento per voce), un evento operativo `account_permessi` per sede interessata, con il solo esito `ridotti`/`ampliati` (L7). Tabelle, chiavi di permesso (PER-028 contro PER-060), rotte e contenuti diversi (provato: lo storico non contiene chiave, effetto né codici dell'audit).
- **Rotta** `GET /api/v1/tenants/{tenant_id}/operational-history` (`storico_operativo_elenco`): paginazione a chiave, negazioni uniformi e registrate, tenant dal confronto con l'identità (DEC-31).
- **Contratto**: `backend/openapi.json` e `packages/api-types/schema.d.ts` rigenerati.
- **Adeguamenti a test esistenti** (nessun test negativo né policy RLS toccati): la revisione di testa `0013` diventa `0014` in 5 asserzioni (`test_integrity`, `test_migrazione_0009/0012/0013`, `test_permessi_db`); `operational_history_event` aggiunta alle tabelle attese dell'inventario RLS; il controllo di ruolo `solo_storico_consultabile` è ammesso in `test_tenant_percorso` come i due di W-SEC-009.

### Prove (esito locale, PostgreSQL 16, ruolo applicativo reale)
| Prova | Esito locale |
|---|---|
| `tests/test_storico_api.py` (20): CA-LIF-008-01 end to end (1 evento di sicurezza e N eventi operativi distinti; D vede entrambe le sedi, A solo la propria, A non legge l'audit, O 403 su entrambi anche con parametri malformati, altra azienda invisibile, 404 uniforme); visita sintetica scritta dal migrator visibile solo nello storico; deny per sede; atomicità; deleghe; paginazione e filtri; 12 parametri non validi | PASS |
| `tests/test_migrazione_0014.py` (11): RLS FORCE e policy, privilegi, isolamento positivo e negativo, FK composte, CHECK di forma, runtime senza UPDATE/DELETE/TRUNCATE né `id`/`occurred_at`, downgrade e risalita | PASS |
| Inventario RLS automatico (`test_isolamento_inventario`) con la nuova tabella | PASS |
| Suite backend completa | 930 passed, 20 skipped (broker assente: NOT_RUN) |
| `ruff check`, `ruff format --check`, `mypy`, `tests/harness` (118), tipi frontend (`genera-tipi`, `verifica-tipi`) | PASS |
| CI | PR #74: NOT_RUN finché `ci-ok` non è verde |

### Residui
- **Cambio visita reale: M06.** In M03 l'unico evento operativo reale è la modifica dei permessi; l'evento di visita è sintetico (scritto dal migrator nelle prove). La parte «cambio visita» di CA-LIF-008-01 resta NOT_RUN fino a M06 (DoR M03).
- **Retention e cancellazione: TBD-13.** Nessuna conservazione né purga dello storico.
- **Immutabilità completa: W-HIS-001.** Il runtime non può UPDATE/DELETE/TRUNCATE (privilegi), ma mancano i trigger che lo impediscono anche al proprietario, la rettifica tracciata e la cancellazione/anonimizzazione legittima; un DBA con DDL può ancora alterare lo storico.
- **O e le proprie visite**: la lettura delle sole proprie visite da parte dell'operatore (PER-028 «P») non è in M03.
- Stato complessivo: al massimo PASS parziale di TV-LIF-008.

### Revisione indipendente (domain-architect, DEC-26): 0 bloccanti, 2 importanti, 4 minori
| Rilievo | Esito |
|---|---|
| Lo storico ripeteva chiave ed effetto dell'audit, leggibili dall'Amministrativo | Corretto con L7 (solo esito ridotti/ampliati) |
| La prova di "non duplicazione" confrontava solo id casuali | Sostituita da asserzioni sul contenuto |
| Eccezione globale: eventi anche in sedi non coperte dal D | Lo storico usa le sedi bersaglio ∩ attore; il caso è comunque negato prima (403, provato) |
| `before_after` garantito solo dalla forma | Con L7 i valori sono codici fissi scritti dal servizio; elenco chiuso per tipo di aggregato: residuo per W-HIS-001 |
| README senza PR | Corretto |
| Immutabilità parziale (proprietario e DDL) | Residuo esplicito di W-HIS-001, prossimo pacchetto |

### /code-review (livello high): 2 importanti, 3 minori
| Rilievo | Esito |
|---|---|
| Togliere una sede revocava deleghe ed eccezioni `allow` senza evento nello storico | Corretto in `account.py` (`_revoca_per_sede`, motivo `sede_rimossa`) + prova |
| L'esito non considerava l'effetto (revoca di un `allow` = riduzione) | Corretto: esito dall'effetto |
| Forma interna di `before_after` non vincolata nel DB; `Literal` degli aggregati scritto a mano | Residuo per W-HIS-001 (vincoli dello storico) |
| Ricerca per `aggregate_id` non registrata come la ricerca per attore | Residuo: da decidere insieme ai valori L5 |
| HANDOFF e record non allineati | Corretto |
