"""Catalogo e valutazione dei permessi, senza database (W-SEC-001; REQ-SEC-001, CA-SEC-001-01; HCM-04).

Il catalogo si confronta con la tabella reale di HCM-04 (letta dalla baseline, sola lettura): ogni
PER-001...066 e mappato a una chiave o dichiarato fuori tenant, e i valori D/A/O coincidono.
Poi: tabella di verita di `consentito` (default nega, deny prevale, delega per sede), invarianti sui non
delegabili, grammatica degli ambiti. Dati sintetici: UUID casuali.
"""

from __future__ import annotations

import re
import uuid
from pathlib import Path

import pytest

from hcm_backend import permessi
from hcm_backend.identita import (
    AMMINISTRATIVO,
    DIREZIONE,
    OPERATORE,
    Attore,
    DelegaAttiva,
    EccezioneAttiva,
)
from hcm_backend.permessi import CATALOGO, Valore

HCM04 = (
    Path(__file__).resolve().parents[2] / "docs" / "baseline-1.1" / "HCM-04_Ruoli_Autorizzazioni_Sicurezza.md"
)
S1, S2 = uuid.uuid4(), uuid.uuid4()
T = uuid.uuid4()


def matrice_baseline() -> dict[str, tuple[str, str, str, str]]:
    righe = {}
    for riga in HCM04.read_text(encoding="utf-8").splitlines():
        m = re.match(r"\| (PER-\d{3}) \|", riga)
        if m:
            celle = [c.strip() for c in riga.strip().strip("|").split("|")]
            gp, d, a, o = celle[2:6]
            righe[m.group(1)] = (gp, d, a, o)
    return righe


def simbolo(v: Valore) -> str:
    return "—" if v is Valore.NESSUNO else v.value


def test_ogni_per_e_mappato_o_fuori_tenant_e_i_valori_coincidono_con_hcm04() -> None:
    baseline = matrice_baseline()
    assert sorted(baseline) == [f"PER-{n:03d}" for n in range(1, 67)], "66 righe nella matrice"
    coperte = {per for p in CATALOGO.values() for per in p.per}
    assert coperte | permessi.FUORI_TENANT == set(baseline)
    assert not coperte & permessi.FUORI_TENANT
    for chiave, p in CATALOGO.items():
        for per in p.per:
            _, d, a, o = baseline[per]
            assert (simbolo(p.d), simbolo(p.a), simbolo(p.o)) == (d, a, o), (chiave, per)
    for per in permessi.FUORI_TENANT:  # piattaforma: nessuna chiave tenant, nessun valore per D, A, O
        assert baseline[per][1:] == ("—", "—", "—")


def test_catalogo_immutabile_e_chiavi_ben_formate() -> None:
    with pytest.raises(TypeError):
        CATALOGO["x.y"] = None  # type: ignore[index]
    for chiave in CATALOGO:
        assert re.fullmatch(r"[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+", chiave) and len(chiave) <= 80


def test_non_delegabili_e_deleghe_non_si_toccano() -> None:
    assert permessi.NON_DELEGABILI >= permessi.VIETATI
    per_non_deleg = {
        per for c in permessi.NON_DELEGABILI if not c.startswith("vietato.") for per in CATALOGO[c].per
    }
    assert per_non_deleg == {f"PER-{n:03d}" for n in (4, 8, 13, 15, 16, 17, 19, 57, 58, 59, 60)}
    coperte = set().union(*permessi.DELEGA_COPRE.values())
    assert not coperte & permessi.NON_DELEGABILI, "una delega non copre mai un permesso non delegabile"
    assert {CATALOGO[c].per[0] for c in permessi.DELEGA_COPRE["configurazione"]} == {
        f"PER-{n:03d}" for n in range(52, 57)
    }
    assert {CATALOGO[c].per[0] for c in permessi.DELEGA_COPRE["gdpr"]} == {
        f"PER-{n:03d}" for n in (61, 62, 63)
    }
    # Le chiavi con valore Dg per A sono esattamente quelle coperte da una delega.
    assert {c for c, p in CATALOGO.items() if p.a is Valore.DELEGA} == coperte
    assert not permessi.ALLOW_AMMESSI, "DEC-32: nessun allow"
    assert permessi.CAMBIO_RUOLO_AMMESSO is False, "DEC-33: nessun cambio di ruolo"


def attore(
    ruolo: str,
    sedi: tuple[uuid.UUID, ...] = (S1,),
    eccezioni: tuple[EccezioneAttiva, ...] = (),
    deleghe: tuple[DelegaAttiva, ...] = (),
    sedi_azienda: tuple[uuid.UUID, ...] | None = (S1,),
) -> Attore:
    return Attore(
        uuid.uuid4(),
        T,
        ruolo,
        frozenset(sedi),
        frozenset(eccezioni),
        frozenset(deleghe),
        sedi_azienda=None if sedi_azienda is None else frozenset(sedi_azienda),
    )


@pytest.mark.parametrize("ruolo", [DIREZIONE, AMMINISTRATIVO, OPERATORE])
def test_valutazione_segue_il_catalogo_sulla_propria_sede(ruolo: str) -> None:
    a = attore(ruolo)
    for chiave, p in CATALOGO.items():
        valore = p.valore(ruolo)
        atteso = valore in (Valore.S, Valore.C, Valore.P) or (
            ruolo == DIREZIONE and valore is Valore.DIREZIONE_OPERATIVA
        )
        assert permessi.consentito(a, chiave, S1) is atteso, (chiave, ruolo)
        assert permessi.consentito(a, chiave, S2) is False, f"{chiave}: altra sede"
        assert permessi.consentito(a, chiave, None) is False, f"{chiave}: sede assente"


def test_default_nega_chiavi_e_ruoli_ignoti() -> None:
    a = attore(DIREZIONE)
    assert not permessi.consentito(a, "inventata.chiave", S1)
    assert not permessi.consentito(a, "", S1)
    assert not permessi.consentito(attore("ruolo_inventato"), permessi.CH_ORDINARI, S1)
    for chiave in permessi.VIETATI:
        for ruolo in (DIREZIONE, AMMINISTRATIVO, OPERATORE):
            assert not permessi.consentito(attore(ruolo), chiave, S1), chiave


def test_il_deny_prevale_e_vale_per_sede_o_per_tutte() -> None:
    chiave = permessi.CH_ORDINARI
    per_sede = attore(AMMINISTRATIVO, (S1, S2), (EccezioneAttiva(chiave, S1, "deny"),))
    assert not permessi.consentito(per_sede, chiave, S1) and permessi.consentito(per_sede, chiave, S2)
    assert permessi.sedi_abilitate(per_sede, chiave) == {S2}
    tutte = attore(AMMINISTRATIVO, (S1, S2), (EccezioneAttiva(chiave, None, "deny"),))
    assert permessi.sedi_abilitate(tutte, chiave) == frozenset()
    altra = attore(AMMINISTRATIVO, (S1,), (EccezioneAttiva("operativo.slot.consultare", None, "deny"),))
    assert permessi.consentito(altra, chiave, S1), "un deny su un'altra chiave non conta"
    assert not permessi.consentito(altra, "operativo.slot.consultare", S1)


def test_deleghe_per_sede_e_solo_per_a() -> None:
    cfg, gdpr = "configurazione.parametri", "gdpr.cancellazione"
    senza = attore(AMMINISTRATIVO, (S1, S2))
    assert not permessi.consentito(senza, cfg, S1) and not permessi.consentito(senza, gdpr, S1)
    con = attore(AMMINISTRATIVO, (S1, S2), deleghe=(DelegaAttiva("configurazione", S1),))
    assert permessi.consentito(con, cfg, S1)
    assert not permessi.consentito(con, cfg, S2), "la delega e per sede"
    assert not permessi.consentito(con, gdpr, S1), "il tipo di delega e quello giusto"
    assert not permessi.consentito(con, "statistiche.consultare", S1), "una delega non copre le statistiche"
    assert not permessi.consentito(con, "audit_sicurezza.consultare", S1)
    fuori_ambito = attore(AMMINISTRATIVO, (S2,), deleghe=(DelegaAttiva("configurazione", S1),))
    assert not permessi.consentito(fuori_ambito, cfg, S1), "una delega su una sede non assegnata non vale"
    o = attore(OPERATORE, deleghe=(DelegaAttiva("configurazione", S1),))
    assert not permessi.consentito(o, cfg, S1), "una delega a un O non vale (difesa: il database la vieta)"


def test_allow_senza_catalogo_non_ha_effetto_e_mai_sui_non_delegabili(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ottenuto = "operativo.richieste.creare"
    allow = (EccezioneAttiva(ottenuto, S1, "allow"), EccezioneAttiva("statistiche.consultare", S1, "allow"))
    o = attore(OPERATORE, eccezioni=allow)
    assert not permessi.consentito(o, ottenuto, S1), "DEC-32: catalogo allow vuoto"
    monkeypatch.setattr(permessi, "ALLOW_AMMESSI", frozenset({ottenuto, "statistiche.consultare"}))
    assert permessi.consentito(o, ottenuto, S1), "positivo: con il catalogo esteso l'allow funziona"
    assert not permessi.consentito(o, "statistiche.consultare", S1), "mai un non delegabile"


def test_deny_ammesso_solo_su_chiavi_di_base_non_protette() -> None:
    assert permessi.deny_ammesso(AMMINISTRATIVO, permessi.CH_ORDINARI)
    assert permessi.deny_ammesso(OPERATORE, "operativo.esecuzione.confermare")
    assert not permessi.deny_ammesso(OPERATORE, permessi.CH_ORDINARI), "O non ha la chiave di base"
    assert not permessi.deny_ammesso(AMMINISTRATIVO, "configurazione.parametri"), "solo Dg: nulla da togliere"
    for chiave in permessi.AUTOPROTETTE | permessi.NON_DELEGABILI:
        for ruolo in (DIREZIONE, AMMINISTRATIVO, OPERATORE):
            assert not permessi.deny_ammesso(ruolo, chiave), (chiave, ruolo)
    assert not permessi.deny_ammesso(AMMINISTRATIVO, "chiave.ignota")


def test_ambito_tenant_solo_per_il_direttore_che_copre_tutte_le_sedi() -> None:
    assert permessi.ambito_consentito(attore(DIREZIONE, (S1, S2), sedi_azienda=(S1, S2)), "tenant")
    assert not permessi.ambito_consentito(attore(DIREZIONE, (S1,), sedi_azienda=(S1, S2)), "tenant")
    assert not permessi.ambito_consentito(attore(DIREZIONE, (S1,), sedi_azienda=None), "tenant"), (
        "fail closed"
    )
    for ruolo in (AMMINISTRATIVO, OPERATORE):
        assert not permessi.ambito_consentito(attore(ruolo, (S1, S2), sedi_azienda=(S1, S2)), "tenant")


def test_ambiti_grammatica() -> None:
    d = attore(DIREZIONE, (S1,))
    a = attore(AMMINISTRATIVO, (S1,))
    o = attore(OPERATORE, (S1,))
    casi = {
        "tenant": (True, False, False),
        f"site:{S1}": (True, True, False),
        f"site:{S2}": (False, False, False),
        f"account:{d.account_id}": (True, False, False),
        f"account:{a.account_id}": (False, True, False),
        f"account:{o.account_id}": (False, False, True),
    }
    for ambito, atteso in casi.items():
        assert tuple(permessi.ambito_consentito(x, ambito) for x in (d, a, o)) == atteso, ambito
    for cattivo in (
        "",
        "Tenant",
        "tenant ",
        "site:",
        "site",
        f"site:{str(S1).upper()}",
        f"site:{S1.hex}",
        f"site:{S1}/x",
        f"sito:{S1}",
        f"{S1}",
        f"account:{S1}:{S1}",
        "*",
    ):
        for chi in (d, a, o):
            assert not permessi.ambito_consentito(chi, cattivo), repr(cattivo)


def test_modelli_di_ingresso_rifiutano_duplicati_chiavi_ignote_e_allow_senza_sede() -> None:
    from pydantic import ValidationError

    ok = {"permission_key": permessi.CH_ORDINARI, "site_id": str(S1), "effect": "deny"}
    assert permessi.SostituisciEccezioni.model_validate({"exceptions": [ok]})
    cattivi = [
        {"exceptions": [ok, ok]},
        {"exceptions": [{**ok, "permission_key": "chiave.ignota"}]},
        {"exceptions": [{**ok, "effect": "allow", "site_id": None}]},
        {"exceptions": [{**ok, "extra": 1}]},
        {"exceptions": [ok] * 101},
        {"exceptions": [], "altro": 1},
        {"exceptions": [{**ok, "permission_key": "NON valida"}]},
    ]
    for corpo in cattivi:
        with pytest.raises(ValidationError):
            permessi.SostituisciEccezioni.model_validate(corpo)
    delega = {"kind": "gdpr", "site_id": str(S1)}
    assert permessi.SostituisciDeleghe.model_validate({"delegations": [delega]})
    for corpo in (
        {"delegations": [delega, delega]},
        {"delegations": [{"kind": "audit", "site_id": str(S1)}]},
        {"delegations": [{"kind": "gdpr"}]},
    ):
        with pytest.raises(ValidationError):
            permessi.SostituisciDeleghe.model_validate(corpo)
