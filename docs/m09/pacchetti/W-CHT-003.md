# W-CHT-003 — record di M09 (ondata 4)

Record unico dell'ondata 4: W-CHT-003 e la parte allegati di W-CHT-010.
Piano: DoR §7 ([01_DoR_M09.md](../01_DoR_M09.md)); decisioni DEC-181…184. Server, migrazione 0068, hub, app e demo in una sola PR (#171).

## Che cosa cambia

Nei messaggi e negli annunci si allegano foto (JPG, PNG), PDF, documenti Word e fogli Excel: al massimo cinque file da 10 MB. Ogni file passa il controllo antivirus prima di partire; se è infetto non si manda e non si apre. Dalle foto si tolgono posizione, ora e telefono.

Nell'app si scatta una foto, si sceglie dalla raccolta o si prende un documento, anche senza rete: partono prima i file, poi il messaggio. Un file che non passa non ferma gli altri messaggi, e l'app dice perché. I file degli annunci arrivano da soli e si aprono senza rete; quelli dei messaggi restano dopo la prima apertura. Sul telefono stanno cifrati, fino a 50 MB.

Un file si apre solo se in quel momento si può leggere il messaggio o l'annuncio che lo contiene. I file stanno sul nostro server: nessun servizio esterno e nessun costo. Nessuna visita cambia.

## Evidenze

| Parte | Dove si prova |
|---|---|
| Caricamento, antivirus, invio ripetuto, permessi, apertura, limiti, pulizia | `backend/tests/test_allegati_messaggi_api.py` |
| Formati, dati nascosti, file rotti, macro, archivi che esplodono | `backend/tests/test_formati_file.py` |
| Database: isolamento, privilegi, contenuto immutabile, ritorno indietro | `backend/tests/test_migrazione_0068.py`, `test_isolamento_inventario.py` |
| Hub | `frontend/test/unit/allegati.test.tsx`, `frontend/test/browser/hub.spec.ts` |
| Hub con server, archivio e antivirus veri (demo) | `frontend/test/reale/allegati.spec.ts` |
| App: coda, caricamento, spazio, permesso tolto, cancellazione | `mobile/test/file.test.ts` |

NOT_RUN: schermate degli allegati sull'emulatore e su un telefono vero (fotocamera, raccolta, apertura con altre app); caratteri ingranditi 1,3 e 2,0; verifica completa del contrasto; prova guidata con il titolare (L13, a fine fase).

## Revisioni

- `/code-review high`: 7 rilievi, tutti corretti. I più seri: una foto costruita apposta occupava il server a lungo; con l'archivio fermo il server diceva «file mancante» e il telefono lo avrebbe rimandato da capo; un caricamento senza rete nell'hub restava «in corso» per sempre.
- `domain-architect` (DEC-26, sicurezza e dati): nessun bloccante, 3 rilievi corretti. Con 20 file mai inviati una persona poteva restare bloccata per sempre; tolto il permesso, il telefono apriva ancora le copie già scaricate; con due invii insieme restava una copia inutile in quarantena. Nessuna lettura possibile fra aziende o sedi.
- `silent-failure-hunter`: 8 rilievi, 7 corretti. I più seri: con 50 MB di annunci già presenti il file più nuovo si riscaricava ogni 30 secondi; un file bloccato fermava anche quelli dei messaggi dopo e l'app diceva che mancava la rete. Resta il caso della foto persa se Android chiude l'app, nei residui.
- Le lacune di prova segnalate dalle due revisioni sono chiuse. `pr-test-analyzer` non è stato eseguito a parte.
- CI: la prima esecuzione ha trovato che senza archivio dei file il server rispondeva «servizio non disponibile» prima di guardare i permessi: ora guarda prima i permessi. Corretto anche un difetto della demo, presente anche su `main`: fra le 7 e le 9 le visite di prova dell'app non si creavano. Provata a 19 orari diversi, dalle 1 alle 21.

## Da confermare con la firma di G-M09

- DEC-181: formati, 5 file e 10 MB; niente audio, video e vecchi formati Word ed Excel.
- DEC-182: file mai inviati cancellati dopo 24 ore; quelli inviati restano finché non c'è una durata di conservazione.
- DEC-184: chi apre un documento con un'altra app può lasciarne lì una copia, che HCM non può cancellare.

## Residui

- limiti provvisori: 5 file, 10 MB, 20 in attesa, 24 ore, 50 MB sul telefono, 5 minuti prima di rimandare un file non passato;
- la pulizia delle 24 ore parte quando qualcuno in azienda carica o apre un file: se nessuno lo fa, i file mai inviati restano, non raggiungibili, fino ad allora;
- se Android chiude l'app mentre è aperta la fotocamera, la foto e il testo non ancora inviato si perdono, senza avviso;
- la fotocamera dall'app chiede Android 10 o più recente; prima si può scegliere una foto già fatta;
- un documento che il telefono indica solo con un numero prende come nome il giorno e l'ora;
- un file mandato da sé, una volta arrivato alla sede, si riapre con la rete;
- conservazione ed esportazione dei file in M10 (TBD-11, TBD-13);
- il server di prova dell'emulatore non ha archivio dei file: lì gli allegati non si provano.
