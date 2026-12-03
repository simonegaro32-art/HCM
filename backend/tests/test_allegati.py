"""Allegati (CA-ARC-010-01; HCM-05 ARCH-VAL-015) su PostgreSQL reale, storage e antivirus finti.

Con SeaweedFS e ClamAV veri la stessa catena è provata nella prova compose (scripts/ci/allegati_smoke.py).
Il file di test antivirus EICAR è costruito a runtime: nel repository non c'è la stringa intera.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from hcm_backend import allegati as al
from hcm_backend import migrate
from hcm_backend.antivirus import AntivirusNonDisponibile, Esito
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from tests.conftest import nuovo_tenant

pytestmark = pytest.mark.db
EICAR = ("X5O!P%@AP[4\\PZX54(P^)7CC)7}$" + "EICAR-STANDARD-ANTIVIRUS-" + "TEST-FILE!$H+H*").encode()
PDF = b"%PDF-1.7\n% documento sintetico\n"
SEGRETO = b"s" * 32


class ArchivioMemoria:
    def __init__(self) -> None:
        self.oggetti: dict[tuple[str, str], bytes] = {}
        self.guasto = False

    def metti(self, bucket: str, chiave: str, dati: bytes) -> None:
        self.oggetti[(bucket, chiave)] = dati

    def leggi(self, bucket: str, chiave: str) -> bytes:
        return self.oggetti[(bucket, chiave)]

    def elimina(self, bucket: str, chiave: str) -> None:
        if self.guasto:
            raise ConnectionError("storage giù")
        self.oggetti.pop((bucket, chiave), None)

    def in_bucket(self, bucket: str) -> set[str]:
        return {k for b, k in self.oggetti if b == bucket}


class ScannerFinto:
    def __init__(self) -> None:
        self.giu = False

    def scansiona(self, dati: bytes) -> Esito:
        if self.giu:
            raise AntivirusNonDisponibile("giù")
        return Esito(False, "Eicar-Test-Signature") if b"EICAR-STANDARD" in dati else Esito(True)


@pytest.fixture(scope="module")
def migrated(owner_dsn: str, app_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield app_dsn
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture
def servizio(migrated: str) -> tuple[al.Allegati, ArchivioMemoria, ScannerFinto]:
    archivio, scanner = ArchivioMemoria(), ScannerFinto()
    return al.Allegati(migrated, archivio, scanner, SEGRETO), archivio, scanner


def test_clean_file_released_and_eicar_kept_in_quarantine(
    servizio: tuple[al.Allegati, ArchivioMemoria, ScannerFinto],
) -> None:
    s, archivio, _ = servizio
    tenant = nuovo_tenant()
    buono = s.carica(tenant, "application/pdf", PDF)
    cattivo = s.carica(tenant, "text/plain", EICAR)
    assert s.scansiona(tenant, buono) == "pulito"
    assert s.scansiona(tenant, cattivo) == "infetto"
    assert archivio.in_bucket(al.ALLEGATI) == {f"{tenant}/{buono}"}
    assert archivio.in_bucket(al.QUARANTENA) == {f"{tenant}/{cattivo}"}
    link = s.link(tenant, cattivo)
    with pytest.raises(al.NonDisponibile):
        s.scarica(tenant, cattivo, link.scade, link.firma)
    assert s.cerca(tenant, "EICAR") == [], "un file infetto non entra nell'indice"


def test_antivirus_down_keeps_file_in_quarantine(
    servizio: tuple[al.Allegati, ArchivioMemoria, ScannerFinto],
) -> None:
    s, _, scanner = servizio
    tenant = nuovo_tenant()
    scanner.giu = True
    a = s.carica(tenant, "application/pdf", PDF)
    assert s.scansiona(tenant, a) == "in_quarantena"
    link = s.link(tenant, a)
    with pytest.raises(al.NonDisponibile):
        s.scarica(tenant, a, link.scade, link.firma)
    scanner.giu = False
    assert s.scansiona(tenant, a) == "pulito"


@pytest.mark.parametrize(
    ("tipo", "dati"),
    [
        ("application/pdf", b"MZ eseguibile travestito"),
        ("application/x-msdownload", b"MZ"),
        ("text/plain", b"\xff\xfe\x00"),
        ("text/plain", b""),
    ],
)
def test_formats_checked_on_content(
    servizio: tuple[al.Allegati, ArchivioMemoria, ScannerFinto], tipo: str, dati: bytes
) -> None:
    s, archivio, _ = servizio
    with pytest.raises(al.FormatoNonAmmesso):
        s.carica(uuid.uuid4(), tipo, dati)
    assert archivio.oggetti == {}


def test_size_limit(servizio: tuple[al.Allegati, ArchivioMemoria, ScannerFinto]) -> None:
    with pytest.raises(al.TroppoGrande):
        servizio[0].carica(uuid.uuid4(), "application/pdf", b"%PDF-" + b"0" * al.DIMENSIONE_MASSIMA)


def test_signed_links_expire_and_are_bound_to_tenant(
    servizio: tuple[al.Allegati, ArchivioMemoria, ScannerFinto],
) -> None:
    s, _, _ = servizio
    tenant, altro = nuovo_tenant(), nuovo_tenant()
    a = s.carica(tenant, "application/pdf", PDF)
    s.scansiona(tenant, a)
    link = s.link(tenant, a, durata=60, ora=1000)
    assert s.scarica(tenant, a, link.scade, link.firma, ora=1030) == ("application/pdf", PDF)
    with pytest.raises(al.LinkNonValido):
        s.scarica(tenant, a, link.scade, link.firma, ora=1061)  # scaduto
    with pytest.raises(al.LinkNonValido):
        s.scarica(tenant, a, link.scade + 3600, link.firma, ora=1030)  # scadenza allungata a mano
    with pytest.raises(al.LinkNonValido):
        s.scarica(altro, a, link.scade, link.firma, ora=1030)  # altro tenant
    link_altro = s.link(altro, a, durata=60, ora=1000)
    with pytest.raises(al.NonDisponibile):
        s.scarica(altro, a, link_altro.scade, link_altro.firma, ora=1030)  # RLS: l'allegato non è suo


def test_coordinated_removal_of_index_and_storage(
    servizio: tuple[al.Allegati, ArchivioMemoria, ScannerFinto],
) -> None:
    s, archivio, _ = servizio
    tenant = nuovo_tenant()
    a = s.carica(tenant, "text/plain", b"verbale sintetico di prova")
    s.scansiona(tenant, a)
    assert s.cerca(tenant, "sintetico") == [a]
    link = s.link(tenant, a)
    archivio.guasto = True  # lo storage non risponde durante la rimozione
    s.rimuovi(tenant, a)
    assert s.cerca(tenant, "sintetico") == [], "indice svuotato nella stessa transazione"
    with pytest.raises(al.NonDisponibile):
        s.scarica(tenant, a, link.scade, link.firma)  # link ancora valido, allegato rimosso
    assert archivio.in_bucket(al.ALLEGATI) == {f"{tenant}/{a}"}
    archivio.guasto = False
    assert s.riconcilia_rimozioni(tenant) == 1
    assert archivio.in_bucket(al.ALLEGATI) == set()
    assert s.riconcilia_rimozioni(tenant) == 0


def test_download_endpoint(servizio: tuple[al.Allegati, ArchivioMemoria, ScannerFinto]) -> None:
    s, _, _ = servizio
    tenant = nuovo_tenant()
    a = s.carica(tenant, "application/pdf", PDF)
    s.scansiona(tenant, a)
    client = TestClient(create_app(Settings(database_url=None, environment="test"), allegati=s))
    url = f"/api/v1/allegati/{a}/contenuto"
    link = s.link(tenant, a)
    r = client.get(url, params=link.query())
    assert r.status_code == 200 and r.content == PDF
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["cache-control"] == "no-store"
    scaduto = s.link(tenant, a, durata=-1)
    assert client.get(url, params=scaduto.query()).status_code == 403
    assert client.get(url, params={**link.query(), "firma": "0" * 64}).status_code == 403
    s.rimuovi(tenant, a)
    assert client.get(url, params=link.query()).status_code == 404


def test_short_secret_rejected(migrated: str) -> None:
    with pytest.raises(ValueError):
        al.Allegati(migrated, ArchivioMemoria(), ScannerFinto(), b"corto")


def test_signing_key_rotation_without_data_loss(migrated: str) -> None:
    vecchio, nuovo = b"v" * 32, b"n" * 32
    archivio, scanner = ArchivioMemoria(), ScannerFinto()
    prima = al.Allegati(migrated, archivio, scanner, vecchio)
    tenant = nuovo_tenant()
    a = prima.carica(tenant, "application/pdf", PDF)
    prima.scansiona(tenant, a)
    link_vecchio = prima.link(tenant, a)
    # Rotazione: il nuovo segreto firma, il vecchio verifica ancora i link già emessi.
    durante = al.Allegati(migrated, archivio, scanner, nuovo, [vecchio])
    assert durante.scarica(tenant, a, link_vecchio.scade, link_vecchio.firma) == ("application/pdf", PDF)
    link_nuovo = durante.link(tenant, a)
    assert link_nuovo.firma != link_vecchio.firma
    # Fine rotazione: il vecchio segreto è tolto, i suoi link non valgono più, i dati restano.
    dopo = al.Allegati(migrated, archivio, scanner, nuovo)
    with pytest.raises(al.LinkNonValido):
        dopo.scarica(tenant, a, link_vecchio.scade, link_vecchio.firma)
    assert dopo.scarica(tenant, a, link_nuovo.scade, link_nuovo.firma) == ("application/pdf", PDF)
    with pytest.raises(ValueError):
        al.Allegati(migrated, archivio, scanner, nuovo, [b"corto"])
