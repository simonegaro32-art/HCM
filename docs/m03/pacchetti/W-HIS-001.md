# W-HIS-001 — record di M03

Record del pacchetto, spostato senza modifiche da `docs/m03/README.md` il 2026-12-07. Indice di M03: [README.md](../README.md).

## W-HIS-001 — evidenze e residui (branch `claude/project-thread-20xlia`)

Immutabilità operativa dello storico e rettifica tracciata. REQ-HIS-001, CA-HIS-001-01 («tentare modifica diretta a storico: negata; rettifica consentita produce nuovo evento»), HCM-03 BR-HIS-001, HCM-04 PER-064 e PER-027, HCM-07 `operational_history_event`. Migrazione `0015_storico_immutabile`. Nessun TBD bloccante (TBD-11/12/13 non toccano il meccanismo).

### Scelte PROVVISORIE da confermare dal titolare
| Id | Valore adottato | Nota |
|---|---|---|
| H1 | Si rettificano solo gli eventi di aggregato `visita` di tipo `visita.orari_effettivi` e `visita.completata` (elenco chiuso, PER-027: orari effettivi e riapertura di una visita completata; costante `EVENTI_RETTIFICABILI` e trigger di 0015); ogni altro evento di visita e gli `account_permessi` sono fatti di sistema (409 `evento_non_rettificabile`); rettifica di rettifica 409 `rettifica_non_rettificabile` | Scelta restrittiva |
| H2 | Una sola rettifica per evento (indice unico parziale: il doppio invio dà 409, non duplica) e mai una rettifica di una rettifica (trigger BEFORE INSERT) | Sostituisce l'idempotenza esplicita; più rettifiche successive vanno decise dal titolare |
| H3 | Chiave `operativo.visita.rettificare` (PER-027) sulla sede dell'evento: D (A*) e A (C) con la chiave, O mai (403 prima della validazione del corpo, salvo JSON sintatticamente malformato: 422 di FastAPI prima del ruolo, stesso limite noto di W-SEC-009); deny per sede rispettato. `before`/`after` della rettifica ammettono solo chiavi già presenti nell'evento originale (altrimenti 422 `chiave_non_ammessa`) | La condizione «C» dell'A non è ulteriormente specificata: si applica la sola chiave |
| H4 | Evento di un'altra azienda, inesistente o di una sede fuori ambito/con deny: 404 uniforme (motivi distinti solo nell'audit di sicurezza) | Nessuna rivelazione |
| H5 | La rettifica è un nuovo evento con `event_type = 'rettifica'`, `reason_code` obbligatorio (codice, mai testo libero), stessa sede e stesso aggregato dell'originale (FK composta a cinque colonne nel DB), `before`/`after` minimali piatti | L'originale resta identico; `rettifica` è riservato alle rettifiche (CHECK) |
| H6 | `before_after_minimal`: `before`/`after` assenti, null o oggetti piatti con valori stringa (CHECK nel DB) | Chiude un residuo di W-LIF-008 |
| H7 | `aggregate_type`: `Literal` e tupla del codice derivati da un'unica definizione (`TipoAggregato`); un test confronta il CHECK del database | Chiude un residuo di W-LIF-008 |
| H8 | Il downgrade è fail closed: se esiste anche una sola rettifica (verificata azienda per azienda) fallisce con errore chiaro (55000) e nessuna modifica; senza rettifiche non tocca alcuna riga né FORCE RLS | Nessuna riscrittura dello storico (PER-064); tornare indietro con rettifiche richiede una decisione del titolare (W-SEC-008) |

### Cosa è stato fatto
- **Immutabilità** (0015): REVOKE esplicito di UPDATE/DELETE/TRUNCATE/REFERENCES/TRIGGER al runtime (resta SELECT e INSERT a colonne) e di ogni privilegio alla manutenzione; trigger BEFORE UPDATE/DELETE per riga e BEFORE TRUNCATE per istruzione per chiunque, proprietario compreso (errore 55000), sul modello di 0012. Nessuna `SECURITY DEFINER`, nessun BYPASSRLS.
- **Rettifica**: colonna `corrects_event_id`, FK composta `(tenant_id, corrects_event_id, site_id, aggregate_type, aggregate_id)`, CHECK di coerenza, indice unico parziale, trigger BEFORE INSERT. Rotta `POST /api/v1/tenants/{tenant_id}/operational-history/{event_id}/corrections` (`storico_operativo_rettifica`, 201), audit di sicurezza `storico.rettifica` (consentito e negato). Nessuna rotta di modifica o cancellazione. L'elenco espone `corrects_event_id`.
- **Adeguamenti a test esistenti** (nessun test negativo né policy RLS toccati): revisione di testa `0014` diventa `0015` in 6 asserzioni; `solo_rettifica_consentita` ammesso in `test_tenant_percorso`.
- **Contratto**: `backend/openapi.json` e `packages/api-types/schema.d.ts` rigenerati.

### Prove (esito locale, PostgreSQL 16, ruolo applicativo reale)
| Prova | Esito locale |
|---|---|
| `tests/test_migrazione_0015.py`: privilegi effettivi (nessuna colonna aggiornabile), UPDATE/DELETE/TRUNCATE negati a runtime, manutenzione e proprietario (trigger), forma piatta (12 casi negativi, anche con before/after null, + positivi), elenco chiuso degli eventi rettificabili (e coincidenza con il trigger), coincidenza `TIPI_AGGREGATO`/CHECK, vincoli della rettifica (sede, aggregato, motivo, tipo, doppia, di rettifica, `account_permessi`), nessuna rettifica tra aziende, downgrade rifiutato con rettifiche (tabella intatta) e downgrade/risalita senza rettifiche (FORCE RLS resta attivo) | PASS |
| `tests/test_storico_immutabile_api.py`: CA-HIS-001-01 (rettifica crea un nuovo evento, originale identico campo per campo, audit); modifica diretta negata a runtime e proprietario, nessuna rotta PUT/PATCH/DELETE; rettifica negata a O (anche con corpo malformato), ad A con deny, fuori sede, ad altra azienda (404 uniforme), su `account_permessi`, doppia e di rettifica (409); corpo non valido (422, anche chiavi non presenti nell'originale) senza eventi; altri eventi di visita 409; JSON malformato 422 | PASS |
| Suite backend completa | 969 passed, 20 skipped (broker assente: NOT_RUN) |
| `ruff check`, `ruff format --check`, `mypy`, `tests/harness` (118), gitleaks, tipi frontend | PASS |
| CI | NOT_RUN finché la PR non è aperta e `ci-ok` verde |

### Revisione indipendente: rilievi e esiti
| N. | Rilievo | Esito |
|---|---|---|
| 1 | CHECK `forma_piatta` aggirabile con before o after null (percorso strict+silent restituiva NULL) | Corretto: percorsi strict senza `silent`, valori interni esaminati solo se before/after sono oggetti, tipo dell'oggetto radice verificato. Test: `{"after": null, "before": {"x": 1}}`, `{"after": {"x": 1}, "before": null}`, `{"after": null, "before": {"x": ["1"]}}` e varianti rifiutati; validi (`null`, `{}`, oggetti di stringhe) accettati |
| 2 | Rettifica con chiavi e valori liberi (rischio dati personali) | Corretto: solo chiavi già presenti in before/after dell'originale, valori validati come prima; altrimenti 422 `chiave_non_ammessa`. Test con chiave `nome` e chiave in più |
| 3 | Downgrade H8 riscriveva lo storico (contro PER-064) | Corretto: downgrade fail closed (errore se esistono rettifiche, nessuna modifica; senza rettifiche nessuna riga toccata e FORCE RLS invariato). Test: caso con rettifiche (errore, tabella intatta, revisione 0015) e caso senza (downgrade, risalita, `relforcerowsecurity` true). Per i test, `svuota_rettifiche_di_prova` toglie le rettifiche sintetiche prima del `downgrade base` nelle fixture (limite DDL del proprietario, solo test) |
| 4 | PER-027 riguarda orari effettivi e riapertura di visita completata | Corretto: elenco chiuso `visita.orari_effettivi`, `visita.completata` (costante e trigger BEFORE INSERT, test di coincidenza); altri eventi di visita 409; dati sintetici adeguati. H1/H3 aggiornate. VALORI PROVVISORI, da confermare |
| 5 | JSON malformato: 422 prima del ruolo | Documentato (H3, stesso limite noto di W-SEC-009) e fissato da un test |
| 6 | `IntegrityError` non distinti in `rettifica` | Corretto: indice unico (23505) `evento_gia_rettificato`; trigger 23514 `rettifica_non_rettificabile` o `evento_non_rettificabile` (nome del vincolo); altro: rilanciato |
| 7 | `in (403, 404)` in un test | Corretto: atteso 404 uniforme (H4) |

### Residui
- **Cancellazione/anonimizzazione legittima e retention: W-SEC-008 e TBD-13.** Volutamente non esiste alcuna via dal runtime; la procedura futura sarà separata e auditata e dovrà gestire i trigger solo nel proprio perimetro.
- **Limite DDL**: un DBA con DDL (`ALTER TABLE ... DISABLE TRIGGER`) o superutente può ancora aggirare i trigger; nessuna catena di hash in M03.
- **Storico visite reale: M06; messaggi: M09.** In M03 la rettifica opera su eventi di visita sintetici.
- **Condizione «C» di PER-027 per l'Amministrativo** e rettifiche successive alla prima (H2): da chiarire con il titolare.
- Stato complessivo: al massimo PASS parziale di TV-HIS-001 / CA-HIS-001-01 (storico reale di visite non ancora esistente).

### /code-review di W-HIS-001 (livello high): 3 importanti, 2 minori
| Rilievo | Esito |
|---|---|
| Rettifica oltre i 512 byte del CHECK di 0014: 500 senza audit | Corretto: 422 `troppo_grande` con audit; prova |
| Rettifica vuota (`{}`) accettata e occupava l'unica rettifica ammessa | Corretto: 422; prova che la rettifica vera resta possibile |
| Downgrade: una rettifica poteva arrivare fra il conteggio e il DROP | Corretto: `LOCK TABLE ... SHARE ROW EXCLUSIVE` prima del conteggio |
| Negazione `chiave_non_ammessa` senza evento e sede nell'audit | Corretto |
| Funzione del trigger senza `search_path` fisso | Corretto (`SET search_path = public, pg_temp`, nomi qualificati) |
