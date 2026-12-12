# W-STA-001 — record di M05

## W-STA-001 — piano

Data 2026-12-12, commit di partenza `f926a5a`, baseline 1.1 integrità OK. Esito `hcm-plan`: **READY** sulle opzioni consigliate D0-D6 (DoR §4.1, scheda inviata al titolare; se cambia una scelta si corregge prima del merge).

```yaml
stato: READY
work_key: W-STA-001
requisiti: [REQ-STA-001]
accettazione: [CA-STA-001-01]
riferimenti: [HCM-02:201-206, HCM-03:55 BR-RES-001, HCM-07:118-134 DAT-010, HCM-07:81, HCM-08:110-118 API-008, HCM-09:160-164 UI-RES-01/02, HCM-14:558 GX-STA-001, HCM-13:354]
perimetro_scrittura: [backend/src/hcm_backend/ (migrazione 0031, operatori.py, idoneita, main.py, cataloghi.py dipendenze, account.py collegamento), backend/tests/, packages/ (OpenAPI), frontend/ (UI-RES-01/02 e focus GP, PR separata), docs/m05/]
prove_previste: [TV-STA-001, GX-STA-001, L02-L03 idoneità, L04 migrazione e inventario isolamento, INT-16 due aziende due sedi, L05 OpenAPI --check, L07 hub, L12 nomi assenti da log/audit/outbox/errori]
tbd_bloccanti: []
rischi: [dati personali degli operatori, collegamento account tra aziende, enumerazione codici, qualifica disattivata ancora assegnabile, ambito per sede (W-STA-002)]
```

Piano: DoR §5 (`docs/m05/01_DoR_M05.md`). Due PR, una alla volta: (1) server, migrazione, idoneità e test, con `backend-data` e revisione DEC-26 di `domain-architect`; (2) hub UI-RES-01/02 e correzione della trappola del focus nel riquadro credenziali del GP, con `frontend-mobile` e `hcm-design`.

## W-STA-001 — evidenze e residui

Parte SERVER (PR 1 di 2), branch `claude/w-sta-001-operatori`, sulle scelte provvisorie D1, D2, D5, D6 della DoR (se il titolare ne cambia una, si corregge prima del merge). Implementazione: IMPLEMENTED lato server; la parte hub (UI-RES-01/02 e focus del riquadro GP) e **NOT_STARTED** (PR 2, `frontend-mobile` e `hcm-design`). Revisione indipendente DEC-26 di `domain-architect`: **NOT_RUN** (da fare sul diff prima della PR).

### Cosa c'e

- Migrazione `0031_operatori`: `operator`, `operator_qualification`, `operator_event` (sola aggiunta), `account.operator_id`; RLS ENABLE + FORCE con policy unica USING e WITH CHECK; FK composte; privilegi a colonne (REVOKE ALL poi GRANT; niente DELETE); downgrade fail closed con righe (provato).
- `operatori.py` e rotte `GET/POST S/operators`, `GET/PATCH S/operators/{id}` (If-Match), `PUT S/operators/{id}/qualifications`; permesso PER-029 sulla sede del percorso; 404 uniforme fuori ambito; 409 uniforme sul codice duplicato (senza maiuscole); omonimi segnalati (solo UUID della stessa sede) e mai uniti; codice e sede principale immutabili.
- Account (D1): collegamento di un account Operatore esistente della stessa azienda, o creazione nella stessa transazione con `ServizioAccount.crea_in` (estratto da `crea`, stesse regole e stesso audit, password temporanea DEC-53 mostrata una volta); operatore senza account ammesso.
- `idoneita.py` (funzioni pure): qualifiche attive a una data (estremo finale escluso), idoneita al ruolo e alla prestazione, copertura dei posti per accoppiamento massimo (GX-STA-001). `GET S/operators?service_id=&on=` la applica alla revisione corrente.
- Cataloghi: `used_by_operators` (solo il numero degli operatori con associazione aperta) nelle voci delle qualifiche; nuova assegnazione di una qualifica disattivata rifiutata in API (422 `qualifica_non_disponibile`) e dal trigger del database (23514).
- Contratto `backend/openapi.json` e `packages/api-types/schema.d.ts` rigenerati con gli script del repo (`--write`, `npm run genera-tipi`).

### Prove (ambiente locale: PostgreSQL 16.15 usa e getta su porta 5455, ruoli non superutente e senza BYPASSRLS, dipendenze dal lockfile con Python 3.12)

| Prova | Esito |
|---|---|
| `ruff check backend`, `ruff format --check backend` | PASS |
| `mypy` (202 file) | PASS |
| `python -m hcm_backend.openapi --check openapi.json` | PASS |
| `npm run genera-tipi` (tipi allineati al contratto) | PASS (schema.d.ts rigenerato nel commit) |
| `tests/test_idoneita.py` (L02-L03: confini delle date, CA-STA-001-01, GX-STA-001, ordine indifferente, 300 istanze casuali contro ricerca esaustiva) | PASS |
| `tests/test_migrazione_0031.py` (L04: RLS FORCE, privilegi, cross-tenant col ruolo applicativo, FK composte, vincoli, eventi di sola aggiunta, `account.operator_id`, downgrade rifiutato con righe e pulito senza, nuovo upgrade) | PASS |
| `tests/test_operatori_api.py` (TV-STA-001, INT-16 con due aziende e due sedi: D, A, A con deny, O negato; If-Match, 404/409 uniformi, omonimi, account nella stessa transazione, rollback, L12 nomi assenti da log, audit, eventi, outbox, job ed errori) | PASS (11 prove) |
| `tests/test_isolamento_inventario.py` (aggiunte le tre tabelle), `tests/test_sede_architettura.py` (aggiunte le nuove rotte `S` all'elenco esatto), `tests/test_tenant_ast.py` | PASS |
| Migrazioni 0006-0030 e restanti test del backend (1.700 prove circa) | PASS, senza broker |
| Prove con broker RabbitMQ (`HCM_BROKER_URL`) | NOT_RUN (20 SKIPPED: nessun broker locale; fa fede la CI) |
| `scripts/check_baseline.sh`, `tests/harness` | PASS |
| Revisione DEC-26 di `domain-architect`, CI (`ci-ok`) | NOT_RUN |

Cambi ai test esistenti (nessuno indebolito): versione di testa 0030 -> 0031 negli asserti di molte prove di migrazione; elenco `ATTESE` dell'inventario di isolamento e elenco esatto delle rotte `S`.

### Scelte da far rivedere

1. `operator_event` ha colonne tipizzate (stato, motivo, guida, account collegato, qualifiche aggiunte e tolte): niente testo libero; il motivo di non attivita e un codice fisso (stesso formato dei motivi degli account), catalogo dei codici da confermare come API-TBD-01.
2. Le qualifiche valgono per **date** `[valid_from, valid_to)` nel fuso della sede (non per istante); `PUT` sostituisce l'insieme e chiude le tolte con la data di oggi.
3. Il collegamento account-operatore avviene solo alla creazione e non si cambia (trigger); sganciare o ricollegare un account richiede una migrazione futura.
4. Gli omonimi sono segnalati solo se nella **stessa sede** (gli omonimi di un'altra sede non si rivelano: isolamento per sede).
5. `GET S/operators?service_id=` filtra gli operatori attivi che coprono almeno un ruolo della revisione corrente; la copertura completa dei posti e la sola funzione pura (uso reale in M06).
6. Per creare l'account nella stessa operazione servono PER-029 **e** `account.ordinari.gestire` sulle sedi coinvolte; senza il secondo, solo la creazione senza account.

### Residui

- Hub UI-RES-01/02 e correzione della trappola del focus del riquadro credenziali del GP (PR 2).
- Ambito dell'operatore per sede e trasferimenti (W-STA-002): fino ad allora un operatore e visibile solo dalla sede principale.
- Sospensione o disattivazione dell'account non tocca l'operatore e viceversa; impatti su visite e piano (HCM-08 «cambi che impattano piano evidenziati»): M06.
- Prestazioni e visite reali: la proposta con visite vere resta residuo M06 (DoR §1.2 punto 10).
- Anonimizzazione/cancellazione dell'account (`cancellazione_account.py`) non considera ancora `operator_id`; i nomi dell'operatore non rientrano nelle esportazioni privacy: da trattare con le regole di conservazione (TBD-11/12).
- Il passo `operatori` dell'onboarding resta «in arrivo» (ondata 6, D19).
