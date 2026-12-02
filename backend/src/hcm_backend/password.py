"""Hash delle password con Argon2id (W-SEC-014, REQ-SEC-014; HCM-04 SEC-POL-008).

Parametri RFC 9106 "low memory" (t=3, m=64 MiB, p=4), predefiniti di argon2-cffi: sale casuale per
ogni hash, confronto a tempo costante nella libreria. `da_aggiornare` segnala gli hash con parametri
vecchi, da ricalcolare al login riuscito successivo. La password non compare mai in log o eccezioni.
Gli account arrivano in M03: qui ci sono solo la funzione e le sue prove.
"""

from __future__ import annotations

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

LUNGHEZZA_MINIMA = 12
LUNGHEZZA_MASSIMA = 1024  # oltre, il calcolo diventa un vettore di negazione del servizio
_HASHER = PasswordHasher(type=Type.ID)


class PasswordNonAmmessa(ValueError):
    """Password fuori dai limiti di lunghezza. Il messaggio non contiene la password."""


def calcola_hash(password: str, hasher: PasswordHasher = _HASHER) -> str:
    if not LUNGHEZZA_MINIMA <= len(password) <= LUNGHEZZA_MASSIMA:
        raise PasswordNonAmmessa(f"lunghezza ammessa {LUNGHEZZA_MINIMA}-{LUNGHEZZA_MASSIMA} caratteri")
    return hasher.hash(password)


def verifica(hash_salvato: str, password: str, hasher: PasswordHasher = _HASHER) -> bool:
    if len(password) > LUNGHEZZA_MASSIMA:
        return False
    try:
        return hasher.verify(hash_salvato, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def da_aggiornare(hash_salvato: str, hasher: PasswordHasher = _HASHER) -> bool:
    return hasher.check_needs_rehash(hash_salvato)
