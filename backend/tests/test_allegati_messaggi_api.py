"""File nei messaggi e negli annunci via API (W-CHT-003, W-CHT-010; CA-CHT-003-01, CA-CHT-010-01, SV-21; PER-051; DEC-181…184; DoR M09
§7). Sessioni reali, ruolo applicativo, RLS FORCE, archivio e antivirus finti, orologio finto. Con quelli veri la catena e nella prova
compose. Dati SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate)
from __future__ import annotations

import logging
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from typing import Any
from urllib.parse import quote

import pytest

from hcm_backend import allegati as al
from hcm_backend import allegati_messaggi, annunci, file_comunicazioni
from hcm_backend import formati_file as ff
from tests.account_ambiente import azienda_nuova
from tests.file_di_prova import EICAR, PDF, SEGRETO_FOTO, jpeg, office
from tests.parametri_ambiente import Amb
from tests.test_agenda_api import codice, ok
from tests.test_allegati import SEGRETO, ArchivioMemoria, ScannerFinto
from tests.test_annunci_api import MIEI, archivia, miei, pubblica
from tests.test_annunci_api import elenco as elenco_annunci
from tests.test_messaggi_api import (  # noqa: F401
    base,
    chat,
    corpi,
    elenco,
    leggi,
    mia,
    mie,
    rientro,
    scrive,
    trasferito,
    ufficio,
)
from tests.test_sincronizzazione_api import invia
from tests.variazioni_ambiente import ambiente, az  # noqa: F401

pytestmark = pytest.mark.db
MIEI_FILE = "/api/v1/me/files"
CHIAVE = file_comunicazioni.CH_ALLEGATI


class Deposito(ArchivioMemoria):
    """Con `fermo` non risponde a nulla."""

    fermo = False

    def metti(self, bucket: str, chiave: str, dati: bytes) -> None:
        if self.fermo:
            raise ConnectionError("fermo")
        super().metti(bucket, chiave, dati)

    def leggi(self, bucket: str, chiave: str) -> bytes:
        if self.fermo:
            raise ConnectionError("fermo")
        if (bucket, chiave) not in self.oggetti:
            raise al.OggettoMancante(bucket)
        return super().leggi(bucket, chiave)


@pytest.fixture
def deposito() -> Deposito:
    return Deposito()


@pytest.fixture
def scanner() -> ScannerFinto:
    return ScannerFinto()


@pytest.fixture
def amb(owner_dsn: str, app_dsn: str, deposito: Deposito, scanner: ScannerFinto) -> Iterator[Amb]:
    with ambiente(owner_dsn, app_dsn, al.Allegati(app_dsn, deposito, scanner, SEGRETO)) as x:
        yield x


def carica(
    amb: Amb,
    b: SimpleNamespace,
    u: SimpleNamespace,
    dati: bytes = PDF,
    nome: str = "foglio.pdf",
    tipo: str = ff.PDF,
    i: str | None = None,
) -> Any:
    """Dall'ufficio, o dal telefono se `u` e un operatore."""
    dove = MIEI_FILE if hasattr(u, "op") else amb.s(b.az, b.m.sede, "files")
    return amb.client.post(
        dove, params={"client_file_id": i or str(uuid.uuid4())}, content=dati,
        headers={**u.h, "Content-Type": tipo, "X-HCM-File-Name": quote(nome)},
    )  # fmt: skip


def controlla(amb: Amb, b: SimpleNamespace, u: SimpleNamespace, i: str) -> Any:
    dove = MIEI_FILE if hasattr(u, "op") else amb.s(b.az, b.m.sede, "files")
    return amb.client.post(f"{dove}/{i}/check", headers=u.h)


def apri(amb: Amb, b: SimpleNamespace, u: SimpleNamespace, i: str) -> Any:
    dove = MIEI_FILE if hasattr(u, "op") else amb.s(b.az, b.m.sede, "files")
    return amb.client.get(f"{dove}/{i}/content", headers=u.h)


def pronto(amb: Amb, b: SimpleNamespace, u: SimpleNamespace, *a: Any, **x: Any) -> str:
    r = ok(carica(amb, b, u, *a, **x))
    assert r["state"] == "pronto"
    return str(r["client_file_id"])


def con_file(sede: Any, testo: str, *file: str, a: Any = None, **x: Any) -> dict[str, Any]:
    c = chat(sede, testo, a)
    c["payload"] |= {"attachments": ",".join(file), **x}
    return c


# --- dal telefono all'ufficio ------------------------------------------------------------------------------------------


def test_ca_cht_003_un_pdf_dal_telefono_arriva_e_lo_apre_solo_chi_puo_leggere(
    amb: Amb, base: SimpleNamespace, deposito: Deposito, caplog: Any, capsys: Any
) -> None:
    b, s = base, base.m.sede
    i = str(uuid.uuid4())
    c = con_file(s, "", i)
    capsys.readouterr()
    with caplog.at_level(logging.DEBUG):
        # il messaggio arriva prima del file: aspetta, senza errore e senza fermare gli altri
        altro = chat(s, "secondo")
        assert invia(amb, b.p, c, altro) == [("dependency_pending", "allegato_non_pronto"), ("applied", None)]
        assert codice(controlla(amb, b, b.p, i), 404)
        x = ok(carica(amb, b, b.p, nome="Referto NOMERISERVATO è.pdf", i=i))
        assert (x["state"], x["name"], x["size_bytes"]) == ("pronto", "Referto NOMERISERVATO è.pdf", len(PDF))
        assert ok(controlla(amb, b, b.p, i)) == x
        assert invia(amb, b.p, c) == [("applied", None)]
        assert invia(amb, b.p, c) == [("duplicate", None)]  # risposta persa: nessun secondo messaggio
    assert "NOMERISERVATO" not in caplog.text + capsys.readouterr().out
    [conv] = elenco(amb, b.m, b.anna)["items"]
    assert (conv["last_message"]["preview"], conv["last_message"]["attachment_count"]) == ("", 1)
    m = ok(leggi(amb, b.m, b.anna, conv["id"]))["items"][-1]
    [f] = m["attachments"]
    assert (m["body"], f["name"], f["media_type"], f["client_file_id"]) == ("", x["name"], ff.PDF, None)
    mio = ok(mia(amb, b.p, conv["id"]))["items"][-1]
    assert mio["attachments"][0]["client_file_id"] == i
    assert mie(amb, b.p)["items"][0]["last_message"]["attachment_count"] == 1
    for u in (b.anna, b.bruno, b.p):
        r = apri(amb, b, u, f["id"])
        assert r.status_code == 200 and r.content == PDF
        assert r.headers["content-type"] == ff.PDF and r.headers["cache-control"] == "no-store"
        assert r.headers["content-disposition"].startswith("attachment; filename*=UTF-8''Referto%20")
        assert (
            r.headers["x-content-type-options"] == "nosniff"
            and "sandbox" in r.headers["content-security-policy"]
        )
    # l'altro operatore, un'altra azienda e chi non e entrato
    assert codice(apri(amb, b, b.q, f["id"]), 404)
    straniera = azienda_nuova(amb.owner)
    _, h = amb.utente(straniera, "amministrativo", [straniera.s1])
    amb.sede(h, straniera.s1)
    assert (
        amb.client.get(amb.s(straniera, straniera.s1, "files", f["id"], "content"), headers=h).status_code
        == 404
    )
    assert amb.client.get(f"{MIEI_FILE}/{f['id']}/content").status_code == 401
    assert deposito.in_bucket(al.QUARANTENA) == set()
    tracce = amb.righe(b.az, "SELECT row_to_json(e)::text FROM security_audit_event e")
    assert tracce and all("NOMERISERVATO" not in t for (t,) in tracce)


def test_ca_cht_003_individuale_e_cambio_di_sede(amb: Amb, base: SimpleNamespace) -> None:
    b = base
    f = pronto(amb, b, b.p)
    assert invia(amb, b.p, con_file(b.m.sede, "solo a te", f, a=b.anna.id)) == [("applied", None)]
    [conv] = mie(amb, b.p)["items"]
    i = ok(mia(amb, b.p, conv["id"]))["items"][0]["attachments"][0]["id"]
    assert apri(amb, b, b.anna, i).status_code == 200
    assert codice(apri(amb, b, b.bruno, i), 404)
    assert codice(apri(amb, b, SimpleNamespace(h=b.m.h), i), 404)  # nemmeno la Direzione
    trasferito(amb, b, "09:00", "12:00")
    rientro(amb, b, "09:30")
    assert codice(apri(amb, b, b.p, i), 404)  # lavora altrove
    rientro(amb, b, "12:30")
    assert apri(amb, b, b.p, i).status_code == 200


def test_ca_cht_010_annuncio_con_allegati(amb: Amb, base: SimpleNamespace) -> None:
    b = base
    due = [pronto(amb, b, b.anna), pronto(amb, b, b.anna, office(), "turni.docx", ff.WORD)]
    c = str(uuid.uuid4())
    v = ok(pubblica(amb, b.m, b.anna, attachments=due, client_announcement_id=c))
    assert [f["name"] for f in v["attachments"]] == ["foglio.pdf", "turni.docx"]
    assert ok(pubblica(amb, b.m, b.anna, attachments=due, client_announcement_id=c))["id"] == v["id"]
    assert (
        codice(pubblica(amb, b.m, b.anna, attachments=due[::-1], client_announcement_id=c))
        == "evento_duplicato"
    )
    [a] = miei(amb, b.q)["items"]
    assert a["attachments"] == v["attachments"]
    assert ok(amb.client.get(f"{MIEI}/{a['id']}", headers=b.q.h))["attachments"] == v["attachments"]
    i = v["attachments"][0]["id"]
    assert apri(amb, b, b.q, i).content == PDF
    assert elenco_annunci(amb, b.m, b.bruno)["items"][0]["attachments"] == v["attachments"]
    # archiviato si legge ancora; senza il permesso di leggere gli annunci no
    ok(archivia(amb, b.m, b.anna, v["id"]))
    assert apri(amb, b, b.q, i).status_code == 200
    amb.nega(b.az, b.q.id, b.m.d, annunci.CH_LEGGI, b.m.sede)
    assert codice(apri(amb, b, b.q, i), 404)


# --- rifiuti ------------------------------------------------------------------------------------------------------------


def test_ca_cht_003_formati_e_dimensioni_non_ammessi(
    amb: Amb, base: SimpleNamespace, deposito: Deposito
) -> None:
    b = base
    casi = (
        ((b"MZ programma", "foglio.pdf", ff.PDF), ff.E_TIPO),
        ((PDF, "foglio.html", "text/html"), ff.E_TIPO),
        ((b"", "foglio.pdf", ff.PDF), ff.E_VUOTO),
        ((PDF + b"x" * ff.MAX_BYTE, "foglio.pdf", ff.PDF), ff.E_GRANDE),
        ((office(altre={"word/vbaProject.bin": b"x"}), "a.docx", ff.WORD), ff.E_MACRO),
        ((PDF, "...", ff.PDF), ff.E_NOME),
    )
    for u in (b.anna, b.p):
        for argomenti, atteso in casi:
            assert codice(carica(amb, b, u, *argomenti), 422) == atteso
        r = amb.client.post(MIEI_FILE, params={"client_file_id": str(uuid.uuid4())}, content=PDF, headers={**b.p.h, "Content-Type": ff.PDF, "X-HCM-File-Name": "%ff.pdf"})  # fmt: skip
        assert codice(r, 422) == ff.E_NOME
    assert deposito.oggetti == {}
    assert amb.righe(b.az, "SELECT count(*) FROM communication_file") == [(0,)]


def test_dalla_foto_arrivata_e_sparita_la_posizione(
    amb: Amb, base: SimpleNamespace, deposito: Deposito
) -> None:
    b = base
    f = pronto(amb, b, b.p, jpeg(), "IMG_1.JPG", ff.JPEG)
    assert invia(amb, b.p, con_file(b.m.sede, "ecco", f)) == [("applied", None)]
    assert all(SEGRETO_FOTO not in d for d in deposito.oggetti.values())
    # ripetere l'invio della stessa foto si riconosce, anche dopo averla mandata
    assert ok(carica(amb, b, b.p, jpeg(), "IMG_1.JPG", ff.JPEG, f))["state"] == "pronto"
    assert codice(carica(amb, b, b.p, jpeg(3), "IMG_1.JPG", ff.JPEG, f)) == "evento_duplicato"


def test_sv_21_un_file_infetto_resta_fuori(amb: Amb, base: SimpleNamespace, deposito: Deposito) -> None:
    b = base
    for u in (b.p, b.anna):
        i = str(uuid.uuid4())
        assert ok(carica(amb, b, u, EICAR, i=i))["state"] == "rifiutato"
        assert ok(controlla(amb, b, u, i))["state"] == "rifiutato"
        if u is b.p:
            assert invia(amb, u, con_file(b.m.sede, "guarda", i)) == [("rejected", "allegato_rifiutato")]
        else:
            assert (
                codice(scrive(amb, b.m, u, str(b.p.op), "guarda", attachments=[i]), 422)
                == "allegato_rifiutato"
            )
            assert codice(pubblica(amb, b.m, u, attachments=[i]), 422) == "allegato_rifiutato"
        [(file,)] = amb.righe(b.az, "SELECT id FROM communication_file WHERE client_file_id = %s", i)
        assert codice(apri(amb, b, u, str(file)), 404)
    assert deposito.in_bucket(al.ALLEGATI) == set()
    assert amb.righe(b.az, "SELECT count(*) FROM chat_message") == [(0,)]


def test_un_file_caricato_e_non_mandato_non_lo_apre_nessuno(amb: Amb, base: SimpleNamespace) -> None:
    b = base
    i = pronto(amb, b, b.anna)
    [(file,)] = amb.righe(b.az, "SELECT id FROM communication_file WHERE client_file_id = %s", i)
    for u in (b.anna, b.bruno, b.p):
        assert codice(apri(amb, b, u, str(file)), 404)
    # e nessun altro lo puo mandare o controllare al posto suo
    assert codice(scrive(amb, b.m, b.bruno, str(b.p.op), "x", attachments=[i])) == "allegato_non_pronto"
    assert controlla(amb, b, b.bruno, i).status_code == 404


def test_antivirus_o_archivio_fermi(
    amb: Amb, base: SimpleNamespace, deposito: Deposito, scanner: ScannerFinto
) -> None:
    b, i = base, str(uuid.uuid4())
    c = con_file(b.m.sede, "x", i)
    scanner.giu = True
    assert ok(carica(amb, b, b.p, i=i))["state"] == "in_verifica"
    assert ok(controlla(amb, b, b.p, i))["state"] == "in_verifica"
    assert invia(amb, b.p, c) == [("dependency_pending", "allegato_non_pronto")]
    assert codice(scrive(amb, b.m, b.anna, str(b.p.op), "x", attachments=[i])) == "allegato_non_pronto"
    scanner.giu = False
    assert ok(controlla(amb, b, b.p, i))["state"] == "pronto"
    assert invia(amb, b.p, c) == [("applied", None)]
    # archivio fermo: niente resta mandabile, il secondo tentativo rimette il contenuto
    j = str(uuid.uuid4())
    deposito.fermo = True
    assert carica(amb, b, b.p, i=j).status_code == 503
    assert controlla(amb, b, b.p, j).status_code == 503  # non si sa: non si dice che manca
    deposito.fermo = False
    assert controlla(amb, b, b.p, j).status_code == 404  # mai arrivato: va mandato
    assert ok(carica(amb, b, b.p, i=j))["state"] == "pronto"
    [conv] = mie(amb, b.p)["items"]
    f = ok(mia(amb, b.p, conv["id"]))["items"][0]["attachments"][0]["id"]
    deposito.fermo = True
    assert apri(amb, b, b.anna, f).status_code == 503
    deposito.fermo = False
    chiave = (al.ALLEGATI, f"{b.az.id}/{f}")
    deposito.oggetti[chiave] = b"altro"
    assert apri(amb, b, b.anna, f).status_code == 503  # contenuto cambiato nell'archivio: non si serve


def test_senza_permesso(amb: Amb, base: SimpleNamespace) -> None:
    b = base
    f, g = pronto(amb, b, b.anna), pronto(amb, b, b.p)
    v = ok(pubblica(amb, b.m, b.anna, attachments=[f]))["attachments"][0]["id"]
    assert elenco(amb, b.m, b.anna)["can_attach"] and mie(amb, b.p)["can_attach"]
    assert elenco_annunci(amb, b.m, b.anna)["can_attach"] and miei(amb, b.p)["can_attach"]
    for u in (b.anna, b.p):
        amb.nega(b.az, u.id, b.m.d, CHIAVE, b.m.sede)
    assert not elenco(amb, b.m, b.anna)["can_attach"] and not mie(amb, b.p)["can_attach"]
    assert not elenco_annunci(amb, b.m, b.anna)["can_attach"] and not miei(amb, b.p)["can_attach"]
    for u in (b.anna, b.p):
        assert carica(amb, b, u).status_code == 403
        assert carica(amb, b, u, b"non valido").status_code == 403  # prima il permesso, poi il contenuto
        assert controlla(amb, b, u, g).status_code == 403
        assert apri(amb, b, u, v).status_code == 403
    assert invia(amb, b.p, con_file(b.m.sede, "x", g)) == [("rejected", "permesso_negato")]
    assert invia(amb, b.p, chat(b.m.sede, "senza file")) == [("applied", None)]
    # un ruolo non usa le rotte dell'altro
    assert amb.client.post(f"{MIEI_FILE}/{f}/check", headers=b.bruno.h).status_code == 403
    assert amb.client.post(f"{amb.s(b.az, b.m.sede, 'files')}/{g}/check", headers=b.p.h).status_code in (
        403,
        404,
    )


# --- forma del messaggio ------------------------------------------------------------------------------------------------


def test_testo_e_allegati(amb: Amb, base: SimpleNamespace) -> None:
    b, s, op = base, base.m.sede, str(base.p.op)
    file = [pronto(amb, b, b.p) for _ in range(6)]
    storti = (
        con_file(s, ""), con_file(s, "x", "non-un-id"), con_file(s, "x", file[0], file[0]), con_file(s, "x", *file),
        con_file(s, "", file[0], urgent="true"),  # un urgente si capisce senza aprire un file
    )  # fmt: skip
    for storto in storti:
        assert invia(amb, b.p, storto)[0][0] == "rejected"
    assert invia(amb, b.p, con_file(s, "urgente", file[0], urgent="true")) == [("applied", None)]
    assert invia(amb, b.p, con_file(s, "", *file[1:])) == [("applied", None)]
    assert invia(amb, b.p, con_file(s, "di nuovo", file[1])) == [("rejected", "allegato_gia_usato")]
    for corpo in ("", "  "):
        assert scrive(amb, b.m, b.anna, op, corpo, attachments=[]).status_code == 422
    g = pronto(amb, b, b.anna)
    c = str(uuid.uuid4())
    m = ok(scrive(amb, b.m, b.anna, op, " ", attachments=[g], client_message_id=c))["message"]
    assert m["body"] == "" and m["attachments"][0]["client_file_id"] == g
    assert (
        ok(scrive(amb, b.m, b.anna, op, "", attachments=[g], client_message_id=c))["message"]["id"] == m["id"]
    )
    assert codice(scrive(amb, b.m, b.anna, op, "x", client_message_id=c)) == "evento_duplicato"
    assert codice(pubblica(amb, b.m, b.anna, attachments=[g])) == "allegato_gia_usato"


def test_un_file_di_un_altra_sede_non_si_manda(amb: Amb, base: SimpleNamespace) -> None:
    b = base
    due = ufficio(amb, b.m, sedi=[b.az.s2, b.az.s1])
    r = amb.client.post(
        amb.s(b.az, b.az.s2, "files"), params={"client_file_id": (i := str(uuid.uuid4()))}, content=PDF,
        headers={**due.h, "Content-Type": ff.PDF, "X-HCM-File-Name": "a.pdf"},
    )  # fmt: skip
    assert ok(r)["state"] == "pronto"
    amb.sede(due.h, b.az.s1)
    assert codice(scrive(amb, b.m, due, str(b.p.op), "x", attachments=[i]), 422) == "allegato_rifiutato"


# --- ripetizioni, limiti, pulizia -----------------------------------------------------------------------------------------


def test_invii_insieme_dello_stesso_file(amb: Amb, base: SimpleNamespace, deposito: Deposito) -> None:
    b, i = base, str(uuid.uuid4())
    with ThreadPoolExecutor(4) as pool:
        esiti = list(pool.map(lambda _: carica(amb, b, b.p, i=i), range(4)))
    assert [r.status_code for r in esiti] == [200] * 4 and {r.json()["state"] for r in esiti} == {"pronto"}
    assert amb.righe(b.az, "SELECT count(*) FROM communication_file") == [(1,)]
    assert len(deposito.in_bucket(al.ALLEGATI)) == 1 and not deposito.in_bucket(al.QUARANTENA)


def test_tolto_mentre_lo_si_controlla(amb: Amb, base: SimpleNamespace, monkeypatch: Any) -> None:
    b, i = base, str(uuid.uuid4())
    monkeypatch.setattr(al.Allegati, "scansiona", lambda *_: "in_quarantena")
    assert ok(carica(amb, b, b.p, i=i))["state"] == "in_verifica"
    monkeypatch.setattr(al.Allegati, "scansiona", lambda *_: "rimosso")
    assert controlla(amb, b, b.p, i).status_code == 404  # va mandato di nuovo: non e un virus


def test_troppi_file_mai_mandati(amb: Amb, base: SimpleNamespace, monkeypatch: Any) -> None:
    b = base
    monkeypatch.setattr(allegati_messaggi, "IN_ATTESA_MASSIMI", 2)
    f, _ = pronto(amb, b, b.p), pronto(amb, b, b.p)
    assert codice(carica(amb, b, b.p)) == "troppi_file_in_attesa"
    pronto(amb, b, b.q)  # il limite e per persona
    assert ok(carica(amb, b, b.p, i=f))["state"] == "pronto"  # ripetere non conta
    assert invia(amb, b.p, con_file(b.m.sede, "x", f)) == [("applied", None)]
    pronto(amb, b, b.p)


def test_i_propri_file_scaduti_non_bloccano(
    amb: Amb, base: SimpleNamespace, deposito: Deposito, monkeypatch: Any
) -> None:
    b = base
    monkeypatch.setattr(allegati_messaggi, "IN_ATTESA_MASSIMI", 2)
    pronto(amb, b, b.p), pronto(amb, b, b.p)
    assert codice(carica(amb, b, b.p)) == "troppi_file_in_attesa"
    amb.banco.avanza(hours=25)
    nome = amb.righe(b.az, "SELECT username_normalized FROM account WHERE id = %s", b.p.id)[0][0]
    b.p.h = amb.accesso(b.az, nome)
    nuovo = pronto(amb, b, b.p)  # nessun altro ha caricato niente nel frattempo
    assert amb.righe(b.az, "SELECT client_file_id::text FROM communication_file") == [(nuovo,)]
    assert len(deposito.oggetti) == 1


def test_dopo_un_giorno_un_file_mai_mandato_si_cancella(
    amb: Amb, base: SimpleNamespace, deposito: Deposito
) -> None:
    b = base
    mandato, solo, infetto = pronto(amb, b, b.p), pronto(amb, b, b.q), str(uuid.uuid4())
    ok(carica(amb, b, b.p, EICAR, i=infetto))
    assert invia(amb, b.p, con_file(b.m.sede, "x", mandato)) == [("applied", None)]
    amb.banco.avanza(hours=25)
    for u in (b.p, b.q, b.anna):
        nome = amb.righe(b.az, "SELECT username_normalized FROM account WHERE id = %s", u.id)[0][0]
        u.h = amb.accesso(b.az, nome)
    amb.sede(b.anna.h, b.m.sede)
    deposito.guasto = True  # l'archivio non risponde: si riprova la volta dopo
    recente = pronto(amb, b, b.anna)
    assert amb.righe(b.az, "SELECT client_file_id::text FROM communication_file ORDER BY 1") == sorted(
        [(mandato,), (recente,)]
    )
    deposito.guasto = False
    assert len(deposito.oggetti) == 5
    altro = pronto(amb, b, b.anna)
    assert len(deposito.in_bucket(al.ALLEGATI)) == 3 and controlla(amb, b, b.q, solo).status_code == 404
    assert ok(controlla(amb, b, b.anna, altro))["state"] == "pronto"
    [conv] = elenco(amb, b.m, b.anna)["items"]
    f = ok(leggi(amb, b.m, b.anna, conv["id"]))["items"][0]["attachments"][0]["id"]
    assert apri(amb, b, b.anna, f).status_code == 200  # quello mandato resta
