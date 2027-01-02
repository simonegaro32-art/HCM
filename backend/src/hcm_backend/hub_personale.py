"""Dati personali dell'hub: bozze, viste salvate, disposizione della pagina iniziale, presenza in modifica (W-HUB-010,
W-HUB-015, W-HUB-001, W-HUB-011, W-HUB-018; CA-HUB-010-01, CA-HUB-015-01, CA-HUB-001-01, CA-HUB-018-01; PER-040, PER-028;
HCM-07 DAT-016, HCM-08 API-014; DEC-112…114; DoR M06 §11).

- Ogni istruzione porta autore E sede della sessione: una bozza, una vista o una disposizione di un altro account (o della
  stessa persona in un'altra sede) non esiste, 404 uniforme. Nessuna condivisione, nessun passaggio a un collega.
- Una bozza non riserva nulla e non e un'azione di dominio: chi la riprende passa dai comandi normali, che ricontrollano
  tutto. `stale` dice che la visita e cambiata o non e piu modificabile da quando la bozza e nata.
- Il corpo della bozza ammette solo id, orari, numeri e codici, con una forma chiusa: mai un nome o un testo libero.
- Una vista salva date RELATIVE (`offset` giorni o settimane da oggi) oppure una data fissa; filtri, colonne e ordine da
  elenchi chiusi. Gli avvisi della sede non fanno parte di viste e disposizioni: non si possono nascondere.
- La presenza scade da sola e informa soltanto: nessun blocco (il conflitto lo decidono versioni e lock della conferma).
"""

# ruff: noqa: E501, S608 (testo lungo; SQL composto solo da frammenti costanti)
from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from typing import Annotated, Any, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from hcm_backend import account, audit, contesto, identita, permessi, sedi
from hcm_backend.realtime import Sessione

# rilegge sede e attore nella transazione della scrittura (la passa la rotta)
Verifica = Callable[[AsyncConnection], Awaitable[identita.Attore]]

CH_PERSONALE = "operativo.viste.salvare"  # PER-040
CH_CALENDARIO = "operativo.calendario.consultare"  # PER-028
CH_PAZIENTE = "operativo.paziente.anagrafica"  # PER-021
CH_RICHIESTE = "operativo.richieste.creare"  # PER-022
A_BOZZE = "hub.bozze"
A_VISTE = "hub.viste"
A_DISPOSIZIONE = "hub.disposizione"
A_PRESENZA = "hub.presenza"
M_BOZZA = "bozza_non_disponibile"
M_VISTA = "vista_non_disponibile"
M_OGGETTO = "oggetto_non_disponibile"
# VALORI PROVVISORI (DEC-112…114)
BOZZE_MASSIME = 30
VISTE_MASSIME = 20
DURATA_PRESENZA = timedelta(seconds=90)


class BozzaGiaPresente(account.ConflittoRisorsa):
    voce = ("bozza_gia_presente", "Esiste gia una bozza per questa visita")


class VistaNomeUsato(account.ConflittoRisorsa):
    voce = ("vista_nome_usato", "Esiste gia una vista con questo nome")


class TroppeVoci(account.ConflittoRisorsa):
    voce = ("limite_raggiunto", "Numero massimo raggiunto: elimina qualcosa prima di continuare")


# --- Modelli (nomi unici nel contratto) ------------------------------------------------------------------------------


class _Chiuso(BaseModel):
    model_config = ConfigDict(extra="forbid")


Riferimento = Annotated[str, StringConstraints(pattern=r"^([0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12})?$")]
Cifre = Annotated[str, StringConstraints(pattern=r"^[0-9T:.+\-]{0,30}$")]  # numeri, date e ore come scritti


class BozPosto(_Chiuso):
    k: int = Field(ge=0, le=10_000)
    qualifica: Riferimento
    quanti: Cifre


class BozRiga(_Chiuso):
    k: int = Field(ge=0, le=10_000)
    servizio: Riferimento
    durata: Cifre
    durataCatalogo: Cifre
    posti: list[BozPosto] = Field(max_length=10)
    attrezzature: list[Riferimento] = Field(max_length=10)
    tipo: Literal["singola", "ricorrente"]
    data: Cifre
    giorni: list[Annotated[int, Field(ge=1, le=7)]] = Field(max_length=7)
    inizio: Cifre
    fineModo: Literal["data", "conteggio"]
    fine: Cifre
    conteggio: Cifre
    da: Cifre
    a: Cifre
    modo: Literal["inizio", "servizio"]


class BozNuovaRichiesta(_Chiuso):
    """Il modulo «Nuova richiesta» com'era, anche incompleto."""

    paziente: Riferimento
    priorita: Literal["ordinaria", "urgente"]
    scadenza: Cifre
    righe: list[BozRiga] = Field(min_length=1, max_length=20)


class BozModificaVisita(_Chiuso):
    """I campi della modifica assistita com'erano: squadra per posto, orario, durata, mezzo."""

    inizio: Cifre
    minuti: Cifre
    veicolo: Riferimento
    operatori: dict[Riferimento, Riferimento] = Field(max_length=20)
    conducente: Riferimento
    domicilio: bool


class BozCrea(_Chiuso):
    """Esattamente uno fra `new_request` e `visit_change` (con la visita e la versione da cui si parte)."""

    new_request: BozNuovaRichiesta | None = None
    visit_change: BozModificaVisita | None = None
    visit_id: uuid.UUID | None = None
    base_version: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _uno(self) -> BozCrea:
        if (self.new_request is None) == (self.visit_change is None):
            raise ValueError("serve uno solo fra new_request e visit_change")
        con_visita = self.visit_change is not None
        if (self.visit_id is not None) != con_visita or (self.base_version is not None) != con_visita:
            raise ValueError("visit_id e base_version vanno insieme a visit_change")
        return self


class BozSalva(_Chiuso):
    new_request: BozNuovaRichiesta | None = None
    visit_change: BozModificaVisita | None = None
    base_version: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _uno(self) -> BozSalva:
        if (self.new_request is None) == (self.visit_change is None):
            raise ValueError("serve uno solo fra new_request e visit_change")
        if self.base_version is not None and self.visit_change is None:
            raise ValueError("base_version vale solo per visit_change")
        return self


class BozVoce(BaseModel):
    id: uuid.UUID
    kind: Literal["nuova_richiesta", "modifica_visita"]
    visit_id: uuid.UUID | None
    request_id: uuid.UUID | None
    base_version: int | None
    # solo con PER-021 e con l'accesso della sede al paziente; mai scritto nella bozza
    patient_name: str | None
    agreed_start: datetime | None
    stale: bool
    created_at: datetime
    updated_at: datetime
    version: int


class BozDettaglio(BozVoce):
    new_request: BozNuovaRichiesta | None
    visit_change: BozModificaVisita | None


class BozElenco(BaseModel):
    items: list[BozVoce]


VisColonna = Literal[
    "inizio", "durata", "paziente", "prestazione", "operatori", "veicolo", "priorita", "stato", "fattibilita"
]
COLONNE_VISTA: tuple[str, ...] = get_args(VisColonna)


class VistaFiltri(_Chiuso):
    layout: Literal["giorno", "settimana"] = "settimana"
    # giorni o settimane da oggi; con `fixed_date` vale la data, non lo scarto
    offset: int = Field(default=0, ge=-52, le=52)
    fixed_date: date | None = None
    confirmation: Literal["confermata", "annullata"] | None = None
    feasibility: Literal["fattibile", "non_fattibile", "da_verificare"] | None = None
    priority: Literal["ordinaria", "urgente"] | None = None
    operator_id: uuid.UUID | None = None
    vehicle_id: uuid.UUID | None = None
    service_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _data(self) -> VistaFiltri:
        if self.fixed_date is not None and self.offset != 0:
            raise ValueError("offset e fixed_date non vanno insieme")
        return self


class VistaOrdine(_Chiuso):
    column: VisColonna = "inizio"
    direction: Literal["asc", "desc"] = "asc"


class _VistaCorpo(_Chiuso):
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    is_default: bool = False
    filters: VistaFiltri
    columns: list[VisColonna] = Field(min_length=1, max_length=len(COLONNE_VISTA))
    sort: VistaOrdine

    @field_validator("label")
    @classmethod
    def _nome(cls, v: str) -> str:
        if any(not c.isprintable() for c in v):
            raise ValueError("caratteri non ammessi")
        return v

    @field_validator("columns")
    @classmethod
    def _uniche(cls, v: list[VisColonna]) -> list[VisColonna]:
        if len(set(v)) != len(v):
            raise ValueError("colonna ripetuta")
        return v


class VistaCrea(_VistaCorpo):
    section: Literal["visite"] = "visite"


class VistaModifica(_VistaCorpo):
    """Sostituisce la vista intera (nome, filtri, colonne, ordine, predefinita)."""


class VistaSalvata(BaseModel):
    id: uuid.UUID
    section: Literal["visite"]
    label: str
    is_default: bool
    filters: VistaFiltri
    columns: list[VisColonna]
    sort: VistaOrdine
    version: int


class VisteElenco(BaseModel):
    items: list[VistaSalvata]


RiquadroNome = Literal["riepilogo", "visite", "da_pianificare", "operatori", "veicoli", "bozze"]
RIQUADRI: tuple[str, ...] = get_args(RiquadroNome)


class CruRiquadro(_Chiuso):
    panel: RiquadroNome
    visible: bool = True
    wide: bool = False


class CruDisposizione(_Chiuso):
    """Tutti i riquadri, ciascuno una volta, nell'ordine scelto. Gli avvisi della sede non sono un riquadro."""

    panels: list[CruRiquadro]

    @field_validator("panels")
    @classmethod
    def _tutti(cls, v: list[CruRiquadro]) -> list[CruRiquadro]:
        if sorted(r.panel for r in v) != sorted(RIQUADRI):
            raise ValueError("servono tutti i riquadri, una volta ciascuno")
        return v


class CruDisposizioneUscita(CruDisposizione):
    version: int  # 0 = mai salvata: e la disposizione di partenza


PARTENZA = [CruRiquadro(panel=n, wide=n in ("riepilogo", "visite")) for n in get_args(RiquadroNome)]


class PreRichiesta(_Chiuso):
    aggregate_type: Literal["visita", "richiesta"]
    aggregate_id: uuid.UUID
    action: Literal["apri", "chiudi"]


class PreAltro(BaseModel):
    account_id: uuid.UUID
    display_name: str
    opened_at: datetime


class PreEsito(BaseModel):
    others: list[PreAltro]
    expires_in_s: int


# --- SQL -------------------------------------------------------------------------------------------------------------

_MIO = "tenant_id = :t AND site_id = :s AND account_id = :a"
_LOCK = text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))")
_BOZZA_COLONNE = (
    "SELECT d.id, d.draft_kind, d.target_id, o.request_id, d.base_version, "
    "CASE WHEN :paz AND EXISTS (SELECT 1 FROM patient_site_access x WHERE x.tenant_id = d.tenant_id AND x.site_id = d.site_id "
    "AND x.patient_id = p.id AND x.revoked_at IS NULL) THEN p.last_name || ' ' || p.first_name END, g.agreed_start, "
    "d.target_id IS NOT NULL AND (v.id IS NULL OR v.version <> d.base_version OR v.lifecycle_state <> 'confermata'), "
    "d.created_at, d.updated_at, d.version, d.body FROM personal_draft d "
    "LEFT JOIN visit v ON v.tenant_id = d.tenant_id AND v.site_id = d.site_id AND v.id = d.target_id "
    "LEFT JOIN visit_agreement_revision g ON g.tenant_id = v.tenant_id AND g.visit_id = v.id AND g.id = v.current_agreement_id "
    "LEFT JOIN occurrence o ON o.tenant_id = v.tenant_id AND o.id = v.occurrence_id "
    "LEFT JOIN service_request q ON q.tenant_id = o.tenant_id AND q.id = o.request_id "
    "LEFT JOIN patient p ON p.tenant_id = d.tenant_id "
    "AND p.id = COALESCE(q.patient_id, CAST(NULLIF(d.body->>'paziente', '') AS uuid)) "
    "WHERE d.tenant_id = :t AND d.site_id = :s AND d.account_id = :a "
)
_BOZZE = text(
    _BOZZA_COLONNE + "AND (CAST(:v AS uuid) IS NULL OR d.target_id = CAST(:v AS uuid)) "
    "ORDER BY d.updated_at DESC, d.id LIMIT :lim"
)
_BOZZA = text(_BOZZA_COLONNE + "AND d.id = :i")
_BOZZA_BLOCCA = text(f"SELECT draft_kind, version FROM personal_draft WHERE {_MIO} AND id = :i FOR UPDATE")
_BOZZE_CONTA = text(f"SELECT count(*) FROM personal_draft WHERE {_MIO}")
_BOZZA_CREA = text(
    "INSERT INTO personal_draft (tenant_id, site_id, account_id, draft_kind, target_id, base_version, body) "
    "VALUES (:t, :s, :a, :tipo, :v, :base, CAST(:corpo AS jsonb)) RETURNING id"
)
_BOZZA_SALVA = text(
    "UPDATE personal_draft SET body = CAST(:corpo AS jsonb), base_version = COALESCE(CAST(:base AS bigint), base_version) "
    f"WHERE {_MIO} AND id = :i"
)
_BOZZA_ELIMINA = text(f"DELETE FROM personal_draft WHERE {_MIO} AND id = :i RETURNING id")
_VISITA = text("SELECT 1 FROM visit WHERE tenant_id = :t AND site_id = :s AND id = :i")
_RICHIESTA = text("SELECT 1 FROM service_request WHERE tenant_id = :t AND site_id = :s AND id = :i")

_VISTA_COLONNE = (
    "SELECT id, section, label, is_default, filter_spec, column_spec, sort_spec, version FROM saved_view "
)
_VISTE = text(_VISTA_COLONNE + f"WHERE {_MIO} AND section = :sez ORDER BY lower(label), id")
_VISTA = text(_VISTA_COLONNE + f"WHERE {_MIO} AND id = :i FOR UPDATE")
_VISTE_CONTA = text(f"SELECT count(*) FROM saved_view WHERE {_MIO}")
_VISTA_TOGLI_PREDEFINITA = text(
    f"UPDATE saved_view SET is_default = false WHERE {_MIO} AND section = :sez AND is_default "
    "AND id IS DISTINCT FROM CAST(:i AS uuid)"
)
_VISTA_CREA = text(
    "INSERT INTO saved_view (tenant_id, site_id, account_id, section, label, is_default, filter_spec, column_spec, sort_spec) "
    "VALUES (:t, :s, :a, :sez, :nome, :pred, CAST(:filtri AS jsonb), CAST(:colonne AS jsonb), CAST(:ordine AS jsonb)) RETURNING id"
)
_VISTA_SALVA = text(
    "UPDATE saved_view SET label = :nome, is_default = :pred, filter_spec = CAST(:filtri AS jsonb), "
    f"column_spec = CAST(:colonne AS jsonb), sort_spec = CAST(:ordine AS jsonb) WHERE {_MIO} AND id = :i"
)
_VISTA_ELIMINA = text(f"DELETE FROM saved_view WHERE {_MIO} AND id = :i RETURNING id")

_DISPOSIZIONE = text(f"SELECT layout_spec, version FROM dashboard_preference WHERE {_MIO}")
_DISPOSIZIONE_CREA = text(
    "INSERT INTO dashboard_preference (tenant_id, site_id, account_id, layout_spec) "
    "VALUES (:t, :s, :a, CAST(:corpo AS jsonb))"
)
_DISPOSIZIONE_SALVA = text(
    f"UPDATE dashboard_preference SET layout_spec = CAST(:corpo AS jsonb) WHERE {_MIO}"
)

_PRESENZA_SCADUTE = text(
    "DELETE FROM edit_presence WHERE tenant_id = :t AND site_id = :s AND expires_at <= :ora"
)
_PRESENZA_CHIUDI = text(
    f"DELETE FROM edit_presence WHERE {_MIO} AND aggregate_type = :tipo AND aggregate_id = :i"
)
_PRESENZA_APRI = text(
    "INSERT INTO edit_presence (tenant_id, site_id, account_id, aggregate_type, aggregate_id, opened_at, expires_at) "
    "VALUES (:t, :s, :a, :tipo, :i, :ora, :scade) "
    "ON CONFLICT (tenant_id, site_id, aggregate_type, aggregate_id, account_id) DO UPDATE SET expires_at = EXCLUDED.expires_at"
)
_PRESENZA_ALTRI = text(
    "SELECT e.account_id, c.display_name, e.opened_at FROM edit_presence e "
    "JOIN account c ON c.tenant_id = e.tenant_id AND c.id = e.account_id AND c.status = 'attivo' "
    "WHERE e.tenant_id = :t AND e.site_id = :s AND e.aggregate_type = :tipo AND e.aggregate_id = :i "
    "AND e.account_id <> :a AND e.expires_at > :ora ORDER BY e.opened_at, e.account_id LIMIT 20"
)

# Anonimizzazione di un account (W-HIS-002): i dati personali dell'hub si cancellano con lui, in ogni sede.
CANCELLA_ACCOUNT = tuple(
    text(f"DELETE FROM {t} WHERE tenant_id = :t AND account_id = :id")
    for t in (
        "personal_draft",
        "saved_view",
        "dashboard_preference",
        "edit_presence",
        "report_run",
        "export_template",
    )
)


def _corpo(dati: BozCrea | BozSalva) -> tuple[str, str]:
    """(tipo, corpo JSON) dell'unica parte presente."""
    if dati.new_request is not None:
        return "nuova_richiesta", dati.new_request.model_dump_json()
    assert dati.visit_change is not None  # noqa: S101 (garantito dal modello)
    return "modifica_visita", dati.visit_change.model_dump_json()


def _voce(r: Any) -> dict[str, Any]:
    return {
        "id": r[0], "kind": r[1], "visit_id": r[2], "request_id": r[3], "base_version": r[4], "patient_name": r[5],
        "agreed_start": r[6], "stale": bool(r[7]), "created_at": r[8], "updated_at": r[9], "version": r[10],
    }  # fmt: skip


def _vista(r: Any) -> VistaSalvata:
    return VistaSalvata(
        id=r[0],
        section=r[1],
        label=r[2],
        is_default=r[3],
        filters=r[4],
        columns=r[5],
        sort=r[6],
        version=r[7],
    )


class ServizioHubPersonale:
    def __init__(
        self, engine: AsyncEngine, registro: audit.RegistroAudit, orologio: account.Orologio
    ) -> None:
        self.engine, self.registro, self.orologio = engine, registro, orologio

    @asynccontextmanager
    async def _apri(
        self,
        sede: sedi.SedeAttiva,
        azione: str,
        tipo: str,
        verifica: Verifica | None = None,
        chiave: str = CH_PERSONALE,
    ) -> AsyncIterator[tuple[AsyncConnection, identita.Attore, dict[str, Any]]]:
        """Transazione con sede e permesso riletti e i parametri fissi dell'autore (azienda, sede, account)."""
        sessione: Sessione = sede.sessione
        async with (
            account.registra_negazioni(self.registro, sessione, azione, tipo),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await (verifica(conn) if verifica else sedi.verifica_in(conn, sede, self.orologio()))
            if not permessi.consentito(attore, chiave, sede.site_id):
                raise account.NonConsentito("permesso_negato", None, {sede.site_id}, chiave)
            yield conn, attore, {"t": attore.tenant_id, "s": sede.site_id, "a": attore.account_id}

    @staticmethod
    async def _in_fila(conn: AsyncConnection, p: dict[str, Any], che: str) -> None:
        """Un comando alla volta per autore e sede: limiti e predefinita unica reggono anche con due finestre."""
        await conn.execute(_LOCK, {"k": f"hub:{che}:{p['t']}:{p['s']}:{p['a']}"})

    # -- bozze (W-HUB-010) -------------------------------------------------------------------------------------------

    @staticmethod
    def _con_paziente(attore: identita.Attore, p: dict[str, Any]) -> dict[str, Any]:
        return {**p, "paz": permessi.consentito(attore, CH_PAZIENTE, p["s"])}

    async def _bozza(
        self, conn: AsyncConnection, attore: identita.Attore, p: dict[str, Any], bozza: uuid.UUID
    ) -> BozDettaglio:
        r = (await conn.execute(_BOZZA, {**self._con_paziente(attore, p), "i": bozza})).one_or_none()
        if r is None:  # di un altro autore, di un'altra sede o inesistente: la stessa risposta
            raise account.NonTrovato(M_BOZZA, None, {p["s"]}, CH_PERSONALE)
        nuova = r[1] == "nuova_richiesta"
        return BozDettaglio(
            **_voce(r), new_request=r[11] if nuova else None, visit_change=None if nuova else r[11]
        )

    async def bozze(self, sede: sedi.SedeAttiva, visita: uuid.UUID | None) -> BozElenco:
        async with self._apri(sede, A_BOZZE, "bozza") as (conn, attore, p):
            righe = await conn.execute(
                _BOZZE, {**self._con_paziente(attore, p), "v": visita, "lim": BOZZE_MASSIME}
            )
            return BozElenco(items=[BozVoce(**_voce(r)) for r in righe.all()])

    async def bozza(self, sede: sedi.SedeAttiva, bozza: uuid.UUID) -> BozDettaglio:
        async with self._apri(sede, A_BOZZE, "bozza") as (conn, attore, p):
            return await self._bozza(conn, attore, p, bozza)

    async def crea_bozza(self, sede: sedi.SedeAttiva, dati: BozCrea, verifica: Verifica) -> BozDettaglio:
        tipo, corpo = _corpo(dati)
        async with self._apri(sede, A_BOZZE, "bozza", verifica) as (conn, attore, p):
            await self._in_fila(conn, p, "bozze")
            if (
                dati.visit_id is not None
                and (await conn.execute(_VISITA, {"t": p["t"], "s": p["s"], "i": dati.visit_id})).first()
                is None
            ):
                raise account.NonTrovato(M_OGGETTO, None, {p["s"]}, CH_PERSONALE)
            if (await conn.execute(_BOZZE_CONTA, p)).scalar_one() >= BOZZE_MASSIME:
                raise TroppeVoci("limite_raggiunto", None, {p["s"]}, CH_PERSONALE)
            try:
                async with conn.begin_nested():
                    i = (
                        await conn.execute(
                            _BOZZA_CREA,
                            {
                                **p,
                                "tipo": tipo,
                                "v": dati.visit_id,
                                "base": dati.base_version,
                                "corpo": corpo,
                            },
                        )
                    ).scalar_one()
            except IntegrityError as exc:
                if getattr(exc.orig, "sqlstate", None) != "23505":
                    raise
                raise BozzaGiaPresente("bozza_gia_presente", None, {p["s"]}, CH_PERSONALE) from exc
            return await self._bozza(conn, attore, p, i)

    async def salva_bozza(
        self, sede: sedi.SedeAttiva, bozza: uuid.UUID, versione: int, dati: BozSalva, verifica: Verifica
    ) -> BozDettaglio:
        tipo, corpo = _corpo(dati)
        async with self._apri(sede, A_BOZZE, "bozza", verifica) as (conn, attore, p):
            r = (await conn.execute(_BOZZA_BLOCCA, {**p, "i": bozza})).one_or_none()
            if r is None:
                raise account.NonTrovato(M_BOZZA, None, {p["s"]}, CH_PERSONALE)
            if r[0] != tipo:
                raise account.RichiestaNonValida("tipo_diverso", None, {p["s"]}, CH_PERSONALE, "kind")
            if r[1] != versione:  # la stessa persona in un'altra finestra: nessuna sovrascrittura silenziosa
                raise account.VersioneDiversa("versione_diversa", None, {p["s"]}, CH_PERSONALE)
            await conn.execute(_BOZZA_SALVA, {**p, "i": bozza, "corpo": corpo, "base": dati.base_version})
            return await self._bozza(conn, attore, p, bozza)

    async def elimina_bozza(self, sede: sedi.SedeAttiva, bozza: uuid.UUID, verifica: Verifica) -> None:
        async with self._apri(sede, A_BOZZE, "bozza", verifica) as (conn, _, p):
            if (await conn.execute(_BOZZA_ELIMINA, {**p, "i": bozza})).first() is None:
                raise account.NonTrovato(M_BOZZA, None, {p["s"]}, CH_PERSONALE)

    # -- viste (W-HUB-015) ------------------------------------------------------------------------------------------

    @staticmethod
    def _valori(dati: _VistaCorpo) -> dict[str, Any]:
        return {
            "nome": dati.label,
            "pred": dati.is_default,
            "filtri": dati.filters.model_dump_json(),
            "colonne": json.dumps(dati.columns),
            "ordine": dati.sort.model_dump_json(),
        }

    async def viste(self, sede: sedi.SedeAttiva, sezione: str) -> VisteElenco:
        async with self._apri(sede, A_VISTE, "vista") as (conn, _, p):
            return VisteElenco(
                items=[_vista(r) for r in (await conn.execute(_VISTE, {**p, "sez": sezione})).all()]
            )

    async def _scrivi_vista(
        self,
        conn: AsyncConnection,
        p: dict[str, Any],
        dati: _VistaCorpo,
        sezione: str,
        vista: uuid.UUID | None,
    ) -> VistaSalvata:
        if dati.is_default:
            await conn.execute(_VISTA_TOGLI_PREDEFINITA, {**p, "sez": sezione, "i": vista})
        valori = {**p, **self._valori(dati), "sez": sezione, "i": vista}
        try:
            async with conn.begin_nested():
                if vista is None:
                    vista = (await conn.execute(_VISTA_CREA, valori)).scalar_one()
                else:
                    await conn.execute(_VISTA_SALVA, valori)
        except IntegrityError as exc:
            if getattr(exc.orig, "sqlstate", None) != "23505":
                raise
            raise VistaNomeUsato("vista_nome_usato", None, {p["s"]}, CH_PERSONALE) from exc
        return _vista((await conn.execute(_VISTA, {**p, "i": vista})).one())

    async def crea_vista(self, sede: sedi.SedeAttiva, dati: VistaCrea, verifica: Verifica) -> VistaSalvata:
        async with self._apri(sede, A_VISTE, "vista", verifica) as (conn, _, p):
            await self._in_fila(conn, p, "viste")
            if (await conn.execute(_VISTE_CONTA, p)).scalar_one() >= VISTE_MASSIME:
                raise TroppeVoci("limite_raggiunto", None, {p["s"]}, CH_PERSONALE)
            return await self._scrivi_vista(conn, p, dati, dati.section, None)

    async def modifica_vista(
        self, sede: sedi.SedeAttiva, vista: uuid.UUID, versione: int, dati: VistaModifica, verifica: Verifica
    ) -> VistaSalvata:
        async with self._apri(sede, A_VISTE, "vista", verifica) as (conn, _, p):
            await self._in_fila(conn, p, "viste")
            r = (await conn.execute(_VISTA, {**p, "i": vista})).one_or_none()
            if r is None:
                raise account.NonTrovato(M_VISTA, None, {p["s"]}, CH_PERSONALE)
            if r[7] != versione:
                raise account.VersioneDiversa("versione_diversa", None, {p["s"]}, CH_PERSONALE)
            return await self._scrivi_vista(conn, p, dati, r[1], vista)

    async def elimina_vista(self, sede: sedi.SedeAttiva, vista: uuid.UUID, verifica: Verifica) -> None:
        async with self._apri(sede, A_VISTE, "vista", verifica) as (conn, _, p):
            if (await conn.execute(_VISTA_ELIMINA, {**p, "i": vista})).first() is None:
                raise account.NonTrovato(M_VISTA, None, {p["s"]}, CH_PERSONALE)

    # -- disposizione della pagina iniziale (W-HUB-001) --------------------------------------------------------------

    @staticmethod
    async def _disposizione(conn: AsyncConnection, p: dict[str, Any]) -> CruDisposizioneUscita:
        r = (await conn.execute(_DISPOSIZIONE, p)).one_or_none()
        if r is None:
            return CruDisposizioneUscita(panels=PARTENZA, version=0)
        return CruDisposizioneUscita(panels=r[0], version=r[1])

    async def disposizione(self, sede: sedi.SedeAttiva) -> CruDisposizioneUscita:
        async with self._apri(sede, A_DISPOSIZIONE, "disposizione") as (conn, _, p):
            return await self._disposizione(conn, p)

    async def salva_disposizione(
        self, sede: sedi.SedeAttiva, versione: int, dati: CruDisposizione, verifica: Verifica
    ) -> CruDisposizioneUscita:
        corpo = json.dumps([r.model_dump() for r in dati.panels])
        async with self._apri(sede, A_DISPOSIZIONE, "disposizione", verifica) as (conn, _, p):
            await self._in_fila(conn, p, "disposizione")
            if (await self._disposizione(conn, p)).version != versione:
                raise account.VersioneDiversa("versione_diversa", None, {p["s"]}, CH_PERSONALE)
            await conn.execute(
                _DISPOSIZIONE_CREA if versione == 0 else _DISPOSIZIONE_SALVA, {**p, "corpo": corpo}
            )
            return await self._disposizione(conn, p)

    # -- presenza in modifica (W-HUB-011) ----------------------------------------------------------------------------

    async def presenza(self, sede: sedi.SedeAttiva, dati: PreRichiesta, verifica: Verifica) -> PreEsito:
        chiave = CH_CALENDARIO if dati.aggregate_type == "visita" else CH_RICHIESTE
        async with self._apri(sede, A_PRESENZA, dati.aggregate_type, verifica, chiave) as (conn, _, p):
            esiste = _VISITA if dati.aggregate_type == "visita" else _RICHIESTA
            if (
                await conn.execute(esiste, {"t": p["t"], "s": p["s"], "i": dati.aggregate_id})
            ).first() is None:
                raise account.NonTrovato(M_OGGETTO, None, {p["s"]}, chiave)
            ora = self.orologio()
            q = {**p, "tipo": dati.aggregate_type, "i": dati.aggregate_id, "ora": ora}
            if dati.action == "chiudi":
                await conn.execute(_PRESENZA_CHIUDI, {k: q[k] for k in ("t", "s", "a", "tipo", "i")})
            else:
                # una alla volta per sede: chi pulisce le righe scadute degli altri non si incrocia con chi rinnova
                await conn.execute(_LOCK, {"k": f"hub:presenza:{p['t']}:{p['s']}"})
                await conn.execute(_PRESENZA_SCADUTE, {k: q[k] for k in ("t", "s", "ora")})
                await conn.execute(_PRESENZA_APRI, {**q, "scade": ora + DURATA_PRESENZA})
            altri = (await conn.execute(_PRESENZA_ALTRI, q)).all()
            return PreEsito(
                others=[PreAltro(account_id=r[0], display_name=r[1], opened_at=r[2]) for r in altri],
                expires_in_s=int(DURATA_PRESENZA.total_seconds()),
            )
