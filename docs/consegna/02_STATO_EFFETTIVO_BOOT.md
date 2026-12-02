# Stato effettivo al passaggio di consegne
Data: 1 dicembre 2026. Fonte: screenshot hardware e output Terminale comunicati dal titolare nella conversazione. Non è stato eseguito un controllo remoto del computer. Le rilevazioni storiche della baseline 1.1 restano immutate; questo registro integra soltanto gli avanzamenti effettivamente riferiti.

## Inventario
| Elemento | Ultimo dato osservato |
|---|---|
| Mac | MacBook Air M1 2020, 8 GB memoria unificata |
| Sistema | macOS 26.1, build 25B78 |
| Disco Data, prima della pulizia | 228 GiB, 192 GiB usati, 6,4 GiB disponibili, 97% |
| Disco Data, dopo pulizia, prima di installare Homebrew | 228 GiB, 165 GiB usati, 34 GiB disponibili, 83% |
| Git | 2.50.1 Apple Git-155 |
| Python | 3.12.2 |
| Node.js | v24.15.0 |
| npm | 11.12.1 |
| Homebrew | 7.0.18, installazione riuscita, PATH configurato in ~/.zprofile e sessione corrente |
| Telemetria Homebrew | `brew analytics off` eseguito; output `InfluxDB analytics are disabled. Google Analytics were destroyed.` |
| gh, docker, docker compose, colima, claude, code | Non rilevati nel PATH prima di Homebrew; nessuna installazione successiva attestata. Non dedurre assenza assoluta. |

Il target prudenziale iniziale di 30 GiB era raggiunto alla misura pre-installazione (34 GiB). Rimisurare dopo Homebrew e eventuali aggiornamenti. 60 GiB preferibili; non sono soglie vendor. Evitare immagini e toolchain pesanti se la riserva è insufficiente. Non eliminare la vecchia demo, dati personali o backup.

## Operazioni già concluse e output
- Installazione Homebrew ufficiale: output `Installation successful!`.
- PATH: aggiunta di `eval "$(/opt/homebrew/bin/brew shellenv zsh)"` a `~/.zprofile` e valutazione nella sessione. Non aggiungere duplicati.
- Verifica `brew --version` → Homebrew 7.0.18.
- Telemetria disattivata come sopra.
- `brew doctor` eseguito, con avvertimenti non risolti. Non rappresenta un collaudo di sicurezza.

## Blocchi e avvertimenti ancora aperti
| ID locale di consegna | Evidenza | Trattamento |
|---|---|---|
| ENV-W01 | `A newer Command Line Tools release is available.` Il messaggio suggerisce Xcode 26.6 CLT. | Verificare Software Update e compatibilità effettiva con macOS. Non rimuovere CLT con sudo rm -rf come prima azione. |
| ENV-W02 | `Root certificates in /etc/ssl/cert.pem can trust compromised CAs.` AAA Certificate Services; emSign ECC Root CA - G3. | Prioritario. Il messaggio indica https://support.apple.com/en-us/149555 e propone uno script Homebrew di modifica del bundle. Verificare fonti Apple/Homebrew attuali, aggiornamenti, bundle effettivo e impatto. Non eseguire automaticamente script privilegiati; valutare backup/ripristino, approvazione umana, ripetere brew doctor e test TLS. Non disabilitare la verifica TLS. L'avvertimento non dimostra compromissione del Mac. |
| ENV-W03 | `Unbrewed header files ... /usr/local/include/node/*` | Non cancellare: possono essere legati alla precedente installazione Node. Valutare solo se causa conflitti; preferire toolchain isolata. |
| ENV-W04 | Homebrew segnala Tier 2. | Verificare supporto corrente e disponibilità di pacchetti ARM64; non trattare come guasto automatico. |

Il comando suggerito nella conversazione, ma **non ancora eseguito con risultato comunicato**, è `softwareupdate --list`. Primo passo: ottenere questo output; esaminare gli aggiornamenti e lo spazio necessario prima di installarli. Nessun esito di aggiornamento macOS, CLT o certificati è attestato. Le condizioni del servizio AI, il piano Claude e le quote non sono noti. Non assumere un piano commerciale o consumer particolare.

## Stato dei BOOT
| Fase | Stato al passaggio |
|---|---|
| BOOT-01 | Audit strutturale e baseline 1.1 disponibili; revisione semantica integrale e fonti originali ancora aperte. |
| BOOT-02 | IN_PROGRESS: strategia ADR-DEV-01 approvata, inventario raccolto e soglia disco raggiunta alla misura storica. Runtime candidato Colima, non installato. Confine OS, profili, prove POC/LPOC non convalidati. |
| BOOT-03 | IN_PROGRESS per prerequisiti host: Homebrew funzionante, avvertimenti pendenti; Claude CLI non installata/verificata. |
| BOOT-04–11 | NOT_RUN; nessun repo lab, CI, agente, skill, hook o plugin operativo attestato. |
| H0 / M01 | H0 NOT_RUN; M01 non avviata. |

La pregressa demo HomeCare è separata. Non usarla come sorgente di codice senza un incarico esplicito, non sovrascriverla. Nessun abbonamento supplementare o hardware approvato. Nessun plugin approvato. La baseline rimane candidata e intatta.
