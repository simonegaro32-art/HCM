# W-REP-002 — record di M10 (ondata 1)

Record unico dell'ondata 1: W-REP-002, W-REP-008 e parti di W-REP-001, W-REP-006 e W-REP-009.
Piano: DoR §4 ([01_DoR_M10.md](../01_DoR_M10.md)); decisioni DEC-191…194. Server, hub e prove in una sola PR, nessuna migrazione.

## Che cosa cambia

La Direzione ha nell'hub la pagina «Statistiche»: sceglie un periodo e le sedi e legge come sono andate le visite. Richieste e prestazioni, esiti, puntualità, durata, attesa, urgenze, continuità e motivi.

Ogni numero dice su quanti fatti è calcolato. Se un dato manca c'è scritto «Non calcolabile» e perché, mai zero. Nessun numero riguarda un singolo operatore.

## Evidenze

| Parte | Dove si prova |
|---|---|
| Esempi del dizionario, calcolo indipendente, due sedi, cambio dell'ora, rettifica, riapertura, trasferimento, priorità cambiata dopo | `backend/tests/test_statistiche_api.py` |
| Accesso, sedi del mandato, altra azienda, rifiuti registrati | `backend/tests/test_statistiche_api.py`, `test_sede_architettura.py`, `test_wipe_remoto.py` |
| Limite di tempo sulla lettura vera; coda con un limite; richiesta urgente creata durante un calcolo | `backend/tests/test_statistiche_api.py` |
| Pagina: domanda inviata, numeri, dati mancanti, avvisi, errori | `frontend/test/unit/statistiche.test.tsx` |
| Pagina contro il server vero, con i dati della demo | `frontend/test/reale/hub.spec.ts` (CI) |

Misura locale (2027-01-01, una volta, database usa e getta, nessun altro carico): 60.020 visite, due sedi, un anno: 1,2 secondi.

NOT_RUN: misura con molto carico insieme (ST-T31 completo, ondata 5); prova guidata con il titolare (L13, ondata 6); contrasto e audit WCAG (UX-TBD-12).

## Revisioni

- `/code-review medium`: 2 rilievi, corretti. Un anno con troppe cifre faceva cadere la pagina; cambiare la priorità di una richiesta riscriveva le urgenze dei mesi passati.
- `domain-architect` (DEC-26): 10 rilievi, nessuna lettura possibile fra aziende o sedi. Corretti otto, fra cui: posto unico per azienda e attesa con un limite; visite senza esito dichiarate accanto alla percentuale; prestazione inesistente rifiutata invece di contare zero. Gli altri due sono nei residui.
- `silent-failure-hunter`: 3 rilievi, corretti: puntualità e durata dicono quante visite mancano; nessuna connessione libera dà un messaggio chiaro; il limite di tempo vale per tutte le letture.
- `pr-test-analyzer`: 6 rilievi sulle prove, tutti accolti: coorti a cavallo del mese, visita spostata e squadra cambiata, sedi con fusi diversi, dati insufficienti, prova reale sul filtro delle sedi, attesa fissa tolta.
- `/security-review`, letta dall'autore senza sotto-revisori: nessun rilievo. Frammenti SQL costanti e ogni valore come parametro; ruolo e sedi riletti dal database a ogni richiesta.
- `type-design-analyzer` non eseguito a parte.
- CI: il primo giro ha trovato due prove da sistemare. Il limite di tempo ora si imposta come nel resto del progetto (`SET LOCAL`); il controllo di ruolo delle statistiche è aggiunto all'elenco dei controlli conosciuti di `test_tenant_percorso.py`, che ne verifica la forma come per gli altri quattro. Una prova dell'hub sull'archivio dei messaggi scriveva prima che si potesse cercare: ora aspetta.

## Da confermare con la firma di G-M10

- DEC-192: come si contano le prestazioni quando una ricorrenza viene terminata o modificata (TBD-STAT-01).
- DEC-193: puntuale vuol dire cominciata entro l'orario concordato, senza minuti di tolleranza.
- DEC-194: la pagina non nasconde i numeri piccoli. Va valutato prima dei dati reali (TBD-STAT-06).

## Residui

- la continuità si calcola solo per le visite con un operatore: con due, un telefono registra per tutti e non si sa chi ha fatto che cosa (TBD-STAT-02);
- una ricorrenza modificata da tre giorni a uno toglie le date vecchie dalla domanda; una terminata le lascia;
- una registrazione contestata, ancora da risolvere nei conflitti, conta come visita senza esito;
- la durata di una visita riaperta comprende anche il tempo in cui era chiusa;
- l'esempio E-01 del dizionario ha il recupero di una visita interrotta: nel sistema si recupera solo una visita non eseguita, e la prova è adattata;
- un JSON illeggibile riceve 422 prima del controllo sul ruolo, senza registro: non esce nessun dato;
- periodo massimo, letture insieme, attesa e tempo massimo sono valori provvisori (TBD-STAT-08);
- niente confronti, andamento, grafici né esportazioni: ondate 4, 5 e 6.
