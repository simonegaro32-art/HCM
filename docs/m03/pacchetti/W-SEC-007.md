# W-SEC-007 — record di M03

Record del pacchetto, spostato senza modifiche da `docs/m03/README.md` il 2026-12-07. Indice di M03: [README.md](../README.md).

## W-SEC-007 — parte 1 (server): evidenze e residui
| Voce | Stato |
|---|---|
| Migrazione 0018: stato della cancellazione remota su `device` (richiesta, consegna, conferma con esito e numero di attività trattenute), un passo alla volta da NULL a valore anche su un dispositivo revocato; il resto della riga revocata resta congelato | pytest PASS (up/down/up, negativi) |
| `GET .../accounts/{id}/devices` e `POST .../devices/{id}/revoke` per D/A (chiave `sessioni.ordinari.gestire`, PER-012; solo dispositivi di operatori; A solo dentro il proprio ambito; mai `app_instance_id`); la revoca chiude sessioni e titoli e avvisa i WebSocket | pytest PASS |
| Revisione indipendente (DEC-26) | OK; R1-R3 bassi corretti |
| Decisioni del titolare per la parte 2 | DEC-43 (sessioni limitate al solo wipe), DEC-44 (attività non inviate tenute cifrate "da verificare"), DEC-45 (`expo-local-authentication`) |
| Rotta di wipe, consegna nell'handshake, conferma | Parte 2 server, sotto |
| App (esecuzione wipe, blocco schermo) | Parte 2 app |
| Schermate dell'hub per i dispositivi (UI-ADM-03) | M04 |

## W-SEC-007 — parte 2 (server): evidenze e residui
| Voce | Stato |
|---|---|
| `POST .../accounts/{a}/devices/{d}/wipe` per D/A (chiave `dispositivo.wipe` su ogni sede dell'operatore, corpo `{reason_code, unsynced_risk_acknowledged: true}`); revoca dispositivo e titoli, non le sessioni (DEC-43); idempotente, non annullabile | pytest PASS |
| Sessione limitata: controllo unico in `identita.carica_attore`; ogni rotta non pubblica tranne handshake e wipe-ack risponde 403 `dispositivo_in_cancellazione` (enumerazione da OpenAPI), anche con corpo non valido; WebSocket rifiutato o chiuso con frame `device_wipe_requested` | pytest PASS |
| Handshake con campo `wipe`, prima consegna registrata; `POST /api/v1/me/sync/wipe-ack` (`completo` / `parziale_pendenti` con `pending_count`), alla conferma chiude le sessioni legate | pytest PASS |
| Audit: `dispositivi.account.wipe`, `offline.wipe_delivered`, `offline.wipe_ack`, negazioni `sessione.limitata_negata` (al più una per sessione al minuto per replica); solo codici e UUID | pytest PASS |
| Concorrenza wipe / primo handshake (barriera, 5 ripetizioni); revoca dopo wipe chiude anche le sessioni limitate | pytest PASS |
| Revisione indipendente (DEC-26) | 2 importanti, 4 minori: R1 (500 su corpo non valido) corretto; R3, R5 corretti; R2, R4, R6 sotto |
| W1. Dispositivo già cancellato e confermato non era più cancellabile se riusato con la stessa installazione (vincolo `device_istanza_key` di 0017) | Risolto con DEC-46, migrazione 0019 (indice unico parziale sulle righe attive; nuova riga al primo handshake dopo la conferma); pytest PASS |
| W2. Una sessione non ancora legata (prima del suo handshake) non è limitata; lo diventa al primo handshake | Residuo dichiarato |
| W3. `reason_code` libero entro `^[a-z][a-z_]{2,39}$` (anche nella revoca): meglio un elenco chiuso di motivi | CHIUSO con W-SEC-012: elenco chiuso (provvisorio) su revoca e wipe |
| W4. Se la risposta del wipe-ack si perde, il telefono riceve 401 e deve rifare accesso e handshake (`wipe=null`; dal DEC-46 `device_revoked=false`, nuova riga attiva, e la ripetizione del wipe-ack resta 200 idempotente) | Da gestire nell'app (parte 2 app) |
| Test con broker (`HCM_BROKER_URL`): diffusione del frame wipe fra repliche | NOT_RUN in locale |
| W5. Revisione indipendente di DEC-46 | OK, nessun bloccante; rilievi bassi sotto |
| W6. Il wipe-ack ripetuto risponde con la riga confermata dell'installazione anche se la sessione è legata alla riga nuova (nessuna scrittura, nessun accesso fra account) | Scelta voluta per l'idempotenza; da rivedere se si preferisce 409 |
| W7. Dopo un riuso reale il downgrade di 0019 fallisce di proposito: il rollback richiede una decisione del titolare | Da scrivere nel runbook di rilascio (M12) |
| W8. Elenco dispositivi con `LIMIT 100` senza paginazione: con molti riusi le righe vecchie possono non comparire | Paginazione con le schermate dell'hub (M04) |
| W9. Prove mancanti: titolo della riga vecchia presentato sulla riga nuova; concorrenza wipe-ack / primo handshake della nuova sessione | CHIUSO con W-SEC-012: `backend/tests/test_wipe_riuso_installazione.py` (pytest PASS) |

## W-SEC-007 — parte app: evidenze e residui
| Voce | Stato |
|---|---|
| Esecutore del wipe (DEC-44, DEC-47): voci non inviate marcate `da_verificare` e tenute cifrate, anche quelle in conflitto (regola unica `contaNelWipe`); cancellati titoli offline e marcature di revoca di tutti gli account del telefono (indice `hcm.ambiti.v1`), operazione aperta e preferenze; conservati `app_instance_id` e chiave del DB; ack `completo`/`parziale_pendenti` con ritentativi (1 s, 3 s); credenziali cancellate solo dopo l'ack o un 401 | Vitest PASS |
| Ripresa: flag persistente `in_corso` / `da_confermare` / `ack_perso`; lettura del flag in errore = `in_corso` (fail closed); `ack_perso` si chiude al primo handshake riuscito con `wipe=null` (anche con `device_revoked=false`, DEC-46) e non vale mai come pulizia già fatta | Vitest PASS |
| 403 `dispositivo_in_cancellazione` su qualsiasi rotta → handshake e wipe; frame WS `device_wipe_requested` → rinnovo + handshake senza logout | Vitest PASS (client WS non ancora presente nell'app) |
| Blocco schermo con `expo-local-authentication` 58.0.3 (DEC-45), registrata in `project/dependencies.toml` | Vitest PASS; registro, licenze e audit conformi |
| Revisione indipendente (DEC-26) | 1 bloccante, 4 importanti, 3 minori: tutti corretti; I2 deciso dal titolare (DEC-47) |
| A1. Senza blocco schermo l'app non apre l'area dati e mostra come impostarlo (il DoR non lo dice) | Valore provvisorio da confermare prima di G-M03 |
| A2. Ack con 409: niente ritentativo, schermata "riprova", credenziali tenute | Valore provvisorio |
| A3. Client WebSocket assente nell'app: `suFrameWs` pronto e provato, da collegare con la schermata di lavoro | M04/M06 |
| A4. Prova su telefono reale (SecureStore, Keystore, `getEnrolledLevelAsync`) e con backend reale | NOT_RUN (emulatore CI: solo accesso) |
| A5. Se il processo muore dopo la pulizia ma prima di salvare `ack_perso`, il wipe non risulta confermato | Innocuo: il server riconsegna il wipe al prossimo handshake |
