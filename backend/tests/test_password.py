"""Hash password Argon2id (W-SEC-014, CA-SEC-014-01; HCM-04 SEC-POL-008). Password solo sintetiche."""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Literal

import pytest
from argon2 import PasswordHasher, Type
from argon2.exceptions import VerificationError

from hcm_backend import password as pw

PROVA = "prova-sintetica-lunga"


def test_hash_is_argon2id_salted_and_verifiable() -> None:
    h1, h2 = pw.calcola_hash(PROVA), pw.calcola_hash(PROVA)
    assert h1.startswith("$argon2id$v=19$m=65536,t=3,p=4$")
    assert h1 != h2, "sale diverso a ogni hash"
    assert PROVA not in h1
    assert pw.verifica(h1, PROVA)
    assert not pw.verifica(h1, PROVA + "x")


def test_invalid_hash_or_oversized_password_rejected_without_error() -> None:
    assert not pw.verifica("non-un-hash", PROVA)
    assert not pw.verifica(pw.calcola_hash(PROVA), "a" * (pw.LUNGHEZZA_MASSIMA + 1))


@pytest.mark.parametrize("valore", ["corta", "a" * (pw.LUNGHEZZA_MASSIMA + 1)])
def test_length_limits_and_password_not_in_message(valore: str) -> None:
    with pytest.raises(pw.PasswordNonAmmessa) as exc:
        pw.calcola_hash(valore)
    assert valore not in str(exc.value)


def test_old_parameters_flagged_for_rehash() -> None:
    debole = PasswordHasher(time_cost=1, memory_cost=8192, parallelism=1, type=Type.ID)
    vecchio = pw.calcola_hash(PROVA, debole)
    assert pw.verifica(vecchio, PROVA), "il vecchio hash resta valido: nessun utente bloccato"
    assert pw.da_aggiornare(vecchio)
    assert not pw.da_aggiornare(pw.calcola_hash(PROVA))


def test_temporanea_di_8_caratteri_solo_col_suo_hash() -> None:
    """DEC-53: 8 caratteri ammessi solo per la password temporanea generata; la politica delle password
    scelte resta 12-1024."""
    temporanea = "Ab3dEf7h"
    assert pw.verifica(pw.calcola_hash_temporanea(temporanea), temporanea)
    with pytest.raises(pw.PasswordNonAmmessa):
        pw.calcola_hash_temporanea(temporanea[:7])
    with pytest.raises(pw.PasswordNonAmmessa):
        pw.calcola_hash(temporanea)


@pytest.mark.parametrize("guasto", ["Memory allocation error", "Threading failure"])
def test_un_calcolo_non_partito_non_e_una_password_sbagliata(guasto: str) -> None:
    class Guasto(PasswordHasher):
        def verify(self, hash: str | bytes, password: str | bytes) -> Literal[True]:
            raise VerificationError(guasto)

    with pytest.raises(VerificationError):
        pw.verifica("hash", PROVA, Guasto())


def test_al_massimo_due_calcoli_insieme_e_il_posto_si_libera_anche_dopo_un_guasto() -> None:
    dentro, massimo, blocco = 0, 0, threading.Lock()

    class Lento(PasswordHasher):
        def _conta(self) -> None:
            nonlocal dentro, massimo
            with blocco:
                dentro += 1
                massimo = max(massimo, dentro)
            time.sleep(0.03)
            with blocco:
                dentro -= 1

        def hash(self, password: str | bytes, *, salt: bytes | None = None) -> str:
            self._conta()
            return "hash"

        def verify(self, hash: str | bytes, password: str | bytes) -> Literal[True]:
            self._conta()
            raise VerificationError("Threading failure")

    def verifica_guasta(h: PasswordHasher) -> None:
        with pytest.raises(VerificationError):
            pw.verifica("hash", PROVA, h)

    lavori = [
        verifica_guasta,
        lambda h: pw.calcola_hash(PROVA, h),
        lambda h: pw.calcola_hash_temporanea(PROVA, h),
    ]
    with ThreadPoolExecutor(9) as pool:
        for f in [pool.submit(lavoro, Lento()) for lavoro in lavori * 3]:
            f.result(timeout=10)
    assert massimo == 2
