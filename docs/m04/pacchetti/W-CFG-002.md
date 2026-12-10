# W-CFG-002 — record di M04

Record del pacchetto. Indice di M04: [README.md](../README.md). DoR: [01_DoR_M04.md](../01_DoR_M04.md) §3 (riga W-CFG-002) e §4.3 (D8, D9).

## W-CFG-002 — piano

REQ-CFG-002 «Parametri azienda e sede» (HCM-15:404; HCM-02:1241), CA-CFG-002-01 (HCM-02:1246), TV-CFG-002 (HCM-14:493), INT-15 (HCM-02:1845), SC-03-25 (HCM-03:392). Fonti tecniche: HCM-03 §14.1 (r.337-360, registro dei parametri), HCM-07 DAT-007 e r.68-73 (`parameter_definition`, `parameter_revision`), HCM-08 API-007 (r.88-104). Permessi: PER-052 `configurazione.azienda_sedi`, PER-053 `configurazione.parametri` (D `S`, A `Dg`, O `-`), deleghe per sede (DEC-32, `permessi.DELEGA_COPRE`).

Stato del piano (`hcm-plan`): **READY** sul commit `13256a7`, baseline integra. TBD-18 non è bloccante: i valori sono provvisori (scelta consigliata D8) e modificabili; TBD-20/21/22 non toccano questo passo (D9 consigliata). Questo passo realizza **solo la parte server** (backend, migrazione, contratto OpenAPI, test, documenti). La pagina dei parametri (UI-CFG-03) è di W-CFG-004.

Scelte del titolare usate (chieste nel thread M04 ondata 2 il 2026-12-10, consigliate in attesa di conferma; da registrare come DEC dopo la risposta):
- **D8 b)** valori iniziali provvisori, nel codice: margine di viaggio attivo sì, 10 % (0-50), minimo 5 min (0-30), massimo 20 min (0-60, mai sotto il minimo efficace); soglia di rientro intermedio 60 min (15-240); tolleranza ritardo 15 min (5-60); GPS non aggiornato 10 min (2-60); controllo D-1 16:00 (12:00-20:00, consolidato HCM-03); controllo pre-avvio 07:00 (05:00-10:00); preparazione del mezzo 0 min (0-60); riesame delle pendenti ogni 30 min (5-240). «Massimo urgente» escluso: TBD-01, M06.
- **D9 c)** i valori aziendali li cambia solo la Direzione (e solo se la chiave le è consentita su tutte le sedi dell'azienda); l'Amministrativo con delega di configurazione cambia solo override e reset delle sedi delegate. Deroga alla colonna «D/Dg» di `PUT T/parameters/{key}` e `POST T/sites` (HCM-08:96,102): da registrare come DEC.

| # | Voce | Realizzazione prevista |
|---|---|---|
| 1 | Definizioni | Modulo `parametri.py`: allowlist codificata (chiave, tipo, unità, limiti ammessi, valore iniziale, ambito azienda+sede, versione). Nessuna tabella `parameter_definition` in DB: la definizione tecnica è nel codice (HCM-07 r.68 «allowlist codificata»). Nessun parametro per operatore, nessun vincolo duro o di sicurezza |
| 2 | Migrazione 0027 | `parameter_revision` (T, RLS FORCE come `site`): `tenant_id`, `site_id` NULL = valore aziendale, `parameter_key`, `definition_version`, `value` jsonb tipato, `reset_to_inherited`, `revision_no`, `actor_account_id`, `created_at` dal DB. Sola aggiunta (trigger contro UPDATE/DELETE/TRUNCATE), UNIQUE (tenant, chiave, sede NULLS NOT DISTINCT, revision_no); reset solo con `site_id` non NULL. `site.version` per l'`If-Match` di `PATCH S`. Grant minimi a `hcm_runtime` (SELECT, INSERT). Downgrade provato |
| 3 | Rotte parametri | `GET T/parameters` (definizioni, valore aziendale efficace, origine `iniziale`/`azienda`, revisioni recenti); `PUT T/parameters/{key}` (D, `If-Match` = revisione corrente); `GET S/parameters` (valore efficace e origine `iniziale`/`azienda`/`sede`); `PUT`/`DELETE S/parameters/{key}` (override e reset, D o A con delega di configurazione sulla sede). Guardia di sede e `verifica_in` nella stessa transazione della scrittura (`sedi.py`). Chiave ignota 404, valore fuori limiti o tipo errato 422, versione vecchia 409, senza `If-Match` 428 |
| 4 | Rotte sedi | `POST T/sites` (D: codice, nome, fuso, indirizzo; chi crea riceve l'ambito della nuova sede, audit); `PATCH S` (nome, fuso, indirizzo; codice immutabile; D o A con delega `configurazione.azienda_sedi` su quella sede; `If-Match`) |
| 5 | Nessuna simulazione | La modifica valida si salva e basta; nessuna proposta automatica, nessun cambio a visite confermate (SC-03-25: il controllo ordinario è di M06, residuo) |
| 6 | Audit e storico | Ogni revisione è lo storico; evento di audit con codici fissi senza valori personali, come gli altri moduli. Negazioni con motivo fisso |
| 7 | Prove | TV-CFG-002 (azienda → ereditarietà → override → reset → storico); INT-15; permessi: O 403, A senza delega 403, A con delega su sede A sì su A e no su B, A con delega mai su `T/parameters` e `POST T/sites`, deny per sede; RLS cross-tenant; sola aggiunta; concorrenza (`If-Match`); migrazione 0027 su/giù; inventari dei privilegi aggiornati in modo additivo; OpenAPI rigenerato |

Perimetro di scrittura: `backend/src/hcm_backend/` (nuovo `parametri.py`, `sedi.py`, `main.py`), `backend/src/hcm_backend/migrations/versions/0027_*`, `backend/tests/`, `backend/openapi.json`, `packages/` (tipi generati, se presenti), `docs/m04/`.

Rischi: scrittura su sede fuori ambito (guardia + `verifica_in`); A delegato che cambia valori aziendali (test negativo); revisioni concorrenti (UNIQUE + `If-Match`); NULL come jolly (vietato: `site_id NULL` solo nella tabella con ambito aziendale esplicito, HCM-07 r.73); valori retroattivi sulle visite (nessuna visita esiste ancora; M06).

## W-CFG-002 — evidenze e residui

Da compilare a fine lavoro.
