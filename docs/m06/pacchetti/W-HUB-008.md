# W-HUB-008 — record di M06 (ondata 6)

Record unico dell'ondata 6: W-HUB-008, W-HUB-007, W-HUB-024, W-HUB-032, più gli extra della checklist dalle visite
confermate (SC-03-27, residuo di DEC-85).

## W-HUB-008 — piano

DoR §10 ([01_DoR_M06.md](../01_DoR_M06.md)); decisioni DEC-106…109. Server, migrazione e hub in una sola PR.

| Parte | Contenuto |
|---|---|
| Migrazione 0051 | Stato `annullata`, motivi, registro dei trasferimenti, controlli differiti, quarta origine `visita` della checklist |
| Server | `annullamenti.py`, `serie.py` (anteprima, conferma e termine), `trasferimento_richieste.py` (invio, elenco, presa in carico), `checklist.py` |
| Hub | Dal dettaglio della richiesta: annullare, spostare un'occorrenza, cambiare la ricorrenza da una data, terminarla, trasferire; elenco «Richieste passate fra sedi» |

## W-HUB-008 — evidenze e residui

| W | Dove si prova |
|---|---|
| W-HUB-008 | `backend/tests/test_annullamenti_api.py` (risorse libere, motivo, nessuna proposta, visita già partita) |
| W-HUB-007 | `backend/tests/test_serie_api.py` (una occorrenza, poi la regola futura; anteprima superata) |
| W-HUB-024 | `test_serie_api.py` (termine da una data, precedenti preservate, nessuna riattivazione) |
| W-HUB-032 | `backend/tests/test_trasferimento_richieste_api.py` (presa in carico e pianificazione nell'altra sede, accesso al paziente) |
| SC-03-27 | `backend/tests/test_checklist_visite_api.py` |

Comandi concorrenti: `backend/tests/test_variazioni_corse_api.py` e le prove «insieme» dei file sopra. Migrazione:
`backend/tests/test_migrazione_0051.py`. Hub: `frontend/test/unit/variazioni.test.tsx` e `frontend/test/browser/hub.spec.ts`
(annullamento, termine e trasferimento da tastiera).

Revisione DEC-26 (`domain-architect`): nessun rilievo bloccante o alto, 3 medi (indirizzo visibile dopo la perdita
dell'accesso, esito del riesame della vecchia sede, errore 500 nella ricerca durante un trasferimento) e 4 bassi. Corretti,
tranne l'evento di trasferimento (residuo sotto) e la via con tabelle temporanee, che esiste solo nei database di prova
(in produzione il privilegio è revocato) ed è limitata da un controllo in più sullo stato `annullata`.
`code-reviewer`: server senza rilievi, hub 7 rilievi (esiti dopo una risposta persa, comandi di più pannelli insieme, dati
vecchi a video), corretti. Hanno un test tutti tranne il cambio di filtro durante la presa in carico dall'elenco dei trasferimenti.

Residui:
- trasferimento di una parte sola della richiesta, annullamento di una bozza, durata o prestazione diversa da una data in poi: non ammessi;
- attrezzatura aggiunta a una visita già confermata: non ammessa, quindi CA-REQ-009-01 resta coperta per durata e cancellazione;
- visita già partita: M08; proposte su più visite: M07 (CA-HUB-005-01);
- nessun evento in uscita per trasferimento, presa in carico, annullamento di un'occorrenza non confermata e cambio di regola: la sede di destinazione vede gli arrivi quando ricarica l'elenco;
- l'hub propone come destinazione solo le sedi visibili a chi trasferisce;
- elenchi dei motivi provvisori (DEC-106, DEC-108);
- hub contro il backend reale, contrasto AA e audit WCAG delle schermate nuove: NOT_RUN (UX-TBD-12).
