"""TOTP (RFC 6238) e cifratura a riposo del segreto (W-SEC-003; REQ-SEC-003; HCM-04 SEC-POL-008).

- Algoritmo: HOTP (RFC 4226) con `hmac` della libreria standard; SHA-1, 6 cifre, passo di 30 s (i valori che
  le app di autenticazione comuni accettano). Gli altri algoritmi dei vettori di RFC 6238 (SHA-256, SHA-512,
  8 cifre) sono parametri della funzione e si provano nei test con i vettori dell'RFC.
- Verifica: finestra di tolleranza +-1 passo (deriva dell'orologio), confronto a tempo costante su tutte le
  candidate, anti-replay: un contatore si accetta solo se maggiore dell'ultimo accettato (la scrittura
  atomica del contatore e nel database, `auth_totp_consuma`).
- Segreto: 20 byte casuali (`secrets`), mostrato una sola volta in base32 all'attivazione. A riposo e cifrato
  con AES-256-GCM (`cryptography`): nonce casuale di 12 byte, dati associati = azienda + account (il testo
  cifrato di un account non si puo spostare su un altro). La chiave si ricava con HKDF-SHA256 da un segreto
  dell'ambiente (>= 32 byte); `key_version` e l'identificativo pubblico della chiave (8 cifre esadecimali del
  suo SHA-256): la rotazione tiene le chiavi precedenti solo per decifrare e ricifra alla prima verifica.
Segreti, codici e testo cifrato non compaiono mai in log, eccezioni o audit.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import uuid
from collections.abc import Sequence
from datetime import datetime
from urllib.parse import quote

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

PASSO = 30
CIFRE = 6
FINESTRA = 1  # passi di tolleranza prima e dopo
LUNGHEZZA_SEGRETO = 20
MINIMO_CHIAVE = 32  # byte del segreto d'ambiente da cui si ricava la chiave AES


# --- RFC 4226 / 6238 -----------------------------------------------------------------------------


def hotp(segreto: bytes, contatore: int, cifre: int = CIFRE, algoritmo: str = "sha1") -> str:
    if contatore < 0:
        raise ValueError("contatore negativo")
    digest = hmac.new(segreto, struct.pack(">Q", contatore), algoritmo).digest()
    scarto = digest[-1] & 0x0F
    numero = struct.unpack(">I", digest[scarto : scarto + 4])[0] & 0x7FFFFFFF
    return str(numero % 10**cifre).zfill(cifre)


def contatore_di(istante: datetime, passo: int = PASSO) -> int:
    return int(istante.timestamp()) // passo


def codice(
    segreto: bytes, istante: datetime, cifre: int = CIFRE, algoritmo: str = "sha1", passo: int = PASSO
) -> str:
    return hotp(segreto, contatore_di(istante, passo), cifre, algoritmo)


def verifica(
    segreto: bytes,
    proposto: str,
    istante: datetime,
    ultimo_accettato: int | None = None,
    cifre: int = CIFRE,
    algoritmo: str = "sha1",
) -> int | None:
    """Contatore accettato (nella finestra +-1) o None. Mai un'eccezione per un codice malformato.

    Tutte le candidate si confrontano sempre (nessuna uscita anticipata che riveli quale passo ha coinciso).
    Un contatore non maggiore di `ultimo_accettato` e un replay e non si accetta."""
    forma_ok = len(proposto) == cifre and proposto.isascii() and proposto.isdigit()
    centro = contatore_di(istante)
    accettato: int | None = None
    for contatore in range(centro - FINESTRA, centro + FINESTRA + 1):
        if contatore < 0:
            continue
        atteso = hotp(segreto, contatore, cifre, algoritmo)
        uguale = hmac.compare_digest(atteso.encode(), (proposto if forma_ok else "x" * cifre).encode())
        if uguale and forma_ok and (ultimo_accettato is None or contatore > ultimo_accettato):
            accettato = contatore if accettato is None else max(accettato, contatore)
    return accettato


def nuovo_segreto() -> bytes:
    return secrets.token_bytes(LUNGHEZZA_SEGRETO)


def base32(segreto: bytes) -> str:
    return base64.b32encode(segreto).decode().rstrip("=")


def uri_provisioning(segreto: bytes, etichetta: str, emittente: str = "HomeCare Management") -> str:
    """URI `otpauth://` per l'app di autenticazione (QR lato client), solo per il proprio TOTP."""
    return (
        f"otpauth://totp/{quote(emittente)}:{quote(etichetta)}?secret={base32(segreto)}"
        f"&issuer={quote(emittente)}&algorithm=SHA1&digits={CIFRE}&period={PASSO}"
    )


# --- Cifratura a riposo --------------------------------------------------------------------------


class ChiaveNonDisponibile(Exception):
    """Nessuna chiave configurata corrisponde alla versione del segreto, o il testo cifrato non e valido."""


def _chiave_aes(segreto_ambiente: str) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=b"hcm-totp-aes256gcm-v1").derive(
        segreto_ambiente.encode()
    )


def identificativo_chiave(segreto_ambiente: str) -> str:
    return hashlib.sha256(b"hcm-totp-key-id-v1" + segreto_ambiente.encode()).hexdigest()[:8]


class Cifratore:
    """AES-256-GCM con la chiave corrente e, solo per decifrare, le precedenti (rotazione)."""

    def __init__(self, corrente: str, precedenti: Sequence[str] = ()) -> None:
        if any(len(v.encode()) < MINIMO_CHIAVE for v in (corrente, *precedenti)):
            raise ValueError(f"chiave TOTP sotto i {MINIMO_CHIAVE} byte")
        self.versione = identificativo_chiave(corrente)
        self._chiavi = {identificativo_chiave(v): AESGCM(_chiave_aes(v)) for v in (*precedenti, corrente)}

    @staticmethod
    def _dati_associati(tenant_id: uuid.UUID, account_id: uuid.UUID) -> bytes:
        return b"hcm-totp-v1" + tenant_id.bytes + account_id.bytes

    def cifra(self, segreto: bytes, tenant_id: uuid.UUID, account_id: uuid.UUID) -> bytes:
        nonce = secrets.token_bytes(12)
        cifrato = self._chiavi[self.versione].encrypt(
            nonce, segreto, self._dati_associati(tenant_id, account_id)
        )
        return nonce + cifrato

    def decifra(self, blocco: bytes, versione: str, tenant_id: uuid.UUID, account_id: uuid.UUID) -> bytes:
        chiave = self._chiavi.get(versione)
        if chiave is None or len(blocco) < 12 + 16:
            raise ChiaveNonDisponibile
        try:
            return chiave.decrypt(blocco[:12], blocco[12:], self._dati_associati(tenant_id, account_id))
        except InvalidTag:
            raise ChiaveNonDisponibile from None

    def da_ricifrare(self, versione: str) -> bool:
        return versione != self.versione
