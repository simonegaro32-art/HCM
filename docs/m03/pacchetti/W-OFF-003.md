# W-OFF-003 — record di M03

Record del pacchetto, spostato senza modifiche da `docs/m03/README.md` il 2026-12-07. Indice di M03: [README.md](../README.md).

## W-OFF-003 — parte 1 (server): evidenze e residui (branch `claude/project-thread-20xlia`)
| Voce | Stato |
|---|---|
| Migrazione 0017: `device`, `offline_grant`, `session.device_id` (FK composte, RLS forzata, niente DELETE, trigger di immutabilità e revoca solo NULL -> valore, CHECK 24 h, controlli in INSERT su dispositivo/sessione revocati e scadenza oltre la sessione) | pytest PASS (up/down/up) |
| `POST /api/v1/me/sync/handshake`: solo O e client android; titolo scaduto mai esteso; revoca prevale su scadenza; scadenza naturale della sessione non registrata come revoca; sessione legata al primo dispositivo (altra installazione: 403) | pytest PASS |
| Revisione indipendente (DEC-26): 2 importanti e 3 minori | Corretti con test |
| Valori provvisori da confermare col titolare | Q1 24 h dall'handshake con tetto alla scadenza assoluta della sessione; Q2 solo O e client android; Q3 un titolo per ogni sede dell'O; Q4 (app) orologio indietro di oltre 2 min = scaduto; Q5 un titolo attivo per dispositivo e sede (precedenti `superseded`); Q6 dispositivo revocato: nessun titolo e sessioni legate revocate; Q7 nessuna pulizia dei titoli (TBD-13) |
| Revoca implicita: sessione revocata o `auth_revision` aumentata (anche cambio password) revocano i titoli emessi prima | Restrittivo, da confermare |
| Identità del dispositivo dichiarata dal client (`app_instance_id`), legata alla sessione al primo handshake | Residuo: nessuna attestazione del dispositivo (TBD-23) |
| `sync_cursor`, wipe, visita in corso (DEC-29), pendenti "da verificare" (DEC-30), rotta di revoca del dispositivo | W-OFF-001/002, W-SEC-007 |
| Parte 2 (app) | Vedi sezione seguente |

## W-OFF-003 — parte 2 (app): evidenze e residui
| Voce | Stato |
|---|---|
| Titolo locale per azienda+account nell'archivio sicuro; stati valido/scaduto/revocato/assente; il client non estende mai la scadenza; i grant ricevuti sostituiscono esattamente i precedenti (scadenza dall'ultimo contatto, DEC-28); sede tolta -> grant sparisce | Vitest PASS |
| Orologio: ora del server + tempo trascorso (massimo fra sistema e monotono); orologio indietro di oltre 2 min = scaduto (Q4) | Vitest PASS |
| Handshake dopo accesso, rinnovo e riconnessione; 401 -> sessione terminata con coda conservata; 403 -> "non disponibile" e titolo revocato anche su disco; 404 sul grant presentato -> scartato; rete assente -> nessun cambiamento | Vitest PASS |
| Revisione indipendente (DEC-26): 1 bloccante (grant sostituiti segnati revocati), 2 importanti, 3 minori | Corretti con test |
| Home: riga di stato del lavoro offline; nessun blocco delle funzioni | Il blocco dell'uso offline e la visita in corso (DEC-29) sono di W-OFF-001 |
| 401 sull'handshake dopo un rinnovo fallito per sola rete: la sessione termina | Restrittivo, coda conservata |
| Tempo monotono azzerato dal riavvio dell'app; listener di rete senza test (nativo); prova su emulatore della riga di stato | Residui; la CI emulatore riprova accesso, DB e coda |
