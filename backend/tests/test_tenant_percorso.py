"""Tenant nel percorso (DEC-31, HCM-08 API-002): confronto con l'identita prima di ogni accesso al DB.

- Dinamico: ogni rotta di `app.routes` con `{tenant_id}`, identita dell'azienda A e percorso dell'azienda B,
  per ogni metodo: 404 problem+json con corpo identico, nessun effetto sul DB di B, audit negato.
- Nessuna query: sul mismatch il motore non vede ne connessioni ne istruzioni (contatore sugli eventi).
- Architetturale (AST su main.py): `tenant_id` del percorso e letto da una sola dipendenza, che lo confronta
  con
  l'identita e restituisce la sola `Sessione`; non arriva mai a contesto, servizi o SQL.
Dati sintetici.
"""

from __future__ import annotations

import ast
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.routing import APIRoute
from sqlalchemy import event

from hcm_backend import identita
from tests.account_ambiente import Azienda, Env, righe, senza_correlazione

D, O = identita.DIREZIONE, identita.OPERATORE  # noqa: E741
MAIN = Path(__file__).resolve().parents[1] / "src" / "hcm_backend" / "main.py"
CORPI: dict[str, Callable[[Azienda], Any]] = {
    "account_crea": lambda b: {
        "username": "abc",
        "display_name": "x",
        "role_code": O,
        "site_ids": [str(b.s1)],
    },
    "account_modifica": lambda b: {"display_name": "x"},
    "account_sospendi": lambda b: {"reason_code": "prova"},
    "account_disattiva": lambda b: {"reason_code": "prova"},
}


@pytest.fixture(autouse=True)
def pulizia(env: Env) -> None:
    env.audit.eventi.clear()


def rotte_tenant(env: Env) -> list[APIRoute]:
    rotte = [r for r in env.client.app.routes if isinstance(r, APIRoute) and "{tenant_id}" in r.path]  # type: ignore[attr-defined]
    assert len(rotte) >= 7, "il test non e vuoto: tutte le rotte degli account"
    return rotte


def istantanea(env: Env, az: Azienda) -> list[Any]:
    sql = (
        "SELECT 'a', id::text, status, version::text, auth_revision::text FROM account UNION ALL "
        "SELECT 's', account_id::text, site_id::text, coalesce(revoked_at::text, ''), '' "
        "FROM account_site_scope "
        "UNION ALL SELECT 'e', account_id::text, to_status, '', '' FROM account_status_event "
        "UNION ALL SELECT 'c', account_id::text, password_hash, '', '' FROM credential ORDER BY 1, 2, 3, 4"
    )
    return righe(env.owner, az, sql)


def richieste(
    env: Env, a: Azienda, b: Azienda, bersaglio: uuid.UUID, intestazioni: dict[str, str]
) -> list[Any]:
    """Una risposta per ogni metodo di ogni rotta, con l'identita di A e il percorso di B."""
    risposte = []
    for rotta in rotte_tenant(env):
        for metodo in sorted((rotta.methods or set()) - {"HEAD", "OPTIONS"}):
            url = rotta.path.replace("{tenant_id}", str(b.id)).replace("{account_id}", str(bersaglio))
            costruisci = CORPI.get(rotta.operation_id or "")
            corpo = costruisci(b) if costruisci else None
            risposte.append(
                (
                    rotta.operation_id,
                    env.client.request(metodo, url, headers={**intestazioni, "If-Match": '"1"'}, json=corpo),
                )
            )
    return risposte


def test_dinamico_ogni_rotta_con_il_tenant_di_un_altro_e_404_uniforme_senza_effetti(env: Env) -> None:
    a, b = env.azienda(), env.azienda()
    _, h = env.utente(a, D)
    bersaglio, _ = env.utente(b, O)
    prima = istantanea(env, b)
    assert prima, "l'azienda B ha dati da proteggere"
    risposte = richieste(env, a, b, bersaglio, h)
    assert len(risposte) >= 7
    corpi = []
    for operazione, r in risposte:
        assert r.status_code == 404, (operazione, r.status_code, r.text)
        assert r.headers["content-type"] == "application/problem+json"
        corpi.append(senza_correlazione(r.json()))
    assert all(c == corpi[0] for c in corpi) and corpi[0]["code"] == "risorsa_non_disponibile"
    assert istantanea(env, b) == prima, "nessun effetto sul database dell'altra azienda"
    negati = [e for e in env.audit.eventi if e.reason_code == "tenant_diverso"]
    assert len(negati) == len(risposte) and all(
        e.outcome == "negato" and e.target_ref is None for e in negati
    )
    # m5: l'azienda dell'evento e quella dell'identita (A), mai quella del percorso (B).
    assert all(e.tenant_ref == a.id != b.id for e in negati)
    azioni = {e.action_code for e in negati}
    assert {
        f"account.{x}" for x in ("list", "create", "read", "update", "suspend", "reactivate", "deactivate")
    } <= azioni
    # Controllo positivo: con il proprio tenant la stessa identita ottiene risposte vere.
    ok = env.client.get(env.url(a), headers=h)
    assert ok.status_code == 200


# Atteso RAFFORZATO da W-SEC-009 (prima: nessuna query e nessuna connessione sul mismatch). Ora il mismatch
# scrive la prova: l'unica attivita ammessa sul database e quella dell'audit, con contesto = tenant
# dell'IDENTITA. Niente letto di B, niente altra tabella, nessun valore di B in alcun parametro.
AMMESSE = (
    "SELECT set_config('hcm.tenant_id'",
    "SELECT current_setting('hcm.tenant_id'",
    "INSERT INTO security_audit_event",
    "INSERT INTO security_alert",
    "SELECT count(*) FROM security_audit_event",
)


def test_sul_mismatch_solo_l_audit_nel_tenant_dell_identita_e_niente_dell_altra_azienda(env: Env) -> None:
    a, b = env.azienda(), env.azienda()
    _, h = env.utente(a, D)
    bersaglio, _ = env.utente(b, O)
    sync_engine = env.client.app.state.engine.sync_engine  # type: ignore[attr-defined]
    istruzioni: list[tuple[str, str]] = []
    connessioni = {"n": 0}

    def query(conn: Any, cursor: Any, statement: str, parameters: Any, *_: Any) -> None:
        istruzioni.append((statement, repr(parameters)))

    def connessione(*_: Any) -> None:
        connessioni["n"] += 1

    event.listen(sync_engine, "before_cursor_execute", query)
    event.listen(sync_engine.pool, "checkout", connessione)
    try:
        risposte = richieste(env, a, b, bersaglio, h)
        assert all(r.status_code == 404 for _, r in risposte)
        mismatch = list(istruzioni)
        assert mismatch and connessioni["n"] > 0, "il contatore conta (e l'audit usa il database)"
        for statement, parametri in mismatch:
            assert statement.startswith(AMMESSE), f"istruzione non ammessa sul mismatch: {statement[:80]}"
            assert str(b.id) not in parametri and b.id.hex not in parametri, "nulla dell'altra azienda"
            assert str(bersaglio) not in parametri, "nemmeno l'id del bersaglio indicato nel percorso"
        scritture = [p for st, p in mismatch if st.startswith("INSERT INTO security_audit_event")]
        assert len(scritture) == len(risposte), "una prova per ogni richiesta respinta"
        assert all(str(a.id) in p for p in scritture), "il tenant dell'evento e quello dell'identita"
        contesti = [p for st, p in mismatch if st.startswith("SELECT set_config")]
        assert contesti and all(str(a.id) in p for p in contesti), "contesto RLS = identita, mai il percorso"
        mismatch_n = len(mismatch)
        assert env.client.get(env.url(a), headers=h).status_code == 200  # controllo positivo
        assert len(istruzioni) > mismatch_n + 1, "con il proprio tenant il database si legge davvero"
    finally:
        event.remove(sync_engine, "before_cursor_execute", query)
        event.remove(sync_engine.pool, "checkout", connessione)
    # La prova sta nel registro dell'identita (A) e l'altra azienda (B) non ha nulla di nuovo.
    ra = righe(env.owner, a, "SELECT count(*) FROM security_audit_event WHERE reason_code = 'tenant_diverso'")
    rb = righe(env.owner, b, "SELECT count(*) FROM security_audit_event")
    assert ra[0][0] == len(risposte) and rb[0][0] == 0


CONTROLLI_DI_RUOLO = frozenset(
    {
        "solo_direzione_consulta",
        "solo_direzione_risolve",
        "solo_storico_consultabile",
        "solo_rettifica_consentita",
        "solo_direzione_statistiche",  # W-REP-001
        "solo_direzione_tariffe",  # W-REP-005
    }
)


def test_ogni_rotta_con_tenant_usa_la_dipendenza_unica(env: Env) -> None:
    for rotta in rotte_tenant(env):
        dipendenze = [d for d in rotta.dependant.dependencies if d.call is not None]
        nomi = [d.call.__name__ for d in dipendenze if d.call is not None]
        # W-SEC-009: le rotte di sicurezza hanno in piu un controllo di ruolo (403 prima della validazione dei
        # parametri); il controllo non legge il percorso e usa a sua volta SOLO `sessione_tenant`.
        # W-CFG-002: le rotte di sede (`/sites/{site_id}/...`) hanno l'unica dipendenza `sessione_sede`, che
        # a sua volta dipende SOLO da `sessione_tenant` (provato in test_sede_architettura.py).
        assert nomi in (
            ["sessione_tenant"],
            [*CONTROLLI_DI_RUOLO.intersection(nomi), "sessione_tenant"],
            ["sessione_sede"],
        ), (
            rotta.path,
            nomi,
        )
        for d in dipendenze:
            if d.call is not None and d.call.__name__ == "sessione_sede":
                assert [x.call.__name__ for x in d.dependencies if x.call is not None] == ["sessione_tenant"]
                assert "{site_id}" in rotta.path, rotta.path
        for d in dipendenze:
            if d.call is not None and d.call.__name__ in CONTROLLI_DI_RUOLO:
                interne = [x.call.__name__ for x in d.dependencies if x.call is not None]
                assert interne == ["sessione_tenant"], (rotta.path, interne)
                assert not d.path_params, rotta.path
                # il controllo non legge query, header ne corpo: solo il confronto del tenant
                assert not d.query_params and not d.header_params and not d.body_params, rotta.path
                assert not d.cookie_params, rotta.path
        # Nessun parametro del gestore e chiamato tenant_id: solo la dipendenza lo dichiara.
        propri = {p.name for p in rotta.dependant.path_params}
        assert "tenant_id" not in propri, rotta.path


def test_architettura_tenant_id_del_percorso_solo_nel_confronto() -> None:
    """AST su main.py: ogni uso di `tenant_id` sta nella dipendenza `sessione_tenant`, dentro un confronto."""
    albero = ast.parse(MAIN.read_text(encoding="utf-8"))
    padri: dict[ast.AST, ast.AST] = {}
    for nodo in ast.walk(albero):
        for figlio in ast.iter_child_nodes(nodo):
            padri[figlio] = nodo

    def funzione(nodo: ast.AST) -> str | None:
        while nodo in padri:
            nodo = padri[nodo]
            if isinstance(nodo, ast.FunctionDef | ast.AsyncFunctionDef):
                return nodo.name
        return None

    def in_confronto(nodo: ast.AST) -> bool:
        while nodo in padri:
            nodo = padri[nodo]
            if isinstance(nodo, ast.Compare):
                return True
            if isinstance(nodo, ast.stmt):
                return False
        return False

    usi = 0
    for nodo in ast.walk(albero):
        if isinstance(nodo, ast.arg) and nodo.arg == "tenant_id":
            assert funzione(nodo) == "sessione_tenant", (
                f"riga {nodo.lineno}: parametro tenant_id fuori dalla dipendenza"
            )
            usi += 1
        if isinstance(nodo, ast.Name) and nodo.id == "tenant_id":
            assert funzione(nodo) == "sessione_tenant", (
                f"riga {nodo.lineno}: tenant_id usato fuori dalla dipendenza"
            )
            assert in_confronto(nodo), f"riga {nodo.lineno}: tenant_id non e solo confrontato"
            usi += 1
    assert usi == 2, "un parametro e un confronto"
    # Il valore del percorso non arriva a contesto, servizi o SQL: nessun uso di `.tenant_id` come argomento
    # di `contesto.*` e nessuna stringa SQL in main.py.
    testo = MAIN.read_text(encoding="utf-8")
    assert "set_config" not in testo and "SELECT " not in testo
    for nodo in ast.walk(albero):
        if (
            isinstance(nodo, ast.Call)
            and isinstance(nodo.func, ast.Attribute)
            and isinstance(nodo.func.value, ast.Name)
            and nodo.func.value.id == "contesto"
        ):
            for arg in ast.walk(nodo):
                assert not (isinstance(arg, ast.Name) and arg.id == "tenant_id")
