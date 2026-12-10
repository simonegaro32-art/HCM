"""Guardie del gestore piattaforma (W-CFG-001; DEC-31/35/38/40 estese con la sola eccezione DEC-56).

Senza database. Le guardie esistenti (`test_tenant_ast.py`, `test_tenant_percorso.py`,
`test_tenant_login_eccezione.py`, `test_isolamento_cross_tenant.py`) NON sono state indebolite: valgono
invariate anche per `piattaforma.py` e per le rotte `/api/v1/platform/*` (parametro di percorso neutro `id`,
nessun campo d'azienda nei corpi). Qui si aggiunge il vincolo dell'unica eccezione: il contesto RLS dal server
(`contesto.imposta`) compare UNA sola volta in tutto il pacchetto di piattaforma, in `crea_azienda`, sull'id
appena generato con `uuid.uuid4()`; e il codice del GP non nomina mai tabelle d'azienda fuori dagli
inserimenti iniziali. Ogni controllo e provato su frammenti difettosi.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Any

from hcm_backend.config import Settings
from hcm_backend.main import create_app
from tests.test_tenant_login_eccezione import NOME_TENANT, campi_corpo, risolvi

SRC = Path(__file__).resolve().parents[1] / "src" / "hcm_backend"
INSERIMENTI_INIZIALI = {
    "site",
    "account",
    "account_site_scope",
    "credential",  # credenziale temporanea della prima Direzione: INSERT a colonne, senza `auth_cred_crea`
    "account_status_event",
    "security_audit_event",
}
TABELLE_PIATTAFORMA = {
    "platform_identity",
    "platform_credential",
    "platform_totp",
    "platform_session",
    "platform_throttle",
    "platform_audit_event",
    "tenant_status_event",  # W-CFG-009 (DEC-62): eventi di stato dell'azienda, registro di piattaforma
}
LETTURA = TABELLE_PIATTAFORMA | {"tenant"}  # FROM / JOIN
SCRITTURA = TABELLE_PIATTAFORMA | {"tenant"} | INSERIMENTI_INIZIALI  # INSERT INTO
AGGIORNAMENTO = {"platform_totp", "platform_session", "platform_throttle"}  # UPDATE
# W-CFG-009 (DEC-62): l'UNICO UPDATE di `tenant` ammesso al GP e questo, cioe la colonna `status` con stato e
# revisione attesi (controllo di concorrenza): nessun altro campo, nessuna condizione diversa.
UPDATE_TENANT_AMMESSO = re.compile(
    r"\s*UPDATE tenant SET status = :nuovo WHERE id = :t AND status = :da AND access_revision = :v "
    r"RETURNING access_revision\s*"
)
_SQL = re.compile(r"\b(FROM|JOIN|INTO|UPDATE|TABLE)\s+([a-z_]+)", re.IGNORECASE)


def funzione_di(nodo: ast.AST, padri: dict[ast.AST, ast.AST]) -> str | None:
    while nodo in padri:
        nodo = padri[nodo]
        if isinstance(nodo, ast.FunctionDef | ast.AsyncFunctionDef):
            return nodo.name
    return None


def violazioni_contesto(testo: str) -> list[str]:
    """L'eccezione DEC-56: una sola chiamata a `contesto.*`, `imposta`, in `crea_azienda`, con `tenant_id`
    assegnato da `uuid.uuid4()` nella stessa funzione e mai ricevuto come parametro."""
    albero = ast.parse(testo)
    padri = {f: n for n in ast.walk(albero) for f in ast.iter_child_nodes(n)}
    trovate: list[str] = []
    chiamate = [
        n
        for n in ast.walk(albero)
        if isinstance(n, ast.Call)
        and isinstance(n.func, ast.Attribute)
        and isinstance(n.func.value, ast.Name)
        and n.func.value.id == "contesto"
    ]
    if len(chiamate) != 1:
        trovate.append(f"{len(chiamate)} chiamate a contesto.* (ne serve una)")
    for c in chiamate:
        assert isinstance(c.func, ast.Attribute)
        if c.func.attr != "imposta":
            trovate.append(f"contesto.{c.func.attr}: solo `imposta`")
        if funzione_di(c, padri) != "crea_azienda":
            trovate.append("contesto.imposta fuori da crea_azienda")
        arg = c.args[1] if len(c.args) > 1 else None
        if not (isinstance(arg, ast.Name) and arg.id == "tenant_id"):
            trovate.append("l'origine del contesto non e `tenant_id`")
    generato = [
        n
        for n in ast.walk(albero)
        if isinstance(n, ast.Assign)
        and any(
            isinstance(t, ast.Tuple) and any(isinstance(e, ast.Name) and e.id == "tenant_id" for e in t.elts)
            for t in n.targets
        )
        and isinstance(n.value, ast.Tuple)
        and all(isinstance(e, ast.Call) and ast.unparse(e.func) == "uuid.uuid4" for e in n.value.elts)
    ]
    altri = [
        n
        for n in ast.walk(albero)
        if isinstance(n, ast.Name) and n.id == "tenant_id" and isinstance(n.ctx, ast.Store)
    ]
    if len(generato) != 1 or len(altri) != 1 or funzione_di(generato[0], padri) != "crea_azienda":
        trovate.append("tenant_id non e generato da uuid.uuid4() in crea_azienda")
    for n in ast.walk(albero):
        if isinstance(n, ast.arg) and n.arg == "tenant_id":
            trovate.append("tenant_id come parametro")
        if (
            isinstance(n, ast.Constant)
            and isinstance(n.value, str)
            and ("set_config" in n.value or "hcm.tenant_id" in n.value)
        ):
            if not isinstance(padri.get(n), ast.Expr):  # i docstring non sono codice
                trovate.append("set_config fuori da contesto.py")
    return trovate


def violazioni_sql(testo: str) -> list[str]:
    """Ogni istruzione SQL del modulo tocca solo tabelle ammesse: il GP non legge mai dati d'azienda."""
    trovate: list[str] = []
    for n in ast.walk(ast.parse(testo)):
        if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "text" and n.args):
            continue
        arg = n.args[0]
        if not (isinstance(arg, ast.Constant) and isinstance(arg.value, str)):
            trovate.append("SQL non costante")
            continue
        sql = re.sub(r"FOR (NO KEY )?UPDATE( OF \w+)?", "", arg.value)  # il blocco di riga non e un UPDATE
        for verbo, tabella in _SQL.findall(sql):
            v = verbo.upper()
            if v == "UPDATE" and tabella.lower() == "tenant":
                if not UPDATE_TENANT_AMMESSO.fullmatch(sql):
                    trovate.append("UPDATE tenant fuori dalla forma ammessa")
                continue
            ammesse = {
                "FROM": LETTURA,
                "JOIN": LETTURA,
                "INTO": SCRITTURA,
                "UPDATE": AGGIORNAMENTO,
                "TABLE": TABELLE_PIATTAFORMA,
            }[v]
            if tabella.lower() not in ammesse:
                trovate.append(f"{v} {tabella}")
    return trovate


def test_il_contesto_rls_compare_una_sola_volta_in_crea_azienda() -> None:
    testo = (SRC / "piattaforma.py").read_text(encoding="utf-8")
    assert violazioni_contesto(testo) == []


def test_il_controllo_del_contesto_e_esso_stesso_provato() -> None:
    buono = (
        "async def crea_azienda(self, gp):\n"
        "    tenant_id, sede_id = uuid.uuid4(), uuid.uuid4()\n"
        "    await contesto.imposta(conn, tenant_id)\n"
    )
    assert violazioni_contesto(buono) == []
    cattivi = [
        buono + "async def altra(self):\n    await contesto.imposta(conn, tenant_id)\n",  # seconda chiamata
        buono.replace("crea_azienda", "altra_funzione"),
        buono.replace("uuid.uuid4(), uuid.uuid4()", "dati.x, dati.y"),  # non generato dal server
        buono.replace("imposta(conn, tenant_id)", "imposta(conn, dati.tenant_id)"),
        buono.replace("contesto.imposta", "contesto.transazione_async"),
        buono.replace("(self, gp)", "(self, gp, tenant_id)"),
        buono + "x = text(\"SELECT set_config('hcm.tenant_id', 'x', true)\")\n",
        "async def f(self):\n    pass\n",  # nessuna chiamata: l'eccezione non esiste piu
    ]
    for frammento in cattivi:
        assert violazioni_contesto(frammento), frammento


def test_il_modulo_di_piattaforma_non_nomina_tabelle_d_azienda_fuori_dagli_inserimenti() -> None:
    testo = (SRC / "piattaforma.py").read_text(encoding="utf-8")
    assert violazioni_sql(testo) == []
    for cattivo in (
        'text("SELECT * FROM account")',
        'text("SELECT 1 FROM site")',
        'text("SELECT password_hash FROM credential")',
        'text("UPDATE tenant SET status = 1")',
        'text("UPDATE tenant SET name = :n WHERE id = :t")',
        # lo stato senza i controlli di concorrenza, o con colonne in piu, non e la forma ammessa
        'text("UPDATE tenant SET status = :nuovo WHERE id = :t")',
        'text("UPDATE tenant SET status = :nuovo, name = :n WHERE id = :t AND status = :da AND '
        'access_revision = :v RETURNING access_revision")',
        'text("UPDATE credential SET must_change = false")',  # solo INSERT iniziale ammesso su `credential`
        'text("INSERT INTO session (a) VALUES (1)")',
        'text("SELECT 1 FROM security_audit_event")',
        'text("DELETE FROM tenant") if False else text(f"x")',
    ):
        assert violazioni_sql(cattivo), cattivo


def test_solo_main_importa_il_modulo_di_piattaforma() -> None:
    importatori = set()
    for percorso in sorted(SRC.rglob("*.py")):
        if "migrations" in percorso.parts or percorso.name == "piattaforma.py":
            continue
        for n in ast.walk(ast.parse(percorso.read_text(encoding="utf-8"))):
            if (
                isinstance(n, ast.ImportFrom)
                and n.module == "hcm_backend"
                and any(a.name == "piattaforma" for a in n.names)
            ):
                importatori.add(percorso.name)
            if isinstance(n, ast.ImportFrom | ast.Import) and "hcm_backend.piattaforma" in ast.unparse(n):
                importatori.add(percorso.name)
    assert importatori == {"main.py"}


def contratto() -> dict[str, Any]:
    return create_app(Settings(database_url=None, environment="dev")).openapi()


def operazioni_piattaforma(spec: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    return [
        (metodo, percorso, op)
        for percorso, voci in spec["paths"].items()
        if percorso.startswith("/api/v1/platform/")
        for metodo, op in voci.items()
        if metodo in ("get", "post", "put", "patch", "delete")
    ]


def test_le_rotte_di_piattaforma_hanno_percorso_neutro_e_nessun_campo_d_azienda() -> None:
    spec = contratto()
    ops = operazioni_piattaforma(spec)
    assert {(m, p) for m, p, _ in ops} == {
        ("post", "/api/v1/platform/auth/login"),
        ("post", "/api/v1/platform/auth/totp/verify"),
        ("post", "/api/v1/platform/auth/refresh"),
        ("post", "/api/v1/platform/auth/logout"),
        ("post", "/api/v1/platform/tenants"),
        ("get", "/api/v1/platform/tenants"),
        ("post", "/api/v1/platform/tenants/{id}/initial-credentials"),
        ("post", "/api/v1/platform/tenants/{id}/activation"),  # W-CFG-009
    }
    for metodo, percorso, op in ops:
        assert op["operationId"].startswith("platform_"), percorso
        for p in op.get("parameters", []):
            assert not NOME_TENANT.search(p["name"]), (percorso, p["name"])
            if percorso.endswith("/activation") and p["in"] == "header":
                # W-CFG-009: l'unica eccezione e il controllo di concorrenza `If-Match` di questa rotta
                assert p["name"] == "if-match" and p["required"] is True, (metodo, percorso, p)
                continue
            assert p["in"] == "path" and p["name"] == "id", (
                metodo,
                percorso,
                p,
            )  # solo `{id}`, mai query/header
        for contenuto in op.get("requestBody", {}).get("content", {}).values():
            assert not {n for n in campi_corpo(contenuto["schema"], spec) if NOME_TENANT.search(n)}, percorso
        if percorso.startswith("/api/v1/platform/auth/") and percorso.endswith(
            ("login", "verify", "refresh")
        ):
            assert ("401" in op["responses"] and "429" in op["responses"]) or percorso.endswith("refresh")
        else:
            assert "401" in op["responses"], percorso
    # nessuna rotta di piattaforma sotto il prefisso d'azienda, e viceversa
    assert not [p for p in spec["paths"] if p.startswith("/api/v1/tenants/") and "platform" in p]


def test_la_password_temporanea_esce_solo_dalle_due_risposte_di_attivazione() -> None:
    spec = contratto()
    schemi = spec["components"]["schemas"]
    con_password = {n for n, s in schemi.items() if "temporary_password" in s.get("properties", {})}
    assert con_password == {"CredenzialiIniziali", "DirezioneAttivata"}
    # la rotta di elenco e le sessioni non la espongono
    elenco = spec["paths"]["/api/v1/platform/tenants"]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"]
    assert "temporary_password" not in str(risolvi(elenco, spec)) and "DirezioneAttivata" not in str(elenco)
    for nome in ("SessioneGpPubblica", "SfidaPubblica", "AziendaMetadati", "ElencoAziende"):
        assert "temporary_password" not in schemi[nome].get("properties", {}), nome
