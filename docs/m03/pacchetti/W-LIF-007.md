# W-LIF-007 — record di M03

Record del pacchetto, spostato senza modifiche da `docs/m03/README.md` il 2026-12-07. Indice di M03: [README.md](../README.md).

## W-LIF-007 — evidenze e residui (branch `claude/w-lif-007-ruoli`)

Stato: implementazione IMPLEMENTED (solo test di accettazione; nessun codice di prodotto modificato: nessun test ha rivelato difetti); verifica IN_REVIEW / NOT_RUN finché non gira la CI (`ci-ok`). REQ-LIF-007, CA-LIF-007-01, TV-LIF-007, HCM-04 SV-04. Per DEC-32 in v1 non esistono eccezioni `allow`: l'«eccezione consentita» della CA è un `deny` concesso dalla Direzione oppure una delega `gdpr`/`configurazione` per sede. TBD-22 resta aperto: al massimo PASS parziale. Gli esiti locali non sostituiscono la CI.

### Mappa CA → test (`backend/tests/test_lif_007_ruoli.py`, ruolo applicativo reale, RLS forzata)

| Frase della CA | Test | Cosa prova |
|---|---|---|
| accesso o modifica fuori sede | `..._accesso_e_modifica_fuori_sede_404_uniforme` (A e D con mandato limitato) | GET, PATCH, sospensione, riattivazione, disattivazione di un account di un'altra sede: 404 identico a un id ignoto, nessun effetto, audit `bersaglio_fuori_ambito`; elenco e filtro per sede non lo rivelano |
| idem (account multisede coperto in parte) | `..._modifica_di_account_multisede_coperto_in_parte_403` (A e D) | lettura con le sole sedi proprie, modifiche 403 `non_consentito`, nessuna fuga della sede esterna |
| idem (ruolo senza potere) | `..._ruolo_senza_potere_di_gestione_403` | O: 403 su ogni rotta |
| accesso o modifica fuori azienda | `..._con_altro_tenant_nel_percorso_404_uniforme` (A e D) | elenco, creazione, lettura, modifiche, permessi, eccezioni e deleghe con `tenant_id` altrui: 404 `risorsa_non_disponibile` uniforme, nessun dato, nessun effetto, audit `tenant_diverso` nell'azienda dell'attore |
| delega di statistiche | `..._chiavi_statistiche_per_057_060_non_delegabili_nel_catalogo`; `..._eccezione_su_statistiche_e_audit_403_non_delegabile` (4 chiavi PER-057…060 × `deny`/`allow`); `..._nessun_tipo_di_delega_da_accesso_alle_statistiche` (per ogni tipo); `..._delega_di_statistiche_nemmeno_nel_database` | 403 `non_delegabile` per ogni effetto; nessun tipo di delega copre le chiavi; un tipo di delega «statistiche» o «audit_sicurezza» è 422 (enum chiuso, non 403: la delega non porta una chiave) e il CHECK del database lo rifiuta |
| eccezione consentita e sua revoca | `..._eccezione_deny_concessa_dalla_direzione_e_revocata` | deny su un A: 403 su tutte le rotte account, vecchio ticket 401; revoca via PUT: concessione (nessun cambio di revisione), il ticket emesso con il deny torna a funzionare, il ticket precedente resta 401 |
| idem (delega) | `..._delega_per_sede_concessa_e_revocata` (gdpr e configurazione) | `consentito` vero sulla sede delegata, falso sull'altra e sull'altro tipo; revocata: falso, `auth_revision` +1, vecchio ticket 401, nuovo ticket valido |
| idem (chi concede) | `..._solo_la_direzione_concede_e_revoca_eccezioni_e_deleghe` | A e O non concedono né revocano: 403 `ruolo_non_consentito`, nulla cambia |
| audit | `..._audit_di_concessione_revoca_e_negazioni_senza_dati_personali` | concessione e revoca di eccezione e delega, e una negazione per ogni frase, con codici fissi, `tenant_ref` e nessun nome o username |

### Residui (non PASS)

| Residuo | Owner |
|---|---|
| Catalogo delle chiavi (TBD-22): TV-LIF-007 al massimo PASS parziale | titolare / HCM-07/08 |
| Verifica sulla UI (schermate di ruoli e permessi) | M04 / W-HUB-016 |
| Statistiche reali: oggi si prova solo la negazione sulle chiavi del catalogo, nessuna rotta di statistiche esiste | M10 |
| La delega non ha rotte che la consumino (gdpr, configurazione): provata con `permessi.consentito` sull'attore ricaricato dal database | M04, M10, W-SEC-011 |
| Un tipo di delega statistiche è negato con 422 di validazione e non con 403 `non_delegabile` (comportamento di W-SEC-001, non modificato) | revisione |
