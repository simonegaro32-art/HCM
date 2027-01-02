"""Aiuti comuni ai test di annullamento, ricorrenze, trasferimento delle richieste e checklist delle visite (ondata 6 di
M06). Orologio finto del server: 2030-01-07. Dati SINTETICI."""

# ruff: noqa: E501 (righe lunghe nei test)
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from hcm_backend import migrate
from hcm_backend.allegati import Allegati
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from tests import conservazione_ambiente as cons
from tests.account_ambiente import Azienda, azienda_nuova
from tests.auth_ambiente import CHIAVE_TICKET, CHIAVE_TOTP, Banco
from tests.cataloghi_ambiente import svuota_cataloghi_di_prova
from tests.operatori_ambiente import svuota_operatori_di_prova
from tests.parametri_ambiente import Amb, svuota_parametri_di_prova, svuota_tariffe_di_prova
from tests.pazienti_ambiente import svuota_pazienti_di_prova
from tests.pian_ambiente import cerca, conferma, richiesta_pianificabile, se
from tests.richieste_ambiente import riga, svuota_richieste_di_prova
from tests.veicoli_ambiente import svuota_veicoli_di_prova

LUN, MER, LUN2, MER2 = "2030-06-03", "2030-06-05", "2030-06-10", "2030-06-12"
MATTINA = {"start": "08:00", "end": "12:00"}
POMERIGGIO = {"start": "13:00", "end": "17:00"}


@contextmanager
def ambiente(owner_dsn: str, app_dsn: str, allegati: Allegati | None = None) -> Iterator[Amb]:
    migrate.run(owner_dsn, "upgrade", "head")
    banco = Banco(owner_dsn, app_dsn)
    app = create_app(
        Settings(
            database_url=app_dsn, environment="test", ticket_chiave=CHIAVE_TICKET, totp_chiave=CHIAVE_TOTP
        ),
        registro_audit=banco.audit,
        orologio=banco.orologio,
        allegati=allegati,
    )
    banco.audit.collega(app)
    with TestClient(app) as client:
        yield Amb(banco, client)
    svuota_tariffe_di_prova(owner_dsn)
    svuota_richieste_di_prova(owner_dsn)
    svuota_pazienti_di_prova(owner_dsn)
    cons.svuota_conservazione_di_prova(owner_dsn)
    svuota_operatori_di_prova(owner_dsn)
    svuota_veicoli_di_prova(owner_dsn)
    svuota_cataloghi_di_prova(owner_dsn)
    svuota_parametri_di_prova(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture
def amb(owner_dsn: str, app_dsn: str) -> Iterator[Amb]:
    with ambiente(owner_dsn, app_dsn) as x:
        yield x


@pytest.fixture
def az(amb: Amb) -> Azienda:
    return azienda_nuova(amb.owner)


def serie(
    amb: Amb, m: SimpleNamespace, fine: str = MER2, **extra: Any
) -> tuple[str, str, list[dict[str, Any]]]:
    """Richiesta ricorrente, lunedi e mercoledi mattina dal 3 giugno 2030: (richiesta, ricorrenza, occorrenze)."""
    x = riga(m.svc, recurrence={"weekdays": [1, 3], "start_date": LUN, "end_date": fine}, **extra)
    x.pop("requested_date")
    rid, occ = richiesta_pianificabile(amb, m, x)
    return rid, dettaglio(amb, m, rid)["lines"][0]["recurrence"]["id"], occ


def dettaglio(amb: Amb, m: SimpleNamespace, rid: str, h: dict[str, str] | None = None) -> dict[str, Any]:
    r = amb.client.get(amb.s(m.az, m.sede, "requests", rid), headers=h or m.h)
    assert r.status_code == 200, r.text
    return dict(r.json())


def occorrenze(amb: Amb, m: SimpleNamespace, rid: str) -> list[dict[str, Any]]:
    r = amb.client.get(
        amb.s(m.az, m.sede, "requests", rid, "occurrences"), headers=m.h, params={"limit": 100}
    )
    assert r.status_code == 200, r.text
    return list(r.json()["items"])


def date_vive(amb: Amb, m: SimpleNamespace, rid: str) -> list[str]:
    return [o["intended_date"] for o in occorrenze(amb, m, rid) if o["planning_state"] != "annullata"]


def conferma_occ(amb: Amb, m: SimpleNamespace, occ: str) -> SimpleNamespace:
    p = cerca(amb, m, occurrence_id=occ).json()["proposals"][0]
    r = conferma(amb, m, p)
    assert r.status_code == 200, r.text
    return SimpleNamespace(
        id=r.json()["visits"][0]["visit_id"], occ=occ, cambio=p["changes"][0], proposta=p,
        veicolo=p["changes"][0]["vehicle_id"], ops=[a["operator_id"] for a in p["changes"][0]["assignments"]],
    )  # fmt: skip


def annulla_visita(
    amb: Amb,
    m: SimpleNamespace,
    vid: str,
    versione: int = 1,
    motivo: str = "richiesta_paziente",
    h: Any = None,
) -> Any:
    return amb.client.post(
        amb.s(m.az, m.sede, "visits", vid, "cancel"),
        headers={**(h or m.h), **se(str(versione))},
        json={"reason_code": motivo},
    )


def annulla_occ(
    amb: Amb, m: SimpleNamespace, rid: str, occ: str, versione: int = 1, motivo: str = "altro", h: Any = None
) -> Any:
    return amb.client.post(
        amb.s(m.az, m.sede, "requests", rid, "occurrences", occ, "cancel"),
        headers={**(h or m.h), **se(str(versione))},
        json={"reason_code": motivo},
    )


def anteprima(amb: Amb, m: SimpleNamespace, ric: str, h: Any = None, **corpo: Any) -> Any:
    return amb.client.post(
        amb.s(m.az, m.sede, "recurrences", ric, "preview-change"), headers=h or m.h, json=corpo
    )


def applica(amb: Amb, m: SimpleNamespace, ric: str, digest: str, h: Any = None, **corpo: Any) -> Any:
    return amb.client.post(
        amb.s(m.az, m.sede, "recurrences", ric, "apply-change"),
        headers={**(h or m.h), **se(digest)},
        json=corpo,
    )


def termina(
    amb: Amb,
    m: SimpleNamespace,
    ric: str,
    digest: str,
    da: str,
    motivo: str = "richiesta_paziente",
    h: Any = None,
) -> Any:
    return amb.client.post(
        amb.s(m.az, m.sede, "recurrences", ric, "terminate"),
        headers={**(h or m.h), **se(digest)},
        json={"from_date": da, "reason_code": motivo},
    )


def outbox(amb: Amb, m: SimpleNamespace) -> list[str]:
    return [r[0] for r in amb.righe(m.az, "SELECT tipo FROM tec_outbox ORDER BY id")]
