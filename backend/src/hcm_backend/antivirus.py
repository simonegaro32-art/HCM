"""Scansione antivirus con clamd (W-ARC-010, HCM-10 INF-012). Protocollo INSTREAM su TCP, senza librerie.

Esito "non verificabile" (clamd giù, errore, risposta inattesa) = il file resta in quarantena: si fallisce
in modo chiuso, mai pubblicando un file non scansionato.
"""

from __future__ import annotations

import socket
import struct
from dataclasses import dataclass

BLOCCO = 64 * 1024


@dataclass(frozen=True)
class Esito:
    pulito: bool
    firma: str | None = None  # nome della firma trovata, se infetto


class AntivirusNonDisponibile(Exception):
    """Scansione non eseguita: il file non può uscire dalla quarantena."""


class ClamAV:
    def __init__(self, host: str, porta: int = 3310, timeout: float = 30.0) -> None:
        self.host, self.porta, self.timeout = host, porta, timeout

    @classmethod
    def da_indirizzo(cls, indirizzo: str) -> ClamAV:
        host, _, porta = indirizzo.partition(":")
        return cls(host, int(porta or 3310))

    def scansiona(self, dati: bytes) -> Esito:
        try:
            with socket.create_connection((self.host, self.porta), timeout=self.timeout) as s:
                s.sendall(b"zINSTREAM\0")
                for i in range(0, len(dati), BLOCCO):
                    pezzo = dati[i : i + BLOCCO]
                    s.sendall(struct.pack("!L", len(pezzo)) + pezzo)
                s.sendall(struct.pack("!L", 0))
                risposta = b""
                while not risposta.endswith(b"\0"):
                    parte = s.recv(4096)
                    if not parte:
                        break
                    risposta += parte
        except OSError as exc:
            raise AntivirusNonDisponibile(exc.__class__.__name__) from None
        testo = risposta.rstrip(b"\0").decode("utf-8", "replace")
        if testo.endswith(" OK"):
            return Esito(True)
        if testo.endswith(" FOUND"):
            return Esito(False, testo.removeprefix("stream: ").removesuffix(" FOUND"))
        raise AntivirusNonDisponibile("risposta inattesa")
