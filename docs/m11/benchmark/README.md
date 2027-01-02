# Tempi, limiti e guasti (M11, ondate 2 e 3)

Ondata 2: molti dati e più persone insieme, qui sotto. Ondata 3: [oltre il limite, guasti e ore di lavoro](#oltre-il-limite-guasti-e-ore-di-lavoro-ondata-3).

Dati sintetici, strade finte, nessun dato reale. Decisioni: DEC-214, DEC-215 e DEC-216. Programma misurato: quello della PR dell'ondata 2 (misure prese prima del commit, sopra `b965c54`).

Macchina: container cloud con 4 processori e 16 GB, PostgreSQL 16 sulla stessa macchina insieme al server e a chi fa le richieste. **Questi tempi valgono per quella macchina**: servono a confrontare e a trovare ciò che è lento, non a dire quanti utenti reggerà il sistema vero. Gli obiettivi (pagine 0,5 s, ricerca degli orari 5 s, al p95) sono preliminari.

## I dati

| Misura | Aziende × sedi | Operatori per sede | Visite | Righe in tutto | A che serve |
|---|---|---|---|---|---|
| piccola | 2 × 2 | 4 | 1.659 | 41 mila | prove automatiche, a ogni PR |
| media | 2 × 3 | 15 | 74.639 | 1,8 milioni | confronti rapidi |
| grande | 2 × 6 | 30 | 235.969 | 6,9 milioni | le misure qui sotto: un anno di lavoro, tre di messaggi |

Stesso seme, stessi dati. Le prove con più persone ne aggiungono: in tutto 248 visite nella misura grande, che non cambiano i tempi. I manifesti stanno in `tests/fixtures/misure/`; i dati si rigenerano, non si consegnano.

## Una richiesta alla volta, misura grande

| Operazione | Misure | Esiti | A freddo s | p50 s | p95 s | max s | Server s |
|---|---|---|---|---|---|---|---|
| visite del giorno | 20 | ok 20 | 0,07 | 0,04 | 0,05 | 0,18 | 0,02 |
| visite della settimana | 20 | ok 20 | 0,05 | 0,05 | 0,05 | 0,06 | 0,02 |
| quadro della sede | 20 | ok 20 | 0,09 | 0,07 | 0,08 | 0,08 | 0,01 |
| pazienti per cognome | 20 | ok 20 | 0,02 | 0,01 | 0,01 | 0,11 | 0,01 |
| richieste | 20 | ok 20 | 0,02 | 0,01 | 0,01 | 0,01 | 0,01 |
| operatori | 20 | ok 20 | 0,02 | 0,01 | 0,02 | 0,02 | 0,01 |
| turni della settimana | 20 | ok 20 | 0,02 | 0,02 | 0,02 | 0,02 | 0,01 |
| mezzi | 20 | ok 20 | 0,01 | 0,01 | 0,01 | 0,01 | 0,01 |
| avvisi | 20 | ok 20 | 0,01 | 0,01 | 0,01 | 0,01 | 0,01 |
| conversazioni | 20 | ok 20 | 0,17 | 0,10 | 0,11 | 0,12 | 0,01 |
| messaggi di un operatore | 20 | ok 20 | 0,02 | 0,01 | 0,01 | 0,02 | 0,01 |
| ricerca generale | 20 | ok 20 | 0,13 | 0,10 | 0,12 | 0,12 | 0,01 |
| storico di un mese | 20 | ok 20 | 0,02 | 0,01 | 0,01 | 0,01 | 0,01 |
| archivio dei messaggi | 20 | ok 20 | 0,03 | 0,02 | 0,02 | 0,02 | 0,01 |
| messaggi con una parola comune | 20 | ok 20 | 0,07 | 0,05 | 0,06 | 0,06 | 0,01 |
| messaggi con una parola rara | 20 | ok 20 | 0,19 | 0,10 | 0,10 | 0,10 | 0,01 |
| messaggi con una parola assente | 20 | ok 20 | 0,20 | 0,13 | 0,13 | 0,13 | 0,01 |
| messaggi con tre parole | 20 | ok 20 | 0,23 | 0,13 | 0,16 | 0,19 | 0,01 |
| messaggi con foto | 20 | ok 20 | 0,06 | 0,06 | 0,06 | 0,06 | 0,01 |
| messaggi urgenti in attesa | 20 | ok 20 | 0,09 | 0,09 | 0,09 | 0,12 | 0,01 |
| agenda dell'operatore | 20 | ok 20 | 0,20 | 0,04 | 0,18 | 0,18 | 0,01 |
| conversazioni dell'operatore | 20 | ok 20 | 0,02 | 0,02 | 0,02 | 0,02 | 0,01 |
| profilo dell'operatore | 20 | ok 20 | 0,01 | 0,01 | 0,01 | 0,01 | 0,01 |
| ricerca dell'operatore | 20 | ok 20 | 0,05 | 0,05 | 0,05 | 0,05 | 0,01 |
| statistiche di un mese, una sede | 4 | ok 4 | 1,47 | 1,15 | 1,16 | 1,16 | 0,03 |
| statistiche di un mese, tutte le sedi | 4 | ok 4 | 3,70 | 3,41 | 3,59 | 3,59 | 0,04 |
| statistiche di un anno, una sede | 4 | ok 4 | 5,75 | 4,83 | 5,37 | 5,37 | 0,05 |
| statistiche di un anno, tutte le sedi | 4 | ok 4 | 23,27 | 22,80 | 23,89 | 23,89 | 0,13 |
| messaggio inviato | 10 | ok 10 | 0,04 | 0,02 | 0,03 | 0,03 | - |
| esportazione di un mese di visite | 10 | ok 10 | 0,13 | 0,11 | 0,25 | 0,25 | - |
| richiesta salvata | 10 | ok 10 | 0,05 | 0,03 | 0,04 | 0,04 | - |
| richiesta pronta | 10 | ok 10 | 0,04 | 0,03 | 0,04 | 0,04 | - |
| visite di una richiesta | 10 | ok 10 | 0,02 | 0,02 | 0,02 | 0,02 | - |
| orari per una visita | 10 | ok 10 | 1,54 | 1,37 | 1,56 | 1,56 | - |
| conferma di una visita | 10 | ok 10 | 0,39 | 0,25 | 0,32 | 0,32 | - |

«A freddo» è la prima richiesta dopo l'accensione. «Server» è il processore usato dall'API: il resto è quasi tutto database. Le statistiche e gli orari hanno poche misure: il loro p95 è il valore peggiore visto.

## Che cosa era lento e quanto è cambiato

Stessa macchina e stessi dati, una richiesta alla volta, valore tipico in secondi.

| Operazione | Prima | Dopo | Perché |
|---|---|---|---|
| Ricerca nei messaggi | 2,9 | 0,15 | dalla sesta ricerca il database usava un piano sbagliato, e controllava parola per parola ogni messaggio |
| Elenco delle conversazioni | 0,70 | 0,11 | rileggeva tutta la conversazione per contare i messaggi nuovi, tre volte, e tutti i turni di ogni persona |
| Agenda dell'operatore | 0,46 | 0,04-0,20 | per ogni tappa scorreva tutte le tratte dell'azienda |
| Conferma di una visita | 0,75 | 0,25 | mancavano tre indici: il tempo cresceva con lo storico |
| Orari per una visita | 2,5 | 1,4-2,2 | mancava un indice, e gli stessi tre di sopra |
| Statistiche di un mese, una sede | 6-13 | 1,2 | confrontava ogni posto coperto con ogni giro |

Le stesse 76 letture, chieste al programma di prima e a quello nuovo sulla misura media, danno risposte identiche, a parte codici e scadenze generati ogni volta.

## Più persone insieme, misura grande

Su venti persone: dodici operatori, sette amministrativi, una Direzione. Ognuna fa una richiesta, aspetta la risposta e si ferma in media 4 secondi: è più in fretta di una giornata normale. «Calcoli»: altre persone che chiedono orari senza fermarsi mai.

| Persone | Calcoli | Processi del server | Richieste al s | Pagine p50 | Pagine p95 | Conferma p50 / p95 | Orari p50 / p95 | Processori server | Memoria MB | Non riuscite |
|---|---|---|---|---|---|---|---|---|---|---|
| 10 | 0 | 1 | 2,6 | 0,03 | 0,17 | 0,26 / 0,36 | 0,75 / 0,89 | 0,06 | 218 | 0 |
| 30 | 0 | 1 | 7,8 | 0,04 | 0,46 | 0,31 / 1,61 | 1,14 / 2,72 | 0,28 | 222 | 0 |
| 60 | 0 | 1 | 14,0 | 0,29 | 1,01 **oltre** | 1,16 / 3,42 | 3,86 / 5,66 **oltre** | 0,68 | 229 | 0 |
| 120 | 0 | 1 | 23,1 | 0,93 | 2,73 **oltre** | 2,97 / 5,48 | 10,90 / 12,97 **oltre** | 0,90 | 238 | 2 |
| 60 | 0 | 3 | 15,5 | 0,08 | 0,37 | 0,38 / 1,67 | 1,56 / 2,95 | 0,55 | 698 | 0 |
| 120 | 0 | 3 | 26,9 | 0,35 | 1,57 **oltre** | 1,37 / 3,51 | 3,77 / 13,17 **oltre** | 0,89 | 721 | 1 |
| 30 | 2 | 1 | 7,7 | 0,48 | 1,42 **oltre** | 1,59 / 3,54 | 4,81 / 8,04 **oltre** | 0,92 | 233 | 0 |
| 30 | 2 | 3 | 10,8 | 0,08 | 0,36 | 0,28 / 0,98 | 2,16 / 3,02 | 1,57 | 721 | 0 |

- Con **un processo**, com'era nell'ondata 2, le pagine restano nell'obiettivo fino a 30 persone; a 60 lo superano. Il calcolo degli orari occupa il processo e le altre richieste aspettano: con più processi e lo stesso database il problema sparisce. Due persone che chiedono orari senza sosta bastano a portare le pagine da 0,46 a 1,42 secondi.
- Con **tre processi** le stesse 30 persone con due calcoli restano nell'obiettivo, e anche 60 persone. A 120 i 4 processori, divisi fra server, database e prova, non bastano più.
- «Non riuscite»: due statistiche su 120 persone hanno risposto «altre statistiche sono in corso, riprovare», come previsto; con tre processi una lettura su 1.170 ha perso la connessione: causa trovata e corretta nell'ondata 3.
- Ogni visita confermata durante le prove, ricontrollata con le regole del programma, è fattibile.

La conferma supera 0,5 secondi al p95 già con 30 persone, in tutte le prove. L'ondata 3 ha trovato la causa: non due conferme che si aspettano, come si pensava, ma circa 160 piccole letture per conferma, in fila dietro ai calcoli degli orari nello stesso processo.

## Come si ripete

Da `backend/`, con `PYTHONPATH=src:.` e un PostgreSQL usa e getta:

```
python -m tests.benchmark_carico prepara grande --admin DSN
python -m tests.benchmark_carico singole grande --admin DSN --uscita singole_grande.json
python -m tests.benchmark_carico insieme grande --admin DSN --persone 10 30 60 120 --uscita insieme_grande.json
python -m tests.benchmark_carico insieme grande --admin DSN --persone 60 120 --durata 45 --processi 3 --uscita insieme_grande_3_processi.json
python -m tests.benchmark_carico insieme grande --admin DSN --persone 30 --calcoli 2 --processi 1 --uscita calcoli_grande.json
python -m tests.benchmark_carico tabelle insieme_grande.json
```

`prepara` chiede circa due minuti e 4 GB. Ogni file porta macchina, versioni, limiti e tutte le classi di richieste.

## Limiti

- Nessuna rete vera, nessun fornitore di strade, RabbitMQ spento: gli avvisi in tempo reale non sono nella misura.
- Gradini di un minuto: le ore di lavoro e il limite stanno nella parte dell'ondata 3.
- Poche misure per alcune classi: con meno di venti, il p95 è quasi il valore peggiore.

# Oltre il limite, guasti e ore di lavoro (ondata 3)

Stessa macchina e stessi dati della misura grande; server con **tre processi**, che ora sono quelli di partenza (DEC-217, DEC-218). Anche qui i tempi valgono solo per questa macchina.

## Dove si ferma e come si riprende (LD-03)

Gradini di 45 secondi, senza pause fra l'uno e l'altro.

| Persone | Richieste al s | Pagine p50 | Pagine p95 | Pagine max | Conferma p50 / p95 | Orari p50 / p95 | Memoria MB | Non riuscite |
|---|---|---|---|---|---|---|---|---|
| 30 | 7,9 | 0,06 | 0,22 | 0,45 | 0,34 / 0,45 | 0,79 / 1,60 | 693 | 0 |
| 60 | 14,9 | 0,09 | 0,58 | 1,62 | 0,38 / 1,62 | 3,39 / 4,62 | 704 | 0 |
| 120 | 24,4 | 0,67 | 2,40 | 8,35 | 2,31 / 5,73 | 13,03 / 21,77 | 730 | 4 |
| 240 | 32,6 | 2,94 | 7,92 | 14,25 | 5,03 / 12,37 | 24,64 / 44,54 | 772 | 9 |
| 480 | 31,4 | 9,08 | 23,76 | 39,69 | 2,48 / 15,75 | 33,44 / 48,68 | 824 | 17 |
| di nuovo 30 | 7,7 | 0,06 | 0,20 | 0,40 | 0,30 / 0,34 | 1,48 / 1,83 | 819 | 0 |

- Fino a circa **60 persone** insieme il programma risponde bene; a 60 le pagine sono già al limite dell'obiettivo (0,58 contro 0,5 secondi). Il massimo di lavoro è intorno a 32 richieste al secondo: da 240 a 480 persone non cresce più, si allunga solo l'attesa.
- Oltre il limite nessuna richiesta si perde e nessun processo cade: si aspetta, anche 40 secondi. Un tetto alle persone non c'è.
- «Non riuscite»: ventotto statistiche hanno risposto «altre statistiche sono in corso, riprovare», come previsto; due conferme hanno trovato l'orario preso da qualcun altro.
- Tornati a 30, i tempi sono quelli di prima.

## Picco: telefoni che tornano in rete e accessi (LD-04, LD-07)

150 telefoni rimandano insieme ciò che hanno raccolto senza rete (8 messaggi, di cui uno urgente, e fino a due arrivi a testa), 60 persone fanno l'accesso nello stesso momento, 30 stanno già lavorando.

- Smaltito tutto in **25 secondi**, con le code accese, venti calcoli lunghi e 50 urgenze nello stesso momento. Messaggi: 1.200 mandati, 1.200 registrati. Arrivi: 228 su 228. Metà dei telefoni ha mandato tutto due volte: nessun doppione.
- Tutti gli arrivi sono segnati da rivedere, come deve essere per chi risulta già in una visita: i dati erano quelli di una prova precedente. Alla prima prova, sugli stessi telefoni, erano 115 su 228.
- Le urgenze hanno aspettato al massimo 0,39 secondi. Fino a 513 avvisi in tempo reale in attesa di partire, tutti partiti.
- Chi stava lavorando ha visto pagine da 0,5 secondi, 3,5 al p95, per quei 25 secondi; prima e dopo circa 0,1. Chi entrava ha aspettato l'accesso 15 secondi, 19 al massimo.
- 10 accessi su 60 hanno ricevuto «troppi tentativi, riprovare»: dalla stessa azienda e dallo stesso indirizzo di rete se ne ammettono 20 alla volta, per fermare chi prova le password. In un ufficio vero servirebbero più di venti accessi nello stesso istante.

## Urgenze con i lavori pesanti in corso (LD-06, LD-08, ARCH-VAL-002)

Trenta calcoli da due secondi riempiono la coda lenta, lavori ordinari arrivano di continuo, e due urgenze al secondo per un minuto. I calcoli sono finti, con la durata di un report vero.

| Processi dei lavori | Urgenze p50 | Urgenze max | Ordinari max | Calcoli pesanti finiti | Memoria MB |
|---|---|---|---|---|---|
| separati, come nel programma | 0,06 | **0,16** | 0,61 | 30 su 30 | 248 |
| tutto in uno | 0,06 | **19,65** | 7,42 | 30 su 30 | 83 |

Separarli costa 165 MB e nessuna urgenza aspetta. Anche sotto un flusso continuo di urgenze i calcoli pesanti finiscono tutti, 29 su 30 già durante le urgenze.

## Guasti con le persone al lavoro (LD-09)

30 persone, 6 che confermano visite senza sosta, 24 telefoni che tornano in rete durante il guasto, 30 lavori in coda. Ogni guasto dura circa 15 secondi. Alla fine si contano visite, messaggi, arrivi, lavori ed eventi.

| Guasto | Secondi | Richieste non riuscite durante | Conferme riuscite | Lavori completati | Pagine p95 prima / dopo |
|---|---|---|---|---|---|
| servizio delle strade che non risponde | 18 | 0 | 43 | 30 su 30 | 0,71 / 0,94 |
| processo dei lavori ordinari ucciso | 18 | 0 | 51 | 30 su 30 | 0,41 / 0,80 |
| code ferme (RabbitMQ) | 24 | 0 | 63 | 35 su 35, cinque chiesti a code ferme | 0,55 / 0,75 |
| database spento di colpo | 20 | 296 | 41 | 30 su 30, due ripresi da capo | 1,53 / 1,28 |

- In tutti e quattro i casi: ogni conferma riuscita è una visita sola, completa e fattibile; 192 messaggi e 24 arrivi mandati, 192 e 24 registrati, senza doppioni; nessun evento rimasto da pubblicare.
- Solo il database spento si vede da fuori, e solo finché è spento: l'ultimo errore precede il riavvio. Con le altre parti ferme le pagine vanno avanti.
- Con le strade che non rispondono la ricerca degli orari dice che mancano i tempi di viaggio; le visite già pronte si confermano.
- Un lavoro interrotto dal guasto si ripete da capo: lo riprende il programmatore quando scade il suo posto, dopo cinque minuti. Nella prova il posto si fa scadere subito.
- Gli allarmi non si provano qui: coda bloccata e strade ferme hanno già le loro regole, provate nella CI. Arrivano a qualcuno solo in M12.

Il caso stretto, il database che cade proprio a metà di una conferma, non si lascia al caso: lo prova la CI in tre momenti (`test_database_cade.py`, FT-08).

## Ore di lavoro continuo (LD-05)

30 persone al lavoro, con un lavoro per coda al minuto e tutti che escono e rientrano ogni dieci minuti. Doveva durare due ore: l'ambiente di prova l'ha fermata dopo **104 minuti**, per un suo limite di tempo e non per un guasto. I campioni sono uno al minuto.

| Minuti | Pagine p50 | Pagine p95 (mediana dei minuti) | Memoria server MB | Connessioni al database | File aperti |
|---|---|---|---|---|---|
| 1-10 | 0,05 | 0,22 | 746 → 830 | 20 | 87 |
| 10-40 | 0,06 | 0,28 | 830 → 887 | 22 | 89 |
| 40-70 | 0,06 | 0,31 | 887 → 929 | 24 | 89 |
| 70-104 | 0,06 | 0,34 | 929 → 971 | 24 | 88 |

- 46.629 richieste, nessun errore: nove risposte «conflitto», come quando un orario è già stato preso. Nessun evento o lavoro nuovo rimasto fermo, code vuote a ogni controllo, nessuna transazione dimenticata aperta, processi dei lavori fermi a 83 MB.
- **La memoria del server cresce**, sempre più piano: circa 1 MB al minuto nell'ultima mezz'ora, su un limite di 1,5 GB. Una misura a parte ha contato gli oggetti tenuti dal programma: dopo ogni giro di richieste sono gli stessi (circa 309 mila), e 40-60 MB per processo tornano liberi appena si chiedono indietro al sistema. Sembra quindi memoria non restituita, non dati trattenuti; se si fermi da sola in una giornata intera non è provato, e si ricontrolla in M12.
- Anche il p95 sale un po', restando nell'obiettivo. Nella mediana non si vede.
- Il database è cresciuto di 320 MB, quasi tutti tempi di viaggio già calcolati: valgono al massimo 24 ore e si cancellano quando scadono, quindi non si accumulano per sempre.

## Registri e misure (ARCH-VAL-020)

- Una lettura breve chiede 9,9 millisecondi con registri e misure e 9,7 senza.
- 865 righe di registro per 661 richieste, 258 byte l'una. Cercati nomi, password, chiavi di accesso, parole cercate, indirizzi e telefoni: nessuno.
- 319 serie di misure, nessuna con un codice di persona, azienda o visita. Si raccolgono in 21 millisecondi.

## Come si ripete

Dopo `prepara grande`, con `HCM_BROKER_URL` su un RabbitMQ usa e getta; `guasti` ferma davvero PostgreSQL e le code di quella macchina, quindi mai dove c'è altro:

```
python -m tests.benchmark_limite limite --durata 45 --admin DSN --uscita limite.json
python -m tests.benchmark_limite picco --durata 75 --admin DSN --uscita picco.json
python -m tests.benchmark_limite lavori --admin DSN --uscita lavori.json
python -m tests.benchmark_limite guasti --durata 80 --pgdata CARTELLA --admin DSN --uscita guasti.json
python -m tests.benchmark_limite durata --minuti 120 --admin DSN --uscita durata.json
python -m tests.benchmark_limite registri --persone 60 --durata 45 --admin DSN --uscita registri.json
```
