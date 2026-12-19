"""Conferma delle occupazioni sul database (W-VEH-001; REQ-VEH-001, CA-VEH-001-01, TV-VEH-001; SC-03-11;
HCM-07 §9.2; HCM-15:157). Ruolo applicativo reale.

Provati: proposta pura poi conferma (due visite e un veicolo: la seconda conferma e rifiutata dal database
anche forzandola), due conferme CONCORRENTI dello stesso mezzo (vince la prima, la seconda fallisce, una sola
riga attiva), fermo del veicolo e veicolo non attivo o d'altra sede rifiutati, sostituzione atomica (in caso
di errore restano le occupazioni originali), occupazione gia sostituita da un altro rifiutata, operatore in
una sede non operativa rifiutato. Dati sintetici."""

# ruff: noqa: E501 (righe lunghe di SQL e commenti nei test)
from __future__ import annotations

import asyncio
import dataclasses
import secrets
import threading
import uuid
from collections.abc import Awaitable, Callable, Iterator, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest
from sqlalchemy import text

from hcm_backend import ambito, contesto, db, migrate
from hcm_backend.assegnazione_veicoli import Uso, VeicoloCandidato, proponi
from hcm_backend.occupazioni import (
    NonConfermabile,
    NuovaOccupazione,
    OccupazioneNonAttiva,
    RisorsaNonValida,
    Sostituita,
)
from hcm_backend.occupazioni import conferma as conferma_reale
from tests.account_ambiente import Azienda, azienda_nuova, inserisci
from tests.operatori_ambiente import inserisci_operatore, svuota_operatori_di_prova
from tests.veicoli_ambiente import inserisci_veicolo, svuota_veicoli_di_prova

pytestmark = pytest.mark.db
T0 = datetime(2031, 3, 3, 8, 0, tzinfo=UTC)


def h(ore: float) -> datetime:
    return T0 + timedelta(hours=ore)


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    svuota_veicoli_di_prova(owner_dsn)
    svuota_operatori_di_prova(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture(autouse=True)
def _pulito(schema: str) -> Iterator[None]:
    yield
    svuota_veicoli_di_prova(schema)
    svuota_operatori_di_prova(schema)


async def conferma(
    conn: Any,
    tenant: uuid.UUID,
    attore: uuid.UUID,
    nuove: Sequence[NuovaOccupazione],
    sostituisce: Sequence[Sostituita] = (),
) -> list[uuid.UUID]:
    """Dopo 0048 ogni occupazione cita una revisione e un blocco: come fara la conferma delle visite, prende PRIMA i
    lock di ambito (stesso helper di `occupazioni.conferma`, rientranti), poi crea revisione e blocchi nella stessa
    transazione e passa il tutto al servizio. Le asserzioni delle prove non cambiano."""
    await ambito.blocca_intervalli(conn, tenant, [(n.sede, n.inizio, n.fine) for n in nuove])
    if not nuove:
        return await conferma_reale(conn, tenant, attore, nuove, sostituisce)
    inizio, fine = min(n.inizio for n in nuove), max(n.fine for n in nuove)
    veicoli = list(dict.fromkeys(n.id_risorsa for n in nuove if n.risorsa == "veicolo"))
    operatori = list(dict.fromkeys(n.id_risorsa for n in nuove if n.risorsa == "operatore"))
    sede_rev = nuove[0].sede
    if veicoli:  # la revisione sta nella sede REALE del primo mezzo (un mezzo d'altra sede fallisce poi sulla FK del servizio)
        sede_rev = (
            await conn.execute(
                text("SELECT site_id FROM vehicle WHERE tenant_id = :t AND id = :v"),
                {"t": tenant, "v": veicoli[0]},
            )
        ).scalar_one()
    rev = (
        await conn.execute(
            text(
                "INSERT INTO schedule_revision (tenant_id, site_id, cause, approved_by) "
                "VALUES (:t, :s, 'conferma', :a) RETURNING id"
            ),
            {"t": tenant, "s": sede_rev, "a": attore},
        )
    ).scalar_one()
    blocchi: dict[uuid.UUID, uuid.UUID] = {}
    if not veicoli:
        veicoli = [
            (
                await conn.execute(
                    text(
                        "INSERT INTO vehicle (tenant_id, site_id, code, plate_normalized) "
                        "VALUES (:t, :s, :c, :p) RETURNING id"
                    ),
                    {
                        "t": tenant,
                        "s": sede_rev,
                        "c": "ZB" + secrets.token_hex(3).upper(),
                        "p": "ZP" + secrets.token_hex(4).upper(),
                    },
                )
            ).scalar_one()
        ]
    for v in veicoli:
        # il blocco sta nella sede REALE del mezzo: un mezzo d'altra sede fallisce poi sulla FK del servizio
        sede_v = (
            await conn.execute(
                text("SELECT site_id FROM vehicle WHERE tenant_id = :t AND id = :v"), {"t": tenant, "v": v}
            )
        ).scalar_one()
        blocchi[v] = (
            await conn.execute(
                text(
                    "INSERT INTO route_block (tenant_id, site_id, schedule_revision_id, vehicle_id, planned_departure, "
                    "planned_return, start_anchor_kind, end_anchor_kind) "
                    "SELECT :t, :s, id, :v, :da, :a, 'sede', 'sede' FROM schedule_revision "
                    "WHERE tenant_id = :t AND id = :r RETURNING id"
                ),
                {"t": tenant, "s": sede_v, "r": rev, "v": v, "da": inizio, "a": fine},
            )
        ).scalar_one()
    primo = blocchi[veicoli[0]]
    sede_primo = (
        await conn.execute(
            text("SELECT site_id FROM route_block WHERE tenant_id = :t AND id = :b"),
            {"t": tenant, "b": primo},
        )
    ).scalar_one()
    for i, o in enumerate(operatori):
        await conn.execute(
            text(
                "INSERT INTO route_block_member (tenant_id, site_id, route_block_id, operator_id, member_role) "
                "VALUES (:t, :s, :b, :o, :r)"
            ),
            {"t": tenant, "s": sede_primo, "b": primo, "o": o, "r": "conducente" if i == 0 else "passeggero"},
        )
    pronte = [
        dataclasses.replace(
            n,
            source_schedule_revision_id=rev,
            route_block_id=primo if n.risorsa == "operatore" else blocchi[n.id_risorsa],
        )
        for n in nuove
    ]
    return await conferma_reale(conn, tenant, attore, pronte, sostituisce)


def _base(dsn: str) -> tuple[Azienda, uuid.UUID]:
    az = azienda_nuova(dsn)
    return az, inserisci(dsn, az, "amministrativo", [az.s1, az.s2])


def esegui(app_dsn: str, tenant: uuid.UUID, azione: Callable[[Any], Awaitable[Any]]) -> Any:
    """Una transazione dell'applicazione col contesto dell'azienda; l'errore annulla tutto."""

    async def go() -> Any:
        engine = db.make_engine(app_dsn)
        try:
            async with contesto.transazione_async(engine, tenant) as conn:
                return await azione(conn)
        finally:
            await engine.dispose()

    return asyncio.run(go())


def confermati(
    app_dsn: str,
    az: Azienda,
    attore: uuid.UUID,
    nuove: Sequence[NuovaOccupazione],
    sostituisce: Sequence[Sostituita] = (),
) -> list[uuid.UUID]:
    return esegui(app_dsn, az.id, lambda conn: conferma(conn, az.id, attore, nuove, sostituisce))  # type: ignore[no-any-return]


def attive(owner: str, az: Azienda, tabella: str) -> list[tuple[Any, ...]]:
    with psycopg.connect(owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(az.id),))
        return c.execute(
            f"SELECT id, lower(occupied_range), upper(occupied_range) FROM {tabella} WHERE active ORDER BY 2"  # noqa: S608
        ).fetchall()


def mezzo(v: uuid.UUID, sede: uuid.UUID, da: float, a: float) -> NuovaOccupazione:
    return NuovaOccupazione("veicolo", v, sede, h(da), h(a))


def test_ca_proposta_poi_conferma_due_visite_un_veicolo(schema: str, app_dsn: str) -> None:
    """La proposta assegna il mezzo a una sola visita; forzare la seconda conferma: rifiutata."""
    az, attore = _base(schema)
    v1 = inserisci_veicolo(schema, az.id, az.s1, "MZ10", "ZZ100AA")
    u1, u2 = uuid.uuid4(), uuid.uuid4()
    proposta = proponi(
        [Uso(u1, az.s1, h(0), h(2)), Uso(u2, az.s1, h(1), h(3))],
        {v1: VeicoloCandidato("MZ10", az.s1, "attivo")},
    )
    assert proposta.assegnazioni == {u1: v1} and proposta.richiede_conferma
    confermati(app_dsn, az, attore, [mezzo(v1, az.s1, 0, 2)])
    with pytest.raises(NonConfermabile) as e:
        confermati(app_dsn, az, attore, [mezzo(v1, az.s1, 1, 3)])
    assert e.value.codice == "sovrapposizione"
    assert len(attive(schema, az, "vehicle_commitment")) == 1


def test_sc_03_11_conferme_concorrenti_dello_stesso_mezzo_vince_una(schema: str, app_dsn: str) -> None:
    az, attore = _base(schema)
    v1 = inserisci_veicolo(schema, az.id, az.s1, "MZ11", "ZZ110AA")
    barriera = threading.Barrier(2)
    esiti: list[str] = []

    def prova(da: float, a: float) -> None:
        async def azione(conn: Any) -> None:
            await asyncio.to_thread(barriera.wait, 10)
            await conferma(conn, az.id, attore, [mezzo(v1, az.s1, da, a)])
            await asyncio.sleep(0.3)  # la prima tiene aperta la transazione: l'altra deve aspettarla

        try:
            esegui(app_dsn, az.id, azione)
            esiti.append("ok")
        except NonConfermabile as exc:
            esiti.append(exc.codice)

    fili = [threading.Thread(target=prova, args=(0, 2)), threading.Thread(target=prova, args=(1, 3))]
    for f in fili:
        f.start()
    for f in fili:
        f.join(30)
    assert sorted(esiti) == ["ok", "sovrapposizione"]
    assert len(attive(schema, az, "vehicle_commitment")) == 1


def test_issue_141_conferme_concorrenti_ripetute_mai_stallo(schema: str, app_dsn: str) -> None:
    """Issue #141: le conferme concorrenti dello stesso mezzo, ripetute 10 volte, finiscono sempre con una
    conferma e una `sovrapposizione`, mai con uno stallo (40P01): i lock di ambito le mettono in fila."""
    az, attore = _base(schema)
    v1 = inserisci_veicolo(schema, az.id, az.s1, "MZ19", "ZZ190AA")
    for giro in range(10):
        barriera = threading.Barrier(2)
        esiti: list[str] = []
        base = giro * 24.0

        def prova(
            da: float, a: float, barriera: threading.Barrier = barriera, esiti: list[str] = esiti
        ) -> None:
            async def azione(conn: Any) -> None:
                await asyncio.to_thread(barriera.wait, 10)
                await conferma(conn, az.id, attore, [mezzo(v1, az.s1, da, a)])

            try:
                esegui(app_dsn, az.id, azione)
                esiti.append("ok")
            except NonConfermabile as exc:
                esiti.append(exc.codice)
            except Exception as exc:  # lo stallo o altro: registrato per l'asserzione
                esiti.append(type(exc).__name__)

        fili = [
            threading.Thread(target=prova, args=(base, base + 2)),
            threading.Thread(target=prova, args=(base + 1, base + 3)),
        ]
        for f in fili:
            f.start()
        for f in fili:
            f.join(30)
        assert sorted(esiti) == ["ok", "sovrapposizione"], (giro, esiti)
    assert len(attive(schema, az, "vehicle_commitment")) == 10


def test_ambiti_presi_in_ordine_stabile_giorni_incrociati(schema: str, app_dsn: str) -> None:
    """Due conferme che toccano gli stessi due giorni con intervalli dati in ordine opposto (e un mezzo e un
    operatore in comune): i lock sono presi nello stesso ordine, una attende l'altra, nessuno stallo."""
    az, attore = _base(schema)
    v1 = inserisci_veicolo(schema, az.id, az.s1, "MZ20", "ZZ200AA")
    v2 = inserisci_veicolo(schema, az.id, az.s1, "MZ21", "ZZ210AA")
    barriera = threading.Barrier(2)
    esiti: list[str] = []
    giorno1 = [mezzo(v1, az.s1, 0, 1), mezzo(v2, az.s1, 24, 25)]
    giorno2 = [mezzo(v2, az.s1, 24.5, 25.5), mezzo(v1, az.s1, 0.5, 1.5)]

    def prova(nuove: list[NuovaOccupazione]) -> None:
        async def azione(conn: Any) -> None:
            await asyncio.to_thread(barriera.wait, 10)
            await conferma(conn, az.id, attore, nuove)
            await asyncio.sleep(0.2)

        try:
            esegui(app_dsn, az.id, azione)
            esiti.append("ok")
        except NonConfermabile as exc:
            esiti.append(exc.codice)
        except Exception as exc:
            esiti.append(type(exc).__name__)

    fili = [threading.Thread(target=prova, args=(giorno1,)), threading.Thread(target=prova, args=(giorno2,))]
    for f in fili:
        f.start()
    for f in fili:
        f.join(30)
    assert sorted(esiti) == ["ok", "sovrapposizione"]
    assert len(attive(schema, az, "vehicle_commitment")) == 2


def test_fermo_stato_e_sede_del_veicolo(schema: str, app_dsn: str) -> None:
    az, attore = _base(schema)
    v1 = inserisci_veicolo(schema, az.id, az.s1, "MZ12", "ZZ120AA")
    spento = inserisci_veicolo(schema, az.id, az.s1, "MZ13", "ZZ130AA", stato="non_attivo")
    with psycopg.connect(schema) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(az.id),))
        c.execute(
            "INSERT INTO vehicle_unavailability (tenant_id, vehicle_id, period, reason_code, created_by) "
            "VALUES (%s, %s, tstzrange(%s, %s, '[)'), 'manutenzione', %s)",
            (az.id, v1, h(1), h(2), attore),
        )
        c.commit()
    for nuova in (mezzo(v1, az.s1, 1.5, 3), mezzo(spento, az.s1, 0, 1), mezzo(v1, az.s2, 3, 4)):
        with pytest.raises(NonConfermabile) as e:
            confermati(app_dsn, az, attore, [nuova])
        assert e.value.codice == "veicolo_indisponibile"
    confermati(app_dsn, az, attore, [mezzo(v1, az.s1, 2, 3)])  # dopo il fermo `[)`
    assert len(attive(schema, az, "vehicle_commitment")) == 1


def test_sostituzione_atomica_e_conferma_vecchia(schema: str, app_dsn: str) -> None:
    """Sostituire un blocco: vecchie disattivate e nuove inserite insieme; con un errore restano le originali;
    chi sostituisce un'occupazione gia sostituita da un altro e rifiutato."""
    az, attore = _base(schema)
    op = inserisci_operatore(schema, az.id, az.s1, "OCC10")
    v1 = inserisci_veicolo(schema, az.id, az.s1, "MZ14", "ZZ140AA")
    v2 = inserisci_veicolo(schema, az.id, az.s1, "MZ15", "ZZ150AA")
    vecchie = confermati(
        app_dsn, az, attore, [NuovaOccupazione("operatore", op, az.s1, h(0), h(2)), mezzo(v1, az.s1, 0, 2)]
    )
    altro = confermati(app_dsn, az, attore, [mezzo(v2, az.s1, 5, 6)])
    sost = [Sostituita("operatore", vecchie[0]), Sostituita("veicolo", vecchie[1])]
    # la nuova versione va in conflitto (v2 occupato alle 5): nulla cambia
    with pytest.raises(NonConfermabile):
        confermati(
            app_dsn,
            az,
            attore,
            [NuovaOccupazione("operatore", op, az.s1, h(1), h(5.5)), mezzo(v2, az.s1, 1, 5.5)],
            sost,
        )
    assert [r[0] for r in attive(schema, az, "operator_commitment")] == [vecchie[0]]
    assert {r[0] for r in attive(schema, az, "vehicle_commitment")} == {vecchie[1], altro[0]}
    # sovrapposta alla vecchia: ammessa perche la vecchia e disattivata nella stessa transazione
    nuove = confermati(
        app_dsn,
        az,
        attore,
        [NuovaOccupazione("operatore", op, az.s1, h(1), h(3)), mezzo(v1, az.s1, 1, 3)],
        sost,
    )
    assert [r[0] for r in attive(schema, az, "operator_commitment")] == [nuove[0]]
    with pytest.raises(OccupazioneNonAttiva):  # la stessa sostituzione una seconda volta
        confermati(app_dsn, az, attore, [mezzo(v1, az.s1, 8, 9)], sost)


def test_operatore_fuori_dalla_sede_operativa(schema: str, app_dsn: str) -> None:
    az, attore = _base(schema)
    op = inserisci_operatore(schema, az.id, az.s1, "OCC11")
    with pytest.raises(RisorsaNonValida):
        confermati(app_dsn, az, attore, [NuovaOccupazione("operatore", op, az.s2, h(0), h(1))])
    assert attive(schema, az, "operator_commitment") == []


def test_sc_03_11_conferme_concorrenti_dello_stesso_operatore(schema: str, app_dsn: str) -> None:
    az, attore = _base(schema)
    op = inserisci_operatore(schema, az.id, az.s1, "OCC12")
    barriera = threading.Barrier(2)
    esiti: list[str] = []

    def prova(da: float, a: float) -> None:
        async def azione(conn: Any) -> None:
            await asyncio.to_thread(barriera.wait, 10)
            await conferma(conn, az.id, attore, [NuovaOccupazione("operatore", op, az.s1, h(da), h(a))])
            await asyncio.sleep(0.3)

        try:
            esegui(app_dsn, az.id, azione)
            esiti.append("ok")
        except NonConfermabile as exc:
            esiti.append(exc.codice)

    fili = [threading.Thread(target=prova, args=(0, 2)), threading.Thread(target=prova, args=(1, 3))]
    for f in fili:
        f.start()
    for f in fili:
        f.join(30)
    assert sorted(esiti) == ["ok", "sovrapposizione"]
    assert len(attive(schema, az, "operator_commitment")) == 1


@pytest.mark.parametrize("risorsa", ["operatore", "veicolo"])
def test_conferma_in_corso_blocca_trasferimento_fermo_e_cambio_di_stato(
    schema: str, app_dsn: str, risorsa: str
) -> None:
    """Finche la conferma non chiude, chi prende la riga di operatore o veicolo `FOR UPDATE` (trasferimento,
    fermo, rientro, cambio di stato) aspetta: niente occupazione confermata su una sede o un mezzo appena
    cambiati. Provato con un `lock_timeout` breve sull'altra connessione."""
    az, attore = _base(schema)
    op = inserisci_operatore(schema, az.id, az.s1, "OCC13")
    v1 = inserisci_veicolo(schema, az.id, az.s1, "MZ16", "ZZ160AA")
    tabella, rid = ("operator", op) if risorsa == "operatore" else ("vehicle", v1)
    nuova = NuovaOccupazione(risorsa, rid, az.s1, h(0), h(1))  # type: ignore[arg-type]
    esito: list[str] = []
    dentro = threading.Event()

    def altra_transazione() -> None:
        dentro.wait(10)
        with psycopg.connect(app_dsn) as c:
            c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(az.id),))
            c.execute("SET lock_timeout = '200ms'")
            try:
                c.execute(f"SELECT id FROM {tabella} WHERE id = %s FOR UPDATE", (rid,))  # noqa: S608
                esito.append("preso")
            except psycopg.errors.LockNotAvailable:
                esito.append("attende")

    async def azione(conn: Any) -> None:
        await conferma(conn, az.id, attore, [nuova])
        dentro.set()
        await asyncio.to_thread(filo.join, 10)

    filo = threading.Thread(target=altra_transazione)
    filo.start()
    esegui(app_dsn, az.id, azione)
    assert esito == ["attende"]


def test_insert_diretto_su_veicolo_in_fermo_rifiutato_dal_database(schema: str, app_dsn: str) -> None:
    """Anche scavalcando il servizio (INSERT del ruolo applicativo), un mezzo fermo non si occupa."""
    az, attore = _base(schema)
    v1 = inserisci_veicolo(schema, az.id, az.s1, "MZ17", "ZZ170AA")
    with psycopg.connect(schema) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(az.id),))
        c.execute(
            "INSERT INTO vehicle_unavailability (tenant_id, vehicle_id, period, reason_code, created_by) "
            "VALUES (%s, %s, tstzrange(%s, NULL, '[)'), 'guasto', %s)",
            (az.id, v1, h(1), attore),
        )
        c.commit()
    with psycopg.connect(app_dsn) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(az.id),))
        with pytest.raises(psycopg.errors.CheckViolation) as e:
            c.execute(
                "INSERT INTO vehicle_commitment (tenant_id, site_id, vehicle_id, occupied_range, created_by) "
                "VALUES (%s, %s, %s, tstzrange(%s, %s, '[)'), %s)",
                (az.id, az.s1, v1, h(5), h(6), attore),
            )
        assert e.value.diag.constraint_name == "vehicle_commitment_disponibile"


def test_origine_e_blocco_obbligatori_nelle_nuove_occupazioni(schema: str, app_dsn: str) -> None:
    """0048: il servizio scrive `source_schedule_revision_id` e `route_block_id`; senza, il database rifiuta (errore
    di database che si propaga, non un esito di dominio). Con entrambi (via il wrapper di questo modulo) passa."""
    az, attore = _base(schema)
    v1 = inserisci_veicolo(schema, az.id, az.s1, "MZ30", "ZZ300AA")

    async def senza_origine(conn: Any) -> list[uuid.UUID]:
        return await conferma_reale(conn, az.id, attore, [mezzo(v1, az.s1, 0, 1)])

    with pytest.raises(Exception, match="origine_obbligatoria"):
        esegui(app_dsn, az.id, senza_origine)
    assert attive(schema, az, "vehicle_commitment") == []
    assert len(confermati(app_dsn, az, attore, [mezzo(v1, az.s1, 0, 1)])) == 1  # controllo positivo
    with psycopg.connect(schema) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(az.id),))
        assert c.execute(
            "SELECT source_schedule_revision_id IS NOT NULL, route_block_id IS NOT NULL FROM vehicle_commitment"
        ).fetchone() == (True, True)
