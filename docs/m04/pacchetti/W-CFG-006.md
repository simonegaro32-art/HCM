# W-CFG-006 — record di M04

Record del pacchetto. Indice di M04: [README.md](../README.md). DoR: [01_DoR_M04.md](../01_DoR_M04.md) §5 «W-CFG-006».

## W-CFG-006 — piano

REQ-CFG-006 «Prodotto unico completo» (HCM-02:1269-1274, HCM-15:408; BR-CFG-005), CA-CFG-006-01, TV-CFG-006, HCM-02:INT-16 (parte M04). Prerequisito: W-CFG-001 (unito, PR #97). TBD-18/20/21/22 citati da HCM-13 non toccano questo pacchetto: non crea parametri, cataloghi né scope (DoR §2).

Il requisito vieta qualcosa (moduli disattivabili commercialmente, feature flag per azienda, livelli premium) e chiede che il blocco del GPS resti. **Nessuna migrazione, nessun codice applicativo**: solo prove che impediscono di introdurre per errore quello che il requisito vieta.

| Voce del piano (DoR §5) | Realizzazione in `backend/tests/test_prodotto_unico.py` |
|---|---|
| Contratto OpenAPI senza rotte o campi per moduli, piani o funzioni | nessuna rotta, schema, campo, `enum` o `title` con parole vietate (italiano e inglese, per parola intera); rotte del GP solo quelle note; la richiesta di attivazione ha solo codice, nome, prima sede e prima Direzione, con `additionalProperties: false` |
| Inventario di `information_schema` | sullo schema reale migrato: nessuna tabella, colonna, valore di enum o vincolo con parole vietate; `tenant` ha solo le sue 7 colonne note |
| Due aziende attivate con W-CFG-001 hanno lo stesso prodotto | due attivazioni via API; `modules`, `plan`, `gps_enabled` nella richiesta danno 422 senza creare aziende; ogni GET d'azienda senza altri parametri di percorso risponde allo stesso modo alle due Direzioni (200, o 422 dove servono parametri; mai 403 o 404); la base dei permessi della Direzione (letta via API) è identica nelle due aziende, a meno degli id di sede, e non contiene mai la sede dell'altra |
| Nessun interruttore GPS per azienda | parole `gps`, `geolocation`, `posizione` e simili vietate nel contratto e nello schema; lato app resta `mobile/test/nessuna-posizione.test.ts` (permessi di posizione bloccati, nessuna libreria di posizione) |

### Scelte tecniche
- Il filtro lavora per **parola intera** (snake_case, camelCase, percorsi) e ha un proprio controllo positivo (`feature_flag`, `tenantPlan`, `gps-enabled`, `moduli_attivi` trovati; `platform`, `explanation` no). `location` non è nell'elenco: è il titolo del campo `loc` degli errori di validazione di FastAPI.
- `enabled`/`disabled`/`abilitato` sono vietati come interruttori, ma non negli istanti che finiscono in `_at` (esiste `platform_totp.enabled_at`). Vengono letti anche i `name` dei parametri di query e intestazione.
- L'elenco delle colonne di `tenant` è chiuso di proposito: chi aggiunge una colonna deve rileggere REQ-CFG-006 e aggiornare l'elenco nella stessa PR.

## W-CFG-006 — evidenze e residui

### Prove eseguite (locale: PostgreSQL 16 effimero; Python 3.12 dai lock del backend)
- `python -m pytest -q tests/test_prodotto_unico.py`: 5 PASS (2026-12-10, dopo le correzioni della revisione). `ruff check`, `ruff format --check`, `mypy`: OK.
- CI della PR: vedi la PR.

### Revisione dei test (`pr-test-analyzer`, 2026-12-10)
| N. | Rilievo | Esito |
|---|---|---|
| 1 | ALTA. La base dei permessi non dipende dall'azienda: il confronto è vero per costruzione | Corretto: aggiunto il confronto degli esiti di tutte le GET d'azienda con le due Direzioni. Il confronto dei permessi resta come controllo della forma |
| 2 | MEDIA. I `name` dei parametri non erano letti | Corretto |
| 3 | MEDIA. Un interruttore senza parole vietate (`visite_enabled`) passava | Corretto per `enabled`/`disabled`/`abilitato`. Non vietate `settings`/`impostazioni`: i parametri d'azienda arrivano con W-CFG-002 e sono ammessi |
| 4 | BASSA. Il 422 non provava «senza effetti» | Corretto: conteggio delle aziende prima e dopo |

### Residui (non PASS)
- **SV-27 / GPS reale**: TBD-13 e TBD-19, da M07 (HCM-15). Qui si prova solo che il blocco resta e che non c'è un interruttore per azienda.
- **INT-16 completo** (notifiche, allegati, job fra due aziende con il prodotto completo): le parti già esistenti sono coperte dagli inventari di isolamento di M03; il resto arriva con le funzioni delle milestone successive.
- **UI**: nessun pannello per disattivare moduli esiste nell'hub; la prova su browser (L07) resta NOT_RUN come per M03 (DEC-16).

## Esiti

| Campo | Valore |
|---|---|
| Implementazione | IN_REVIEW |
| Verifica | NOT_RUN finché la CI non è verde |
