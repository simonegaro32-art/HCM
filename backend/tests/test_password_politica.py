"""Politica delle password (W-SEC-003; REQ-SEC-003, CA-SEC-003-01 "password debole rifiutata"; SEC-POL-008).

Password solo sintetiche. Senza database. Ogni rifiuto ha il suo controllo positivo: una password robusta
analoga passa. L'elenco di password banali e OFFLINE (DEC-27): nessun accesso alla rete.
"""

from __future__ import annotations

import socket
import unicodedata

import pytest

from hcm_backend import password as pw
from hcm_backend.password_comuni import PASSWORD_COMUNI

ROBUSTA = "Cavolo-Verde-Nuvola-77"


def codice(valore: str, username: str = "") -> str | None:
    try:
        pw.valida_nuova(valore, username)
    except pw.PasswordDebole as exc:
        return exc.codice
    return None


def test_una_password_robusta_passa() -> None:
    assert codice(ROBUSTA) is None
    assert codice("una frase lunga ma insolita, con spazi") is None
    assert codice("x9#Qp2!vL7@mR4$z") is None


@pytest.mark.parametrize(
    ("valore", "atteso"),
    [
        ("Breve-1!", pw.TROPPO_CORTA),
        ("a" * 11, pw.TROPPO_CORTA),
        ("a" * (pw.LUNGHEZZA_MASSIMA + 1), pw.TROPPO_LUNGA),
        ("Controllo\x00nullo-77", pw.CARATTERI_NON_AMMESSI),
        ("Tab\tnella-password-77", pw.CARATTERI_NON_AMMESSI),
        ("password", pw.TROPPO_CORTA),
        ("password1234", pw.COMUNE),
        ("Password-2026-", pw.COMUNE),  # base banale con cifre e separatori finali
        ("QWERTYUIOPASDF", pw.COMUNE),
        ("iloveyou1234", pw.COMUNE),
        ("aaaaaaaaaaaa", pw.COMUNE),
        ("abababababab", pw.COMUNE),
        ("123412341234", pw.COMUNE),
        ("123456789012", pw.COMUNE),
        ("901234567890", pw.COMUNE),  # le cifre girano
        ("210987654321", pw.COMUNE),
        ("abcdefghijklm", pw.COMUNE),
        ("zyxwvutsrqpon", pw.COMUNE),
        ("HomeCare 2026!!", pw.COMUNE),
    ],
)
def test_password_debole_rifiutata_con_codice_fisso(valore: str, atteso: str) -> None:
    assert codice(valore) == atteso


def test_l_errore_non_contiene_la_password() -> None:
    with pytest.raises(pw.PasswordDebole) as exc:
        pw.valida_nuova("password1234")
    assert "password1234" not in str(exc.value) and "password1234" not in repr(exc.value)


def test_confini_di_lunghezza_12_e_1024_sulla_forma_normalizzata() -> None:
    assert codice("Zq7!Vb2#Xy9$") is None  # 12 caratteri
    assert codice("Zq7!Vb2#Xy9") == pw.TROPPO_CORTA  # 11
    lunga = ("Zq7!Vb2#" * 200)[: pw.LUNGHEZZA_MASSIMA]
    assert codice(lunga) is None
    assert codice(lunga + "x") == pw.TROPPO_LUNGA
    # NFKC puo accorciare: dodici caratteri a larghezza piena restano dodici, "ﬃ" (1) diventa "ffi" (3)
    assert len(pw.normalizza("ＺＱ７！ＶＢ２＃ＸＹ９＄")) == 12  # noqa: RUF001
    assert codice("ＺＱ７！ＶＢ２＃ＸＹ９＄") is None  # noqa: RUF001


def test_nfkc_la_stessa_password_in_forme_diverse_e_la_stessa() -> None:
    composta = "Perche-" + unicodedata.normalize("NFC", "è") + "-vero-77"
    scomposta = "Perche-" + unicodedata.normalize("NFD", "è") + "-vero-77"
    larga = "ＲＯＳＡ-Nuvola-77x"  # noqa: RUF001
    assert composta != scomposta
    h = pw.calcola_hash(composta)
    assert pw.verifica(h, scomposta), "forme Unicode equivalenti"
    assert pw.verifica(pw.calcola_hash(larga), "ROSA-Nuvola-77x"), "larghezza piena = ASCII"
    assert not pw.verifica(h, composta + "x")


def test_la_lunghezza_massima_pesa_prima_della_normalizzazione() -> None:
    h = pw.calcola_hash(ROBUSTA)
    assert not pw.verifica(h, "a" * 5000)  # nessun lavoro su input enorme
    with pytest.raises(pw.PasswordNonAmmessa):
        pw.calcola_hash("ab")


def test_username_nella_password_rifiutato_anche_con_separatori_e_maiuscole() -> None:
    assert codice("xx-marta.rossi-yy-77", "marta.rossi") == pw.CONTIENE_USERNAME
    assert codice("MartaRossi-Cielo-77", "marta.rossi") == pw.CONTIENE_USERNAME
    assert codice("Cielo-Azzurro-Nuvola-77", "marta.rossi") is None  # controllo positivo
    assert codice("ab-Cielo-Azzurro-77", "ab") is None, "sotto i 3 caratteri non si confronta"


def test_elenco_offline_minimo_in_minuscolo_senza_separatori() -> None:
    assert len(PASSWORD_COMUNI) > 100
    assert all(v == v.lower() and v.isalnum() for v in PASSWORD_COMUNI)
    assert {"password", "qwerty", "iloveyou", "homecare", "admin"} <= PASSWORD_COMUNI


def test_la_valutazione_non_usa_la_rete(monkeypatch: pytest.MonkeyPatch) -> None:
    def vietato(*args: object, **kwargs: object) -> None:
        raise AssertionError("accesso alla rete durante la valutazione")

    monkeypatch.setattr(socket, "socket", vietato)
    monkeypatch.setattr(socket, "create_connection", vietato)
    monkeypatch.setattr(socket, "getaddrinfo", vietato)
    assert codice("password1234") == pw.COMUNE and codice(ROBUSTA) is None


def test_nessuna_scadenza_periodica_nel_modulo() -> None:
    """HCM-04 SEC-POL-008: nessun cambio periodico arbitrario. La credenziale ha solo la scadenza della
    password TEMPORANEA; il modulo della politica non conosce date ne durate."""
    sorgente = (pw.__file__ and open(pw.__file__, encoding="utf-8").read()) or ""
    assert "timedelta" not in sorgente and "datetime" not in sorgente
