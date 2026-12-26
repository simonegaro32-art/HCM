# W-LIF-006 — record di M08 (ondata 5)

Record unico dell'ondata 5: W-LIF-006, W-HUB-004, W-HUB-017, W-APP-008, W-APP-007, W-STA-012, W-APP-006.
Piano: DoR §8 ([01_DoR_M08.md](../01_DoR_M08.md)); decisioni DEC-161…164. Server, migrazione 0063, hub e app in una sola PR.

## Che cosa cambia

L'hub ha una pagina «Avvisi» con ciò che richiede attenzione in tutte le sedi di chi la guarda. Il menu dice quanti sono da leggere e quanti urgenti. Più visite ferme per lo stesso motivo fanno un avviso solo. Leggere un avviso non lo chiude: si chiude quando il problema è sistemato. Le visite non fatte e le segnalazioni degli operatori le chiude una persona.

L'app ha un centro avvisi: visita nuova, tolta, spostata, annullata, modificata o riaperta, istruzioni cambiate, ritardo, esito delle registrazioni controllate. Dall'avviso si apre la visita. Il nome del paziente non c'è mai.

Dall'app l'operatore segnala un imprevisto o la fine anticipata del turno, anche senza rete. Con la fine anticipata risulta assente fino alla fine del turno: l'ufficio vede le visite che restano e le proposte per sistemarle. Nessuna visita cambia da sola.

Il profilo mostra qualifiche, sede di adesso, trasferimenti e turni del mese.

## Evidenze

| Parte | Dove si prova |
|---|---|
| Avvisi: nascita, chiusura, sedi, permessi, gravità | `backend/tests/test_notifiche_api.py` |
| Imprevisti, fine turno, profilo e turni | `backend/tests/test_segnalazioni_api.py` |
| Database: isolamento, privilegi, ritorno indietro | `backend/tests/test_migrazione_0063.py`, `test_isolamento_inventario.py` |
| Hub | `frontend/test/unit/avvisi.test.tsx`, `frontend/test/browser/hub.spec.ts` |
| App | `mobile/test/avvisi.test.ts`; sull'emulatore `scripts/ci/android_emulatore.sh` |

NOT_RUN: caratteri ingranditi 1,3 e 2,0; verifica completa del contrasto; prova guidata con il titolare (L13).

## Revisioni

Quattro revisioni prima della PR, 28 rilievi. Tutti corretti o dichiarati fra i residui.

- Sicurezza e dati (DEC-26): 9. Il più grave: per un guasto passeggero una fine turno valida poteva essere rifiutata per sempre.
- `/code-review high`: 5. Per esempio, una qualifica tolta oggi restava nel profilo fino a mezzanotte.
- `silent-failure-hunter`: 7. Per esempio, una fine turno arrivata tardi non segna le visite, e l'ufficio non lo sapeva.
- `pr-test-analyzer`: 7. Aggiunte le prove mancanti.

Non fatte: `code-reviewer` a sé (coperto da `/code-review high`), `type-design-analyzer`, `comment-analyzer`, `/security-review` a sé (coperta dalla revisione DEC-26).

## Residui

- con l'app chiusa il telefono non suona: serve un fornitore esterno, scelta del titolare (TBD-23); nessun SMS né email;
- le visite fra l'ora in cui l'operatore ha smesso e l'ora in cui la sede lo ha saputo non vengono segnate: l'avviso mostra le due ore;
- le visite di quell'operatore in altre sedi diventano «non fattibili» con il loro avviso, ma le alternative si cercano solo nella sede del turno;
- se una fine turno arriva tardi, senza turno o da un accesso revocato, le visite le controlla l'ufficio;
- nell'app si vedono i turni del mese in corso, non di quelli dopo;
- se intanto l'operatore lavora in un'altra sede, l'avviso di una visita tolta si legge ma la visita non si apre;
- 24 ore, 14 giorni, 30 secondi, 15 minuti, i limiti di 200 e 100 avvisi e gli elenchi dei motivi sono provvisori;
- avvisi e note delle segnalazioni non entrano ancora nella conservazione e nell'esportazione dei dati personali, come le altre note.
