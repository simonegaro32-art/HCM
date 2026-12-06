"""Servizio di autenticazione, dominio (W-SEC-003; CA-SEC-003-01, TV-SEC-003; SV-09/SV-10, ST-05).

L'azienda arriva GIA RISOLTA (`autentica(tenant_id, ...)`): la rotta di login non esiste finche il
titolare non decide come si identifica l'azienda. Ruolo applicativo reale (RLS forzata), orologio
finto, Argon2 reale.
Ogni prova negativa ha il suo controllo positivo.
"""

from __future__ import annotations

import asyncio
import base64
import threading
import uuid
from collections.abc import Callable, Iterator
from datetime import timedelta
from typing import Any

import psycopg
import pytest
import structlog

from hcm_backend import audit, autenticazione, contesto, identita, migrate, password, totp
from hcm_backend.account import ConflittoRisorsa, NonAutenticato, RichiestaNonValida
from hcm_backend.autenticazione import (
    CredenzialiNonValide,
    EsitoAccesso,
    PasswordCorrenteErrata,
    TroppiTentativi,
)
from hcm_backend.realtime import Sessione
from tests.account_ambiente import T0, Azienda, azienda_nuova
from tests.auth_ambiente import (
    CHIAVE_SFIDE,
    ORIGINE,
    PWD,
    PWD_2,
    TEMP,
    Banco,
    esegui,
    hash_di,
    leggi,
    revisione,
    utente,
)

pytestmark = pytest.mark.db


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture
def banco(schema: str, app_dsn: str) -> Banco:
    return Banco(schema, app_dsn)


@pytest.fixture
def az(schema: str) -> Azienda:
    return azienda_nuova(schema)


@pytest.fixture
def conta_verifiche(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Una voce per ogni verifica Argon2 eseguita (e per ogni hash calcolato, con prefisso `hash`)."""
    autenticazione.hash_fittizio()  # a freddo calcolerebbe un hash: lo si fa prima di contare
    chiamate: list[str] = []
    vera_verifica, vero_hash = password.verifica, password.calcola_hash

    def verifica(h: str, p: str, *a: Any) -> bool:
        chiamate.append("verifica")
        return vera_verifica(h, p, *a)

    def calcola(p: str, *a: Any) -> str:
        chiamate.append("hash")
        return vero_hash(p, *a)

    monkeypatch.setattr(password, "verifica", verifica)
    monkeypatch.setattr(password, "calcola_hash", calcola)
    return chiamate


def sessione_di(banco: Banco, az: Azienda, account_id: uuid.UUID) -> Sessione:
    """Sessione col ticket emesso alla revisione corrente dell'account (come dopo un accesso completo), con la
    riga di sessione persistente (W-SEC-004: un ticket del server senza sessione non vale)."""
    sid, rev = uuid.uuid4(), revisione(banco.owner, az, account_id)
    with psycopg.connect(banco.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute(
            "INSERT INTO session (id, tenant_id, account_id, client_kind, auth_revision, refresh_digest, "
            "issued_at, absolute_expires_at, last_activity_at) "
            "VALUES (%s, %s, %s, 'android', %s, %s, %s, %s, %s)",
            (sid, az.id, account_id, rev, b"\x01" * 32, T0, T0 + timedelta(days=30), T0),
        )
    ticket = banco.emettitore.emetti(az.id, account_id, rev, sid)
    sessione = banco.emettitore.verifica_ticket(ticket.valore)
    assert sessione is not None
    return sessione


def aut(banco: Banco, az: Azienda, nome: str, pw: str, origine: str = ORIGINE) -> EsitoAccesso:
    async def scenario(engine: Any) -> EsitoAccesso:
        return await banco.servizio(engine).autentica(az.id, nome, pw, origine)

    return esegui(banco.app, scenario)


def esito_aut(
    banco: Banco, az: Azienda, nome: str, pw: str, origine: str = ORIGINE
) -> Exception | EsitoAccesso:
    try:
        return aut(banco, az, nome, pw, origine)
    except Exception as exc:
        return exc


def con_servizio(banco: Banco, azione: Callable[[autenticazione.ServizioAutenticazione], Any]) -> Any:
    async def scenario(engine: Any) -> Any:
        return await azione(banco.servizio(engine))

    return esegui(banco.app, scenario)


def attore_valido(banco: Banco, az: Azienda, ticket: str) -> bool:
    sessione = banco.emettitore.verifica_ticket(ticket)
    if sessione is None:
        return False

    async def scenario(engine: Any) -> bool:
        async with contesto.transazione_async(engine, sessione) as conn:
            return await identita.carica_attore(conn, sessione) is not None

    return esegui(banco.app, scenario)


def attiva_totp(banco: Banco, az: Azienda, account_id: uuid.UUID) -> bytes:
    """Setup e attivazione del TOTP col servizio; restituisce il segreto per generare i codici."""
    sessione = sessione_di(banco, az, account_id)
    config = con_servizio(banco, lambda s: s.totp_setup(sessione))
    segreto = base64.b32decode(config.secret + "=" * (-len(config.secret) % 8))
    banco.avanza(seconds=30)
    codice = totp.codice(segreto, banco.orologio())
    con_servizio(banco, lambda s: s.totp_attiva(sessione, PWD, codice, ORIGINE))
    banco.avanza(seconds=30)  # il codice di attivazione e consumato: i prossimi sono passi successivi
    return segreto


# =============================== accesso con 2FA attiva e disattiva (CA-SEC-003-01) ===================


def test_accesso_senza_totp_restituisce_il_ticket(banco: Banco, az: Azienda) -> None:
    account_id, nome = utente(banco.owner, az)
    esito = aut(banco, az, nome, PWD)
    assert esito.ticket is not None and esito.sfida is None
    sessione = banco.emettitore.verifica_ticket(esito.ticket.valore)
    assert sessione is not None and (sessione.tenant_id, sessione.account_id) == (az.id, account_id)
    assert attore_valido(banco, az, esito.ticket.valore), "il ticket apre l'identita (stato e revisione)"
    assert esito.pubblico().status == "authenticated"


def test_accesso_con_totp_attivo_richiede_il_codice(banco: Banco, az: Azienda) -> None:
    account_id, nome = utente(banco.owner, az)
    segreto = attiva_totp(banco, az, account_id)
    esito = aut(banco, az, nome, PWD)
    assert esito.ticket is None and esito.sfida is not None and esito.sfida.tipo == "totp"
    assert esito.pubblico().status == "totp_required"
    codice = totp.codice(segreto, banco.orologio())
    finale = con_servizio(banco, lambda s: s.verifica_totp(esito.sfida.token, codice, ORIGINE))  # type: ignore[union-attr]
    assert finale.ticket is not None and attore_valido(banco, az, finale.ticket.valore)
    with pytest.raises(CredenzialiNonValide):  # la sfida e monouso
        con_servizio(banco, lambda s: s.verifica_totp(esito.sfida.token, codice, ORIGINE))  # type: ignore[union-attr]


def test_password_giusta_ma_codice_errato_non_da_alcun_ticket(banco: Banco, az: Azienda) -> None:
    account_id, nome = utente(banco.owner, az)
    segreto = attiva_totp(banco, az, account_id)
    esito = aut(banco, az, nome, PWD)
    assert esito.sfida is not None
    giusto = totp.codice(segreto, banco.orologio())
    sbagliato = f"{(int(giusto) + 7) % 10**6:06d}"
    with pytest.raises(CredenzialiNonValide):
        con_servizio(banco, lambda s: s.verifica_totp(esito.sfida.token, sbagliato, ORIGINE))  # type: ignore[union-attr]
    # controllo positivo: la stessa sfida con il codice giusto (tentativi residui) completa l'accesso
    finale = con_servizio(banco, lambda s: s.verifica_totp(esito.sfida.token, giusto, ORIGINE))  # type: ignore[union-attr]
    assert finale.ticket is not None


def test_totp_finestra_un_passo_e_replay_negato(banco: Banco, az: Azienda) -> None:
    account_id, nome = utente(banco.owner, az)
    segreto = attiva_totp(banco, az, account_id)
    adesso = banco.orologio()
    prossimo = totp.hotp(segreto, totp.contatore_di(adesso) + 1)
    due_dopo = totp.hotp(segreto, totp.contatore_di(adesso) + 2)
    sfida = aut(banco, az, nome, PWD).sfida
    assert sfida is not None
    with pytest.raises(CredenzialiNonValide):
        con_servizio(banco, lambda s: s.verifica_totp(sfida.token, due_dopo, ORIGINE))  # fuori finestra
    assert con_servizio(banco, lambda s: s.verifica_totp(sfida.token, prossimo, ORIGINE)).ticket is not None
    nuova = aut(banco, az, nome, PWD).sfida
    assert nuova is not None
    with pytest.raises(CredenzialiNonValide):  # lo stesso codice non si riusa (anti-replay nel database)
        con_servizio(banco, lambda s: s.verifica_totp(nuova.token, prossimo, ORIGINE))
    banco.avanza(seconds=60)
    ora_valido = totp.codice(segreto, banco.orologio())
    assert con_servizio(banco, lambda s: s.verifica_totp(nuova.token, ora_valido, ORIGINE)).ticket is not None


def test_sfida_totp_cinque_tentativi_poi_morta_anche_col_codice_giusto(banco: Banco, az: Azienda) -> None:
    account_id, nome = utente(banco.owner, az)
    segreto = attiva_totp(banco, az, account_id)
    sfida = aut(banco, az, nome, PWD).sfida
    assert sfida is not None
    giusto = totp.codice(segreto, banco.orologio())
    sbagliato = f"{(int(giusto) + 3) % 10**6:06d}"
    esiti = []
    for _ in range(5):
        try:
            con_servizio(banco, lambda s: s.verifica_totp(sfida.token, sbagliato, ORIGINE))
        except Exception as exc:
            esiti.append(type(exc))
            banco.avanza(seconds=20)  # supera l'attesa dello username, resta dentro i 10 minuti della sfida
    assert esiti == [CredenzialiNonValide] * 5
    with pytest.raises(CredenzialiNonValide):
        con_servizio(banco, lambda s: s.verifica_totp(sfida.token, giusto, ORIGINE))
    assert [r[0] for r in leggi(banco.owner, az, "SELECT attempts FROM auth_challenge")] == [5]


def test_i_codici_totp_errati_alimentano_la_limitazione_dello_username(banco: Banco, az: Azienda) -> None:
    """Chi conosce la password non puo provare codici a raffica con un login dopo l'altro."""
    account_id, nome = utente(banco.owner, az)
    attiva_totp(banco, az, account_id)
    bloccato = None
    for _ in range(8):
        try:
            sfida = aut(banco, az, nome, PWD).sfida
            assert sfida is not None
            con_servizio(banco, lambda s: s.verifica_totp(sfida.token, "000000", ORIGINE))  # noqa: B023
        except TroppiTentativi as exc:
            bloccato = exc
            break
        except CredenzialiNonValide:
            continue
    assert bloccato is not None and bloccato.attesa >= 1, "la password giusta non riarma il contatore"


# =============================== primo accesso e cambio obbligatorio (SV-09) ===========================


def test_primo_accesso_cambio_obbligatorio_e_attivazione(banco: Banco, az: Azienda) -> None:
    account_id, nome = utente(banco.owner, az, stato="in_attesa", pw=TEMP, temporanea=True)
    esito = aut(banco, az, nome, TEMP)
    assert esito.ticket is None and esito.sfida is not None and esito.sfida.tipo == "password_change"
    assert esito.pubblico().status == "password_change_required"
    prima = leggi(
        banco.owner, az, "SELECT status, version, auth_revision FROM account WHERE id = %s", account_id
    )[0]
    assert prima == ("in_attesa", 1, 1)
    finale = con_servizio(banco, lambda s: s.cambio_iniziale(esito.sfida.token, PWD_2))  # type: ignore[union-attr]
    assert finale.ticket is not None
    dopo = leggi(
        banco.owner, az, "SELECT status, version, auth_revision FROM account WHERE id = %s", account_id
    )[0]
    assert dopo == ("attivo", 2, 2), "in_attesa -> attivo, versione e revisione avanzano"
    eventi = leggi(
        banco.owner,
        az,
        "SELECT from_status, to_status, reason_code, actor_account_id FROM account_status_event",
    )
    assert eventi == [("in_attesa", "attivo", "primo_accesso", account_id)]
    cred = leggi(
        banco.owner,
        az,
        "SELECT must_change, temp_expires_at FROM credential WHERE account_id = %s",
        account_id,
    )
    assert cred == [(False, None)]
    assert attore_valido(banco, az, finale.ticket.valore)
    # la temporanea non vale piu, la nuova si
    assert isinstance(esito_aut(banco, az, nome, TEMP), CredenzialiNonValide)
    assert aut(banco, az, nome, PWD_2).ticket is not None
    # la sfida e monouso
    with pytest.raises(CredenzialiNonValide):
        con_servizio(banco, lambda s: s.cambio_iniziale(esito.sfida.token, "Altra-Password-Lunga-77"))  # type: ignore[union-attr]


def test_cambio_obbligatorio_rifiuta_password_debole_username_e_temporanea(banco: Banco, az: Azienda) -> None:
    account_id, nome = utente(
        banco.owner, az, stato="in_attesa", pw=TEMP, temporanea=True, username="marta.rossi"
    )
    sfida = aut(banco, az, nome, TEMP).sfida
    assert sfida is not None
    rifiuti = {
        "password1234": password.COMUNE,
        "Breve-1!": password.TROPPO_CORTA,
        "xx-marta.rossi-yy-77": password.CONTIENE_USERNAME,
        TEMP: password.UGUALE_ALLA_PRECEDENTE,
    }
    for proposta, codice in rifiuti.items():
        with pytest.raises(RichiestaNonValida) as exc:
            con_servizio(banco, lambda s: s.cambio_iniziale(sfida.token, proposta))  # noqa: B023
        assert (exc.value.motivo, exc.value.campo) == (codice, "new_password")
    assert leggi(banco.owner, az, "SELECT status FROM account WHERE id = %s", account_id) == [("in_attesa",)]
    assert leggi(banco.owner, az, "SELECT must_change FROM credential") == [(True,)], "nulla e cambiato"
    # controllo positivo: la stessa sfida accetta una password robusta (4 tentativi usati su 5)
    assert con_servizio(banco, lambda s: s.cambio_iniziale(sfida.token, PWD_2)).ticket is not None


def test_cambio_obbligatorio_dopo_reset_su_account_attivo(banco: Banco, az: Azienda) -> None:
    account_id, nome = utente(banco.owner, az, pw=TEMP, temporanea=True)  # attivo, ma con reset in corso
    sfida = aut(banco, az, nome, TEMP).sfida
    assert sfida is not None and sfida.tipo == "password_change"
    finale = con_servizio(banco, lambda s: s.cambio_iniziale(sfida.token, PWD_2))
    assert finale.ticket is not None
    stato = leggi(
        banco.owner, az, "SELECT status, version, auth_revision FROM account WHERE id = %s", account_id
    )
    assert stato == [("attivo", 1, 2)], "nessuna transizione di stato: avanza solo la revisione"
    assert leggi(banco.owner, az, "SELECT count(*) FROM account_status_event") == [(0,)]


def test_dopo_il_cambio_obbligatorio_con_totp_attivo_serve_ancora_il_codice(
    banco: Banco, az: Azienda
) -> None:
    account_id, nome = utente(banco.owner, az)
    segreto = attiva_totp(banco, az, account_id)
    with psycopg.connect(banco.owner) as c:  # reset manuale simulato: password temporanea
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute(
            "UPDATE credential SET password_hash = %s, must_change = true, temp_expires_at = %s",
            (hash_di(TEMP), T0 + timedelta(days=30)),
        )
    sfida = aut(banco, az, nome, TEMP).sfida
    assert sfida is not None and sfida.tipo == "password_change"
    passo = con_servizio(banco, lambda s: s.cambio_iniziale(sfida.token, PWD_2))
    assert passo.ticket is None and passo.sfida is not None and passo.sfida.tipo == "totp"
    codice = totp.codice(segreto, banco.orologio())
    assert (
        con_servizio(banco, lambda s: s.verifica_totp(passo.sfida.token, codice, ORIGINE)).ticket is not None
    )


def test_password_temporanea_scaduta_72_ore_esatte_e_un_secondo_dopo(banco: Banco, az: Azienda) -> None:
    _, nome = utente(
        banco.owner, az, stato="in_attesa", pw=TEMP, temporanea=True, scade=T0 + timedelta(hours=72)
    )
    banco.orologio.ora = T0 + timedelta(hours=72)
    assert aut(banco, az, nome, TEMP).sfida is not None, "alla scadenza esatta vale ancora"
    banco.orologio.ora = T0 + timedelta(hours=72, seconds=1)
    banco.avanza(hours=2)  # fuori da ogni attesa: il contatore dello username decade
    assert isinstance(esito_aut(banco, az, nome, TEMP), CredenzialiNonValide)


# =============================== uniformita del 401 e un solo Argon2 per ramo (ST-05) ==================


def test_sei_casi_stesso_401_e_un_solo_argon2_per_ramo(
    banco: Banco, az: Azienda, conta_verifiche: list[str]
) -> None:
    _, attivo = utente(banco.owner, az)
    _, sospeso = utente(banco.owner, az, stato="sospeso")
    _, disattivato = utente(banco.owner, az, stato="disattivato")
    _, scaduta = utente(
        banco.owner, az, stato="in_attesa", pw=TEMP, temporanea=True, scade=T0 - timedelta(hours=1)
    )
    mancante, senza_cred = utente(banco.owner, az)
    with psycopg.connect(banco.owner) as c:  # account senza credenziale (provisioning incompleto)
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute("DELETE FROM credential WHERE account_id = %s", (mancante,))
    casi = {
        "utente_sconosciuto": ("nessuno.esiste", PWD),
        "password_errata": (attivo, PWD_2),
        "account_sospeso": (sospeso, PWD),
        "account_disattivato": (disattivato, PWD),
        "password_temporanea_scaduta": (scaduta, TEMP),
        "credenziale_assente": (senza_cred, PWD),
        "formato_impossibile": ("Non valido!", PWD),
    }
    risposte = {}
    for motivo, (nome, pw) in casi.items():
        banco.avanza(hours=2)  # ogni caso parte con i contatori a riposo
        conta_verifiche.clear()
        risultato = esito_aut(banco, az, nome, pw)
        assert type(risultato) is CredenzialiNonValide, (motivo, risultato)
        assert conta_verifiche == ["verifica"], f"{motivo}: un solo Argon2, nessun hash ({conta_verifiche})"
        risposte[motivo] = (risultato.status, risultato.voce)
    assert len(set(risposte.values())) == 1, risposte
    assert next(iter(risposte.values())) == (401, ("credenziali_non_valide", "Credenziali non valide"))
    # il motivo vero e solo nell'audit, con codici fissi
    motivi = [
        e.reason_code for e in banco.audit.eventi if e.action_code == "auth.login" and e.outcome == "negato"
    ]
    assert motivi == [
        "utente_sconosciuto", "password_errata", "account_sospeso", "account_disattivato",
        "password_temporanea_scaduta", "credenziale_assente", "utente_sconosciuto",
    ]  # fmt: skip
    # controllo positivo: la password giusta dell'account attivo entra, con un solo Argon2
    banco.avanza(hours=2)
    conta_verifiche.clear()
    assert aut(banco, az, attivo, PWD).ticket is not None
    assert conta_verifiche == ["verifica"]


def test_account_sospeso_con_password_giusta_non_entra_e_non_si_distingue(banco: Banco, az: Azienda) -> None:
    _, sospeso = utente(banco.owner, az, stato="sospeso")
    _, errata = utente(banco.owner, az)
    primo, secondo = esito_aut(banco, az, sospeso, PWD), esito_aut(banco, az, errata, PWD_2)
    assert type(primo) is type(secondo) is CredenzialiNonValide
    assert (primo.status, primo.voce) == (secondo.status, secondo.voce)


def test_riattivazione_non_riabilita_il_ticket_di_prima(banco: Banco, az: Azienda) -> None:
    _, nome = utente(banco.owner, az)
    vecchio = aut(banco, az, nome, PWD).ticket
    assert vecchio is not None and attore_valido(banco, az, vecchio.valore)
    with psycopg.connect(banco.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute("UPDATE account SET status = 'sospeso', auth_revision = auth_revision + 1")
        c.execute("UPDATE account SET status = 'attivo', auth_revision = auth_revision + 1")
    assert not attore_valido(banco, az, vecchio.valore)
    banco.avanza(hours=2)
    nuovo = aut(banco, az, nome, PWD).ticket
    assert nuovo is not None and attore_valido(banco, az, nuovo.valore)


# =============================== limitazione dei tentativi (ST-05) ====================================


def prova_sequenza(banco: Banco, az: Azienda, nome: str, pw: str, passi: list[float]) -> list[Any]:
    """Un tentativo per ogni istante (secondi dall'inizio): sigla dell'esito, con l'attesa per i 429."""
    esiti: list[Any] = []
    base = banco.orologio.ora
    for t in passi:
        banco.orologio.ora = base + timedelta(seconds=t)
        r = esito_aut(banco, az, nome, pw)
        esiti.append(("429", r.attesa) if isinstance(r, TroppiTentativi) else type(r).__name__)
    return esiti


def test_cinque_liberi_poi_attesa_che_raddoppia_fino_a_quindici_minuti(banco: Banco, az: Azienda) -> None:
    _, nome = utente(banco.owner, az)
    liberi = prova_sequenza(banco, az, nome, PWD_2, [0, 0.1, 0.2, 0.3, 0.4])
    assert liberi == ["CredenzialiNonValide"] * 5
    attese = []
    t = 0.4
    for _ in range(12):
        bloccato = esito_aut(banco, az, nome, PWD_2)
        assert isinstance(bloccato, TroppiTentativi), "subito dopo il fallimento: bloccato"
        attese.append(bloccato.attesa)
        banco.avanza(seconds=bloccato.attesa)  # alla scadenza esatta si puo riprovare
        t += bloccato.attesa
        assert type(esito_aut(banco, az, nome, PWD_2)) is CredenzialiNonValide
    assert attese == [1, 2, 4, 8, 16, 32, 64, 128, 256, 512, 900, 900]


def test_password_giusta_durante_il_blocco_non_entra_e_non_chiama_argon2(
    banco: Banco, az: Azienda, conta_verifiche: list[str]
) -> None:
    _, nome = utente(banco.owner, az)
    prova_sequenza(banco, az, nome, PWD_2, [0] * 5)
    conta_verifiche.clear()
    r = esito_aut(banco, az, nome, PWD)  # password GIUSTA, ma bloccato
    assert isinstance(r, TroppiTentativi) and r.status == 429
    assert conta_verifiche == [], "la limitazione precede Argon2"
    banco.avanza(seconds=1)
    assert aut(banco, az, nome, PWD).ticket is not None, "scaduta l'attesa la password giusta entra"
    # e azzera il contatore: di nuovo cinque tentativi liberi
    assert prova_sequenza(banco, az, nome, PWD_2, [2] * 5) == ["CredenzialiNonValide"] * 5


def test_username_inesistente_si_limita_come_uno_esistente(banco: Banco, az: Azienda) -> None:
    _, vero = utente(banco.owner, az)
    sequenza = [0, 0, 0, 0, 0, 0, 1.0, 1.0, 3.0, 3.0]
    per_vero = prova_sequenza(banco, az, vero, PWD_2, sequenza)
    banco.avanza(hours=3)
    per_falso = prova_sequenza(banco, az, "non.esiste", PWD_2, sequenza)
    assert per_vero == per_falso
    assert per_vero[5] == ("429", 1) and "TroppiTentativi" not in per_vero


def test_nessun_blocco_permanente_il_contatore_decade_dopo_un_ora_di_quiete(
    banco: Banco, az: Azienda
) -> None:
    _, nome = utente(banco.owner, az)
    for _ in range(20):  # molte richieste respinte, poi l'attesa massima
        esito_aut(banco, az, nome, PWD_2)
        banco.avanza(seconds=900)
    r = esito_aut(banco, az, nome, PWD_2)
    assert type(r) is CredenzialiNonValide, "ogni 15 minuti si puo ritentare: mai un blocco permanente"
    banco.avanza(hours=2)
    assert prova_sequenza(banco, az, nome, PWD_2, [0] * 5) == ["CredenzialiNonValide"] * 5, (
        "ricomincia da zero"
    )
    banco.avanza(hours=2)
    assert aut(banco, az, nome, PWD).ticket is not None


def test_richieste_parallele_non_superano_il_limite(
    banco: Banco, az: Azienda, conta_verifiche: list[str]
) -> None:
    """Il tentativo si prenota PRIMA di verificare: otto richieste simultanee, al massimo cinque Argon2."""
    _, nome = utente(banco.owner, az)

    async def scenario(engine: Any) -> list[Any]:
        s = banco.servizio(engine)
        return list(
            await asyncio.gather(
                *(s.autentica(az.id, nome, PWD_2, f"198.51.100.{i}") for i in range(8)),
                return_exceptions=True,
            )
        )

    esiti = esegui(banco.app, scenario)
    assert sum(isinstance(e, CredenzialiNonValide) for e in esiti) == 5
    assert sum(isinstance(e, TroppiTentativi) for e in esiti) == 3
    assert conta_verifiche.count("verifica") == 5


def test_rifiuti_gia_limitati_scrivono_un_solo_evento_per_finestra(
    banco: Banco, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    """W-SEC-009: il registro e immutabile, quindi un attaccante non autenticato non puo far crescere la
    tabella con ogni richiesta respinta: oltre la soglia, UN evento `troppi_tentativi` per azienda, azione e
    finestra (le credenziali errate prima della soglia restano eventi singoli)."""
    _, nome = utente(banco.owner, az)
    sql_limitati = (
        "SELECT count(*) FROM security_audit_event WHERE action_code = 'auth.login' "
        "AND reason_code = 'troppi_tentativi'"
    )
    sql_errate = (
        "SELECT count(*) FROM security_audit_event WHERE action_code = 'auth.login' "
        "AND reason_code = 'password_errata'"
    )
    for _ in range(5):
        assert type(esito_aut(banco, az, nome, PWD_2)) is CredenzialiNonValide
    assert leggi(banco.owner, az, sql_errate) == [(5,)], "prima della soglia: un evento per tentativo"
    assert leggi(banco.owner, az, sql_limitati) == [(0,)]
    for _ in range(12):
        assert isinstance(esito_aut(banco, az, nome, PWD_2), TroppiTentativi)
    assert leggi(banco.owner, az, sql_limitati) == [(1,)], "12 rifiuti limitati: una sola riga"
    assert leggi(banco.owner, az, sql_errate) == [(5,)]
    # controllo positivo: con la finestra azzerata (una finestra nuova) il rifiuto si registra ancora
    monkeypatch.setattr(autenticazione, "AGGREGAZIONE_LIMITATI", timedelta(0))
    assert isinstance(esito_aut(banco, az, nome, PWD_2), TroppiTentativi)
    assert leggi(banco.owner, az, sql_limitati) == [(2,)]


SQL_ALERT_LOGIN = (
    "SELECT subject_ref, state, occurrences FROM security_alert WHERE rule_code = 'login_falliti_ripetuti'"
)


def test_raffica_di_codici_totp_errati_apre_l_alert_end_to_end(banco: Banco, az: Azienda) -> None:
    """W-SEC-009, flusso reale: chi conosce la password e prova codici a raffica viene limitato e la Direzione
    ha l'alert, anche se il limitatore lascia passare pochi fallimenti e `troppi_tentativi` e unico per
    finestra."""
    account_id, nome = utente(banco.owner, az)
    attiva_totp(banco, az, account_id)
    altro_id, altro_nome = utente(banco.owner, az)
    assert leggi(banco.owner, az, SQL_ALERT_LOGIN) == [], "nessun alert prima della raffica"
    limitato = False
    for _ in range(12):
        try:
            sfida = aut(banco, az, nome, PWD).sfida
            assert sfida is not None
            con_servizio(banco, lambda s: s.verifica_totp(sfida.token, "000000", ORIGINE))  # noqa: B023
        except TroppiTentativi:
            limitato = True
            break
        except CredenzialiNonValide:
            continue
    assert limitato, "la raffica viene limitata"
    assert [(r[0], r[1]) for r in leggi(banco.owner, az, SQL_ALERT_LOGIN)] == [(account_id, "aperto")]
    # controllo negativo: un altro account non toccato non ha alert; e l'altro login resta possibile
    assert altro_id not in {r[0] for r in leggi(banco.owner, az, SQL_ALERT_LOGIN)}
    assert aut(banco, az, altro_nome, PWD, origine="198.51.100.77").ticket is not None


def test_raffica_di_password_errate_su_username_noto_apre_l_alert_end_to_end(
    banco: Banco, az: Azienda
) -> None:
    account_id, nome = utente(banco.owner, az)
    _, innocente = utente(banco.owner, az)
    errate = 0
    for i in range(60):
        r = esito_aut(banco, az, nome, PWD_2, origine=f"198.51.100.{i}")
        if isinstance(r, TroppiTentativi):
            banco.avanza(seconds=r.attesa + 1)  # si rispetta l'attesa: e il massimo che il limitatore concede
        else:
            errate += 1
        if leggi(banco.owner, az, SQL_ALERT_LOGIN):
            break
    assert [r[0] for r in leggi(banco.owner, az, SQL_ALERT_LOGIN)] == [account_id], (
        "alert sull'account preso di mira"
    )
    assert errate >= 1
    # negativo: pochi errori di un utente distratto non aprono nulla
    for i in range(3):
        assert type(esito_aut(banco, az, innocente, PWD_2, origine=f"203.0.113.{i}")) is CredenzialiNonValide
        banco.avanza(seconds=30)
    assert account_id in {r[0] for r in leggi(banco.owner, az, SQL_ALERT_LOGIN)}
    assert len(leggi(banco.owner, az, SQL_ALERT_LOGIN)) == 1


def test_aggregazione_dei_limitati_ramo_segnaposto_totp_e_secondo_soggetto(banco: Banco, az: Azienda) -> None:
    segnaposto = uuid.UUID("00000000-0000-0000-0000-00000000fa11")
    sql = (
        "SELECT count(*) FROM security_audit_event "
        "WHERE action_code = %s AND reason_code = 'troppi_tentativi'"
    )

    # ramo del codice azienda ignoto (segnaposto): dopo la soglia, tanti rifiuti limitati, una sola riga
    async def scenario(engine: Any) -> list[Any]:
        s = banco.servizio(engine)
        esiti = []
        for _ in range(12):
            try:
                await s.accedi("CODICE-INESISTENTE", "mario.rossi", PWD_2, ORIGINE)
            except Exception as exc:
                esiti.append(type(exc))
        return esiti

    esiti = esegui(banco.app, scenario)
    assert TroppiTentativi in esiti and CredenzialiNonValide in esiti
    assert leggi(banco.owner, Azienda(segnaposto, az.s1, az.s2), sql, "auth.login") == [(1,)]
    # soggetto noto (TOTP): una riga per soggetto, e un secondo soggetto ne ha una propria
    a1, _ = utente(banco.owner, az)
    a2, _ = utente(banco.owner, az)

    async def limitati(engine: Any) -> None:
        s = banco.servizio(engine)
        for soggetto in (a1, a1, a1, a2, a2):
            await s._audit_limitato("auth.totp_verify", az.id, soggetto, None)

    esegui(banco.app, limitati)
    righe = leggi(
        banco.owner,
        az,
        "SELECT subject_account_ref FROM security_audit_event WHERE action_code = 'auth.totp_verify' "
        "AND reason_code = 'troppi_tentativi' ORDER BY 1",
    )
    assert sorted(r[0] for r in righe) == sorted([a1, a2])


def test_limite_per_origine_venti_falliti_ogni_dieci_minuti(banco: Banco, az: Azienda) -> None:
    for i in range(20):  # venti username diversi dalla stessa origine: nessuno supera il proprio limite
        assert type(esito_aut(banco, az, f"utente.{i:02d}", PWD_2)) is CredenzialiNonValide
    r = esito_aut(banco, az, "utente.nuovo", PWD_2)
    assert isinstance(r, TroppiTentativi) and 590 <= r.attesa <= 600
    _, vero = utente(banco.owner, az)
    assert isinstance(esito_aut(banco, az, vero, PWD), TroppiTentativi), (
        "bloccata l'origine, anche con password giusta"
    )
    assert aut(banco, az, vero, PWD, origine="198.51.100.99").ticket is not None, (
        "un'altra origine non e toccata"
    )
    banco.avanza(seconds=601)
    assert aut(banco, az, vero, PWD).ticket is not None, "finita la finestra l'origine riparte"


def test_i_successi_non_consumano_il_limite_dell_origine(banco: Banco, az: Azienda) -> None:
    _, nome = utente(banco.owner, az)
    for _ in range(22):  # piu del limite per origine
        assert aut(banco, az, nome, PWD).ticket is not None


def test_limitazione_separata_per_azienda(banco: Banco, schema: str) -> None:
    a, b = azienda_nuova(schema), azienda_nuova(schema)
    utente(banco.owner, a, username="omonimo")
    utente(banco.owner, b, username="omonimo", pw=PWD_2)
    prova_sequenza(banco, a, "omonimo", PWD_2, [0] * 5)  # cinque falliti in A
    assert isinstance(esito_aut(banco, a, "omonimo", PWD), TroppiTentativi), "A e bloccata"
    assert aut(banco, b, "omonimo", PWD_2).ticket is not None, "B non risente di A"
    banco.avanza(seconds=2)
    assert type(esito_aut(banco, b, "omonimo", PWD)) is CredenzialiNonValide, "la password di A non vale in B"
    assert aut(banco, a, "omonimo", PWD).ticket is not None


# =============================== sfide: scadenza, revisione, forma ====================================


def test_sfida_scade_dopo_dieci_minuti(banco: Banco, az: Azienda) -> None:
    _, nome = utente(banco.owner, az, stato="in_attesa", pw=TEMP, temporanea=True)
    sfida = aut(banco, az, nome, TEMP).sfida
    assert sfida is not None and sfida.scade_il == T0 + timedelta(minutes=10)
    banco.orologio.ora = T0 + timedelta(minutes=10)
    with pytest.raises(CredenzialiNonValide):
        con_servizio(banco, lambda s: s.cambio_iniziale(sfida.token, PWD_2))
    banco.orologio.ora = T0 + timedelta(minutes=10) - timedelta(seconds=1)
    assert con_servizio(banco, lambda s: s.cambio_iniziale(sfida.token, PWD_2)).ticket is not None


def test_una_nuova_sfida_annulla_la_precedente(banco: Banco, az: Azienda) -> None:
    _, nome = utente(banco.owner, az, stato="in_attesa", pw=TEMP, temporanea=True)
    prima = aut(banco, az, nome, TEMP).sfida
    seconda = aut(banco, az, nome, TEMP).sfida
    assert prima is not None and seconda is not None and prima.token != seconda.token
    with pytest.raises(CredenzialiNonValide):
        con_servizio(banco, lambda s: s.cambio_iniziale(prima.token, PWD_2))
    assert con_servizio(banco, lambda s: s.cambio_iniziale(seconda.token, PWD_2)).ticket is not None


def test_sfida_legata_alla_revisione_un_reset_o_una_sospensione_la_invalidano(
    banco: Banco, az: Azienda
) -> None:
    _, nome = utente(banco.owner, az, stato="in_attesa", pw=TEMP, temporanea=True)
    sfida = aut(banco, az, nome, TEMP).sfida
    assert sfida is not None
    with psycopg.connect(banco.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute(
            "UPDATE account SET auth_revision = auth_revision + 1"
        )  # es. reset da parte dell'amministratore
    with pytest.raises(CredenzialiNonValide):
        con_servizio(banco, lambda s: s.cambio_iniziale(sfida.token, PWD_2))


def test_sfida_di_account_sospeso_nel_frattempo_non_vale(banco: Banco, az: Azienda) -> None:
    _, nome = utente(banco.owner, az, stato="in_attesa", pw=TEMP, temporanea=True)
    sfida = aut(banco, az, nome, TEMP).sfida
    assert sfida is not None
    with psycopg.connect(banco.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute(
            "UPDATE account SET status = 'sospeso'"
        )  # senza avanzare la revisione: lo stato conta comunque
    with pytest.raises(CredenzialiNonValide):
        con_servizio(banco, lambda s: s.cambio_iniziale(sfida.token, PWD_2))


def test_il_database_conserva_solo_il_digest_della_sfida(banco: Banco, az: Azienda) -> None:
    _, nome = utente(banco.owner, az, stato="in_attesa", pw=TEMP, temporanea=True)
    sfida = aut(banco, az, nome, TEMP).sfida
    assert sfida is not None
    righe = leggi(banco.owner, az, "SELECT token_digest, kind FROM auth_challenge")
    assert len(righe) == 1 and righe[0][1] == "password_change" and len(bytes(righe[0][0])) == 32
    grezzo = autenticazione.leggi_token(sfida.token, CHIAVE_SFIDE)
    assert grezzo is not None and grezzo[0] == az.id and bytes(righe[0][0]) == grezzo[1]
    assert sfida.token.encode() not in bytes(righe[0][0])


@pytest.mark.parametrize(
    "difetto",
    ["vuoto", "corto", "lungo", "caratteri", "azienda_altrui", "azienda_nulla", "casuale", "base64_errato"],
)
def test_sfide_malformate_o_altrui_stessa_risposta(
    banco: Banco, az: Azienda, schema: str, difetto: str
) -> None:
    _, nome = utente(banco.owner, az, stato="in_attesa", pw=TEMP, temporanea=True)
    sfida = aut(banco, az, nome, TEMP).sfida
    assert sfida is not None
    altra = azienda_nuova(schema)
    casi = {
        "vuoto": "",
        "corto": sfida.token[:10],
        "lungo": sfida.token + "AAAA",
        "caratteri": "!" * 64,
        "azienda_altrui": autenticazione.nuovo_token(altra.id, CHIAVE_SFIDE)[0][:22] + sfida.token[22:],
        "azienda_nulla": autenticazione.nuovo_token(uuid.UUID(int=0), CHIAVE_SFIDE)[0],
        "casuale": autenticazione.nuovo_token(az.id, CHIAVE_SFIDE)[0],
        "base64_errato": "=" * 64,
    }
    with pytest.raises(CredenzialiNonValide) as exc:
        con_servizio(banco, lambda s: s.cambio_iniziale(casi[difetto], PWD_2))
    assert (exc.value.status, exc.value.voce) == (401, ("credenziali_non_valide", "Credenziali non valide"))
    with pytest.raises(CredenzialiNonValide):
        con_servizio(banco, lambda s: s.verifica_totp(casi[difetto], "123456", ORIGINE))
    # controllo positivo: la sfida vera, dopo tutti i rifiuti, e ancora valida
    assert con_servizio(banco, lambda s: s.cambio_iniziale(sfida.token, PWD_2)).ticket is not None


# =============================== cambio password dell'utente autenticato ==============================


def test_cambio_password_revoca_le_altre_sessioni_e_da_un_ticket_nuovo(banco: Banco, az: Azienda) -> None:
    account_id, nome = utente(banco.owner, az)
    vecchio = aut(banco, az, nome, PWD).ticket
    assert vecchio is not None
    sessione = banco.emettitore.verifica_ticket(vecchio.valore)
    assert sessione is not None
    nuovo = con_servizio(banco, lambda s: s.cambia_password(sessione, PWD, PWD_2, ORIGINE))
    assert not attore_valido(banco, az, vecchio.valore), "il ticket precedente e revocato (auth_revision + 1)"
    assert attore_valido(banco, az, nuovo.ticket)
    assert revisione(banco.owner, az, account_id) == 2
    assert isinstance(esito_aut(banco, az, nome, PWD), CredenzialiNonValide)
    assert aut(banco, az, nome, PWD_2).ticket is not None
    assert [e.outcome for e in banco.audit.eventi if e.action_code == "auth.password_change"] == [
        "consentito"
    ]


def test_cambio_password_rifiuti(banco: Banco, az: Azienda) -> None:
    account_id, nome = utente(banco.owner, az, username="luigi.verdi")
    sessione = sessione_di(banco, az, account_id)
    with pytest.raises(PasswordCorrenteErrata) as sbagliata:
        con_servizio(banco, lambda s: s.cambia_password(sessione, PWD_2, "Altra-Lunga-Password-33", ORIGINE))
    assert sbagliata.value.status == 403
    for proposta, codice in (
        ("password1234", password.COMUNE),
        ("corta", password.TROPPO_CORTA),
        ("Luigi.Verdi-2030-x", password.CONTIENE_USERNAME),
    ):
        with pytest.raises(RichiestaNonValida) as debole:
            con_servizio(banco, lambda s: s.cambia_password(sessione, PWD, proposta, ORIGINE))  # noqa: B023
        assert debole.value.motivo == codice
    with pytest.raises(RichiestaNonValida) as uguale:
        con_servizio(banco, lambda s: s.cambia_password(sessione, PWD, PWD, ORIGINE))
    assert uguale.value.motivo == password.UGUALE_ALLA_PRECEDENTE
    assert revisione(banco.owner, az, account_id) == 1, "nessun rifiuto ha cambiato nulla"
    assert aut(banco, az, nome, PWD).ticket is not None, "controllo positivo: la password e rimasta"


def test_cambio_password_limitato_come_il_login(
    banco: Banco, az: Azienda, conta_verifiche: list[str]
) -> None:
    """La password corrente non si prova a raffica nemmeno con un ticket rubato."""
    account_id, _ = utente(banco.owner, az)
    sessione = sessione_di(banco, az, account_id)
    for _ in range(5):
        with pytest.raises(PasswordCorrenteErrata):
            con_servizio(
                banco, lambda s: s.cambia_password(sessione, PWD_2, "Nuova-Lunga-Password-33", ORIGINE)
            )
    conta_verifiche.clear()
    with pytest.raises(TroppiTentativi):
        con_servizio(banco, lambda s: s.cambia_password(sessione, PWD, "Nuova-Lunga-Password-33", ORIGINE))
    assert conta_verifiche == []


def test_cambio_password_con_ticket_di_revisione_vecchia_e_401(banco: Banco, az: Azienda) -> None:
    account_id, _ = utente(banco.owner, az)
    sessione = sessione_di(banco, az, account_id)
    con_servizio(banco, lambda s: s.cambia_password(sessione, PWD, PWD_2, ORIGINE))
    with pytest.raises(NonAutenticato):
        con_servizio(banco, lambda s: s.cambia_password(sessione, PWD_2, "Terza-Password-Lunga-91", ORIGINE))


# =============================== TOTP: setup, attivazione, disattivazione =============================


def test_totp_setup_attivazione_e_revisione(banco: Banco, az: Azienda) -> None:
    account_id, _ = utente(banco.owner, az)
    sessione = sessione_di(banco, az, account_id)
    config = con_servizio(banco, lambda s: s.totp_setup(sessione))
    assert config.otpauth_uri.startswith("otpauth://totp/") and config.secret in config.otpauth_uri
    riga = leggi(banco.owner, az, "SELECT encrypted_secret, key_version, enabled_at FROM totp_credential")[0]
    assert riga[2] is None, "non attivo fino alla prova"
    segreto = base64.b32decode(config.secret + "=" * (-len(config.secret) % 8))
    assert segreto not in bytes(riga[0]) and riga[1] == banco.cifratore.versione
    with pytest.raises(RichiestaNonValida) as errato:
        con_servizio(banco, lambda s: s.totp_attiva(sessione, PWD, "000000", ORIGINE))
    assert (errato.value.motivo, errato.value.campo) == ("codice_non_valido", "code")
    assert revisione(banco.owner, az, account_id) == 1
    codice = totp.codice(segreto, banco.orologio())
    nuovo = con_servizio(banco, lambda s: s.totp_attiva(sessione, PWD, codice, ORIGINE))
    assert revisione(banco.owner, az, account_id) == 2
    assert not attore_valido(banco, az, banco.emettitore.emetti(az.id, account_id, 1).valore)
    assert attore_valido(banco, az, nuovo.ticket)
    with pytest.raises(ConflittoRisorsa):  # gia attivo: il segreto non si sostituisce di nascosto
        con_servizio(banco, lambda s: s.totp_setup(sessione_di(banco, az, account_id)))
    assert leggi(banco.owner, az, "SELECT last_accepted_counter FROM totp_credential")[0][
        0
    ] == totp.contatore_di(banco.orologio())


def test_totp_attivazione_senza_setup_e_conflitto(banco: Banco, az: Azienda) -> None:
    account_id, _ = utente(banco.owner, az)
    with pytest.raises(ConflittoRisorsa):
        con_servizio(
            banco, lambda s: s.totp_attiva(sessione_di(banco, az, account_id), PWD, "123456", ORIGINE)
        )


def test_totp_disattivazione_richiede_password_e_codice(banco: Banco, az: Azienda) -> None:
    account_id, nome = utente(banco.owner, az)
    segreto = attiva_totp(banco, az, account_id)
    sessione = sessione_di(banco, az, account_id)
    codice = totp.codice(segreto, banco.orologio())
    with pytest.raises(PasswordCorrenteErrata):
        con_servizio(banco, lambda s: s.totp_disattiva(sessione, PWD_2, codice, ORIGINE))
    with pytest.raises(RichiestaNonValida):
        con_servizio(banco, lambda s: s.totp_disattiva(sessione, PWD, "000000", ORIGINE))
    assert leggi(banco.owner, az, "SELECT count(*) FROM totp_credential") == [(1,)], "nulla e cambiato"
    nuovo = con_servizio(banco, lambda s: s.totp_disattiva(sessione, PWD, codice, ORIGINE))
    assert leggi(banco.owner, az, "SELECT count(*) FROM totp_credential") == [(0,)]
    assert attore_valido(banco, az, nuovo.ticket)
    banco.avanza(hours=2)
    assert aut(banco, az, nome, PWD).ticket is not None, "disattivo: il login torna a password sola"
    with pytest.raises(ConflittoRisorsa):
        con_servizio(
            banco, lambda s: s.totp_disattiva(sessione_di(banco, az, account_id), PWD, codice, ORIGINE)
        )


def test_dopo_la_disattivazione_il_setup_genera_un_segreto_nuovo(banco: Banco, az: Azienda) -> None:
    account_id, _ = utente(banco.owner, az)
    segreto = attiva_totp(banco, az, account_id)
    codice = totp.codice(segreto, banco.orologio())
    con_servizio(banco, lambda s: s.totp_disattiva(sessione_di(banco, az, account_id), PWD, codice, ORIGINE))
    sessione = sessione_di(banco, az, account_id)
    nuovo = con_servizio(banco, lambda s: s.totp_setup(sessione))
    assert nuovo.secret != totp.base32(segreto)


def test_rotazione_della_chiave_totp_ricifra_alla_prima_verifica(banco: Banco, az: Azienda) -> None:
    account_id, nome = utente(banco.owner, az)
    segreto = attiva_totp(banco, az, account_id)
    prima = leggi(banco.owner, az, "SELECT key_version FROM totp_credential")[0][0]
    ruotato = totp.Cifratore("n" * 40, [("o" * 40)])  # chiave nuova, la vecchia solo per decifrare
    assert ruotato.versione != prima
    sfida = esegui(banco.app, lambda e: banco.servizio(e, ruotato).autentica(az.id, nome, PWD, ORIGINE)).sfida
    assert sfida is not None
    codice = totp.codice(segreto, banco.orologio())
    finale = esegui(
        banco.app, lambda e: banco.servizio(e, ruotato).verifica_totp(sfida.token, codice, ORIGINE)
    )
    assert finale.ticket is not None
    dopo = leggi(banco.owner, az, "SELECT key_version FROM totp_credential")[0][0]
    assert dopo == ruotato.versione, "ricifrato con la chiave corrente"
    # senza la chiave precedente il vecchio testo cifrato non si decifra (errore fisso, mai un 500)
    solo_nuova = totp.Cifratore("z" * 40)
    sfida2 = esegui(
        banco.app, lambda e: banco.servizio(e, solo_nuova).autentica(az.id, nome, PWD, ORIGINE)
    ).sfida
    assert sfida2 is not None
    with pytest.raises(CredenzialiNonValide):
        esegui(
            banco.app, lambda e: banco.servizio(e, solo_nuova).verifica_totp(sfida2.token, codice, ORIGINE)
        )


# =============================== audit e log senza segreti ============================================


def test_audit_e_log_senza_credenziali_codici_token_username_o_origine(
    banco: Banco, az: Azienda, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    account_id, nome = utente(banco.owner, az, username="clara.bianchi")
    _, temp_nome = utente(banco.owner, az, stato="in_attesa", pw=TEMP, temporanea=True, username="dario.neri")
    segreti: list[str] = [PWD, PWD_2, TEMP, nome, temp_nome, ORIGINE, "Nuova-Lunga-Password-33"]
    with structlog.testing.capture_logs() as log:
        esito_aut(banco, az, nome, PWD_2)  # errata
        esito_aut(banco, az, "clara.inesistente", PWD)  # ignoto
        segreti.append("clara.inesistente")
        sfida = aut(banco, az, temp_nome, TEMP).sfida
        assert sfida is not None
        segreti.append(sfida.token)
        with pytest.raises(RichiestaNonValida):
            con_servizio(banco, lambda s: s.cambio_iniziale(sfida.token, "password1234"))
        segreti.append("password1234")
        finale = con_servizio(banco, lambda s: s.cambio_iniziale(sfida.token, PWD_2))
        assert finale.ticket is not None
        segreti.append(finale.ticket.valore)
        banco.avanza(hours=2)
        segreto = attiva_totp(banco, az, account_id)
        segreti += [totp.base32(segreto), segreto.hex()]
        for _ in range(7):  # fino al blocco
            esito_aut(banco, az, nome, PWD_2)
        banco.avanza(hours=2)
        sfida_totp = aut(banco, az, nome, PWD).sfida
        assert sfida_totp is not None
        segreti.append(sfida_totp.token)
        codice = totp.codice(segreto, banco.orologio())
        segreti.append(codice)
        con_servizio(banco, lambda s: s.verifica_totp(sfida_totp.token, codice, ORIGINE))
    fuori = capfd.readouterr()
    # W-SEC-009: anche le righe scritte davvero nel registro di sicurezza (tutte le colonne)
    righe_db = leggi(banco.owner, az, "SELECT * FROM security_audit_event ORDER BY occurred_at")
    assert len(righe_db) == len(banco.audit.eventi) > 0
    tracce = repr(log) + caplog.text + fuori.out + fuori.err + repr(banco.audit.eventi) + repr(righe_db)
    for segreto_prova in segreti:
        assert segreto_prova not in tracce, f"compare nei log o nell'audit: {segreto_prova[:6]}..."
    assert "$argon2" not in tracce and "clara" not in tracce and "dario" not in tracce
    azioni = {e.action_code for e in banco.audit.eventi}
    assert {
        "auth.login",
        "auth.password_initial_change",
        "auth.totp_setup",
        "auth.totp_activate",
        "auth.totp_verify",
    } <= azioni
    esiti = {(e.outcome, e.reason_code) for e in banco.audit.eventi if e.action_code == "auth.login"}
    assert ("negato", "password_errata") in esiti and ("negato", "utente_sconosciuto") in esiti
    assert ("negato", "troppi_tentativi") in esiti and ("consentito", "") in esiti
    for e in banco.audit.eventi:
        assert e.tenant_ref == az.id and isinstance(e, audit.EventoAudit)
        assert set(vars(e)) == {
            "action_code", "actor_ref", "tenant_ref", "target_ref", "scope_site_id", "outcome",
            "correlation_id", "reason_code", "attore_verificato", "object_code",
            "target_type", "subject_account_ref", "actor_kind", "client_kind",  # W-SEC-009: codici e UUID
        }  # fmt: skip
    ignoti = [e for e in banco.audit.eventi if e.reason_code == "utente_sconosciuto"]
    assert ignoti and all(
        e.actor_ref is None and e.target_ref is None and not e.attore_verificato for e in ignoti
    )


# =============================== revisione 1: concorrenza su stato e auth_revision ====================

DISATTIVA = (
    "UPDATE account SET status = 'disattivato', version = version + 1, auth_revision = auth_revision + 1"
)
RESET = "UPDATE account SET version = version + 1, auth_revision = auth_revision + 1"


def durante(
    monkeypatch: pytest.MonkeyPatch, banco: Banco, az: Azienda, bersaglio: uuid.UUID, sql: str, *, lento: bool
) -> list[str]:
    """Il cambio concorrente arriva nella finestra fra le due transazioni del servizio (mentre gira Argon2).

    Con `lento` la transazione concorrente resta aperta (blocca la riga dell'account) e si conferma dopo
    0,8 s: la seconda transazione del servizio deve ATTENDERE il blocco e poi rifiutare. Senza, e gia
    confermata."""
    eventi: list[str] = []
    vera_calcola, vera_verifica = password.calcola_hash, password.verifica

    def scatta() -> None:
        if eventi:
            return
        eventi.append("cambio")
        c = psycopg.connect(banco.owner)
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute(sql + " WHERE id = %s", (bersaglio,))

        def conferma() -> None:
            c.commit()
            c.close()

        if lento:
            threading.Timer(0.8, conferma).start()
        else:
            conferma()

    def calcola(p: str, *a: Any) -> str:
        scatta()
        return vera_calcola(p, *a)

    def verifica(h: str, p: str, *a: Any) -> bool:
        scatta()
        return vera_verifica(h, p, *a)

    monkeypatch.setattr(password, "calcola_hash", calcola)
    monkeypatch.setattr(password, "verifica", verifica)
    return eventi


def hash_salvato(banco: Banco, az: Azienda, account_id: uuid.UUID) -> str:
    return str(
        leggi(banco.owner, az, "SELECT password_hash FROM credential WHERE account_id = %s", account_id)[0][0]
    )


@pytest.mark.parametrize("lento", [False, True])
@pytest.mark.parametrize("cambio", ["disattivazione", "reset"])
def test_cambio_iniziale_non_riporta_ad_attivo_un_account_cambiato_in_concorrenza(
    banco: Banco, az: Azienda, monkeypatch: pytest.MonkeyPatch, cambio: str, lento: bool
) -> None:
    account_id, nome = utente(banco.owner, az, stato="in_attesa", pw=TEMP, temporanea=True)
    sfida = aut(banco, az, nome, TEMP).sfida
    assert sfida is not None
    prima = hash_salvato(banco, az, account_id)
    sql = DISATTIVA if cambio == "disattivazione" else RESET
    eventi = durante(monkeypatch, banco, az, account_id, sql, lento=lento)
    with pytest.raises(CredenzialiNonValide):
        con_servizio(banco, lambda s: s.cambio_iniziale(sfida.token, PWD_2))
    assert eventi == ["cambio"]
    stato = leggi(banco.owner, az, "SELECT status FROM account WHERE id = %s", account_id)[0][0]
    assert stato == ("disattivato" if cambio == "disattivazione" else "in_attesa"), "mai riportato ad attivo"
    assert hash_salvato(banco, az, account_id) == prima, "la password non e stata sostituita"
    assert leggi(banco.owner, az, "SELECT count(*) FROM account_status_event") == [(0,)]
    assert any(e.outcome == "negato" for e in banco.audit.eventi)


@pytest.mark.parametrize("lento", [False, True])
@pytest.mark.parametrize("cambio", ["disattivazione", "reset"])
def test_cambia_password_non_sovrascrive_un_cambio_concorrente(
    banco: Banco, az: Azienda, monkeypatch: pytest.MonkeyPatch, cambio: str, lento: bool
) -> None:
    account_id, _ = utente(banco.owner, az)
    sessione = sessione_di(banco, az, account_id)
    prima = hash_salvato(banco, az, account_id)
    eventi = durante(
        monkeypatch, banco, az, account_id, DISATTIVA if cambio == "disattivazione" else RESET, lento=lento
    )
    with pytest.raises(NonAutenticato):
        con_servizio(banco, lambda s: s.cambia_password(sessione, PWD, PWD_2, ORIGINE))
    assert eventi == ["cambio"]
    stato = leggi(banco.owner, az, "SELECT status, auth_revision FROM account WHERE id = %s", account_id)[0]
    assert stato == ("disattivato" if cambio == "disattivazione" else "attivo", 2)
    assert hash_salvato(banco, az, account_id) == prima


@pytest.mark.parametrize("lento", [False, True])
@pytest.mark.parametrize("cambio", ["disattivazione", "reset"])
def test_attivazione_totp_non_sovrascrive_un_cambio_concorrente(
    banco: Banco, az: Azienda, monkeypatch: pytest.MonkeyPatch, cambio: str, lento: bool
) -> None:
    account_id, _ = utente(banco.owner, az)
    sessione = sessione_di(banco, az, account_id)
    config = con_servizio(banco, lambda s: s.totp_setup(sessione))
    segreto = base64.b32decode(config.secret + "=" * (-len(config.secret) % 8))
    codice = totp.codice(segreto, banco.orologio())
    eventi = durante(
        monkeypatch, banco, az, account_id, DISATTIVA if cambio == "disattivazione" else RESET, lento=lento
    )
    with pytest.raises(NonAutenticato):
        con_servizio(banco, lambda s: s.totp_attiva(sessione, PWD, codice, ORIGINE))
    assert eventi == ["cambio"]
    assert leggi(banco.owner, az, "SELECT enabled_at FROM totp_credential") == [(None,)]
    assert leggi(banco.owner, az, "SELECT auth_revision FROM account WHERE id = %s", account_id) == [(2,)]


@pytest.mark.parametrize("lento", [False, True])
def test_disattivazione_totp_non_sovrascrive_un_cambio_concorrente(
    banco: Banco, az: Azienda, monkeypatch: pytest.MonkeyPatch, lento: bool
) -> None:
    account_id, _ = utente(banco.owner, az)
    segreto = attiva_totp(banco, az, account_id)
    sessione = sessione_di(banco, az, account_id)
    codice = totp.codice(segreto, banco.orologio())
    revisione_prima = revisione(banco.owner, az, account_id)
    eventi = durante(monkeypatch, banco, az, account_id, RESET, lento=lento)
    with pytest.raises(NonAutenticato):
        con_servizio(banco, lambda s: s.totp_disattiva(sessione, PWD, codice, ORIGINE))
    assert eventi == ["cambio"]
    assert leggi(banco.owner, az, "SELECT count(*) FROM totp_credential") == [(1,)], "il TOTP resta attivo"
    assert revisione(banco.owner, az, account_id) == revisione_prima + 1


# =============================== revisione 1: attivazione e disattivazione col controllo password =====


def test_attivazione_totp_password_errata_e_limitata_e_non_consuma_il_codice(
    banco: Banco, az: Azienda
) -> None:
    account_id, nome = utente(banco.owner, az)
    sessione = sessione_di(banco, az, account_id)
    config = con_servizio(banco, lambda s: s.totp_setup(sessione))
    segreto = base64.b32decode(config.secret + "=" * (-len(config.secret) % 8))
    codice = totp.codice(segreto, banco.orologio())
    for _ in range(5):
        with pytest.raises(PasswordCorrenteErrata):
            con_servizio(banco, lambda s: s.totp_attiva(sessione, PWD_2, codice, ORIGINE))
    with pytest.raises(TroppiTentativi):  # anche con la password giusta
        con_servizio(banco, lambda s: s.totp_attiva(sessione, PWD, codice, ORIGINE))
    assert leggi(banco.owner, az, "SELECT enabled_at FROM totp_credential") == [(None,)]
    banco.avanza(minutes=20)
    codice = totp.codice(segreto, banco.orologio())
    assert con_servizio(banco, lambda s: s.totp_attiva(sessione, PWD, codice, ORIGINE)).ticket
    assert nome


# =============================== revisione 1: token di sfida autenticato ==============================


def test_token_con_prefisso_alterato_401_senza_contesto_e_senza_audit_altrui(
    banco: Banco, az: Azienda, schema: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, nome = utente(banco.owner, az, stato="in_attesa", pw=TEMP, temporanea=True)
    sfida = aut(banco, az, nome, TEMP).sfida
    assert sfida is not None
    altra = azienda_nuova(schema)
    grezzo = base64.urlsafe_b64decode(sfida.token + "==")
    alterato = base64.urlsafe_b64encode(altra.id.bytes + grezzo[16:]).rstrip(b"=").decode()
    senza_mac = base64.urlsafe_b64encode(grezzo[:48]).rstrip(b"=").decode()
    banco.audit.eventi.clear()
    aperti: list[Any] = []
    vera = contesto.transazione_async

    def spia(*a: Any, **k: Any) -> Any:
        aperti.append(a[1:])
        return vera(*a, **k)

    monkeypatch.setattr(contesto, "transazione_async", spia)
    meta = len(sfida.token) // 2
    cambiato = sfida.token[:meta] + ("A" if sfida.token[meta] != "A" else "B") + sfida.token[meta + 1 :]
    ultimo = sfida.token[:-1] + ("B" if sfida.token[-1] != "B" else "C")  # bit di riempimento: non canonico
    for difettoso in (alterato, senza_mac, cambiato, ultimo):
        for azione in (
            lambda s, t=difettoso: s.cambio_iniziale(t, PWD_2),
            lambda s, t=difettoso: s.verifica_totp(t, "123456", ORIGINE),
        ):
            with pytest.raises(CredenzialiNonValide):
                con_servizio(banco, azione)
    assert aperti == [], "nessun contesto impostato per un token non autentico"
    assert banco.audit.eventi == [], "nessun audit con il tenant di un'altra azienda"
    # positivo: il token vero, sullo stesso percorso, apre il contesto e funziona
    assert con_servizio(banco, lambda s: s.cambio_iniziale(sfida.token, PWD_2)).ticket is not None
    assert aperti


def test_token_valido_per_un_altra_chiave_non_vale(banco: Banco, az: Azienda) -> None:
    _, nome = utente(banco.owner, az, stato="in_attesa", pw=TEMP, temporanea=True)
    sfida = aut(banco, az, nome, TEMP).sfida
    assert sfida is not None
    assert autenticazione.leggi_token(sfida.token, CHIAVE_SFIDE) is not None
    assert autenticazione.leggi_token(sfida.token, b"x" * 32) is None


# =============================== revisione 1: password temporanea scaduta durante la sfida ============


def test_cambio_iniziale_ricontrolla_la_scadenza_della_temporanea(banco: Banco, az: Azienda) -> None:
    _, nome = utente(
        banco.owner,
        az,
        stato="in_attesa",
        pw=TEMP,
        temporanea=True,
        scade=T0 + timedelta(minutes=5),
    )
    sfida = aut(banco, az, nome, TEMP).sfida
    assert sfida is not None
    banco.avanza(minutes=6)  # la sfida (10 minuti) vale ancora, la temporanea (5) no
    with pytest.raises(CredenzialiNonValide):
        con_servizio(banco, lambda s: s.cambio_iniziale(sfida.token, PWD_2))
    banco.reset()
    sfida2 = aut(banco, az, nome, TEMP).sfida
    assert sfida2 is not None
    banco.avanza(minutes=4)
    assert con_servizio(banco, lambda s: s.cambio_iniziale(sfida2.token, PWD_2)).ticket is not None


def test_l_hash_fittizio_e_pronto_all_avvio(banco: Banco, schema: str, app_dsn: str) -> None:
    autenticazione.hash_fittizio.cache_clear()
    assert autenticazione.hash_fittizio.cache_info().currsize == 0
    con_servizio(banco, lambda s: asyncio.sleep(0))  # costruire il servizio basta
    assert autenticazione.hash_fittizio.cache_info().currsize == 1
