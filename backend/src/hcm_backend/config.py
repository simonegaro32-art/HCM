"""Configurazione da variabili d'ambiente. Nessun segreto nel codice o nel repository (AGENTS.md)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from hcm_backend.allegati import Allegati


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
        )

    def servizio_allegati(self) -> Allegati | None:
        """Servizio allegati se storage, antivirus, database e segreto sono configurati."""
        db, url, ak, sk = self.database_url, self.s3_url, self.s3_access_key, self.s3_secret_key
        av, segreto = self.clamav, self.firma_allegati
        if not (db and url and ak and sk and av and segreto):
            return None
        from hcm_backend.allegati import Allegati, ArchivioS3
        from hcm_backend.antivirus import ClamAV

        return Allegati(db, ArchivioS3(url, ak, sk), ClamAV.da_indirizzo(av), segreto.encode())
