"""Configurazione fail-closed all'avvio (W-SEC-014, CA-SEC-014-01; HCM-10 INF-007/009)."""

from __future__ import annotations

import pytest

from hcm_backend.config import ConfigurazioneNonSicura, Settings
from hcm_backend.main import create_app

SEGRETO = "s" * 32
DB_TLS = "postgresql://hcm_app:segreto-finto@db:5432/hcm?sslmode=verify-full&sslrootcert=/run/hcm-tls/ca.crt"


def test_protected_environment_requires_tls_everywhere() -> None:
    ok = Settings(
        database_url=DB_TLS,
        environment="produzione",
        broker_url="amqps://hcm:x@broker:5671//",
        s3_url="https://storage:8333",
        firma_allegati=SEGRETO,
        ticket_chiave="t" * 32,  # W-SEC-003: negli ambienti protetti servono le chiavi di accesso
        totp_chiave="o" * 32,
    )
    ok.verifica()
    for campo, valore, variabile in [
        ("database_url", "postgresql://hcm_app:segreto-finto@db:5432/hcm", "HCM_DATABASE_URL"),
        ("database_url", DB_TLS.replace("verify-full", "require"), "HCM_DATABASE_URL"),
        ("database_url", None, "HCM_DATABASE_URL"),
        ("broker_url", "amqp://hcm:x@broker:5672//", "HCM_BROKER_URL"),
        ("s3_url", "http://storage:8333", "HCM_S3_URL"),
    ]:
        cattiva = Settings(**{**ok.__dict__, campo: valore})
        with pytest.raises(ConfigurazioneNonSicura, match=variabile) as exc:
            cattiva.verifica()
        assert "segreto-finto" not in str(exc.value), "il messaggio non contiene credenziali"


def test_short_link_secret_rejected_in_any_environment() -> None:
    with pytest.raises(ConfigurazioneNonSicura, match="HCM_FIRMA_ALLEGATI"):
        Settings(database_url=None, environment="dev", firma_allegati="corto").verifica()
    with pytest.raises(ConfigurazioneNonSicura):
        Settings(
            database_url=None, environment="dev", firma_allegati=SEGRETO, firma_allegati_precedenti=("corto",)
        ).verifica()


def test_dev_without_tls_allowed_and_app_refuses_unsafe_production() -> None:
    Settings(database_url="postgresql://x@localhost/hcm", environment="dev").verifica()
    with pytest.raises(ConfigurazioneNonSicura):
        create_app(Settings(database_url="postgresql://x@db/hcm", environment="produzione"))


def test_protected_environment_refuses_the_platform_database_url() -> None:
    """DEC-60: finche TBD-25 e aperto il ruolo di piattaforma e solo locale e CI."""
    protetto = Settings(
        database_url=DB_TLS,
        environment="produzione",
        broker_url="amqps://hcm:x@broker:5671//",
        s3_url="https://storage:8333",
        firma_allegati=SEGRETO,
        ticket_chiave="t" * 32,
        totp_chiave="o" * 32,
    )
    protetto.verifica()
    piattaforma = DB_TLS.replace("hcm_app", "hcm_platform")
    for ambiente in ("produzione", "staging"):
        with pytest.raises(ConfigurazioneNonSicura, match="HCM_DATABASE_URL_PIATTAFORMA") as exc:
            Settings(
                **{**protetto.__dict__, "environment": ambiente, "database_url_piattaforma": piattaforma}
            ).verifica()
        assert "segreto-finto" not in str(exc.value)
    Settings(database_url=None, environment="dev", database_url_piattaforma=piattaforma).verifica()  # locale
