"""Avvisi di incidente: esportazioni anomale e interventi sui dispositivi (W-SEC-012; REQ-SEC-012,
CA-SEC-012-01; TV-SEC-012; HCM-04 §8.3).

API con ruolo applicativo reale (RLS forzata), ticket HMAC veri, PostgreSQL reale; il registro di audit e
quello vero (`RegistroAuditDb`: stessa transazione, stesse regole di avviso). Le esportazioni si simulano
scrivendo gli eventi `privacy.export*` col registro vero: in M03 non esistono rotte di esportazione
(W-SEC-011).
Soglie, finestre, gravita ed elenco dei motivi sono PROVVISORI (TBD-22). Dati sintetici. Ogni prova negativa
ha il suo controllo positivo.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

import psycopg
import pytest
import structlog

from hcm_backend import audit, avvisi, db, dispositivi_altrui, openapi
from tests import test_sessioni_altrui as base
from tests.account_ambiente import Azienda, azienda_nuova
from tests.auth_ambiente import utente
from tests.test_dispositivi_altrui import MOTIVO, eventi, revoca, telefono
from tests.test_sessioni_altrui import A, Amb, D, O, nuovo
from tests.test_wipe_remoto import CORPO, chiedi, stato_wipe

amb = base.amb
az = base.az

pytestmark = pytest.mark.db
EXPORT = f"{avvisi.PREFISSO_EXPORT}.richiesta"
UN_ORA_E_UN_QUARTO = 75


def url_avvisi(az: Azienda) -> str:
    return f"/api/v1/tenants/{az.id}/security/alerts"


def avvisi_di(amb: Amb, az: Azienda, h: dict[str, str]) -> list[dict[str, Any]]:
    r = amb.client.get(url_avvisi(az), headers=h)
    assert r.status_code == 200, r.text
    items: list[dict[str, Any]] = r.json()["items"]
    return items


def regola(amb: Amb, az: Azienda, codice: str) -> list[tuple[Any, ...]]:
    return amb.righe(
        az,
        "SELECT occurrences, state, severity, subject_ref, scope_site_id, event_ref FROM security_alert "
        "WHERE rule_code = %s ORDER BY detected_at",
        codice,
    )


def esporta(
    amb: Amb,
    az: Azienda,
    attore: uuid.UUID,
    n: int = 1,
    *,
    azione: str = EXPORT,
    esito: audit.Esito = "consentito",
    sede: uuid.UUID | None = None,
) -> None:
    """Scrive `n` eventi di esportazione col registro vero e il ruolo applicativo (come fara W-SEC-011)."""

    async def go() -> None:
        engine = db.make_engine(amb.banco.app)
        try:
            for _ in range(n):
                await audit.RegistroAuditDb(engine).registra(
                    audit.EventoAudit(
                        action_code=azione,
                        actor_ref=attore,
                        tenant_ref=az.id,
                        target_ref=None,
                        scope_site_id=sede,
                        outcome=esito,
                        correlation_id=uuid.uuid4().hex,
                        reason_code="" if esito == "consentito" else "permesso_negato",
                    )
                )
        finally:
            await engine.dispose()

    asyncio.run(go())


def semina_vecchi(amb: Amb, az: Azienda, attore: uuid.UUID, n: int, minuti_fa: int) -> None:
    """Esportazioni di prima della finestra, scritte dal migrator (il runtime non puo fornire l'ora)."""
    with psycopg.connect(amb.banco.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        for _ in range(n):
            c.execute(
                "INSERT INTO security_audit_event (tenant_id, occurred_at, actor_kind, actor_ref, "
                "attore_verificato, action_code, outcome, correlation_id) "
                "VALUES (%s, now() - make_interval(mins => %s), 'account', %s, true, %s, 'consentito', %s)",
                (az.id, minuti_fa, attore, EXPORT, uuid.uuid4().hex),
            )


def accesso(amb: Amb, az: Azienda, nome: str) -> dict[str, str]:
    return amb.bearer(amb.login(az, nome))


# --- TV-SEC-012: esportazioni anomale ---------------------------------------------------------------


def test_soglia_export_due_nessun_avviso_tre_avviso_quarto_aumenta_il_contatore(
    amb: Amb, az: Azienda
) -> None:
    a_id, _ = nuovo(amb, az, A)
    _, d_nome = nuovo(amb, az, D, [az.s1, az.s2])
    altro_id, _ = nuovo(amb, az, A)
    hd = accesso(amb, az, d_nome)
    esporta(amb, az, a_id, 2)
    esporta(amb, az, altro_id, 2)  # un altro attore: non si somma
    assert regola(amb, az, "export_anomalo") == [] and avvisi_di(amb, az, hd) == []
    esporta(
        amb, az, a_id, 1, azione=f"{avvisi.PREFISSO_EXPORT}.scarico"
    )  # un'altra azione del prefisso conta
    righe = regola(amb, az, "export_anomalo")
    assert len(righe) == 1
    occorrenze, stato_, gravita, soggetto, sede, evento = righe[0]
    assert (occorrenze, stato_, gravita, soggetto, sede) == (1, "aperto", "media", a_id, None)
    visti = avvisi_di(amb, az, hd)
    assert [(v["rule_code"], v["severity"], v["subject_ref"], v["occurrences"]) for v in visti] == [
        ("export_anomalo", "media", str(a_id), 1)
    ]
    assert visti[0]["event_ref"] == str(evento)
    esporta(amb, az, a_id, 1)
    assert [r[0] for r in regola(amb, az, "export_anomalo")] == [2]  # stesso gruppo: un solo avviso


def test_fuori_finestra_negati_e_altre_azioni_non_contano(amb: Amb, az: Azienda) -> None:
    a_id, _ = nuovo(amb, az, A)
    semina_vecchi(amb, az, a_id, 5, UN_ORA_E_UN_QUARTO)  # fuori dai 60 minuti
    esporta(amb, az, a_id, 5, esito="negato")  # negati: non sono esportazioni riuscite
    esporta(amb, az, a_id, 5, azione="privacy.richiesta")  # fuori dal prefisso
    esporta(amb, az, a_id, 2)
    assert regola(amb, az, "export_anomalo") == []
    esporta(amb, az, a_id, 1)  # positivo: la terza riuscita nella finestra
    assert [r[0] for r in regola(amb, az, "export_anomalo")] == [1]


def test_nessuna_sospensione_ne_blocco_dopo_l_avviso(amb: Amb, az: Azienda) -> None:
    o_id, o_nome = nuovo(amb, az, O)
    t = telefono(amb, az, o_nome)
    prima = amb.righe(az, "SELECT status, auth_revision FROM account WHERE id = %s", o_id)
    esporta(amb, az, o_id, 4)
    assert [r[0] for r in regola(amb, az, "export_anomalo")] == [2]
    assert amb.righe(az, "SELECT status, auth_revision FROM account WHERE id = %s", o_id) == prima
    assert prima[0][0] == "attivo"
    assert (
        amb.righe(az, "SELECT count(*) FROM session WHERE account_id = %s AND revoked_at IS NULL", o_id)[0][0]
        >= 1
    )
    assert amb.righe(
        az, "SELECT count(*) FROM offline_grant WHERE account_id = %s AND revoked_at IS NOT NULL", o_id
    ) == [(0,)]
    assert amb.client.get("/api/v1/me", headers=t["h"]).status_code == 200
    assert amb.client.post(
        "/api/v1/me/sync/handshake", headers=t["h"], json={"app_instance_id": str(t["istanza"])}
    ).status_code == 200  # fmt: skip


# --- interventi sui dispositivi ----------------------------------------------------------------------


def test_revoca_e_wipe_lasciano_audit_e_avvisi_visibili_alla_direzione(amb: Amb, az: Azienda) -> None:
    a_id, a_nome = nuovo(amb, az, A, [az.s1])
    _, d_nome = nuovo(amb, az, D, [az.s1, az.s2])
    o_id, o_nome = nuovo(amb, az, O, [az.s1])
    t1, t2 = telefono(amb, az, o_nome), telefono(amb, az, o_nome)
    ha, hd = accesso(amb, az, a_nome), accesso(amb, az, d_nome)
    r = amb.client.post(revoca(az, o_id, t1["did"]), headers=ha, json=MOTIVO)
    assert r.status_code == 200, r.text
    assert len(eventi(amb, dispositivi_altrui.A_REVOCA)) == 1
    righe = regola(amb, az, "dispositivo_intervento")
    assert [(x[0], x[2], x[3], x[4]) for x in righe] == [(1, "informativa", o_id, az.s1)]
    r = amb.client.post(
        f"/api/v1/tenants/{az.id}/accounts/{o_id}/devices/{t2['did']}/wipe", headers=ha, json=CORPO
    )
    assert r.status_code == 200, r.text
    assert len(eventi(amb, dispositivi_altrui.A_WIPE)) == 1
    righe = regola(amb, az, "dispositivo_intervento")
    assert sorted((x[0], x[2], x[3], x[4]) for x in righe) == [
        (1, "informativa", o_id, az.s1),
        (1, "media", o_id, az.s1),
    ], "il wipe ha il suo avviso (media), non si perde dietro quello della revoca"
    # la seconda richiesta e idempotente: nessun nuovo audit, nessun nuovo avviso
    assert (
        amb.client.post(
            f"/api/v1/tenants/{az.id}/accounts/{o_id}/devices/{t2['did']}/wipe", headers=ha, json=CORPO
        ).status_code
        == 200
    )
    assert (
        len(regola(amb, az, "dispositivo_intervento")) == 2
        and len(eventi(amb, dispositivi_altrui.A_WIPE)) == 1
    )
    visti = avvisi_di(amb, az, hd)
    assert sorted(v["severity"] for v in visti if v["rule_code"] == "dispositivo_intervento") == [
        "informativa",
        "media",
    ]
    assert {v["subject_ref"] for v in visti} == {str(o_id)} and a_id


def test_a_fuori_sede_e_o_negati_con_audit_di_negazione_e_senza_avviso(amb: Amb, az: Azienda) -> None:
    _, a2_nome = nuovo(amb, az, A, [az.s2])
    _, d_nome = nuovo(amb, az, D, [az.s1, az.s2])
    o_id, o_nome = nuovo(amb, az, O, [az.s1])
    _, o2_nome = nuovo(amb, az, O, [az.s1])
    t = telefono(amb, az, o_nome)
    amb.banco.audit.eventi.clear()
    fuori = amb.client.post(
        f"/api/v1/tenants/{az.id}/accounts/{o_id}/devices/{t['did']}/wipe",
        headers=accesso(amb, az, a2_nome),
        json=CORPO,
    )
    assert fuori.status_code == 404
    operatore = amb.client.post(revoca(az, o_id, t["did"]), headers=accesso(amb, az, o2_nome), json=MOTIVO)
    assert operatore.status_code == 403
    negati = [e for e in amb.banco.audit.eventi if e.outcome == "negato"]
    assert sorted(e.action_code for e in negati) == [dispositivi_altrui.A_REVOCA, dispositivi_altrui.A_WIPE]
    assert regola(amb, az, "dispositivo_intervento") == []
    assert stato_wipe(amb, az, t["did"])[0] is None
    assert chiedi(amb, az, accesso(amb, az, d_nome), o_id, t["did"]).status_code == 200  # positivo
    assert len(regola(amb, az, "dispositivo_intervento")) == 1


def test_a_e_o_non_leggono_gli_avvisi_la_direzione_si(amb: Amb, az: Azienda) -> None:
    a_id, a_nome = nuovo(amb, az, A)
    _, o_nome = nuovo(amb, az, O)
    _, d_nome = nuovo(amb, az, D, [az.s1, az.s2])
    esporta(amb, az, a_id, 3)
    for nome in (a_nome, o_nome):
        assert amb.client.get(url_avvisi(az), headers=accesso(amb, az, nome)).status_code == 403
    assert len(avvisi_di(amb, az, accesso(amb, az, d_nome))) == 1


# --- isolamento fra aziende e ambito ------------------------------------------------------------------


def test_cross_tenant_gli_eventi_e_gli_avvisi_di_b_non_toccano_a(amb: Amb, az: Azienda) -> None:
    b = azienda_nuova(amb.banco.owner)
    a_id, _ = nuovo(amb, az, A)
    _, d_nome = nuovo(amb, az, D, [az.s1, az.s2])
    b_att, _ = utente(amb.banco.owner, b, ruolo="amministrativo")
    _, db_nome = utente(amb.banco.owner, b, ruolo="direzione", sedi=[b.s1, b.s2])
    esporta(amb, az, a_id, 2)
    esporta(amb, b, b_att, 2)
    assert regola(amb, az, "export_anomalo") == [] and regola(amb, b, "export_anomalo") == []
    esporta(amb, b, b_att, 1)  # positivo: B supera la soglia da solo
    assert [r[0] for r in regola(amb, b, "export_anomalo")] == [1] and regola(amb, az, "export_anomalo") == []
    assert avvisi_di(amb, az, accesso(amb, az, d_nome)) == []
    visti_b = avvisi_di(amb, b, accesso(amb, b, db_nome))
    assert [v["rule_code"] for v in visti_b] == ["export_anomalo"]
    # il ruolo applicativo, con il contesto di A, non legge nulla di B (RLS); con quello di B si
    with psycopg.connect(amb.banco.app) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        assert c.execute("SELECT count(*) FROM security_alert").fetchone() == (0,)
        assert c.execute(
            "SELECT count(*) FROM security_audit_event WHERE tenant_id = %s", (b.id,)
        ).fetchone() == (0,)
    with psycopg.connect(amb.banco.app) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(b.id),))
        assert c.execute("SELECT count(*) FROM security_alert").fetchone() == (1,)


def test_cross_tenant_la_direzione_di_a_non_agisce_sui_dispositivi_di_b(amb: Amb, az: Azienda) -> None:
    b = azienda_nuova(amb.banco.owner)
    _, d_nome = nuovo(amb, az, D, [az.s1, az.s2])
    ob_id, ob_nome = utente(amb.banco.owner, b, ruolo="operatore")
    t = telefono(amb, b, ob_nome)
    hd = accesso(amb, az, d_nome)
    r = amb.client.post(revoca(b, ob_id, t["did"]), headers=hd, json=MOTIVO)
    assert r.status_code == 404, r.text  # 404 uniforme (DEC-31), come test_dispositivi_altrui
    assert regola(amb, b, "dispositivo_intervento") == [] and regola(amb, az, "dispositivo_intervento") == []
    # il tentativo lascia l'avviso tenant_diverso nell'azienda di chi ha provato, nessuno in B
    assert regola(amb, az, "tenant_diverso") != []
    assert regola(amb, b, "tenant_diverso") == []


def test_mandato_parziale_vede_solo_gli_avvisi_della_propria_sede(amb: Amb, az: Azienda) -> None:
    a_id, a_nome = nuovo(amb, az, A, [az.s1])
    _, d_pieno = nuovo(amb, az, D, [az.s1, az.s2])
    _, d_s1 = nuovo(amb, az, D, [az.s1])
    _, d_s2 = nuovo(amb, az, D, [az.s2])
    o_id, o_nome = nuovo(amb, az, O, [az.s1])
    t = telefono(amb, az, o_nome)
    assert (
        amb.client.post(revoca(az, o_id, t["did"]), headers=accesso(amb, az, a_nome), json=MOTIVO).status_code
        == 200
    )
    esporta(amb, az, a_id, 3)  # senza sede: solo la Direzione piena
    assert regola(amb, az, "export_anomalo")[0][4] is None

    def regole_viste(nome: str) -> set[str]:
        return {v["rule_code"] for v in avvisi_di(amb, az, accesso(amb, az, nome))}

    assert regole_viste(d_pieno) == {"dispositivo_intervento", "export_anomalo"}
    assert regole_viste(d_s1) == {"dispositivo_intervento"}
    assert regole_viste(d_s2) == set()


def test_nessun_dato_personale_in_avvisi_audit_e_log(amb: Amb, az: Azienda) -> None:
    nome_a, nome_o = f"agnese{uuid.uuid4().hex[:6]}", f"ottavio{uuid.uuid4().hex[:6]}"
    a_id, _ = utente(amb.banco.owner, az, ruolo="amministrativo", sedi=[az.s1], username=nome_a)
    o_id, _ = utente(amb.banco.owner, az, ruolo="operatore", sedi=[az.s1], username=nome_o)
    _, d_nome = nuovo(amb, az, D, [az.s1, az.s2])
    t = telefono(amb, az, nome_o)
    ha = accesso(amb, az, nome_a)
    with structlog.testing.capture_logs() as log:
        assert amb.client.post(revoca(az, o_id, t["did"]), headers=ha, json=MOTIVO).status_code == 200
        esporta(amb, az, a_id, 3)
        visti = avvisi_di(amb, az, accesso(amb, az, d_nome))
    colonne_avvisi = amb.righe(az, "SELECT row_to_json(a)::text FROM security_alert a")
    colonne_audit = amb.righe(
        az, "SELECT row_to_json(e)::text FROM security_audit_event e WHERE action_code <> 'auth.login'"
    )
    assert len(visti) == 2 and len(colonne_avvisi) == 2
    insieme = json.dumps([visti, colonne_avvisi, colonne_audit, [str(x) for x in log]])
    for personale in (nome_a, nome_o, "Nome sintetico", "@"):
        assert personale not in insieme, personale
    assert str(o_id) in insieme  # positivo: ci sono gli identificativi, non i nomi


# --- reason_code chiuso (W3) -------------------------------------------------------------------------


def test_contratto_motivi_dispositivo_elenco_chiuso() -> None:
    schemi = openapi.contract()["components"]["schemas"]
    atteso = {"dispositivo_perso", "dispositivo_rubato", "compromissione_sospetta", "cessazione_uso"}
    for nome in ("RichiestaRevocaDispositivo", "RichiestaWipeDispositivo"):
        assert set(schemi[nome]["properties"]["reason_code"]["enum"]) == atteso, nome
    assert "enum" not in schemi["MotivoStato"]["properties"]["reason_code"], "il motivo di stato resta libero"


@pytest.mark.parametrize("motivo", sorted(dispositivi_altrui.MotivoDispositivo.__args__))  # type: ignore[attr-defined]
def test_ogni_motivo_dell_elenco_e_accettato_da_revoca_e_wipe(amb: Amb, az: Azienda, motivo: str) -> None:
    _, d_nome = nuovo(amb, az, D, [az.s1, az.s2])
    o_id, o_nome = nuovo(amb, az, O)
    t1, t2 = telefono(amb, az, o_nome), telefono(amb, az, o_nome)
    hd = accesso(amb, az, d_nome)
    assert (
        amb.client.post(revoca(az, o_id, t1["did"]), headers=hd, json={"reason_code": motivo}).status_code
        == 200
    )
    assert (
        chiedi(amb, az, hd, o_id, t2["did"], reason_code=motivo, unsynced_risk_acknowledged=True).status_code
        == 200
    )
    assert {e.reason_code for e in amb.banco.audit.eventi if e.action_code.startswith("dispositivi.account.")
            and e.outcome == "consentito"} == {motivo}  # fmt: skip


@pytest.mark.parametrize("motivo", ["telefono_smarrito", "altro", "DISPOSITIVO_PERSO", "dispositivo_perso "])
def test_motivo_fuori_elenco_422_e_la_validazione_precede_il_ruolo(
    amb: Amb, az: Azienda, motivo: str
) -> None:
    """Ordine dichiarato: autenticazione (401, dipendenza) -> validazione del corpo (422) -> ruolo e ambito
    (403/404, nel servizio). Un O con motivo fuori elenco riceve 422, non 403: nessun audit di negazione."""
    _, d_nome = nuovo(amb, az, D, [az.s1, az.s2])
    o_id, o_nome = nuovo(amb, az, O)
    _, o2_nome = nuovo(amb, az, O)
    t = telefono(amb, az, o_nome)
    hd, ho = accesso(amb, az, d_nome), accesso(amb, az, o2_nome)
    amb.banco.audit.eventi.clear()
    for h in (hd, ho):
        r = amb.client.post(revoca(az, o_id, t["did"]), headers=h, json={"reason_code": motivo})
        assert r.status_code == 422, r.text
        r = chiedi(amb, az, h, o_id, t["did"], reason_code=motivo, unsynced_risk_acknowledged=True)
        assert r.status_code == 422, r.text
    assert amb.client.post(revoca(az, o_id, t["did"]), json={"reason_code": motivo}).status_code == 401
    assert amb.banco.audit.eventi == [] and regola(amb, az, "dispositivo_intervento") == []
    assert stato_wipe(amb, az, t["did"])[0] is None
    # positivo: un motivo dell'elenco passa, e per l'O resta il 403 di ruolo
    assert (
        amb.client.post(
            revoca(az, o_id, t["did"]), headers=accesso(amb, az, o2_nome), json=MOTIVO
        ).status_code
        == 403
    )
    assert (
        amb.client.post(revoca(az, o_id, t["did"]), headers=accesso(amb, az, d_nome), json=MOTIVO).status_code
        == 200
    )
