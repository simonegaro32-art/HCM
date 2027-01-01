# W-CHT-020 — record di M09 (ondata 5)

Record unico dell'ondata 5: W-CHT-020 e la parte archivio di W-CHT-007.
Piano: DoR §8 ([01_DoR_M09.md](../01_DoR_M09.md)); decisioni DEC-185…188. Server, migrazione 0069, lettore dei file, hub, app e demo in una sola PR.

## Che cosa cambia

In «Messaggi» l'ufficio cerca nell'archivio di messaggi e annunci: per parole, operatore, periodo, tipo di allegato e urgenza. Le parole si trovano nei testi, nei nomi dei file e dentro PDF, Word, Excel, foto e scansioni. Da un risultato si leggono i messaggi vicini, si apre il file o la conversazione.

L'operatore cerca dalla Chat dell'app, con la rete, nelle sue conversazioni e negli annunci della sede.

Si trova solo ciò che si può già leggere. Le conversazioni a due restano dei due, anche per la Direzione. Il riconoscimento delle scansioni può sbagliare: la pagina lo dice, e dice anche quanti file non ha potuto guardare. Nessun servizio esterno e nessun costo.

## Evidenze

| Parte | Dove si prova |
|---|---|
| Ricerca, filtri, permessi, sedi e aziende diverse, pagine, parole mai nei registri | `backend/tests/test_ricerca_comunicazioni_api.py` |
| Lettura vera di PDF, scansioni, foto, Word ed Excel; file guasti o ostili; limiti; niente rete né credenziali | `backend/tests/test_testo_file.py`, con i programmi obbligatori in CI; in CI `scripts/ci/lettore_smoke.py` dentro l'immagine del lettore |
| Lettore: tentativi, archivio fermo, due lettori insieme, file tolto | `backend/tests/test_lettura_file.py` |
| Database: parole senza accenti, forma dell'indice, annunci immutabili, andata e ritorno | `backend/tests/test_migrazione_0069.py` |
| Hub | `frontend/test/unit/archivio.test.tsx`, `frontend/test/browser/hub.spec.ts` |
| Hub e telefono con server, archivio, antivirus e lettore veri (demo) | `frontend/test/reale/allegati.spec.ts` |
| App | `mobile/test/ricerca.test.ts` |

NOT_RUN: schermata di ricerca su emulatore o telefono vero; caratteri ingranditi 1,3 e 2,0; verifica completa del contrasto; qualità del riconoscimento su documenti veri; tempi con anni di messaggi; prova guidata con il titolare (L13, a fine fase).

## Revisioni

- `/code-review high`: 4 rilievi, tutti corretti. I più seri: in un foglio Excel con molti numeri non si trovavano le parole; la ricerca non diceva che alcuni file erano stati letti solo in parte; un file che l'archivio non riusciva a dare fermava la lettura di tutti gli altri.
- `domain-architect` (DEC-26, sicurezza e dati): nessun bloccante e nessuna lettura possibile fra aziende, sedi o conversazioni a due. 9 rilievi, 8 corretti: i programmi che aprono i file ora sono senza rete, Word ed Excel compresi, e in CI le loro prove non si possono saltare; un annuncio scaduto si riconosce nei risultati. Resta il filtro «Operatore» dell'hub, nei residui.
- `/security-review` (fatta dall'agente principale, senza subagent): nessun rilievo alto o medio.
- `silent-failure-hunter`: 11 rilievi. Il più serio: un guasto del lettore faceva risultare illeggibile per sempre un file buono; ora si riprova. Corretti gli altri, tranne le immagini dentro i documenti e il nuovo tentativo a mano sui file non leggibili: nei residui, e la pagina dice che le immagini dentro un documento non si leggono.
- Le prove hanno trovato che archiviare un annuncio dava errore con la nuova colonna calcolata: corretto nella migrazione 0069.
- CI: nel primo giro è caduta una prova vecchia del centro avvisi (`operatore.spec.ts`), che cercava il menu senza il numero degli urgenti e lo aspettava meno dei 30 secondi con cui si aggiorna. Causa dedotta dal codice; corretta la prova, non il prodotto.
- `pr-test-analyzer` non eseguito a parte: le lacune di prova segnalate dalle altre revisioni sono chiuse.

## Da confermare con la firma di G-M09

- DEC-186: l'ufficio ritrova un file anche per quello che c'è scritto dentro, se può già aprirlo.
- DEC-187: limiti di lettura e riconoscimento automatico delle scansioni.

## Residui

- limiti provvisori: 25 risultati per pagina, 8 parole, 150.000 caratteri, 200 pagine, 20 pagine scansionate, 5 minuti a file, 3 tentativi, 5 file per azienda a ogni giro;
- le immagini dentro un documento Word o Excel non si leggono, e nemmeno quelle in una pagina di PDF che ha già del testo;
- un file che non si è riusciti a leggere non si riprova da solo;
- si trovano gli inizi delle parole, non le parti in mezzo né i sinonimi;
- la ricerca scorre i messaggi della sede: con molti anni di archivio andrà misurata (M11);
- una demo creata prima di M08 non ha il lettore: la ricerca lì guarda testi e nomi dei file;
- nell'hub il filtro «Operatore» elenca gli operatori a cui si può scrivere e quelli delle conversazioni caricate (al più 200): di chi è uscito da tempo si trovano i messaggi per parole e periodo, non per nome;
- conservazione ed esportazione in M10 (TBD-11, TBD-13).
