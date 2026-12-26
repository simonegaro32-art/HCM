"""Ambiente di prova per la pianificazione via API (W-HUB-006 e seguenti, ondata 3 di M06, PR2): azienda sintetica con
catalogo, operatori con turno, veicolo, paziente con domicilio e coordinate, richiesta con occorrenze. Nessun dato reale:
nomi, codici e coordinate inventati (coordinate: x = est, y = nord)."""

# ruff: noqa: E501 (righe lunghe di SQL nei test)
from __future__ import annotations

import secrets
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import psycopg

from tests.account_ambiente import Azienda
from tests.cataloghi_ambiente import inserisci_voce
from tests.operatori_ambiente import inserisci_operatore
from tests.parametri_ambiente import Amb, D
from tests.pazienti_ambiente import CITTA, COGNOME, NOME, VIA, inserisci_paziente
from tests.richieste_ambiente import corpo, inserisci_prestazione, riga
from tests.veicoli_ambiente import inserisci_veicolo

GIORNO = "2030-06-03"  # lunedi, ora legale (UTC+2); l'orologio finto del server e 2030-01-07
SEDE_XY = (12.0, 42.0)
CASA_XY = (12.05, 42.0)  # a circa 4 km: pochi minuti di viaggio


def chiave() -> dict[str, str]:
    return {"Idempotency-Key": str(uuid.uuid4())}


def se(digest: str) -> dict[str, str]:
    return {"If-Match": f'"{digest}"'}


def ora_db() -> datetime:
    return datetime.now(UTC)


def verifica(occ: str | uuid.UUID, **extra: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "occurrence_id": str(occ),
        "channel": "telefono",
        "outcome": "accettato",
        "declared_at": ora_db().isoformat(),
    }
    base.update(extra)
    return base


def sede_con_turni(amb: Amb, m: SimpleNamespace, *giorni: str) -> None:
    """Un operatore senza qualifiche in turno: la sede ha i turni di quei giorni, ma nessuno puo servire la visita."""
    o = inserisci_operatore(amb.owner, m.az.id, m.sede, f"NQ{secrets.token_hex(3).upper()}")
    for g in giorni or (GIORNO,):
        turno(amb.owner, m.az, m.sede, o, m.d, g)


def coords_sede(
    amb: Amb, az: Azienda, sede: uuid.UUID, h: dict[str, str], xy: tuple[float, float] = SEDE_XY
) -> None:
    r = amb.client.get(amb.s(az, sede), headers=h)
    assert r.status_code == 200, r.text
    r = amb.client.patch(
        amb.s(az, sede),
        headers={**h, "If-Match": r.headers["ETag"]},
        json={"coordinates": {"x": xy[0], "y": xy[1], "quality": "manuale"}},
    )
    assert r.status_code == 200, r.text


def turno(
    owner: str,
    az: Azienda,
    sede: uuid.UUID,
    operatore: uuid.UUID,
    attore: uuid.UUID,
    giorno: str = GIORNO,
    da: str = "08:00",
    a: str = "18:00",
) -> None:
    with psycopg.connect(owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        r: Any = c.execute(
            "INSERT INTO shift_revision (tenant_id, site_id, operator_id, service_date, revision_no, source_kind, created_by) "
            "VALUES (%s, %s, %s, %s, 1, 'manuale', %s) RETURNING id",
            (az.id, sede, operatore, giorno, attore),
        ).fetchone()
        c.execute(
            "INSERT INTO shift_segment (tenant_id, shift_revision_id, period, kind) VALUES (%s, %s, "
            "tstzrange(%s::timestamptz, %s::timestamptz, '[)'), 'lavoro')",
            (az.id, r[0], f"{giorno} {da}+02", f"{giorno} {a}+02"),
        )


def qualifica(owner: str, az: Azienda, operatore: uuid.UUID, q: uuid.UUID, attore: uuid.UUID) -> None:
    with psycopg.connect(owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute(
            "INSERT INTO operator_qualification (tenant_id, operator_id, qualification_id, valid_from, created_by) "
            "VALUES (%s, %s, %s, '2030-01-01', %s)",
            (az.id, operatore, q, attore),
        )


def domicilio_coord(
    owner: str, az: Azienda, paz: uuid.UUID, attore: uuid.UUID, xy: tuple[float, float] | None = CASA_XY
) -> uuid.UUID:
    with psycopg.connect(owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        x, y = xy if xy else (None, None)
        r: Any = c.execute(
            "INSERT INTO patient_address (tenant_id, patient_id, street, civic, city, coordinates, geocode_quality, created_by) "
            "VALUES (%s, %s, %s, '7', %s, "
            "CASE WHEN %s::float8 IS NULL THEN NULL ELSE point(%s::float8, %s::float8) END, "
            "CASE WHEN %s::float8 IS NULL THEN NULL ELSE 'alta' END, %s) RETURNING id",
            (az.id, paz, VIA, CITTA, x, x, y, x, attore),
        ).fetchone()
    return uuid.UUID(str(r[0]))


def mondo(
    amb: Amb,
    az: Azienda,
    *,
    veicoli: int = 1,
    posti: int = 1,
    operatori: int | None = None,
    giorni: tuple[str, ...] = (GIORNO,),
    sede: uuid.UUID | None = None,
    coordinate: bool = True,
) -> SimpleNamespace:
    """Direzione sulla sede, catalogo (una qualifica, prestazione con `posti` posti di 30 minuti), operatori con
    turno 8-18, un veicolo, un paziente col domicilio e la sede con le coordinate."""
    sede = sede or az.s1
    d, h = amb.utente(az, D, [az.s1, az.s2])
    amb.sede(h, sede)
    if coordinate:
        coords_sede(amb, az, sede, h)
    sfx = secrets.token_hex(3).upper()
    q = inserisci_voce(amb.owner, az.id, "qualification", f"Q{sfx}")
    svc, rev = inserisci_prestazione(amb.owner, az.id, d, f"P{sfx}", ruoli=((q, posti),), durata=1800)
    ops = [
        inserisci_operatore(amb.owner, az.id, sede, f"OP{i}{sfx}")
        for i in range(operatori if operatori is not None else posti + 1)
    ]
    for o in ops:
        qualifica(amb.owner, az, o, q, d)
        for g in giorni:
            turno(amb.owner, az, sede, o, d, g)
    veicoli_ids = [
        inserisci_veicolo(amb.owner, az.id, sede, f"MZ{i}{sfx}", f"ZP{i}{sfx}") for i in range(veicoli)
    ]
    veicolo = veicoli_ids[0]
    paz = inserisci_paziente(amb.owner, az.id, sede, d, NOME, COGNOME)
    ind = domicilio_coord(amb.owner, az, paz, d, CASA_XY if coordinate else None)
    return SimpleNamespace(
        az=az,
        sede=sede,
        d=d,
        h=h,
        q=q,
        svc=svc,
        rev=rev,
        ops=ops,
        veicolo=veicolo,
        paz=paz,
        ind=ind,
        posti=posti,
    )


def richiesta_pianificabile(
    amb: Amb, m: SimpleNamespace, *righe: dict[str, Any], **extra: Any
) -> tuple[str, list[dict[str, Any]]]:
    """Crea la richiesta (bozza), la porta a `da_pianificare` e restituisce (id, occorrenze)."""
    r = amb.client.post(
        amb.s(m.az, m.sede, "requests"),
        headers={**m.h, **chiave()},
        json=corpo(m.paz, *(righe or (riga(m.svc, requested_date=GIORNO),)), **extra),
    )
    assert r.status_code == 201, r.text
    rich = r.json()
    p = amb.client.patch(
        amb.s(m.az, m.sede, "requests", rich["id"]),
        headers={**m.h, "If-Match": f'"{rich["version"]}"'},
        json={"state": "da_pianificare"},
    )
    assert p.status_code == 200, p.text
    o = amb.client.get(amb.s(m.az, m.sede, "requests", rich["id"], "occurrences"), headers=m.h)
    assert o.status_code == 200, o.text
    return str(rich["id"]), list(o.json()["items"])


def cerca(amb: Amb, m: SimpleNamespace, **corpo_: Any) -> Any:
    return amb.client.post(amb.s(m.az, m.sede, "planning", "slot-searches"), headers=m.h, json=corpo_)


def conferma(
    amb: Amb,
    m: SimpleNamespace,
    proposta: dict[str, Any],
    occ: list[str] | None = None,
    *,
    verifiche: list[dict[str, Any]] | None = None,
    key: dict[str, str] | None = None,
    digest: str | None = None,
    h: dict[str, str] | None = None,
) -> Any:
    sel = occ if occ is not None else [c["occurrence_id"] for c in proposta["changes"]]
    return amb.client.post(
        amb.s(m.az, m.sede, "planning", "proposals", proposta["id"], "confirm"),
        headers={**(h or m.h), **(key or chiave()), **se(digest or proposta["digest"])},
        json={
            "selected_occurrence_ids": sel,
            "patient_verifications": verifiche if verifiche is not None else [verifica(o) for o in sel],
        },
    )


def conta(amb: Amb, az: Azienda, *tabelle: str) -> list[int]:
    return [int(amb.righe(az, f"SELECT count(*) FROM {t}")[0][0]) for t in tabelle]  # noqa: S608


def fermo_veicolo(
    owner: str,
    az: Azienda,
    veicolo: uuid.UUID,
    attore: uuid.UUID,
    da: str = f"{GIORNO} 00:00+02",
    a: str = f"{GIORNO} 23:00+02",
) -> None:
    with psycopg.connect(owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute(
            "INSERT INTO vehicle_unavailability (tenant_id, vehicle_id, period, reason_code, created_by) "
            "VALUES (%s, %s, tstzrange(%s::timestamptz, %s::timestamptz, '[)'), 'manutenzione', %s)",
            (az.id, veicolo, da, a, attore),
        )


def collega_operatore(amb: Amb, az: Azienda, account_id: uuid.UUID, operatore: uuid.UUID) -> None:
    with psycopg.connect(amb.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute("UPDATE account SET operator_id = %s WHERE id = %s", (operatore, account_id))
