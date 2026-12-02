# M01 / 3 — Piano CI e dati sintetici

Data 2026-12-02. Fonti: HCM-14 §2 (r.18, livelli L01–L13), §3 TST-001/002 (r.38–44), §4 TST-004–006 (r.46), §13 TST-026/027 (r.265); HCM-16 §16.14; decisioni DEC-03, DEC-08, DEC-09, DEC-13, DEC-14, DEC-16, DEC-17.
È un **piano**: non modifica `.github/`. Ogni modifica alla CI arriva con il W di M02 che la richiede ed è una PR di governance, unita dal titolare (DEC-14).

## 1. CI attuale (`.github/workflows/ci.yml`)

| Job | Livello HCM-14 | Cosa prova |
|---|---|---|
| `baseline-integrity` | L01 | SHA-256 della baseline |
| `harness-tests` | L01/L02 | 81 test di hook, script e strumenti dell'harness |
| `rls-postgres` | L04/L12 | Fixture RLS positive e negative su PostgreSQL 16.16 reale, ruolo applicativo non privilegiato |
| `gitleaks` | L01/L12 | Segreti su tutta la storia (8.30.1, SHA verificato) |
| `dependency-audit` | L12 | `pip-audit` e OSV-Scanner sulle dipendenze Python |
| `ci-ok` | aggregato | Verde solo se tutti i precedenti sono verdi: è il check che decide il merge |

Tempi misurati: 22 esecuzioni recenti, durata media ~0,6 minuti di orologio (job in parallelo).

## 2. Evoluzione per M02 (in ordine di introduzione)

Ogni strumento entra solo con il W che lo usa, registrato in `project/tools-register.yaml` (versione, licenza, dati inviati: DEC-16). Solo strumenti open source e gratuiti (DEC-09).

| Quando (W) | Job da aggiungere | Livello | Strumenti candidati | Note |
|---|---|---|---|---|
| ARC-014 / ARC-002 | `python-static` | L01 | Ruff (lint+formato), mypy o pyright da riga di comando | DEC-13 indica pyright CLI come alternativa da valutare: si sceglie uno dei due, non entrambi |
| ARC-002 | `backend-unit` | L02/L03 | Pytest, Hypothesis | Suite veloce, ogni PR |
| ARC-002 | `openapi-contract` | L05 | Esportazione OpenAPI e confronto con la versione registrata | Un cambio di contratto non dichiarato fa fallire il job |
| ARC-017 | `db-migrations` | L04 | Alembic su PostgreSQL reale: upgrade, downgrade, upgrade | Estende il servizio PostgreSQL già fissato per digest |
| ARC-013 | `compose-integration` | L06 | Docker Compose con RabbitMQ, storage S3 compatibile, ClamAV | Solo se cambiano `backend/` o `infrastructure/` |
| ARC-013 | `image-scan` | L12 | Trivy | Vulnerabilità critiche note bloccano (TST-020) |
| ARC-014 | `license-check` | L01 | Elenco licenze delle dipendenze | Una licenza non registrata fa fallire |
| ARC-003 | `frontend-static` + `frontend-unit` | L01/L02 | TypeScript, ESLint, Vitest | Solo se cambia `frontend/` o `packages/` |
| ARC-004 | `android-build` | L08 | Build APK con Gradle | Pesante: solo su richiesta manuale o su modifica a `mobile/` |

**Esclusi per costo o perimetro:** CodeQL sui repository privati richiede un prodotto GitHub a pagamento: escluso (DEC-09), al suo posto analisi statica open source (es. Bandit) da valutare in M03. DAST (ZAP) e test su staging: dopo la scelta del provider (DEC-17). Pentest indipendente: prima del go-live (M11–M12).

## 3. Regole della pipeline

1. **`ci-ok` resta l'unico check che decide il merge.** Ogni nuovo job entra nella sua lista `needs`. Un job saltato per filtro di percorso conta come verde solo se il filtro è dichiarato nel job stesso.
2. **Filtri di percorso** per i job pesanti (Compose, frontend, Android): risparmiano minuti senza indebolire i controlli dei file toccati. Su `main` dopo il merge gira tutto.
3. **Azioni e immagini fissate per SHA o digest**, come oggi; aggiornamenti in PR di governance.
4. **Permessi minimi**: `contents: read`, nessun segreto nei job di PR, nessun deploy (HCM-16 §16.13.2).
5. **Nessun job si disattiva o si indebolisce per far passare una PR** (AGENTS.md).
6. **Evidenza**: per ogni prova di CA si conservano SHA, run CI, data, fixture, seed ed esito (TST-027) nel record della milestone.

## 4. Quota di Actions

Il repository è privato su GitHub Free, che include una quota mensile limitata di minuti. Oggi il consumo è basso (6 job brevi per esecuzione), ma build Docker e Android lo moltiplicano. Il titolare può vedere il consumo in GitHub: foto profilo → Settings → Billing and licensing → Usage. Se ci avviciniamo al limite, l'agente lo segnala prima e propone di ridurre le esecuzioni; nessun acquisto di minuti senza decisione del titolare.

## 5. Dati sintetici

Regole (TST-002): solo persone, indirizzi e coordinate inventati; nessun dato clinico; email verso un ricevitore finto; nessun dato personale in CI, log, issue o screenshot. Vale anche per i test su telefono (DEC-18).

| Elemento | Piano |
|---|---|
| Dove | `tests/fixtures/` (generatore e manifest), come previsto da TST-004 e dalla struttura DEC-15 |
| Generatore | Script Python a riga di comando, deterministico: stesso seed e stessi parametri → stesso contenuto (TST-006) |
| Manifest | Per ogni dataset: id, versione generatore e schema, seed, parametri, data base, fuso orario, profilo, hash del contenuto canonico |
| Profili in M02 | Solo entità tecniche: almeno **2 tenant con 2 sedi ciascuno** e identificativi noti (profilo BASE ridotto), più casi negativi per RLS. Operatori, veicoli, pazienti e viaggi arrivano con i W che li modellano (M04–M06) |
| Fixture esistenti | `tests/rls/fixture_*.sql` restano come prova del meccanismo RLS (HT-19); non sostituiscono i test sul modello reale (M03) |
| Controllo | Un test verifica che il generatore sia deterministico e che i dati non somiglino a dati reali (domini email riservati, CAP e coordinate fuori uso reale) |

## 6. Hook nei thread di progetto (DEC-12)

DEC-12 chiede di rivalutare prima di M02 il caricamento degli hook nelle sessioni dei thread. Proposta da verificare nella consegna 4 insieme a HT-13 e HT-21: controllare se la sessione che parte nella cartella del repository carica `.claude/settings.json`; se no, il residuo resta accettato e il controllo vero rimane CI + `hcm_merge_pr.py`.
