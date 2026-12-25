# W-OPT-007 — record di M07 (ondata 1)

Record unico dell'ondata 1: W-OPT-007, W-OPT-008, W-OPT-009, W-OPT-010 e la parte ordinaria di W-OPT-005.
Piano: DoR §4 ([01_DoR_M07.md](../01_DoR_M07.md)); decisioni DEC-119…121. Server, migrazione e hub in una sola PR.

## Che cosa cambia

Prima ogni visita era un viaggio a sé: sede, casa, sede. Ora più visite possono stare nella stessa uscita, con il tragitto da una casa alla successiva. Il sistema propone di aggiungere la visita nuova a un'uscita già confermata quando costa meno di un'uscita separata.

## Evidenze

| W | Dove si prova |
|---|---|
| W-OPT-007 | `backend/tests/test_giri.py` (margine su ogni tratta, minimo e massimo, margine disattivato, rientro intermedio) |
| W-OPT-008 | `backend/tests/test_slot.py`, `test_giri.py` |
| W-OPT-009 | `backend/tests/test_giri_oracolo.py`: 60 casi casuali contro l'enumerazione completa, con un controllo positivo sul numero di unioni |
| W-OPT-010 | `backend/tests/test_giri_api.py` |
| W-OPT-005 | `test_giri_api.py`: conferma, modifica, annullamento, richieste insieme, due aziende |

Migrazione: `backend/tests/test_migrazione_0053.py`. Hub: `frontend/test/unit/giro.test.tsx`, `modifica.test.tsx` e la prova contro il server vero in `frontend/test/reale/hub.spec.ts` (due visite vicine nello stesso giro).

## Revisioni

Revisione DEC-26 (`domain-architect`): nessun rilievo bloccante, 2 medi e 5 bassi.
- Corretti con una prova: conferma dopo la nuova ora di partenza (il validatore la rifiuta), stallo fra annullamento e fermo del mezzo (risorse bloccate per prime), condizione della migrazione legata al giro di provenienza, fattibilità conservata nello storico delle visite vicine, didascalia del giro di una visita annullata.
- Corretto senza una prova dedicata: errori delle occupazioni tradotti in 409 (nessun percorso noto ci arriva).
- Motivato: visite non più annullabili dalla partenza del giro (DEC-119 p.11, residuo).

`code-reviewer`: 1 rilievo importante e 2 minori, corretti. Ricerca e conferma ora scartano le stesse partenze già passate; a parità di costo vince sempre l'uscita separata, anche con un operatore preferito nel giro.
Non eseguiti come revisioni a sé: security-review, silent-failure-hunter, pr-test-analyzer, type-design-analyzer (temi affidati alle due revisioni sopra).

## Residui

- due visite nuove della stessa proposta non si uniscono fra loro, e un giro confermato si usa una volta sola per proposta: ondata 3;
- i rimedi ai conflitti riguardano la singola visita, non l'intero giro: ondata 6;
- quando una visita entra in un giro o ne esce, la versione delle altre visite del giro cresce: chi ne aveva aperta una in modifica deve ricalcolare l'anteprima;
- coefficienti di costo provvisori (TBD-07) e tempi di strada finti (DEC-98 p.3): la scelta dell'uscita va rivista con tempi veri, ondata 2;
- dopo la partenza del giro le visite successive non si annullano né si modificano, anche se il paziente disdice in tempo: M08;
- urgenze: ondata 4 (CA-OPT-005-01, seconda metà);
- contrasto AA e audit WCAG della tabella del giro: NOT_RUN (UX-TBD-12).
