"""Configurazione da variabili d'ambiente. Nessun segreto nel codice o nel repository (AGENTS.md)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import TYPE_CHECKING
from urllib.parse import parse_qs, urlsplit

if TYPE_CHECKING:
    from hcm_backend.allegati import Allegati


AMBIENTI_PROTETTI = frozenset({"staging", "produzione"})


class ConfigurazioneNonSicura(RuntimeError):
    """Configurazione che non rispetta i minimi di sicurezza: il processo non parte (fail-closed)."""


@dataclass(frozen=True)
class Settings:
    """Impostazioni del processo. `database_url` usa il ruolo applicativo, mai un superutente."""

    database_url: str | None
    environment: str
    broker_url: str | None = None
    origini_ws: tuple[str, ...] = ()  # Origin ammessi per il WebSocket dal browser (HCM-08 API-023)
    # Allegati (W-ARC-010): storage S3, antivirus e segreto per firmare i link. Tutti da variabili d'ambiente.
    s3_url: str | None = None
    s3_access_key: str | None = None
    s3_secret_key: str | None = None
    clamav: str | None = None
    firma_allegati: str | None = None
    # Segreti precedenti accettati solo in verifica durante la rotazione (W-SEC-014).
    firma_allegati_precedenti: tuple[str, ...] = ()

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            database_url=os.environ.get("HCM_DATABASE_URL") or None,
            environment=os.environ.get("HCM_ENVIRONMENT", "dev"),
            broker_url=os.environ.get("HCM_BROKER_URL") or None,
            origini_ws=tuple(o for o in os.environ.get("HCM_WS_ORIGINI", "").split(",") if o),
            s3_url=os.environ.get("HCM_S3_URL") or None,
            s3_access_key=os.environ.get("HCM_S3_ACCESS_KEY") or None,
            s3_secret_key=os.environ.get("HCM_S3_SECRET_KEY") or None,
            clamav=os.environ.get("HCM_CLAMAV") or None,
            firma_allegati=os.environ.get("HCM_FIRMA_ALLEGATI") or None,
            firma_allegati_precedenti=tuple(
                v for v in os.environ.get("HCM_FIRMA_ALLEGATI_PRECEDENTI", "").split(",") if v
            ),
        )

    def verifica(self) -> None:
        """Controlli all'avvio (W-SEC-014; HCM-10 INF-007/009). Negli ambienti protetti: database con
        TLS e verifica del certificato, broker e storage cifrati, segreto dei link adeguato.
        I messaggi nominano la variabile, mai il valore."""
        problemi: list[str] = []
        segreti = [self.firma_allegati or "", *self.firma_allegati_precedenti]
        if self.firma_allegati is not None and any(len(v.encode()) < 32 for v in segreti):
            problemi.append("HCM_FIRMA_ALLEGATI(_PRECEDENTI) sotto i 32 byte")
        if self.environment in AMBIENTI_PROTETTI:
            if not self.database_url:
                problemi.append("HCM_DATABASE_URL assente")
            elif parse_qs(urlsplit(self.database_url).query).get("sslmode") != ["verify-full"]:
                problemi.append("HCM_DATABASE_URL senza sslmode=verify-full")
            if self.broker_url and not self.broker_url.startswith("amqps://"):
                problemi.append("HCM_BROKER_URL senza TLS (amqps://)")
            if self.s3_url and not self.s3_url.startswith("https://"):
                problemi.append("HCM_S3_URL senza TLS (https://)")
        if problemi:
            raise ConfigurazioneNonSicura("; ".join(problemi))

    def servizio_allegati(self) -> Allegati | None:
        """Servizio allegati se storage, antivirus, database e segreto sono configurati."""
        db, url, ak, sk = self.database_url, self.s3_url, self.s3_access_key, self.s3_secret_key
        av, segreto = self.clamav, self.firma_allegati
        if not (db and url and ak and sk and av and segreto):
            return None
        from hcm_backend.allegati import Allegati, ArchivioS3
        from hcm_backend.antivirus import ClamAV

        precedenti = [p.encode() for p in self.firma_allegati_precedenti]
        return Allegati(db, ArchivioS3(url, ak, sk), ClamAV.da_indirizzo(av), segreto.encode(), precedenti)
