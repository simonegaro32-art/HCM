# W-VEH-003 — record di M05

Record unico per **W-VEH-003** (equipaggi dinamici) e **W-VEH-004** (stabilità del mezzo nel turno): stessa regola pura, `backend/src/hcm_backend/equipaggi.py`.

## Piano

Data 2026-12-17, dopo W-VEH-001, baseline 1.1 integra. Esito `hcm-plan`: **READY**, nessun TBD bloccante (TBD-14 risolto per l'oracolo con D16 provvisoria). Scelte dell'agente con la delega del titolare: DEC-84.

```yaml
stato: READY
work_key: [W-VEH-003, W-VEH-004]
requisiti: [REQ-VEH-003, REQ-VEH-004]
accettazione: [CA-VEH-003-01, CA-VEH-004-01]
riferimenti: [HCM-02:329-341, HCM-03:80-81 BR-VEH-002/003, HCM-03:125 BR-TIM-004, HCM-03:371 SC-03-04, HCM-06:143 MAT-009, HCM-07:168, HCM-07:176, HCM-13:372-373, HCM-14:365-366, DoR M05 r.72-73 e r.113 (D16)]
perimetro_scrittura: ["backend/src/hcm_backend/equipaggi.py", "backend/tests/test_equipaggi.py", "docs/"]
prove_previste: [TV-VEH-003 (dominio), TV-VEH-004 (dominio)]
tbd_bloccanti: []
rischi: ["scambio di equipaggio sul territorio accettato", "presenza parziale di un professionista", "cambio mezzo senza approvazione", "doppio uso del mezzo in un blocco a più persone"]
```

## Cosa copre

- **W-VEH-003**: blocchi con equipaggio fisso dalla sede alla sede; scambio o prelievo sul territorio rifiutato (`ricomposizione_fuori_sede`); persona o mezzo in due blocchi sovrapposti (`sovrapposizione`); visita congiunta con equipaggio comune o mezzi sincronizzati: presenza per tutta la visita, arrivi entro 15 minuti (D16), rientro in sede di ogni mezzo.
- **W-VEH-004**: cambio mezzo fuori sede mai consentito; in sede con il mezzo disponibile solo dopo approvazione; nel turno di un operatore un mezzo diverso senza cambio approvato è segnalato.
- **Residuo M06:** blocchi veri del piano (`route_block`), validatore della proposta, evento `cambio autorizzato` in `vehicle_operational_event` e approvazione dall'hub. Nessuna API nuova in M05.

## Evidenze

- `/code-review` (medium) sul diff: 5 rilievi, tutti corretti (approvazione legata al mezzo approvato, cambio solo in sede anche in `verifica_turno`, un solo turno per chiamata dichiarato, arrivo unico nello stesso blocco, blocchi indicizzati per id dentro la funzione).
- `tests/test_equipaggi.py`: 9 passate. ruff e mypy puliti.
- CI: NOT_RUN fino a `ci-ok`.
