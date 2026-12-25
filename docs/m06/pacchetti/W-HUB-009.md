# W-HUB-009 — record di M06 (ondata 5)

Record unico dell'ondata 5: W-HUB-009, W-HUB-003, W-REQ-009, W-HUB-005, W-HUB-030.

## W-HUB-009 — piano

DoR §9 ([01_DoR_M06.md](../01_DoR_M06.md)); decisione DEC-105. Tutto nella PR #151: la PR1 (server) e la PR2 (hub) della DoR
sono state unite in una sola (stesso contratto, una sola esecuzione della CI).

| Parte | Contenuto |
|---|---|
| Server | Migrazione 0050; anteprima e conferma della modifica di una visita o dell'assegnazione a mano di un'occorrenza; cambio di veicolo nel turno approvato; `address_changed` |
| Hub | Pannello «Modifica assistita» (`frontend/src/richieste/Modifica.tsx`), aperto da «Occorrenze» della richiesta («Modifica», «Aggiorna il domicilio», «Cambia a mano») e da «Conflitti operativi» («Modifica la visita», «Usa questo rimedio») |

## W-HUB-009 — evidenze e residui

| W | Dove si prova |
|---|---|
| W-HUB-009 | `backend/tests/test_modifiche_api.py` (operatore non qualificato negato, compatibile confermato); `frontend/test/unit/modifica.test.tsx` |
| W-HUB-003 | `test_modifiche_api.py` (mezzo occupato dopo l'anteprima); `modifica.test.tsx` (effetti, alternative, conferma esplicita); `frontend/test/browser/hub.spec.ts` (dal rimedio alla conferma, da tastiera) |
| W-REQ-009 | `test_modifiche_api.py` (durata più lunga, verifica col paziente); `modifica.test.tsx` (consenso legato all'orario e alla durata proposti) |
| W-HUB-005 | `test_modifiche_api.py` (nessun comando massivo: una visita per volta) |
| W-HUB-030 | `test_modifiche_api.py` (domicilio cambiato, visita invariata); `modifica.test.tsx` (avviso e «Aggiorna il domicilio») |

Migrazione 0050: `backend/tests/test_migrazione_0050.py`.

Revisioni DEC-26: server 0 bloccanti, 3 maggiori; hub 0 bloccanti, 5 maggiori (consenso riusato dopo un cambio di orario,
anteprima vecchia confermabile, lavoro del collega riportato indietro, pannello smontabile durante l'invio, esito ignoto detto
come certo). Tutti corretti con test. `code-reviewer` su tutto il diff: server senza rilievi, hub 1 maggiore e 3 minori (squadra di
due persone cambiata insieme a un collega, esito incerto azzerato troppo presto, ricerca che chiude il pannello, consenso dopo
aver tolto il domicilio nuovo), corretti; la ricerca che chiude il pannello non ha un test dedicato.

Residui:
- cancellazione con motivo e prestazioni extra su una visita confermata: ondata 6 (W-HUB-008), quindi CA-REQ-009-01 è coperta solo per il cambio di durata;
- proposta che tocca più visite per un'assenza: M07, quindi CA-HUB-005-01 è coperta solo per il divieto di azioni massive;
- spostamento a un'altra data (DEC-99 p.5) e visita già in corso (M08): non ammessi;
- due cambi dello stesso veicolo nello stesso turno: la pagina li fa approvare uno per uno, il contratto identifica solo la coppia operatore e veicolo;
- conservazione delle anteprime scadute: TBD-11/12;
- hub contro il backend reale, contrasto AA e audit WCAG delle schermate nuove: NOT_RUN (UX-TBD-12).
