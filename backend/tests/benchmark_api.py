# ruff: noqa: E501, F811, S311 (testo lungo; fixture importate; seme fisso, nessuna crittografia)
"""Tempi visti da chi chiama l'API, con PostgreSQL vero (MAT-026, TST-018; TBD-26; REQ-ARC-019; DoR M07 §10). SINTETICI.

pytest non lo raccoglie da solo. Da `backend/`, con PostgreSQL usa e getta:

    HCM_PG_ADMIN_DSN=... HCM_BENCHMARK_USCITA=X.json PYTHONPATH=src python -m pytest -q -s tests/benchmark_api.py

Una sede con 30 operatori, 12 mezzi e 40 visite confermate in un giorno, ognuna in una casa diversa. Le richieste passano una
alla volta dalle rotte vere: sessione, permessi, RLS, lettura dei dati, stime di viaggio, motore, scrittura. Il server gira
nello stesso processo: manca la rete, e il servizio dei viaggi e finto e risponde subito."""

from __future__ import annotations

import json
import os
import random
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from hcm_backend import stime
from tests.account_ambiente import Azienda
from tests.benchmark_motore import _numero, ambiente, percentile
from tests.parametri_ambiente import Amb
from tests.pian_ambiente import GIORNO, cerca, conferma, mondo, richiesta_pianificabile
from tests.richieste_ambiente import riga
from tests.test_giri_api import paziente
from tests.test_scenari_api import assente, scenari
from tests.test_stime_api import Servizio
from tests.test_urgenze_api import urgente
from tests.variazioni_ambiente import amb, az  # noqa: F401

pytestmark = pytest.mark.db
SEME = 7
CONFERMATE, RICERCHE, URGENZE, SERIE, LETTURE = 40, 20, 10, 6, 30


class Cronometro:
    def __init__(self, servizio: Servizio) -> None:
        self.servizio, self.righe = servizio, list[dict[str, Any]]()

    def __call__(self, che: str, chiama: Callable[[], Any], proposte: bool = True) -> Any:
        prima, avvio = len(self.servizio.corpi), time.monotonic()
        r = chiama()
        secondi = time.monotonic() - avvio
        assert r.status_code in (200, 201), r.text
        corpi = self.servizio.corpi[prima:]
        j = r.json()
        if proposte:
            assert j["proposals"], j
        self.righe.append(
            {
                "operazione": che, "secondi": round(secondi, 4), "chiamate": len(corpi),
                "tratte": sum(len(c["tratte"]) for c in corpi), "esito": j.get("result_class"),
            }
        )  # fmt: skip
        return r


def test_tempi_attraverso_l_api(amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch) -> None:
    avvio = time.monotonic()
    servizio = Servizio()
    monkeypatch.setattr(stime.adattatore_predefinito(), "provider", servizio)
    misura = Cronometro(servizio)
    rnd = random.Random(SEME)
    m = mondo(amb, az, veicoli=12, operatori=30)

    def casa() -> SimpleNamespace:
        return paziente(amb, m, (round(12 + rnd.gauss(0, 0.045), 4), round(42 + rnd.gauss(0, 0.035), 4)))

    def occorrenza(p: SimpleNamespace, ora: int, ore: int, priorita: str = "ordinaria") -> str:
        r = riga(m.svc, requested_date=GIORNO, window={"start": f"{ora:02d}:00", "end": f"{ora + ore:02d}:00", "mode": "inizio"})  # fmt: skip
        return str(richiesta_pianificabile(amb, p, r, priority=priorita)[1][0]["id"])

    confermate = []
    for _ in range(CONFERMATE):
        p = casa()
        occ = occorrenza(p, rnd.randint(8, 15), 2)
        trovata = cerca(amb, p, occurrence_id=occ).json()["proposals"][0]
        r = misura("conferma di una visita", lambda p=p, x=trovata: conferma(amb, p, x), proposte=False)  # type: ignore[misc]
        confermate.append(
            (r.json()["visits"][0]["visit_id"], trovata["changes"][0]["assignments"][0]["operator_id"])
        )
    for _ in range(RICERCHE):
        p = casa()
        occ = occorrenza(p, 8, 9)
        for che in ("orari per una visita, casa mai vista", "orari per una visita, strade gia note"):
            misura(che, lambda o=occ, p=p: cerca(amb, p, occurrence_id=o))  # type: ignore[misc]
    for _ in range(URGENZE):
        p = casa()
        occ = occorrenza(p, rnd.randint(9, 14), 2, "urgente")
        misura("urgenza, casa mai vista", lambda o=occ, p=p: urgente(amb, p, o))  # type: ignore[misc]
    for _ in range(SERIE):
        # otto visite dello stesso giorno in otto finestre: una proposta sola
        p = casa()
        righe = [
            riga(m.svc, requested_date=GIORNO, window={"start": f"{h:02d}:00", "end": f"{h + 1:02d}:00", "mode": "inizio"})
            for h in range(8, 16)
        ]  # fmt: skip
        rid, _ = richiesta_pianificabile(amb, p, *righe)
        misura("otto visite insieme", lambda r=rid, p=p: cerca(amb, p, request_id=r))  # type: ignore[misc]
    persone = [o for _, o in confermate]
    for chi in sorted(set(persone), key=lambda o: (-persone.count(o), o))[:6]:
        r = misura("assenza di un operatore", lambda c=chi: assente(amb, m, c), proposte=False)  # type: ignore[misc]
        visite = [v for v, o in confermate if o == chi]
        misura("scenari per le sue visite", lambda v=visite: scenari(amb, m, *v), proposte=False)  # type: ignore[misc]
    for _ in range(LETTURE):
        misura(
            "elenco delle visite del giorno",
            lambda: amb.client.get(
                amb.s(az, m.sede, f"visits?from={GIORNO}&to={GIORNO}&limit=100"), headers=m.h
            ),
            proposte=False,
        )
    print("\n" + tabella(misura.righe))
    if uscita := os.environ.get("HCM_BENCHMARK_USCITA"):
        pg = amb.righe(az, "SHOW server_version")[0][0]
        dati = {
            "id": str(uuid.uuid4()), "test_id": ["TV-ARC-019", "TV-OPT-015"], "che": "api", "semi": str(SEME),
            "requisiti": ["REQ-ARC-019", "REQ-OPT-015"], "accettazione": ["CA-OPT-015-01"],
            "durata_s": round(time.monotonic() - avvio), "esito": "PASS",
            "ambiente": {**ambiente(1), "postgresql": pg}, "righe": misura.righe,
            "limiti": "server nello stesso processo, nessuna rete; una richiesta alla volta; servizio dei viaggi finto",
        }  # fmt: skip
        Path(uscita).write_text(json.dumps(dati, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def tabella(righe: list[dict[str, Any]]) -> str:
    testo = [
        "| Operazione | Misure | p50 s | p95 s | max s | Chiamate al servizio dei viaggi (max) | Tratte chieste (max) |",
        "|---|---|---|---|---|---|---|",
    ]
    for che in dict.fromkeys(r["operazione"] for r in righe):
        rs = [r for r in righe if r["operazione"] == che]
        t = [r["secondi"] for r in rs]
        testo.append(
            f"| {che} | {len(rs)} | {_numero(percentile(t, 0.5))} | {_numero(percentile(t, 0.95))} | {_numero(max(t))} | "
            f"{max(r['chiamate'] for r in rs)} | {max(r['tratte'] for r in rs)} |"
        )
    return "\n".join(testo)
