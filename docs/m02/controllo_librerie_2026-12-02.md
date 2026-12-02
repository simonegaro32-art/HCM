# Controllo di sicurezza delle 33 librerie del backend — 2026-12-02

Fonte dei dati: PyPI (archivio ufficiale Python), API di provenienza di PyPI, CI del repository (pip-audit 2.10.1, OSV-Scanner 2.7.1). Esito per le versioni esatte in `backend/requirements-dev.lock`.

## Sintesi

| Controllo | Esito |
|---|---|
| Vulnerabilità note nelle versioni usate | **0 su 33** (pip-audit e OSV-Scanner in CI; dati di PyPI) |
| File bloccati con impronta (hash) | **33 su 33** |
| Licenze open source gratuite | **33 su 33** (controllo automatico in CI) |
| Firma di provenienza verificabile (build da GitHub, Sigstore) | **18 su 33** |
| Manutenzione attiva (almeno una versione negli ultimi 12 mesi) | **32 su 33** (eccezione: h11, stabile) |
| Punteggio OpenSSF Scorecard | **NON VERIFICATO**: dal container della sessione i siti di Scorecard, OSV e deps.dev sono bloccati dalla rete |

## Dettaglio

| Libreria | Versione | Uso | Firma di provenienza | Versioni ultimi 12 mesi | Attiva dal |
|---|---|---|---|---|---|
| fastapi | 0.163.1 | app | no | 122 | 2018 |
| starlette | 1.10.0 | app | sì | 20 | 2018 |
| pydantic | 2.14.3 | app | sì | 20 | 2017 |
| pydantic-core | 2.50.4 | app | no | 19 | 2022 |
| annotated-types | 0.8.0 | app | no | 1 | 2022 |
| annotated-doc | 0.0.6 | app | no | 3 | 2023 |
| typing-inspection | 0.4.5 | app | sì | 3 | 2025 |
| typing-extensions | 4.16.0 | app | sì | 3 | 2017 |
| opentelemetry-api | 1.45.2 | app | no | 13 | 2019 |
| anyio | 4.16.0 | app | sì | 8 | 2018 |
| idna | 3.20 | app | sì | 9 | 2013 |
| uvicorn | 0.54.0 | app | sì | 23 | 2017 |
| h11 | 0.16.0 | app | no | **0** | 2016 |
| click | 8.5.1 | app | sì | 7 | 2014 |
| sqlalchemy | 2.1.8 | app | sì | 29 | 2006 |
| greenlet | 3.5.6 | app | no | 12 | 2006 |
| psycopg | 3.3.9 | app | no | 9 | 2021 |
| psycopg-binary | 3.3.9 | app | no | 9 | 2021 |
| pytest | 9.2.0 | test | sì | 5 | 2010 |
| iniconfig | 2.3.1 | test | sì | 1 | 2010 |
| packaging | 26.3 | test | sì | 8 | 2014 |
| pluggy | 1.7.0 | test | sì | 1 | 2015 |
| pygments | 2.21.0 | test | no | 2 | 2006 |
| **httpx2** (rimosso) | 2.16.0 | test | **no** | 25 | **2026** |
| **httpcore2** (rimosso) | 2.16.0 | test | **no** | 25 | **2026** |
| truststore | 0.10.5 | test | sì | 1 | 2022 |
| ruff | 0.17.5 | controlli | no | 48 | 2022 |
| mypy | 2.4.1 | controlli | no | 11 | 2009 |
| mypy-extensions | 1.2.0 | controlli | no | 1 | 2017 |
| pathspec | 1.1.1 | controlli | sì | 7 | 2013 |
| librt | 0.16.0 | controlli | sì | 20 | 2025 |
| ast-serialize | 0.13.1 | controlli | sì | 23 | 2026 |
| setuptools | 84.2.1 | build | no | 12 | 2006 |

## Punti di attenzione

1. **httpx2 e httpcore2** (solo nei test, non nell'applicazione): pubblicate per la prima volta nel 2026, senza firma di provenienza. Dichiarano lo stesso autore di httpx e un repository dell'organizzazione Pydantic, ma senza firma non si può verificare che il pacchetto sia stato costruito da quel repository. Le avevo scelte perché Starlette segnala httpx come deprecato. Alternativa matura: **httpx 0.28.1** (dal 2019, molto diffuso, stesso autore), che dà solo un avviso di deprecazione.
2. **h11**: nessuna versione negli ultimi 12 mesi. È una libreria piccola e stabile (protocollo HTTP/1.1), usata da uvicorn; la versione 0.16.0 corregge la vulnerabilità del 2025. Nessuna azione.
3. **Firma di provenienza assente** in 15 librerie, tra cui fastapi, mypy, ruff, psycopg, setuptools: non è un segnale di pericolo in sé (la firma su PyPI è recente e facoltativa), ma per quelle librerie la garanzia si basa su reputazione, impronta bloccata e scanner.
4. **librt e ast-serialize** sono recenti (2025–2026) ma firmate dal repository ufficiale di mypy (organizzazione mypyc): verificabili.

## Cosa non è stato verificato

- Punteggi OpenSSF Scorecard (salute dei progetti: revisioni del codice, protezioni, manutentori): siti bloccati dalla rete della sessione. Si possono ottenere da GitHub Actions, che ha accesso libero.
- Lettura del codice delle librerie: nessuno strumento può escludere codice malevolo non ancora scoperto.

## Decisione del titolare (2026-12-02) e azioni

Scelta sulla scheda: "Sostituisco httpx2 + controllo in CI".

- httpx2, httpcore2 e truststore rimossi; al loro posto **httpx 0.28.1**, httpcore 1.0.9, certifi 2026.10.23 (certifi firmato). Il TestClient di Starlette mostra solo un avviso di deprecazione.
- Registro: ogni voce ha ora il campo `repository`; le 17 voci con firma verificata hanno `firmata = true`.
- Nuovo controllo in CI `scripts/check_supply_chain.py` (job `dependency-registry`): firma di provenienza obbligatoria e dal repository registrato per le voci firmate; segnala le nuove firme; OpenSSF Scorecard ≥ 5.0 oppure eccezione motivata registrata. Errori di rete fanno fallire il job.
- Verifica locale delle firme: 33/33 coerenti con il registro. Scorecard: esito dalla prima esecuzione in CI.

## Esito Scorecard (prima esecuzione in CI, run 46861584682)

- **≥ 5.0 (15):** idna 8.7, packaging 8.8, typing-extensions 8.7, opentelemetry-api 8.0, pytest 7.9, pluggy 7.4, mypy 6.8, pydantic 6.8, certifi 6.7, mypy-extensions 6.2, httpx 5.6, anyio 5.4, annotated-types 5.2, pygments 5.2, sqlalchemy 5.2.
- **Sotto 5.0 (6):** psycopg e psycopg-binary 3.9, h11 4.4, greenlet 4.7, httpcore 4.7, setuptools 4.7.
- **Non presenti nella scansione Scorecard (12):** fastapi, starlette, uvicorn, click, pydantic-core, typing-inspection, annotated-doc, ruff, iniconfig, pathspec, librt, ast-serialize (8 di questi hanno la firma di provenienza verificata).

Scorecard misura le pratiche di sviluppo del progetto (revisioni, protezioni dei rami, rilasci firmati), non la presenza di codice malevolo. Per le 18 voci senza punteggio sufficiente il registro contiene un'eccezione motivata (`eccezione_scorecard`), approvata dal titolare con il merge della PR. Un peggioramento futuro o una nuova libreria sotto soglia farà fallire la CI.

## Librerie di Celery (W-ARC-007, PR #25, run 46867718261)

- **≥ 5.0 (7):** celery 7.1, kombu 6.6, python-dateutil 6.6, billiard 6.5, vine 5.9, amqp 5.8, wcwidth 5.2.
- **Sotto 5.0 o senza punteggio (6), con eccezione motivata:** click-plugins 2.2, tzlocal 3.3, six 3.7, prompt-toolkit 4.7; click-didyoumean e click-repl non presenti nella scansione. Sono dipendenze obbligatorie di Celery; quattro servono solo alla riga di comando interattiva dei worker. Nessuna è firmata. Le approva il titolare con il merge della PR #25.
