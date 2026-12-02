# Modelli di evidenza per Claude — da compilare durante il bootstrap
Questi sono modelli organizzativi, non rapporti di test eseguiti. Derivano da HCM-16 §§16.9/12/13/16/18, BOOT-02 §7 e HCM-15. Conservare gli identificativi canonici, non inventare risultati. Registrare solo dati tecnici necessari, sanificare log, non includere segreti, dati personali, cookie o chiavi.

## Verbale BOOT (un file per fase)
- Fase, data, responsabile umano, ambiente e commit: DA COMPILARE.
- Fonti canoniche/sezioni, release effettive e link ufficiali verificati: DA COMPILARE.
- Prerequisiti e stato (NOT_RUN, IN_PROGRESS, PASS, FAIL, BLOCKED; N/A motivato per casi condizionali): DA COMPILARE.
- Comandi eseguiti realmente, da chi, output essenziali, exit code e artefatti: DA COMPILARE.
- Modifiche, percorsi, dipendenze, motivazioni, rollback e limiti: DA COMPILARE.
- Costi/permessi/decisioni sostanziali richieste e approvazione umana: DA COMPILARE.
- Prove POC/LPOC/HT applicabili, evidenze e blocchi: DA COMPILARE.
- Stato finale, prossimo passo e condizione per procedere: NOT_RUN fino a evidenza.

## Scheda di ammissione strumento (PA)
| Campo | Valore |
|---|---|
| ID PLG/EXT o componente | DA COMPILARE |
| Piattaforma, release, publisher, URL, tag/commit/hash | DA COMPILARE |
| PA-01 identità; PA-02 licenze; PA-03 manifesto/codice | NOT_RUN |
| PA-04 dipendenze e vulnerabilità; PA-05 rete/dati | NOT_RUN |
| PA-06 installazione isolata; PA-07 canary/egress/test dinamici | NOT_RUN |
| PA-08 compatibilità/budget; PA-09 revisione autorizzata | NOT_RUN |
| PA-10 revoca, rollback, aggiornamento | NOT_RUN |
| Permessi minimi, condizioni particolari, residui | DA COMPILARE |
| Decisione e approvatore | Non ammesso finché non documentato |

## Registro test
| ID canonico | Ambiente/commit/versione | Atteso | Effettivo | Log/run ID | Stato | Note |
|---|---|---|---|---|---|---|
| POC/LPOC/HT (selezionare da fonte) | — | Consultare fonte | — | — | NOT_RUN | — |

Creare righe per tutti i POC-01–20 e LPOC-01–06 di BOOT-02, e HT-01–24 di HCM-16. Non sostituire i casi con questo modello. Includere date, versioni, motivazione N/A, prove negative e ripetizioni. Le prove Android complete possono seguire le condizioni di fase indicate nei documenti; non attribuire loro PASS preventivo.

## Registro benchmark (una riga per run)
| Task/replica | Profilo/ambiente | Modello/effort | Commit/seed | Qualità e violazioni | Token/costo | Tempo | Interventi | Esito/evidenza |
|---|---|---|---|---|---|---|---|---|
| — | — | — | — | — | — | — | — | NOT_RUN |

## Handoff tra sessioni
- Baseline e versione Harness; branch/worktree/commit e scope.
- BOOT o W/REQ/CA, DoR, fonti lette, decisioni/tbd.
- Modifiche effettuate e prove realmente eseguite, output redatti.
- Problemi aperti, condizioni di stop, prossima azione verificabile.
- Nessun segreto, dump, token o dato personale nel file di handoff.

## Gate finale H0
Riportare integralmente la checklist HCM-16 §16.18.2 e collegare ogni punto a evidenza. Assegnare responsabili umani per review, sicurezza e rilascio, annotare data e approvazione. H0 = NOT_RUN alla consegna. L'agente può preparare il report, non auto-autorizzare l'avvio della progettazione esecutiva.
