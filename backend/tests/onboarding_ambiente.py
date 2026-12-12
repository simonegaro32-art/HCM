"""Ambiente di prova per l'onboarding (W-CFG-010).

`svuota_onboarding_di_prova` serve solo ai test: il `downgrade` della 0030 rifiuta (prova) se esiste anche una
riga. Il proprietario toglie le righe sintetiche azienda per azienda (con FORCE RLS vede solo il contesto).
"""

from __future__ import annotations

import psycopg


def svuota_onboarding_di_prova(owner_dsn: str) -> None:
    with psycopg.connect(owner_dsn) as conn:
        if not conn.execute("SELECT to_regclass('onboarding_progress')").fetchone()[0]:  # type: ignore[index]
            return
        for (tenant,) in conn.execute("SELECT id FROM tenant").fetchall():
            conn.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
            conn.execute("DELETE FROM onboarding_progress")
