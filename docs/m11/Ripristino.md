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
2. Se il database risponde, mette nell'archivio anche l'ultimo pezzo di registro. Se non ci arriva si ferma: i dati attuali restano dove sono.
3. Ricostruisce **a parte** lo stato più recente, da copia e archivio, e ne legge l'elenco di ciò che toglie accesso o dati: account sospesi o disattivati, telefoni revocati, cancellazioni privacy. Se la ricostruzione non riesce si ferma, e non ha ancora toccato niente.
4. Riporta il database all'istante scelto e allo schema del programma.
5. **Riconcilia**: riapplica quell'elenco. Chi era stato sospeso dopo quell'istante torna sospeso, un telefono rubato torna revocato, una persona cancellata torna cancellata.
6. **Verifica**: schema, separazione fra aziende, chiavi del secondo fattore, nessuna sessione di prima. Se qualcosa non torna, gli accessi restano chiusi.
7. Riapre. Programmatore e lettore dei file, se usati, si riavviano a parte.

## Dopo la riapertura

- **Tutti rientrano** con la password: le sessioni di prima sono chiuse.
- **I telefoni** rimandano da soli quello che il server ha perso, fino a 72 ore indietro, e poi la loro coda. Niente si registra due volte. Ciò che è stato fatto da chi intanto era sospeso, o con un permesso scaduto, lo decide l'ufficio.
- Il comando elenca ciò che resta a una persona:

| Voce | Chi e che cosa |
|---|---|
| account sospesi da ricontrollare | La Direzione: password, secondo fattore, sedi o permessi erano cambiati dopo l'istante scelto, e il database non sa più quali. Si rimettono a posto e si riattiva |
| account e aziende creati dopo il punto | Da rifare |
| telefoni da cancellare | La richiesta va rifatta dall'hub |
| blocchi legali | Da rifare **prima** che riparta la conservazione |
| gestore piattaforma con accesso cambiato | Cambia subito la password |

- Ciò che l'ufficio ha scritto dopo l'istante scelto (visite, pazienti, messaggi) è perso e va rifatto: il telefono rimanda solo quello che ha registrato lui.
- Gli allegati: `C run --rm -T backup-oggetti verifica` come nel [runbook di M02](../m02/README.md), passo 4.
- L'elenco resta in un file temporaneo, il cui nome è scritto sullo schermo. Contiene solo codici. Si cancella a lavoro finito.

## Se si ferma

| Messaggio | Che cosa fare |
|---|---|
| «nessuna Direzione resterebbe attiva» | Accertarsi di persona, non per messaggio, di chi è una delle persone elencate, poi `… "<istante>" --riprendi <elenco> --lascia-attivo <id>` |
| «riconciliazione non riuscita» | Correggere la causa e rilanciare con `"<istante>" --riprendi <elenco>`: le aziende già fatte si saltano |
| «non si legge che cosa è stato tolto» | L'archivio dopo l'istante è rovinato. `--senza-elenco` prosegue, ma sospensioni, revoche e cancellazioni successive vanno rifatte a mano dall'hub appena riaperto |
| «secondi fattori non si leggono» | Manca la chiave usata per cifrarli: rimetterla in `HCM_TOTP_CHIAVI_PRECEDENTI` e rilanciare con `--riprendi` |
| «copia o archivio non utilizzabili» | I dati attuali ci sono ancora: controllare i volumi `backup` e `walarchivio`, oppure una copia precedente |

Con `ultimo` non esiste uno stato più recente da cui leggere: ciò che non era ancora nell'archivio è perso, revoche comprese. Il comando dice fin dove arrivano i dati: le revoche fatte dopo quel minuto vanno rifatte a mano.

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
