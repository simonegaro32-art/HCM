# W-CFG-003 — record di M04 (con le schermate account, residuo 1 di G-M03)

Record del pacchetto. Indice di M04: [README.md](../README.md). DoR: [01_DoR_M04.md](../01_DoR_M04.md) §3 (riga W-CFG-003) e ondata 2 (r.69: «con il residuo G-M03 delle schermate account/permessi/dispositivi e la UAT L13»).

## W-CFG-003 — piano

REQ-CFG-003 «Delega configurazione» (HCM-15:405; HCM-02:1248), CA-CFG-003-01 (HCM-02:1253), TV-CFG-003 (HCM-14:494), SV-08 (HCM-04:424), INT-15. Decisioni: DEC-32 (deleghe per sede, niente allow), DEC-33, DEC-51, DEC-64 (valori aziendali solo dalla Direzione). Residuo G-M03 n.1 (`docs/m03/G-M03_Report_Gate.md:69`): L13 UAT degli account col titolare (creazione, sospensione, recupero, TOTP sull'hub). Interfaccia: HCM-09 §8 UI-ADM-01…04 (r.279-282).

Stato del piano (`hcm-plan`): **READY**, baseline integra, nessun TBD bloccante (TBD-22 chiuso per le parti usate da DEC-36, DEC-37, DEC-53, DEC-64). Il server delle deleghe e degli account esiste già (W-SEC-001…006): questo pacchetto aggiunge le prove end-to-end della delega di configurazione sulle rotte nuove di M04 e le schermate dell'hub che mancano.

Lacuna trovata: l'hub oggi non permette il **cambio della password al primo accesso** (`Accesso.tsx`: «non ancora disponibile»), quindi la prima Direzione creata dal GP non può entrare dall'hub. Si chiude per prima.

Passi (una PR ciascuno, in quest'ordine):

| # | Passo | Contenuto |
|---|---|---|
| 1 | Accesso completo all'hub | Cambio password al primo accesso (`POST /auth/password/initial-change`), recupero password con codice azienda + email (`/auth/recovery/start` e `/complete`, DEC-37), secondo passo TOTP già presente verificato. Area «Il mio account»: cambio password (`/me/password/change`), attivazione e disattivazione TOTP (`/me/totp/setup`, `activate`, `disable`), sessioni proprie (`/me/sessions`, revoca, «esci dagli altri dispositivi»). Nessun segreto in localStorage; il segreto TOTP mostrato solo durante l'attivazione |
| 2 | W-CFG-003 server + UI-ADM-01, 02, 04 | Prove TV-CFG-003/SV-08 con PostgreSQL vero: D concede ad A la delega di configurazione sulla sede A; A modifica parametri, override, reset e dati della sede A; negati sede B, `PUT T/parameters`, `POST T/sites` (DEC-64) e la concessione di deleghe a terzi; revoca → blocco immediato anche con contesto di sede già impostato. Hub: elenco account con stati e ricerca, creazione (password temporanea mostrata una volta, DEC-53), dettaglio con sospensione, riattivazione, disattivazione, reset password e TOTP (UI-ADM-01/02); «Permessi e deleghe» solo per la Direzione: baseline del ruolo, eccezioni (solo deny, DEC-32), deleghe GDPR e configurazione per sede, revoca (UI-ADM-04) |
| 3 | UI-ADM-03 | Sessioni e dispositivi di un account: elenco, revoca, wipe solo per dispositivi di Operatori in ambito, con motivo, conferma e avviso sui dati non sincronizzati |
| 4 | L07 nel browser | Playwright (DEC-65) registrato in `project/tools-register.yaml`, job CI con Chromium preinstallato: percorsi principali dell'hub (accesso con cambio password, parametri, account) |
| 5 | L13 col titolare | Guida passo passo per provare l'hub in locale sul Mac (docker compose), con i casi: creazione, sospensione, recupero, TOTP, delega. Esito registrato dal titolare |

Perimetro di scrittura: `frontend/src/`, `frontend/test/`, `backend/tests/` (passo 2), eventuali correzioni minime del server se una schermata scopre un difetto (dichiarate), `project/tools-register.yaml` e `.github/workflows/ci.yml` (passo 4, governance DEC-20), `docs/m04/`.

Regole: `hcm-design` prevale su `ui-ux-pro-max`; il server è autoritativo; nessun dato personale oltre il necessario nelle schermate; nessuna funzione clinica.

## W-CFG-003 — evidenze e residui

Da compilare passo per passo.
