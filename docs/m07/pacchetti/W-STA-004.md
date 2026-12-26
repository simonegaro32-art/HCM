# W-STA-004 — record di M07 (ondata 6)

Record unico dell'ondata 6: W-STA-004, W-STA-010, W-VEH-005, W-OPT-014, W-HUB-034, più la parte rimasta di W-HUB-005 (UA-04) e di W-TER-002.
Piano: DoR §9 ([01_DoR_M07.md](../01_DoR_M07.md)); decisioni DEC-136…140. Server, migrazione 0058 e hub in una sola PR.

## Che cosa cambia

Quando una persona manca o un mezzo si guasta, lo si registra e il sistema elenca subito le visite colpite. Per rimetterle in piedi propone fino a tre scenari da confrontare. Uno scenario si conferma tutto insieme, oppure non cambia nulla.

Se una visita comincia o finisce tardi, il sistema dice quali visite dopo ne risentono. Il giorno prima e la mattina ricontrolla da solo il programma e prepara le proposte.

Se per un'urgenza non c'è posto, prova anche a spostare le visite di un altro giro.

Nessuna visita confermata cambia senza la conferma di una persona.

## Evidenze

| W | Dove si prova |
|---|---|
| W-STA-004, W-STA-010, W-HUB-005, W-TER-002 | `backend/tests/test_scenari.py` (regole), `test_scenari_api.py`, `test_migrazione_0058.py` |
| W-VEH-005 | `backend/tests/test_veicoli_api.py`, `test_scenari_api.py` |
| W-OPT-014 | `backend/tests/test_ritardi_giro_api.py` |
| W-HUB-034 | `backend/tests/test_controlli_api.py` |
| Hub | `frontend/test/unit/scenari.test.tsx`, `veicoli.test.tsx`, `urgenze.test.tsx`; `frontend/test/browser/hub.spec.ts` (scenari a confronto solo con la tastiera) |

Prove già esistenti adeguate: il tick ora accoda anche i controlli, quindi `test_riesame_api.py` conta i soli riesami dove serve e aggiorna un totale; gli elenchi di motivi e privilegi delle migrazioni 0033 e 0056 tengono conto della 0058.

## Revisioni

DA_COMPLETARE

## Residui

- il riesame automatico non usa la riorganizzazione per le urgenze;
- gli orari previsti valgono per il giro com'è: se il giro si riscrive si perdono e il ritardo va segnalato di nuovo;
- una nuova segnalazione ricalcola gli orari delle visite successive, anche quelli segnalati a parte per loro;
- il conflitto di una visita già conclusa resta aperto, tranne quando si conferma uno scenario del suo giro;
- una visita con un ritardo già approvato non si sposta con gli scenari: si usa la modifica assistita;
- i ritardi li inserisce chi lavora nell'hub: le segnalazioni e gli avvisi agli operatori sono di M08;
- valori provvisori: 20 visite per ricerca, 12 giri liberabili, 4 ore di vicinanza, 12 ore di scarto;
- tempi di viaggio finti (DEC-88, TBD-25).
