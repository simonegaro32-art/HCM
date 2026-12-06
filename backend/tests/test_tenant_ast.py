"""Il tenant arriva solo dall'identita: controlli AST su tutto `src/hcm_backend/` (W-SEC-001, minore m6).

Estende `test_tenant_percorso.py` (che vigila su `main.py`) a ogni modulo del pacchetto. Regole:
1. nessun `Path`, `Query`, `Header`, `Cookie`, `Body`, `Form` con nome o alias tenant, azienda o company, e
   nessun parametro di un gestore con quel nome, tranne il parametro di percorso di
   `main.sessione_tenant` (DEC-31);
2. nessun accesso a `path_params`, `query_params`, `headers`, `cookies` con una chiave che indichi il tenant;
3. nessun modello di input (`BaseModel`) con campi tenant/azienda/company, tranne le DUE eccezioni nominate:
   il campo `company_code` di `RichiestaLogin` (corpo di `POST /auth/login`, DEC-35, scheda del titolare
   2026-12-04) e quello di `RichiestaRecuperoAvvio` (corpo di `POST /auth/recovery/start`, DEC-38, scheda del
   titolare 2026-12-06): il codice azienda e risolto lato server, non e un'identita. Il test dinamico
   `test_tenant_login_eccezione.py` verifica che nessun'altra rotta accetti un codice o un identificativo
   d'azienda (`recovery/complete` compresa);
4. `set_config` e `hcm.tenant_id` solo in `contesto.py`;
5. `contesto.transazione*` e `contesto.imposta*` ricevono una `Sessione` o un `Attore`, oppure il loro
   `.tenant_id` (moduli di identita: main, account, permessi, identita); negli altri moduli (job, integrita,
   realtime, allegati: il tenant arriva da un chiamante gia autenticato o dal ciclo di manutenzione) un nome
   semplice di parametro, mai un'espressione ricavata dalla richiesta.
6. (W-SEC-009) il registro di sicurezza scrive SOLO nel tenant dell'evento (`evento.tenant_ref`), e ogni
   `EventoAudit(..., tenant_ref=...)` costruito nel pacchetto prende il tenant dall'identita: in `main.py`
   solo `sessione.tenant_id` (mai il parametro del percorso), altrove un'identita o un nome semplice di
   parametro. Cosi l'audit di una negazione (anche `tenant_diverso`) sta nell'azienda dell'identita.
Il controllo e esso stesso provato: su frammenti difettosi segnala la violazione.
Dati sintetici: nessuno.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src" / "hcm_backend"
NOME_TENANT = re.compile(r"tenant|azienda|company|organi[sz]zation", re.IGNORECASE)
PARAMETRI = {"Path", "Query", "Header", "Cookie", "Body", "Form"}
CONTENITORI = {"path_params", "query_params", "headers", "cookies"}
MODULI_IDENTITA = {"main.py", "account.py", "permessi.py", "identita.py"}
IDENTITA = {"sessione", "attore", "s"}
NOMI_CHIAMANTE = {"tenant_id", "tenant", "t", "origine"}
CONSENTITO_FUNZIONE = {("main.py", "sessione_tenant")}
# DEC-35, DEC-38 e DEC-40: eccezioni esplicite e nominate (file, modello, campo); non una rinomina del campo.
CAMPI_CONSENTITI = {
    ("autenticazione.py", "RichiestaLogin", "company_code"),
    ("recupero.py", "RichiestaRecuperoAvvio", "company_code"),
    # DEC-40: modello di USCITA di GET /me, la sola azienda dell'utente (mai un dato in ingresso)
    ("sessioni.py", "ProfiloPubblico", "tenant_id"),
    ("sessioni.py", "ProfiloPubblico", "tenant_name"),
}


def moduli() -> list[Path]:
    trovati = sorted(p for p in SRC.rglob("*.py") if "migrations" not in p.parts)
    assert len(trovati) >= 20, "il controllo non e vuoto"
    return trovati


def padri(albero: ast.AST) -> dict[ast.AST, ast.AST]:
    mappa: dict[ast.AST, ast.AST] = {}
    for nodo in ast.walk(albero):
        for figlio in ast.iter_child_nodes(nodo):
            mappa[figlio] = nodo
    return mappa


def funzione_di(nodo: ast.AST, mappa: dict[ast.AST, ast.AST]) -> str | None:
    while nodo in mappa:
        nodo = mappa[nodo]
        if isinstance(nodo, ast.FunctionDef | ast.AsyncFunctionDef):
            return nodo.name
    return None


def nome_chiamata(nodo: ast.Call) -> str | None:
    f = nodo.func
    return f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None


def stringhe(nodo: ast.AST) -> list[str]:
    return [n.value for n in ast.walk(nodo) if isinstance(n, ast.Constant) and isinstance(n.value, str)]


def violazioni(nome_file: str, testo: str) -> list[str]:
    albero = ast.parse(testo)
    mappa = padri(albero)
    trovate: list[str] = []
    for nodo in ast.walk(albero):
        riga = getattr(nodo, "lineno", 0)
        dove = f"{nome_file}:{riga}"
        # 1. parametri con nome tenant
        if isinstance(nodo, ast.arg) and NOME_TENANT.search(nodo.arg):
            funzione = funzione_di(nodo, mappa)
            nel_main = nome_file == "main.py"
            if nel_main and (nome_file, funzione) not in CONSENTITO_FUNZIONE:
                trovate.append(f"{dove}: parametro {nodo.arg} in un gestore di main")
        if isinstance(nodo, ast.Call) and nome_chiamata(nodo) in PARAMETRI:
            funzione = funzione_di(nodo, mappa)
            if (nome_file, funzione) in CONSENTITO_FUNZIONE:
                continue
            testi = stringhe(nodo)
            genitore = mappa.get(nodo)
            nome_param = ""
            if isinstance(genitore, ast.arguments):  # default del parametro
                posizione = (genitore.defaults + genitore.kw_defaults).index(nodo)
                tutti = genitore.args[len(genitore.args) - len(genitore.defaults) :] + genitore.kwonlyargs
                nome_param = tutti[posizione].arg if posizione < len(tutti) else ""
            if any(NOME_TENANT.search(t) for t in testi) or NOME_TENANT.search(nome_param):
                trovate.append(f"{dove}: {nome_chiamata(nodo)}() con nome tenant")
        # 2. accesso a contenitori della richiesta con chiave tenant
        if isinstance(nodo, ast.Subscript | ast.Call):
            base = nodo.value if isinstance(nodo, ast.Subscript) else nodo.func
            if isinstance(nodo, ast.Call) and isinstance(base, ast.Attribute):
                base = base.value  # request.headers.get("x") -> request.headers
            contenitore = base.attr if isinstance(base, ast.Attribute) else None
            if contenitore in CONTENITORI | {"scope"}:
                if any(NOME_TENANT.search(t) for t in stringhe(nodo)):
                    trovate.append(f"{dove}: accesso a {contenitore} con chiave tenant")
        # 3. modelli di input con campi tenant
        if isinstance(nodo, ast.ClassDef) and any(
            (isinstance(b, ast.Name) and b.id == "BaseModel") for b in nodo.bases
        ):
            for campo in nodo.body:
                if (
                    isinstance(campo, ast.AnnAssign)
                    and isinstance(campo.target, ast.Name)
                    and NOME_TENANT.search(campo.target.id)
                    and (nome_file, nodo.name, campo.target.id) not in CAMPI_CONSENTITI
                ):
                    trovate.append(f"{dove}: campo {campo.target.id} nel modello {nodo.name}")
        # 4. set_config / hcm.tenant_id solo in contesto.py
        if (
            nome_file != "contesto.py"
            and isinstance(nodo, ast.Constant)
            and isinstance(nodo.value, str)
            and ("set_config" in nodo.value or "hcm.tenant_id" in nodo.value)
            and not isinstance(mappa.get(nodo), ast.Expr)  # i docstring non sono codice
        ):
            trovate.append(f"{dove}: set_config o hcm.tenant_id fuori da contesto.py")
        # 5. argomento del contesto
        if (
            isinstance(nodo, ast.Call)
            and isinstance(nodo.func, ast.Attribute)
            and isinstance(nodo.func.value, ast.Name)
            and nodo.func.value.id == "contesto"
            and nodo.func.attr in {"transazione", "transazione_async", "imposta", "imposta_sync"}
        ):
            argomento = nodo.args[1] if len(nodo.args) > 1 else nodo.args[0] if nodo.args else None
            if nodo.func.attr in {"imposta", "imposta_sync"}:
                argomento = nodo.args[1] if len(nodo.args) > 1 else None
            if argomento is None:
                trovate.append(f"{dove}: contesto senza origine")
            elif nome_file == "audit.py":
                if not (
                    isinstance(argomento, ast.Attribute)
                    and argomento.attr == "tenant_ref"
                    and isinstance(argomento.value, ast.Name)
                    and argomento.value.id == "evento"
                ):
                    trovate.append(f"{dove}: il registro scrive solo nel tenant dell'evento")
            elif nome_file in MODULI_IDENTITA:
                ok = (isinstance(argomento, ast.Name) and argomento.id in IDENTITA) or (
                    isinstance(argomento, ast.Attribute)
                    and argomento.attr == "tenant_id"
                    and isinstance(argomento.value, ast.Name)
                    and argomento.value.id in IDENTITA
                )
                if not ok:
                    trovate.append(f"{dove}: origine del contesto non e un'identita")
            elif not (isinstance(argomento, ast.Name) and argomento.id in NOMI_CHIAMANTE | IDENTITA):
                trovate.append(f"{dove}: origine del contesto non e un parametro semplice")
        # 6. tenant dell'evento di audit: sempre dall'identita
        if isinstance(nodo, ast.Call) and nome_chiamata(nodo) == "EventoAudit":
            for kw in nodo.keywords:
                if kw.arg != "tenant_ref":
                    continue
                v = kw.value
                da_identita = (
                    isinstance(v, ast.Attribute)
                    and v.attr == "tenant_id"
                    and isinstance(v.value, ast.Name)
                    and v.value.id in IDENTITA | {"origine"}
                )
                if nome_file == "main.py":
                    ok = (
                        isinstance(v, ast.Attribute)
                        and v.attr == "tenant_id"
                        and isinstance(v.value, ast.Name)
                        and v.value.id == "sessione"
                    )
                else:
                    ok = da_identita or (isinstance(v, ast.Name) and v.id in NOMI_CHIAMANTE)
                if not ok:
                    trovate.append(f"{dove}: tenant dell'evento di audit non dall'identita")
    return trovate


@pytest.mark.parametrize("percorso", moduli(), ids=lambda p: p.name)
def test_modulo_senza_tenant_da_input(percorso: Path) -> None:
    assert violazioni(percorso.name, percorso.read_text(encoding="utf-8")) == []


def test_il_controllo_rileva_i_difetti() -> None:
    cattivi = {
        "main.py": [
            "def g(tenant: str): pass",
            "def g(x=Query(alias='tenant')): pass",
            "def g(azienda_id=Header()): pass",
            "def g(request):\n    return request.path_params['tenant_id']",
            "def g(request):\n    return request.headers.get('x-tenant-id')",
            "def g(request):\n    return request.query_params.get('company')",
            "def g(sessione):\n    contesto.transazione_async(engine, request.tenant)",
        ],
        "account.py": [
            "class M(BaseModel):\n    tenant_id: str",
            "class M(BaseModel):\n    azienda: str",
            "class RichiestaLogin(BaseModel):\n    company_code: str",  # altro file: non e l'eccezione
            "class RichiestaRecuperoAvvio(BaseModel):\n    company_code: str",  # altro file
            "class Altro(BaseModel):\n    company_code: str",
            "def f(x):\n    return text(\"SELECT set_config('hcm.tenant_id', 'x', true)\")",
            "def f(dati):\n    contesto.transazione_async(engine, dati.tenant_id)",
            "def f(x):\n    contesto.transazione(engine, x)",
        ],
        "jobs.py": ["def f(m):\n    contesto.transazione(engine, m['tenant'])"],
        "audit.py": [
            "def f(self, evento, altro):\n    contesto.transazione_async(self.engine, altro.tenant_ref)",
            "def f(self, e):\n    contesto.transazione_async(self.engine, e.tenant_ref)",
            "def f(self, evento):\n    contesto.transazione_async(self.engine, evento.tenant_id)",
        ],
    }
    cattivi["main.py"] += [
        "def g(request, tenant_id):\n    EventoAudit(tenant_ref=tenant_id)",
        "def g(request):\n    EventoAudit(tenant_ref=request.tenant_id)",
        "def g(request):\n    EventoAudit(tenant_ref=uuid.UUID(request.path_params['x']))",
    ]
    cattivi["recupero.py"] = [
        "class RichiestaRecuperoCompleta(BaseModel):\n    company_code: str",  # DEC-38: solo `recovery/start`
        "class RichiestaRecuperoAvvio(BaseModel):\n    tenant_id: str",  # altro campo dello stesso modello
        "class RichiestaRecuperoAvvio(BaseModel):\n    azienda: str",
        "class RichiestaEmailCompleta(BaseModel):\n    company_code: str",
        "class RichiestaLogin(BaseModel):\n    company_code: str",  # il login: altra eccezione, altro file
        "def f(x):\n    contesto.transazione_async(engine, x.tenant_id)",
    ]
    cattivi["sessioni.py"] = [
        "def g(dati):\n    EventoAudit(tenant_ref=dati.tenant_id)",
        "def g(dati):\n    EventoAudit(tenant_ref=dati['t'])",
    ]
    for nome, frammenti in cattivi.items():
        for frammento in frammenti:
            assert violazioni(nome, frammento), (nome, frammento)
    buoni = {
        "main.py": [
            "def sessione_tenant(request, tenant_id: uuid.UUID, authorization=None): pass",
            "def g(sessione):\n    contesto.transazione_async(engine, sessione)",
            "def g(sessione):\n    contesto.transazione_async(engine, sessione.tenant_id)",
            "def g(request):\n    return request.headers.get('authorization')",
            "def g(sessione):\n    EventoAudit(tenant_ref=sessione.tenant_id)",
        ],
        "jobs.py": ["def f(tenant_id):\n    contesto.transazione(engine, tenant_id)"],
        "audit.py": [
            "def f(self, evento):\n    contesto.transazione_async(self.engine, evento.tenant_ref)",
        ],
        "sessioni.py": [
            "def g(tenant_id):\n    EventoAudit(tenant_ref=tenant_id)",
            "def g(sessione):\n    EventoAudit(tenant_ref=sessione.tenant_id)",
        ],
        "autenticazione.py": ["class RichiestaLogin(BaseModel):\n    company_code: str"],  # DEC-35
        "recupero.py": [
            "class RichiestaRecuperoAvvio(BaseModel):\n    company_code: str",  # DEC-38
            "def f(tenant_id):\n    contesto.transazione_async(engine, tenant_id)",
        ],
        "contesto.py": ["X = \"SELECT set_config('hcm.tenant_id', :t, true)\""],
    }
    for nome, frammenti in buoni.items():
        for frammento in frammenti:
            assert violazioni(nome, frammento) == [], (nome, frammento)
