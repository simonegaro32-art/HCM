# W-CHT-013 — record di M09 (ondata 6)

Record unico dell'ondata 6: W-CHT-013, W-CHT-015, verifica integrata UA-09, demo e gate.
Piano: DoR §9 ([01_DoR_M09.md](../01_DoR_M09.md)); decisioni DEC-189 e DEC-190. Server, hub, app e prove in una sola PR (#173), nessuna migrazione.

## Che cosa cambia

Quando l'operatore è in turno, l'app gli dice in alto quanti messaggi e annunci ha da leggere, anche dentro una visita o in pausa. Fuori turno, fra le due parti di un turno spezzato o in assenza non richiama l'attenzione. Al rientro dice che cosa è arrivato prima.

L'ufficio, scrivendo a chi non è in turno, legge che l'app adesso non lo segnala. Il messaggio parte lo stesso.

## Evidenze

| Parte | Dove si prova |
|---|---|
| Turno spezzato, pausa, urgente nell'intervallo, assenza, trasferimento; ufficio e telefono d'accordo | `backend/tests/test_avvisi_in_turno_api.py` |
| Stessa regola sul telefono, riepilogo, turno che comincia o finisce senza rete | `mobile/test/novita.test.ts`, `mobile/test/avvisi.test.ts` |
| Frase nell'ufficio | `frontend/test/unit/messaggi.test.tsx` |
| UA-09 con server vero: urgente, presa in carico, passaggio automatico, soluzione, annuncio | `frontend/test/reale/comunicazioni.spec.ts` |
| App vera sull'emulatore: striscia durante la visita, ricerca nell'archivio | `scripts/ci/android_emulatore.sh` |

NOT_RUN: notifica ad app chiusa (API-T27, ARCH-VAL-014, INF-T18, UXT-043: manca il fornitore, TBD-23); telefono vero; prova guidata con il titolare (L13).

UA-09 automatica gira all'ora della CI: prova che telefono e ufficio dicano la stessa cosa in quel momento, in turno o fuori. I due casi insieme li prova `test_avvisi_in_turno_api.py`, con l'orologio finto.

## Revisioni

- `/code-review medium`: 3 rilievi. Corretti due: se il turno cominciava senza rete la striscia non compariva; l'ufficio leggeva «resta da leggere» anche per chi non può ricevere. Il terzo (senza PER-041 niente striscia) è una scelta: DEC-189 p.5.
- `domain-architect` (DEC-26): 10 rilievi, nessuna lettura possibile fra aziende o sedi. Corretti otto: la durata di una risposta si misura sull'ora della sede e non su quella del telefono; senza turni salvati si tace; il riepilogo non dice più «non eri in turno» di un messaggio arrivato nella prima parte del turno; la sede di prima non sa se chi è trasferito sta lavorando; turno di notte a cavallo del mese. Gli altri due sono dichiarati in DEC-189 e nei residui.
- Controllo di sicurezza sul diff, fatto dall'autore con la guida di `/security-review`: nessuna vulnerabilità trovata.
- `silent-failure-hunter` e `pr-test-analyzer` non eseguiti a parte.
- CI: nei primi due giri tre controlli rossi per novità esterne sulle librerie, non per il codice (DEC-190). Nel secondo giro la prova sull'emulatore è passata.

## Da confermare con la firma di G-M09

- DEC-189: l'ufficio vede se un operatore non è in turno adesso. Riguarda chi lavora: va mostrato al titolare prima dei dati reali.

## Residui

- ad app chiusa, o col telefono in tasca, non arriva niente: serve un fornitore esterno (TBD-23);
- a turno finito la striscia può restare al più due minuti, se intanto manca la rete;
- la presa in carico di un urgente si legge nella Chat, ma non fa comparire la striscia;
- chi non può ricevere gli avvisi (PER-041) non vede la striscia, e l'ufficio non lo sa;
- gli strumenti per costruire l'app (non l'app) hanno 17 avvisi con eccezione **fino al 2027-01-22**: dal 2027-01-10 vanno aggiornati, altrimenti dal 23 gennaio la CI diventa rossa (DEC-190).
