"""Alert deterministici di sicurezza (W-SEC-009; HCM-04 SEC-POL-021; REQ-SEC-009).

Regole fisse e sincrone, valutate nella STESSA transazione dell'evento che le fa scattare: nessuna AI, nessun
report periodico, nessun SOC (SEC-POL-021). Niente notifiche push in M03: gli avvisi li legge la Direzione
(`GET .../security/alerts`); l'invio verso l'hub in tempo reale e residuo di W-HUB-016.

Regole (VALORI PROVVISORI, da confermare dal titolare; soglie da calibrare, TBD-11/22):
- `tenant_diverso` (alta): una richiesta con l'azienda del percorso diversa da quella dell'identita, al primo.
- `negazione_critica` (alta): negazione `auto_escalation`, `non_delegabile`, `eccezione_non_ammessa` o
  `deny_non_ammesso`, al primo.
- `permessi_modificati` (informativa): ogni cambio RIUSCITO di eccezioni o deleghe (D2), raggruppato per
  account bersaglio e ora.
- `secondo_fattore_reimpostato` (informativa, D9): ogni reset RIUSCITO del TOTP di un account da parte di un
  responsabile (`account.reset_totp`), raggruppato per account bersaglio e ora.
- `accessi_negati_ripetuti` (media): 10 negazioni di uno stesso attore verificato in 15 minuti.
- `login_falliti_ripetuti` (media): 10 accessi o verifiche del secondo fattore falliti sullo stesso account in
  15 minuti.

Raggruppamento dei duplicati: un avviso per regola, soggetto e ora (`dedup_key`); gli eventi successivi dello
stesso gruppo aumentano `occurrences` finche l'avviso e aperto. Un avviso risolto non si riapre e non silenzia
il gruppo: il prossimo evento della stessa ora ne apre uno nuovo (indice unico parziale sugli aperti).
Risolvere un avviso non toglie alcun blocco tecnico (limitazione dei tentativi): sono cose separate.
"""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import TYPE_CHECKING

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

if TYPE_CHECKING:  # nessuna importazione a runtime: `audit` importa questo modulo
    from hcm_backend.audit import EventoAudit

FINESTRA = timedelta(minutes=15)
SOGLIA_NEGATI = 10
SOGLIA_LOGIN = 10  # il limitatore per username lascia passare ~13 fallimenti in 15 minuti (TBD-22)
NEGAZIONI_CRITICHE = frozenset(
    {"auto_escalation", "non_delegabile", "eccezione_non_ammessa", "deny_non_ammesso"}
)
AZIONI_PERMESSI = frozenset(
    {
        "permessi.eccezione.concessa",
        "permessi.eccezione.revocata",
        "permessi.delega.concessa",
        "permessi.delega.revocata",
    }
)
# Il completamento del recupero con TOTP errato conta come accesso fallito (W-SEC-005): e un modo di
# indovinare il secondo fattore, come `auth.totp_verify`.
AZIONI_ACCESSO = ("auth.login", "auth.totp_verify", "auth.recovery_complete")
AZIONE_RESET_TOTP = "account.reset_totp"

TENANT_DIVERSO = "tenant_diverso"
NEGAZIONE_CRITICA = "negazione_critica"
PERMESSI_MODIFICATI = "permessi_modificati"
ACCESSI_NEGATI = "accessi_negati_ripetuti"
LOGIN_FALLITI = "login_falliti_ripetuti"
SECONDO_FATTORE_REIMPOSTATO = "secondo_fattore_reimpostato"

_CREA = text(
    "INSERT INTO security_alert (tenant_id, rule_code, severity, dedup_key, subject_ref, scope_site_id, "
    "event_ref) "
    "VALUES (:t, :regola, :gravita, "
    "coalesce(CAST(:soggetto AS text), 'nessuno') || ':' || "
    "to_char(date_trunc('hour', clock_timestamp() AT TIME ZONE 'UTC'), 'YYYYMMDDHH24'), "
    ":soggetto_uuid, :sede, :evento) "
    "ON CONFLICT (tenant_id, rule_code, dedup_key) WHERE state = 'aperto' DO UPDATE "
    "SET occurrences = security_alert.occurrences + 1, last_seen_at = clock_timestamp()"
)
_CONTA_NEGATI = text(
    "SELECT count(*) FROM security_audit_event WHERE tenant_id = :t AND actor_ref = :a "
    "AND outcome = 'negato' "
    "AND attore_verificato AND occurred_at > clock_timestamp() - :finestra"
)
_CONTA_LOGIN = text(
    "SELECT count(*) FROM security_audit_event WHERE tenant_id = :t AND subject_account_ref = :a "
    "AND action_code = ANY(:azioni) AND outcome = 'negato' AND occurred_at > clock_timestamp() - :finestra"
)


async def _crea(
    conn: AsyncConnection,
    evento: EventoAudit,
    evento_id: uuid.UUID,
    regola: str,
    gravita: str,
    soggetto: uuid.UUID | None,
) -> None:
    await conn.execute(
        _CREA,
        {
            "t": evento.tenant_ref,
            "regola": regola,
            "gravita": gravita,
            "soggetto": None if soggetto is None else str(soggetto),
            "soggetto_uuid": soggetto,
            "sede": evento.scope_site_id,
            "evento": evento_id,
        },
    )


async def valuta(
    conn: AsyncConnection, evento: EventoAudit, evento_id: uuid.UUID, soggetto: uuid.UUID | None
) -> None:
    """Valuta le regole per l'evento appena scritto (stessa transazione); `soggetto`: account dell'evento."""
    if evento.outcome == "consentito":
        if evento.action_code in AZIONI_PERMESSI:
            await _crea(conn, evento, evento_id, PERMESSI_MODIFICATI, "informativa", soggetto)
        if evento.action_code == AZIONE_RESET_TOTP:
            await _crea(conn, evento, evento_id, SECONDO_FATTORE_REIMPOSTATO, "informativa", soggetto)
        return
    attore = evento.actor_ref
    if evento.reason_code == TENANT_DIVERSO:
        await _crea(conn, evento, evento_id, TENANT_DIVERSO, "alta", attore)
    if evento.reason_code in NEGAZIONI_CRITICHE:
        await _crea(conn, evento, evento_id, NEGAZIONE_CRITICA, "alta", attore)
    if attore is not None and evento.attore_verificato:
        negati = (
            await conn.execute(_CONTA_NEGATI, {"t": evento.tenant_ref, "a": attore, "finestra": FINESTRA})
        ).scalar_one()
        if negati >= SOGLIA_NEGATI:
            await _crea(conn, evento, evento_id, ACCESSI_NEGATI, "media", attore)
    if soggetto is not None and evento.action_code in AZIONI_ACCESSO:
        if evento.reason_code == "troppi_tentativi":
            # Il limitatore lascia passare pochi fallimenti veri e `troppi_tentativi` e unico per
            # finestra (D8): il primo rifiuto per limitazione su un account noto e gia una raffica.
            await _crea(conn, evento, evento_id, LOGIN_FALLITI, "media", soggetto)
        falliti = (
            await conn.execute(
                _CONTA_LOGIN,
                {"t": evento.tenant_ref, "a": soggetto, "azioni": list(AZIONI_ACCESSO), "finestra": FINESTRA},
            )
        ).scalar_one()
        if falliti >= SOGLIA_LOGIN:
            await _crea(conn, evento, evento_id, LOGIN_FALLITI, "media", soggetto)
