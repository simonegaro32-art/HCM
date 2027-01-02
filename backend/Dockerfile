# Immagine OCI del backend (W-ARC-013, REQ-ARC-013; HCM-05 ARC-DES-030).
# Una sola immagine per API e worker: cambia solo il comando. Base fissata per digest.
# Il lettore dei file (W-CHT-020, DEC-188) ha la sua, `--target lettore`: gli stessi programmi piu poppler e Tesseract, che aprono file
# mandati da utenti e quindi non stanno dove ci sono le chiavi di accesso.
# Dipendenze dai lockfile con hash; utente non privilegiato; nessun segreto nell'immagine.
ARG PYTHON_IMAGE=python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64

FROM ${PYTHON_IMAGE} AS build
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1
WORKDIR /src
COPY requirements.lock requirements-build.lock ./
RUN python -m venv /opt/build \
 && /opt/build/bin/pip install --require-hashes --no-deps -r requirements-build.lock \
 && python -m venv /opt/venv \
 && /opt/venv/bin/pip install --require-hashes --no-deps -r requirements.lock
COPY pyproject.toml README.md ./
COPY src ./src
RUN /opt/build/bin/pip wheel --no-deps --no-build-isolation -w /wheels . \
 && /opt/venv/bin/pip install --no-deps /wheels/*.whl

FROM ${PYTHON_IMAGE} AS base
ENV PATH=/opt/venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin hcm \
 && mkdir -p /var/lib/hcm-stato && chown 10001 /var/lib/hcm-stato   # stato dei backup (W-ARC-012)
COPY --from=build /opt/venv /opt/venv

# Dai pacchetti Debian della base, con gli aggiornamenti di sicurezza del giorno in cui si costruisce.
FROM base AS lettore
RUN apt-get update \
 && apt-get install -y --no-install-recommends poppler-utils tesseract-ocr tesseract-ocr-ita \
 && rm -rf /var/lib/apt/lists/*
USER 10001
CMD ["python", "-m", "hcm_backend.worker", "--loop", "testi", "--every", "20"]

FROM base
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
  CMD ["python", "-c", "import urllib.request,sys; urllib.request.urlopen('http://127.0.0.1:8000/health/live', timeout=2)"]
# Log di accesso di uvicorn disattivato: il middleware registra la rotta modello, mai il percorso con gli ID (W-ARC-012).
CMD ["uvicorn", "hcm_backend.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-server-header", "--no-access-log", "--ws", "websockets-sansio", "--timeout-keep-alive", "75", "--timeout-worker-healthcheck", "30"]
