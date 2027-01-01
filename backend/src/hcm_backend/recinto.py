"""Il recinto dei programmi che aprono i file degli utenti (W-CHT-020; DEC-188): `python -I -S recinto.py <programma> <argomenti>`.

Toglie la rete al processo e poi diventa il programma: un file che ne prendesse il controllo non raggiunge archivio, database o Internet.
Il divieto e un filtro del nucleo Linux (seccomp): si eredita e non si puo togliere. Se non si puo mettere, il programma non parte.
Solo libreria standard. Memoria, tempo e uscita li limita `prlimit` (`testo_file.py`).
"""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

import ctypes
import os
import platform
import signal
import struct
import sys

OFFICE = "office"
# come finisce: solo NON_LEGGIBILE parla del file, gli altri sono guasti nostri
PARZIALE, NON_LEGGIBILE, GUASTO, SENZA_RECINTO, MANCA = 3, 4, 125, 126, 127

# architettura per il filtro, numero della chiamata `socket`
_ARCHITETTURE = {"x86_64": (0xC000003E, 41), "aarch64": (0xC00000B7, 198)}
_IO_URING = 425  # apre connessioni senza passare da `socket`
_X32 = 0x40000000  # su x86_64, da qui in su sono le stesse chiamate con un altro numero
_CARICA, _UGUALE, _DA, _RISPONDI = 0x20, 0x15, 0x35, 0x06
_AMMESSA, _NEGATA, _FERMA = 0x7FFF0000, 0x00050001, 0x80000000


class _Programma(ctypes.Structure):
    _fields_ = [("quante", ctypes.c_ushort), ("istruzioni", ctypes.c_char_p)]


def togli_rete() -> None:
    """Nessuna nuova presa di rete, di nessun tipo. `OSError` se il nucleo non lo consente."""
    if platform.machine() not in _ARCHITETTURE:
        raise OSError(f"architettura non prevista: {platform.machine()}")
    architettura, socket = _ARCHITETTURE[platform.machine()]
    filtro = b"".join(
        struct.pack("HBBI", *x)
        for x in (
            (_CARICA, 0, 0, 4),
            (_UGUALE, 1, 0, architettura),
            (_RISPONDI, 0, 0, _FERMA),
            (_CARICA, 0, 0, 0),
            (_DA, 3, 0, _X32),
            (_UGUALE, 2, 0, socket),
            (_UGUALE, 1, 0, _IO_URING),
            (_RISPONDI, 0, 0, _AMMESSA),
            (_RISPONDI, 0, 0, _NEGATA),
        )
    )
    programma = _Programma(len(filtro) // 8, filtro)
    prctl = ctypes.CDLL(None, use_errno=True).prctl
    prctl.argtypes = [ctypes.c_int, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong]
    # PR_SET_NO_NEW_PRIVS = 38; PR_SET_SECCOMP = 22, SECCOMP_MODE_FILTER = 2
    if prctl(38, 1, None, 0, 0) != 0 or prctl(22, 2, ctypes.addressof(programma), 0, 0) != 0:
        raise OSError(ctypes.get_errno(), "filtro rifiutato")


def _office(tipo: str, voce: str, totale: str, massimo: str) -> int:
    sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from hcm_backend import testo_office

    try:
        testo, parziale = testo_office.leggi("file", tipo, int(voce), int(totale), int(massimo))
    except ValueError:
        return NON_LEGGIBILE
    with open("testo.txt", "w", encoding="utf-8", errors="replace") as f:
        f.write(testo)
    return PARZIALE if parziale else 0


def main(comando: list[str]) -> int:
    try:
        togli_rete()
    except OSError:
        return SENZA_RECINTO
    if comando[0] == OFFICE:
        try:
            return _office(*comando[1:])
        except Exception:  # memoria, disco: non dice nulla del file
            return GUASTO
    signal.signal(signal.SIGXFSZ, signal.SIG_DFL)  # Python lo ignora, e chi scrive troppo deve fermarsi
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    try:
        os.execvp(comando[0], comando)  # noqa: S606 - argomenti costanti di `testo_file.py`, nessuna shell
    except FileNotFoundError:
        return MANCA
    except OSError:
        return GUASTO


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
