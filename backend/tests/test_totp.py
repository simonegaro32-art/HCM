"""TOTP e cifratura del segreto (W-SEC-003; REQ-SEC-003; RFC 4226 appendice D, RFC 6238 appendice B).

Solo dati sintetici: i segreti dei vettori sono quelli pubblicati nelle RFC.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from hcm_backend import totp

S_SHA1 = b"12345678901234567890"
S_SHA256 = b"12345678901234567890123456789012"
S_SHA512 = b"1234567890123456789012345678901234567890123456789012345678901234"


def quando(secondi: int) -> datetime:
    return datetime.fromtimestamp(secondi, UTC)


def test_hotp_vettori_rfc_4226() -> None:
    attesi = [
        "755224",
        "287082",
        "359152",
        "969429",
        "338314",
        "254676",
        "287922",
        "162583",
        "399871",
        "520489",
    ]
    assert [totp.hotp(S_SHA1, n) for n in range(10)] == attesi


@pytest.mark.parametrize(
    ("secondi", "sha1", "sha256", "sha512"),
    [
        (59, "94287082", "46119246", "90693936"),
        (1111111109, "07081804", "68084774", "25091201"),
        (1111111111, "14050471", "67062674", "99943326"),
        (1234567890, "89005924", "91819424", "93441116"),
        (2000000000, "69279037", "90698825", "38618901"),
        (20000000000, "65353130", "77737706", "47863826"),
    ],
)
def test_totp_vettori_rfc_6238(secondi: int, sha1: str, sha256: str, sha512: str) -> None:
    assert totp.codice(S_SHA1, quando(secondi), 8, "sha1") == sha1
    assert totp.codice(S_SHA256, quando(secondi), 8, "sha256") == sha256
    assert totp.codice(S_SHA512, quando(secondi), 8, "sha512") == sha512


def test_codice_a_sei_cifre_e_il_default_delle_app() -> None:
    c = totp.codice(S_SHA1, quando(59))
    assert c == "287082" and len(c) == 6  # RFC 6238: i 6 troncati dei vettori a 8 cifre del passo 1


def test_finestra_di_tolleranza_un_passo_per_lato() -> None:
    ora = quando(1_900_000_000)
    centro = totp.contatore_di(ora)
    for scarto, atteso in ((-2, None), (-1, centro - 1), (0, centro), (1, centro + 1), (2, None)):
        proposto = totp.hotp(S_SHA1, centro + scarto)
        assert totp.verifica(S_SHA1, proposto, ora) == atteso, scarto


def test_il_codice_errato_o_malformato_non_passa_e_non_solleva() -> None:
    ora = quando(1_900_000_000)
    giusto = totp.codice(S_SHA1, ora)
    assert totp.verifica(S_SHA1, giusto, ora) is not None  # controllo positivo
    for proposto in (
        "",
        "12345",
        "1234567",
        "abcdef",
        " 123456",
        "١٢٣٤٥٦",
        "12 456",
        giusto + "0",
        "x" * 500,
    ):
        assert totp.verifica(S_SHA1, proposto, ora) is None, repr(proposto)
    sbagliato = f"{(int(giusto) + 1) % 10**6:06d}"
    assert totp.verifica(S_SHA1, sbagliato, ora) is None


def test_anti_replay_un_contatore_si_accetta_una_volta_sola() -> None:
    ora = quando(1_900_000_000)
    giusto = totp.codice(S_SHA1, ora)
    contatore = totp.verifica(S_SHA1, giusto, ora)
    assert contatore == totp.contatore_di(ora)
    assert totp.verifica(S_SHA1, giusto, ora, ultimo_accettato=contatore) is None, "stesso codice: replay"
    precedente = totp.hotp(S_SHA1, contatore - 1)
    assert totp.verifica(S_SHA1, precedente, ora, ultimo_accettato=contatore) is None, "passo piu vecchio"
    successivo = totp.hotp(S_SHA1, contatore + 1)
    assert totp.verifica(S_SHA1, successivo, ora, ultimo_accettato=contatore) == contatore + 1


def test_segreto_casuale_base32_e_uri() -> None:
    a, b = totp.nuovo_segreto(), totp.nuovo_segreto()
    assert len(a) == 20 and a != b
    codificato = totp.base32(a)
    assert "=" not in codificato and codificato.isupper()
    uri = totp.uri_provisioning(a, "alice.prova")
    assert uri.startswith("otpauth://totp/HomeCare%20Management:alice.prova?secret=" + codificato)
    assert "digits=6" in uri and "period=30" in uri and "algorithm=SHA1" in uri


# --- Cifratura a riposo --------------------------------------------------------------------------

T, A = uuid.uuid4(), uuid.uuid4()
CHIAVE_1, CHIAVE_2 = "k" * 32, "m" * 40


def test_cifratura_roundtrip_e_il_segreto_non_compare_in_chiaro() -> None:
    c = totp.Cifratore(CHIAVE_1)
    segreto = totp.nuovo_segreto()
    blocco = c.cifra(segreto, T, A)
    assert segreto not in blocco and len(blocco) == 12 + 20 + 16
    assert c.decifra(blocco, c.versione, T, A) == segreto
    assert c.cifra(segreto, T, A) != blocco, "nonce nuovo a ogni cifratura"
    assert len(c.versione) == 8 and CHIAVE_1 not in c.versione


def test_il_testo_cifrato_e_legato_ad_azienda_e_account() -> None:
    c = totp.Cifratore(CHIAVE_1)
    blocco = c.cifra(totp.nuovo_segreto(), T, A)
    for tenant, account in ((T, uuid.uuid4()), (uuid.uuid4(), A)):
        with pytest.raises(totp.ChiaveNonDisponibile):
            c.decifra(blocco, c.versione, tenant, account)
    manomesso = bytearray(blocco)
    manomesso[-1] ^= 1
    with pytest.raises(totp.ChiaveNonDisponibile):
        c.decifra(bytes(manomesso), c.versione, T, A)
    with pytest.raises(totp.ChiaveNonDisponibile):
        c.decifra(blocco[:10], c.versione, T, A)


def test_rotazione_la_chiave_precedente_decifra_la_nuova_cifra() -> None:
    vecchio = totp.Cifratore(CHIAVE_1)
    segreto = totp.nuovo_segreto()
    blocco, versione = vecchio.cifra(segreto, T, A), vecchio.versione
    nuovo = totp.Cifratore(CHIAVE_2, [CHIAVE_1])
    assert (
        nuovo.versione != versione and nuovo.da_ricifrare(versione) and not nuovo.da_ricifrare(nuovo.versione)
    )
    assert nuovo.decifra(blocco, versione, T, A) == segreto
    senza_precedente = totp.Cifratore(CHIAVE_2)
    with pytest.raises(totp.ChiaveNonDisponibile):
        senza_precedente.decifra(blocco, versione, T, A)
    assert senza_precedente.decifra(nuovo.cifra(segreto, T, A), nuovo.versione, T, A) == segreto


def test_chiave_troppo_corta_rifiutata_senza_citarla() -> None:
    for corta in ("corta", "x" * 31):
        with pytest.raises(ValueError, match="32 byte") as exc:
            totp.Cifratore(corta)
        assert corta not in str(exc.value)
    with pytest.raises(ValueError):
        totp.Cifratore(CHIAVE_1, ["corta"])


def test_contatore_negativo_e_istanti_limite() -> None:
    with pytest.raises(ValueError):
        totp.hotp(S_SHA1, -1)
    ora = datetime(1970, 1, 1, 0, 0, 5, tzinfo=UTC)
    giusto = totp.codice(S_SHA1, ora)
    assert totp.verifica(S_SHA1, giusto, ora) == 0
    assert totp.verifica(S_SHA1, giusto, ora + timedelta(seconds=90)) is None
