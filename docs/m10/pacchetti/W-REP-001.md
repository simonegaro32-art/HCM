# W-REP-001 — record di M10 (ondata 4)

Record unico dell'ondata 4: personalizzazione di W-REP-001, confronti di W-REP-006 e andamento nel tempo di W-REP-002…005.
Piano: DoR §7 ([01_DoR_M10.md](../01_DoR_M10.md)); decisioni DEC-202…204. Server, hub e prove in una sola PR, migrazione 0071.

## Che cosa cambia

Nella pagina «Statistiche» la Direzione sceglie che cosa vedere: i numeri del periodo, il confronto con un altro periodo, il confronto fra le sedi, o l'andamento di un indicatore per giorno, settimana o mese. La differenza fra due periodi c'è solo quando i due numeri si possono confrontare; altrimenti la pagina dice perché. Le sedi hanno un grafico a barre e l'andamento una linea, sempre con la tabella.

Ognuno può disporre la pagina come vuole e salvare fino a 10 viste. Una vista ricorda le scelte, non i numeri, e la vede solo chi l'ha salvata.

## Evidenze

| Parte | Dove si prova |
|---|---|
| Ogni parte è uguale alla stessa domanda fatta da sola; operatore in due sedi; rapporto ponderato; sede di un'altra azienda; differenze; limiti | `backend/tests/test_statistiche_confronti_api.py` |
| Disposizione e viste: solo Direzione, solo le proprie, scritture insieme, valori non ammessi | `backend/tests/test_statistiche_cruscotto_api.py` |
| Tabella, permessi del database, RLS, ritorno indietro | `backend/tests/test_migrazione_0071.py`, `backend/tests/test_isolamento_inventario.py` |
| Pagina, grafici, viste | `frontend/test/unit/statisticheConfronti.test.tsx`, `frontend/test/unit/statistiche.test.tsx` |
| Le sedi e i 14 giorni tornano con il totale; la vista salvata si ritrova entrando di nuovo, contro il server vero | `frontend/test/reale/hub.spec.ts` |

Misura locale (2027-01-02, database usa e getta; 10 operatori, 3.650 giri, 18.250 visite, un anno, tutti gli indicatori): un periodo 1,5 secondi; con un altro periodo 1,5 in più; due sedi 3,0; 12 mesi 4,6; 31 giorni 5,4; 31 settimane 6,7. Il limite è 45 secondi in tutto. Serve `plan_cache_mode = force_custom_plan` in `statistiche.py`: senza, il database dalla sesta lettura uguale sceglie un piano generico e due sedi richiedevano 12,5 secondi. Nessuna prova automatica lo protegge.

La pagina è stata guardata a 1280 e 390 pixel con i dati inventati della demo.

NOT_RUN: misura con molto carico insieme (ST-T31 completo, ondata 5); prova guidata con il titolare (L13, ondata 6); contrasto e audit WCAG (UX-TBD-12).

## Revisioni

- `/code-review high`: 5 rilievi, tutti corretti: viste con sedi tolte o con una sede sola, 28 febbraio nell'anno prima, pagina aperta dopo mezzanotte, vista cambiata durante un salvataggio.
- `/security-review`, letta dall'autore senza sotto-revisori: nessun rilievo.
- `domain-architect` (DEC-26): 5 rilievi, nessuno su isolamento, sedi o migrazione. Corretti tutti. Il più importante: con un periodo non finito ora non si confrontano nemmeno le percentuali. L'andamento disegna i giorni futuri solo per ciò che è già previsto.
- `silent-failure-hunter`: 4 rilievi, tutti corretti: filtro di una vista che non si vedeva, visite senza esito, tariffe che mancano nell'altro periodo, nome di vista rifiutato.
- `pr-test-analyzer`: 6 prove mancanti, tutte aggiunte; nessun difetto trovato. Resta debole la prova sul tempo massimo in tutto: si ferma alla prima lettura.
- `type-design-analyzer` non eseguito a parte.

## Da confermare con la firma di G-M10

- DEC-202: come si confrontano sedi e periodi, e i limiti.
- DEC-203: quando una differenza si mostra e quando no.
- DEC-204: la pagina e le viste sono personali, nemmeno un'altra Direzione le vede.

## Residui

- REQ-REP-001 e REQ-REP-006 chiedono anche di esportare: ondata 5 (W-REP-007);
- REQ-REP-006 chiede di «approfondire»: oggi si fa scegliendo una sede o un periodo più corto; l'elenco delle visite dietro un numero non c'è, da decidere nell'ondata 5;
- una vista che ricorda un indicatore tolto in una versione futura si lascia fuori, e si perde al salvataggio successivo;
- le parti si leggono una dopo l'altra, non in un'unica fotografia: se i fatti cambiano durante il calcolo possono differire dal totale;
- limiti provvisori su numero di parti e tempi (TBD-STAT-08);
- con giorni e sedi separati i numeri piccoli sono più frequenti: si vede più facilmente il lavoro o il costo di una persona sola (TBD-STAT-06, da chiudere prima dei dati reali);
- motivi, qualifiche e prestazioni non si confrontano uno per uno;
- lavori P4 e cache nell'ondata 5 (W-REP-009): un confronto lungo occupa una lettura del server finché non finisce;
- nessuna prova automatica sulla durata del calcolo di un anno (ST-T31, ondata 5).
