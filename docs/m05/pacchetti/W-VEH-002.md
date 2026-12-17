# W-VEH-002 — record di M05

## W-VEH-002 — piano

Data 2026-12-12, commit di partenza `79b1875` (branch `claude/project-thread-5c5jy0`), baseline 1.1 integra. Esito `hcm-plan`: **READY**, nessun TBD bloccante (TBD-14/18/19 non bloccanti: intervalli dei mezzi e GPS servono a W-VEH-001/007, M07). Scelta del titolare D7 = DEC-74 (targa facoltativa, motivi provvisori). Parte server in questa PR; pagina hub (UI-RES-06/07) nella PR successiva.

```yaml
stato: READY
work_key: W-VEH-002
requisiti: [REQ-VEH-002]
accettazione: [CA-VEH-002-01]
riferimenti: [HCM-02:315-320, HCM-03:79 BR-VEH-001, HCM-04:94 PER-031, HCM-07:136-149 §8 e DAT-011, HCM-07:184 §9.2, HCM-08:122-125, HCM-09:171-172 UI-RES-06/07, HCM-14:363 TV-VEH-002 GX-VEH-002, DoR M05 §2 e §4.2 D7, DEC-74]
perimetro_scrittura: ["backend/src/hcm_backend/migrations/versions/0033_veicoli.py", "backend/src/hcm_backend/veicoli.py", "backend/src/hcm_backend/main.py", "backend/tests/", "backend/openapi.json", "packages/api-types/schema.d.ts", "docs/m05/", "docs/DECISIONI.md"]
prove_previste: [TV-VEH-002, GX-VEH-002, CA-VEH-002-01, INT-16, L12]
tbd_bloccanti: []
rischi: ["indisponibilita retroattive che riscrivono il passato", "veicolo visibile o assegnabile da un'altra sede o azienda", "targhe in audit, log o errori", "regola SQL di disponibilita diversa dall'oracolo usato poi da W-VEH-001"]
piano:
  - "0033: vehicle (codice unico e immutabile, targa facoltativa normalizzata e unica se presente, sede immutabile, stato, version), vehicle_unavailability (tstzrange [inizio, fine) con fine facoltativa, motivo chiuso, fine anticipata e annullamento per trigger, nessuna esclusione), vehicle_event di sola aggiunta; RLS FORCE, FK composte, privilegi a colonne, downgrade fail closed"
  - "veicoli.disponibile: oracolo puro (attivo e nessun blocco non annullato sovrapposto); stessa regola in SQL nel GET S/vehicles con finestra from/to e filtro available"
  - "rotte S/vehicles (GET, POST), S/vehicles/{id} (GET, PATCH con If-Match), S/vehicles/{id}/unavailability (GET, POST senza If-Match), .../{uid}/end; permesso operativo.risorse.gestire (PER-031)"
  - "prove: migrazione, API (TV-VEH-002 con estremi semiaperti e confronto con l'oracolo, ciclo di vita dei blocchi, INT-16, L12)"
```

### Scelte dell'agente

- Il veicolo resta della sede di nascita (HCM-07:140, «sede non intercambiabile»): niente trasferimenti di veicoli; da un'altra sede o azienda è come inesistente (404 uniforme).
- Un'indisponibilità si registra **senza `If-Match`** e senza guardare le visite (UI-RES-07: il fatto reale non si blocca); impatti, conflitti e scenari arrivano con W-VEH-008 e M06. Le indisponibilità possono sovrapporsi fra loro (HCM-07:184: non sono impegni).
- Inizio passato = da adesso (motivo di audit `inizio_da_adesso`), come il trasferimento diretto: nessuna indisponibilità retroattiva; il trigger rifiuta un inizio oltre 5 minuti nel passato.
- Fine facoltativa (guasto senza fine nota); si chiude con `end`. `end` prima dell'inizio annulla (o accorcia se si indica una fine dopo l'inizio), dopo l'inizio chiude adesso o alla fine indicata, mai nel passato. Si può ripetere finché il blocco non è concluso o annullato (la fine scende soltanto), e un blocco accorciato si può ancora annullare prima dell'inizio (rilievo 3 della revisione). Gli istanti di fine anticipata e annullamento li fissa il database.
- Finestra del calendario al più 62 giorni (`GET S/vehicles`), elenco dei blocchi di un veicolo al più 120 giorni (default da -30 a +90 giorni): limiti di sanità.
- Nessun campo assicurativo, di scadenza o di compatibilità (REQ-VEH-002).

## W-VEH-002 — evidenze e residui

Implementazione: IMPLEMENTED (server PR #122, unita il 2026-12-12 con `ci-ok` verde; hub nella PR successiva).

| Prova | Esito |
|---|---|
| `ruff check`, `ruff format --check`, `mypy` | PASS |
| `python -m hcm_backend.openapi --check openapi.json` (dopo `--write`), `npm run genera-tipi` | PASS |
| `tests/test_migrazione_0033.py` (9 prove: schema, RLS positivo/negativo/senza contesto, FK composte, codice e targa, periodi, fine anticipata e annullamento, eventi di sola aggiunta, privilegi, downgrade fail closed) | PASS |
| `tests/test_veicoli_api.py` (8 prove: TV-VEH-002/GX-VEH-002, oracolo, non attivo, targa normalizzata e facoltativa, ciclo di vita dei blocchi, INT-16, L12) | PASS |
| Suite completa del backend (locale) | 2 prove d'architettura di sede da aggiornare con le nuove rotte (corrette); `test_worker` in errore per un database di prova rimasto da una sessione interrotta (ambiente locale, non il codice) |
| Revisione DEC-26 (`domain-architect`) | Eseguita: nessun rilievo bloccante; 3 maggiori e 5 minori, tutti corretti (sotto) |
| CI (`ci-ok`) PR #122 | PASS |

### Residui

- Impatti su visite confermate, conflitti e scenari quando si blocca un veicolo già prenotato: W-VEH-008 (prova con visite reali in M06).
- Rientro e preparazione (`vehicle_operational_event`, sorgente `rientro`): W-VEH-007 con DEC-75.
- Motivi di indisponibilità provvisori: da confermare in blocco col titolare.

### Revisione DEC-26

Revisore `domain-architect` (sola lettura) sul diff da `79b1875`. Verificati senza rilievi: RLS e FK composte, privilegi a colonne, sede e codice immutabili, 404 uniforme, permesso e TOCTOU, concorrenza, invarianti dei trigger, downgrade, coerenza oracolo-SQL, assenza di codice e targa dai canali. Rilievi e correzioni:

1. (maggiore) 404 uniforme su `/end` fuori sede e fuori azienda non provato: aggiunto al ciclo INT-16, più il caso "veicolo proprio con blocco di un'altra sede o azienda".
2. (maggiore) 403 su tutte le rotte e audit delle negazioni non provati: Amministrativo con deny e Operatore provati su tutte e 7 le rotte, 14 righe di audit `negato`.
3. (maggiore) fine anticipata possibile una sola volta: ora ripetibile verso il basso finché il blocco non è concluso o annullato; un blocco accorciato resta annullabile prima dell'inizio (trigger e servizio; vincolo `un_esito` tolto). Scelta tecnica dell'agente, nessun cambio di requisito.
4. (minore) rifiuto del trigger via API: prova con l'orologio dell'app un'ora indietro, risposta 409 e nessuna riga.
5. (minore) altri `IntegrityError` su creazione e modifica: ora 409 `stato_cambiato`, mai 500.
6. (minore) audit della fine con il bersaglio sbagliato: ora il veicolo, con la chiave di permesso.
7. (minore) istanti di fine anticipata e annullamento scelti dal chiamante: ora li fissa il trigger con `now()`.
8. (minore) evento legato a un blocco di un altro veicolo: FK composta `(tenant_id, vehicle_id, unavailability_id)`.

## W-VEH-002 — pagina hub (UI-RES-06/07)

Pagina «Veicoli» (`frontend/src/veicoli/`, `frontend/src/pagine/Veicoli.tsx`, voce di menu in `App.tsx`): calendario settimanale della sede (una riga per veicolo, fermi nei giorni, navigazione tra settimane, filtro per stato), nuovo veicolo (codice e targa facoltativa), dettaglio con targa e stato (`If-Match`), registrazione di un fermo, chiusura anticipata o annullamento, storico. Fuso della sede per giorni e orari; messaggi d'esito solo dopo la risposta del server.

| Prova | Esito |
|---|---|
| `frontend/test/unit/veicoli.test.tsx` (9 prove, orologio finto) | PASS (locale) |
| Revisione del codice (`code-reviewer`) | Eseguita: 5 rilievi, tutti corretti (focus sul titolo, `aria-describedby`, messaggio dalla risposta, `setPiu(false)` al ricaricamento, `.catch` sull'annullamento) |
| CI (`ci-ok`) | NOT_RUN fino alla PR |
