"""Blocco legale di conservazione (legal hold): rotte della Direzione (W-HIS-003; REQ-HIS-003, CA-HIS-003-01).

HCM-04 SEC-POL-016 (blocchi legittimi di conservazione), HCM-07 DAT-018, HCM-08 API-024 (GDPR: applicare
conservazione lecita e legal hold), DEC-49 (lo impone e lo toglie solo la Direzione, non delegabile). La
tabella `legal_hold`, i suoi trigger e la lettura del job (`conservazione.py`) sono di W-SEC-008 (0021); la
migrazione 0022 da al runtime solo INSERT e UPDATE delle colonne necessarie.

Regole:
- Solo la Direzione, chiave `conservazione.blocco_legale` (non delegabile, non deniabile, non ampliabile):
  A e O (anche un A con delega GDPR) ricevono 403 `ruolo_non_consentito` PRIMA di leggere qualsiasi riga,
  con audit di negazione. Nessuna dipendenza di ruolo di rotta (la guardia DEC-31 ne ammette un elenco
  chiuso): un corpo o una query malformati dell'A o dell'O sono quindi un 422 che precede il 403. Il
  database verifica di nuovo il ruolo `direzione` di chi impone e di chi toglie (trigger di 0021).
- Ambito del blocco: una categoria (`storico_operativo`, `audit_sicurezza`) e UN riferimento opaco (UUID) di
  aggregato o di account, come legge il job. Il blocco non e mai generale.
- Motivo: codice da elenco chiuso (`MOTIVI`, VALORE PROVVISORIO), salvato in `basis_ref`. Nessun testo libero,
  nessun dato personale: corpo con campi extra o motivo fuori elenco = 422.
- Sedi (REGOLA PROVVISORIA): le sedi di un oggetto sono quelle degli eventi di storico con quell'aggregato
  (solo categoria storico) piu le sedi attive dell'account omonimo. La Direzione che copre TUTTE le sedi
  dell'azienda opera su ogni oggetto, anche senza sede; con mandato parziale solo su oggetti con almeno una
  sede, tutte nel proprio mandato. Impostare un blocco fuori mandato: 403 `ambito_insufficiente` (anche per
  un oggetto sconosciuto: non si distingue). Per `audit_sicurezza` le sedi sono quelle delle RIGHE di audit
  coperte dal riferimento (attore, bersaglio o soggetto), non le sedi correnti dell'account: una riga senza
  sede o con sede fuori mandato lascia agire solo la Direzione piena (L2). Elencare: solo i propri;
  togliere un blocco fuori mandato: 404
  uniforme (come id assente o di altra azienda).
- Conflitto d'interesse (L6, PROVVISORIO): nessuna Direzione, piena o parziale, impone o toglie un blocco il
  cui riferimento e il proprio account: 403 `conflitto_interessi` con audit di negazione (nel rilascio, dopo
  l'esistenza del blocco e prima del mandato). Lo fa un'altra Direzione.
- Un solo blocco attivo per categoria e riferimento: il secondo e 409 `transizione_non_valida`.
- Rilascio: il blocco non si cancella (append-only): si valorizzano `lifted_at` e `lifted_by`. Una seconda
  richiesta di rilascio e 409 (PROVVISORIO, come la risoluzione di un avviso), senza nuovo audit.
- Audit nella stessa transazione: `conservazione.blocco_legale.crea` e `.rilascia` (id del blocco come
  bersaglio, `object_code` = `<categoria>:<motivo>`); mai il riferimento ne dati personali. Nessun
  avviso nuovo. L'elenco riuscito registra `conservazione.blocco_legale.elenca` (consentito, `object_code`
  `elenco`, nessun bersaglio): solo codici (L5).
- Il tenant del percorso non arriva qui: lo confronta `sessione_tenant` con l'identita (DEC-31).
"""

# ruff: noqa: S608 (SQL composto solo da frammenti costanti; ogni valore e un parametro)
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal, get_args

from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import contesto, identita, permessi
from hcm_backend.account import (
    NonAutenticato,
    NonConsentito,
    NonTrovato,
    ServizioAccount,
    TransizioneNonValida,
    esegui_protetto,
    evento_audit,
    registra_negazioni,
)
from hcm_backend.conservazione import Categoria
from hcm_backend.identita import DIREZIONE, Attore
from hcm_backend.realtime import Sessione
from hcm_backend.sicurezza import codifica_cursore, decodifica_cursore

CH_BLOCCO = permessi.CH_BLOCCO_LEGALE
A_CREA = "conservazione.blocco_legale.crea"
A_RILASCIA = "conservazione.blocco_legale.rilascia"
A_ELENCO = "conservazione.blocco_legale.elenca"
TIPO_BERSAGLIO = "legal_hold"
LIMITE_PAGINA = 100
# Elenco chiuso dei motivi (VALORE PROVVISORIO, da confermare con le responsabilita privacy, TBD-13).
Motivo = Literal["contenzioso", "richiesta_autorita", "indagine_interna", "conservazione_contrattuale"]
MOTIVI: tuple[str, ...] = get_args(Motivo)

# Storico: sedi degli eventi con quell'aggregato piu le sedi attive dell'account omonimo. Audit di sicurezza
# (L2): le sedi delle RIGHE di audit coperte dal riferimento (attore, bersaglio o soggetto), non le sedi
# correnti dell'account; una riga senza sede lascia un NULL nell'array, che non sta in nessun mandato.
_SEDI_STORICO = (
    "SELECT e.site_id FROM operational_history_event e WHERE e.tenant_id = {t} AND e.aggregate_id = {r} "
    "UNION SELECT s.site_id FROM account_site_scope s WHERE s.tenant_id = {t} AND s.account_id = {r} "
    "AND s.revoked_at IS NULL"
)
_SEDI_AUDIT = (
    "SELECT DISTINCT a.scope_site_id FROM security_audit_event a WHERE a.tenant_id = {t} "
    "AND ({r} = a.actor_ref OR {r} = a.target_ref OR {r} = a.subject_account_ref)"
)


# Paziente (0044): le sedi con un accesso ATTIVO (DEC-89); un paziente senza accesso non ha sedi.
_SEDI_PAZIENTE = (
    "SELECT a.site_id FROM patient_site_access a WHERE a.tenant_id = {t} AND a.patient_id = {r} "
    "AND a.revoked_at IS NULL"
)


def _sedi(t: str, r: str, categoria: str) -> str:
    return (
        f"CASE WHEN {categoria} = 'audit_sicurezza' THEN ARRAY({_SEDI_AUDIT.format(t=t, r=r)}) "
        f"WHEN {categoria} = 'paziente' THEN ARRAY({_SEDI_PAZIENTE.format(t=t, r=r)}) "
        f"ELSE ARRAY({_SEDI_STORICO.format(t=t, r=r)}) END"
    )


_SEDI_DEL_BLOCCO = _sedi("h.tenant_id", "h.aggregate_ref", "h.category")
_COLONNE = (
    "h.id, h.category, h.aggregate_ref, h.basis_ref AS reason_code, h.imposed_at, h.authorized_by, "
    "h.lifted_at, h.lifted_by"
)
_SEDI_OGGETTO = text("SELECT " + _sedi(":t", ":r", "CAST(:c AS text)"))
_ATTIVO = text(
    "SELECT 1 FROM legal_hold WHERE tenant_id = :t AND category = :c AND aggregate_ref = :r "
    "AND lifted_at IS NULL"
)
_INSERISCI = text(
    "INSERT INTO legal_hold (tenant_id, category, aggregate_ref, basis_ref, authorized_by) "
    "VALUES (:t, :c, :r, :m, :by) RETURNING id"
)
_RILASCIA = text(
    "UPDATE legal_hold SET lifted_at = clock_timestamp(), lifted_by = :by "
    "WHERE tenant_id = :t AND id = :id AND lifted_at IS NULL"
)


class NuovoBloccoLegale(BaseModel):
    """Corpo di `POST .../legal-holds`: categoria, riferimento opaco e motivo da elenco chiuso."""

    model_config = ConfigDict(extra="forbid")

    category: Categoria
    aggregate_ref: uuid.UUID
    reason_code: Motivo


class RilascioBloccoLegale(BaseModel):
    """Corpo (facoltativo) di `POST .../legal-holds/{id}/release`: nessun campo."""

    model_config = ConfigDict(extra="forbid")


class BloccoLegalePubblico(BaseModel):
    """Un blocco: solo codici e riferimenti opachi. `reason_code` e uno dei `MOTIVI` per i blocchi creati
    dalle rotte; i blocchi inseriti dal proprietario (fixture) possono avere un altro codice sintetico."""

    id: uuid.UUID
    category: Categoria
    aggregate_ref: uuid.UUID
    reason_code: str
    state: Literal["attivo", "rilasciato"]
    imposed_at: datetime
    authorized_by: uuid.UUID
    lifted_at: datetime | None
    lifted_by: uuid.UUID | None


class PaginaBlocchiLegali(BaseModel):
    items: list[BloccoLegalePubblico]
    next_cursor: str | None


def _pubblico(riga: Any) -> BloccoLegalePubblico:
    d = dict(riga._mapping)
    d.pop("sedi", None)
    return BloccoLegalePubblico(**d, state="attivo" if d["lifted_at"] is None else "rilasciato")


class ServizioBloccoLegale:
    def __init__(self, servizio: ServizioAccount) -> None:
        self.engine = servizio.engine
        self.registro = servizio.registro
        self.orologio = servizio.orologio

    async def _direzione(
        self, conn: AsyncConnection, sessione: Sessione
    ) -> tuple[Attore, frozenset[uuid.UUID], bool]:
        """Attore attivo e D riletto dal database; A e O non arrivano mai a leggere una riga. Restituisce le
        sedi su cui la chiave e consentita e se coprono tutte le sedi dell'azienda."""
        attore = await identita.carica_attore(conn, sessione, self.orologio())
        if attore is None:
            raise NonAutenticato("sessione_non_valida")
        if attore.ruolo != DIREZIONE:
            raise NonConsentito("ruolo_non_consentito", oggetto=CH_BLOCCO)
        sedi = frozenset(s for s in attore.site_ids if permessi.consentito(attore, CH_BLOCCO, s))
        if not sedi:
            raise NonConsentito("permesso_negato", oggetto=CH_BLOCCO)
        tutte = attore.sedi_azienda is not None and attore.sedi_azienda <= sedi
        return attore, sedi, tutte

    # -- creazione -------------------------------------------------------------------------------

    async def crea(self, sessione: Sessione, dati: NuovoBloccoLegale) -> BloccoLegalePubblico:
        async with (
            registra_negazioni(self.registro, sessione, A_CREA, tipo_target=TIPO_BERSAGLIO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore, sedi, tutte = await self._direzione(conn, sessione)
            if (
                dati.aggregate_ref == attore.account_id
            ):  # conflitto d'interesse (L6): nessuna D, nemmeno piena
                raise NonConsentito("conflitto_interessi", oggetto=CH_BLOCCO)
            sedi_oggetto = frozenset(
                (
                    await conn.execute(
                        _SEDI_OGGETTO, {"t": attore.tenant_id, "c": dati.category, "r": dati.aggregate_ref}
                    )
                ).scalar_one()
            )
            if not tutte and not (sedi_oggetto and sedi_oggetto <= sedi):
                raise NonConsentito("ambito_insufficiente", oggetto=CH_BLOCCO)
            parametri = {"t": attore.tenant_id, "c": dati.category, "r": dati.aggregate_ref}
            if (await conn.execute(_ATTIVO, parametri)).first() is not None:
                raise TransizioneNonValida("blocco_gia_attivo")
            try:
                nuovo = (
                    await esegui_protetto(
                        conn,
                        _INSERISCI,
                        {**parametri, "m": dati.reason_code, "by": attore.account_id},
                        attore.account_id,
                    )
                ).scalar_one()
            except IntegrityError as exc:
                if getattr(exc.orig, "sqlstate", None) == "23505":  # gara con un altro blocco attivo
                    raise TransizioneNonValida("blocco_gia_attivo") from exc
                raise
            evento = evento_audit(
                attore,
                A_CREA,
                "consentito",
                nuovo,
                sedi_oggetto - {None},
                oggetto=f"{dati.category}:{dati.reason_code}",
                tipo=TIPO_BERSAGLIO,
            )
            if evento is not None:
                await self.registro.registra(evento, conn)
            riga = (await self._leggi(conn, attore.tenant_id, nuovo)).one()
        return _pubblico(riga)

    @staticmethod
    async def _leggi(conn: AsyncConnection, tenant: uuid.UUID, id_: uuid.UUID, blocca: bool = False) -> Any:
        return await conn.execute(
            text(
                f"SELECT {_COLONNE}, {_SEDI_DEL_BLOCCO} AS sedi FROM legal_hold h "
                f"WHERE h.tenant_id = :t AND h.id = :id{' FOR UPDATE OF h' if blocca else ''}"
            ),
            {"t": tenant, "id": id_},
        )

    # -- elenco ----------------------------------------------------------------------------------

    async def elenca(
        self,
        sessione: Sessione,
        stato: str | None,
        categoria: str | None,
        cursore: str | None,
        limite: int,
    ) -> PaginaBlocchiLegali:
        limite = max(1, min(limite, LIMITE_PAGINA))
        async with (
            registra_negazioni(self.registro, sessione, A_ELENCO, tipo_target=TIPO_BERSAGLIO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore, sedi, tutte = await self._direzione(conn, sessione)
            parametri: dict[str, Any] = {"t": attore.tenant_id, "limite": limite + 1}
            clausole = ["h.tenant_id = :t"]
            if stato is not None:
                clausole.append("h.lifted_at IS NULL" if stato == "attivo" else "h.lifted_at IS NOT NULL")
            if categoria is not None:
                clausole.append("h.category = :categoria")
                parametri["categoria"] = categoria
            if cursore is not None:
                istante, id_ = decodifica_cursore(cursore)
                clausole.append("(h.imposed_at, h.id) < (:c_ora, :c_id)")
                parametri |= {"c_ora": istante, "c_id": id_}
            # `sedi` e calcolata nella sottoquery: con mandato parziale si tiene solo cio che sta per intero
            # nel mandato (un oggetto senza sede non e di nessuna sede)
            filtro = ""
            if not tutte:
                filtro = " WHERE cardinality(q.sedi) > 0 AND q.sedi <@ CAST(:mie AS uuid[])"
                parametri["mie"] = sorted(sedi)
            righe = (
                await conn.execute(
                    text(
                        f"SELECT q.* FROM (SELECT {_COLONNE}, {_SEDI_DEL_BLOCCO} AS sedi FROM legal_hold h "
                        f"WHERE {' AND '.join(clausole)}) q{filtro} "
                        "ORDER BY q.imposed_at DESC, q.id DESC LIMIT :limite"
                    ),
                    parametri,
                )
            ).all()
            pagina = righe[:limite]
            evento = evento_audit(attore, A_ELENCO, "consentito", None, set(), oggetto="elenco")
            if evento is not None:
                await self.registro.registra(evento, conn)
        return PaginaBlocchiLegali(
            items=[_pubblico(r) for r in pagina],
            next_cursor=codifica_cursore(pagina[-1].imposed_at, pagina[-1].id)
            if len(righe) > limite
            else None,
        )

    # -- rilascio --------------------------------------------------------------------------------

    async def rilascia(self, sessione: Sessione, blocco_id: uuid.UUID) -> BloccoLegalePubblico:
        """Toglie il blocco, una volta sola. Blocco assente, di un'altra azienda o fuori mandato: 404
        uniforme. Gia rilasciato: 409 (nessun nuovo audit)."""
        async with (
            registra_negazioni(self.registro, sessione, A_RILASCIA, tipo_target=TIPO_BERSAGLIO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore, sedi, tutte = await self._direzione(conn, sessione)
            riga = (await self._leggi(conn, attore.tenant_id, blocco_id, blocca=True)).one_or_none()
            sedi_blocco = frozenset(riga.sedi) if riga is not None else frozenset()
            if riga is not None and riga.aggregate_ref == attore.account_id:  # conflitto d'interesse (L6)
                raise NonConsentito("conflitto_interessi", oggetto=CH_BLOCCO)
            if riga is None or (not tutte and not (sedi_blocco and sedi_blocco <= sedi)):
                # stessa risposta per id assente, altra azienda o fuori mandato (il motivo e solo per l'audit)
                raise NonTrovato("blocco_non_disponibile", blocco_id)
            if riga.lifted_at is not None:
                raise TransizioneNonValida("blocco_gia_rilasciato", blocco_id)
            await esegui_protetto(
                conn, _RILASCIA, {"t": attore.tenant_id, "id": blocco_id, "by": attore.account_id}, blocco_id
            )
            evento = evento_audit(
                attore,
                A_RILASCIA,
                "consentito",
                blocco_id,
                sedi_blocco - {None},
                oggetto=f"{riga.category}:{riga.reason_code}",
                tipo=TIPO_BERSAGLIO,
            )
            if evento is not None:
                await self.registro.registra(evento, conn)
            rilasciato = (await self._leggi(conn, attore.tenant_id, blocco_id)).one()
        return _pubblico(rilasciato)
