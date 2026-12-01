# HomeCare Management 2.0 — Baseline candidata 1.1

**Data:** 1 dicembre 2026 · **Decisione:** ADR-DEV-01 (Local-first ibrido approvato dal titolare) · **H0:** NOT_RUN.

## Come utilizzare il pacchetto

Questa cartella contiene i 16 documenti canonici completi, il verbale aggiornato e il rapporto BOOT-02 vigente. È un set coerente di sostituzione: utilizzare integralmente la baseline 1.1, non mescolare file revisionati con le vecchie versioni. Conservare separatamente l'archivio storico del 29/11; non inserirlo fra le fonti attive degli agenti. Non sostituire HCM-02 draft.2 con le vecchie bozze parziali. I nomi dei file canonici restano invariati per compatibilità con i rinvii; le versioni interne dei sette file revisionati sono 1.0.0-draft.2. Nessun documento è ancora una release validata del software.

## Changelog e impatto

| Documento | Esito | Modifica |
|---|---|---|
| HCM-05 | Revisionato | Addendum §21: collocazione sviluppo, topologia prodotto invariata |
| HCM-10 | Revisionato | §19: inventario Mac, blocco disco, profili, ripartizione attività, sicurezza |
| HCM-12 | Revisionato | §12 ADR-DEV-01 approvata; 192 decisioni e 29 ADR-DOC storiche preservate |
| HCM-13 | Allineamento | Hash aggiornati e nota §12; matrice e localizzatori invariati |
| HCM-14 | Revisionato | §18: ripartizione prove, CI obbligatoria e benchmark comparabili |
| HCM-15 | Revisionato | §12: bootstrap ibrido; chiarimento AUD-R03 (H0 prima di M01) |
| HCM-16 | Revisionato | Confini, BOOT-02, routing e handoff §16.17.2, H0/TBD; correzione AUD-R04 del riferimento mobile |
| HCM-01/02/03/04/06/07/08/09/11 | Invariati | Byte-identici alla baseline precedente |
| Verbale audit v1.1 | Revisionato | Manifest corrente, storico controlli 29/11 preservato, §9 verifica revisione |
| Rapporto BOOT-02 | Sostituito | Strategia Local-first, 20 POC conservati e adattati, 6 prove locali aggiunte |

## Controlli effettivamente svolti

- Tutti i 16 file sorgente disponibili sono stati aperti; revisione mirata delle sezioni interessate, non una nuova validazione semantica integrale.
- 9 documenti byte-identici; 7 revisionati; 213 ID REQ preservati, nessun nuovo REQ. Le sezioni HCM-12 §3, HCM-13 §§5–8, HCM-14 §16 e HCM-15 §10 sono byte-identiche rispetto ai contenuti testuali precedenti (confronto esatto delle sezioni). Le 12 milestone e le associazioni W/CA/TV/GX non cambiano.
- 81 riferimenti hash incrociati verificati nella catena documentale aggiornata (65 interni + 16 nel manifest di audit); 20 sostituzioni di digest nei documenti dipendenti, oltre al manifest. Hash identificano versione, non correttezza semantica.
- 340 localizzatori scenario di HCM-13 §8 e 1454 localizzatori rappresentativi REQ di §7 verificati direttamente nelle righe delle fonti. Le aggiunte HCM-05/10 sono in coda per preservare i numeri di riga.
- 20 POC originari preservati come ID, 6 LPOC nuove prove di ambiente, nessuna prova dichiarata superata. Tutte le prove applicative e i gate H0 restano da eseguire.

## Decisioni e limiti

La strategia è approvata dal titolare; il runtime locale, le versioni, i profili, la scelta delle risorse e i costi restano da validare. Ho formalizzato autonomamente le regole di distribuzione dei task, il fallback, i sei casi locali e la convenzione di versionamento; non ho modificato funzionalità o criteri di accettazione. Target disco 30 GiB iniziali/60 preferibili: raccomandazioni prudenziali, non requisiti vendor. Nessuna installazione, acquisto, modifica del computer o repository, test RLS, benchmark o collaudo plugin. Il precedente rapporto Deep Research non è stato recuperato integralmente; il rapporto BOOT-02 aggiornato usa il report autonomo già prodotto e i dati direttamente comunicati dall'utente. Fonti pubbliche e licenze da riconfermare quando saranno selezionati gli strumenti. Revisione semantica integrale e verifica fonti originali restano aperte.

**Prossimo passo:** dopo liberazione spazio, nuova misura `df -h /System/Volumes/Data`, BOOT-02.1; non installare Docker/VM/toolchain pesanti con 6,4 GiB liberi. H0 non superato, M01 non avviata.
