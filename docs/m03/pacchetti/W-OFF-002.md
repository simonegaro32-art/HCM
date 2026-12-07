# W-OFF-002 — record di M03

Record del pacchetto, spostato senza modifiche da `docs/m03/README.md` il 2026-12-07. Indice di M03: [README.md](../README.md).

## W-OFF-002 — evidenze e residui
| Voce | Stato |
|---|---|
| Server: 8 prove di revoca alla riconnessione (sessione revocata, account sospeso, permessi ridotti, cambio password, sede tolta, dispositivo revocato, azienda disattivata da fixture, cross-tenant): handshake rifiutato o titolo `revocato`, nessun titolo nuovo, dati server intatti (solo colonne di revoca da NULL a un motivo) | pytest PASS |
| App: handshake prima di ogni invio; revoca applicata alla riconnessione; voci mai cancellate; scritture della coda condizionate allo stato; marcatura in sospeso persistente | Vitest PASS |
| Regola "opzione A" (**DEC-42**, scelta del titolare 2026-12-07): il telefono marca `da_verificare` solo con `device_revoked`; con 401/403/titolo revocato le voci restano in attesa e partono dopo un nuovo accesso valido; la classificazione "da verificare" delle revoche vere la fa il server alla ricezione | Approvata; canale di ricezione e revisione amministrativa: M06 (V6) |
| DEC-30 | Realizzata solo in parte: nessun canale di consegna dei pendenti dopo revoca |
| Rotta di disattivazione dell'azienda (simulata via SQL) e revoca amministrativa del dispositivo | M04 / W-SEC-007 |
| Reinstallazione dopo dispositivo revocato: nuovo `app_instance_id`, nuovi titoli | Da trattare in W-SEC-007 |
