"""Il lettore dei file (W-CHT-020; DEC-187, DEC-188). Ruolo applicativo, RLS FORCE, archivio finto; la lettura vera e in
`test_testo_file.py`. Dati SINTETICI."""

# ruff: noqa: E501, F811, S603 (righe lunghe nei test; fixture importate; comando costante)
from __future__ import annotations

import subprocess
import sys
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest

from hcm_backend import allegati as al
from hcm_backend import formati_file as ff
from hcm_backend import jobs, lettura_file, testo_file, worker
from hcm_backend.testo_file import Letto
from tests.file_di_prova import word
from tests.parametri_ambiente import Amb
from tests.test_allegati_messaggi_api import (  # noqa: F401
    Deposito,
    amb,
    con_file,
    deposito,
    pronto,
    scanner,
)
from tests.test_messaggi_api import base, rientro  # noqa: F401
from tests.test_sincronizzazione_api import invia
from tests.variazioni_ambiente import az  # noqa: F401

pytestmark = pytest.mark.db


def leggi_file(amb: Amb, b: SimpleNamespace, deposito: Deposito) -> dict[str, int]:
    return dict(lettura_file.leggi_azienda(jobs._engine(amb.banco.app), deposito, b.az.id))


def indice(amb: Amb, b: SimpleNamespace) -> list[tuple[Any, ...]]:
    return amb.righe(b.az, "SELECT esito, tentativi, testo FROM tec_indice_allegato ORDER BY aggiornato_il")


def invecchia(amb: Amb, b: SimpleNamespace) -> None:
    amb.righe(b.az, "UPDATE tec_indice_allegato SET aggiornato_il = now() - interval '1 hour' RETURNING 1")


@pytest.fixture
def mandato(amb: Amb, base: SimpleNamespace) -> str:
    f = pronto(amb, base, base.p, word("Il deambulatore è pronto"), "a.docx", ff.WORD)
    assert invia(amb, base.p, con_file(base.m.sede, "ecco", f)) == [("applied", None)]
    [(i,)] = amb.righe(base.az, "SELECT id FROM communication_file")
    return str(i)


def test_si_leggono_solo_i_file_mandati_e_una_volta_sola(
    amb: Amb, base: SimpleNamespace, deposito: Deposito, mandato: str, capsys: Any
) -> None:
    pronto(amb, base, base.anna, word("mai mandato"), "b.docx", ff.WORD)
    capsys.readouterr()
    assert leggi_file(amb, base, deposito) == {"completo": 1}
    assert indice(amb, base) == [("completo", 1, "Il deambulatore è pronto")]
    assert leggi_file(amb, base, deposito) == {}
    uscito = capsys.readouterr().out
    assert mandato in uscito and "deambulatore" not in uscito and "a.docx" not in uscito


def test_pochi_per_giro_dal_piu_recente(
    amb: Amb, base: SimpleNamespace, deposito: Deposito, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = [pronto(amb, base, base.p, word(f"numero {n}"), "a.docx", ff.WORD) for n in range(3)]
    assert invia(amb, base.p, con_file(base.m.sede, "", *file)) == [("applied", None)]
    monkeypatch.setattr(lettura_file, "PER_GIRO", 2)
    assert [leggi_file(amb, base, deposito) for _ in range(3)] == [{"completo": 2}, {"completo": 1}, {}]


def test_se_il_lettore_cade_si_riprova_e_poi_si_smette(
    amb: Amb, base: SimpleNamespace, deposito: Deposito, mandato: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def cade(*_: Any) -> Letto:
        raise KeyboardInterrupt

    monkeypatch.setattr(testo_file, "leggi", cade)
    for n in range(1, lettura_file.TENTATIVI + 1):
        with pytest.raises(KeyboardInterrupt):
            leggi_file(amb, base, deposito)
        assert indice(amb, base) == [("in_corso", n, "")]
        assert leggi_file(amb, base, deposito) == {}  # ancora preso: non si riparte subito
        invecchia(amb, base)
    assert leggi_file(amb, base, deposito) == {"non_leggibile": 1}  # senza aprirlo ancora
    invecchia(amb, base)
    assert leggi_file(amb, base, deposito) == {}


def test_un_file_che_l_archivio_non_da_non_conta_e_non_ferma_gli_altri(
    amb: Amb, base: SimpleNamespace, deposito: Deposito, mandato: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    rientro(amb, base, "08:10")
    f = pronto(amb, base, base.p, word("arrivato dopo"), "b.docx", ff.WORD)
    assert invia(amb, base.p, con_file(base.m.sede, "", f)) == [("applied", None)]
    monkeypatch.setattr(lettura_file, "PER_GIRO", 1)
    deposito.fermo = True
    assert leggi_file(amb, base, deposito) == {"errore": 1}
    deposito.fermo = False
    assert leggi_file(amb, base, deposito) == {"completo": 1}  # si passa a quello prima
    assert sorted(x[:2] for x in indice(amb, base)) == [("completo", 1), ("in_corso", 0)]
    for _ in range(lettura_file.TENTATIVI + 1):  # l'archivio fermo a lungo non lo perde
        invecchia(amb, base)
        deposito.fermo = True
        assert leggi_file(amb, base, deposito) == {"errore": 1}
    invecchia(amb, base)
    deposito.fermo = False
    assert leggi_file(amb, base, deposito) == {"completo": 1}


def test_contenuto_cambiato_nell_archivio(
    amb: Amb, base: SimpleNamespace, deposito: Deposito, mandato: str
) -> None:
    chiave = (al.ALLEGATI, f"{base.az.id}/{mandato}")
    giusto = deposito.oggetti.pop(chiave)
    assert leggi_file(amb, base, deposito) == {"errore": 1}  # dopo un ripristino puo arrivare piu tardi
    deposito.oggetti[chiave] = word("altro")
    invecchia(amb, base)
    assert leggi_file(amb, base, deposito) == {"errore": 1}
    deposito.oggetti[chiave] = giusto
    invecchia(amb, base)
    assert leggi_file(amb, base, deposito) == {"completo": 1}


def test_contenuto_che_resta_sbagliato_e_non_leggibile(
    amb: Amb, base: SimpleNamespace, deposito: Deposito, mandato: str
) -> None:
    deposito.oggetti[al.ALLEGATI, f"{base.az.id}/{mandato}"] = word("altro")
    for _ in range(lettura_file.TENTATIVI):
        assert leggi_file(amb, base, deposito) == {"errore": 1}
        invecchia(amb, base)
    assert leggi_file(amb, base, deposito) == {"non_leggibile": 1}


def test_un_programma_che_cade_conta_come_tentativo(
    amb: Amb, base: SimpleNamespace, deposito: Deposito, mandato: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def cade(*_: Any) -> Letto:
        raise testo_file.Interrotto("tesseract: -9")

    monkeypatch.setattr(testo_file, "leggi", cade)
    for _ in range(lettura_file.TENTATIVI):
        assert leggi_file(amb, base, deposito) == {"errore": 1}
        invecchia(amb, base)
    assert leggi_file(amb, base, deposito) == {"non_leggibile": 1}


def test_un_errore_imprevisto_su_un_file_non_ferma_il_giro(
    amb: Amb, base: SimpleNamespace, deposito: Deposito, mandato: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    f = pronto(amb, base, base.p, word("secondo"), "b.docx", ff.WORD)
    assert invia(amb, base.p, con_file(base.m.sede, "", f)) == [("applied", None)]
    vera, volte = testo_file.leggi, iter(range(9))

    def una_volta(tipo: str, dati: bytes) -> Letto:
        if next(volte) == 0:
            raise OSError("disco pieno")
        return vera(tipo, dati)

    monkeypatch.setattr(testo_file, "leggi", una_volta)
    assert leggi_file(amb, base, deposito) == {"errore": 1, "completo": 1}
    assert sorted(x[:2] for x in indice(amb, base)) == [("completo", 1), ("in_corso", 0)]

    def manca(*_: Any) -> Letto:
        raise testo_file.StrumentoMancante("tesseract")

    invecchia(amb, base)
    monkeypatch.setattr(testo_file, "leggi", manca)
    with pytest.raises(testo_file.StrumentoMancante):
        leggi_file(amb, base, deposito)


def test_un_guasto_del_lettore_ferma_il_giro_e_non_consuma_tentativi(
    amb: Amb, base: SimpleNamespace, deposito: Deposito, mandato: str, monkeypatch: pytest.MonkeyPatch, maint_dsn: str, app_dsn: str
) -> None:  # fmt: skip
    vera = testo_file.leggi

    def manca(*_: Any) -> Letto:
        raise testo_file.StrumentoMancante("recinto")

    monkeypatch.setattr(testo_file, "leggi", manca)
    for _ in range(lettura_file.TENTATIVI + 1):
        with pytest.raises(testo_file.StrumentoMancante):
            lettura_file.leggi_tutte(app_dsn, maint_dsn, deposito)
        assert indice(amb, base) == [("in_corso", 0, "")]
        invecchia(amb, base)
    monkeypatch.setattr(testo_file, "leggi", vera)
    assert leggi_file(amb, base, deposito) == {"completo": 1}


def test_un_file_tolto_durante_la_lettura_non_lascia_testo(
    amb: Amb, base: SimpleNamespace, deposito: Deposito, mandato: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def tolto(*_: Any) -> Letto:
        amb.righe(base.az, "UPDATE tec_allegato SET stato = 'rimosso' RETURNING 1")
        return Letto("testo che non deve restare", "completo")

    monkeypatch.setattr(testo_file, "leggi", tolto)
    assert leggi_file(amb, base, deposito) == {}
    assert indice(amb, base) == []


def test_un_altro_lettore_arrivato_dopo_ha_la_precedenza(
    amb: Amb, base: SimpleNamespace, deposito: Deposito, mandato: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def lento(*_: Any) -> Letto:
        monkeypatch.setattr(testo_file, "leggi", lambda *_: Letto("dal secondo", "completo"))
        invecchia(amb, base)
        assert leggi_file(amb, base, deposito) == {"completo": 1}
        return Letto("dal primo", "completo")

    monkeypatch.setattr(testo_file, "leggi", lento)
    leggi_file(amb, base, deposito)
    assert indice(amb, base) == [("completo", 2, "dal secondo")]


def test_tutte_le_aziende_con_il_ruolo_di_manutenzione_solo_per_l_elenco(
    amb: Amb, base: SimpleNamespace, deposito: Deposito, mandato: str, maint_dsn: str, app_dsn: str
) -> None:
    testo = lettura_file.leggi_tutte(app_dsn, maint_dsn, deposito)
    assert testo.startswith("testi: aziende ") and testo.endswith("letti 1, non leggibili 0, errori 0")
    assert indice(amb, base)[0][0] == "completo"


@pytest.fixture
def variabili(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    for nome in ("DATABASE_URL", "MAINT_DATABASE_URL", "S3_ACCESS_KEY", "S3_SECRET_KEY"):
        monkeypatch.setenv(f"HCM_{nome}", "x")
    monkeypatch.setenv("HCM_S3_URL", "http://localhost:1")
    monkeypatch.setattr(testo_file, "verifica_strumenti", lambda: None)
    monkeypatch.setattr(lettura_file, "_proteggi_ambiente", lambda: None)
    yield


def test_giro_senza_configurazione_si_ferma_con_un_guasto_no(
    variabili: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    def giu(*_: Any) -> str:
        raise ConnectionError("indirizzo riservato")

    monkeypatch.setattr(lettura_file, "leggi_tutte", giu)
    assert worker.run("testi") == "testi: errore ConnectionError"
    monkeypatch.delenv("HCM_S3_URL")
    with pytest.raises(RuntimeError, match="HCM_S3_URL"):
        worker.run("testi")


@pytest.mark.skipif(sys.platform != "linux", reason="solo Linux")
def test_l_ambiente_del_processo_non_si_legge_piu() -> None:
    codice = (
        "import ctypes; from hcm_backend import lettura_file as l; l._proteggi_ambiente(); "
        "print(ctypes.CDLL(None).prctl(3, 0, 0, 0, 0))"
    )
    r = subprocess.run([sys.executable, "-c", codice], capture_output=True, text=True, check=True)
    assert r.stdout.strip() == "0"
