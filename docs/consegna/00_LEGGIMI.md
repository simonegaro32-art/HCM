# HomeCare Management 2.0 — Consegna a Claude Code
Data: 1 dicembre 2026. Pacchetto operativo di passaggio di consegne, non revisione della baseline 1.1.

## Per il titolare
Questo ZIP contiene tutti i documenti vigenti e i materiali per delegare a Claude la configurazione reale dell'Agent Harness. Non occorre riscaricare o importare altre bozze. Estrai lo ZIP in una nuova cartella dedicata, distinta dalla vecchia demo e dalle cartelle personali. Conserva l'archivio storico separatamente.

1. Apri una conversazione in Claude (web o desktop) per la fase di preparazione, con i file di `00_CONSEGNA` e almeno HCM-16, HCM-15, il rapporto BOOT-02, l'audit e LEGGIMI della baseline, se non può leggere la cartella intera. Il prompt da inviare è `01_PROMPT_INIZIALE_CLAUDE.md`.
2. Chiedi a Claude di completare prima i prerequisiti del Mac: verifica aggiornamenti e avvertimento TLS, poi predisposizione del confine isolato. Se la chat non può operare sul Terminale, ti guiderà con comandi verificati, uno alla volta. Non concedere accesso al Mac intero, alla vecchia demo, a documenti personali o credenziali reali per accelerare questo passaggio.
3. Solo dopo l'ammissione dell'ambiente isolato e l'installazione controllata della CLI, apri Claude Code **dentro tale ambiente**, nel workspace autorizzato di laboratorio. Rendi disponibile la baseline con i soli file necessari, preferibilmente in sola lettura; non montare l'intera home. Usa di nuovo il prompt di consegna per far riprendere la configurazione dai risultati effettivi. Le attività agentiche non vanno eseguite su macOS nativo non isolato.
4. Fai produrre a Claude i file operativi e i verbali BOOT progressivamente secondo `03_PIANO_RIPRESA_BOOT.md`. Non chiedere ancora di scrivere il gestionale. H0 richiede prove reali e approvazione umana; non basta che siano stati creati i file di configurazione.

Non è necessario allegare i 16 documenti come testo in ogni prompt. Claude deve poter consultare i file canonici selettivamente. Se una fonte necessaria è assente, fermare il relativo task e fornirla; non ricostruire decisioni a memoria. Non caricare codice o documentazione riservata su un servizio AI prima di averne valutato e autorizzato condizioni e trattamento.

## Contenuto
- `00_CONSEGNA/01_PROMPT_INIZIALE_CLAUDE.md`: istruzioni da copiare nella prima conversazione.
- `00_CONSEGNA/02_STATO_EFFETTIVO_BOOT.md`: inventario, operazioni verificate, avvertimenti e attività pendenti.
- `00_CONSEGNA/03_PIANO_RIPRESA_BOOT.md`: sequenza, fonti, deliverable e condizioni di arresto.
- `00_CONSEGNA/04_MODELLI_EVIDENZE.md`: modelli di verbale e stato da compilare, senza PASS fittizi.
- `01_BASELINE_1.1/`: 20 file, identici byte per byte alla baseline approvata come strategia; 16 HCM, audit, BOOT-02, LEGGIMI, SHA256SUMS. Baseline candidata, non certificazione di completezza.

Verifica integrità su macOS dalla cartella estratta (comando di sola lettura):

```sh
(cd 01_BASELINE_1.1 && shasum -a 256 -c SHA256SUMS.txt)
```

Il controllo copre 19 file (il manifest non include se stesso). Su Linux utilizzare `sha256sum -c SHA256SUMS.txt` nella stessa directory. Non aggiornare i digest per mascherare difformità: ripristinare il file canonico o registrare una revisione autorizzata.

## Stato della consegna
Homebrew è installato e disponibile. La CLI Claude Code non risulta installata. Il runtime non è ancora installato né validato; Colima è candidato, non una scelta tecnica collaudata. H0 NOT_RUN. Nessun plugin approvato. Nessuna programmazione applicativa iniziata. I materiali di consegna sono istruzioni organizzative nuove, non modifiche dei 213 requisiti. I dati provengono dai risultati Terminale forniti nella conversazione, non da accesso diretto al Mac.
