"""Posizione SIMULATA dei mezzi, segnale perso, rientro in ritardo e mappa dell'ufficio (W-OPS-009, W-OPS-010, W-SEC-010, W-VEH-009;
CA-OPS-009-01, CA-OPS-010-01, CA-SEC-010-01, CA-VEH-009-01; TV-OPS-009/010, TV-SEC-010, TV-VEH-009; DEC-165, DEC-166; DoR M08 §9).
Sessioni reali, ruolo applicativo, RLS FORCE. Dati SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate)
from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from hcm_backend import contesto, mezzi_in_giro, osservabilita, previsioni_job, riesame_job, simulatore_mezzi
from hcm_backend.riesame_job import motore
from hcm_backend.simulatore_mezzi import Tappa, posizione
from hcm_backend.viaggi import Punto
from tests.account_ambiente import Azienda, azienda_nuova
from tests.parametri_ambiente import A, Amb
from tests.pian_ambiente import conta, mondo
from tests.previsioni_ambiente import IN_CODA, ricalcola
from tests.test_agenda_api import ok, persona, quando, registra
from tests.test_conflitti_api import impronta, leggi
from tests.test_giri_api import alle, fissa, istante, tre
from tests.test_notifiche_api import centro
from tests.test_riesame_api import dsn
from tests.variazioni_ambiente import amb, az  # noqa: F401
from tests.visite_ambiente import come

pytestmark = pytest.mark.db
T0 = datetime(2030, 1, 7, 8, tzinfo=UTC)


@pytest.fixture(autouse=True)
def ambiente_di_prova(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HCM_ENVIRONMENT", "dev")


def minuto(amb: Amb, m: SimpleNamespace, ora: str) -> list[uuid.UUID]:
    """Il controllo del programmatore a quell'ora."""

    async def fai() -> list[uuid.UUID]:
        engine = motore(amb.banco.app)
        try:
            return await simulatore_mezzi.programma(engine, m.az.id, istante(alle(ora)).astimezone(UTC))
        finally:
            await engine.dispose()

    return asyncio.run(fai())


def mappa(amb: Amb, m: SimpleNamespace, h: Any = None) -> Any:
    return amb.client.get(amb.s(m.az, m.sede, "fleet-map"), headers=h or m.h)


def mezzi(amb: Amb, m: SimpleNamespace) -> list[dict[str, Any]]:
    return list(ok(mappa(amb, m))["vehicles"])


def test_il_mezzo_simulato_segue_il_giro() -> None:
    m = timedelta(minutes=1)
    casa, a, b = Punto(10, 40), Punto(11, 41), Punto(12, 40)
    giro = [
        Tappa(casa, 0 * m, None),
        Tappa(a, 20 * m, T0 + 50 * m),
        Tappa(b, 10 * m, T0 + 90 * m),
        Tappa(casa, 20 * m, None),
    ]
    attesi = {
        -5: casa,
        0: casa,
        10: Punto(10.5, 40.5),
        20: a,
        49: a,
        55: Punto(11.5, 40.5),
        61: b,
        100: Punto(11, 40),
        500: casa,
    }
    for minuti, dove in attesi.items():
        qui = posizione(T0, giro, T0 + minuti * m)
        assert (qui.x, qui.y) == pytest.approx((dove.x, dove.y)), minuti
    # due tappe nello stesso punto: nessuna divisione per zero
    fermo = [Tappa(casa, 0 * m, None), Tappa(casa, 0 * m, T0 + 5 * m), Tappa(casa, 0 * m, None)]
    assert posizione(T0, fermo, T0 + m) == casa


def test_ca_ops_009_e_sec_010_una_riga_per_mezzo_e_nessuno_storico(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch, caplog: Any
) -> None:
    m, visite = tre(amb, az, veicoli=2, operatori=2)
    prima = impronta(amb, az)
    # senza sorgente: il mezzo fuori si vede, la posizione no, e nessun avviso
    monkeypatch.delenv("HCM_MEZZI_SIMULATI", raising=False)
    quando(amb, m, "09:10")
    assert minuto(amb, m, "09:10") == []
    [x] = mezzi(amb, m)
    assert x["signal"] is None and x["vehicle_id"] == visite[0].veicolo
    assert [t["visit_id"] for t in x["route"]["stops"]] == [v.id for v in visite] and x["route"]["team"]
    monkeypatch.setenv("HCM_MEZZI_SIMULATI", "1")
    with caplog.at_level(logging.DEBUG):
        minuto(amb, m, "09:10")
        r = ok(mappa(amb, m))
    [x] = r["vehicles"]
    assert r["simulated"] is True and x["signal"]["source"] == "simulata" and not x["signal"]["stale"]
    assert istante(x["signal"]["observed_at"]) == istante(alle("09:10"))
    casa = x["route"]["stops"][0]["coordinates"]
    assert x["signal"]["coordinates"] == casa and r["site_coordinates"] != casa
    assert str(casa["x"]) not in caplog.text
    # il dato nuovo prende il posto di quello di prima
    quando(amb, m, "09:50")
    minuto(amb, m, "09:50")
    [y] = mezzi(amb, m)
    assert y["signal"]["coordinates"] == x["route"]["stops"][1]["coordinates"] != casa
    assert conta(amb, az, "vehicle_position_current") == [1]
    assert impronta(amb, az) == prima  # nessuna visita e nessun orario cambiano
    # un giorno dopo non resta niente, nemmeno in audit, storico e avvisi
    monkeypatch.delenv("HCM_MEZZI_SIMULATI")
    engine_ora = istante(alle("09:51")).astimezone(UTC) + timedelta(days=1)

    async def dopo() -> None:
        engine = motore(amb.banco.app)
        try:
            await simulatore_mezzi.programma(engine, az.id, engine_ora)
        finally:
            await engine.dispose()

    asyncio.run(dopo())
    assert conta(amb, az, "vehicle_position_current") == [0]
    assert amb.righe(az, "SELECT 1 FROM notification WHERE category = 'mezzo'") == []
    for tabella in ("security_audit_event", "operational_history_event", "tec_outbox"):
        [(n,)] = amb.righe(
            az,
            f"SELECT count(*) FROM {tabella} x WHERE to_jsonb(x)::text LIKE %s",  # noqa: S608
            f"%{casa['x']}%",
        )
        assert n == 0


def test_la_sorgente_non_parte_in_un_ambiente_protetto(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HCM_MEZZI_SIMULATI", "1")
    assert simulatore_mezzi.attivo()
    for ambiente in ("staging", "produzione", "production", "prod", ""):
        monkeypatch.setenv("HCM_ENVIRONMENT", ambiente)
        assert not simulatore_mezzi.attivo()
    monkeypatch.delenv("HCM_ENVIRONMENT")
    assert not simulatore_mezzi.attivo()


def test_ca_ops_010_segnale_perso_e_ritrovato(amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch) -> None:
    m, visite = tre(amb, az, veicoli=2, operatori=2)
    monkeypatch.setenv("HCM_MEZZI_SIMULATI", "1")
    minuto(amb, m, "09:10")
    monkeypatch.delenv("HCM_MEZZI_SIMULATI")
    quando(amb, m, "09:20")
    minuto(amb, m, "09:20")
    [x] = mezzi(amb, m)
    assert not x["signal"]["stale"] and centro(amb, m, category="mezzo")["items"] == []
    quando(amb, m, "09:21")
    minuto(amb, m, "09:21")
    minuto(amb, m, "09:22")
    [y] = mezzi(amb, m)
    # vecchio, ma sempre l'ultimo punto vero: nessuna posizione inventata
    assert y["signal"] == {**x["signal"], "stale": True}
    [n] = centro(amb, m, category="mezzo")["items"]
    assert (n["code"], n["severity"], n["vehicle_id"], n["occurrences"], n["can_resolve"]) == (
        "mezzo_senza_segnale", "importante", visite[0].veicolo, 1, False,
    )  # fmt: skip
    assert n["vehicle_return"] is None and n["visits"] == []
    monkeypatch.setenv("HCM_MEZZI_SIMULATI", "1")
    quando(amb, m, "09:25")
    minuto(amb, m, "09:25")
    assert centro(amb, m, category="mezzo")["items"] == [] and not mezzi(amb, m)[0]["signal"]["stale"]


def test_il_segnale_perso_si_chiude_anche_col_rientro(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m, visite = tre(amb, az, veicoli=2, operatori=2)
    monkeypatch.setenv("HCM_MEZZI_SIMULATI", "1")
    minuto(amb, m, "09:10")
    monkeypatch.delenv("HCM_MEZZI_SIMULATI")
    minuto(amb, m, "09:25")
    assert [n["code"] for n in centro(amb, m, category="mezzo")["items"]] == ["mezzo_senza_segnale"]
    rientrato(amb, m, visite[0].veicolo, "09:26")
    minuto(amb, m, "09:27")
    assert centro(amb, m, category="mezzo")["items"] == []


def test_un_dato_vecchio_futuro_o_di_altri_non_entra(amb: Amb, az: Azienda) -> None:
    _m, visite = tre(amb, az, veicoli=2, operatori=2)
    altra = azienda_nuova(amb.owner)
    ora = istante(alle("09:30")).astimezone(UTC)
    mezzo = uuid.UUID(visite[0].veicolo)

    async def manda(t: uuid.UUID, minuti: int, x: float) -> bool:
        engine = motore(amb.banco.app)
        try:
            async with contesto.transazione_async(engine, t) as conn:
                quando_ = ora + timedelta(minutes=minuti)
                return await mezzi_in_giro.ricevi(conn, t, mezzo, Punto(x, 41.0), quando_, ora, 10)
        finally:
            await engine.dispose()

    fatti = [asyncio.run(manda(*c)) for c in ((az.id, -2, 12.1), (az.id, -3, 12.2), (az.id, 6, 12.3), (az.id, -1500, 12.4), (altra.id, 0, 12.5))]  # fmt: skip
    assert fatti == [True, False, False, False, False]
    assert amb.righe(az, "SELECT coordinates[0] FROM vehicle_position_current") == [(12.1,)]


def test_chi_vede_la_mappa(amb: Amb, az: Azienda) -> None:
    m, visite = tre(amb, az, veicoli=2, operatori=2)
    p = persona(amb, m, visite[0].ops[0])
    assert mappa(amb, m, p.h).status_code in (403, 404)
    quando(amb, m, "09:10")
    chi, h = amb.utente(az, A, [m.sede])
    amb.sede(h, m.sede)
    [x] = ok(mappa(amb, m, h))["vehicles"]
    assert x["route"]["team"] and all(t["patient_name"] and t["coordinates"] for t in x["route"]["stops"])
    assert conta(amb, az, "vehicle_position_current") == [0]
    # ogni permesso toglie la sua parte: anagrafica, calendario, mappa
    amb.nega(az, chi, m.d, "operativo.paziente.anagrafica", m.sede)
    [x] = ok(mappa(amb, m, h))["vehicles"]
    assert x["route"]["team"] and x["route"]["stops"]
    assert all(t["patient_name"] is None and t["coordinates"] is None for t in x["route"]["stops"])
    amb.nega(az, chi, m.d, "operativo.calendario.consultare", m.sede)
    [x] = ok(mappa(amb, m, h))["vehicles"]
    assert (x["route"]["team"], x["route"]["stops"]) == ([], [])
    amb.nega(az, chi, m.d, "operativo.mappa_mezzi.consultare", m.sede)
    assert mappa(amb, m, h).status_code == 403


def tolleranza(amb: Amb, m: SimpleNamespace, minuti: int, revisione: int = 0) -> None:
    ok(
        amb.client.put(
            amb.s(m.az, m.sede, "parameters", "delay_tolerance_minutes"),
            headers={**m.h, "If-Match": f'"{revisione}"'},
            json={"value": minuti, "confirm_outside_recommended": True},
        )
    )


def rientrato(amb: Amb, m: SimpleNamespace, mezzo: str, ora: str) -> None:
    """Il rientro registrato dall'ufficio. L'istante di registrazione e del database, che non sa dell'orologio finto."""
    with come(amb.owner, m.az.id) as c:
        c.execute("ALTER TABLE vehicle_operational_event DISABLE TRIGGER USER")
        c.execute(
            "INSERT INTO vehicle_operational_event (tenant_id, vehicle_id, type, occurred_at, recorded_at, source, recorded_by, preparation_minutes) "
            "VALUES (%s, %s, 'rientro', %s, %s, 'hub', %s, 0)",
            (m.az.id, mezzo, alle(ora), alle(ora), m.d),
        )
        c.execute("ALTER TABLE vehicle_operational_event ENABLE TRIGGER USER")
        c.commit()


def in_ritardo(
    amb: Amb, m: SimpleNamespace, v: SimpleNamespace, fine: str, monkeypatch: Any
) -> SimpleNamespace:
    """La visita delle 9:00 finisce alle `fine`: gli orari previsti del giro si spostano."""
    p = persona(amb, m, v.ops[0])
    for ora, azione in (("09:00", "arrivo"), ("09:01", "inizio"), (fine, "fine")):
        quando(amb, m, ora, p)
        ok(registra(amb, p, v.id, azione))
    ricalcola(amb, m, monkeypatch)
    return p


def test_ca_veh_009_un_ritardo_si_segnala_solo_oltre_la_soglia_e_si_chiude_al_rientro(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = mondo(amb, az)
    v = fissa(amb, m, "09:00")
    tolleranza(amb, m, 30)
    in_ritardo(amb, m, v, "09:50", monkeypatch)  # venti minuti in piu: assorbiti
    assert minuto(amb, m, "09:50") == [] and centro(amb, m, category="mezzo")["items"] == []
    [x] = mezzi(amb, m)
    giro = x["route"]
    assert istante(giro["expected_return"]) - istante(giro["planned_return"]) == timedelta(minutes=20)
    assert (giro["late"], giro["conflict"]) == (False, False)
    tolleranza(amb, m, 15, 1)
    assert minuto(amb, m, "09:51") == []  # nessuna uscita dopo: niente alternative da cercare
    minuto(amb, m, "09:52")
    [n] = centro(amb, m, category="mezzo")["items"]
    assert (n["code"], n["severity"], n["vehicle_id"], n["occurrences"]) == (
        "rientro_in_ritardo", "importante", v.veicolo, 1,
    )  # fmt: skip
    assert n["vehicle_return"] == {
        "planned_return": giro["planned_return"], "expected_return": giro["expected_return"], "next_departure": None,
        "overdue": False,
    }  # fmt: skip
    assert mezzi(amb, m)[0]["route"]["late"]
    # l'ufficio registra il rientro
    rientrato(amb, m, v.veicolo, "09:55")
    minuto(amb, m, "09:56")
    quando(amb, m, "09:56")
    assert mezzi(amb, m) == [] and centro(amb, m, category="mezzo")["items"] == []


def test_visite_chiuse_e_ora_passata_il_mezzo_e_rientrato(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    """DEC-75: il rientro ordinario segue l'agenda, senza registrarlo a parte."""
    m = mondo(amb, az)
    v = fissa(amb, m, "09:00")
    in_ritardo(amb, m, v, "09:50", monkeypatch)
    minuto(amb, m, "09:50")
    assert mezzi(amb, m)[0]["route"]["late"] and centro(amb, m, category="mezzo")["items"]
    quando(amb, m, "12:00")
    minuto(amb, m, "12:00")
    assert mezzi(amb, m) == [] and centro(amb, m, category="mezzo")["items"] == []


def test_una_visita_mai_chiusa_fa_ritardo_col_passare_del_tempo(amb: Amb, az: Azienda) -> None:
    """DEC-166: nessuno registra niente, ma il mezzo non puo tornare prima di adesso."""
    m = mondo(amb, az)
    v = fissa(amb, m, "09:00")
    prima = impronta(amb, az)
    torna = istante(leggi(amb, m, v)["route_block"]["planned_return"])

    def ora(minuti: int) -> str:
        return hhmm(torna + timedelta(minutes=minuti))

    quando(amb, m, ora(15))
    assert minuto(amb, m, ora(15)) == []
    assert centro(amb, m, category="mezzo")["items"] == [] and not mezzi(amb, m)[0]["route"]["late"]
    quando(amb, m, ora(16))
    minuto(amb, m, ora(16))
    [x] = mezzi(amb, m)
    assert x["route"]["late"] and istante(x["route"]["expected_return"]) == torna + timedelta(minutes=16)
    [n] = centro(amb, m, category="mezzo")["items"]
    assert (n["code"], n["severity"]) == ("rientro_in_ritardo", "importante") and n["vehicle_return"][
        "overdue"
    ]
    minuto(amb, m, ora(30))
    [n] = centro(amb, m, category="mezzo")["items"]
    assert n["occurrences"] == 1  # lo stesso ritardo, non uno al minuto
    assert impronta(amb, az) == prima


def test_un_giorno_dopo_il_punto_sparisce_ma_l_avviso_resta(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    """REQ-OPS-010: l'avviso lo chiude un dato nuovo, non il tempo che passa."""
    m, visite = tre(amb, az, veicoli=2, operatori=2)

    async def ieri() -> None:
        engine = motore(amb.banco.app)
        try:
            async with contesto.transazione_async(engine, az.id) as conn:
                q = istante(alle("09:12")).astimezone(UTC) - timedelta(days=1)
                assert await mezzi_in_giro.ricevi(
                    conn, az.id, uuid.UUID(visite[0].veicolo), Punto(12.1, 41.0), q, q, 10
                )
        finally:
            await engine.dispose()

    asyncio.run(ieri())
    minuto(amb, m, "09:10")
    assert [n["code"] for n in centro(amb, m, category="mezzo")["items"]] == ["mezzo_senza_segnale"]
    quando(amb, m, "09:13")
    minuto(amb, m, "09:13")
    assert amb.righe(az, "SELECT coordinates FROM vehicle_position_current") == [(None,)]
    assert mezzi(amb, m)[0]["signal"] is None and len(centro(amb, m, category="mezzo")["items"]) == 1
    monkeypatch.setenv("HCM_MEZZI_SIMULATI", "1")
    minuto(amb, m, "09:14")
    assert centro(amb, m, category="mezzo")["items"] == []


def test_senza_accesso_al_paziente_niente_nome_e_niente_punto(amb: Amb, az: Azienda) -> None:
    m, _visite = tre(amb, az, veicoli=2, operatori=2)
    quando(amb, m, "09:10")
    assert all(t["patient_name"] and t["coordinates"] for t in mezzi(amb, m)[0]["route"]["stops"])
    with come(amb.owner, az.id) as c:
        c.execute("ALTER TABLE patient_site_access DISABLE TRIGGER USER")
        c.execute("UPDATE patient_site_access SET revoked_at = now(), revoked_by = granted_by")
        c.execute("ALTER TABLE patient_site_access ENABLE TRIGGER USER")
        c.commit()
    tappe = mezzi(amb, m)[0]["route"]["stops"]
    assert tappe and all(t["patient_name"] is None and t["coordinates"] is None for t in tappe)


def test_le_tappe_sono_nell_ordine_del_giro_non_dell_ora_concordata(amb: Amb, az: Azienda) -> None:
    """Un'urgenza puo stare davanti a una visita concordata prima."""
    m, visite = tre(amb, az, veicoli=2, operatori=2)
    with come(amb.owner, az.id) as c:
        c.execute("ALTER TABLE visit_agreement_revision DISABLE TRIGGER USER")
        c.execute(
            "UPDATE visit_agreement_revision SET agreed_start = %s WHERE visit_id = %s",
            (alle("08:55"), visite[1].id),
        )
        c.execute("ALTER TABLE visit_agreement_revision ENABLE TRIGGER USER")
        c.commit()
    quando(amb, m, "09:10")
    assert [t["visit_id"] for t in mezzi(amb, m)[0]["route"]["stops"]] == [v.id for v in visite]


def test_una_sede_che_fallisce_non_ferma_le_altre(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    due = sorted((mondo(amb, az), mondo(amb, az, sede=az.s2)), key=lambda m: str(m.sede))
    for m in due:
        fissa(amb, m, "09:00")
    vera = mezzi_in_giro.controlla

    async def rotta(conn: Any, t: uuid.UUID, s: uuid.UUID, ora: datetime) -> list[uuid.UUID]:
        if s == due[0].sede:
            raise RuntimeError("SEGRETISSIMO")
        return await vera(conn, t, s, ora)

    monkeypatch.setattr(mezzi_in_giro, "controlla", rotta)
    registrati: list[tuple[str, dict[str, Any]]] = []
    log = SimpleNamespace(error=lambda evento, **x: registrati.append((evento, x)))
    monkeypatch.setattr(osservabilita, "log", lambda: log)
    minuto(amb, due[0], "11:30")
    [(evento, campi)] = registrati
    assert evento == "mezzi.controllo_fallito" and campi["sede"] == str(due[0].sede) and campi["punto"]
    assert "SEGRETISSIMO" not in str(campi)
    assert amb.righe(az, "SELECT site_id FROM notification WHERE code = 'rientro_in_ritardo'") == [
        (due[1].sede,)
    ]


def test_il_simulatore_rotto_non_ferma_il_controllo_dei_rientri(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = mondo(amb, az)
    fissa(amb, m, "09:00")
    monkeypatch.setenv("HCM_MEZZI_SIMULATI", "1")

    async def rotto(*_: Any) -> int:
        raise RuntimeError("prova")

    monkeypatch.setattr(simulatore_mezzi, "emetti", rotto)
    minuto(amb, m, "11:30")
    assert [n["code"] for n in centro(amb, m, category="mezzo")["items"]] == ["rientro_in_ritardo"]


def test_mai_chiusa_conta_fino_a_dodici_ore_oltre_il_previsto(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    v = fissa(amb, m, "09:00")
    torna = istante(leggi(amb, m, v)["route_block"]["planned_return"])

    async def a(quando_: datetime) -> tuple[int, int]:
        engine = motore(amb.banco.app)
        try:
            await simulatore_mezzi.programma(engine, az.id, quando_.astimezone(UTC))
            async with contesto.transazione_async(engine, az.id) as conn:
                fuori = len(await mezzi_in_giro.fuori(conn, az.id, m.sede, quando_.astimezone(UTC)))
        finally:
            await engine.dispose()
        aperti = amb.righe(az, "SELECT 1 FROM notification WHERE category = 'mezzo' AND state = 'aperto'")
        return fuori, len(aperti)

    assert asyncio.run(a(torna + timedelta(hours=11, minutes=59))) == (1, 1)
    assert asyncio.run(a(torna + timedelta(hours=12, minutes=1))) == (0, 0)


def hhmm(istante_: datetime) -> str:
    """L'ora della sede, come la vuole `alle`."""
    return istante_.astimezone(istante(alle("09:00")).tzinfo).strftime("%H:%M")


def due_uscite(amb: Amb, az: Azienda) -> tuple[SimpleNamespace, SimpleNamespace, Any, SimpleNamespace]:
    m = mondo(amb, az, veicoli=2, operatori=2)
    v = fissa(amb, m, "09:00")
    ferma = v.veicolo
    primo = leggi(amb, m, v)["route_block"]
    # lo stesso mezzo riparte poco dopo il rientro, con un altro giro
    dopo = None
    for ora in ("11:30", "12:00", "12:30"):
        w = fissa(amb, m, ora)
        blocco = leggi(amb, m, w)["route_block"]
        if w.veicolo == ferma and blocco["planned_departure"] != primo["planned_departure"]:
            dopo = SimpleNamespace(v=w, blocco=blocco)
            break
    assert dopo is not None
    return m, v, primo, dopo


def test_ca_veh_009_sotto_la_soglia_ma_tocca_l_uscita_dopo(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m, v, primo, dopo = due_uscite(amb, az)
    margine = istante(dopo.blocco["planned_departure"]) - istante(primo["planned_return"])
    tolleranza(amb, m, 60)
    fine = istante(alle("09:30")) + margine + timedelta(minutes=10)
    in_ritardo(amb, m, v, fine.strftime("%H:%M"), monkeypatch)
    prima = impronta(amb, az)
    ora = fine.strftime("%H:%M")
    # dal programmatore vero: l'avviso nasce e il job per le alternative si pubblica, una volta sola
    pubblicati: list[uuid.UUID] = []
    monkeypatch.setattr(previsioni_job, "pubblica", lambda _t, lavoro: pubblicati.append(lavoro))
    adesso = istante(alle(ora)).astimezone(UTC)
    for _ in range(2):
        riesame_job.programma_azienda(dsn(amb), az.id, adesso)
    assert [(x,) for x in pubblicati] == amb.righe(az, IN_CODA)
    assert len(pubblicati) == 1
    [n] = centro(amb, m, category="mezzo")["items"]
    assert (n["code"], n["severity"]) == ("rientro_in_ritardo", "urgente")
    assert n["vehicle_return"]["next_departure"] == dopo.blocco["planned_departure"]
    [x] = mezzi(amb, m)
    assert x["route"]["conflict"] and x["route"]["late"]
    [(stato, esito)] = ricalcola(amb, m, monkeypatch)
    assert (stato, esito["da_sistemare"]) == ("completato", 1) and esito["scenari"] >= 1
    assert leggi(amb, m, dopo.v)["feasibility_state"] == "non_fattibile"
    assert impronta(amb, az) == prima  # decide l'ufficio
    # il mezzo deve gia essere ripartito ma e ancora sul primo giro: la mappa non nasconde il ritardo
    parte = istante(dopo.blocco["planned_departure"])
    ora = hhmm(parte + timedelta(minutes=5))
    quando(amb, m, ora)
    minuto(amb, m, ora)
    [x] = mezzi(amb, m)
    assert (
        istante(x["route"]["planned_departure"]) == istante(primo["planned_departure"])
        and x["route"]["conflict"]
    )
    # torna tardi: il rientro chiude il primo giro, non quello dopo
    ora = hhmm(parte + timedelta(minutes=9))
    rientrato(amb, m, v.veicolo, ora)
    quando(amb, m, ora)
    minuto(amb, m, ora)
    [x] = mezzi(amb, m)
    assert istante(x["route"]["planned_departure"]) == parte and not x["route"]["late"]
    assert centro(amb, m, category="mezzo")["items"] == []
