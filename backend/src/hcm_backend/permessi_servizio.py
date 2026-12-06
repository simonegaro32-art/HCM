"""Gestione di eccezioni individuali e deleghe di un account (W-SEC-001; REQ-SEC-001, CA-SEC-001-01).

Solo la Direzione (D) concede e revoca (HCM-04 PER-015/016/017); A e O ricevono 403 `ruolo_non_consentito`
PRIMA di leggere il bersaglio. Regole (ogni negazione registra un audit con `reason_code` fisso, mai input):

1. Mai su se stessi: 403 `auto_escalation`.
2. Eccezioni solo su A e O; deleghe solo su A; su D (e delega su O): 403 `bersaglio_non_ammesso`.
3. Chiave non delegabile o vietata, con qualunque effetto: 403 `non_delegabile`.
4. `allow`: catalogo VUOTO (`permessi.ALLOW_AMMESSI`, DEC-32): 403 `eccezione_non_ammessa`.
   `deny`: solo su chiavi che il ruolo del bersaglio ha di base, escluse recupero, sessioni e credenziali
   proprie: altrimenti 422 `deny_non_ammesso`.
5. Le sedi indicate stanno fra gli ambiti attivi del bersaglio E del D (403 `ambito_insufficiente`); un
   account multisede coperto in parte dal D non si modifica (come in W-SEC-002); nessuna sede in comune: 404.
6. Bersaglio disattivato: 409; sospeso ammesso. `If-Match` sulla `version` dell'account (428, 412) con lock
   `FOR NO KEY UPDATE`, lo stesso di W-SEC-002 (nessun deadlock con la sospensione).
7. PUT sostituisce l'insieme attivo (diff: si revoca cio che manca, si inserisce cio che e nuovo); il corpo
   e limitato a `MAX_VOCI` voci, senza duplicati, con chiavi del catalogo.

Revoca effettiva: una riduzione (deny aggiunto, allow o delega revocati) incrementa `auth_revision` e la
`version` dell'account nella stessa transazione: i ticket precedenti dell'account valgono piu (401). Una
concessione incrementa solo la `version`. Dopo il commit chi chiama rivaluta gli ambiti dei WebSocket.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import contesto, identita, permessi, storico
from hcm_backend.account import (
    Bersaglio,
    NonAutenticato,
    NonConsentito,
    RichiestaNonValida,
    ServizioAccount,
    TransizioneNonValida,
    VersioneDiversa,
    esegui_protetto,
    evento_audit,
    registra_negazioni,
)
from hcm_backend.identita import AMMINISTRATIVO, DIREZIONE, Attore
from hcm_backend.permessi import (
    ALLOW,
    DENY,
    DelegaPubblica,
    EccezionePubblica,
    SostituisciDeleghe,
    SostituisciEccezioni,
    VistaPermessi,
)
from hcm_backend.realtime import Sessione

_ECCEZIONI = text(
    "SELECT id, permission_key, scope_site_id, effect, effective_from FROM permission_exception "
    "WHERE tenant_id = :t AND account_id = :a AND revoked_at IS NULL "
    "ORDER BY permission_key, scope_site_id NULLS FIRST"
)
_DELEGHE = text(
    "SELECT id, kind, site_id, granted_at FROM delegation "
    "WHERE tenant_id = :t AND account_id = :a AND revoked_at IS NULL ORDER BY kind, site_id"
)
_REVOCA_ECCEZIONE = text(
    "UPDATE permission_exception SET revoked_at = now(), revoked_by = :actor "
    "WHERE tenant_id = :t AND id = :id AND revoked_at IS NULL"
)
_REVOCA_DELEGA = text(
    "UPDATE delegation SET revoked_at = now(), revoked_by = :actor "
    "WHERE tenant_id = :t AND id = :id AND revoked_at IS NULL"
)
_NUOVA_ECCEZIONE = text(
    "INSERT INTO permission_exception "
    "(tenant_id, account_id, permission_key, scope_site_id, effect, granted_by) "
    "VALUES (:t, :a, :k, :s, :e, :actor)"
)
_NUOVA_DELEGA = text(
    "INSERT INTO delegation (tenant_id, account_id, kind, site_id, granted_by) "
    "VALUES (:t, :a, :k, :s, :actor)"
)
_AGGIORNA_ACCOUNT = text(
    "UPDATE account SET version = version + 1, auth_revision = auth_revision + :inc, "
    "updated_at = now(), updated_by = :actor WHERE tenant_id = :t AND id = :a RETURNING version"
)

A_ECCEZIONI = "permessi.eccezioni.sostituzione"
A_DELEGHE = "permessi.deleghe.sostituzione"
A_LETTURA = "permessi.lettura"


@dataclass(frozen=True)
class EsitoPermessi:
    vista: VistaPermessi
    ridotto: bool  # una riduzione: chi chiama rivaluta i WebSocket dell'account dopo il commit


@dataclass(frozen=True)
class _Diff:
    eventi: list[tuple[str, str, uuid.UUID | None, str]]  # (azione, oggetto, sede, effetto)
    ridotto: bool
    cambiato: bool


@dataclass(frozen=True)
class _Riga:
    id: uuid.UUID
    chiave: str  # permission_key oppure kind
    sede: uuid.UUID | None
    effetto: str  # allow/deny; per le deleghe vuoto


async def _esegui(conn: AsyncConnection, istruzione: Any, parametri: dict[str, Any], b: Bersaglio) -> Any:
    """Mappatura dei rifiuti dei trigger (m-g): vedi `account.esegui_protetto`."""
    return await esegui_protetto(conn, istruzione, parametri, b.id)


class ServizioPermessi:
    def __init__(self, servizio: ServizioAccount) -> None:
        self.servizio = servizio
        self.engine = servizio.engine
        self.registro = servizio.registro

    # -- accessi comuni -------------------------------------------------------------------------

    @staticmethod
    async def _attore_direzione(conn: AsyncConnection, sessione: Sessione) -> Attore:
        """Attore attivo e D, letto dal database. A e O non arrivano mai a leggere il bersaglio."""
        attore = await identita.carica_attore(conn, sessione)
        if attore is None:
            raise NonAutenticato("sessione_non_valida")
        if attore.ruolo != DIREZIONE:
            raise NonConsentito("ruolo_non_consentito")
        return attore

    async def _vista(
        self, conn: AsyncConnection, attore: Attore, b: Bersaglio, versione: int
    ) -> VistaPermessi:
        """Vista dell'account: solo le sedi nell'ambito del D (le altre non si rivelano)."""
        visibili = sorted(b.site_ids & attore.site_ids)
        p = {"t": attore.tenant_id, "a": b.id}
        eccezioni = [
            EccezionePubblica(permission_key=r[1], site_id=r[2], effect=r[3], effective_from=r[4])
            for r in await conn.execute(_ECCEZIONI, p)
            if r[2] is None or r[2] in attore.site_ids
        ]
        deleghe = [
            DelegaPubblica(kind=r[1], site_id=r[2], granted_at=r[3])
            for r in await conn.execute(_DELEGHE, p)
            if r[2] in attore.site_ids
        ]
        return VistaPermessi(
            account_id=b.id,
            role_code=b.ruolo,  # type: ignore[arg-type]
            version=versione,
            baseline=permessi.baseline(b.ruolo, visibili),
            exceptions=eccezioni,
            delegations=deleghe,
        )

    # -- lettura --------------------------------------------------------------------------------

    async def leggi(self, sessione: Sessione, account_id: uuid.UUID) -> VistaPermessi:
        async with (
            registra_negazioni(self.registro, sessione, A_LETTURA),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await self._attore_direzione(conn, sessione)
            b = await self.servizio._bersaglio(conn, attore, account_id, blocca=False)
            vista = await self._vista(conn, attore, b, b.versione)
            evento = evento_audit(attore, A_LETTURA, "consentito", b.id, b.site_ids & attore.site_ids)
            if evento is not None:
                await self.registro.registra(evento, conn)
        return vista

    # -- sostituzione ---------------------------------------------------------------------------

    async def _bersaglio_modificabile(
        self, conn: AsyncConnection, attore: Attore, account_id: uuid.UUID, versione: int, *, ruoli: set[str]
    ) -> Bersaglio:
        """Controlli comuni delle sostituzioni, nell'ordine: se stessi, esistenza e ambito (404), ruolo del
        bersaglio, ambito completo, `version`, stato. Il bersaglio e bloccato (`FOR NO KEY UPDATE`)."""
        if account_id == attore.account_id:
            raise NonConsentito("auto_escalation", account_id)
        b = await self.servizio._bersaglio(conn, attore, account_id, blocca=True)
        visibili = b.site_ids & attore.site_ids
        if b.ruolo not in ruoli:
            raise NonConsentito("bersaglio_non_ammesso", b.id, visibili)
        if (
            not b.site_ids <= attore.site_ids
        ):  # multisede coperto in parte: nessun potere cross-scope (HCM-04 3.6)
            raise NonConsentito("ambito_insufficiente", b.id, visibili)
        if b.versione != versione:
            raise VersioneDiversa("versione_diversa", b.id, visibili)
        if b.stato == "disattivato":
            raise TransizioneNonValida("bersaglio_disattivato", b.id, visibili)
        return b

    @staticmethod
    async def _righe(
        conn: AsyncConnection, attore: Attore, account_id: uuid.UUID, eccezioni: bool
    ) -> list[_Riga]:
        p = {"t": attore.tenant_id, "a": account_id}
        if eccezioni:
            return [_Riga(r[0], r[1], r[2], r[3]) for r in await conn.execute(_ECCEZIONI, p)]
        return [_Riga(r[0], r[1], r[2], "") for r in await conn.execute(_DELEGHE, p)]

    @staticmethod
    def _valida_eccezioni(
        b: Bersaglio, attore: Attore, dati: SostituisciEccezioni, attuali: list[_Riga]
    ) -> None:
        esistenti = {(r.chiave, r.sede) for r in attuali}
        # il permesso di gestire le eccezioni vale anche per un corpo vuoto (m-a)
        if not all(permessi.consentito(attore, permessi.CH_ECCEZIONI, s) for s in b.site_ids):
            raise NonConsentito("permesso_negato", b.id)
        for voce in dati.exceptions:
            chiave, sede = voce.permission_key, voce.site_id
            if chiave in permessi.NON_DELEGABILI:  # qualunque effetto
                raise NonConsentito("non_delegabile", b.id, oggetto=chiave)
            if voce.effect == ALLOW and chiave not in permessi.ALLOW_AMMESSI:
                raise NonConsentito("eccezione_non_ammessa", b.id, oggetto=chiave)
            if voce.effect == DENY and not permessi.deny_ammesso(b.ruolo, chiave):
                raise RichiestaNonValida("deny_non_ammesso", b.id, oggetto=chiave, campo="permission_key")
            # Una voce NUOVA sta fra le sedi del bersaglio e del D. Un deny gia attivo su una sede ormai tolta
            # al bersaglio, ma nell'ambito del D, si puo rinviare tale e quale (il corpo del GET, I1).
            if sede is not None and (
                sede not in attore.site_ids or (sede not in b.site_ids and (chiave, sede) not in esistenti)
            ):
                raise NonConsentito("ambito_insufficiente", b.id, {sede}, oggetto=chiave)

    async def sostituisci_eccezioni(
        self, sessione: Sessione, account_id: uuid.UUID, dati: SostituisciEccezioni, versione: int
    ) -> EsitoPermessi:
        async with (
            registra_negazioni(self.registro, sessione, A_ECCEZIONI),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await self._attore_direzione(conn, sessione)
            b = await self._bersaglio_modificabile(
                conn, attore, account_id, versione, ruoli={AMMINISTRATIVO, identita.OPERATORE}
            )
            attuali = await self._righe(conn, attore, b.id, True)
            self._valida_eccezioni(b, attore, dati, attuali)
            desiderate: dict[tuple[str, uuid.UUID | None], str] = {
                (v.permission_key, v.site_id): v.effect for v in dati.exceptions
            }
            esito = await self._applica(conn, attore, b, attuali, desiderate, eccezioni=True)
            versione_nuova = await self._versione(conn, attore, b, esito.ridotto, esito.cambiato)
            vista = await self._vista(conn, attore, b, versione_nuova)
            await self._registra_voci(conn, attore, b, esito.eventi)
        return EsitoPermessi(vista, esito.ridotto)

    def _valida_deleghe(
        self, b: Bersaglio, attore: Attore, dati: SostituisciDeleghe, attuali: list[_Riga]
    ) -> None:
        desiderate = {(v.kind, v.site_id) for v in dati.delegations}
        # anche le deleghe che si revocano richiedono il permesso della loro chiave (m-a)
        for riga in attuali:
            if riga.sede in attore.site_ids and (riga.chiave, riga.sede) not in desiderate:
                if not permessi.consentito(attore, permessi.CH_DELEGA[riga.chiave], riga.sede):
                    raise NonConsentito("permesso_negato", b.id, {riga.sede}, oggetto=riga.chiave)
        for voce in dati.delegations:
            if voce.site_id not in b.site_ids or voce.site_id not in attore.site_ids:
                raise NonConsentito("ambito_insufficiente", b.id, {voce.site_id}, oggetto=voce.kind)
            if not permessi.consentito(attore, permessi.CH_DELEGA[voce.kind], voce.site_id):
                raise NonConsentito("permesso_negato", b.id, {voce.site_id}, oggetto=voce.kind)

    async def sostituisci_deleghe(
        self, sessione: Sessione, account_id: uuid.UUID, dati: SostituisciDeleghe, versione: int
    ) -> EsitoPermessi:
        async with (
            registra_negazioni(self.registro, sessione, A_DELEGHE),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await self._attore_direzione(conn, sessione)
            b = await self._bersaglio_modificabile(conn, attore, account_id, versione, ruoli={AMMINISTRATIVO})
            attuali = await self._righe(conn, attore, b.id, False)
            self._valida_deleghe(b, attore, dati, attuali)
            desiderate: dict[tuple[str, uuid.UUID | None], str] = {
                (v.kind, v.site_id): "" for v in dati.delegations
            }
            esito = await self._applica(conn, attore, b, attuali, desiderate, eccezioni=False)
            versione_nuova = await self._versione(conn, attore, b, esito.ridotto, esito.cambiato)
            vista = await self._vista(conn, attore, b, versione_nuova)
            await self._registra_voci(conn, attore, b, esito.eventi)
        return EsitoPermessi(vista, esito.ridotto)

    # -- applicazione del diff ------------------------------------------------------------------

    async def _applica(
        self,
        conn: AsyncConnection,
        attore: Attore,
        b: Bersaglio,
        attuali: list[_Riga],
        desiderate: dict[tuple[str, uuid.UUID | None], str],
        *,
        eccezioni: bool,
    ) -> _Diff:
        """Revoca cio che manca o cambia effetto, poi inserisce cio che e nuovo (stessa transazione)."""
        # solo le righe senza sede o nell'ambito del D: le altre (es. un deny su una sede tolta al bersaglio
        # che il D non copre) non si toccano mai (I1)
        per_chiave = {(r.chiave, r.sede): r for r in attuali if r.sede is None or r.sede in attore.site_ids}
        tipo = "eccezione" if eccezioni else "delega"
        eventi: list[tuple[str, str, uuid.UUID | None, str]] = []
        ridotto = False
        for voce, riga in per_chiave.items():
            if voce in desiderate and desiderate[voce] == riga.effetto:
                continue
            await _esegui(
                conn,
                _REVOCA_ECCEZIONE if eccezioni else _REVOCA_DELEGA,
                {"t": attore.tenant_id, "id": riga.id, "actor": attore.account_id},
                b,
            )
            eventi.append((f"permessi.{tipo}.revocata", riga.chiave, riga.sede, riga.effetto))
            ridotto = (
                ridotto or not eccezioni or riga.effetto == ALLOW
            )  # revocare una delega o un allow riduce
        for (chiave, sede), effetto in sorted(desiderate.items(), key=lambda kv: (kv[0][0], str(kv[0][1]))):
            esistente = per_chiave.get((chiave, sede))
            if esistente is not None and esistente.effetto == effetto:
                continue
            p = {"t": attore.tenant_id, "a": b.id, "k": chiave, "s": sede, "actor": attore.account_id}
            await _esegui(
                conn,
                _NUOVA_ECCEZIONE if eccezioni else _NUOVA_DELEGA,
                {**p, "e": effetto} if eccezioni else p,
                b,
            )
            eventi.append((f"permessi.{tipo}.concessa", chiave, sede, effetto))
            ridotto = ridotto or (eccezioni and effetto == DENY)  # un deny riduce
        return _Diff(eventi, ridotto, bool(eventi))

    @staticmethod
    async def _versione(
        conn: AsyncConnection, attore: Attore, b: Bersaglio, ridotto: bool, cambiato: bool
    ) -> int:
        """`version` +1 se qualcosa e cambiato; `auth_revision` +1 solo se un permesso si e ridotto."""
        if not cambiato:
            return b.versione
        nuova = await conn.execute(
            _AGGIORNA_ACCOUNT,
            {"inc": 1 if ridotto else 0, "actor": attore.account_id, "t": attore.tenant_id, "a": b.id},
        )
        return int(nuova.scalar_one())

    async def _registra_voci(
        self,
        conn: AsyncConnection,
        attore: Attore,
        b: Bersaglio,
        eventi: list[tuple[str, str, uuid.UUID | None, str]],
    ) -> None:
        """Un evento per voce, nella transazione della modifica (W-SEC-009): codici fissi, nessun dato
        personale. Se la scrittura di una prova fallisce, la modifica non si committa."""
        for azione, oggetto, sede, effetto in eventi:
            evento = evento_audit(
                attore,
                azione,
                "consentito",
                b.id,
                {sede} if sede else set(),
                # l'effetto non e un motivo (m-e): `object_code` composto `<chiave>:<allow|deny>` per le
                # eccezioni; la sola chiave per le deleghe; `reason_code` resta vuoto
                oggetto=f"{oggetto}:{effetto}" if effetto else oggetto,
            )
            if evento is not None:
                await self.registro.registra(evento, conn)
            await self._registra_storico(conn, attore, b, azione, oggetto, sede, effetto)

    @staticmethod
    async def _registra_storico(
        conn: AsyncConnection,
        attore: Attore,
        b: Bersaglio,
        azione: str,
        oggetto: str,
        sede: uuid.UUID | None,
        effetto: str,
    ) -> None:
        """Storico operativo (W-LIF-008), separato dall'audit di sicurezza e nella stessa transazione: un
        evento per ogni sede interessata (la sede della voce, o quelle del bersaglio coperte dall'attore se
        vale per tutte). L7 (provvisorio, restrittivo): lo storico dice SOLO che i permessi dell'account sono
        stati ridotti o ampliati; chiave, effetto e tipo di delega restano nell'audit di sicurezza, che solo
        la Direzione legge (BR-HIS-001, PER-060). Mai dati personali."""
        revocata = azione.endswith(".revocata")
        if azione.startswith("permessi.eccezione."):
            # un deny concesso o un allow revocato riducono; il contrario amplia
            esito = "ridotti" if (effetto == "deny") != revocata else "ampliati"
        else:  # deleghe: concessa amplia, revocata riduce
            esito = "ridotti" if revocata else "ampliati"
        sedi = [sede] if sede is not None else sorted(b.site_ids & attore.site_ids)
        for sede_storico in sedi:
            await storico.registra(
                conn,
                tenant_id=attore.tenant_id,
                site_id=sede_storico,
                aggregate_type="account_permessi",
                aggregate_id=b.id,
                event_type="account.permessi_modificati",
                actor_account_id=attore.account_id,
                before=None,
                after={"esito": esito},
            )
