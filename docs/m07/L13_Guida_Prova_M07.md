# L13 — Guida alla prova delle novità di M07

Per il titolare. Continua la [guida di M06](../m06/L13_Guida_Prova_Hub.md): stessa demo, stessi accessi, stessi dati **inventati**.
Per installare, avviare e spegnere valgono i suoi punti A, B, C ed E. Serve circa mezz'ora in più.

Se avevi già creato la demo prima del 26/12, scarica di nuovo il progetto (punto A4), poi `bash scripts/demo.sh azzera`, scrivi
`SI`, e di nuovo `bash scripts/demo.sh`. Cancella solo i dati inventati della demo.

Entra come `laura.conti`. Conviene fare le prove in quest'ordine, dopo quelle della guida di M06.

## 1. Il giro con due case

1. In «Visite» cerca `Serra` (se non c'è premi «Settimana dopo») e apri la visita.
2. Guarda la tabella del giro: partenza dalla sede, la casa di Moretti, quella di Serra, rientro.

**Deve succedere:** la squadra va da una casa all'altra senza ripassare dalla sede. I minuti di strada sono inventati.

## 2. Una serie: chi ci va

1. In «Inizio» apri la richiesta di **Igiene personale** di Fontana Piero e premi «Proponi per la serie».
2. Leggi la riga «Chi ci va».

**Deve succedere:** il sistema cerca di mandare sempre la stessa persona, se non costa molta strada in più. Le date per cui
la sede non ha ancora i turni si vedono invece con la serie di Logopedia della guida di M06 (prova 2): stanno in una riga a
parte e non sono dichiarate impossibili.

## 3. Un'urgenza

1. In «Inizio» apri la richiesta urgente di **Mobilizzazione a due** di Costa Emilio e premi «Cerca slot».
2. Leggi dove il sistema ha cercato: prima fra le squadre che hanno già un giro quel giorno, poi con una partenza dalla sede.
3. Su un orario premi «Anteprima e conferma».

**Deve succedere:** se una visita già confermata ritarderebbe, lo vedi scritto prima, con i minuti, e devi sentire anche quel
paziente. Senza la tua conferma non cambia nulla.

## 4. Un operatore manca (UA-04)

1. In «Visite» apri di nuovo quella di Serra e segnati giorno e operatore.
2. In alto premi «Operatori» e apri quell'operatore. In «Registra un'assenza» scegli «Assenza imprevista», dalle 00:00 alle 23:00
   di quel giorno, e premi «Registra assenza».
3. Il sistema dice che due visite confermate non si possono più fare così. Premi «Cerca come riorganizzarle».
4. Confronta gli scenari (al massimo tre), aprine uno, scegli il motivo e premi «Conferma lo scenario».

**Deve succedere:** fino all'ultimo passo nessuna visita cambia. Dopo, tutte e due hanno un altro operatore; se l'orario non cambia
non serve sentire i pazienti.

## 5. Sguardo libero

Apri una visita e prova a segnalare un ritardo; in «Veicoli» prova a fermare un mezzo durante un giro. Segna parole poco chiare,
passaggi di troppo, attese troppo lunghe.

## Esiti

| # | Prova | Esito (va bene / non va / non provata) | Note |
|---|---|---|---|
| 1 | Giro con due case | | |
| 2 | Serie: chi ci va | | |
| 3 | Urgenza | | |
| 4 | UA-04 operatore assente | | |
| 5 | Sguardo libero | | |

Basta scrivere gli esiti nel thread, anche con parole tue.

Stato: **NOT_RUN** finché il titolare non fa la prova. I passi da 1 a 4 li esegue anche un browser automatico contro il server
vero (`frontend/test/reale/hub.spec.ts`); non sostituisce la prova.
