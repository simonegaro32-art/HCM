# W-CHT-010 — record di M09 (ondata 3)

Record unico dell'ondata 3: W-CHT-010 (senza allegati), W-CHT-011, W-CHT-012 e la parte annunci di W-CHT-014.
Piano: DoR §6 ([01_DoR_M09.md](../01_DoR_M09.md)); decisioni DEC-178…180. Server, migrazione 0067, hub e app in una sola PR.

## Che cosa cambia

L'ufficio pubblica un annuncio per tutti gli operatori che lavorano adesso nella sede. Può indicare l'ultimo giorno in cui vale: poi l'annuncio passa da solo in archivio. Si archivia anche a mano. Un annuncio pubblicato non si modifica: per correggerlo se ne pubblica un altro.

Nell'app gli annunci stanno in cima alla sezione «Chat» e il numero accanto a «Chat» li conta. Quelli attivi si leggono interi anche senza rete; l'archivio solo con la rete. Non si risponde e non si conferma niente.

La sede vede chi ha aperto un annuncio e quando, anche se il telefono era senza rete. Di chi non l'ha aperto vede solo il numero. Hub e app dicono che «aperto» non vuol dire «capito». Chi cambia sede legge gli annunci di quella nuova, e quelli di prima si tolgono dal telefono. Nessuna visita cambia.

## Evidenze

| Parte | Dove si prova |
|---|---|
| Pubblicazione, invio ripetuto, limite, aperture, scadenza, archivio, trasferimento, permessi | `backend/tests/test_annunci_api.py` |
| Database: isolamento, privilegi, contenuto immutabile, ritorno indietro | `backend/tests/test_migrazione_0067.py`, `test_isolamento_inventario.py` |
| Hub | `frontend/test/unit/annunci.test.tsx`, `frontend/test/browser/hub.spec.ts` |
| App | `mobile/test/annunci.test.ts`; sull'emulatore `scripts/ci/android_emulatore.sh`, fino all'apertura arrivata nel database |

NOT_RUN: caratteri ingranditi 1,3 e 2,0 nell'app; verifica completa del contrasto; prova guidata con il titolare (L13, a fine fase).
CA-CHT-010-01 è provato senza allegati (ondata 4) e senza notifiche (ondata 6).

## Revisioni

- `/code-review high`: 6 rilievi, tutti corretti. I più seri: un'apertura rifiutata dalla sede restava appesa per sempre; cambiando elenco mentre si pubblicava si perdeva la conferma.
- `domain-architect` (DEC-26): 9 rilievi, nessuno alto; nessuna lettura possibile fra aziende o sedi. Corretti: un'ora assurda dava errore 500; un'apertura poteva risultare fatta quando l'operatore era già in un'altra sede; i nomi restavano a schermo tolto il permesso; il rifiuto finiva nel registro come «visita».
- `silent-failure-hunter`: 9 rilievi, 8 corretti. I più seri: un annuncio archiviato mentre lo si leggeva sembrava ancora valido; senza risposta del server l'hub diceva «non riuscita» invece di «non si sa». Resta il conteggio vecchio nelle pagine successive dell'archivio, nei residui.
- `pr-test-analyzer`: 8 lacune e 4 prove deboli. Chiuse, tranne le schermate dell'app, provate solo sull'emulatore.
- Dati e sicurezza: la revisione indipendente è quella di `domain-architect`.
- CI: la prima esecuzione ha trovato un difetto dell'ondata 2. Con più urgenze nate nello stesso istante, un'urgenza aperta poteva togliere dall'elenco del telefono l'ultima risolta. Corretto in `messaggi.py`: le risolte si contano a parte.

## Da confermare con la firma di G-M09

- DEC-180: l'ufficio vede nome e ora di ogni apertura, e quando il telefono si è ricollegato. Riguarda chi lavora: va mostrato al titolare prima dei dati reali. Di chi non ha aperto si vede solo il numero.
- DEC-178: titolo obbligatorio; un errore si corregge solo archiviando e pubblicando di nuovo.

## Residui

- ad app chiusa non arriva nessuna notifica (TBD-23); gli avvisi solo in turno sono nell'ondata 6;
- 50 annunci attivi, 120 e 4000 caratteri, 366 giorni e pagine da 20 sono provvisori;
- annunci e aperture entrano nella conservazione e nell'esportazione dei dati personali in M10 (TBD-11, TBD-13);
- nelle pagine dell'archivio dopo la prima il numero di aperture si aggiorna solo riaprendo la pagina;
- nel registro, i rifiuti delle urgenze dei messaggi (ondata 2) risultano ancora come «visita»;
- prove da aggiungere: archivio dell'app aperto sull'emulatore.
