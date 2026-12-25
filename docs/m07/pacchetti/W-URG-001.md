# W-URG-001 — record di M07 (ondata 4)

Record unico dell'ondata 4: W-TER-001, W-TER-002, W-OPT-005 (urgenze), W-OPT-006, W-URG-001 e W-URG-002.
Piano: DoR §7 ([01_DoR_M07.md](../01_DoR_M07.md)); decisioni DEC-129…132. Server, migrazione 0056 e hub in una sola PR.

## Che cosa cambia

Per una richiesta urgente il sistema guarda prima le squadre che hanno già un giro quel giorno, anche se sono già partite. Se serve, propone di far cominciare un po' più tardi le visite che vengono dopo: al massimo 30 minuti (l'azienda o la sede può scegliere da 5 a 60). Poi guarda le squadre che possono partire dalla sede.

Ogni proposta dice quali visite ritardano e di quanto. Si conferma solo se ogni paziente coinvolto ha accettato il nuovo orario. L'orario concordato resta scritto; accanto compare quello previsto.

Una richiesta ordinaria non ritarda mai nessuno, come prima.

## Evidenze

| W | Dove si prova |
|---|---|
| W-OPT-006, W-URG-001 | `backend/tests/test_urgenze.py`: soglia esatta, un secondo oltre, somma, numero di visite, 100 casi casuali confrontati con un programma indipendente |
| W-TER-001, W-TER-002, W-OPT-005 | `backend/tests/test_urgenze.py` e `test_urgenze_api.py`: giro partito, visita in corso, ordine dei livelli, riesame periodico |
| W-URG-002 | `backend/tests/test_urgenze_api.py`: verifica mancante, rifiutata, vecchia, di troppo; replica; nessuna scrittura a metà; `test_migrazione_0056.py`: gli stessi divieti nel database |
| Hub | `frontend/test/unit/urgenze.test.tsx`, `amministrativo.test.tsx`; `frontend/test/browser/hub.spec.ts` in un browser vero |

## Revisioni

Revisione DEC-26 (`domain-architect`): nessun rilievo bloccante, 2 medi e 8 bassi.
- Corretti con una prova: cambiando mezzo o squadra a una visita ritardata il ritardo approvato spariva in silenzio; valeva una telefonata fatta prima di conoscere il nuovo orario; una modifica accettava una telefonata più vecchia di quella del ritardo; il motivo era sbagliato quando un parametro cambia dopo la partenza; il massimo di 60 minuti ora è anche nel database.
- Corretto senza una prova dedicata: un indice per leggere l'orario previsto negli elenchi.
- Precisati nelle decisioni: tempo della ricerca (DEC-131) e finestra del paziente (DEC-129).
- Dichiarato fra i residui: il ritardo non passa al giro successivo.

@@REV2@@

## Residui

- la squadra già in giro va avvisata a voce: notifiche e presa visione sono di M08; l'hub lo ricorda prima e dopo la conferma;
- il ritardo si ferma al giro in cui entra l'urgenza: se farebbe tardare anche il giro successivo della stessa squadra, quella posizione si scarta (MAT-019, con la riorganizzazione dell'ondata 6);
- se margini o tempi di strada cambiano dopo la partenza, in quel giro non si inserisce più nulla e l'hub dice perché;
- la posizione delle squadre è quella del piano, non quella reale (M08);
- dopo la partenza le visite del giro, compresa l'urgenza appena inserita, non si modificano né si annullano dall'hub (DEC-119 p.11, M08);
- la riorganizzazione di altre visite è dell'ondata 6: l'hub dice che non è disponibile;
- le proposte sono in ordine di strada in più, non di arrivo più presto (DEC-131): il titolare può cambiare idea;
- un ritardo approvato resta anche se l'urgenza si annulla (DEC-130 p.4);
- soglie provvisorie (TBD-01, TBD-08) e tempi di viaggio finti (DEC-88, TBD-25).
