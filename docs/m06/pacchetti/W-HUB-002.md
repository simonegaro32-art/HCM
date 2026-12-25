# W-HUB-002 — record di M06 (ondata 7)

Record unico dell'ondata 7: W-HUB-002, W-HUB-001, W-HUB-010, W-HUB-015, W-HUB-014, W-HUB-012, W-HUB-018, il resto di
W-HUB-011 (presenza) e di W-HUB-029 (pazienti con visite).

## W-HUB-002 — piano

DoR §11 ([01_DoR_M06.md](../01_DoR_M06.md)); decisioni DEC-111…118. Server, migrazione, hub, demo e prove reali in una sola PR.

## W-HUB-002 — evidenze e residui

Le prove di ogni CA sono nella tabella del DoR §11.0. In più:

| Prova | Esito |
|---|---|
| Suite completa del server in locale (4 gruppi, PostgreSQL 16) prima delle revisioni | 2.554 PASS, 22 saltati |
| Test unitari dell'hub, dopo tutte le correzioni | 453 PASS |
| Playwright con API simulata (anche le pagine nuove da tastiera) | 22 PASS |
| Playwright contro API e PostgreSQL veri (UA-01, UA-02, UA-05, UA-12, pagina iniziale, viste e storico) | 6 PASS, ripetute su due demo nuove |
| Job `hub-reale` su GitHub (PR #153): stesse 6 prove su macchina pulita | PASS |
| Passi della [guida L13](../L13_Guida_Prova_Hub.md) nell'ordine scritto (conflitto con rimedio, account: creazione, primo accesso, delega, sospensione, riattivazione), script usa e getta contro il server vero | PASS; verifica in due passaggi non provata |
| Immagini Docker e pacchetti Python della demo disponibili per Mac con chip Apple (arm64) | PASS sull'elenco delle piattaforme; avvio su un Mac vero NOT_RUN |

Difetti trovati solo grazie al server vero, corretti: nessun compose dichiarava l'indirizzo dell'hub fra le origini ammesse
(ogni accesso dal browser sarebbe stato rifiutato con 403); l'anteprima della conferma mostrava un pezzo di identificativo
al posto del nome del veicolo.

Revisione DEC-26 (`domain-architect`): nessun rilievo bloccante, 1 alto (dopo un ripristino da backup restavano i dati
dell'hub di un account anonimizzato), 3 medi (ricerche senza audit, stallo possibile fra presenze scadute, decisioni da
registrare), 5 bassi. Corretti tutti; per i nomi di pazienti scritti a mano nel titolo di una vista resta l'avviso nel modulo.
`code-reviewer`: 9 rilievi (vista riportata ai filtri vecchi, esito perso cambiando visita, bozze doppie dopo una risposta
persa, filtro paziente invisibile, ora legale nello storico, lunghezza dei nomi, porta della demo, paziente tolto da una
bozza per un errore di rete, lettura della sede vecchia). Corretti tutti. Hanno un test proprio la vista e le bozze con
risposta persa; gli altri sette no.

Checklist `hcm-design` §7: nessun elemento vietato, solo token, tastiera e focus provati nelle pagine nuove, stati vuoto,
caricamento ed errore presenti. Contrasto AA misurato con uno strumento: NOT_RUN. Audit WCAG: NOT_RUN (UX-TBD-12).

La prima CI ha trovato la prova da tastiera instabile: partiva prima che la pagina iniziale fosse caricata. Ora aspetta il pulsante
della pagina, stessi controlli (8 ripetizioni PASS).

Residui:
- mappa nella pagina iniziale: M08; conservazione effettiva dei pazienti: M11, quando TBD-13 fissa una durata (DEC-118);
- la proposta per una serie può richiedere un cambio di veicolo da approvare: il messaggio rimanda a «Cambia a mano»;
- l'ora della verifica col paziente ha la precisione del minuto: modificare una visita nello stesso minuto in cui è stata
  confermata viene rifiutato con un messaggio chiaro;
- l'esportazione dei dati di un account non elenca ancora bozze e viste (contengono riferimenti a pazienti): da decidere in M11;
- durante una conferma si può ancora lasciare la pagina dal menu in alto: l'esito si rivede riaprendo la visita;
- valori provvisori di DEC-111…116.
