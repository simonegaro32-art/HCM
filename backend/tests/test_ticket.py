"""Ticket firmato HMAC e configurazione delle chiavi di accesso (W-SEC-003; HCM-08 API-006).

Senza database. Chiavi e identificativi sintetici.
"""

from __future__ import annotations

import base64
import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from hcm_backend import ticket as tk
from hcm_backend.config import ConfigurazioneNonSicura, Settings

T0 = datetime(2030, 1, 7, 8, 0, tzinfo=UTC)
K1, K2 = "a" * 32, "b" * 48
TENANT, ACCOUNT = uuid.uuid4(), uuid.uuid4()


class Ora:
    def __init__(self) -> None:
        self.ora = T0

    def __call__(self) -> datetime:
        return self.ora


def test_emissione_e_verifica_senza_dati_personali_nel_ticket() -> None:
    ora = Ora()
    t = tk.TicketHMAC(K1, orologio=ora)
    e = t.emetti(TENANT, ACCOUNT, 7)
    sessione = t.verifica_ticket(e.valore)
    assert sessione is not None
    assert (sessione.tenant_id, sessione.account_id, sessione.auth_revision) == (TENANT, ACCOUNT, 7)
    assert e.scade_il == T0 + timedelta(minutes=15)
    payload = json.loads(base64.urlsafe_b64decode(e.valore.split(".")[1] + "=="))
    assert set(payload) == {"s", "t", "a", "r", "i", "e"}, (
        "solo identificativi opachi: niente ruolo, nome, username"
    )
    assert t.emetti(TENANT, ACCOUNT, 7).valore != e.valore


def test_scadenza_a_quindici_minuti_esatti() -> None:
    ora = Ora()
    t = tk.TicketHMAC(K1, orologio=ora)
    e = t.emetti(TENANT, ACCOUNT, 1)
    ora.ora = T0 + timedelta(minutes=15) - timedelta(seconds=1)
    assert t.verifica_ticket(e.valore) is not None
    ora.ora = T0 + timedelta(minutes=15)
    assert t.verifica_ticket(e.valore) is None, "scaduto alla scadenza"
    ora.ora = T0 + timedelta(hours=3)
    assert t.verifica_ticket(e.valore) is None


@pytest.mark.parametrize("difetto", ["firma", "payload", "prefisso", "vuoto", "troncato", "extra", "enorme"])
def test_ticket_alterato_o_malformato_si_rifiuta_senza_eccezioni(difetto: str) -> None:
    t = tk.TicketHMAC(K1, orologio=Ora())
    valore = t.emetti(TENANT, ACCOUNT, 1).valore
    assert t.verifica_ticket(valore) is not None  # controllo positivo
    prefisso, payload, firma = valore.split(".")
    altro = base64.urlsafe_b64encode(
        json.dumps(
            {"s": "x", "t": str(uuid.uuid4()), "a": str(ACCOUNT), "r": 1, "i": 0, "e": 9999999999}
        ).encode()
    ).decode()
    casi = {
        # Primo carattere: codifica 6 bit pieni. Cambiare gli ultimi due poteva lasciare invariati i byte
        # (bit di riempimento dell'ultimo carattere base64) e rendere il test instabile.
        "firma": f"{prefisso}.{payload}.{'B' if firma[0] == 'A' else 'A'}{firma[1:]}",
        "payload": f"{prefisso}.{altro}.{firma}",  # altra azienda con la firma di un altro payload
        "prefisso": f"v2.{payload}.{firma}",
        "vuoto": "",
        "troncato": valore[:20],
        "extra": valore + ".x",
        "enorme": "v1." + "A" * 5000 + ".AAAA",
    }
    assert t.verifica_ticket(casi[difetto]) is None


def test_un_ticket_con_scadenza_oltre_i_quindici_minuti_non_vale_nemmeno_se_firmato() -> None:
    ora = Ora()
    t = tk.TicketHMAC(K1, orologio=ora)
    corpo = {"s": "x", "t": str(TENANT), "a": str(ACCOUNT), "r": 1, "i": int(T0.timestamp()),
             "e": int((T0 + timedelta(days=30)).timestamp())}  # fmt: skip
    payload = tk._b64(json.dumps(corpo, separators=(",", ":")).encode())
    firmato = f"v1.{payload}.{tk._b64(t._mac(t._firma, payload))}"
    assert t.verifica_ticket(firmato) is None
    emesso_nel_futuro = {**corpo, "i": int((T0 + timedelta(hours=1)).timestamp()),
                         "e": int((T0 + timedelta(hours=1, minutes=5)).timestamp())}  # fmt: skip
    payload = tk._b64(json.dumps(emesso_nel_futuro, separators=(",", ":")).encode())
    assert t.verifica_ticket(f"v1.{payload}.{tk._b64(t._mac(t._firma, payload))}") is None


def test_ticket_di_un_altra_chiave_non_vale_e_la_rotazione_tiene_i_precedenti() -> None:
    ora = Ora()
    vecchio = tk.TicketHMAC(K1, orologio=ora).emetti(TENANT, ACCOUNT, 3).valore
    altra = tk.TicketHMAC(K2, orologio=ora)
    assert altra.verifica_ticket(vecchio) is None
    ruotata = tk.TicketHMAC(K2, [K1], orologio=ora)
    assert ruotata.verifica_ticket(vecchio) is not None, "la chiave precedente verifica ancora"
    nuovo = ruotata.emetti(TENANT, ACCOUNT, 3).valore
    assert altra.verifica_ticket(nuovo) is not None
    assert tk.TicketHMAC(K1, orologio=ora).verifica_ticket(nuovo) is None, "chi ha solo la vecchia non firma"


def test_separazione_di_dominio_il_segreto_dei_ticket_non_firma_altro() -> None:
    assert tk.derivata(K1, "ticket") != tk.derivata(K1, "limitazione") != tk.derivata(K1, "altro")
    assert tk.derivata(K1, "ticket") != K1.encode()


def test_chiave_troppo_corta_rifiutata() -> None:
    with pytest.raises(ValueError, match="32 byte"):
        tk.TicketHMAC("corta")
    with pytest.raises(ValueError):
        tk.TicketHMAC(K1, ["corta"])


def test_nessuna_autorizzazione_di_ambito_dal_solo_ticket() -> None:
    t = tk.TicketHMAC(K1, orologio=Ora())
    s = t.verifica_ticket(t.emetti(TENANT, ACCOUNT, 1).valore)
    assert s is not None
    assert (
        t.consentito(s, "tenant")
        and t.consentito(s, f"site:{uuid.uuid4()}")
        and t.consentito(s, f"account:{ACCOUNT}")
    )
    assert not t.consentito(s, "altro") and not t.consentito(s, "")


# --- Configurazione fail-closed ---------------------------------------------------------------------

DB_TLS = "postgresql://hcm_app:segreto-finto@db:5432/hcm?sslmode=verify-full&sslrootcert=/run/hcm-tls/ca.crt"


def protetto(**extra: object) -> Settings:
    base: dict[str, object] = {
        "database_url": DB_TLS,
        "environment": "produzione",
        "ticket_chiave": K1,
        "totp_chiave": K2,
    }
    return Settings(**{**base, **extra})  # type: ignore[arg-type]


def test_ambiente_protetto_senza_chiavi_di_accesso_non_parte() -> None:
    protetto().verifica()  # controllo positivo
    for campo, variabile in (("ticket_chiave", "HCM_TICKET_CHIAVE"), ("totp_chiave", "HCM_TOTP_CHIAVE")):
        with pytest.raises(ConfigurazioneNonSicura, match=variabile) as exc:
            protetto(**{campo: None}).verifica()
        assert K1 not in str(exc.value) and K2 not in str(exc.value)


def test_chiavi_corte_o_uguali_o_precedenti_orfane_rifiutate_in_ogni_ambiente() -> None:
    dev = Settings(database_url=None, environment="dev")
    dev.verifica()  # in sviluppo le chiavi sono facoltative
    for extra, variabile in (
        ({"ticket_chiave": "corta"}, "HCM_TICKET_CHIAVE"),
        ({"totp_chiave": "x" * 31}, "HCM_TOTP_CHIAVE"),
        ({"ticket_chiave": K1, "ticket_chiavi_precedenti": ("corta",)}, "HCM_TICKET_CHIAVE"),
        ({"totp_chiavi_precedenti": (K1,)}, "HCM_TOTP_CHIAVE_PRECEDENTI senza"),
        ({"ticket_chiave": K1, "totp_chiave": K1}, "uguale"),
    ):
        with pytest.raises(ConfigurazioneNonSicura, match=variabile) as exc:
            Settings(database_url=None, environment="dev", **extra).verifica()
        assert K1 not in str(exc.value) and "xxxxxxxx" not in str(exc.value)
    Settings(database_url=None, environment="dev", ticket_chiave=K1, totp_chiave=K2).verifica()


def test_le_chiavi_arrivano_solo_dall_ambiente(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HCM_TICKET_CHIAVE", K1)
    monkeypatch.setenv("HCM_TICKET_CHIAVI_PRECEDENTI", f"{K2},{K1}")
    monkeypatch.setenv("HCM_TOTP_CHIAVE", K2)
    monkeypatch.setenv("HCM_TOTP_CHIAVI_PRECEDENTI", "")
    s = Settings.from_env()
    assert (s.ticket_chiave, s.ticket_chiavi_precedenti) == (K1, (K2, K1))
    assert (s.totp_chiave, s.totp_chiavi_precedenti) == (K2, ())
    assert K1 not in repr(s) and K2 not in repr(s), "i segreti non compaiono nella rappresentazione"
