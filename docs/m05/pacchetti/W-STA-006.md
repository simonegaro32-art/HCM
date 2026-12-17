# W-STA-006 — record di M05

## Piano

Data 2026-12-17, dopo W-STA-016/014 (PR #130), baseline 1.1 integra. Esito `hcm-plan`: **READY**. TBD-05 non bloccante per lo sviluppo con valori provvisori (non si chiude qui). D15 = DEC-81, scelta consigliata con la delega di piena autonomia del titolare del 2026-12-17.

```yaml
stato: READY
work_key: W-STA-006
requisiti: [REQ-STA-006]
accettazione: [CA-STA-006-01]
riferimenti: [HCM-02:236-241, HCM-03:57-58 BR-RES-003/004, HCM-03:163 BR-URG-004, HCM-04:92 PER-029, HCM-07:122-132 DAT-010, HCM-14:352 TV-STA-006, DoR M05 r.69 e r.112 (D15)]
perimetro_scrittura: ["backend/src/hcm_backend/migrations/versions/0040_sforamenti.py", "backend/src/hcm_backend/sforamenti.py", "backend/src/hcm_backend/main.py", "backend/openapi.json", "packages/api-types/schema.d.ts", "backend/tests/", "frontend/src/operatori/", "frontend/test/unit/", "docs/"]
prove_previste: [CA-STA-006-01 (parte reale), migrazione 0040, INT-16, idempotenza in parallelo]
tbd_bloccanti: []
rischi: ["tempo effettivo alterato o cancellato", "sforamento attribuito alla sede sbagliata (trasferimenti)", "oracolo fra sedi o aziende", "dati clinici in testo libero", "doppioni da invii ripetuti"]
```

Design (hcm-design §1): utente Amministrativo alla scrivania, dopo il fatto; unica azione «Registra sforamento»; dati minimi (giorno, ora reale, motivo da elenco, nessuna nota).

## Cosa copre

- Parte reale di CA-STA-006-01: lo sforamento si registra coi tempi effettivi (mai alterati, registro di sola aggiunta) e il conflitto col turno in vigore si segnala e si fotografa nella riga (`oltre_turno` con fine prevista e minuti, `nessun_turno`). Nessun turno o visita cambia (BR-RES-004).
- Parte «rifiutare una nuova visita che termina dopo il turno includendo ritorno»: validatore puro di W-STA-016 (`rientro_oltre_turno`), senza deroghe. Uso sulle visite: M06.
- Hub: sezione «Sforamenti del turno» nel dettaglio operatore (anche dalla sede di destinazione di un trasferimento), con modulo e tabella. L'id dell'invio resta lo stesso finché l'invio non riesce.

## Revisione DEC-26 (domain-architect)

Esito: 1 bloccante, 3 maggiori, 8 minori.

| Rilievo | Correzione |
|---|---|
| B1 DEC-81 mancante; TBD-05 aperto | DEC-81 registrata con valori provvisori; dichiarato che codici e deduplica non chiudono TBD-05 |
| M1 nessuna prova per l'operatore trasferito | Test: destinazione registra e legge (201/200), origine con giorno tutto trasferito 404, trasferimento annullato 404 |
| M2 sforamento attribuito alla sede anche quando l'operatore lavorava per un'altra | 422 `fuori_dalla_sede` se il fine lavoro non cade in un intervallo effettivo della sede; test |
| M3 nessuna rettifica | Limite dichiarato in DEC-81: rettifica per aggiunta con l'app in M08 |
| m1 UUID del client come target nelle negazioni | Target `None` prima della verifica dell'operatore |
| m2 IntegrityError residuo = 500 | Convertito in 409 `stato_cambiato` |
| m3 idempotenza dopo le finestre | Ricerca per `client_event_id` subito dopo il lock |
| m4 «prima del turno» con codice fuorviante | Nuovo codice `prima_del_turno`; pausa e lacuna come sforamento scritte in DEC-81 |
| m5 trigger permissivo | Il trigger verifica fine prevista = fine di un segmento di lavoro della revisione, minuti = ceil, `nessun_turno` senza segmenti di lavoro; test |
| m6 deduplica solo per id | Limite in DEC-81 (TBD-05) |
| m7 lacune di test | Aggiunti: turno di altro giorno, limiti 72 e 36 ore, stesso id da altra sede 409, tre invii paralleli con lo stesso id = un fatto |
| m8 elenco e trasferimenti passati | Documentato nel modulo e in DEC-81 |

## Evidenze

- Locale con PostgreSQL 16: `test_migrazione_0040.py` 4, `test_sforamenti_api.py` 6, `test_isolamento_inventario.py`, `test_migrazione_0038/0039.py`, `test_openapi.py`, `test_tenant_ast.py` passate; ruff, mypy, OpenAPI rigenerato.
- Hub: Vitest 288 passate (1 nuova), tsc e build ok, Playwright 12 passate.
- CI: NOT_RUN fino a `ci-ok`. Verifica del CA intero: parziale fino a M06 (visite).
