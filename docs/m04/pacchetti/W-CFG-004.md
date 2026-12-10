# W-CFG-004 — record di M04

Record del pacchetto. Indice di M04: [README.md](../README.md). DoR: [01_DoR_M04.md](../01_DoR_M04.md) §3 (riga W-CFG-004). Dipende da W-CFG-002 (PR #103).

## W-CFG-004 — piano

REQ-CFG-004 «Configurazione guidata» (HCM-15:406; HCM-02:1255), CA-CFG-004-01 (HCM-02:1260), TV-CFG-004, INT-15 (HCM-02:1845), SC-03-25. Interfaccia: HCM-09 UI-CFG-03 (r.285) e FLOW-14 (r.422); HCM-09 §8 (r.292): «I range e i default numerici non sono definiti in HCM-09», nessuna simulazione preventiva né ottimizzazione automatica dei parametri. Decisioni: DEC-63 (valori iniziali e limiti), DEC-64 (valori aziendali solo dalla Direzione), DEC-66 (nuove sedi).

Stato del piano (`hcm-plan`): **READY**, baseline integra. Nessun TBD bloccante: gli intervalli consigliati sono valori iniziali provvisori come quelli di DEC-63 (TBD-18), modificabili nel codice e da calibrare in M06.

| # | Voce | Realizzazione prevista |
|---|---|---|
| 1 | Intervalli consigliati (server) | `Definizione` riceve `recommended_minimum`/`recommended_maximum` (dentro i limiti ammessi) esposti in `DefinizionePubblica`. Valori iniziali provvisori: percentuale 5-20; minimo 0-10; massimo 10-30; rientro intermedio 30-120; tolleranza ritardo 10-30; GPS 5-15; controllo D-1 14:00-18:00; pre-avvio 06:00-08:00; preparazione mezzo 0-15; riesame pendenti 15-60. Test d'invariante: consigliato ⊆ ammesso, valore iniziale dentro il consigliato |
| 2 | Avvisi e conferma (server) | `PUT T/parameters/{key}` e `PUT S/parameters/{key}` accettano `confirm_outside_recommended: bool = false`. Valore fuori dai limiti ammessi: 422 come oggi. Valore ammesso ma fuori dal consigliato senza conferma: 422 con codice fisso `conferma_richiesta` e nessun effetto; con conferma: salvato, revisione con `outside_recommended = true` nella risposta. Nessun suggerimento di valori, nessuna simulazione |
| 3 | Versione della sede | Residuo di W-CFG-002: la UI non può fare `PATCH S` senza `version`. `GET S` di dettaglio (D o A con delega di configurazione su quella sede) con `version` ed `ETag`; nessun cambio a `/me` |
| 4 | Pagina «Parametri» (hub, UI-CFG-03) | `frontend/src/pagine/Parametri.tsx` raggiungibile dalla shell: scheda «Azienda» (solo se `GET T/parameters` risponde, cioè Direzione con mandato pieno) e scheda «Sede attiva» (`S/parameters`). Per ogni parametro: etichetta, unità e spiegazione in italiano (catalogo `frontend/src/parametri/etichette.ts`, con test che ogni chiave del contratto ha la sua etichetta), valore efficace e origine (iniziale/azienda/sede), valore ereditato, intervallo ammesso e consigliato, validazione locale come guida (il server resta autoritativo), avviso fuori dal consigliato, passo di conferma con valore vecchio → nuovo, «Ripristina il valore ereditato» per la sede, storico recente. 412/409/422 con messaggi chiari; 401 alla schermata di accesso come il resto dell'hub. Regole `hcm-design` (prevale su `ui-ux-pro-max`) |
| 5 | Prove | TV-CFG-004: fuori dai limiti → rifiuto; fuori dal consigliato senza conferma → rifiuto senza effetti, con conferma → salvato; storico e reset; nessun suggerimento. Vitest della pagina (accessibilità dei campi, conferma, reset, errori). L07 nel browser con Playwright (DEC-65) in un passo separato se il tempo lo consente, altrimenti NOT_RUN dichiarato |

Perimetro di scrittura: `backend/src/hcm_backend/parametri.py`, `sedi.py`, `main.py`, `backend/tests/`, `backend/openapi.json`, `packages/api-types/`, `frontend/src/`, `docs/m04/`.

Rischi: la UI che mostra la scheda «Azienda» a chi non può scrivere (il server nega comunque, la UI si basa sulla risposta del server); conferma solo lato client (no: la impone il server); valori consigliati scambiati per normativi (etichetta «consigliato, provvisorio»).

## W-CFG-004 — evidenze e residui

Da compilare a fine lavoro.
