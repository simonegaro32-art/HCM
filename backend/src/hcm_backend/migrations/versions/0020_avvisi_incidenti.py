"""Avvisi di incidente: esportazioni anomale e interventi sui dispositivi (W-SEC-012; REQ-SEC-012).

HCM-04 §8.3 e SEC-POL-021; HCM-07 DAT-019. Nessuna tabella, colonna, funzione, RLS o privilegio nuovi:
l'inventario resta invariato. Si sostituisce il CHECK `security_alert_rule_code_check` (0013) aggiungendo
le regole `export_anomalo` e `dispositivo_intervento`. Le regole sono valutate in `avvisi.valuta`, nella
transazione
dell'evento di audit.

Rollback: `downgrade` riporta il CHECK all'elenco di 0013 come NOT VALID, come fa 0013 per 0012: il registro
di sicurezza e immutabile (0012), quindi gli avvisi gia scritti con le regole nuove restano e solo le righe
nuove sono vincolate; la risalita ricrea il CHECK validato (e fallisce se restano avvisi di regole
sconosciute, che sono prova e non si cancellano). Nessun dato e toccato.

Revision ID: 0020
Revises: 0019
"""

from __future__ import annotations

from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None

REGOLE_PRIMA = (
    "('tenant_diverso', 'negazione_critica', 'permessi_modificati', "
    "'accessi_negati_ripetuti', 'login_falliti_ripetuti', 'secondo_fattore_reimpostato')"
)
REGOLE = (
    "('tenant_diverso', 'negazione_critica', 'permessi_modificati', "
    "'accessi_negati_ripetuti', 'login_falliti_ripetuti', 'secondo_fattore_reimpostato', "
    "'export_anomalo', 'dispositivo_intervento')"
)


def _sostituisci(espressione: str, *, valido: bool = True) -> None:
    op.execute("ALTER TABLE security_alert DROP CONSTRAINT security_alert_rule_code_check")
    op.execute(
        "ALTER TABLE security_alert ADD CONSTRAINT security_alert_rule_code_check "
        f"CHECK (rule_code IN {espressione})" + ("" if valido else " NOT VALID")
    )


def upgrade() -> None:
    _sostituisci(REGOLE)


def downgrade() -> None:
    _sostituisci(REGOLE_PRIMA, valido=False)
