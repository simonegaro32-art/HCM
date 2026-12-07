# W-OFF-001 — record di M03

Record del pacchetto, spostato senza modifiche da `docs/m03/README.md` il 2026-12-07. Indice di M03: [README.md](../README.md).

## W-OFF-001 — evidenze e residui (app)
| Voce | Stato |
|---|---|
| Porta offline (`porta-offline-pura.ts`): nuove operazioni solo con titolo valido; con titolo scaduto si chiude solo l'operazione aperta (DEC-29), marcata `dopo_scadenza` con il grant dell'apertura; mai cancellazioni per scadenza | Vitest PASS |
| Operazione aperta (segnaposto della visita, migrazione locale 3): una per account, atomica con la voce in coda (transazione SQLite), sopravvive al riavvio | Vitest PASS (archivio in memoria); SQLite reale solo su emulatore |
| Coda protetta: cifrata e per account (W-APP-011); con titolo non valido si vedono solo i conteggi; nessun invio senza handshake riuscito e titolo salvato | Vitest PASS |
| Revisione indipendente (DEC-26): 3 importanti, 5 minori | Corretti con test |
| Valori provvisori da confermare col titolare | V1 nuova operazione solo con titolo valido anche online; V2 chiusura entro 2 h dalla scadenza (**DEC-41**, confermato dal titolare); V3 con revoca la chiusura è negata e l'operazione resta "da verificare"; V4 nessun invio senza handshake riuscito; V5 coda solo conteggi con titolo non valido |
| Visita reale, ricezione e revisione amministrativa dei pendenti "dopo scadenza", blocco dei dati scaricati in cache | M06 |
| Canale di consegna dei pendenti dopo una revoca (V6, API-018 TBD) | Da decidere col titolare con W-SEC-007 / M06 |
