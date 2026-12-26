"""Note di una visita (W-HUB-019, W-HUB-020; REQ-HUB-019/020; CA-HUB-019-01, CA-HUB-020-01; PER-026, PER-028; HCM-08
`S/visits/{id}/notes`; DEC-155; DoR M08 §6).

- Due testi separati: `interna`, che legge e scrive solo l'ufficio con PER-026, e `istruzioni` per l'operatore, che l'ufficio legge
  con PER-028 e l'operatore assegnato trova nel dettaglio della sua visita (`visite.leggi_mia`). La nota interna non e in nessuna
  risposta di `/me`.
- Ogni salvataggio e una revisione nuova (`visit_note_revision`, sola aggiunta): chi salva dice quale revisione aveva letto; se
  intanto ne e nata un'altra, 409 e si rilegge. Testo uguale: niente di nuovo.
- Le istruzioni si cambiano finche la visita non e conclusa sul posto; la nota interna anche dopo. Annullata: nessuna.
- Testo libero: vive solo in quella tabella. Storico e audit dicono che la nota e cambiata, mai il testo (L12).
"""

# ruff: noqa: E501 (testo lungo; SQL)
from __future__ import annotations

import unicodedata
import uuid
from datetime import datetime
from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import (
    account,
    annullamenti,
    conferma,
    esecuzione,
    identita,
    modifiche,
    permessi,
    sedi,
    storico,
    visite,
)
from hcm_backend.pianificazione import Verifica

CH_NOTE = "operativo.visita.note_esecuzione"  # PER-026
A_LEGGI = "visite.note"
A_SCRIVI = "visite.nota_modifica"
EVENTO = "visita.nota_cambiata"
M_CAMBIATA = "nota_cambiata"
NotTipo = Literal["interna", "istruzioni"]
TIPI: tuple[str, ...] = get_args(NotTipo)  # copia congelata nella migrazione 0061
NOTA_MASSIMA = 500  # PROVVISORIO (DEC-155); copia congelata nella migrazione 0061
STORIA_MASSIMA = 50  # le revisioni piu recenti


class NotaCambiata(account.ConflittoRisorsa):
    voce = (M_CAMBIATA, "Un altro ha salvato questa nota: rileggerla prima di cambiarla")


class NotRevisione(BaseModel):
    revision: int
    body: str | None
    author_name: str
    created_at: datetime


class NotTesto(BaseModel):
    """`revision` 0: mai scritta. `history`: dalla piu recente, quella in vigore compresa."""

    body: str | None
    revision: int
    editable: bool
    history: list[NotRevisione]


class NotNote(BaseModel):
    """`internal` e nulla per chi non puo vederla (PER-026)."""

    internal: NotTesto | None
    instructions: NotTesto


class NotModifica(BaseModel):
    """`observed_revision`: la revisione che si aveva davanti. `body` vuoto o nullo: la nota si toglie, le revisioni restano."""

    model_config = ConfigDict(extra="forbid")

    kind: NotTipo
    body: str | None = Field(max_length=NOTA_MASSIMA)
    observed_revision: int = Field(ge=0)

    @field_validator("body")
    @classmethod
    def _pulito(cls, v: str | None) -> str | None:
        pulito = "\n".join(" ".join(r.split()) for r in (v or "").replace("\r\n", "\n").split("\n")).strip()
        if any(unicodedata.category(c) in ("Cc", "Cs") for c in pulito if c != "\n"):
            raise ValueError("nota non ammessa")
        return pulito or None


_VISITA = text(
    "SELECT v.lifecycle_state, COALESCE((SELECT y.state FROM visit_execution y WHERE y.tenant_id = v.tenant_id AND y.visit_id = v.id "
    "AND y.active), 'da_eseguire') FROM visit v WHERE v.tenant_id = :t AND v.site_id = :s AND v.id = :v"
)
_BLOCCA = text("SELECT 1 FROM visit WHERE tenant_id = :t AND site_id = :s AND id = :v FOR NO KEY UPDATE")
_REVISIONI = text(
    "SELECT n.revision_no, n.body, a.display_name, n.created_at FROM visit_note_revision n "
    "JOIN account a ON a.tenant_id = n.tenant_id AND a.id = n.author_account_id "
    "WHERE n.tenant_id = :t AND n.visit_id = :v AND n.note_kind = :k ORDER BY n.revision_no DESC LIMIT :n"
)
_SCRIVI = text(
    "INSERT INTO visit_note_revision (tenant_id, site_id, visit_id, note_kind, revision_no, body, author_account_id) "
    "VALUES (:t, :s, :v, :k, :n, :testo, :by)"
)


async def _testo(
    conn: AsyncConnection, t: uuid.UUID, visita: uuid.UUID, tipo: str, modificabile: bool
) -> NotTesto:
    righe = (
        await conn.execute(_REVISIONI, {"t": t, "v": visita, "k": tipo, "n": STORIA_MASSIMA})
    ).all()  # fmt: skip
    storia = [NotRevisione(revision=r[0], body=r[1], author_name=r[2], created_at=r[3]) for r in righe]
    return NotTesto(
        body=storia[0].body if storia else None,
        revision=storia[0].revision if storia else 0,
        editable=modificabile,
        history=storia,
    )


class ServizioNote:
    def __init__(self, servizio_visite: visite.ServizioVisite) -> None:
        self.visite = servizio_visite

    async def leggi(self, sede: sedi.SedeAttiva, visita: uuid.UUID) -> NotNote:
        async with self.visite.scrittura(sede.sessione, A_LEGGI) as conn:
            attore = await sedi.verifica_in(conn, sede, self.visite.orologio())
            self.visite._consentito(attore, sede.site_id)
            return await self._leggi(conn, attore, sede.site_id, visita)

    @staticmethod
    async def _leggi(
        conn: AsyncConnection, attore: identita.Attore, s: uuid.UUID, visita: uuid.UUID
    ) -> NotNote:
        t = attore.tenant_id
        r = (await conn.execute(_VISITA, {"t": t, "s": s, "v": visita})).one_or_none()
        if r is None:  # altra sede, altra azienda o inesistente: la stessa risposta
            raise account.NonTrovato(visite.M_NON_TROVATA, None, {s}, visite.CH_CALENDARIO)
        scrive = permessi.consentito(attore, CH_NOTE, s) and r[0] == "confermata"
        return NotNote(
            internal=await _testo(conn, t, visita, "interna", scrive)
            if permessi.consentito(attore, CH_NOTE, s)
            else None,
            instructions=await _testo(
                conn, t, visita, "istruzioni", scrive and r[1] not in esecuzione.CHIUSE
            ),
        )

    async def modifica(
        self,
        servizio: conferma.ServizioConferma,
        sede: sedi.SedeAttiva,
        visita: uuid.UUID,
        dati: NotModifica,
        verifica: Verifica,
    ) -> NotNote:
        s = sede.site_id

        async def corpo(conn: AsyncConnection, attore: identita.Attore, adesso: datetime) -> NotNote:
            t, chiave = attore.tenant_id, {"t": attore.tenant_id, "s": s, "v": visita}
            await conn.execute(
                _BLOCCA, chiave
            )  # due salvataggi, o un salvataggio e la chiusura, vanno in fila
            note = await self._leggi(conn, attore, s, visita)
            ora = note.internal if dati.kind == "interna" else note.instructions
            if ora is None or not ora.editable:
                raise modifiche.VisitaNonModificabile("visita_non_modificabile", visita, {s}, CH_NOTE)
            if ora.revision != dati.observed_revision:
                raise NotaCambiata(M_CAMBIATA, visita, {s}, CH_NOTE)
            if ora.body == dati.body:
                return note
            await conn.execute(
                _SCRIVI,
                {
                    **chiave,
                    "k": dati.kind,
                    "n": ora.revision + 1,
                    "testo": dati.body,
                    "by": attore.account_id,
                },
            )
            await storico.registra(
                conn,
                tenant_id=t,
                site_id=s,
                aggregate_type="visita",
                aggregate_id=visita,
                event_type=EVENTO,
                actor_account_id=attore.account_id,
                after={"nota": dati.kind, "revisione": str(ora.revision + 1)},
            )
            return await self._leggi(conn, attore, s, visita)

        return await annullamenti.in_transazione(
            servizio, sede, A_SCRIVI, visite.TIPO, CH_NOTE, visita, verifica, corpo
        )
