"""Definizioni dei parametri (W-CFG-002; REQ-CFG-002): senza database, sempre eseguite (mai SKIPPED).

I valori iniziali e i limiti sono PROVVISORI (TBD-18, scelta D8 b del titolare): la prova li fissa cosi come
sono nel piano, cosi un cambio non registrato fa fallire il test e va dichiarato. Dati sintetici.
"""

from __future__ import annotations

import uuid
from datetime import datetime

import pytest

from hcm_backend import parametri
from hcm_backend.parametri import CH_MARGINE_MAX, CH_MARGINE_MIN, DEFINIZIONI, Riga

# chiave -> (tipo, unita, iniziale, minimo, massimo): esattamente il piano D8 b)
ATTESO = {
    "travel_buffer_enabled": ("boolean", None, True, None, None),
    "travel_buffer_percent": ("integer", "percent", 10, 0, 50),
    "travel_buffer_min_minutes": ("integer", "minutes", 5, 0, 30),
    "travel_buffer_max_minutes": ("integer", "minutes", 20, 0, 60),
    "intermediate_return_threshold_minutes": ("integer", "minutes", 60, 15, 240),
    "delay_tolerance_minutes": ("integer", "minutes", 15, 5, 60),
    "gps_stale_minutes": ("integer", "minutes", 10, 2, 60),
    "plan_check_d1_time": ("time", "time_of_day", "16:00", "12:00", "20:00"),
    "plan_check_prestart_time": ("time", "time_of_day", "07:00", "05:00", "10:00"),
    "vehicle_preparation_minutes": ("integer", "minutes", 0, 0, 60),
    "pending_review_minutes": ("integer", "minutes", 30, 5, 240),
    "urgent_max_delay_minutes": ("integer", "minutes", 30, 5, 60),  # W-URG-001, DEC-129
}


def test_valori_iniziali_e_limiti_sono_quelli_provvisori_del_piano() -> None:
    assert {k: (d.tipo, d.unita, d.iniziale, d.minimo, d.massimo) for k, d in DEFINIZIONI.items()} == ATTESO
    assert all(d.versione == 1 for d in DEFINIZIONI.values())


def test_nessun_parametro_per_operatore_o_vincolo_duro_e_un_solo_massimo_urgente_con_un_tetto() -> None:
    assert not [k for k in DEFINIZIONI if "operator" in k or "hard" in k]
    # il massimo urgente mancava fino a W-URG-001 (DEC-129): ce n'e uno solo e nessuna azienda supera il tetto
    assert [k for k in DEFINIZIONI if "urgent" in k] == ["urgent_max_delay_minutes"]
    with pytest.raises(ValueError, match="fuori_limiti"):
        DEFINIZIONI["urgent_max_delay_minutes"].valida(61)


def test_ogni_valore_iniziale_rispetta_la_propria_definizione_e_i_limiti_sono_ammessi() -> None:
    for d in DEFINIZIONI.values():
        assert d.valida(d.iniziale) == d.iniziale
        if d.tipo == "integer":
            assert d.valida(d.minimo) == d.minimo and d.valida(d.massimo) == d.massimo
            for fuori in (int(str(d.minimo)) - 1, int(str(d.massimo)) + 1):
                with pytest.raises(ValueError, match="fuori_limiti"):
                    d.valida(fuori)
        if d.tipo == "time":
            assert d.valida(d.minimo) == d.minimo and d.valida(d.massimo) == d.massimo


@pytest.mark.parametrize(
    ("chiave", "valore", "codice"),
    [
        ("travel_buffer_percent", "10", "tipo_errato"),
        ("travel_buffer_percent", True, "tipo_errato"),  # un booleano non e un intero
        ("travel_buffer_percent", 10.5, "tipo_errato"),
        ("travel_buffer_percent", None, "tipo_errato"),
        ("travel_buffer_percent", 51, "fuori_limiti"),
        ("travel_buffer_percent", -1, "fuori_limiti"),
        ("travel_buffer_enabled", 1, "tipo_errato"),
        ("travel_buffer_enabled", "true", "tipo_errato"),
        ("plan_check_d1_time", 16, "tipo_errato"),
        ("plan_check_d1_time", "16:60", "formato_orario_non_valido"),
        ("plan_check_d1_time", "7:00", "formato_orario_non_valido"),
        ("plan_check_d1_time", "16:00:00", "formato_orario_non_valido"),
        ("plan_check_d1_time", "11:59", "fuori_limiti"),
        ("plan_check_d1_time", "20:01", "fuori_limiti"),
        ("plan_check_prestart_time", "10:01", "fuori_limiti"),
    ],
)
def test_valori_non_validi_hanno_un_codice_fisso_senza_il_valore(
    chiave: str, valore: object, codice: str
) -> None:
    with pytest.raises(ValueError) as exc:
        DEFINIZIONI[chiave].valida(valore)
    assert str(exc.value) == codice  # solo il codice fisso: il valore non si riflette


def test_valori_validi_ai_bordi() -> None:
    assert DEFINIZIONI["plan_check_d1_time"].valida("12:00") == "12:00"
    assert DEFINIZIONI["plan_check_d1_time"].valida("20:00") == "20:00"
    assert DEFINIZIONI["travel_buffer_enabled"].valida(False) is False
    assert DEFINIZIONI["travel_buffer_max_minutes"].valida(0) == 0


def _riga(chiave: str, sede: uuid.UUID | None, valore: parametri.Valore | None, reset: bool = False) -> Riga:
    z = uuid.UUID(int=0)
    return Riga(uuid.uuid4(), chiave, sede, 1, valore, reset, datetime.min, z)


def test_margine_il_massimo_efficace_non_scende_sotto_il_minimo_efficace() -> None:
    s1, s2 = uuid.uuid4(), uuid.uuid4()
    parametri.verifica_margine({})  # valori iniziali: 5 <= 20
    ok: parametri.Correnti = {(CH_MARGINE_MIN, None): _riga(CH_MARGINE_MIN, None, 20)}
    parametri.verifica_margine(ok)  # uguali: ammesso
    assert parametri.valore_efficace(ok, DEFINIZIONI[CH_MARGINE_MIN], s1) == (20, "company")
    # azienda min 25 > azienda max iniziale 20
    with pytest.raises(ValueError, match="margine_viaggio_incoerente"):
        parametri.verifica_margine({(CH_MARGINE_MIN, None): _riga(CH_MARGINE_MIN, None, 25)})
    # override di sede: max 3 < min aziendale 5
    with pytest.raises(ValueError, match="margine_viaggio_incoerente"):
        parametri.verifica_margine({(CH_MARGINE_MAX, s1): _riga(CH_MARGINE_MAX, s1, 3)})
    # un override di s1 non rende incoerente s2
    parametri.verifica_margine({(CH_MARGINE_MIN, s1): _riga(CH_MARGINE_MIN, s1, 1)})
    # un reset toglie l'override: vale il valore aziendale
    reset: parametri.Correnti = {(CH_MARGINE_MAX, s2): _riga(CH_MARGINE_MAX, s2, None, reset=True)}
    parametri.verifica_margine(reset)
    assert parametri.valore_efficace(reset, DEFINIZIONI[CH_MARGINE_MAX], s2) == (20, "initial")


def test_margine_scrittura_di_sede_controlla_solo_quella_sede_e_l_azienda() -> None:
    """Revisione DEC-26: una scrittura di sede non rifiuta per un override incoerente di un'altra sede."""
    s1, s2 = uuid.uuid4(), uuid.uuid4()
    stato: parametri.Correnti = {
        (CH_MARGINE_MAX, s2): _riga(CH_MARGINE_MAX, s2, 3),  # s2 gia incoerente (max 3 < min 5)
        (CH_MARGINE_MIN, s1): _riga(CH_MARGINE_MIN, s1, 1),
    }
    parametri.verifica_margine(stato, s1)  # s1 e l'azienda reggono: ammesso
    with pytest.raises(ValueError, match="margine_viaggio_incoerente"):
        parametri.verifica_margine(stato)  # scrittura aziendale: controlla tutte le sedi con override
    with pytest.raises(ValueError, match="margine_viaggio_incoerente"):
        parametri.verifica_margine(stato, s2)  # la sede scritta e incoerente


# W-CFG-004: intervalli CONSIGLIATI (provvisori, TBD-18, come DEC-63): chiave -> (minimo, massimo)
CONSIGLIATI = {
    "travel_buffer_percent": (5, 20),
    "travel_buffer_min_minutes": (0, 10),
    "travel_buffer_max_minutes": (10, 30),
    "intermediate_return_threshold_minutes": (30, 120),
    "delay_tolerance_minutes": (10, 30),
    "gps_stale_minutes": (5, 15),
    "plan_check_d1_time": ("14:00", "18:00"),
    "plan_check_prestart_time": ("06:00", "08:00"),
    "vehicle_preparation_minutes": (0, 15),
    "pending_review_minutes": (15, 60),
    "urgent_max_delay_minutes": (15, 45),
}


def test_intervalli_consigliati_sono_quelli_provvisori_del_piano_e_il_booleano_non_ne_ha() -> None:
    assert {
        k: (d.consigliato_minimo, d.consigliato_massimo)
        for k, d in DEFINIZIONI.items()
        if d.tipo != "boolean"
    } == CONSIGLIATI
    assert DEFINIZIONI["travel_buffer_enabled"].consigliato_minimo is None
    assert DEFINIZIONI["travel_buffer_enabled"].consigliato_massimo is None
    assert not DEFINIZIONI["travel_buffer_enabled"].fuori_consigliato(False)


def test_invarianti_consigliato_dentro_l_ammesso_e_iniziale_dentro_il_consigliato() -> None:
    for d in DEFINIZIONI.values():
        if d.tipo == "boolean":
            continue
        # gli estremi del consigliato sono valori ammessi (altrimenti `valida` solleva)
        assert d.valida(d.consigliato_minimo) == d.consigliato_minimo
        assert d.valida(d.consigliato_massimo) == d.consigliato_massimo
        assert not d.fuori_consigliato(d.iniziale)
        assert not d.fuori_consigliato(d.consigliato_minimo)
        assert not d.fuori_consigliato(d.consigliato_massimo)


def test_fuori_consigliato_ai_bordi_per_interi_e_orari() -> None:
    pct, d1 = DEFINIZIONI["travel_buffer_percent"], DEFINIZIONI["plan_check_d1_time"]
    assert [pct.fuori_consigliato(v) for v in (4, 5, 20, 21)] == [True, False, False, True]
    assert [d1.fuori_consigliato(v) for v in ("13:59", "14:00", "18:00", "18:01")] == [
        True,
        False,
        False,
        True,
    ]


def test_una_definizione_con_consigliato_incoerente_non_si_importa() -> None:
    d = parametri.Definizione
    with pytest.raises(RuntimeError, match="fuori dal consigliato"):
        d("x", "integer", "minutes", 5, 0, 50, 10, 20)  # iniziale sotto il consigliato
    with pytest.raises(ValueError, match="fuori_limiti"):
        d("x", "integer", "minutes", 5, 0, 50, 5, 60)  # consigliato oltre l'ammesso
    with pytest.raises(RuntimeError, match="invertito"):
        d("x", "integer", "minutes", 15, 0, 50, 20, 10)
    with pytest.raises(RuntimeError, match="mancante"):
        d("x", "integer", "minutes", 5, 0, 50)
    with pytest.raises(RuntimeError, match="non ammesso"):
        d("x", "boolean", None, True, None, None, 1, 2)
