# Ripristino del database: che cosa fare dopo un guasto

Runbook per un tecnico autorizzato (HCM-10 INF-027; W-SEC-013; DEC-222 e DEC-223). Prende il posto dei passi 1-6 del runbook di M02 per il database; per gli allegati valgono ancora quelli. Oggi è provato solo negli ambienti di prova: copie cifrate, in un altro luogo, e prova in staging sono di M12.

`F` è il file dell'ambiente, `C` sta per `docker compose -f infrastructure/compose/compose.yaml --env-file F`.

## Quale caso

| Che cosa è successo | Comando |
|---|---|
| Dati cancellati o rovinati per sbaglio; il database risponde | `infrastructure/compose/ripristina.sh F "2027-01-02 15:00:00+01" --sostituisci` |
| Disco o macchina del database persi | `infrastructure/compose/ripristina.sh F ultimo --sostituisci` |
| Una versione nuova del programma va male, i dati sono sani | **Nessun ripristino.** Si rimette l'immagine della versione precedente (`HCM_IMAGE_TAG`) e si riavvia: lavora sullo schema nuovo. Mai `migrate downgrade` in servizio |
| Una migrazione si ferma a metà | Niente: il database è come prima e il programma di prima continua. Si corregge la migrazione e si rilancia |

L'istante si scrive sempre con il fuso, subito prima dell'errore. Con `--sostituisci` si conferma che i dati attuali del database verranno tolti.

## Che cosa fa il comando

1. Chiude gli accessi: server, lavori, programmatore.
2. Mette nell'archivio anche l'ultimo pezzo di registro. Se il database è fermo ma il disco c'è ancora, prova prima a riaccenderlo. Se l'ultimo pezzo non entra nell'archivio si ferma.
3. Ricostruisce **a parte** lo stato più recente, da copia e archivio, e ne legge l'elenco di ciò che toglie accesso o dati: account sospesi o disattivati, telefoni revocati, sedi cambiate, cancellazioni privacy. Se l'istante viene prima dell'ultima copia prova a parte anche quello. Se qualcosa non riesce si ferma, e **non ha ancora toccato i dati**.
4. Riporta il database all'istante scelto e allo schema del programma.
5. **Riconcilia**: riapplica quell'elenco. Chi era stato sospeso dopo quell'istante torna sospeso, un telefono rubato torna revocato, una persona cancellata torna cancellata.
6. **Verifica**: schema, separazione fra aziende, chiavi del secondo fattore, nessuna sessione di prima. Se qualcosa non torna, gli accessi restano chiusi.
7. Se il database non rispondeva più, si ferma e chiede conferma: le revoche degli ultimi momenti possono mancare. Si riapre con `--riprendi --riapri`.
8. Riapre. Programmatore e lettore dei file, se usati, si riavviano a parte.

**Se si interrompe**, per un errore o perché cade il collegamento, si continua con `infrastructure/compose/ripristina.sh F --riprendi`. Istante ed elenco sono in `F.ripristino/` (solo codici), che si cancella da sola alla fine. Ripartire da capo viene rifiutato: il database già riportato indietro non sa più chi aveva perso l'accesso. Se ci si accorge di aver scelto l'istante sbagliato, si finisce e poi se ne può scegliere solo uno **precedente**.

## Dopo la riapertura

- **Tutti rientrano** con la password: le sessioni di prima sono chiuse.
- **I telefoni** rimandano da soli quello che il server ha perso, fino a otto giorni indietro, e poi la loro coda. Niente si registra due volte. Ciò che è stato fatto da chi intanto era sospeso, o con un permesso scaduto, lo decide l'ufficio. Una registrazione su una visita nata dopo l'istante scelto, che il server non conosce più, resta sul telefono come «non accettata»: l'operatore lo dice all'ufficio.
- Il comando elenca ciò che resta a una persona:

| Voce | Chi e che cosa |
|---|---|
| account sospesi da ricontrollare | La Direzione: password, secondo fattore, sedi o permessi erano cambiati dopo l'istante scelto, trasferimenti compresi, e il database non sa più quali. Si rimettono a posto e si riattiva |
| account e aziende creati dopo il punto | Da rifare |
| telefoni da cancellare | La richiesta va rifatta dall'hub |
| blocchi legali | Da rifare **prima** che riparta la conservazione |
| gestore piattaforma disattivato | Era stato tolto, o il suo accesso era cambiato: se serve se ne crea uno con `piattaforma crea-gestore` |

- Ciò che l'ufficio ha scritto dopo l'istante scelto (visite, pazienti, messaggi) è perso e va rifatto: il telefono rimanda solo quello che ha registrato lui.
- Gli allegati: `C run --rm -T backup-oggetti verifica` come nel [runbook di M02](../m02/README.md), passo 4.

## Se si ferma

| Messaggio | Che cosa fare |
|---|---|
| «nessuna Direzione resterebbe attiva» | Accertarsi di persona, non per messaggio, di chi è una delle persone elencate, poi `--riprendi --lascia-attivo <id>` |
| «riconciliazione non riuscita» | Correggere la causa e `--riprendi`: le aziende già fatte si saltano |
| «non si legge che cosa è stato tolto» | Si riparte aggiungendo `--senza-elenco --lascia-attivo <id di una Direzione per azienda>`: tutti gli altri account vengono sospesi, e la Direzione riapre chi ha verificato. Telefoni da revocare, cancellazioni e blocchi legali si rifanno a mano |
| «secondi fattori non si leggono» | Manca la chiave usata per cifrarli: rimetterla in `HCM_TOTP_CHIAVI_PRECEDENTI` e `--riprendi` |
| «copia o archivio non utilizzabili», «nessuna copia finita prima» | I dati attuali ci sono ancora: controllare i volumi `backupdb` e `walarchivio`, scegliere un altro istante, oppure riaccendere tutto con `C up -d` |
| «DA CONFERMARE» | Annotare fin dove arrivano i dati, poi `--riprendi --riapri` e rifare subito le revoche successive |

## Accorgersene prima

La copia si fa ogni giorno con `infrastructure/compose/esegui_backup.sh F`, l'archivio del registro almeno ogni minuto. Suonano:

| Allarme | Che cosa vuol dire |
|---|---|
| `ArchivioIndietro` | Registro fermo da più di tre minuti: il limite dei cinque minuti di dati persi è vicino |
| `ArchivioFallito` | L'ultimo tentativo di archiviare è andato male (spazio, permessi) |
| `ArchivioSpento` | Archivio disattivato nella configurazione |
| `ArchivioNonLeggibile` | Non si riesce a sapere come sta |
| backup fallito o vecchio | La copia del giorno non c'è |

Fino a M12 gli allarmi non arrivano a nessuno: si vedono solo in Prometheus.

## Tempi

Obiettivi preliminari: al più 5 minuti di dati persi, 2 ore per riaprire. Misure, con pochi e con molti dati: [benchmark/](benchmark/README.md#ripristino-ondata-4).
