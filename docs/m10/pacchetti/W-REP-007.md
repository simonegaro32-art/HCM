# W-REP-007 — record di M10 (ondata 5)

Record unico dell'ondata 5: report e file di W-REP-007, calcoli lunghi e risultati temporanei di W-REP-009, approfondimento di W-REP-006.
Piano: DoR §8 ([01_DoR_M10.md](../01_DoR_M10.md)); decisioni DEC-205…208. Server, hub e prove in una sola PR, migrazione 0072.

## Che cosa cambia

Sotto i numeri delle statistiche la Direzione scarica gli stessi numeri in PDF, Excel o CSV, e può «approfondire» un numero: vederlo nel tempo, sede per sede, o aprire una sede o una parte del periodo, e tornare indietro.

La pagina «Report» tiene i modelli: le scelte di un report che si rifà ogni mese. Si preme «Prepara», si controlla il periodo e dopo poco il report è pronto per un'ora. Niente parte da solo e niente si manda a nessuno.

Una domanda lunga va in coda: la pagina lo dice e si può smettere di aspettare.

## Evidenze

| Parte | Dove si prova |
|---|---|
| Stessi numeri, unità, basi e conteggi nei tre formati; come li mostra Excel; formule, nomi strani, numeri nascosti, totali parziali | `backend/tests/test_statistiche_file.py` |
| Coda, limiti, richieste insieme, fotografia unica, guasti, scadenza; permessi, sede o ruolo tolti, account sospeso; un modello per due periodi; registro di sicurezza | `backend/tests/test_statistiche_report_api.py` |
| Tabelle, permessi del database, RLS, ritorno indietro; cancellazione con l'account | `backend/tests/test_migrazione_0072.py`, `backend/tests/test_isolamento_inventario.py`, `backend/tests/test_hub_personale_api.py` |
| La coda P4 piena non ferma le urgenze; con tutti i posti ordinari e delle statistiche occupati il server risponde come prima | `backend/tests/test_jobs.py`, `backend/tests/test_architettura.py` (serve RabbitMQ) |
| Pagina, attese, errori, modelli, approfondimento | `frontend/test/unit/statisticheReport.test.tsx` |
| Approfondire, salvare un modello, preparare un report con il processo vero e leggerne il CSV | `frontend/test/reale/hub.spec.ts` (solo in CI) |

Misura ST-T31 (2027-01-02, locale, database usa e getta: un anno, 3.650 giri, 17.600 visite; un report di 12 mesi in un processo a parte). Creare un'urgenza: metà delle richieste entro 23 millisecondi e 95 su 100 entro 27, con e senza il report in corso (361 richieste). Il report: 9,8 secondi. Un anno senza confronti, subito: 2,0 secondi. File: PDF 118 ms (13 pagine), Excel 96 ms, CSV 37 ms. È una misura a mano su una macchina sola: nessuna prova automatica la ripete.

Durante la misura è emerso un difetto di prima: con certi dati i costi di un anno non si calcolavano entro 15 secondi, perché il database confrontava tutte le tratte con tutti i mezzi. Corretto in `statistiche_economia.py` (`tratte AS MATERIALIZED`): circa 1 secondo.

Pagine guardate a 1280 e 390 pixel con dati inventati; PDF ed Excel aperti e guardati.

NOT_RUN: prova guidata con il titolare (L13, ondata 6); contrasto e audit WCAG (UX-TBD-12); file aperti con Microsoft Excel (provato LibreOffice).

## Revisioni

- `/code-review high`: 8 rilievi, tutti corretti. I più importanti: un report pronto poteva sparire prima dell'ora; l'attesa in coda consumava l'ora; un totale parziale non era segnalato nei confronti.
- `/security-review`, letta dall'autore senza sotto-revisori: nessun rilievo.
- `domain-architect` (DEC-26): 7 rilievi, nessuno su isolamento, permessi o migrazione. Corretti: filtri e stato del periodo nel CSV, report chiesto nel registro di sicurezza, pulizia garantita, limite alla scrittura dei file, errori del programma non più attribuiti alle scelte. Motivati e registrati: un solo posto P4 per tutte le aziende (DEC-206), avviso di esportazioni anomale (DEC-207).
- `silent-failure-hunter`: 12 rilievi, 11 corretti. Motivato: il registro dice che il file è stato concesso, non che è arrivato.
- `pr-test-analyzer`: 8 prove mancanti, tutte aggiunte; corretto anche un «-0» nel CSV.
- `type-design-analyzer` non eseguito a parte.

## Da confermare con la firma di G-M10

- DEC-205: i risultati restano un'ora, solo per chi li ha chiesti.
- DEC-206: quando un calcolo va in coda, e quanti insieme.
- DEC-207: che cosa c'è nei file e che cosa resta nel registro.
- DEC-208: modelli personali, nessun invio; approfondire senza arrivare alle visite o alle persone.

## Residui

- limiti provvisori su tempi, coda e durata dei risultati (TBD-STAT-06, TBD-STAT-08);
- con giorni e sedi separati, ora anche in un file, i numeri di una persona o di una visita sola si vedono più facilmente (TBD-STAT-06, da chiudere prima dei dati reali);
- soglia per gli scaricamenti insoliti di statistiche (TBD-22);
- i risultati di un'azienda disattivata si cancellano solo alla riattivazione;
- il PDF scrive con i caratteri dell'Europa occidentale: le lettere che non ha diventano la più simile o «?»;
- nessuna prova automatica sulla durata (ST-T31);
- esportazioni operative, compresi elenco dei pazienti e comunicazioni: ondata 6 (W-HUB-013).
