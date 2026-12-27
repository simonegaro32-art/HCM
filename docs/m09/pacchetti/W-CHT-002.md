# W-CHT-002 — record di M09 (ondata 1)

Record unico dell'ondata 1: W-CHT-001, W-CHT-002, W-CHT-008, W-CHT-009, W-CHT-014, W-CHT-016, W-CHT-017, W-CHT-018, W-CHT-019.
Piano: DoR §4 ([01_DoR_M09.md](../01_DoR_M09.md)); decisioni DEC-171…174. Server, migrazione 0065, hub e app in una sola PR.

## Che cosa cambia

L'hub ha la pagina «Messaggi», con accanto il numero di quelli da leggere. L'ufficio sceglie un operatore e decide prima chi leggerà: tutto l'ufficio della sede, oppure solo loro due. Ogni messaggio porta il nome di chi l'ha scritto. Una volta inviato non si cambia e non si cancella.

L'app ha la voce «Chat». L'operatore scrive all'ufficio della sede in cui lavora adesso o a una persona sola. Senza rete il messaggio resta sul telefono, si vede che è in attesa, e parte da solo con l'ora in cui era stato scritto. Se la sede non lo accetta l'app lo dice.

Durante un trasferimento si vedono solo i messaggi della sede di adesso; al ritorno quelli di prima si ritrovano. Dai messaggi non si telefona, e nessun messaggio è legato a una visita.

## Evidenze

| Parte | Dove si prova |
|---|---|
| Chi legge, invio, trasferimento, assenza, accesso chiuso, permessi | `backend/tests/test_messaggi_api.py` |
| Database: isolamento, privilegi, niente modifiche o cancellazioni, ritorno indietro | `backend/tests/test_migrazione_0065.py`, `test_isolamento_inventario.py` |
| Nessuna telefonia | `backend/tests/test_messaggi_senza_telefonia.py` |
| Hub | `frontend/test/unit/messaggi.test.tsx`, `frontend/test/browser/hub.spec.ts` |
| App | `mobile/test/messaggi.test.ts`; sull'emulatore `scripts/ci/android_emulatore.sh` |

NOT_RUN: caratteri ingranditi 1,3 e 2,0 nell'app; verifica completa del contrasto; prova guidata con il titolare (L13, a fine fase).

## Revisioni

- `/code-review high`: 11 rilievi, tutti corretti. I più seri: rispondendo dall'hub si poteva nascondere, e segnare letto, un messaggio appena arrivato; cambiando pagina un nuovo tentativo faceva un doppione; l'ufficio poteva scrivere a chi non ha il permesso di leggere.
- `domain-architect` (DEC-26): 8 rilievi, 7 corretti. Resta il n. 8: vedi «Da confermare».
- `silent-failure-hunter`: 8 rilievi, tutti corretti. I più seri: un invio non riuscito mentre si guardava altro non si vedeva; i messaggi più vecchi di una pagina restavano «da leggere» per sempre.
- `pr-test-analyzer`: 10 rilievi, 8 corretti. Restano due prove, nei residui.
- Controllo di sicurezza sul diff, fatto dall'autore con la guida di `/security-review`: nessuna vulnerabilità trovata. Non è una revisione indipendente: quella è di `domain-architect`.

## Da confermare con la firma di G-M09

DEC-172 (chi legge i messaggi) e DEC-173 (due rotte diverse da HCM-08 §9) sono scelte dell'agente su delega. Riguardano il trattamento dei dati: vanno mostrate al titolare in modo esplicito, prima dei dati reali.

## Residui

- le conversazioni individuali di una persona dell'ufficio andata via non le rilegge nessun altro: decide il titolare (TBD-22);
- i messaggi non entrano ancora nella conservazione e nell'esportazione dei dati personali: da chiudere in M10, prima dei dati reali;
- ad app chiusa non arriva nessuna notifica (TBD-23); hub e app rileggono a intervalli, senza collegamento sempre aperto;
- il testo che non è partito si ricorda finché l'hub resta aperto; se si lascia la pagina «Messaggi» l'avviso si vede quando ci si torna;
- con più di 200 conversazioni quelle di chi non lavora più nella sede, già lette, non si raggiungono dall'elenco: ricerca nell'ondata 5;
- un operatore a cui si toglie il permesso smette di vedere i messaggi; se glielo si ridà, l'app se ne accorge entro 10 minuti;
- prove da aggiungere: cancellazione da remoto con copie dei messaggi (oggi la prova usa una visita, e la cancellazione svuota tutta la tabella); sull'emulatore, conteggio in sede di una sola copia del messaggio;
- 2000 caratteri, 50 messaggi, 200 conversazioni, 30 giorni e i tempi di rilettura sono provvisori.
