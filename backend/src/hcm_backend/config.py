"""Configurazione da variabili d'ambiente. Nessun segreto nel codice o nel repository (AGENTS.md)."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    """Impostazioni del processo. `database_url` usa il ruolo applicativo, mai un superutente."""

    database_url: str | None
    environment: str

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            database_url=os.environ.get("HCM_DATABASE_URL") or None,
            environment=os.environ.get("HCM_ENVIRONMENT", "dev"),
        )
