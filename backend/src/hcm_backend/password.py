"""Password: hash Argon2id e politica di robustezza (W-SEC-014 e W-SEC-003; REQ-SEC-003; HCM-04 SEC-POL-008).

Hash: parametri RFC 9106 "low memory" (t=3, m=64 MiB, p=4), predefiniti di argon2-cffi: sale casuale per
ogni hash, confronto a tempo costante nella libreria. `da_aggiornare` segnala gli hash con parametri
vecchi, da ricalcolare al login riuscito successivo. La password non compare mai in log o eccezioni.

Normalizzazione: la password si porta in forma NFKC prima di hash e verifica (la stessa parola scritta con
caratteri composti o scomposti, o a larghezza piena, e la stessa password). La lunghezza (12-1024) si misura
sulla forma normalizzata, che e quella che si cifra.

Politica (`valida_nuova`, HCM-04 SEC-POL-008): lunghezza 12-1024, niente caratteri di controllo, niente
password banali (elenco OFFLINE `password_comuni`, sequenze e ripetizioni), niente username. "Diversa dalla
precedente o dalla temporanea" la verifica il servizio (serve l'hash corrente). Nessuna scadenza periodica
arbitraria: la password cambia solo per reset, primo accesso o necessita di sicurezza.
"""

from __future__ import annotations

import re
import threading
import unicodedata
from itertools import pairwise

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from argon2.low_level import error_to_str

from hcm_backend.password_comuni import PASSWORD_COMUNI

LUNGHEZZA_MINIMA = 12
LUNGHEZZA_TEMPORANEA = 8  # solo password temporanee generate dal sistema (DEC-53)
LUNGHEZZA_MASSIMA = 1024  # oltre, il calcolo diventa un vettore di negazione del servizio
_HASHER = PasswordHasher(type=Type.ID)
# Ogni calcolo chiede 64 MB e 4 thread: piu accessi insieme aspettano, non esauriscono la memoria (DEC-217).
_POSTI = threading.BoundedSemaphore(2)
_GUASTI = frozenset(error_to_str(codice) for codice in (-22, -33))  # memoria o thread mancanti
_NON_ALFANUMERICI = re.compile(r"[\W_]+")
_CIFRE_FINALI = re.compile(r"\d+$")
# Righe di tastiera QWERTY, AZERTY e QWERTZ concatenate (le cifre sono gia nelle sequenze).
_RIGHE_TASTIERA = ("qwertyuiopasdfghjklzxcvbnm", "azertyuiopqsdfghjklmwxcvbn", "qwertzuiopasdfghjklyxcvbnm")

# Codici fissi dei motivi di rifiuto (mai il valore della password).
TROPPO_CORTA = "password_troppo_corta"
TROPPO_LUNGA = "password_troppo_lunga"
CARATTERI_NON_AMMESSI = "password_caratteri_non_ammessi"
COMUNE = "password_comune"
CONTIENE_USERNAME = "password_contiene_username"
UGUALE_ALLA_PRECEDENTE = "password_uguale_alla_precedente"


class PasswordNonAmmessa(ValueError):
    """Password fuori dai limiti di lunghezza. Il messaggio non contiene la password."""


class PasswordDebole(ValueError):
    """Password rifiutata dalla politica. `codice` e fisso; il messaggio non contiene la password."""

    def __init__(self, codice: str) -> None:
        super().__init__(codice)
        self.codice = codice


def normalizza(password: str) -> str:
    return unicodedata.normalize("NFKC", password)


def calcola_hash(password: str, hasher: PasswordHasher = _HASHER) -> str:
    normale = normalizza(password)
    if not LUNGHEZZA_MINIMA <= len(normale) <= LUNGHEZZA_MASSIMA:
        raise PasswordNonAmmessa(f"lunghezza ammessa {LUNGHEZZA_MINIMA}-{LUNGHEZZA_MASSIMA} caratteri")
    with _POSTI:
        return hasher.hash(normale)


def calcola_hash_temporanea(password: str, hasher: PasswordHasher = _HASHER) -> str:
    """Hash della password temporanea generata dal sistema (DEC-53): casuale, 8 caratteri, monouso con
    cambio obbligatorio e scadenza. Fuori dalla politica delle password scelte (`LUNGHEZZA_MINIMA`), che
    vale per ogni altra password; il login non la ricalcola mai (si ricalcola solo senza cambio obbligato)."""
    normale = normalizza(password)
    if not LUNGHEZZA_TEMPORANEA <= len(normale) <= LUNGHEZZA_MASSIMA:
        raise PasswordNonAmmessa(f"lunghezza ammessa {LUNGHEZZA_TEMPORANEA}-{LUNGHEZZA_MASSIMA} caratteri")
    with _POSTI:
        return hasher.hash(normale)


def verifica(hash_salvato: str, password: str, hasher: PasswordHasher = _HASHER) -> bool:
    if len(password) > LUNGHEZZA_MASSIMA:  # prima della normalizzazione: il lavoro resta limitato
        return False
    normale = normalizza(password)
    if len(normale) > LUNGHEZZA_MASSIMA:
        return False
    try:
        with _POSTI:
            return hasher.verify(hash_salvato, normale)
    except (VerifyMismatchError, InvalidHashError):
        return False
    except VerificationError as exc:
        if str(exc) in _GUASTI:  # il calcolo non e partito: non e una password sbagliata
            raise
        return False


def da_aggiornare(hash_salvato: str, hasher: PasswordHasher = _HASHER) -> bool:
    return hasher.check_needs_rehash(hash_salvato)


# --- Politica ------------------------------------------------------------------------------------


def _chiave(testo: str) -> str:
    """Forma di confronto: normalizzata, minuscola, solo lettere e cifre."""
    return _NON_ALFANUMERICI.sub("", normalizza(testo).casefold())


def _sequenza(chiave: str) -> bool:
    """Tutta la stringa e una scala crescente o decrescente (abcdef..., 123456..., 987654...)."""
    if len(chiave) < 2:
        return False
    if chiave.isdigit():  # le cifre girano: ...789012...
        passi = {(int(b) - int(a)) % 10 for a, b in pairwise(chiave)}
        return passi in ({1}, {9})
    passi = {ord(b) - ord(a) for a, b in pairwise(chiave)}
    return passi in ({1}, {-1})


def _ripetizione(chiave: str) -> bool:
    """Un carattere o un breve blocco (fino a 4) ripetuto per tutta la lunghezza."""
    return any(chiave == (chiave[:n] * len(chiave))[: len(chiave)] for n in range(1, 5) if n < len(chiave))


def _tastiera(chiave: str) -> bool:
    """Tratto di almeno 8 caratteri di una riga di tastiera, anche al contrario (qwertyuiop, asdfghjk...)."""
    return len(chiave) >= 8 and any(chiave in r or chiave in r[::-1] for r in _RIGHE_TASTIERA)


def e_banale(password: str) -> bool:
    chiave = _chiave(password)
    if not chiave:
        return True
    base = _CIFRE_FINALI.sub("", chiave)
    return (
        chiave in PASSWORD_COMUNI
        or base in PASSWORD_COMUNI
        or _sequenza(chiave)
        or _ripetizione(chiave)
        or _tastiera(base)
    )


def valida_nuova(password: str, username: str = "") -> None:
    """Solleva `PasswordDebole` col codice del primo motivo. Ordine fisso: lunghezza, caratteri, banalita,
    username. Non confronta con la password precedente (lo fa il servizio) e non ha costi di Argon2."""
    normale = normalizza(password)
    if len(password) > LUNGHEZZA_MASSIMA or len(normale) > LUNGHEZZA_MASSIMA:
        raise PasswordDebole(TROPPO_LUNGA)
    if len(normale) < LUNGHEZZA_MINIMA:
        raise PasswordDebole(TROPPO_CORTA)
    if any(unicodedata.category(c) == "Cc" for c in normale):
        raise PasswordDebole(CARATTERI_NON_AMMESSI)
    if e_banale(normale):
        raise PasswordDebole(COMUNE)
    nome = _chiave(username)
    if len(nome) >= 3 and nome in _chiave(normale):
        raise PasswordDebole(CONTIENE_USERNAME)
