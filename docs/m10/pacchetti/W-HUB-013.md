# W-HUB-013 — record di M10 (ondata 6)

Record unico dell'ondata 6: esportazioni operative, verifica integrata UA-10, guida L13 e report di gate. Piano: DoR §9 ([01_DoR_M10.md](../01_DoR_M10.md)); decisioni DEC-209…211. Una sola PR, migrazione 0073.

## Che cosa cambia

Nell'area della sede c'è la pagina «Esporta». Si sceglie un elenco (visite, operatori, veicoli, storico, pazienti, comunicazioni), periodo, filtri, colonne e il loro ordine, e si scarica in PDF, Excel o CSV. Si trova solo ciò che si può già vedere nell'hub, per la sede aperta. Il file non resta sul server.

Le scelte si salvano in un modello personale, che vale in ogni propria sede.

L'esportazione dei dati di una persona (privacy) ora dice anche quante comunicazioni ha scritto e in che periodo, senza i testi.

## Evidenze

| Parte | Dove si prova |
|---|---|
| CA-HUB-013-01: filtri, colonne e ordine, tre formati, registro di sicurezza, fuori sede e altra azienda negate | `backend/tests/test_esportazioni_api.py` |
| GX-HUB-013: un modello riusato dopo il cambio di sede, con le righe di quella sede | `backend/tests/test_esportazioni_api.py`, `frontend/test/reale/hub.spec.ts` (solo in CI) |
| Ogni elenco e ogni colonna col suo permesso; i valori di ogni colonna, nell'ora della sede; niente messaggi individuali | `backend/tests/test_esportazioni_api.py` |
| Troppe righe, periodi sbagliati, lettura lenta, posti occupati, avviso alla Direzione | `backend/tests/test_esportazioni_api.py` |
| Stesse righe nei tre formati, formule, date vere in Excel, testi più alti della pagina, parole uguali a quelle dell'hub | `backend/tests/test_esportazioni_file.py` |
| Migrazione e ritorno indietro | `backend/tests/test_migrazione_0073.py` |
| Pagina, errori, modelli, tastiera, testo ingrandito | `frontend/test/unit/esporta.test.tsx`, `frontend/test/browser/hub.spec.ts` |
| UA-10: numeri su due sedi, confronti, report col file, nessuna graduatoria | `frontend/test/reale/hub.spec.ts`, tre prove «UA-10» (solo in CI) |

Misure (2027-01-02, locale, una volta sola): 4.990 visite con 8 colonne in meno di 2 secondi in ogni formato; 1.500 messaggi da 2.000 caratteri in PDF in 1,1 secondi, prima della correzione 8. Nessuna prova automatica le ripete.

Pagina guardata a 1280 e 390 pixel con dati inventati.

NOT_RUN: prova guidata con il titolare (L13); contrasto e audit WCAG (UX-TBD-12); file aperti con Microsoft Excel.

## Revisioni

- `/code-review high`: 6 rilievi, tutti corretti. Fra questi: l'ordine delle colonne non si poteva scegliere; una sede con più di 5.000 pazienti non poteva esportarli; aggiornare un modello da una sede con meno permessi gli toglieva colonne; l'avviso di esportazioni insolite si confondeva con quello privacy.
- `/security-review`, letta dall'autore senza sotto-revisori: nessun rilievo.
- `domain-architect` (DEC-26): 3 rilievi, tutti corretti: il nome di una sede fuori dalle proprie usciva nella colonna «Sede principale»; il PDF con testi lunghi era lento; decisioni da registrare.
- `silent-failure-hunter`: 6 rilievi, tutti corretti: il file dice che cosa manca per un permesso, il nome dice sede e filtri, la pagina avverte dei limiti di CSV e PDF.
- `pr-test-analyzer`: 8 lacune, tutte coperte tranne una in parte: nell'esportazione privacy il conteggio dei file mandati non ha una prova sua.
- `type-design-analyzer` e `comment-analyzer` non eseguiti.

## Da confermare con la firma di G-M10

- DEC-209: che cosa si esporta, senza copie sul server, e i limiti.
- DEC-210: modelli personali validi in ogni propria sede.
- DEC-211: mai i messaggi individuali; quando la Direzione è avvisata.

## Residui

- limiti e soglia dell'avviso provvisori (TBD-22);
- un file scaricato è fuori dal controllo del programma: regole per custodirlo e cancellarlo da decidere prima dei dati reali (TBD-11, TBD-13);
- un messaggio individuale non si può esportare in nessun modo: se servisse per legge va deciso chi e come (TBD-22);
- annunci e messaggi: le durate di conservazione restano da scegliere;
- il PDF scrive con i caratteri dell'Europa occidentale e, se ne perde qualcuno, lo dice.
