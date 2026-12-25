# W-VIS-001 — record di M06 (ondata 4)

Record unico dell'ondata 4: W-VIS-001, W-VIS-002, W-LIF-003, W-LIF-004, W-LIF-005.

## W-VIS-001 — piano

DoR §8 ([01_DoR_M06.md](../01_DoR_M06.md)); decisioni DEC-96, DEC-100…104.

| PR | Contenuto |
|---|---|
| #147 | Piano dell'ondata nella DoR, DEC-100…102 |
| #148 | Migrazione 0049: fattibilità corrente, conflitti operativi, esiti e contatore del riesame |
| #149 | Rivalutazione dopo gli eventi, conflitti, rimedi in anteprima, verifica (DEC-103) |
| PR3 | Riesame periodico, alternative, scadenze (DEC-104) e hub: pagina «Conflitti operativi» (UI-VIS-11), motivi, scadenze, fattibilità e «Riesamina» nel dettaglio della richiesta |

La PR3 e la PR4 della DoR §8.6 sono state unite in una sola PR (stesso contratto, una sola esecuzione della CI).

## W-VIS-001 — evidenze e residui

| W | Dove si prova |
|---|---|
| W-VIS-001 | `backend/tests/test_conflitti_api.py` (import, turno manuale, sospensione, parametro): la visita resta confermata e viene segnalata |
| W-VIS-002 | `test_conflitti_api.py` (fermo del mezzo, alternative, ritorno); `frontend/test/unit/conflitti.test.tsx` |
| W-LIF-003 | `backend/tests/test_riesame_api.py`: due orari possibili, due proposte; al più tre disponibili; nessuna conferma automatica |
| W-LIF-004 | `test_riesame_api.py`: pendente senza risorse con motivo visibile, poi di nuovo proponibile |
| W-LIF-005 | `test_riesame_api.py`: scadenza a rischio e superata, chiusura alla conferma |

Revisioni DEC-26: PR2 e PR3 corrette (nella PR3 1 bloccante, poi 2 maggiori nella seconda lettura, tutti con test dedicato).

Residui:
- i rimedi sono solo anteprime: si applicano con lo modifica assistita (ondata 5);
- quando la ricerca dei rimedi si ferma al tetto di 5 secondi il contratto non lo dice (la pagina parla di «questo controllo»);
- visite lontane oltre i 90 secondi di lavoro, corsa fra scadenza e conferma (si sana al ciclo dopo), conservazione di `tec_job` e degli esiti: DEC-104;
- con il worker fermo il programmatore ripubblica gli stessi job ogni 10 minuti (duplicati innocui);
- contrasto AA e audit WCAG delle schermate nuove: NOT_RUN (UX-TBD-12).
