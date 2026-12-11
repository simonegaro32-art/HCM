# W-CFG-005 — record di M04

Record del pacchetto. Indice di M04: [README.md](../README.md). DoR: [01_DoR_M04.md](../01_DoR_M04.md) §3 (riga W-CFG-005) e §4.3 (D11).

## W-CFG-005 — piano

REQ-CFG-005 «Personalizzazione del marchio» (HCM-15:407; HCM-02:1262), CA-CFG-005-01 (HCM-02:1267), BR-CFG-005 (HCM-03:334). Fonti tecniche: HCM-07 DAT-007 (`tenant.logo_object_id?`), HCM-08 r.100 (`GET/PATCH T/branding`, D/Dg), HCM-09 UI-PR-03 (r.23), header hub r.45, UI-CFG-02 (r.284). Permesso: PER-056 `configurazione.identita_azienda` (D=S, A=Dg).

Stato del piano (`hcm-plan`): **READY** sul commit `a55e7a7`, baseline integra; P9 (Expo 58.1.2) fatto con la PR #110. D11 chiusa con DEC-67: logo **solo PNG**, nome mostrato modificabile. Chi scrive: confermato dal titolare il 2026-12-11 (scheda «Chi può cambiare logo e nome dell'azienda?», scelta «Come i cataloghi»; DEC-67 punto 3). TBD-23 per formati e limiti: valori provvisori qui sotto. Revisione indipendente DEC-26 (migrazione, permessi, file caricati).

Scelte applicate:
- **Dove si salva**: `tenant` è della piattaforma e il runtime non lo scrive (0006), quindi una tabella `tenant_branding` con tenant_id (una riga per azienda, RLS FORCE), `display_name` (NULL = nome di registro dell'azienda), `logo_png` bytea (NULL = nessun logo), `logo_sha256`, `version`, attore e data dal DB; più lo storico `tenant_branding_event` di sola aggiunta. Si scosta da `tenant.logo_object_id` di HCM-07: un logo è piccolo e non passa per l'archivio allegati (quarantena e antivirus pensati per gli allegati delle chat). Da registrare nel record come scelta tecnica.
- **Controlli sul PNG** (valori provvisori, TBD-23): firma PNG, struttura a blocchi con CRC valido, IHDR coerente, al massimo 256 KB e 1024×1024 px, nessun dato dopo IEND; i blocchi accessori (testo, metadati, profili) vengono **tolti** e si salvano solo IHDR, PLTE, tRNS, IDAT, IEND. Nessuna libreria nuova.
- **Lettura**: ogni account dell'azienda (D, A, O) legge nome e logo, perché servono nell'intestazione dell'hub e dell'app. Il logo si scarica con una rotta propria (`GET T/branding/logo`), `Content-Type: image/png`, `X-Content-Type-Options: nosniff`, `ETag` = hash, cache privata.
- **Scrittura**: `PATCH T/branding` (nome mostrato, `If-Match`), `PUT T/branding/logo` (corpo PNG grezzo), `DELETE T/branding/logo`. Chi può scrivere: vedi sopra. Audit con codici fissi.
- **Nessuna palette per azienda**, nessun dominio, nessun white label (BR-CFG-005).

| # | Voce | Realizzazione prevista |
|---|---|---|
| 1 | Migrazione 0029 | `tenant_branding` e `tenant_branding_event` (RLS FORCE, privilegi a colonne, eventi di sola aggiunta), downgrade provato |
| 2 | Modulo `marchio.py` | Validazione e pulizia del PNG, servizio con lock per azienda, `If-Match`, audit |
| 3 | Rotte | `GET/PATCH T/branding`, `GET/PUT/DELETE T/branding/logo`; `/me` invariato |
| 4 | Hub | Intestazione con logo e nome dell'azienda; pagina «Logo e nome» (UI-CFG-02, parte marchio) con anteprima, caricamento PNG, rimozione, conferma |
| 5 | App Android | Intestazione con logo e nome dopo l'accesso, copia locale per l'uso offline; nessuna palette |
| 6 | Prove | TV-CFG-005 / CA-CFG-005-01 (due aziende, due loghi diversi, ognuna vede il proprio); PNG non validi (firma, CRC, dimensioni, dati dopo IEND, altri formati) → 422; pulizia dei blocchi accessori; permessi; RLS tra aziende; Vitest, Playwright, test dell'app |

Perimetro di scrittura: `backend/src/hcm_backend/` (nuovo `marchio.py`, `main.py`), `migrations/versions/0029_*`, `backend/tests/`, `backend/openapi.json`, `packages/api-types/`, `frontend/`, `mobile/`, `docs/m04/`.

Rischi: file malevolo caricato come logo (controllo stretto, blocchi accessori tolti, nosniff); logo di un'altra azienda (RLS e test); immagine enorme (limiti); scrittura da chi non può (test negativi).

## W-CFG-005 — evidenze e residui

Stato: **IN_REVIEW** (parte server, hub e app fatti, righe 1-5 del piano; prove locali sotto). Verifica: **NOT_RUN** finché la CI non è verde e la revisione DEC-26 non è eseguita; Android su emulatore e su telefono fisico: **NOT_RUN**. Commit sul branch locale `wip/w-cfg-005`.

### Come è fatto (parte server)
- Migrazione `0029_marchio_azienda`: `tenant_branding` (PK `tenant_id`, `display_name` NULL = nome di registro, `logo_png` bytea NULL, `logo_sha256` bytea NULL, `version` incrementata dal trigger `tenant_branding_invarianti` che aggiorna anche `updated_at` col `clock_timestamp()` del database e vieta di cambiare `tenant_id` e `created_at`, `updated_by` con FK composta verso `account`). CHECK: nome 1-120; logo e hash presenti insieme, firma PNG, 8-262144 byte, `logo_sha256 = sha256(logo_png)` ricalcolato dal database. `tenant_branding_event` di sola aggiunta (trigger contro UPDATE, DELETE, TRUNCATE, 55000): azioni `nome_cambiato` (nome prima e dopo, NULL = registro, diversi), `logo_caricato` (hash), `logo_tolto`, attore (FK composta), `created_at` dal database, CHECK coerenti con l'azione. Entrambe: RLS ENABLE + FORCE e una policy con USING e WITH CHECK su `tenant_id`. Privilegi: runtime SELECT su `tenant_branding`, INSERT a colonne (mai `version`, `updated_at`, `created_at`), UPDATE a colonne solo di nome, logo, hash, `updated_by`; sugli eventi solo INSERT a colonne (nessun SELECT: il runtime non li legge). Nessun privilegio agli altri ruoli. Nessun dato iniziale: la riga nasce alla prima scrittura e senza riga si mostra il nome di registro.
- Analisi di rollback: `downgrade` rifiuta (55000, nessuna modifica) se esiste anche una sola riga in una delle due tabelle (marchio e storico sono dati dell'azienda); con le tabelle vuote toglie tabelle, trigger e funzioni e non tocca altro. Dopo l'uso reale il rollback richiede export e rimozione deliberati.
- `marchio.py`: `pulisci_png` valida in Python puro (firma, blocchi con lunghezza e CRC, IHDR primo di 13 byte con larghezza e altezza 1..1024, tipo di colore e profondità ammessi dalla specifica PNG, compressione e filtro 0, intreccio 0/1; PLTE e tRNS solo dove la specifica li ammette e prima degli IDAT; IDAT consecutivi; IEND ultimo, senza dati dopo; flusso zlib decompresso con tetto alla dimensione esatta attesa, anche Adam7, byte del filtro 0..4) e ricostruisce il file con i soli IHDR, PLTE, tRNS, IDAT, IEND. Un blocco critico sconosciuto è un rifiuto, gli accessori sono tolti. Errori 422 con `field_errors` `[{field: logo, code}]`: `logo_non_png`, `logo_danneggiato`, `logo_troppo_grande`, `logo_dimensioni`. Il nome mostrato usa `cataloghi.testo_pulito` (NFKC, niente caratteri di controllo, 1-120 DOPO la normalizzazione).
- Servizio `ServizioMarchio`: lock consultivo `marchio:<azienda>` preso prima di rileggere l'attore e lo stato; `If-Match` = `version` (0 finché la riga non esiste; 412 se diversa, 428 se assente); ordine nel `PUT`: permesso (403), validazione (422), versione (412). Nessuna modifica effettiva (stesso nome, stesso hash, logo già assente) = nessuna scrittura, nessun evento, nessun incremento. Audit con codici fissi `marchio.{nome_modifica,logo_carica,logo_togli}` (bersaglio = l'azienda, `object_code` = `configurazione.identita_azienda`, mai nomi né byte); negazioni con motivo fisso (`marchio.lettura`, `marchio.logo_lettura` per le letture negate).
- Rotte (nel contratto, ETag = `version`): `GET/PATCH T/branding`; `GET/PUT/DELETE T/branding/logo`. `GET` del logo: `image/png`, `X-Content-Type-Options: nosniff`, `Content-Security-Policy: default-src 'none'; sandbox`, `Cross-Origin-Resource-Policy: same-origin`, `Content-Disposition: inline`, `Cache-Control: private, no-cache`, `ETag` = SHA-256 esadecimale tra virgolette, 304 con `If-None-Match` (anche `W/`, elenco; `*` solo come valore intero o elemento della lista), 404 senza logo (senza audit: non è una negazione). `PUT`: corpo `image/png` grezzo, `Content-Type` obbligatorio, limite verificato su `Content-Length` e durante la lettura a blocchi (si smette al superamento, senza caricare tutto). `/me` invariato.
- Permessi: lettura per Direzione, Amministrativo e Operatore con ambito su almeno una sede (nessuna dipendenza dalla chiave); scrittura con `cataloghi.scrittura_azienda_consentita(attore, chiave)`, ricavata senza cambiare comportamento da `ServizioCataloghi._scrittura_consentita` (che ora la chiama): Direzione o Amministrativo con la delega di configurazione, con `configurazione.identita_azienda` su TUTTE le sedi. Regola confermata dal titolare il 2026-12-11 («Come i cataloghi», DEC-67 punto 3).

### Scelte tecniche non coperte dal piano
1. **Rifiuto di `Content-Type` diverso da `image/png` (o assente): 422 `logo_non_png`**, non 415: resta l'insieme dei quattro codici fissi.
2. **PUT/DELETE rispondono 200 col marchio aggiornato** (con ETag), non 204: il client ha subito nome, hash e versione.
3. **Versione virtuale 0**: senza riga `GET` risponde `version` 0 e ETag `"0"`; la prima scrittura usa `If-Match: "0"` e crea la riga (versione 1).
4. **`Cache-Control` del logo**: il middleware imponeva `no-store` a ogni rotta sotto `/api/v1/tenants/`. Eccezione stretta in `main.py` per la sola operazione `marchio_logo_leggi` con stato 200 o 304; la risposta usa `private, no-cache` (cache privata, ma sempre rivalidata con `If-None-Match`: un logo cambiato si vede subito). Le altre rotte restano `no-store`.
5. **Controllo del file dopo il permesso**: chi non può scrivere riceve 403 anche con un file non valido (nessuna informazione sulla validazione). I rifiuti per tipo e dimensione decisi dalla rotta passano da `rifiuta_logo`, che controlla prima il permesso e lascia l'audit della negazione.
6. **Validazione del flusso zlib** (oltre a quanto chiesto): decompressione con tetto alla dimensione attesa, così un file «a bomba» o troncato è un rifiuto e un logo accettato si disegna davvero. Usa solo la libreria standard.
7. **Il logo si ricostruisce, non si ricodifica**: i dati di immagine non cambiano; si perdono i blocchi di colore accessori (`gAMA`, `sRGB`, `iCCP`, `pHYs`): colori resi con i valori predefiniti del browser.
8. **Nessun SELECT al runtime sugli eventi**: non c'è rotta che li legga; si leggono da proprietario nei test. Se serve uno storico visibile all'hub si aggiunge `GRANT SELECT` con una nuova migrazione.
9. **Lettura**: `logo_url` è il percorso `/api/v1/tenants/{id}/branding/logo` senza origine; `display_name` è già il nome effettivo, `registry_name` quello di registro, `name_is_custom` dice se il nome è stato scelto.

### Revisione DEC-26
Revisione indipendente eseguita; rilievi e chiusura (commit di correzione sul branch `wip/w-cfg-005`):
| # | Rilievo | Chiusura |
|---|---|---|
| 1 | Regola di scrittura «in attesa di conferma» | Confermata dal titolare il 2026-12-11 («Come i cataloghi»); DEC-67 punto 3 aggiornato; tolti i riferimenti all'attesa da codice e record |
| 2 | `If-None-Match`: `*` riconosciuto come sottostringa (`"abc*"` dava 304) | `*` solo come valore intero o elemento della lista; test con `"abc*"`, `abc*` (200) e `"altro", *` (304) |
| 3 | Hash e byte del logo in due SELECT (possibile incoerenza tra le due letture) | Una sola SELECT con hash e byte nella stessa transazione |
| 4 | tRNS: colore 3 senza tetto, colori 4 e 6 | Colore 3: da 1 a tante voci quante la PLTE; colori 4 e 6 rifiutati; test |
| 5 | `ClientDisconnect` durante `request.stream()` poteva diventare 500 | `leggi_corpo_limitato` lo traduce in `RichiestaInterrotta`; la rotta risponde 400 con il corpo generico degli errori HTTP (`code` `errore_http`, nessun dettaglio), senza audit né scritture; test |
| 6 | Intestazioni del logo | `Content-Security-Policy: default-src 'none'; sandbox` e `Cross-Origin-Resource-Policy: same-origin` su 200 e 304; test |
| 7 | OpenAPI senza `ETag` e `Cache-Control` | Dichiarati nel 304 e nel 200 di `GET T/branding/logo`; `openapi.json` e `schema.d.ts` rigenerati |
| 8 | Test negativi PNG mancanti | Aggiunti: PLTE con più di 2^profondità voci, tRNS su colore 4 e 6, tRNS più lungo della palette o vuoto, byte dopo la fine dello stream zlib, lunghezza di blocco > 2^31-1, tipo di blocco non alfabetico, Content-Length più piccola del corpo reale |

Residuo: `tenant_branding_event` non ha ancora una regola di conservazione né una procedura di cancellazione per la chiusura dell'azienda (come per gli eventi dei cataloghi): da definire con la politica di conservazione dei dati.

### Test modificati (in modo additivo) e perché
- Testa `0028` → `0029` in 20 file di test (come per la 0028); in `test_migrazione_0028.py` il rifiuto del downgrade lascia la testa a `0029` e il downgrade a `0027` attraversa la 0029 vuota.
- `test_isolamento_inventario.py`: le due tabelle nuove aggiunte all'inventario atteso.
- `test_wipe_remoto.py`: `CORPI_FISSI` ha il corpo valido di `marchio_modifica`; il ciclo sulle rotte accetta ora un corpo non JSON (il `PUT` del logo, `image/png`) e manda un corpo e un `Content-Type` fittizi; la guardia (403 della sessione limitata prima di leggere il corpo) non cambia.
- `test_prodotto_unico.py` (TV-CFG-006): la verifica «tutte le rotte GET d'azienda rispondono 200 o 422» ha una sola eccezione, il logo di un'azienda nuova (404, atteso identico nelle due aziende e verificato).
- Nessun test RLS esistente (`tests/rls`) modificato; nessun test negativo indebolito.

### Prove eseguite (locale: PostgreSQL usa e getta su localhost:54307, Python 3.12 dai lock; senza RabbitMQ)
Vedi «Esiti».

### Residui (non PASS)
| Residuo | Nota |
|---|---|
| Dove si salva il logo e chi lo legge | **In attesa della scelta del titolare** (non registrata in DECISIONI): (a) logo in `tenant_branding` invece di `tenant.logo_object_id` / API-020 di HCM-07; (b) lettura per D, A e O. Applicato il piano; se cambia, tocca migrazione 0029 e `_lettura_consentita` |
| Hub e app (righe 4 e 5 del piano) | Fatti, vedi «Hub (riga 4)» e «App Android (riga 5)». Residui sotto |
| Limiti TBD-23 | 256 KB e 1024x1024 px provvisori (`marchio.MAX_LOGO_BYTE`, `MAX_LATO_PX`; il CHECK del database ripete i 256 KB) |
| Colore | I blocchi di profilo colore sono tolti (scelta 7) |
| Limite noto | Come gli altri registri di sola aggiunta: il proprietario (DDL) può disattivare i trigger |
| Revisione indipendente DEC-26 | Da eseguire (migrazione, permessi, file caricati) |
| Grafo graphify | `graphify-out/` assente nel worktree: non aggiornato |
| App Android | **NOT_RUN** su emulatore e su telefono fisico: dopo l'accesso, intestazione con logo, uso offline, scala font 1,3 e 2,0, bersagli 48 dp, wipe e uscita sul DB cifrato vero (la tabella `marchio_azienda` e l'archivio sono provati solo con SQLite di Node, non con SQLCipher) |
| Hub: audit | Contrasto AA, navigazione da tastiera e focus della pagina non misurati con strumento (UX-TBD-12); provate nel browser solo le prove elencate in «Esiti» |
| Libreria | Nessuna libreria nuova (base64 scritto a mano; immagine come data URI) |

### Hub (riga 4)
- Intestazione (`frontend/src/App.tsx`): dopo l'accesso si legge `GET T/branding`; nella voce «Azienda» compaiono il logo (se c'è) e il nome mostrato, accanto al marchio «HCM Hub». Il logo si scarica con il client autenticato (`GET T/branding/logo`, `parseAs: blob`; la rivalidazione con ETag la fa la cache del browser, la rotta risponde `private, no-cache`) e si mostra con un object URL, rifatto solo quando cambia l'impronta e revocato al cambio e allo smontaggio (`marchio/useLogo.ts`). Altezza fissa 2 rem, larghezza massima 8 rem, fondo `--colore-superficie` per i PNG trasparenti, testo alternativo «Logo di <nome>», nessun colore per azienda (token esistenti). Senza logo, o con errore di caricamento, solo il nome, senza messaggi; se il marchio non si legge resta il nome di registro del profilo.
- Pagina «Logo e nome» (`pagine/Marchio.tsx`, voce nell'intestazione per Direzione e Amministrativo, accanto a «Cataloghi»; pezzo separato del bundle): nome mostrato (vuoto = nome di registro), anteprima, caricamento PNG con controllo locale (tipo e 256 KB, solo un aiuto), rimozione con conferma, `If-Match` = versione letta. 412 e 428: ricarica e avviso; 422: testi italiani per `logo_non_png`, `logo_danneggiato`, `logo_troppo_grande`, `logo_dimensioni`; 403: sola lettura (pulsanti nascosti) al primo rifiuto; 401: torna all'accesso. Nessun «salvato» prima della risposta; dopo ogni cambio l'intestazione si aggiorna subito. Il corpo del PUT è l'`ArrayBuffer` del file (al massimo 256 KB) con `Content-Type: image/png`.
- Modifica a un file esistente: in `src/cataloghi/api.ts` esportati `classifica`, `prova` e `Risposta` (nessun cambio di comportamento) per riusare la stessa classificazione degli esiti.

### App Android (riga 5)
- Logica pura `mobile/src/marchio/marchio-pura.ts`: `aggiornaMarchio` legge `GET T/branding` e, solo se l'impronta è nuova o manca l'immagine locale, `GET T/branding/logo`; senza rete o con risposta inattesa resta la copia locale; se l'impronta è nuova e il download fallisce (o non è un PNG) si salva il solo nome. Copia locale nel DB cifrato già esistente: migrazione 5 `marchio_azienda` (una riga per azienda: nome, impronta, PNG in base64, data), `ArchivioMarchioSqlite`. Nessun file nel filesystem, nessuna libreria nuova.
- Cablaggio in `stato.tsx`: dopo l'accesso prima si mostra la copia locale, poi il server (di nuovo quando la sessione viene verificata); la copia si cancella nel `cancellaDati` del wipe e quando la sessione passa ad `accesso` (uscita, sessione scaduta) o `wipe`. Intestazione (`schermate/IntestazioneAzienda.tsx`) come titolo di Home e a destra nell'intestazione della Coda; logo 40 dp × 96 dp max, nome fino a 2 righe, 16 sp, solo token esistenti, nome del prodotto «HCM» se non c'è nulla.
- Test modificati in modo additivo: `revoca.test.ts` (`MIGRAZIONI` ora ha 5 voci), `wipe.test.ts` (opzione `marchio` in `setup` e un test nuovo).

## Esiti

Hub (`frontend/`) e app (`mobile/`), locale, `npm ci --ignore-scripts`: `verifica-tipi` PASS in entrambi; Vitest hub 181 PASS su 181 (19 nuovi in `marchio.test.tsx`), `npm run build` PASS, Playwright (Chrome di sistema) 8 PASS su 8 (2 nuovi: due aziende con loghi diversi, sola lettura a 403); Vitest app 218 PASS su 218 (nuovi: `marchio.test.ts` e un test in `wipe.test.ts`). Android: NOT_RUN.

Prove locali (PostgreSQL usa e getta, senza RabbitMQ), non sostituiscono la CI:

| Prova | Esito |
|---|---|
| Suite backend completa | 1655 PASS, 1 FAIL, 20 SKIPPED (broker, NOT_RUN) al primo giro; il FAIL era `test_prodotto_unico` (404 del logo, corretto sopra: 5 PASS dopo la correzione) |
| Test nuovi | `test_marchio_api.py` 65 PASS (TV-CFG-005, PNG non validi, pulizia, permessi, If-Match, 304, audit, concorrenza, contratto), `test_migrazione_0029.py` 10 PASS (RLS cross-tenant col ruolo applicativo, FK composte, CHECK, trigger, sola aggiunta, inventario privilegi, downgrade su/giù/su) |
| ruff check, ruff format --check, mypy (strict, src e tests), `openapi --check` | PASS |
| `tests/harness` | 118 PASS; `scripts/check_baseline.sh` OK |
| `tests/rls` | 17 PASS (ruolo `hcm_app`) |
| Test con broker | NOT_RUN (nessun broker) |
| CI | NOT_RUN finché non c'è una PR |
