---
name: hcm-plan
description: Prepara un piano implementativo HCM da una chiave W o REQ senza scrivere codice. Usare all'inizio di ogni task.
---

# hcm-plan

Input: una o più chiavi W/REQ, la milestone e la revisione baseline. Output: piano + checklist DoR. **Non scrivere codice.**

1. Annota commit corrente (`git rev-parse --short HEAD`) e conferma che l'hook di avvio ha riportato baseline OK.
   Se la baseline risulta ALTERATA: stato BLOCKED.
2. Per ogni ID: `scripts/hcm_find_id.py <ID> --def` (requisito e CA in HCM-02, riga HCM-13, W in HCM-15).
3. Controlla in HCM-12 lo stato delle decisioni citate e i TBD collegati (`scripts/hcm_find_id.py TBD-xx --def`).
4. Leggi solo le sezioni tecniche pertinenti e registra i riferimenti `file:riga`.
5. Verifica il gate: prima di H0 sono ammessi solo harness, CI e fixture sintetiche, non codice applicativo.
6. Elenca: prerequisiti, perimetro di scrittura (file/cartelle), contratti, prove (ID HCM-14), rischi tenant/sicurezza.
7. Se manca un prerequisito sostanziale o un TBD è bloccante: restituisci `BLOCKED` con motivazione e fermati.
8. Fissa il **limite d'uso** del W (DEC-23): solo dentro l'abbonamento Claude, mai crediti extra o servizi a consumo.
   Valori predefiniti: al massimo 5 run CI per PR e 3 tentativi di correzione dello stesso controllo fallito; poi fermati,
   registra lo stato reale in `HANDOFF.md` e chiedi al titolare. Se la sessione segnala il limite dell'abbonamento,
   fermati al checkpoint (stato IN_PROGRESS), senza alternative a pagamento.
9. Altrimenti restituisci `READY`, il piano numerato e la checklist DoR. Per analisi ampie delega a `domain-architect`.

Formato di uscita:

```yaml
stato: READY | BLOCKED
work_key: W-...
requisiti: [REQ-...]
accettazione: [CA-...]
riferimenti: [file:riga]
perimetro_scrittura: []
prove_previste: []
tbd_bloccanti: []
rischi: []
limite_uso: {run_ci_max: 5, tentativi_correzione_max: 3, crediti_extra: vietati}
piano: []
```
