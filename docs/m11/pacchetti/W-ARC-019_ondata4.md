# W-SEC-013, W-ARC-014, W-ARC-019 — record di M11 (ondata 4)

Ripristino dei dati dopo un guasto, lavoro dei telefoni che non si perde, versione nuova annullata. Piano: DoR §7 ([01_DoR_M11.md](../01_DoR_M11.md)); decisioni DEC-222, DEC-223 e DEC-224; istruzioni: [Ripristino.md](../Ripristino.md). Una sola PR, una migrazione che aggiunge soltanto (0075), nessuna libreria nuova.

## Che cosa cambia per chi usa il programma

Nei giorni normali niente. Dopo un guasto:

- si torna indietro con un comando solo, e chi aveva perso l'accesso non lo ritrova: prima un account sospeso o un telefono rubato sarebbero tornati buoni;
- gli operatori non perdono le registrazioni: il telefono rimanda da solo quello che il server ha dimenticato, senza doppioni;
- tutti rientrano con la password; chi aveva cambiato password o permessi dopo il punto scelto aspetta che la Direzione lo ricontrolli.

## Evidenze

| Parte | Dove si prova |
|---|---|
| ST-13: accessi, telefoni e cancellazioni tolti dopo il punto restano tolti | `backend/tests/test_ripristino.py`; compose §9 con la procedura vera |
| SY-10, FT-12: telefoni senza rete durante il ripristino | `backend/tests/test_ripristino_telefoni.py`, `mobile/test/ripristino.test.ts` |
| FT-11: chiavi di cifratura, ricevute, allegati | `test_ripristino.py`, `test_ripristino_telefoni.py`, `test_backup_oggetti.py` |
| FT-10: archivio fermo, spento o non leggibile | `test_metriche.py`, `infrastructure/observability/prometheus/test_regole.yml`, compose §9 |
| ARCH-VAL-021: errore nei dati e disco perso, con i tempi | compose §9; molti dati: `scripts/misura_ripristino.sh`, [benchmark/](../benchmark/README.md#ripristino-ondata-4) |
| FT-09, ARCH-VAL-023: versione annullata, migrazione che si ferma a metà, app già installata | `backend/tests/test_versione_annullata.py` |

## Difetti trovati e corretti

- Il ripristino a mano di M02 restituiva gli accessi tolti dopo il punto scelto: account sospesi, telefoni revocati, password vecchie, link di recupero già usati.
- Una registrazione che il server aveva confermato e poi dimenticato spariva senza dirlo: il telefono l'aveva già tolta.
- Un guasto a metà dell'archiviazione lasciava un file tronco, e da quel momento l'archivio restava fermo per sempre senza allarme.
- Il database nei container aveva troppo poca memoria condivisa: con molti dati una lettura grande poteva fallire. L'ha trovato la misura.
- La sospensione di un account non chiude le sue sessioni nella tabella: dopo un ripristino il lavoro fatto da sospeso poteva passare per buono. Ora lo guarda l'ufficio.

## Revisioni

- `domain-architect` (DEC-26): dodici rilievi, quattro gravi, tutti corretti o scritti in DEC-222. I gravi: un ripristino interrotto e rilanciato dimenticava gli accessi tolti; i dati attuali si toglievano prima di provare la copia giusta; il telefono cancellava le sue copie prima di sapere del ripristino; il lavoro fatto da sospeso valeva se la persona era stata poi riattivata.

## Residui

| Residuo | Chi |
|---|---|
| Copie cifrate, in un altro luogo e non cancellabili; prova in staging; prova periodica | M12, con il fornitore (TBD-25) |
| Gli allarmi non arrivano ancora a nessuno | M12 |
| Ciò che l'ufficio scrive dopo il punto scelto è perso e si rifà a mano | limite della procedura; al più 5 minuti se il disco si perde |
| Foto e file di un messaggio confermato e poi dimenticato dal server: il telefono non li ha più, il messaggio torna «non inviato, manca il file» e si riscrive | accettato (DEC-222) |
| La riapertura non aspetta la riconciliazione degli allegati: si controllano a parte (runbook M02, passo 4) | tecnico che esegue |
