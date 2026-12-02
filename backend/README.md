# Backend HCM

API FastAPI e worker Python (HCM-05 ARC-DES-001). Pacchetto `hcm_backend` in `src/`.

## Ambiente locale (Python 3.12)

```bash
python3.12 -m venv .venv && . .venv/bin/activate
pip install --require-hashes --no-deps -r requirements-dev.lock
pip install --no-deps --no-build-isolation -e .
```

## Controlli (gli stessi del job CI `backend-checks`)

```bash
ruff check . && ruff format --check .
mypy
python -m pytest -q                       # test DB reali: HCM_PG_APP_DSN, altrimenti SKIPPED = NOT_RUN
python -m hcm_backend.openapi --check openapi.json
```

## Cambiare il contratto o le dipendenze

- Contratto API: `python -m hcm_backend.openapi --write openapi.json` e dichiararlo nella PR.
- Dipendenze: modificare `requirements*.in`, rigenerare i lock con hash per Python 3.12 / linux x86_64
  (es. `uv pip compile --generate-hashes --python-version 3.12 --python-platform x86_64-unknown-linux-gnu`),
  aggiornare `project/dependencies.toml`. La PR la unisce il titolare (DEC-16).

## Avvio

- API: `HCM_DATABASE_URL=postgresql://... uvicorn hcm_backend.main:create_app --factory`
- Worker: `python -m hcm_backend.worker --once heartbeat`
