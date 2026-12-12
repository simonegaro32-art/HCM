# W-CFG-010 — record di M04

Record del pacchetto. Indice di M04: [README.md](../README.md). DoR: [01_DoR_M04.md](../01_DoR_M04.md) §3 (riga W-CFG-010). Dipende da W-CFG-002, 004, 005, 007 (PR #103, #104, #112, #111).

## W-CFG-010 — piano

REQ-CFG-010 «Onboarding guidato» (HCM-15:411; HCM-02:1297), CA-CFG-010-01, TV-CFG-010 (HCM-14:501), INT-16 (HCM-02:1846). Regola HCM-03 BR-CFG-001 (r.330). Dati HCM-07 DAT-007 r.70 (`onboarding_progress`, «prontezza ricalcolata dalle entità ufficiali»). API HCM-08 r.98-99 (`GET T/onboarding`, `POST T/onboarding/complete`, D/Dg, senza nuova approvazione del gestore). Interfaccia HCM-09 UI-CFG-01 (r.283), UX-TBD-13 (r.558). Gate G-M04 (HCM-15 r.142): il wizard completa la verifica delle risorse in M05 e il collaudo in M11.

Stato del piano (`hcm-plan`): **READY** dopo la scelta D12 del titolare (2026-12-12, «La prima»), baseline integra sul commit `170a2f0`. Decisioni: [DEC-69](../../DECISIONI.md) (minimi, approvata) e DEC-70 (regole tecniche, approvata dal titolare il 2026-12-12).

| # | Voce | Realizzazione |
|---|---|---|
| 1 | Migrazione 0030 | `onboarding_progress`, una riga per azienda creata alla prima scrittura: passo su cui riprendere (solo i passi di M04), conferma dei parametri, completamento. Date e versione dal database; conferma non annullabile; riga congelata dopo il completamento (55000); completamento solo dopo la conferma (CHECK); FK composte verso `account`; RLS FORCE con una policy; runtime SELECT e INSERT/UPDATE a colonne, nessun DELETE; downgrade fail closed con righe |
| 2 | Minimi (DEC-69, DEC-70) | Ricalcolati sotto RLS a ogni lettura e nella transazione del completamento: almeno una sede, una qualifica attiva, una prestazione attiva con revisione corrente, parametri confermati. Codici fissi `sedi_mancanti`, `qualifica_mancante`, `prestazione_mancante`, `parametri_non_confermati` |
| 3 | Rotte | `GET T/onboarding` (passi nell'ordine di UI-CFG-01 con `available`, `required`, `ready`; passo salvato; mancanti; `can_complete`; `can_confirm_parameters`; ETag = versione, 0 senza riga). `PUT T/onboarding/progress` (passo, If-Match). `POST T/onboarding/parameters/confirm` (If-Match). `POST T/onboarding/complete` (If-Match; 409 senza effetti con i minimi mancanti; già completato: risposta uguale senza scritture). Dopo il completamento ogni altra scrittura risponde 409 |
| 4 | Permessi (DEC-70) | Lettura, passo e completamento: D o A con delega di configurazione, `configurazione.azienda_sedi` su tutte le sedi (`cataloghi.scrittura_azienda_consentita`). Conferma dei parametri: solo D con `configurazione.parametri` su tutte le sedi (DEC-64). O: 403 |
| 5 | Hub (UI-CFG-01) | Pagina «Configurazione iniziale»: elenco dei passi con stato a parole (fatto, da fare, facoltativo, in arrivo), passo corrente con spiegazione, pulsante verso la pagina standard (Logo e nome, Cataloghi, Parametri della sede), conferma dei parametri in due tempi, verifica con l'elenco di cosa manca, completamento in due tempi. Si apre da sola dopo l'accesso di D o A se il server dice «non completato»; la voce in intestazione sparisce al completamento |
| 6 | Prove | TV-CFG-010 in pytest (interrompere e riprendere da una sessione nuova, avvio impedito, completamento e passaggio all'interfaccia ordinaria), minimi ricalcolati, permessi positivi e negativi, If-Match, corpo rigido, INT-16 con due aziende, migrazione 0030; Vitest della pagina e dell'hub; Playwright (L07) del percorso completo |

Perimetro di scrittura: `backend/src/hcm_backend/onboarding.py`, `main.py`, `migrations/versions/0030_onboarding.py`, `backend/tests/`, `backend/openapi.json`, `packages/api-types/`, `frontend/src/` (pagina, `onboarding/`, `App.tsx`, `Lavoro.tsx`, stile), `frontend/test/`, `docs/`.

Interfaccia (hcm-design §1): chi la usa è la Direzione (o l'Amministrativo delegato) alla scrivania, alla prima apertura dell'hub, senza urgenza; l'azione primaria di ogni passo è una sola (aprire la pagina standard, confermare i parametri, completare); dati mostrati: solo lo stato dei passi, nessun dato personale.

Rischi: completamento con i minimi tolti in parallelo (il completamento rilegge i minimi nella sua transazione, sotto lock per azienda; una disattivazione dopo il completamento non lo annulla, per scelta: il wizard è una tantum); UI che mostra il wizard a chi non può (decide il server: 403 = nessuna voce).

## W-CFG-010 — evidenze e residui

Stato: **IMPLEMENTED** (PR #113 unita con `ci-ok` verde il 2026-12-12). Verifica: **PASS** (CI verde; suite backend completa in CI dopo DEC-71).

| Prova | Esito (locale, PostgreSQL 16 usa e getta, senza RabbitMQ) |
|---|---|
| `tests/test_onboarding_api.py` (11) e `tests/test_migrazione_0030.py` (7) | 18 PASS |
| Suite backend completa | PASS in CI (PR #113, dopo il limite del job portato a 25 minuti, DEC-71) |
| Vitest hub | 194 PASS (13 nuovi in `onboarding.test.tsx`) |
| Playwright hub (Chromium locale) | 9 PASS (1 nuovo: percorso completo con ricarica della pagina) |
| Ruff, mypy, `tsc`, build della SPA, contratto OpenAPI rigenerato | OK |

Residui:
- I passi operatori, veicoli e turni (e la verifica delle risorse) arrivano in M05; con loro i minimi cresceranno (nuova migrazione per i passi ammessi in `current_step`).
- Nell'hub non c'è ancora una pagina per aggiungere sedi: il passo «Sedi» mostra solo lo stato (la prima sede viene dall'attivazione, DEC-58; `POST T/sites` esiste lato server).
- Una disattivazione di cataloghi dopo il completamento non riapre il wizard (scelta: il wizard è una tantum); i controlli ordinari restano quelli dei singoli moduli.
- L13 (prova guidata col titolare) rimandata a fine M06 con le demo.
