# W-APP-011 — record di M03

Record del pacchetto, spostato senza modifiche da `docs/m03/README.md` il 2026-12-07. Indice di M03: [README.md](../README.md).

## W-APP-011 — evidenze e residui (branch `claude/project-thread-20xlia`)
| Voce | Stato |
|---|---|
| Accesso nell'app (codice azienda + username + password, TOTP), riavvio con refresh valido senza password, 401 -> Accesso con coda conservata, rete assente -> sessione presente non verificata | Vitest PASS |
| Coda locale legata all'account (migrazione locale 2; voci di altri account e precedenti non lette né inviate) | Vitest PASS |
| Biometria facoltativa con `expo-secure-store` (`requireAuthentication`), nessuna libreria nuova; fail closed, orologio di sistema + monotono, generazione contro le corse | Vitest PASS; prompt reale NOT_RUN |
| Permessi di posizione bloccati in `app.json` + test statico | PASS |
| Scelte provvisorie da confermare col titolare | P1 biometria spenta per default; P2 sblocco a freddo e dopo 5 min in background (blocco locale, la sessione non si chiude); P3 logout impedito con pendenti, consentito con soli conflitti; P4 coda per account; P5 fallimento biometrico -> accesso completo |
| Prova su emulatore in CI con accesso vero a un server di prova (scelta del titolare 2026-12-07): accesso, DB cifrato, sessione e coda dopo il riavvio | PASS (android-build) |
| Prompt biometrico reale, permesso biometrico nel manifest finale, `performance.now` in background su Android | NOT_RUN (TBD-23) |
| Cambio iniziale della password nell'app | Residuo: solo avviso, si fa dall'hub |
| Voci della coda create prima della migrazione locale 2 (senza account) | Restano cifrate e invisibili: decidere migrazione o pulizia con dati veri |
