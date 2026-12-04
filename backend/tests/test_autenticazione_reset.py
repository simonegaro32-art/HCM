"""Reset password da parte di D/A (W-SEC-003; PER-008/009; HCM-04 SV-09): API con ruolo applicativo reale.

Modulo a parte rispetto all'accesso: la fixture `env` e di modulo, quella dell'accesso e per test.
Ogni prova negativa ha il suo controllo positivo.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from hcm_backend import identita
from tests.account_ambiente import Env, riga

pytestmark = pytest.mark.db
D, A, O = identita.DIREZIONE, identita.AMMINISTRATIVO, identita.OPERATORE  # noqa: E741

# =============================== reset password (PER-008/009) =============================================


def test_reset_matrice_ruoli_e_stato_sospeso_resta_sospeso(env: Env) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D)
    _, ha = env.utente(az, A)
    _, ho = env.utente(az, O)
    op, _ = env.utente(az, O)
    url = env.url(az, op, "reset-password")
    r = env.client.post(url, headers={**ho, **env.se(az, op)})
    assert r.status_code == 403, "un operatore non reimposta"
    r = env.client.post(url, headers=hd)
    assert r.status_code == 428
    r = env.client.post(url, headers={**hd, "If-Match": '"999"'})
    assert r.status_code == 412
    prima = env.stato(az, op)
    r = env.client.post(url, headers={**hd, **env.se(az, op)})
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    corpo = r.json()
    assert len(corpo["password_temporanea"]) >= 16 and corpo["account"]["status"] == "attivo"
    dopo = env.stato(az, op)
    assert dopo[1] == prima[1] + 1 and dopo[2] == prima[2] + 1, "versione e auth_revision avanzano"
    cred = riga(
        env.owner, az, "SELECT must_change, temp_expires_at FROM credential WHERE account_id = %s", op
    )
    assert cred is not None and cred[0] is True and cred[1] == env.orologio.ora + timedelta(hours=72)
    assert corpo["password_temporanea"] not in repr(env.audit.eventi)
    assert any(
        e.action_code == "account.reset_password" and e.outcome == "consentito" for e in env.audit.eventi
    )
    # Amministrativo nella stessa sede: un operatore si, un D no (per A non esiste: 404 uniforme, come
    # per ogni altro comando).
    dir2, _ = env.utente(az, D)
    r = env.client.post(env.url(az, dir2, "reset-password"), headers={**ha, **env.se(az, dir2)})
    assert r.status_code == 404
    op2, _ = env.utente(az, O)
    r = env.client.post(env.url(az, op2, "reset-password"), headers={**ha, **env.se(az, op2)})
    assert r.status_code == 200
    # Se stessi: mai (c'e il cambio password).
    me, hme = env.utente(az, D)
    r = env.client.post(env.url(az, me, "reset-password"), headers={**hme, **env.se(az, me)})
    assert r.status_code == 403
    # Sospeso: il reset non lo riattiva.
    sosp, _ = env.utente(az, O, stato="sospeso")
    r = env.client.post(env.url(az, sosp, "reset-password"), headers={**hd, **env.se(az, sosp)})
    assert r.status_code == 200 and env.stato(az, sosp)[0] == "sospeso"
    dis, _ = env.utente(az, O, stato="disattivato")
    r = env.client.post(env.url(az, dis, "reset-password"), headers={**hd, **env.se(az, dis)})
    assert r.status_code == 409


def test_reset_altra_azienda_404_uniforme_e_nessun_effetto(env: Env) -> None:
    alfa, beta = env.azienda(), env.azienda()
    _, hd = env.utente(alfa, D)
    estraneo, _ = env.utente(beta, O)
    prima = env.stato(beta, estraneo)
    r = env.client.post(env.url(beta, estraneo, "reset-password"), headers={**hd, "If-Match": '"1"'})
    assert r.status_code == 404
    r = env.client.post(env.url(alfa, estraneo, "reset-password"), headers={**hd, "If-Match": '"1"'})
    assert r.status_code == 404
    assert env.stato(beta, estraneo) == prima


def test_deny_sulla_chiave_di_reset_blocca_il_reset_ma_non_il_resto(env: Env) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D)
    amm, _ = env.utente(az, A)
    op, _ = env.utente(az, O)
    voce = {"permission_key": "account.reset_password.ordinari", "site_id": None, "effect": "deny"}
    r = env.client.put(
        f"{env.url(az, amm)}/permission-exceptions",
        headers={**hd, **env.se(az, amm)},
        json={"exceptions": [voce]},
    )
    assert r.status_code == 200, r.text
    env.audit.eventi.clear()
    ha = env.intestazioni(az, amm)  # la revisione e cambiata: nuovo ticket
    r = env.client.post(env.url(az, op, "reset-password"), headers={**ha, **env.se(az, op)})
    assert r.status_code == 403
    negati = [e for e in env.audit.eventi if e.outcome == "negato"]
    assert [e.reason_code for e in negati] == ["permesso_negato"]
    assert env.client.get(env.url(az, op), headers=ha).status_code == 200, "gestire non e resettare"
    ok = env.client.post(env.url(az, op, "reset-password"), headers={**hd, **env.se(az, op)})
    assert ok.status_code == 200
