"""Dopo un ripristino nessun accesso tolto si riapre e nessun dato cancellato ricompare (W-SEC-013, W-ARC-019; CA-SEC-013-01; ST-13, FT-11,
ARCH-VAL-021; DEC-222; DoR M11 §7). Le revoche passano dall'API vera, il ritorno indietro e una copia intera del database. Dati SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate)
from __future__ import annotations

import io
import json
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate, ripristino, totp
from tests import conservazione_ambiente as cons
from tests import privacy_ambiente as pa
from tests.account_ambiente import T0, Azienda, azienda_nuova
from tests.auth_ambiente import CHIAVE_TOTP, PWD
from tests.operatori_ambiente import inserisci_operatore, svuota_operatori_di_prova
from tests.pazienti_ambiente import inserisci_paziente, svuota_pazienti_di_prova
from tests.ripristino_ambiente import Fotografia, incidente, proprietario, svuota_ripristini_di_prova
from tests.test_autenticazione_servizio import attiva_totp
from tests.test_dispositivi_altrui import telefono
from tests.test_sessioni_altrui import (
    D,
    O,
    az,  # noqa: F401
    nuovo,
)
from tests.test_sessioni_altrui import amb as amb_sessioni  # noqa: F401
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db


@pytest.fixture
def amb(amb_sessioni: Any) -> Iterator[Any]:
    yield amb_sessioni
    owner = amb_sessioni.banco.owner
    svuota_ripristini_di_prova(owner)
    svuota_pazienti_di_prova(owner)
    cons.svuota_conservazione_di_prova(owner)
    svuota_operatori_di_prova(owner)
    pa.svuota_privacy_di_prova(owner)


@pytest.fixture
def foto(amb: Any) -> Iterator[Any]:
    fatte: list[Fotografia] = []

    def scatta() -> Fotografia:
        fatte.append(Fotografia(amb.banco.owner))
        return fatte[-1]

    yield scatta
    for f in fatte:
        f.butta()


def manda(amb: Any, az: Azienda, h: dict[str, str], conto: uuid.UUID, azione: str, **corpo: Any) -> None:
    [(versione,)] = amb.righe(az, "SELECT version FROM account WHERE id = %s", conto)
    r = amb.client.post(
        f"/api/v1/tenants/{az.id}/accounts/{conto}/{azione}",
        headers=h | {"If-Match": f'"{versione}"'},
        json=corpo,
    )
    assert r.status_code in (200, 201, 204), (azione, r.text)


def entra(amb: Any, az: Azienda, nome: str, pw: str = PWD) -> int:
    corpo = {"company_code": az.id.hex, "username": nome, "password": pw}
    return int(amb.client.post("/api/v1/auth/login", json=corpo).status_code)


def stato(amb: Any, az: Azienda, conto: uuid.UUID) -> str:
    return str(amb.righe(az, "SELECT status FROM account WHERE id = %s", conto)[0][0])


def test_st_13_cio_che_e_stato_tolto_dopo_il_punto_resta_tolto(
    amb: Any, az: Azienda, foto: Any, capsys: Any
) -> None:
    d_id, d_nome = nuovo(amb, az, D)
    h = amb.bearer(amb.login(az, d_nome))
    chi = {
        k: nuovo(amb, az, O)
        for k in ("normale", "sospeso", "chiuso", "reimpostato", "rubato", "cancellato", "sessioni")
    }
    tel = {k: telefono(amb, az, nome) for k, (_, nome) in chi.items()}
    altra = azienda_nuova(amb.banco.owner)
    _, altra_nome = nuovo(amb, altra, D)

    def conto(k: str) -> uuid.UUID:
        return chi[k][0]

    punto = amb.banco.orologio()
    f = foto()
    amb.banco.avanza(minutes=5)
    manda(amb, az, h, conto("sospeso"), "suspend", reason_code="prova")
    manda(amb, az, h, conto("chiuso"), "deactivate", reason_code="prova")
    manda(amb, az, h, conto("cancellato"), "anonymize", reason_code="richiesta_interessato")
    base = f"/api/v1/tenants/{az.id}/accounts"
    r = amb.client.post(
        f"{base}/{conto('sessioni')}/sessions/revoke-all", headers=h, json={"reason_code": "prova"}
    )
    assert r.status_code == 200, r.text
    r = amb.client.post(
        f"{base}/{conto('rubato')}/devices/{tel['rubato']['did']}/wipe",
        headers=h,
        json={"reason_code": "dispositivo_perso", "unsynced_risk_acknowledged": True},
    )
    assert r.status_code in (200, 202), r.text
    manda(amb, az, h, conto("reimpostato"), "reset-password")
    tardi, tardi_nome = nuovo(amb, az, O)
    cons.blocco(amb.banco.owner, az.id, "storico_operativo", uuid.uuid4(), d_id)
    with psycopg.connect(amb.banco.owner) as c:
        c.execute("UPDATE tenant SET status = 'disattivato' WHERE id = %s", (altra.id,))
    amb.banco.avanza(minutes=3)  # i ticket di prima durano 15 minuti: da soli non scadono

    # Controllo della prova: senza riconciliazione il ritorno indietro riapre tutto.
    with proprietario(amb.banco.owner) as e:
        elenco = ripristino.esporta(e)
    f.torna()
    assert [entra(amb, az, chi[k][1]) for k in ("sospeso", "chiuso", "reimpostato", "cancellato")] == [
        200
    ] * 4
    assert entra(amb, altra, altra_nome) == 200
    assert amb.client.get("/api/v1/me/sessions", headers=tel["sessioni"]["h"]).status_code == 200

    f.torna()
    adesso = amb.banco.orologio()
    elenco["letto"] = adesso.isoformat()
    elenco["impronta"] = ripristino._impronta(elenco)
    testo = json.dumps(elenco)
    for nome in (d_nome, *(n for _, n in chi.values()), "Nome sintetico", PWD):
        assert nome not in testo  # fuori dal backup va solo cio che serve, senza dati personali
    with proprietario(amb.banco.owner) as e:
        esito = ripristino.riconcilia(e, punto, ripristino.leggi_elenco(testo), adesso=adesso)
        di = {a.azienda: a for a in esito.aziende}
        x = di[str(az.id)]
        assert sorted(x.tolti) == sorted(str(conto(k)) for k in ("sospeso", "chiuso"))
        assert x.da_rivedere == [str(conto("reimpostato"))]
        assert x.privacy == 1 and x.dispositivi == 1 and x.account_persi == [str(tardi)]
        assert len(x.blocchi_da_rifare) == 1 and not x.wipe_da_rifare
        assert ripristino.verifica(e, totp.Cifratore(CHIAVE_TOTP), ripristino.testa()) == []
        # rifarla non cambia niente
        prima = amb.righe(az, "SELECT id, version, auth_revision, status FROM account ORDER BY id")
        seconda = ripristino.riconcilia(e, punto, elenco, adesso=adesso)
        assert all(a.gia_fatta for a in seconda.aziende)
        assert amb.righe(az, "SELECT id, version, auth_revision, status FROM account ORDER BY id") == prima

    assert [stato(amb, az, conto(k)) for k in ("normale", "sospeso", "chiuso", "reimpostato", "cancellato")] == ["attivo", "sospeso", "disattivato", "sospeso", "disattivato"]  # fmt: skip
    for k in ("sospeso", "chiuso", "reimpostato", "cancellato"):
        assert entra(amb, az, chi[k][1]) == 401, k
    assert entra(amb, altra, altra_nome) == 401
    [(nome, privacy)] = amb.righe(
        az, "SELECT username_normalized, privacy_state FROM account WHERE id = %s", conto("cancellato")
    )
    assert privacy == "anonimizzato" and nome.startswith("anon-")
    # nessuna sessione di prima vale ancora, nemmeno quella della Direzione
    for intestazioni in (h, *(t["h"] for t in tel.values())):
        assert amb.client.get("/api/v1/me/sessions", headers=intestazioni).status_code == 401
    motivi = dict(amb.righe(az, "SELECT account_id, revoked_reason FROM session"))
    assert (
        motivi[conto("normale")] == "restore"
        and motivi[conto("sessioni")] == "admin"
        and motivi[conto("sospeso")] == "admin"
    )
    # il telefono rubato torna e riceve ancora l'ordine di cancellarsi
    risposta = telefono(amb, az, chi["rubato"][1], tel["rubato"]["istanza"])["risposta"]
    assert risposta["wipe"] == "richiesto" and risposta["device_revoked"] and risposta["grants"] == []
    # chi non ha perso l'accesso rientra, e sa del ripristino
    risposta = telefono(amb, az, chi["normale"][1], tel["normale"]["istanza"])["risposta"]
    assert len(risposta["grants"]) == 1
    assert datetime.fromisoformat(risposta["restore"]["recovered_to"]) == punto
    assert datetime.fromisoformat(risposta["restore"]["reopened_at"]) == adesso
    oggetti = amb.righe(
        az, "SELECT object_code FROM security_audit_event WHERE action_code = %s", ripristino.A_RIPRISTINO
    )
    assert oggetti == [(f"ripristino:t2:r1:d1:s{x.sessioni_chiuse}",)]
    # dopo trenta giorni i telefoni non devono piu rimandare niente
    amb.banco.avanza(days=30, minutes=1)
    assert telefono(amb, az, chi["normale"][1], tel["normale"]["istanza"])["risposta"]["restore"] is None
    racconto = "\n".join(ripristino.racconta(esito))
    assert str(tardi) in racconto and tardi_nome not in racconto and "blocchi legali da rifare" in racconto


def test_telefono_registrato_e_revocato_dopo_il_punto(amb: Any, az: Azienda, foto: Any) -> None:
    """Il database ripristinato non lo ha mai visto: senza la sua riga tornerebbe come un telefono nuovo."""
    _, d_nome = nuovo(amb, az, D)
    o, o_nome = nuovo(amb, az, O)
    h = amb.bearer(amb.login(az, d_nome))
    punto, f = amb.banco.orologio(), foto()
    amb.banco.avanza(minutes=1)
    t = telefono(amb, az, o_nome)
    r = amb.client.post(
        f"/api/v1/tenants/{az.id}/accounts/{o}/devices/{t['did']}/revoke",
        headers=h,
        json={"reason_code": "dispositivo_perso"},
    )
    assert r.status_code == 200, r.text
    amb.banco.avanza(minutes=1)
    esito = incidente(amb.banco.owner, f, punto, amb.banco.orologio())
    assert esito.aziende[-1].dispositivi == 1
    risposta = telefono(amb, az, o_nome, t["istanza"])["risposta"]
    assert risposta["device_revoked"] and risposta["grants"] == []


def test_una_direzione_attiva_resta_sempre(amb: Any, az: Azienda, foto: Any) -> None:
    d, d_nome = nuovo(amb, az, D)
    punto, f = amb.banco.orologio(), foto()
    amb.righe(
        az, "UPDATE account SET auth_revision = auth_revision + 1 WHERE id = %s RETURNING 1", d
    )  # password cambiata
    amb.banco.avanza(minutes=1)
    with pytest.raises(ripristino.ErroreRipristino, match=str(d)):
        incidente(amb.banco.owner, f, punto, amb.banco.orologio())
    assert stato(amb, az, d) == "attivo"  # tutto o niente
    assert amb.righe(az, "SELECT count(*) FROM restore_event") == [(0,)]
    # verifica non lascia riaprire
    with proprietario(amb.banco.owner) as e:
        assert any(
            "non riconciliata" in p
            for p in ripristino.verifica(e, totp.Cifratore(CHIAVE_TOTP), VERSIONE_TESTA)
        )
        note = ripristino.esporta(e)
        note["letto"] = amb.banco.orologio().isoformat()
        [nota] = [a for a in note["aziende"] if a["id"] == str(az.id)]
        nota["account"][0]["auth_revision"] += 1
        esito = ripristino.riconcilia(e, punto, note, lascia_attivi=[d], adesso=amb.banco.orologio())
    assert esito.aziende[-1].lasciati == [str(d)] and entra(amb, az, d_nome) == 200


def test_senza_elenco_si_chiudono_tutti_tranne_una_direzione_verificata(
    amb: Any, az: Azienda, foto: Any
) -> None:
    d, d_nome = nuovo(amb, az, D)
    o, o_nome = nuovo(amb, az, O)
    h = amb.bearer(amb.login(az, d_nome))
    punto, f = amb.banco.orologio(), foto()
    amb.banco.avanza(minutes=1)
    with pytest.raises(ripristino.ErroreRipristino, match=f"senza elenco.*{d}"):
        incidente(amb.banco.owner, f, punto, amb.banco.orologio(), elenco=False)
    with proprietario(amb.banco.owner) as e:
        esito = ripristino.riconcilia(e, punto, None, lascia_attivi=[d], adesso=amb.banco.orologio())
    assert "ATTENZIONE: senza elenco" in "\n".join(ripristino.racconta(esito))
    assert amb.client.get("/api/v1/me/sessions", headers=h).status_code == 401
    assert entra(amb, az, d_nome) == 200 and entra(amb, az, o_nome) == 401
    manda(amb, az, amb.bearer(amb.login(az, d_nome)), o, "reactivate", reason_code="prova")
    assert entra(amb, az, o_nome) == 200


def test_sedi_cambiate_e_pazienti_tolti_dopo_il_punto(amb: Any, az: Azienda, foto: Any) -> None:
    """Un trasferimento e la fine dell'accesso di una sede a un paziente non cambiano la revisione dell'account: si guardano a parte."""
    owner = amb.banco.owner
    d, _ = nuovo(amb, az, D)
    o, _ = nuovo(amb, az, O)
    fermo, _ = nuovo(amb, az, O)
    for conto in (o, fermo):
        operatore = inserisci_operatore(owner, az.id, az.s1, f"OP-{conto.hex[:8]}")
        amb.righe(az, "UPDATE account SET operator_id = %s WHERE id = %s RETURNING 1", operatore, conto)
    accesso = inserisci_paziente(owner, az.id, az.s1, d, "Bruna", "Sintetica")
    punto, f = amb.banco.orologio(), foto()
    amb.banco.avanza(minutes=1)
    ora = amb.banco.orologio()
    amb.righe(
        az,
        "INSERT INTO operator_site_assignment (tenant_id, operator_id, origin_site_id, destination_site_id, period, approved_by) "
        "SELECT tenant_id, operator_id, %s, %s, tstzrange(%s, %s), %s FROM account WHERE id = %s RETURNING 1",
        az.s1, az.s2, ora, ora + timedelta(days=3), d, o,
    )  # fmt: skip
    tolto = "SELECT revoked_at IS NOT NULL FROM patient_site_access WHERE patient_id = %s"
    amb.righe(az, "UPDATE patient_site_access SET revoked_at = now(), revoked_by = %s WHERE patient_id = %s RETURNING 1", d, accesso)  # fmt: skip
    amb.banco.avanza(minutes=1)
    [esito] = [a for a in incidente(owner, f, punto, amb.banco.orologio()).aziende if a.azienda == str(az.id)]
    assert esito.da_rivedere == [str(o)] and stato(amb, az, o) == "sospeso"
    assert stato(amb, az, fermo) == "attivo"
    assert esito.pazienti_tolti == 1 and amb.righe(az, tolto, accesso) == [(True,)]


def test_il_gestore_della_piattaforma_si_riconcilia_anche_dopo_una_interruzione(
    amb: Any, az: Azienda, foto: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = amb.banco.owner
    nuovo(amb, az, D)
    nomi = {k: f"gp-{k}-{uuid.uuid4().hex[:6]}" for k in ("tolto", "cambiato", "uguale")}
    with psycopg.connect(owner) as c:
        for n in nomi.values():
            c.execute(
                "INSERT INTO platform_identity (username_normalized, display_name) VALUES (%s, 'Sintetico')",
                (n,),
            )
    punto, f = amb.banco.orologio(), foto()
    with psycopg.connect(owner) as c:
        c.execute("UPDATE platform_identity SET status = 'disattivato' WHERE username_normalized = %s", (nomi["tolto"],))  # fmt: skip
        c.execute("UPDATE platform_identity SET auth_revision = 2 WHERE username_normalized = %s", (nomi["cambiato"],))  # fmt: skip
    amb.banco.avanza(minutes=1)
    with proprietario(owner) as e:
        note = ripristino.esporta(e)
        note["letto"] = amb.banco.orologio().isoformat()
    f.torna()
    vero = ripristino._piattaforma

    def cade(*_: Any) -> None:
        raise ConnectionError

    with proprietario(owner) as e:
        monkeypatch.setattr(ripristino, "_piattaforma", cade)
        with pytest.raises(ConnectionError):
            ripristino.riconcilia(e, punto, note, adesso=amb.banco.orologio())
        monkeypatch.setattr(ripristino, "_piattaforma", vero)
        esito = ripristino.riconcilia(e, punto, note, adesso=amb.banco.orologio())
    assert all(a.gia_fatta for a in esito.aziende) and len(esito.gestori_tolti) == 2
    with psycopg.connect(owner) as c:
        stati = dict(c.execute("SELECT username_normalized, status FROM platform_identity").fetchall())
        c.execute("DELETE FROM platform_identity WHERE username_normalized = ANY(%s)", (list(nomi.values()),))
    assert [stati[nomi[k]] for k in ("tolto", "cambiato", "uguale")] == ["disattivato", "disattivato", "attivo"]  # fmt: skip


def test_elenco_rovinato_o_punto_sbagliato_si_rifiutano(amb: Any, az: Azienda) -> None:
    nuovo(amb, az, D)
    with proprietario(amb.banco.owner) as e:
        buono = json.dumps(ripristino.esporta(e))
        assert ripristino.leggi_elenco(buono)["versione"] == 1
        for rovinato in (buono[:-20], buono.replace('"attivo"', '"sospeso"', 1), "{}", "[]"):
            with pytest.raises(ripristino.ErroreRipristino):
                ripristino.leggi_elenco(rovinato)
        adesso = datetime.now(UTC)
        for punto in (adesso + timedelta(hours=1), adesso.replace(tzinfo=None)):
            with pytest.raises(ripristino.ErroreRipristino):
                ripristino.riconcilia(e, punto, None)
        vecchio = ripristino.leggi_elenco(buono)
        with pytest.raises(ripristino.ErroreRipristino, match="letto prima del punto"):
            ripristino.riconcilia(e, adesso + timedelta(hours=1), vecchio, adesso=adesso + timedelta(hours=2))


def test_ft_11_il_secondo_fattore_si_legge_solo_con_la_chiave_giusta(
    amb: Any, az: Azienda, foto: Any
) -> None:
    d, d_nome = nuovo(amb, az, D)
    segreto = attiva_totp(amb.banco, az, d)
    punto, f = amb.banco.orologio(), foto()
    amb.banco.avanza(minutes=1)
    incidente(amb.banco.owner, f, punto, amb.banco.orologio())
    with proprietario(amb.banco.owner) as e:
        for chiave in (None, totp.Cifratore("un'altra chiave, lunga almeno trentadue byte")):
            [problema] = ripristino.verifica(e, chiave, VERSIONE_TESTA)
            assert "1 secondi fattori su 1 non si leggono" in problema and "HCM_TOTP_CHIAVE" in problema
        assert (
            ripristino.verifica(
                e,
                totp.Cifratore("una chiave nuova, lunga almeno trentadue byte", [CHIAVE_TOTP]),
                VERSIONE_TESTA,
            )
            == []
        )
        assert "lanciare le migrazioni" in ripristino.verifica(e, None, "9999")[0]
    # si entra con il codice, come prima del guasto
    r = amb.client.post(
        "/api/v1/auth/login", json={"company_code": az.id.hex, "username": d_nome, "password": PWD}
    ).json()
    assert r["status"] == "totp_required"
    codice = totp.codice(segreto, amb.banco.orologio())
    r2 = amb.client.post("/api/v1/auth/totp/verify", json={"challenge": r["challenge"], "code": codice})
    assert r2.status_code == 200 and r2.json()["status"] == "authenticated"


def test_riga_di_comando(amb: Any, az: Azienda, monkeypatch: pytest.MonkeyPatch, capsys: Any) -> None:
    nuovo(amb, az, D)
    monkeypatch.setenv("HCM_DATABASE_URL", amb.banco.owner)
    monkeypatch.setenv("HCM_TOTP_CHIAVE", CHIAVE_TOTP)
    punto = datetime.now(UTC).isoformat()
    assert ripristino.main(["esporta"]) == 0
    elenco = capsys.readouterr().out
    assert ripristino.main(["verifica"]) == 3 and "NON RIAPRIRE" in capsys.readouterr().out
    monkeypatch.setattr("sys.stdin", io.StringIO(elenco[:-5]))
    assert (
        ripristino.main(["riconcilia", "--punto", punto]) == 2 and "non si legge" in capsys.readouterr().err
    )
    monkeypatch.setattr("sys.stdin", io.StringIO(elenco))
    assert (
        ripristino.main(["riconcilia", "--punto", punto]) == 0
        and "database tornato a" in capsys.readouterr().out
    )
    assert ripristino.main(["verifica"]) == 0 and "si puo riaprire" in capsys.readouterr().out


def test_il_runtime_legge_i_ripristini_ma_non_li_scrive(amb: Any, az: Azienda) -> None:
    amb.righe(
        az,
        "INSERT INTO restore_event (tenant_id, recovered_to, reopened_at) VALUES (%s, %s, %s) RETURNING 1",
        az.id,
        T0,
        T0,
    )
    with psycopg.connect(amb.banco.app) as c:
        assert c.execute("SELECT count(*) FROM restore_event").fetchone() == (
            0,
        )  # nessun contesto, nessuna riga
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        assert c.execute("SELECT count(*) FROM restore_event").fetchone() == (1,)
    for frase in ("DELETE FROM restore_event", "UPDATE restore_event SET reopened_at = now()", "INSERT INTO restore_event (tenant_id, recovered_to, reopened_at) SELECT tenant_id, now(), now() FROM restore_event"):  # fmt: skip
        with psycopg.connect(amb.banco.app) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(frase)
    with pytest.raises(
        psycopg.errors.ObjectNotInPrerequisiteState
    ):  # nemmeno il proprietario, senza togliere il trigger
        amb.righe(az, "DELETE FROM restore_event RETURNING 1")


def test_downgrade_rifiutato_se_i_telefoni_possono_ancora_doverlo_sapere(amb: Any, az: Azienda) -> None:
    o, o_nome = nuovo(amb, az, O)
    amb.login(az, o_nome)
    amb.righe(
        az,
        "UPDATE session SET revoked_at = now(), revoked_reason = 'restore' WHERE account_id = %s RETURNING 1",
        o,
    )
    amb.righe(
        az,
        "INSERT INTO restore_event (tenant_id, recovered_to, reopened_at) VALUES (%s, now(), now()) RETURNING 1",
        az.id,
    )
    with pytest.raises(Exception, match="downgrade 0075 rifiutato"):
        migrate.run(amb.banco.owner, "downgrade", "0074")
    assert amb.righe(az, "SELECT revoked_reason FROM session WHERE account_id = %s", o) == [("restore",)]
    svuota_ripristini_di_prova(amb.banco.owner)
    migrate.run(amb.banco.owner, "downgrade", "0074")
    assert amb.righe(az, "SELECT revoked_reason FROM session WHERE account_id = %s", o) == [("logout",)]
    migrate.run(amb.banco.owner, "upgrade", "head")
    assert amb.righe(az, "SELECT version_num FROM alembic_version") == [(VERSIONE_TESTA,)]
