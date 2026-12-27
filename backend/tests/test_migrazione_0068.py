"""Migrazione 0068: file allegati a messaggi e annunci (W-CHT-003, W-CHT-010; DEC-181…184; DoR M09 §7). Un allegato e un file pulito
dello stesso autore e della stessa sede; quanti sono si dice alla nascita e dopo non cambia. Ruolo applicativo, dati SINTETICI."""

# ruff: noqa: E501, F811, S608 (SQL lungo nei test; fixture importate)
from __future__ import annotations

import uuid
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import azienda_nuova, inserisci
from tests.test_migrazione_0049 import _pulisci, uno, versione
from tests.test_migrazione_0059 import PARTENZA, Caso, schema  # noqa: F401
from tests.test_migrazione_0063 import scrivi
from tests.test_migrazione_0065 import FERMO, RIFIUTO, _riga, conversazione, messaggio
from tests.test_migrazione_0067 import annuncio
from tests.versione_testa import VERSIONE_TESTA
from tests.visite_ambiente import come

pytestmark = pytest.mark.db
TABELLE = ("communication_file", "communication_attachment")


def file(dsn: str, k: Caso, stato: str = "pulito", **x: Any) -> uuid.UUID:
    i = uuid.uuid4()
    scrivi(
        dsn, k, "INSERT INTO tec_allegato (id, tenant_id, tipo_mime, dimensione, sha256, stato) VALUES (%s, %s, 'application/pdf', 10, 'x', %s)",
        i, k.m.az.id, stato,
    )  # fmt: skip
    _riga(dsn, k, "communication_file", {
        "id": i, "tenant_id": k.m.az.id, "site_id": k.m.az.s1, "author_account_id": k.m.ua, "client_file_id": uuid.uuid4(),
        "original_name": "foglio.pdf", "media_type": "application/pdf", "size_bytes": 10, "created_at": PARTENZA, **x,
    })  # fmt: skip
    return i


def manda(dsn: str, k: Caso, c: uuid.UUID, quanti: int, *file: uuid.UUID, **x: Any) -> uuid.UUID:
    """Messaggio e allegati nella stessa transazione, come fa il server."""
    i = uuid.uuid4()
    with come(dsn, k.m.az.id) as t:
        t.execute(
            "INSERT INTO chat_message (id, tenant_id, site_id, conversation_id, author_account_id, author_side, body, client_message_id, "
            "written_at, sent_at, attachment_count) VALUES (%s, %s, %s, %s, %s, 'ufficio', %s, gen_random_uuid(), %s, %s, %s)",
            (
                i,
                k.m.az.id,
                k.m.az.s1,
                c,
                x.get("autore", k.m.ua),
                x.get("testo", "ciao"),
                PARTENZA,
                PARTENZA,
                quanti,
            ),
        )
        for n, f in enumerate(file, 1):
            t.execute(
                "INSERT INTO communication_attachment (tenant_id, file_id, message_id, position) VALUES (%s, %s, %s, %s)",
                (k.m.az.id, f, i, n),
            )
        t.commit()
    return i


def test_forma_del_file(schema: str, app_dsn: str) -> None:
    k = Caso(schema, app_dsn)
    altrove = inserisci(schema, k.m.az, "amministrativo", [k.m.az.s2])
    file(app_dsn, k)
    file(app_dsn, k, author_account_id=k.conti[0])
    storti: tuple[dict[str, Any], ...] = (
        {"original_name": ""}, {"original_name": "a/b.pdf"}, {"original_name": "a\nb.pdf"}, {"original_name": "x" * 121},
        {"media_type": "text/html"}, {"media_type": "image/png"}, {"size_bytes": 11}, {"size_bytes": 0},
        {"author_account_id": altrove}, {"site_id": uuid.uuid4()},
    )  # fmt: skip
    for storto in storti:
        with pytest.raises(RIFIUTO):
            file(app_dsn, k, **storto)
    with pytest.raises(RIFIUTO):  # senza contenuto registrato
        file(app_dsn, k, id=uuid.uuid4())
    stesso = uuid.uuid4()
    file(app_dsn, k, client_file_id=stesso)
    with pytest.raises(psycopg.errors.UniqueViolation):
        file(app_dsn, k, client_file_id=stesso)


def test_ca_cht_003_solo_file_puliti_propri_e_della_stessa_sede(schema: str, app_dsn: str) -> None:
    k = Caso(schema, app_dsn)
    c = conversazione(app_dsn, k)
    f = file(app_dsn, k)
    manda(app_dsn, k, c, 1, f, testo="")  # solo il file
    with pytest.raises(psycopg.errors.UniqueViolation):  # gia mandato
        manda(app_dsn, k, c, 1, f)
    collega = inserisci(schema, k.m.az, "amministrativo", [k.m.az.s1])
    due = inserisci(schema, k.m.az, "amministrativo", [k.m.az.s1, k.m.az.s2])
    cattivi = (
        *(file(app_dsn, k, stato) for stato in ("in_quarantena", "infetto", "rimosso")),
        file(app_dsn, k, author_account_id=collega),
    )
    for no in cattivi:
        with pytest.raises(RIFIUTO):
            manda(app_dsn, k, c, 1, no)
    altra_sede = file(app_dsn, k, author_account_id=due, site_id=k.m.az.s2)
    with pytest.raises(RIFIUTO):
        manda(app_dsn, k, c, 1, altra_sede, autore=due)
    x, y = file(app_dsn, k), file(app_dsn, k)
    for quanti, quali in ((2, (x,)), (1, (x, y)), (0, (x,)), (1, ()), (6, ())):
        with pytest.raises(RIFIUTO):
            manda(app_dsn, k, c, quanti, *quali)
    m = manda(app_dsn, k, c, 2, x, y)
    with pytest.raises(RIFIUTO):  # a un messaggio inviato non se ne aggiunge uno
        _riga(app_dsn, k, "communication_attachment", {"tenant_id": k.m.az.id, "file_id": file(app_dsn, k), "message_id": m, "position": 3})  # fmt: skip
    for testo, conto in (("", 0), (" ", 1)):
        with pytest.raises(RIFIUTO):
            manda(app_dsn, k, c, conto, *([file(app_dsn, k)] * conto), testo=testo)


def test_annunci_e_un_solo_posto_per_file(schema: str, app_dsn: str) -> None:
    k = Caso(schema, app_dsn)
    c = conversazione(app_dsn, k)
    m = manda(app_dsn, k, c, 0)
    f = file(app_dsn, k)
    with pytest.raises(RIFIUTO):  # dichiarato e non messo
        annuncio(app_dsn, k, attachment_count=1)
    n = annuncio(app_dsn, k)
    base = {"tenant_id": k.m.az.id, "file_id": f, "position": 1}
    for dove in ({}, {"announcement_id": n}, {"message_id": m, "announcement_id": n}):
        with pytest.raises(RIFIUTO):
            _riga(app_dsn, k, "communication_attachment", {**base, **dove})
    with pytest.raises(FERMO):
        scrivi(app_dsn, k, "UPDATE announcement SET attachment_count = 1")
    with pytest.raises(FERMO):
        scrivi(schema, k, "UPDATE announcement SET attachment_count = 1")


def test_un_file_mandato_non_si_tocca_uno_mai_mandato_si_toglie(schema: str, app_dsn: str) -> None:
    k = Caso(schema, app_dsn)
    c = conversazione(app_dsn, k)
    f, libero = file(app_dsn, k), file(app_dsn, k)
    manda(app_dsn, k, c, 1, f)
    for sql in (
        "UPDATE communication_file SET original_name = 'altro.pdf'", "UPDATE communication_attachment SET position = 2",
        "DELETE FROM communication_attachment", *(f"TRUNCATE {t} CASCADE" for t in TABELLE),
    ):  # fmt: skip
        for dsn in (app_dsn, schema):  # nemmeno il proprietario
            with pytest.raises(FERMO):
                scrivi(dsn, k, sql)
    with pytest.raises(RIFIUTO):
        scrivi(app_dsn, k, "DELETE FROM communication_file WHERE id = %s", f)
    assert scrivi(app_dsn, k, "DELETE FROM communication_file WHERE id = %s", libero) == 1


def test_isolamento_e_ruoli_senza_accesso(schema: str, app_dsn: str) -> None:
    k = Caso(schema, app_dsn)
    manda(app_dsn, k, conversazione(app_dsn, k), 1, file(app_dsn, k))
    altra = azienda_nuova(schema)
    for dsn in (app_dsn, schema):
        for chi in (altra.id, None):
            with come(dsn, chi) as x:
                assert [uno(x, f"SELECT count(*) FROM {t}") for t in TABELLE] == [(0,)] * 2
    with come(app_dsn, altra.id) as x, pytest.raises((psycopg.errors.InsufficientPrivilege, *RIFIUTO)):
        x.execute(
            "INSERT INTO communication_file (id, tenant_id, site_id, author_account_id, client_file_id, original_name, media_type, size_bytes, "
            "created_at) SELECT gen_random_uuid(), %s, %s, %s, gen_random_uuid(), 'a.pdf', 'application/pdf', 10, now()",
            (k.m.az.id, k.m.az.s1, k.m.ua),
        )
    with psycopg.connect(schema) as x:
        altri = x.execute(
            "SELECT grantee, table_name, privilege_type FROM information_schema.role_table_grants WHERE table_name = ANY(%s) "
            "AND grantee IN ('hcm_maintenance', 'hcm_retention', 'hcm_platform', 'PUBLIC')",
            (list(TABELLE),),
        ).fetchall()
    assert altri == []


def test_downgrade_rifiutato_con_file_e_andata_e_ritorno(schema: str, app_dsn: str) -> None:
    _pulisci(schema)
    migrate.run(schema, "downgrade", "0067")
    assert versione(schema) == "0067"
    k = Caso(schema, app_dsn)
    with pytest.raises(RIFIUTO):  # il vincolo di prima e tornato
        messaggio(app_dsn, k, conversazione(app_dsn, k), body="")
    migrate.run(schema, "upgrade", "head")
    file(app_dsn, k)
    with pytest.raises(Exception, match="downgrade 0068 rifiutato"):
        migrate.run(schema, "downgrade", "0067")
    assert versione(schema) == VERSIONE_TESTA
    _pulisci(schema)
