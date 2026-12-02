# M01 / 1 — Registro dei rischi

Parte da HCM-15 §8 (r.320) e aggiunge i rischi del modo di lavorare scelto (sessioni cloud, GitHub Free, titolare unico). Si rivede a ogni gate di milestone.

Probabilità e impatto: B bassa, M media, A alta (valutazioni qualitative iniziali).

| ID | Rischio | P | I | Mitigazione | Controllo | Owner |
|---|---|---|---|---|---|---|
| R-01 | Specifiche parziali o in conflitto con la fonte (TBD-16) | M | M | Registrare discrepanza (es. M01-D01…D04), applicare HCM-12, non inventare | M01 e ogni DoR | agente; decide il titolare |
| R-02 | Violazione isolamento tenant o escalation | B | A | RLS con test negativi in CI (`rls-postgres`), nessun bypass | M03 e regressioni | agente + CI |
| R-03 | Doppia occupazione o visita | M | A | Commit atomico, versioni, exclusion constraint | M05–08, M11 | agente |
| R-04 | Modello di ottimizzazione lento o inaffidabile | M | A | Oracolo indipendente, benchmark (DEC-04 dopo M03) | M07, M11 | agente; verifica indipendente |
| R-05 | Dipendenza da provider, licenze o costi | M | M | Mock, verifica condizioni e costi prima dell'uso reale; decisione del titolare (TBD-25) | M01, M07–08, M11–12 | titolare |
| R-06 | Scadenza o revoca offline | M | A | Autorizzazione limitata, verifica alla riconnessione | M03, M08–09 | agente |
| R-07 | Privacy GPS e retention (TBD-13) | M | A | Verifica giuridica prima dell'attivazione; nessuna raccolta superflua | M03, M08, M11–12 | titolare |
| R-08 | Carico report e code | M | M | Priorità, risorse limitate, misure P4 vs P1 | M02, M07, M10–11 | agente |
| R-09 | Backup e ripristino incompleti | M | A | Ripristino testato con dati sintetici | M02, M03, M11–12 | agente; esito al titolare |
| R-10 | Harness con poteri eccessivi | B | A | Permessi minimi, gate umani, nessuna credenziale di produzione | Continuo | titolare |
| R-11 | Mancanza di evidenze di test | M | A | Nessun PASS senza prova; NOT_RUN esplicito | Ogni milestone | agente |
| R-12 | **Nessuna branch protection** (GitHub Free, DEC-08) | M | M | `hcm_merge_pr.py` controlla `ci-ok` e file di governance; il titolare unisce la governance | Ogni PR | agente + titolare |
| R-13 | **Hook non caricati nei thread di progetto** (DEC-12) | A | M | CI e review come controllo vero; rivalutare prima di M02 | Prima di M02 | titolare |
| R-14 | **Titolare unico revisore** (DEC-10): collo di bottiglia e nessuna revisione indipendente | A | M | PR piccole, riepiloghi in chat semplici, misura del tempo di review (doc. 02) | Ogni milestone; rivalutare con collaboratori | titolare |
| R-15 | **Limite dell'abbonamento** (DEC-09): lavoro rallentato o interrotto | M | M | Niente uso a consumo; segnalare in anticipo le attività pesanti (benchmark) | Continuo | agente |
| R-16 | Istruzioni ingannevoli in file, issue o output esterni | M | A | Contenuti esterni = dati; HT-13 da eseguire in M01 | M01 (consegna 4), continuo | agente |
| R-17 | Contesto perso tra sessioni cloud effimere | M | M | `HANDOFF.md` aggiornato e push prima di chiudere; memoria di progetto | Ogni sessione | agente |

Il registro non chiude TBD e non introduce funzionalità (HCM-15 r.336).
