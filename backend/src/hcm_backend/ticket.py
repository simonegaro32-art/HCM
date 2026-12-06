"""Ticket di accesso firmato HMAC (W-SEC-003; HCM-08 API-006; sostituisce `NessunaAutorizzazione`).

Il ticket e un titolo di accesso breve (15 minuti) che porta solo `(sessione, azienda, account, revisione)`:
ruolo, stato e ambiti non viaggiano e si rileggono dal database a ogni richiesta (`identita.carica_attore`);
una revisione diversa da quella dell'account (cambio password, reset, TOTP, sospensione, riattivazione,
ambiti)
lo rende inutilizzabile. Formato `v1.<payload base64url>.<firma base64url>`, firma HMAC-SHA256 con una chiave
derivata dal segreto d'ambiente (>= 32 byte, mai nel codice) con separazione di dominio. Rotazione: il segreto
nuovo firma, i precedenti (`HCM_TICKET_CHIAVI_PRECEDENTI`) solo verificano. Per i ticket bastano 15 minuti, ma
la stessa chiave deriva anche il MAC dei refresh token delle sessioni (30 giorni): le chiavi precedenti vanno
conservate almeno 30 giorni dopo una rotazione, altrimenti le sessioni aperte decadono. Il ticket non
contiene username, nome o ruolo e non va mai registrato in log, audit o URL.

W-SEC-004: il ticket e il titolo breve (15 minuti) di una sessione persistente: `s` e `p` + l'id della
sessione (32 esadecimali), verificata nel database a ogni richiesta (`identita.carica_attore`: non
revocata, scadenza assoluta, stessa `auth_revision`). Il ticket NON supera la validita massima di 15 minuti.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from hcm_backend.realtime import Sessione

VALIDITA = timedelta(minutes=15)
MINIMO_CHIAVE = 32  # byte
_PREFISSO = "v1"
_SKEW = timedelta(seconds=30)  # tolleranza di orologio sull'emissione nel futuro


def derivata(segreto: str, etichetta: str) -> bytes:
    """Chiave di un solo uso ricavata dal segreto d'ambiente (separazione di dominio fra ticket e altro)."""
    return hmac.new(segreto.encode(), b"hcm-derivata-v1:" + etichetta.encode(), hashlib.sha256).digest()


def _b64(dati: bytes) -> str:
    return base64.urlsafe_b64encode(dati).rstrip(b"=").decode()


def _unb64(testo: str) -> bytes:
    return base64.urlsafe_b64decode(testo + "=" * (-len(testo) % 4))


@dataclass(frozen=True)
class TicketEmesso:
    valore: str
    scade_il: datetime
    # Sessione persistente (W-SEC-004): refresh token (mostrato una sola volta), identificativo e scadenza
    # assoluta. Vuoti per un ticket emesso senza sessione (solo prove di unita).
    refresh: str | None = None
    sessione_id: uuid.UUID | None = None
    sessione_scade_il: datetime | None = None


class TicketHMAC:
    """Emette e verifica i ticket; implementa `realtime.Autorizzazione`."""

    def __init__(
        self,
        corrente: str,
        precedenti: Sequence[str] = (),
        orologio: Callable[[], datetime] | None = None,
    ) -> None:
        if any(len(v.encode()) < MINIMO_CHIAVE for v in (corrente, *precedenti)):
            raise ValueError(f"chiave del ticket sotto i {MINIMO_CHIAVE} byte")
        self._firma = derivata(corrente, "ticket")
        self._verifica = [self._firma, *(derivata(v, "ticket") for v in precedenti)]
        self._orologio = orologio or (lambda: datetime.now(UTC))

    def _mac(self, chiave: bytes, payload: str) -> bytes:
        return hmac.new(chiave, f"{_PREFISSO}.{payload}".encode(), hashlib.sha256).digest()

    def emetti(
        self,
        tenant_id: uuid.UUID,
        account_id: uuid.UUID,
        revisione: int,
        sessione_id: uuid.UUID | None = None,
    ) -> TicketEmesso:
        """Con `sessione_id` il ticket e il titolo breve di una sessione persistente (`s` = `p` + 32
        esadecimali, verificata nel database a ogni richiesta); senza, un id casuale non persistente."""
        adesso = self._orologio()
        scade = adesso + VALIDITA
        corpo = {
            "s": f"p{sessione_id.hex}" if sessione_id is not None else secrets.token_hex(8),
            "t": str(tenant_id),
            "a": str(account_id),
            "r": revisione,
            "i": int(adesso.timestamp()),
            "e": int(scade.timestamp()),
        }
        payload = _b64(json.dumps(corpo, separators=(",", ":")).encode())
        firma = _b64(self._mac(self._firma, payload))
        return TicketEmesso(f"{_PREFISSO}.{payload}.{firma}", scade)

    def verifica_ticket(self, ticket: str) -> Sessione | None:
        """La sessione del ticket, o None per ogni difetto (forma, firma, scadenza): mai eccezioni."""
        try:
            prefisso, payload, firma = ticket.split(".")
            if prefisso != _PREFISSO or len(ticket) > 512:
                return None
            atteso = _unb64(firma)
            if not any(hmac.compare_digest(self._mac(k, payload), atteso) for k in self._verifica):
                return None
            corpo = json.loads(_unb64(payload))
            adesso = self._orologio()
            if (
                int(corpo["e"]) <= int(adesso.timestamp())
                or datetime.fromtimestamp(int(corpo["i"]), UTC) > adesso + _SKEW
            ):
                return None
            if int(corpo["e"]) - int(corpo["i"]) > VALIDITA.total_seconds():
                return None
            revisione = int(corpo["r"])
            return Sessione(
                str(corpo["s"]),
                uuid.UUID(str(corpo["t"])),
                uuid.UUID(str(corpo["a"])),
                revisione,
                da_ticket=True,
            )
        except (ValueError, KeyError, TypeError, OverflowError):
            return None

    def consentito(self, sessione: Sessione, ambito: str) -> bool:
        """Solo la forma dell'ambito: il resto e `permessi.ambito_consentito` sull'attore riletto."""
        return ambito == "tenant" or ambito.startswith(("site:", "account:"))
