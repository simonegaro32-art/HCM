"""Onboarding guidato dell'azienda (W-CFG-010; REQ-CFG-010, CA-CFG-010-01, TV-CFG-010).

HCM-03 BR-CFG-001 (stato salvato, verifica dei prerequisiti, riuso dei normali strumenti di configurazione),
HCM-08 `GET T/onboarding` e `POST T/onboarding/complete` (D/Dg, senza approvazione del gestore piattaforma),
HCM-09 UI-CFG-01, HCM-07 DAT-007 (`onboarding_progress`: prontezza ricalcolata dalle entita ufficiali).
DEC-69: minimi D12 scelti dal titolare il 2026-12-12 («La prima»); DEC-70: regole tecniche (approvate).

Passi: azienda (nome e logo, facoltativo), sedi, qualifiche, operatori, veicoli, prestazioni, turni,
parametri, verifica. I passi operatori, veicoli e turni sono disponibili da M05 (HCM-15 r.142, residuo n.2
di G-M04, DEC-86); prima erano mostrati come non disponibili.

MINIMI per completare (DEC-69), RICALCOLATI dal database a ogni lettura e dentro la transazione del
completamento (mai salvati, mai dal client):
- almeno una sede (`sedi_mancanti`);
- almeno una qualifica attiva (`qualifica_mancante`);
- almeno una prestazione attiva con una revisione corrente (`prestazione_mancante`);
- parametri confermati dalla Direzione (`parametri_non_confermati`);
- da M05 (D19, DEC-86): almeno un operatore ATTIVO con almeno una qualifica aperta (`operatore_mancante`) e
  almeno un veicolo ATTIVO (`veicolo_mancante`); i turni restano facoltativi. Un onboarding gia completato
  resta completato (DEC-70: stato congelato, `missing` vuoto).

Autorizzazioni (DEC-70, come i cataloghi e il marchio di DEC-67):
- lettura, salvataggio del passo e completamento: Direzione, o Amministrativo con la delega di
  configurazione, con `configurazione.azienda_sedi` (PER-052) consentita su TUTTE le sedi dell'azienda;
- conferma dei parametri: SOLO la Direzione con `configurazione.parametri` su tutte le sedi (DEC-64: i
  valori aziendali sono della Direzione). Operatore e mandato o delega parziale: 403.

Scritture: transazione unica con lock consultivo per azienda PRIMA di rileggere l'attore e lo stato.
`If-Match` = `version` (0 finche non esiste la riga): diversa = 412, assente = 428. Dopo il completamento
ogni scrittura risponde 409 `onboarding_completato` (il wizard scompare; la riga e congelata dal database),
tranne `complete`, che risponde lo stato senza scritture qualunque sia l'`If-Match` (ripetere il completamento
gia avvenuto non e un conflitto).
Prerequisiti mancanti al completamento: 409 `prerequisiti_mancanti`, nessuna scrittura (l'elenco dei
mancanti si legge con `GET`). Nessuna modifica effettiva = nessuna scrittura. Audit con codici fissi
(`onboarding.*`) nella stessa transazione; negazioni con motivo fisso.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from hcm_backend import account, audit, cataloghi, contesto, identita, parametri, permessi
from hcm_backend.realtime import Sessione

CH_ONBOARDING = "configurazione.azienda_sedi"  # PER-052 (D `S`, A `Dg`, O `-`)
CH_PARAMETRI = parametri.CH_PARAMETRI

Passo = Literal[
    "azienda", "sedi", "qualifiche", "operatori", "veicoli", "prestazioni", "turni", "parametri", "verifica"
]  # fmt: skip
PASSI_M04: tuple[str, ...] = ("azienda", "sedi", "qualifiche", "prestazioni", "parametri", "verifica")
PASSI_M05: tuple[str, ...] = ("operatori", "veicoli", "turni")  # disponibili da M05 (DEC-86)
ORDINE: tuple[str, ...] = (
    "azienda",
    "sedi",
    "qualifiche",
    "operatori",
    "veicoli",
    "prestazioni",
    "turni",
    "parametri",
    "verifica",
)  # fmt: skip  (HCM-02 REQ-CFG-010, HCM-09 UI-CFG-01)
PRIMO_PASSO = "azienda"

# Codici fissi dei minimi mancanti (DEC-69).
M_SEDI = "sedi_mancanti"
M_QUALIFICA = "qualifica_mancante"
M_PRESTAZIONE = "prestazione_mancante"
M_PARAMETRI = "parametri_non_confermati"
M_OPERATORE = "operatore_mancante"  # D19, DEC-86
M_VEICOLO = "veicolo_mancante"

# Codici di audit fissi (mai input).
A_LEGGI = "onboarding.lettura"
A_PASSO = "onboarding.passo"
A_PARAMETRI = "onboarding.parametri_conferma"
A_COMPLETA = "onboarding.completamento"
TIPO_AUDIT = "onboarding"


# --- Modelli ---------------------------------------------------------------------------------------------


class SalvaPasso(BaseModel):
    """Corpo di `PUT T/onboarding/progress`: il passo su cui riprendere (solo i passi disponibili)."""

    model_config = ConfigDict(extra="forbid")

    current_step: Passo


class PassoOnboarding(BaseModel):
    """Un passo del wizard. `available`: falso per i passi che arrivano con M05. `required`: e un minimo
    per completare (DEC-69). `ready`: il minimo e soddisfatto ORA (ricalcolato), sempre vero se non
    richiesto."""

    key: str
    available: bool
    required: bool
    ready: bool


class Onboarding(BaseModel):
    """Stato dell'onboarding dell'azienda. `missing`: codici fissi dei minimi mancanti, nell'ordine dei passi.
    `version`: 0 finche non e mai stato scritto nulla."""

    steps: list[PassoOnboarding]
    current_step: Passo
    parameters_confirmed: bool
    parameters_confirmed_at: datetime | None
    completed: bool
    completed_at: datetime | None
    missing: list[str]
    can_complete: bool
    can_confirm_parameters: bool
    version: int


# --- Accesso ai dati -------------------------------------------------------------------------------------

_BLOCCA = text("SELECT pg_advisory_xact_lock(hashtextextended(:chiave, 0))")
_STATO = text(
    "SELECT current_step, parameters_confirmed_at, completed_at, version FROM onboarding_progress "
    "WHERE tenant_id = :t"
)
_STATO_BLOCCO = text(str(_STATO) + " FOR UPDATE")
_PRONTEZZA = text(
    "SELECT (SELECT count(*) FROM site WHERE tenant_id = :t), "
    "(SELECT count(*) FROM qualification WHERE tenant_id = :t AND active), "
    "(SELECT count(*) FROM service_catalog "
    "WHERE tenant_id = :t AND active AND current_revision_id IS NOT NULL), "
    "(SELECT count(*) FROM operator o WHERE o.tenant_id = :t AND o.status = 'attivo' AND EXISTS ("
    "SELECT 1 FROM operator_qualification q WHERE q.tenant_id = o.tenant_id AND q.operator_id = o.id "
    "AND q.valid_to IS NULL)), "
    "(SELECT count(*) FROM vehicle WHERE tenant_id = :t AND status = 'attivo')"
)
_CREA = text(
    "INSERT INTO onboarding_progress (tenant_id, current_step, parameters_confirmed_by, updated_by) "
    "VALUES (:t, :passo, :conferma, :a)"
)
_AGGIORNA_PASSO = text(
    "UPDATE onboarding_progress SET current_step = :passo, updated_by = :a WHERE tenant_id = :t"
)
_CONFERMA = text(
    "UPDATE onboarding_progress SET parameters_confirmed_by = :a, updated_by = :a WHERE tenant_id = :t"
)
_COMPLETA = text("UPDATE onboarding_progress SET completed_by = :a, updated_by = :a WHERE tenant_id = :t")


class _Salvato:
    def __init__(
        self, passo: str, conferma: datetime | None, completato: datetime | None, versione: int
    ) -> None:
        self.passo, self.conferma, self.completato, self.versione = passo, conferma, completato, versione


async def _salvato(conn: AsyncConnection, tenant: uuid.UUID, blocco: bool = False) -> _Salvato:
    riga = (await conn.execute(_STATO_BLOCCO if blocco else _STATO, {"t": tenant})).one_or_none()
    if riga is None:
        return _Salvato(PRIMO_PASSO, None, None, 0)
    return _Salvato(str(riga[0]), riga[1], riga[2], int(riga[3]))


async def mancanti(conn: AsyncConnection, tenant: uuid.UUID, conferma: datetime | None) -> list[str]:
    """Minimi mancanti (DEC-69), ricalcolati dalle entita ufficiali sotto RLS, nell'ordine dei passi."""
    sedi, qualifiche, prestazioni, operatori, veicoli = (await conn.execute(_PRONTEZZA, {"t": tenant})).one()
    esito: list[str] = []
    if not sedi:
        esito.append(M_SEDI)
    if not qualifiche:
        esito.append(M_QUALIFICA)
    if not operatori:
        esito.append(M_OPERATORE)
    if not veicoli:
        esito.append(M_VEICOLO)
    if not prestazioni:
        esito.append(M_PRESTAZIONE)
    if conferma is None:
        esito.append(M_PARAMETRI)
    return esito


_REQUISITO_DI_PASSO = {
    "sedi": M_SEDI, "qualifiche": M_QUALIFICA, "operatori": M_OPERATORE, "veicoli": M_VEICOLO,
    "prestazioni": M_PRESTAZIONE, "parametri": M_PARAMETRI,
}  # fmt: skip


def _puo_confermare(attore: identita.Attore) -> bool:
    tutte = attore.sedi_azienda
    return (
        attore.ruolo == identita.DIREZIONE
        and bool(tutte)
        and all(permessi.consentito(attore, CH_PARAMETRI, s) for s in tutte or ())
    )


def _vista(salvato: _Salvato, manca: list[str], attore: identita.Attore) -> Onboarding:
    passi = [
        PassoOnboarding(
            key=k,
            available=k in PASSI_M04 or k in PASSI_M05,
            required=k in _REQUISITO_DI_PASSO,
            ready=_REQUISITO_DI_PASSO.get(k) not in manca,
        )
        for k in ORDINE
    ]
    completato = salvato.completato is not None
    return Onboarding(
        steps=passi,
        current_step=salvato.passo,  # type: ignore[arg-type]  # CHECK del database: solo i passi noti
        parameters_confirmed=salvato.conferma is not None,
        parameters_confirmed_at=salvato.conferma,
        completed=completato,
        completed_at=salvato.completato,
        missing=[] if completato else manca,
        can_complete=not completato and not manca,
        can_confirm_parameters=not completato and salvato.conferma is None and _puo_confermare(attore),
        version=salvato.versione,
    )


# --- Servizio ---------------------------------------------------------------------------------------------


class ServizioOnboarding:
    def __init__(
        self, engine: AsyncEngine, registro: audit.RegistroAudit, orologio: account.Orologio
    ) -> None:
        self.engine, self.registro, self.orologio = engine, registro, orologio

    async def _attore(self, conn: AsyncConnection, sessione: Sessione) -> identita.Attore:
        attore = await identita.carica_attore(conn, sessione, self.orologio())
        if attore is None:
            raise account.NonAutenticato("sessione_non_valida")
        return attore

    @staticmethod
    def _consentito(attore: identita.Attore) -> None:
        """D, o A con la delega di configurazione, con PER-052 su TUTTE le sedi (DEC-70)."""
        cataloghi.scrittura_azienda_consentita(attore, CH_ONBOARDING)

    async def _audit(self, conn: AsyncConnection, attore: identita.Attore, codice: str, chiave: str) -> None:
        evento = account.evento_audit(
            attore, codice, "consentito", attore.tenant_id, [], oggetto=chiave, tipo=TIPO_AUDIT
        )
        if evento is not None:
            await self.registro.registra(evento, conn)

    async def _blocca(self, conn: AsyncConnection, tenant: uuid.UUID) -> None:
        await conn.execute(_BLOCCA, {"chiave": f"onboarding:{tenant}"})

    @staticmethod
    def _non_completato(salvato: _Salvato, chiave: str) -> None:
        if salvato.completato is not None:
            raise account.ConflittoRisorsa("onboarding_completato", None, None, chiave)

    @staticmethod
    def _versione(salvato: _Salvato, versione: int, chiave: str) -> None:
        if salvato.versione != versione:
            raise account.VersioneDiversa("versione_diversa", None, None, chiave)

    async def _stato(self, conn: AsyncConnection, attore: identita.Attore) -> Onboarding:
        salvato = await _salvato(conn, attore.tenant_id)
        return _vista(salvato, await mancanti(conn, attore.tenant_id, salvato.conferma), attore)

    async def leggi(self, sessione: Sessione) -> Onboarding:
        async with (
            account.registra_negazioni(self.registro, sessione, A_LEGGI, TIPO_AUDIT),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await self._attore(conn, sessione)
            self._consentito(attore)
            return await self._stato(conn, attore)

    async def salva_passo(self, sessione: Sessione, dati: SalvaPasso, versione: int) -> Onboarding:
        """Salva il passo su cui riprendere (interrompere e riprendere il wizard, CA-CFG-010-01)."""
        async with (
            account.registra_negazioni(self.registro, sessione, A_PASSO, TIPO_AUDIT),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            await self._blocca(conn, sessione.tenant_id)
            attore = await self._attore(conn, sessione)
            self._consentito(attore)
            salvato = await _salvato(conn, attore.tenant_id, blocco=True)
            self._non_completato(salvato, CH_ONBOARDING)
            self._versione(salvato, versione, CH_ONBOARDING)
            if salvato.passo == dati.current_step:
                return await self._stato(conn, attore)  # nessuna modifica effettiva
            if salvato.versione == 0:
                await conn.execute(
                    _CREA,
                    {"t": attore.tenant_id, "passo": dati.current_step, "conferma": None,
                     "a": attore.account_id},
                )  # fmt: skip
            else:
                await conn.execute(
                    _AGGIORNA_PASSO,
                    {"t": attore.tenant_id, "passo": dati.current_step, "a": attore.account_id},
                )
            await self._audit(conn, attore, A_PASSO, CH_ONBOARDING)
            return await self._stato(conn, attore)

    async def conferma_parametri(self, sessione: Sessione, versione: int) -> Onboarding:
        """La Direzione conferma i parametri dell'azienda (minimo di DEC-69). Una volta sola."""
        async with (
            account.registra_negazioni(self.registro, sessione, A_PARAMETRI, TIPO_AUDIT),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            await self._blocca(conn, sessione.tenant_id)
            attore = await self._attore(conn, sessione)
            if attore.ruolo != identita.DIREZIONE:
                raise account.NonConsentito("ruolo_non_consentito", None, None, CH_PARAMETRI)
            if not _puo_confermare(attore):
                raise account.NonConsentito("permesso_negato", None, None, CH_PARAMETRI)
            self._consentito(attore)
            salvato = await _salvato(conn, attore.tenant_id, blocco=True)
            self._non_completato(salvato, CH_PARAMETRI)
            self._versione(salvato, versione, CH_PARAMETRI)
            if salvato.conferma is not None:
                return await self._stato(conn, attore)  # gia confermati
            if salvato.versione == 0:
                await conn.execute(
                    _CREA,
                    {"t": attore.tenant_id, "passo": "parametri", "conferma": attore.account_id,
                     "a": attore.account_id},
                )  # fmt: skip
            else:
                await conn.execute(_CONFERMA, {"t": attore.tenant_id, "a": attore.account_id})
            await self._audit(conn, attore, A_PARAMETRI, CH_PARAMETRI)
            return await self._stato(conn, attore)

    async def completa(self, sessione: Sessione, versione: int) -> Onboarding:
        """Verifica i minimi nel database e completa; il wizard scompare. Gia completato: nessun effetto."""
        async with (
            account.registra_negazioni(self.registro, sessione, A_COMPLETA, TIPO_AUDIT),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            await self._blocca(conn, sessione.tenant_id)
            attore = await self._attore(conn, sessione)
            self._consentito(attore)
            salvato = await _salvato(conn, attore.tenant_id, blocco=True)
            if salvato.completato is not None:
                return await self._stato(conn, attore)  # gia completato: idempotente
            self._versione(salvato, versione, CH_ONBOARDING)
            if await mancanti(conn, attore.tenant_id, salvato.conferma):
                raise account.ConflittoRisorsa("prerequisiti_mancanti", None, None, CH_ONBOARDING)
            await conn.execute(_COMPLETA, {"t": attore.tenant_id, "a": attore.account_id})
            await self._audit(conn, attore, A_COMPLETA, CH_ONBOARDING)
            return await self._stato(conn, attore)
