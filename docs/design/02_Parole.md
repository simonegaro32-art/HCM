# Parole dell'interfaccia

Una parola per ogni cosa, uguale in hub, app, guide e messaggi d'errore (DEC-220, skill `hcm-design` §6). I nomi delle pagine dell'hub stanno nel codice una volta sola, in `frontend/src/testi/parole.ts`; una prova (`menuHub.test.tsx`) rifiuta il ritorno di quelli ritirati.

## Nomi delle pagine cambiati nella D1

| Prima | Adesso |
|---|---|
| Inizio | Oggi |
| Conflitti operativi | Visite con problemi |
| Cataloghi | Prestazioni e qualifiche |
| Parametri | Regole |
| Formati Excel | File dei turni |
| Storico | Storia della sede |
| Esporta | Scarica dati |
| Eventi | Registro tecnico |
| Il mio account | Il mio profilo |

## Parole da cambiare quando si rifà la pagina

Il testo dentro le pagine cambia con la pagina, non prima: così non convivono due parole nella stessa schermata.

| Da evitare | Da usare | Ondata |
|---|---|---|
| occorrenza | visita da programmare | D2, D3 |
| pianificare | programmare | D2, D3 |
| slot | orario libero | D3 |
| fattibile, non fattibile, fattibilità | si può fare, non si può più fare | D2, D3 |
| conflitto | problema | D2, D3 |
| rimedio | soluzione | D3 |
| riesame | nuovo controllo | D3 |
| parametro | regola | D4 |
| veicolo | mezzo | D2-D4 |
| checklist | materiale da controllare | D4, D6 |
| deleghe | permessi dati ad altri | D4 |
| formato proprio | file dei turni | D4 |
| chat (app) | messaggi | D5 |
| registrazioni, coda (app) | da inviare | D5 |

Restano come sono: visita, richiesta, paziente, operatore, turno, sede, urgenza, avviso, annuncio, bozza, prestazione, qualifica. Nel codice, nel contratto API e nella baseline i nomi non cambiano.
