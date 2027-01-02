"""FT-08 (HCM-14), DEC-218: il database cade davvero durante la conferma di una visita.

L'applicazione arriva a PostgreSQL attraverso un piccolo passaggio TCP che la prova interrompe sul filo, nei
tre momenti che contano: a meta delle scritture, prima del COMMIT e dopo il COMMIT ma prima della risposta.
Mai una visita a meta, mai un 500, e la ripetizione con la stessa chiave porta sempre a una visita sola.
Dati SINTETICI, ruolo applicativo reale."""

from __future__ import annotations

import contextlib
import socket
import threading
from collections.abc import Iterator
from types import SimpleNamespace
from urllib.parse import urlsplit, urlunsplit

import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeout

from hcm_backend import errori, migrate
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from tests import conservazione_ambiente as cons
from tests.account_ambiente import azienda_nuova
from tests.auth_ambiente import CHIAVE_TICKET, CHIAVE_TOTP, Banco
from tests.cataloghi_ambiente import svuota_cataloghi_di_prova
from tests.operatori_ambiente import svuota_operatori_di_prova
from tests.parametri_ambiente import Amb, svuota_parametri_di_prova
from tests.pazienti_ambiente import svuota_pazienti_di_prova
from tests.pian_ambiente import chiave, conferma, conta, mondo, richiesta_pianificabile, verifica
from tests.richieste_ambiente import svuota_richieste_di_prova
from tests.test_pianificazione_api import SCRITTURE, prima_proposta
from tests.veicoli_ambiente import svuota_veicoli_di_prova

pytestmark = pytest.mark.db

SCRITTURA = b"INSERT INTO proposal_acceptance"


class Passaggio:
    """Passaggio TCP verso PostgreSQL. `guasto` dice dove rompere la connessione che sta confermando;
    dopo, il database risulta spento (connessioni aperte cadute, nuove rifiutate) fino a `riaccendi`."""

    def __init__(self, host: str, porta: int) -> None:
        self.verso = (host, porta)
        self.guasto: str | None = None
        self.scattato = threading.Event()
        self.acceso = True
        self.coppie: list[tuple[socket.socket, socket.socket]] = []
        self.ascolto = socket.create_server(("127.0.0.1", 0))
        self.porta = int(self.ascolto.getsockname()[1])
        threading.Thread(target=self._accetta, daemon=True).start()

    def _accetta(self) -> None:
        while True:
            try:
                dentro, _ = self.ascolto.accept()
            except OSError:
                return
            if not self.acceso:
                dentro.close()
                continue
            fuori = socket.create_connection(self.verso)
            self.coppie.append((dentro, fuori))
            filo = SimpleNamespace(conferma=False, muto=False)
            threading.Thread(target=self._andata, args=(dentro, fuori, filo), daemon=True).start()
            threading.Thread(target=self._ritorno, args=(dentro, fuori, filo), daemon=True).start()

    def _andata(self, dentro: socket.socket, fuori: socket.socket, filo: SimpleNamespace) -> None:
        with contextlib.suppress(OSError):
            while dati := dentro.recv(65536):
                filo.conferma = filo.conferma or SCRITTURA in dati
                if filo.conferma and self.guasto == "a meta delle scritture":
                    return self.spegni()
                if filo.conferma and b"COMMIT" in dati:
                    if self.guasto == "prima del COMMIT":
                        return self.spegni()
                    filo.muto = self.guasto == "risposta al COMMIT persa"
                fuori.sendall(dati)
        _chiudi(dentro, fuori)
        return None

    def _ritorno(self, dentro: socket.socket, fuori: socket.socket, filo: SimpleNamespace) -> None:
        with contextlib.suppress(OSError):
            while dati := fuori.recv(65536):
                if filo.muto:  # PostgreSQL ha risposto: la visita c'e, ma l'applicazione non lo sapra
                    return self.spegni()
                dentro.sendall(dati)
        _chiudi(dentro, fuori)
        return None

    def spegni(self) -> None:
        self.acceso = False
        self.guasto = None
        self.scattato.set()
        for coppia in self.coppie:
            _chiudi(*coppia)

    def riaccendi(self) -> None:
        self.acceso = True


def _chiudi(*prese: socket.socket) -> None:
    for s in prese:
        with contextlib.suppress(OSError):
            s.shutdown(socket.SHUT_RDWR)
        s.close()


@pytest.fixture
def caduta(owner_dsn: str, app_dsn: str) -> Iterator[tuple[Amb, Passaggio]]:
    migrate.run(owner_dsn, "upgrade", "head")
    parti = urlsplit(app_dsn)
    passaggio = Passaggio(parti.hostname or "localhost", parti.port or 5432)
    credenziali = parti.netloc.rpartition("@")[0]
    netloc = f"{credenziali}@127.0.0.1:{passaggio.porta}"
    dsn = urlunsplit(parti._replace(netloc=netloc, query="sslmode=disable"))
    banco = Banco(owner_dsn, app_dsn)
    app = create_app(
        Settings(database_url=dsn, environment="test", ticket_chiave=CHIAVE_TICKET, totp_chiave=CHIAVE_TOTP),
        registro_audit=banco.audit,
        orologio=banco.orologio,
    )
    banco.audit.collega(app)
    with TestClient(app) as client:
        yield Amb(banco, client), passaggio
    _chiudi(passaggio.ascolto)
    svuota_richieste_di_prova(owner_dsn)
    svuota_pazienti_di_prova(owner_dsn)
    cons.svuota_conservazione_di_prova(owner_dsn)
    svuota_operatori_di_prova(owner_dsn)
    svuota_veicoli_di_prova(owner_dsn)
    svuota_cataloghi_di_prova(owner_dsn)
    svuota_parametri_di_prova(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.mark.parametrize(
    "momento", ["a meta delle scritture", "prima del COMMIT", "risposta al COMMIT persa"]
)
def test_ft_08_il_database_cade_durante_la_conferma(caduta: tuple[Amb, Passaggio], momento: str) -> None:
    amb, passaggio = caduta
    az = azienda_nuova(amb.owner)
    m = mondo(amb, az)
    _, occ = richiesta_pianificabile(amb, m)
    p = prima_proposta(amb, m, occ[0])
    invio, verifiche = chiave(), [verifica(occ[0]["id"])]

    passaggio.guasto = momento
    r = conferma(amb, m, p, key=invio, verifiche=verifiche)
    assert passaggio.scattato.is_set()
    assert (r.status_code, r.json()["code"]) == (503, "servizio_non_disponibile"), r.text
    # o tutto o niente: lo dice il database, letto senza passare dall'applicazione
    salvata = momento == "risposta al COMMIT persa"
    attese = conta(amb, az, *SCRITTURE)
    assert all(attese) if salvata else not any(attese), dict(zip(SCRITTURE, attese, strict=True))

    # a database spento anche le letture dicono 503, con il tempo dopo cui riprovare, e mai 500
    visite = amb.s(m.az, m.sede, "planning", "proposals", p["id"])
    spento = amb.client.get(visite, headers=m.h)
    assert (spento.status_code, spento.json()["code"]) == (503, "servizio_non_disponibile"), spento.text
    assert int(spento.headers["Retry-After"]) > 0
    # una scrittura non dice «riprova»: nessuno sa se era arrivata
    ricerca = amb.s(m.az, m.sede, "planning", "slot-searches")
    scritta = amb.client.post(ricerca, headers=m.h, json={"occurrence_id": occ[0]["id"]})
    assert scritta.status_code == 500 and "Retry-After" not in scritta.headers, scritta.text

    passaggio.riaccendi()
    # lo stesso invio, ripetuto: la prima volta crea la visita, oppure restituisce quella gia creata
    di_nuovo = conferma(amb, m, p, key=invio, verifiche=verifiche)
    assert di_nuovo.status_code == 200, di_nuovo.text
    assert conta(amb, az, "visit", "proposal_acceptance", "schedule_revision") == [1, 1, 1]
    if salvata:
        assert conta(amb, az, *SCRITTURE) == attese


@pytest.mark.parametrize(
    ("errore", "assente"),
    [
        (PoolTimeout("posti finiti"), True),
        (OperationalError("SELECT 1", {}, psycopg.OperationalError("connessione rifiutata")), True),
        (OperationalError("SELECT 1", {}, psycopg.errors.ConnectionFailure()), True),
        (OperationalError("SELECT 1", {}, psycopg.errors.AdminShutdown()), True),
        (OperationalError("SELECT 1", {}, psycopg.errors.TooManyConnections()), True),
        (OperationalError("SELECT 1", {}, psycopg.errors.LockNotAvailable()), False),
        (OperationalError("SELECT 1", {}, psycopg.errors.QueryCanceled()), False),
        (ValueError("altro"), False),
    ],
)
def test_quando_il_database_e_assente(errore: Exception, assente: bool) -> None:
    assert errori.database_assente(errore) is assente
