# W-SEC-012 — record di M03

Record del pacchetto, spostato senza modifiche da `docs/m03/README.md` il 2026-12-07. Indice di M03: [README.md](../README.md).

## W-SEC-012 — evidenze e residui (branch `w-sec-012`)
REQ-SEC-012, CA-SEC-012-01, TV-SEC-012 (HCM-14:487), HCM-04 §8.3, HCM-10 INF-024. Migrazione 0020 (nessuna tabella nuova).

| Voce | Stato |
|---|---|
| Migrazione 0020: il CHECK `security_alert_rule_code_check` ammette anche `export_anomalo` e `dispositivo_intervento`; downgrade come 0013 (CHECK precedente NOT VALID, righe conservate, privilegi e RLS invariati); up/down/up con righe | pytest PASS (`test_migrazione_0020.py`) |
| `export_anomalo` (media): almeno 3 esportazioni consentite (azione che inizia con `avvisi.PREFISSO_EXPORT` = `privacy.export`) dello stesso attore in 60 minuti, valutate in `avvisi.valuta` nella stessa transazione dell'audit; soggetto = attore; raggruppamento per ora come le altre regole; NESSUNA sospensione né blocco (account, sessioni e titoli intatti) | pytest PASS: 2 no, 3 sì, 4a aumenta `occurrences`; fuori finestra, negati, altre azioni e altri attori non contano |
| `dispositivo_intervento`: revoca (informativa) e wipe (media) del dispositivo di un operatore; soggetto = operatore; sede come le altre regole; revoca e wipe hanno gruppi distinti (la gravità del wipe non si perde dietro l'avviso della revoca); la seconda richiesta idempotente non scrive né audit né avviso | pytest PASS |
| Negazioni (A fuori sede, O): audit di negazione, nessun avviso; A e O non leggono `/security/alerts` (403); D vede gli avvisi | pytest PASS |
| Isolamento: eventi e avvisi di B non contano per A, D di A non vede avvisi di B, il ruolo applicativo con contesto di A non legge righe di B; D con mandato parziale vede solo avvisi della propria sede, quelli senza sede solo D piena | pytest PASS (ruolo applicativo reale) |
| Nessun dato personale (username, nome, email) in avvisi, audit e log | pytest PASS |
| W3 chiuso: `reason_code` di revoca e wipe del dispositivo è `Literal` chiuso (`dispositivo_perso`, `dispositivo_rubato`, `compromissione_sospetta`, `cessazione_uso`); fuori elenco = 422. Ordine: 401 (dipendenza) -> 422 (corpo) -> 403/404 (ruolo e ambito, nel servizio): un O con motivo fuori elenco riceve 422 e nessun audit di negazione. `MotivoStato` e reset TOTP invariati. OpenAPI e `packages/api-types/schema.d.ts` rigenerati, `tsc` PASS; `mobile/` e `frontend/` non usano questi campi | pytest PASS |
| W9 chiuso (DEC-46): titolo della riga vecchia presentato sulla riga nuova = 404 uniforme (`titolo_non_disponibile`), nessun titolo legato, nessuna riga creata (la transazione si annulla), riga vecchia invariata; concorrenza conferma wipe / primo handshake della sessione nuova (barriera, 5 ripetizioni): mai due righe attive, convergenza in ogni ordine | pytest PASS |
| V1. Valori PROVVISORI da confermare dal titolare prima di G-M03 (TBD-22): soglia 3 e finestra 60 minuti dell'export; gravità media (export, wipe) e informativa (revoca); elenco dei quattro `reason_code` | Da confermare |
| R1. Il fallimento della scrittura dell'avviso annulla l'azione (fail closed, stessa transazione dell'audit): se fallisce la scrittura, il wipe non si registra | Scelta voluta, residuo dichiarato |
| R2. Raggruppamento per ora: un'esportazione anomala a cavallo dell'ora può dare due avvisi | Residuo dichiarato |
| R2b. Conteggio dell'export senza serializzazione: due esportazioni concorrenti possono vedere entrambe 2 e l'avviso arriva alla successiva | CHIUSO con W-SEC-011: `pg_advisory_xact_lock` per attore prima di contare e scrivere (`privacy_export.py`); prova con barriera in `backend/tests/test_privacy_delegata.py` (senza il lock il test fallisce: avviso mancato) |
| R3. L'esportazione è solo simulata (eventi scritti col registro): le rotte `privacy.export*` arrivano con W-SEC-011, che deve usare `avvisi.PREFISSO_EXPORT` | CHIUSO con W-SEC-011: `POST .../privacy/exports` scrive `privacy.export.account` (prefisso `avvisi.PREFISSO_EXPORT`); l'alert `export_anomalo` scatta con tre esportazioni reali |
| R4. "O segnala dispositivo perso" non ha rotta (M04/M06): oggi interviene solo D o A | Residuo |
| R5. Il downgrade di 0020 seguito da quello di 0013 e dalla risalita di 0013 fallisce se esistono avvisi delle regole nuove (il CHECK validato di 0013 non le ammette): le righe sono prova e non si cancellano | Residuo dichiarato (runbook M12) |
| R6. Un `grant_id` di un'altra riga presentato nel primo handshake dopo il riuso fa fallire l'intero handshake (404): l'app, che cancella i titoli col wipe, non lo presenta | Residuo dichiarato |
| Revisione indipendente (DEC-26) | NOT_RUN |
