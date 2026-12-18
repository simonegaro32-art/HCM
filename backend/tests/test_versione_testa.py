"""La costante di test coincide con l'unica testa dello script Alembic (nessun DB necessario)."""

from __future__ import annotations

from alembic.config import Config
from alembic.script import ScriptDirectory

from hcm_backend.migrate import MIGRATIONS
from tests.versione_testa import VERSIONE_TESTA


def test_versione_testa_coincide_con_lo_script() -> None:
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS))
    teste = ScriptDirectory.from_config(cfg).get_heads()
    assert teste == [VERSIONE_TESTA]
