"""Adattatore email e configurazione del recupero (W-SEC-005; DEC-27, INF-017). Senza database.

Solo il provider finto (nessuna rete). Ogni prova negativa ha il suo controllo positivo.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
import structlog
import structlog.testing

from hcm_backend import integrazioni
from hcm_backend.config import ConfigurazioneNonSicura, Settings
from hcm_backend.posta import EmailFinta, MessaggioEmail, Posta

TOKEN = "TOKEN-SEGRETO-DI-PROVA-" + "x" * 40


def messaggio(destinatario: str = "a@esempio.test") -> MessaggioEmail:
    return MessaggioEmail(destinatario, "Oggetto", f"Apri https://hub.prova/recupero#t={TOKEN}", "recupero")


class Guasto:
    """Provider che solleva gli errori indicati, poi risponde."""

    nome = "guasto"

    def __init__(self, errori: list[BaseException]) -> None:
        self.errori = errori
        self.chiamate = 0

    async def esegui(self, operazione: str, dati: dict[str, Any]) -> dict[str, Any]:
        self.chiamate += 1
        if self.errori:
            raise self.errori.pop(0)
        return {}


async def senza_attesa(_: float) -> None:
    return None


def posta_con(provider: Any, **politica: Any) -> Posta:
    return Posta(
        integrazioni.Adattatore(
            "email", provider, integrazioni.Politica(**{"backoff_base": 0.0, **politica}), attesa=senza_attesa
        )
    )


def test_il_provider_finto_conserva_i_messaggi_a_capienza_limitata() -> None:
    posta = Posta.con_provider_finto(capienza=3)
    assert posta.finta is not None
    for i in range(5):
        assert asyncio.run(posta.invia(messaggio(f"u{i}@esempio.test"))) == "inviato"
    assert [m.destinatario for m in posta.finta.messaggi()] == [f"u{i}@esempio.test" for i in (2, 3, 4)]
    assert posta.finta.per_destinatario("u4@esempio.test") != []
    assert posta.finta.per_destinatario("u0@esempio.test") == [], "il piu vecchio e uscito"
    posta.finta.svuota()
    assert posta.finta.messaggi() == []


def test_corpo_e_destinatario_non_compaiono_nel_repr() -> None:
    m = messaggio()
    testo = repr(m) + str(m)
    assert TOKEN not in testo and "a@esempio.test" not in testo
    assert "Oggetto" in testo


def test_il_provider_finto_rifiuta_operazioni_sconosciute() -> None:
    finta = EmailFinta()
    with pytest.raises(integrazioni.ErroreProvider):
        asyncio.run(finta.esegui("cancella", {}))


def test_guasti_dell_adattatore_danno_fallito_e_mai_un_errore() -> None:
    transitorio = integrazioni.ErroreTransitorioProvider("rete")
    # errore transitorio poi successo: l'adattatore riprova
    p1 = Guasto([transitorio])
    assert asyncio.run(posta_con(p1).invia(messaggio())) == "inviato" and p1.chiamate == 2
    # transitorio a oltranza: tentativi esauriti
    p2 = Guasto([transitorio] * 5)
    assert asyncio.run(posta_con(p2).invia(messaggio())) == "fallito" and p2.chiamate == 3
    # errore permanente: nessun retry
    p3 = Guasto([integrazioni.ErroreProvider("indirizzo rifiutato")])
    assert asyncio.run(posta_con(p3).invia(messaggio())) == "fallito" and p3.chiamate == 1


def test_timeout_e_circuito_aperto() -> None:
    class Lento:
        nome = "lento"

        async def esegui(self, operazione: str, dati: dict[str, Any]) -> dict[str, Any]:
            await asyncio.sleep(5)
            return {}

    lenta = posta_con(Lento(), timeout=0.01, tentativi=1, soglia_circuito=2)
    assert asyncio.run(lenta.invia(messaggio())) == "fallito"
    assert asyncio.run(lenta.invia(messaggio())) == "fallito"
    assert lenta.adattatore.circuito.aperto, "dopo la soglia il circuito e aperto"
    # circuito aperto: fallito subito, senza chiamare il provider
    guasto = Guasto([])
    lenta.adattatore.provider = guasto
    assert asyncio.run(lenta.invia(messaggio())) == "fallito" and guasto.chiamate == 0
    # positivo: un adattatore sano invia
    assert asyncio.run(Posta.con_provider_finto().invia(messaggio())) == "inviato"


def test_nessun_log_contiene_corpo_token_o_destinatario(capsys: pytest.CaptureFixture[str]) -> None:
    p = Guasto([integrazioni.ErroreTransitorioProvider("rete")] * 5)
    with structlog.testing.capture_logs() as log:
        asyncio.run(posta_con(p).invia(messaggio()))
        asyncio.run(Posta.con_provider_finto().invia(messaggio()))
    assert log, "il guasto e registrato (solo servizio, operazione, esito)"
    uscita = capsys.readouterr()
    tracce = repr(log) + uscita.out + uscita.err
    assert TOKEN not in tracce and "a@esempio.test" not in tracce


# --- configurazione ---------------------------------------------------------------------------------------


def test_configurazione_dell_adattatore_email_e_dell_url_pubblico() -> None:
    Settings(
        database_url=None, environment="dev", email_adattatore="finto", url_pubblico="http://localhost:5173"
    ).verifica()
    Settings(
        database_url=None, environment="test", email_adattatore="finto", url_pubblico="https://hub.prova"
    ).verifica()
    Settings(database_url=None, environment="dev").verifica()
    for campo, valore, variabile in [
        ("email_adattatore", "smtp", "HCM_EMAIL_ADATTATORE"),
        ("email_adattatore", "ses", "HCM_EMAIL_ADATTATORE"),
        ("url_pubblico", "http://hub.prova", "HCM_URL_PUBBLICO"),  # http solo in dev
        ("url_pubblico", "ftp://hub.prova", "HCM_URL_PUBBLICO"),
        ("url_pubblico", "https://utente:segreto@hub.prova", "HCM_URL_PUBBLICO"),
        ("url_pubblico", "https://hub.prova/percorso", "HCM_URL_PUBBLICO"),
        ("url_pubblico", "https://hub.prova/?x=1", "HCM_URL_PUBBLICO"),
        ("url_pubblico", "https://hub.prova/#t=1", "HCM_URL_PUBBLICO"),
        ("url_pubblico", "https:///solo-percorso", "HCM_URL_PUBBLICO"),
        ("url_pubblico", "https://hub.prova:porta", "HCM_URL_PUBBLICO"),
        ("url_pubblico", "hub.prova", "HCM_URL_PUBBLICO"),
    ]:
        base: dict[str, Any] = {"email_adattatore": "finto", "url_pubblico": "https://hub.prova"}
        with pytest.raises(ConfigurazioneNonSicura, match=variabile) as exc:
            Settings(database_url=None, environment="test", **{**base, campo: valore}).verifica()
        assert "segreto" not in str(exc.value), "il messaggio non contiene credenziali"


def test_recupero_configurato_solo_con_url_e_adattatore_finto() -> None:
    assert Settings(database_url=None, environment="test").recupero_configurato() is False
    assert (
        Settings(database_url=None, environment="test", url_pubblico="https://h.prova").recupero_configurato()
        is False
    )
    assert (
        Settings(database_url=None, environment="test", email_adattatore="finto").recupero_configurato()
        is False
    )
    assert Settings(
        database_url=None, environment="test", url_pubblico="https://h.prova", email_adattatore="finto"
    ).recupero_configurato()


def test_il_log_non_resta_legato_a_uno_stdout_chiuso(capsys: pytest.CaptureFixture[str]) -> None:
    """Regressione DEC-87: configura() sotto capsys non deve rompere i log dei test successivi."""
    import io
    import sys

    from hcm_backend import osservabilita

    vecchio = sys.stdout
    temporaneo = io.StringIO()
    sys.stdout = temporaneo
    try:
        osservabilita.configura("prova")
    finally:
        sys.stdout = vecchio
    temporaneo.close()
    # positivo: dopo la chiusura dello stream di allora il log va sullo stdout corrente
    osservabilita.log().info("evento_di_prova")
    assert "evento_di_prova" in capsys.readouterr().out
