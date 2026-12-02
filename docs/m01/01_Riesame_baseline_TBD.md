# M01 / 1 — Riesame della baseline e dei TBD

Data 2026-12-02. Scopo: "verificare e consolidare baseline e registro" (HCM-15 r.99) senza modificare `docs/baseline-1.1/`. Le deroghe valide sono in [`docs/DECISIONI.md`](../DECISIONI.md) (DEC-01…14).

## 1. Integrità e fonti

| Controllo | Esito | Evidenza |
|---|---|---|
| SHA-256 dei 19 file baseline | PASS | `scripts/check_baseline.sh` → "baseline 1.1: integrità OK"; job CI `baseline-integrity` |
| Deroghe registrate e approvate | 14 decisioni APPROVATE, 0 aperte | `docs/DECISIONI.md` |
| Verifica letterale delle fonti originarie | Non eseguibile: fonte integrale non disponibile | TBD-16 resta aperto (HCM-12 r.1209) |

## 2. Discrepanze trovate (registrate, non corrette nella baseline)

| ID | Dove | Discrepanza | Trattamento |
|---|---|---|---|
| M01-D01 | HCM-15 §4 r.97 vs §10 tabella M01 | §4 elenca i TBD 16, 17, 25, 27; §10 elenca per W-ARC-020 i TBD 17, 25, 26, 27 | Si considera l'unione (16, 17, 25, 26, 27). Nessuno è bloccante per il lavoro documentale di M01 (sez. 3) |
| M01-D02 | HCM-13 r.528 vs HCM-14 r.521 | HCM-13 dice per REQ-ARC-020 "Da collegare in HCM-14", ma HCM-14 §16 contiene già `TV-ARC-020` e `GX-ARC-020` | Vale HCM-14 (più specifico e successivo). Nessun effetto sul perimetro |
| M01-D03 | HCM-16 §16.13 WF-06 | Cita la skill `hcm-governance`, non adottata (DEC-05: configurazione graduale) | WF-06 si esegue con `hcm-handoff` e aggiornando questo record; adozione da rivalutare quando servirà |
| M01-D04 | HCM-15 §6 r.277 | Prevede GitHub Projects oltre alle Issues | Si usano solo Issues ed etichette (DEC-07); Projects facoltativo, nessun costo |

## 3. TBD pertinenti a M01 e alle prime fasi

Condizioni da HCM-14 §15 (r.304). "Bloccante" si valuta per il singolo ticket, non per tutto lo sviluppo.

| TBD | Oggetto | Stato HCM-12 | Effetto su M01 | Effetto su M02 |
|---|---|---|---|---|
| TBD-16 | Fonti originarie e prototipi | Aperto | Non bloccante: gap documentale tracciato (M01-D01) | Non bloccante; nessuna completezza assoluta dichiarata |
| TBD-17 | Modello matematico, DB/API, cloud, sicurezza | Aperto / documentale da validare | Non bloccante: M01 prepara i contratti | Da chiudere per singolo W nella DoR (consegna 2) |
| TBD-25 | Provider, costi, licenze e versioni | Aperto | Non bloccante | **Decisioni del titolare** su versioni/licenze dello stack e su eventuali servizi a pagamento prima dei W che li usano (ARC-010, ARC-013, ARC-014, SEC-013). Nessun provider dato per scelto |
| TBD-26 | Solver, benchmark, soglie | Aperto | Non pertinente | Non pertinente (M06–M07) |
| TBD-27 | Roadmap, risorse, tempi, budget, CI/CD, Harness | Aperto | Chiuso **in parte** da M01: metodo di stima (doc. 02), piano Git (doc. 03), piano CI (consegna 3). Budget e risorse restano del titolare | Strategia CI/CD necessaria prima di ARC-014 |

Gli altri TBD (01–15, 18–24) non riguardano M01. Quelli che toccano i W di M02 (09–13 per SEC-013/014, 22 per SEC-014) vengono valutati nella DoR della consegna 2.

## 4. Valori consolidati da non riaprire

HCM-12 §7.1 (r.1222): due priorità, cinque migliori slot ordinari, griglia di 15 minuti, massimo tre scenari, orizzonte 7 giorni, controllo D-1 ore 16. Le soglie esemplificative (costi, tempi, RPO/RTO) non sono SLA né default di produzione.

## 5. Esito

Baseline integra, 4 discrepanze minori registrate, nessun TBD bloccante per M01. Stato verifica del riesame: in attesa della review del titolare sulla PR.
