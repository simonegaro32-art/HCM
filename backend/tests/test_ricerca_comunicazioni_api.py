"""Archivio e ricerca di messaggi e annunci via API (W-CHT-020, W-CHT-007; CA-CHT-020-01, CA-CHT-007-01, SV-24; PER-046; DEC-185…187;
DoR M09 §8). Sessioni reali, ruolo applicativo, RLS FORCE, orologio finto. Il testo dei file e quello che darebbe il lettore: la lettura
vera e in `test_testo_file.py`. Dati SINTETICI."""

# ruff: noqa: E501, F811, S608 (righe lunghe nei test; fixture importate)
from __future__ import annotations

import logging
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

from hcm_backend import allegati as al
from hcm_backend import annunci, file_comunicazioni, jobs, lettura_file, messaggi, testo_file
from hcm_backend import formati_file as ff
from hcm_backend import ricerca_comunicazioni as rc
from hcm_backend.testo_file import Letto
from tests.account_ambiente import azienda_nuova
from tests.file_di_prova import PDF, png, word
from tests.parametri_ambiente import Amb
from tests.test_agenda_api import codice, ok
from tests.test_allegati import SEGRETO, ScannerFinto
from tests.test_allegati_messaggi_api import (  # noqa: F401
    Deposito,
    amb,
    con_file,
    deposito,
    pronto,
    scanner,
)
from tests.test_annunci_api import archivia, pubblica
from tests.test_messaggi_api import (  # noqa: F401
    base,
    chat,
    disattiva,
    leggi,
    rientro,
    trasferito,
    ufficio,
)
from tests.test_messaggi_urgenti_api import agisci, aperto
from tests.test_sincronizzazione_api import invia
from tests.variazioni_ambiente import az  # noqa: F401

pytestmark = pytest.mark.db
MIA = "/api/v1/me/chat/search"


def cerca(amb: Amb, b: SimpleNamespace, u: SimpleNamespace, q: str = "", **x: Any) -> Any:
    """Dall'ufficio, o dal telefono se `u` e un operatore."""
    dove = MIA if hasattr(u, "op") else amb.s(b.az, b.m.sede, "chat", "search")
    return amb.client.get(dove, headers=u.h, params={"q": q, **x})


def trovati(r: Any) -> list[str]:
    """Il titolo degli annunci, il testo dei messaggi."""
    return [x["title"] or x["body"] for x in ok(r)["items"]]


def nomi(x: dict[str, Any]) -> list[str]:
    """I file trovati per il contenuto."""
    return [f["name"] for f in x["attachments"] if f["id"] in x["found_in_files"]]


@pytest.fixture
def letti(amb: Amb, base: SimpleNamespace, deposito: Deposito, monkeypatch: pytest.MonkeyPatch) -> Any:
    """Fa passare il lettore: ogni file ha il testo indicato per i suoi byte."""

    def giro(**contenuti: Any) -> None:
        def finto(tipo: str, dati: bytes) -> Letto:
            for v in contenuti.values():
                if v[0] == dati:
                    return Letto(v[1], "completo" if v[1] else "non_leggibile")
            return Letto("", "vuoto")

        monkeypatch.setattr(testo_file, "leggi", finto)
        lettura_file.leggi_azienda(jobs._engine(amb.banco.app), deposito, base.az.id)

    return giro


@pytest.fixture
def pieno(amb: Amb, base: SimpleNamespace, letti: Any) -> SimpleNamespace:
    """Un testo noto in un messaggio, in un PDF e in una scansione; un annuncio con un Word; un messaggio individuale."""
    b, s = base, base.m.sede
    pdf_, foto, doc = PDF + b"1", png(), word("turni")
    invia(amb, b.p, chat(s, "Il deambulatore del secondo piano è ROTTO"))
    rientro(amb, b, "08:10")
    invia(amb, b.p, con_file(s, "Ecco il foglio", pronto(amb, b, b.p, pdf_, "Verbale_Maggio.pdf")))
    rientro(amb, b, "08:20")
    invia(amb, b.q, con_file(s, "", pronto(amb, b, b.q, foto, "IMG_2.png", ff.PNG)))
    rientro(amb, b, "08:30")
    f = pronto(amb, b, b.anna, doc, "turni.docx", ff.WORD)
    b.annuncio = ok(
        pubblica(
            amb,
            b.m,
            b.anna,
            "Orario estivo",
            body="Nuovi orari. " + "x" * 300 + " codafinale",
            attachments=[f],
        )
    )
    rientro(amb, b, "08:40")
    invia(amb, b.p, chat(s, "Solo per te: deambulatore nuovo", b.anna.id))
    letti(a=(pdf_, "Consegna di un deambulatore pieghevole"), c=(doc, "Il deambulatore resta in sede"))
    # la foto passa dalla pulizia dei metadati: i suoi byte cambiano
    amb.righe(b.az, "UPDATE tec_indice_allegato i SET testo = 'ricevuta deambulatore ZX4471', esito = 'completo' FROM communication_file f "
              "WHERE f.id = i.allegato_id AND f.media_type = 'image/png' RETURNING 1")  # fmt: skip
    return b


# --- ricerca -----------------------------------------------------------------------------------------------------------


def test_ca_cht_020_testo_noto_in_messaggio_pdf_e_scansione_solo_agli_autorizzati(
    amb: Amb, pieno: SimpleNamespace
) -> None:
    b = pieno
    r = ok(cerca(amb, b, b.bruno, "deambulatore"))
    assert [x["title"] or x["body"] for x in r["items"]] == [
        "Orario estivo", "", "Ecco il foglio", "Il deambulatore del secondo piano è ROTTO",
    ]  # fmt: skip
    assert [nomi(x) for x in r["items"]] == [["turni.docx"], ["IMG_2.png"], ["Verbale_Maggio.pdf"], []]
    assert (r["searches_files"], r["pending_files"], r["unreadable_files"], r["next_cursor"]) == (
        True,
        0,
        0,
        None,
    )
    # dal risultato si arriva alla conversazione e al messaggio
    x = r["items"][-1]
    assert (x["kind"], x["operator_id"]) == ("sede", str(b.p.op))
    [m] = ok(leggi(amb, b.m, b.bruno, x["conversation_id"], before=x["sequence"] + 1))["items"]
    assert m["id"] == x["id"]
    # l'individuale lo trovano solo i due, nemmeno la Direzione
    assert "Solo per te: deambulatore nuovo" in trovati(cerca(amb, b, b.anna, "deambulatore"))
    assert "Solo per te: deambulatore nuovo" not in trovati(
        cerca(amb, b, SimpleNamespace(h=b.m.h), "deambulatore")
    )
    # l'operatore solo le sue conversazioni e gli annunci
    assert trovati(cerca(amb, b, b.p, "deambulatore")) == [
        "Solo per te: deambulatore nuovo", "Orario estivo", "Ecco il foglio", "Il deambulatore del secondo piano è ROTTO",
    ]  # fmt: skip
    assert trovati(cerca(amb, b, b.q, "deambulatore")) == ["Orario estivo", ""]
    # un'altra azienda niente
    straniera = azienda_nuova(amb.owner)
    _, h = amb.utente(straniera, "amministrativo", [straniera.s1])
    amb.sede(h, straniera.s1)
    fuori = SimpleNamespace(az=straniera, m=SimpleNamespace(sede=straniera.s1))
    assert trovati(cerca(amb, fuori, SimpleNamespace(h=h), "deambulatore")) == []
    assert cerca(amb, b, SimpleNamespace(h=h), "deambulatore").status_code in (403, 404)
    assert amb.client.get(MIA).status_code == 401


def test_parole_intere_o_iniziate_in_qualsiasi_ordine_e_posto(amb: Amb, pieno: SimpleNamespace) -> None:
    b = pieno
    rotto = "Il deambulatore del secondo piano è ROTTO"
    casi = {
        "rotto DEAMB": [rotto], "é, secondo!": [rotto], "ambulatore": [], "deambulatore introvabile": [],
        "zx4471": [""], "verbale": ["Ecco il foglio"], "maggio.pdf": ["Ecco il foglio"],
        "foglio pieghevole verbale": ["Ecco il foglio"],  # testo, contenuto e nome insieme
        "estivo codafinale resta": ["Orario estivo"], "img 2": [""],
    }  # fmt: skip
    for q, attesi in casi.items():
        assert trovati(cerca(amb, b, b.bruno, q)) == attesi, q
    # una parola che il testo ha gia non fa indicare il file
    [x] = ok(cerca(amb, b, b.bruno, "foglio"))["items"]
    assert x["found_in_files"] == []
    for q in ("!!", "a b c d e f g h i", "'"):
        assert codice(cerca(amb, b, b.bruno, q), 422) == rc.E_PAROLE
        assert codice(cerca(amb, b, b.p, q), 422) == rc.E_PAROLE
    assert trovati(cerca(amb, b, b.bruno, "zx\x004471")) == []  # un carattere non valido separa, non rompe
    assert cerca(amb, b, b.bruno, "x" * (rc.CERCA_MASSIMO + 1)).status_code == 422


def test_senza_il_permesso_sui_file_il_contenuto_non_si_cerca(amb: Amb, pieno: SimpleNamespace) -> None:
    b = pieno
    for u in (b.bruno, b.p):
        amb.nega(b.az, u.id, b.m.d, file_comunicazioni.CH_ALLEGATI, b.m.sede)
        r = ok(cerca(amb, b, u, "pieghevole"))
        assert (r["items"], r["searches_files"], r["pending_files"]) == ([], False, 0)
        [x] = ok(cerca(amb, b, u, "verbale"))["items"]  # il nome si vede gia nel messaggio
        assert x["found_in_files"] == []


def test_ca_cht_020_quello_che_sparisce_non_si_trova_piu(
    amb: Amb, pieno: SimpleNamespace, deposito: Deposito, scanner: ScannerFinto
) -> None:
    b = pieno
    [(f,)] = amb.righe(b.az, "SELECT id FROM communication_file WHERE original_name = 'Verbale_Maggio.pdf'")
    al.Allegati(amb.banco.app, deposito, scanner, SEGRETO).rimuovi(b.az.id, f)
    assert trovati(cerca(amb, b, b.bruno, "pieghevole")) == [] == trovati(cerca(amb, b, b.bruno, "verbale"))
    assert amb.righe(b.az, "SELECT count(*) FROM tec_indice_allegato WHERE allegato_id = %s", f) == [(0,)]
    assert trovati(cerca(amb, b, b.bruno, "ecco")) == ["Ecco il foglio"]  # il messaggio resta


def test_si_dice_che_cosa_non_si_e_potuto_guardare(amb: Amb, base: SimpleNamespace, letti: Any) -> None:
    b, s = base, base.m.sede
    f, g = (pronto(amb, b, b.p, d, "a.pdf") for d in (PDF + b"1", PDF + b"2"))
    invia(amb, b.p, con_file(s, "uno", f), con_file(s, "due", g, a=b.anna.id))

    def conti(u: SimpleNamespace) -> list[int]:
        r = ok(cerca(amb, b, u, "parola"))
        return [r["pending_files"], r["unreadable_files"]]

    # quelli delle conversazioni altrui non si contano: nemmeno il numero esce
    assert [conti(u) for u in (b.anna, b.bruno, b.p, b.q)] == [[2, 0], [1, 0], [2, 0], [0, 0]]
    assert ok(cerca(amb, b, b.anna))["pending_files"] == 0  # senza parole non serve
    letti(a=(PDF + b"1", ""), c=(PDF + b"2", ""))
    assert [conti(u) for u in (b.anna, b.bruno, b.p, b.q)] == [[0, 2], [0, 1], [0, 2], [0, 0]]
    amb.righe(b.az, "UPDATE tec_indice_allegato SET esito = 'parziale', testo = 'inizio' RETURNING 1")
    assert [ok(cerca(amb, b, u, "parola"))["partial_files"] for u in (b.anna, b.bruno, b.p, b.q)] == [
        2,
        1,
        2,
        0,
    ]


def test_le_parole_cercate_non_restano_da_nessuna_parte(
    amb: Amb, base: SimpleNamespace, caplog: Any, capsys: Any
) -> None:
    b = base
    capsys.readouterr()
    with caplog.at_level(logging.DEBUG):
        for u in (b.anna, b.p):
            ok(cerca(amb, b, u, "PAROLARISERVATA"))
            amb.nega(b.az, u.id, b.m.d, rc.CH, b.m.sede)
            assert cerca(amb, b, u, "PAROLARISERVATA").status_code == 403
    usciti = capsys.readouterr()
    # httpx e il cliente della prova, non il server
    assert all("PAROLARISERVATA" not in r.getMessage() for r in caplog.records if r.name != "httpx")
    assert "PAROLARISERVATA" not in usciti.out + usciti.err
    for tabella in ("security_audit_event", "tec_outbox"):
        assert amb.righe(
            b.az, f"SELECT count(*) FROM {tabella} t WHERE t::text ILIKE '%%PAROLARISERVATA%%'"
        ) == [(0,)]


# --- archivio ----------------------------------------------------------------------------------------------------------


def test_ca_cht_007_filtri(amb: Amb, pieno: SimpleNamespace) -> None:
    b, s = pieno, pieno.m.sede
    u = chat(s, "Porta chiusa", ora="08:39")
    u["payload"]["urgent"] = "true"
    assert invia(amb, b.q, u) == [("applied", None)]
    primo, foglio = "Il deambulatore del secondo piano è ROTTO", "Ecco il foglio"
    suo = "Solo per te: deambulatore nuovo"
    casi: list[tuple[dict[str, Any], set[str]]] = [
        ({}, {"Porta chiusa", suo, "Orario estivo", "", foglio, primo}),
        ({"kind": "sede"}, {"Porta chiusa", "", foglio, primo}),
        ({"kind": "individuale"}, {suo}),
        ({"kind": "annuncio"}, {"Orario estivo"}),
        ({"operator": str(b.p.op)}, {suo, foglio, primo}),
        ({"operator": str(uuid.uuid4())}, set()),
        ({"attachment": "qualsiasi"}, {"Orario estivo", "", foglio}),
        ({"attachment": "foto"}, {""}),
        ({"attachment": "pdf"}, {foglio}),
        ({"attachment": "word"}, {"Orario estivo"}),
        ({"attachment": "excel"}, set()),
        ({"urgent": "qualsiasi"}, {"Porta chiusa"}),
        ({"urgent": "in_attesa"}, {"Porta chiusa"}),
        ({"urgent": "risolta"}, set()),
        ({"q": "deamb", "operator": str(b.p.op), "attachment": "pdf"}, {foglio}),
    ]
    for filtri, attesi in casi:
        r = cerca(amb, b, b.anna, **filtri)
        assert set(trovati(r)) == attesi, filtri
        quando = [x["sent_at"] for x in r.json()["items"]]
        assert quando == sorted(quando, reverse=True)
    # nel telefono non si sceglie l'operatore: il parametro non esiste e non allarga nulla
    assert set(trovati(cerca(amb, b, b.q, operator=str(b.p.op)))) == {"Porta chiusa", "", "Orario estivo"}
    for storto in (
        {"kind": "x"},
        {"attachment": "zip"},
        {"urgent": "si"},
        {"operator": "x"},
        {"from": "ieri"},
    ):
        assert cerca(amb, b, b.anna, **storto).status_code == 422


def test_ca_cht_007_urgenze_in_ogni_stato(amb: Amb, base: SimpleNamespace) -> None:
    b = base
    invia(amb, b.p, chat(b.m.sede, "senza urgenza"))
    k = aperto(amb, b, b.anna)

    def trova() -> list[str]:
        stati = ("qualsiasi", "in_attesa", "in_carico", "risolta")
        return [x for x in stati if len(trovati(cerca(amb, b, b.bruno, urgent=x))) == 1]

    assert trova() == ["qualsiasi", "in_attesa"]
    k = ok(agisci(amb, b, b.anna, k, "claim"))
    assert trova() == ["qualsiasi", "in_carico"]
    ok(agisci(amb, b, b.anna, k, "resolve", outcome="sentito al telefono"))
    assert trova() == ["qualsiasi", "risolta"]


def test_l_ufficio_di_un_altra_sede_non_trova_e_non_conta(amb: Amb, pieno: SimpleNamespace) -> None:
    b = pieno
    amb.righe(b.az, "UPDATE tec_indice_allegato SET esito = 'non_leggibile', testo = '' RETURNING 1")
    altrove = ufficio(amb, b.m, sedi=[b.az.s2])
    assert cerca(amb, b, altrove, "deambulatore").status_code in (403, 404)
    r = ok(
        amb.client.get(
            amb.s(b.az, b.az.s2, "chat", "search"), headers=altrove.h, params={"q": "deambulatore"}
        )
    )
    assert (r["items"], r["pending_files"], r["partial_files"], r["unreadable_files"]) == ([], 0, 0, 0)
    assert ok(cerca(amb, b, b.bruno, "deambulatore"))["unreadable_files"] == 3


def test_periodo_nel_calendario_della_sede(amb: Amb, base: SimpleNamespace) -> None:
    b = base
    invia(amb, b.p, chat(b.m.sede, "di oggi"))
    [x] = ok(cerca(amb, b, b.anna))["items"]
    oggi = x["sent_at"][:10]
    prima, dopo = "2020-01-01", "2199-12-31"
    casi = (
        ((oggi, oggi), 1),
        ((prima, oggi), 1),
        ((oggi, dopo), 1),
        ((prima, "2020-01-02"), 0),
        ((dopo, dopo), 0),
    )
    for (da, a), quanti in casi:
        assert len(trovati(cerca(amb, b, b.anna, **{"from": da, "to": a}))) == quanti
    for da, a in ((oggi, prima), ("1999-12-31", oggi), (oggi, "2201-01-01")):
        assert codice(cerca(amb, b, b.anna, **{"from": da, "to": a}), 422) == rc.E_PERIODO


def test_pagine_senza_doppioni_anche_con_la_stessa_ora(
    amb: Amb, base: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    b, s = base, base.m.sede
    invia(amb, b.p, *(chat(s, f"voce {n}") for n in range(4)))
    for n in range(3):
        ok(pubblica(amb, b.m, b.anna, f"voce annuncio {n}"))
    tutti = trovati(cerca(amb, b, b.anna, "voce"))
    assert len(tutti) == 7
    monkeypatch.setattr(rc, "PAGINA", 2)
    for u in (b.anna, b.p):
        presi: list[str] = []
        cursore, giri = None, 0
        while giri == 0 or cursore:
            r = ok(cerca(amb, b, u, "voce", **({"cursor": cursore} if cursore else {})))
            presi += [x["title"] or x["body"] for x in r["items"]]
            cursore, giri = r["next_cursor"], giri + 1
        assert (sorted(presi), giri) == (sorted(tutti), 4)
    for storto in ("x", "????", "MjAyNg", "a" * 100, "MjAyNi0wMS0wMXx4"):
        assert codice(cerca(amb, b, b.anna, cursor=storto), 422) == rc.E_CURSORE


# --- chi puo -----------------------------------------------------------------------------------------------------------


def test_permessi_separati(amb: Amb, pieno: SimpleNamespace) -> None:
    b = pieno
    rotto, foglio, orario = "Il deambulatore del secondo piano è ROTTO", "Ecco il foglio", "Orario estivo"
    amb.nega(b.az, b.anna.id, b.m.d, messaggi.CH_CANALE, b.m.sede)
    assert set(trovati(cerca(amb, b, b.anna))) == {"Solo per te: deambulatore nuovo", orario}
    amb.nega(b.az, b.anna.id, b.m.d, messaggi.CH_INDIVIDUALE, b.m.sede)
    assert trovati(cerca(amb, b, b.anna)) == [orario]
    assert trovati(cerca(amb, b, b.anna, kind="sede")) == []
    amb.nega(b.az, b.anna.id, b.m.d, annunci.CH_LEGGI, b.m.sede)
    assert cerca(amb, b, b.anna).status_code == 403
    amb.nega(b.az, b.p.id, b.m.d, annunci.CH_LEGGI, b.m.sede)
    assert set(trovati(cerca(amb, b, b.p))) == {"Solo per te: deambulatore nuovo", foglio, rotto}
    amb.nega(b.az, b.bruno.id, b.m.d, rc.CH, b.m.sede)
    assert cerca(amb, b, b.bruno).status_code == 403
    # un ruolo non usa la rotta dell'altro
    assert amb.client.get(MIA, headers=b.m.h).status_code == 403
    assert amb.client.get(amb.s(b.az, b.m.sede, "chat", "search"), headers=b.q.h).status_code == 403


def test_l_operatore_cerca_dove_lavora_adesso(amb: Amb, pieno: SimpleNamespace) -> None:
    b = pieno
    trasferito(amb, b, "09:00", "12:00")
    rientro(amb, b, "09:30")
    assert trovati(cerca(amb, b, b.p, "deambulatore")) == []
    rientro(amb, b, "12:30")
    assert len(trovati(cerca(amb, b, b.p, "deambulatore"))) == 4
    # chi non lavora piu qui resta nell'archivio dell'ufficio, il suo telefono non cerca piu
    disattiva(amb, b, b.p.id)
    assert "Ecco il foglio" in trovati(cerca(amb, b, b.bruno, "foglio"))
    assert cerca(amb, b, b.p, "foglio").status_code in (401, 403)


def test_dell_annuncio_l_operatore_trova_solo_l_inizio_e_non_lo_apre(
    amb: Amb, pieno: SimpleNamespace
) -> None:
    b = pieno
    [x] = ok(cerca(amb, b, b.q, "codafinale"))["items"]
    assert x["preview"] and len(x["body"]) == annunci.ANTEPRIMA and "codafinale" not in x["body"]
    [y] = ok(cerca(amb, b, b.bruno, "codafinale"))["items"]
    assert not y["preview"] and y["body"].endswith("codafinale")
    assert amb.righe(b.az, "SELECT count(*) FROM announcement_view") == [(0,)]
    ok(archivia(amb, b.m, b.anna, b.annuncio["id"]))
    assert x["archived_at"] is None and y["archived_at"] is None
    for u in (b.q, b.bruno):  # resta nell'archivio, e si dice che non vale piu
        [z] = ok(cerca(amb, b, u, "codafinale"))["items"]
        assert z["title"] == "Orario estivo" and z["archived_at"] is not None
