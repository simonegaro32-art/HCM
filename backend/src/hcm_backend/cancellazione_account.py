"""Cancellazione lecita di un account: anonimizzazione e limitazione (W-HIS-002; REQ-HIS-002, CA-HIS-002-01).

HCM-04 SEC-POL-016/017/019 (blocchi, anonimizzazione reale, interventi separati e autorizzati), PER-062/063
(chiavi `gdpr.rettifica_limitazione` e `gdpr.cancellazione`), SV-22/23/29; HCM-07 DAT-017/018/019; HCM-10
INF-027; DEC-49 (legal hold), DEC-50 (cancellare un account e anonimizzazione vera), DEC-51 (la delega
privacy dell'Amministrativo non agisce su account della Direzione ne sul proprio: arriva con W-SEC-011).

Questo modulo e la parte di dominio. La rotta riservata alla Direzione e quella di W-HIS-002; W-SEC-011
aggiungera la delega all'Amministrativo con l'anteprima, senza cambiare il dominio.

Regole:
- Solo la Direzione. A e O (anche un A con delega GDPR, finche non c'e W-SEC-011) ricevono 403
  `ruolo_non_consentito` PRIMA di leggere il bersaglio: nessun 404 che riveli l'esistenza di un account della
  Direzione. Un account di un'altra azienda non esiste (404 uniforme, DEC-31).
- Mai sul proprio account (403 `auto_gestione`, coerente con L6 e DEC-51), verificato anche dal database.
- Il bersaglio sta per intero nel mandato della Direzione (403 `ambito_insufficiente`) e la chiave del
  catalogo vale su ogni sua sede (403 `permesso_negato`).
- Anonimizzazione: negata con 409 `blocco_legale_attivo` se esiste un legal hold attivo sull'account
  (qualunque categoria; lo verifica anche il trigger dell'account nel database, per il runtime). 409 e
  non 403: l'attore e autorizzato, lo stato del dato non lo consente (PROVVISORIO).
  La limitazione e ammessa anche sotto blocco: non cancella nulla.
- Idempotenza: la ripetizione di un'operazione gia applicata risponde 200 con `applied: false`, senza nuova
  scrittura ne nuovo audit (PROVVISORIO). La versione (`If-Match`) si controlla solo quando c'e da scrivere.
- `limita` su un account gia anonimizzato: 409. `anonimizza` su un account limitato: ammessa.
- Il vecchio username NON e riservato: dopo l'anonimizzazione non resta alcuna traccia (ne un hash, DEC-50)
  e quindi lo si puo riusare per un account nuovo, che ha un altro id opaco (PROVVISORIO, da confermare).
  Nessuna sessione o credenziale del vecchio account sopravvive (cancellate o chiuse).
- Audit nella stessa transazione, solo codici e UUID: `privacy.account.anonimizza` e `.limita`; bersaglio =
  id dell'account, `reason_code` = motivo del trattamento (elenco chiuso), `object_code` = chiave del
  catalogo. Mai username, email o nome (ne vecchi ne nuovi) in audit, log, evento di stato o marcatore.

Nessuna funzione SECURITY DEFINER (DEC-48, DAT-019). Due tempi:
- sincrono, nella richiesta, con i soli privilegi di colonna del runtime: stato privacy, disattivazione e
  `auth_revision` (le credenziali diventano inutilizzabili subito), username e nome sostituiti,
  sessioni chiuse e senza etichetta, dispositivi e titoli revocati, marcatore, chiavi dei contatori di
  tentativi (`auth_throttle.key_digest`, HMAC di username ed email) sostituite con valori casuali;
- asincrono, `conservazione.completa_anonimizzazioni` con la connessione di `hcm_retention`: cancella
  credenziali, secondo fattore e sfide, azzera le note degli eventi di stato e l'email dell'account (il
  runtime non scrive le colonne dell'email; i trigger della 0023 lo ammettono solo per un account
  anonimizzato).
- Almeno una Direzione attiva resta: lock per azienda (`pg_advisory_xact_lock`, come `integrity`) e sulle
  righe delle Direzioni attive prima del controllo; due Direzioni che si anonimizzano a vicenda: una sola
  passa (l'altra riceve 401 perche non e piu attiva). Deadlock o conflitto di serializzazione: 409.

Riconciliazione dopo un ripristino (SV-29, INF-027 passo 4): il marcatore (`deletion_reconciliation_marker`)
tiene solo id opaco, azione e istante. `riconcilia` riapplica la parte sincrona con la connessione del
proprietario (la procedura di ripristino, non un ruolo applicativo), prima di riaprire gli accessi; la
parte asincrona la completa il job di `hcm_retention` (nel frattempo le credenziali sono inutilizzabili).
I marcatori devono vivere anche FUORI dal backup (`marcatori` li esporta): un
marcatore scritto dopo il punto di ripristino non sta nel backup. Il magazzino esterno e M12 (residuo).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, get_args

from pydantic import BaseModel, ConfigDict
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from hcm_backend import autenticazione, contesto, hub_personale, identita, osservabilita, permessi, recupero
from hcm_backend.account import (
    _BLOCCA_DIREZIONI,
    _PER_ID,
    _PER_ID_BLOCCO,
    Bersaglio,
    NonAutenticato,
    NonConsentito,
    NonTrovato,
    ServizioAccount,
    Stato,
    TransizioneNonValida,
    VersioneDiversa,
    evento_audit,
    registra_negazioni,
)
from hcm_backend.identita import AMMINISTRATIVO, DIREZIONE, Attore
from hcm_backend.realtime import Sessione
from hcm_backend.sessioni import ServizioSessioni

A_ANONIMIZZA = "privacy.account.anonimizza"
A_LIMITA = "privacy.account.limita"
A_RICONCILIA = "privacy.riconciliazione"
A_ANTEPRIMA = "privacy.azione.anteprima"  # W-SEC-011
A_CONFERMA = "privacy.azione.conferma"  # W-SEC-011: codice delle negazioni della conferma
CH_CANCELLAZIONE = "gdpr.cancellazione"  # PER-063
CH_LIMITAZIONE = "gdpr.rettifica_limitazione"  # PER-062
OGG_AZIONE = "privacy.azione"  # oggetto canonico delle negazioni prima di conoscere l'azione
CH_ESPORTAZIONE = "gdpr.ricerca_export"  # PER-061
TIPO_BERSAGLIO = "account"
Azione = Literal["anonimizza", "limita"]
AZIONI: tuple[str, ...] = get_args(Azione)
# Elenco chiuso dei motivi del trattamento (VALORE PROVVISORIO, da confermare con le responsabilita privacy).
Motivo = Literal["richiesta_interessato", "obbligo_legale", "fine_rapporto", "decisione_titolare"]
MOTIVI: tuple[str, ...] = get_args(Motivo)

DURATA_ANTEPRIMA = timedelta(minutes=15)  # VALORE PROVVISORIO (piano ondata 6), da confermare

DEADLOCK, SERIALIZZAZIONE = "40P01", "40001"
_ANTEPRIMA_CREA = text(
    "INSERT INTO privacy_action_preview (tenant_id, actor_id, target_id, action, reason_code, "
    "target_version, expires_at) VALUES (:t, :a, :b, :az, :m, :v, :scade) RETURNING id"
)
_ANTEPRIMA_LEGGI = text(
    "SELECT id, target_id, action, reason_code, target_version, expires_at, consumed_at "
    "FROM privacy_action_preview WHERE tenant_id = :t AND id = :id AND actor_id = :a FOR UPDATE"
)
_ANTEPRIMA_CONSUMA = text(
    "UPDATE privacy_action_preview SET consumed_at = transaction_timestamp() "
    "WHERE tenant_id = :t AND id = :id AND consumed_at IS NULL"
)
_CONTA_SESSIONI = text(
    "SELECT count(*) FROM session WHERE tenant_id = :t AND account_id = :id AND revoked_at IS NULL"
)
_CONTA_DISPOSITIVI = text(
    "SELECT count(*) FROM device WHERE tenant_id = :t AND account_id = :id AND revoked_at IS NULL"
)
_LOCK_DIREZIONE = text("SELECT pg_advisory_xact_lock(hashtextextended(:chiave, 0))")
_ACCOUNT_ANONIMIZZA = text(
    "UPDATE account SET username_normalized = 'anon-' || replace(gen_random_uuid()::text, '-', ''), "
    "display_name = 'Account anonimizzato', "
    "status = 'disattivato', "
    "privacy_state = 'anonimizzato', privacy_changed_at = :now, version = version + 1, "
    "auth_revision = auth_revision + 1, updated_at = :now, updated_by = :by "
    "WHERE tenant_id = :t AND id = :id RETURNING version"
)
_ACCOUNT_LIMITA = text(
    "UPDATE account SET status = CASE WHEN status = 'disattivato' THEN 'disattivato' ELSE 'sospeso' END, "
    "privacy_state = 'limitato', privacy_changed_at = :now, version = version + 1, "
    "auth_revision = auth_revision + 1, updated_at = :now, updated_by = :by "
    "WHERE tenant_id = :t AND id = :id RETURNING version"
)
_SESSIONI_CHIUDI = text(
    "UPDATE session SET revoked_at = :now, revoked_reason = 'admin', revoked_by = :by "
    "WHERE tenant_id = :t AND account_id = :id AND revoked_at IS NULL RETURNING id"
)
# solo dopo lo stato `anonimizzato` dell'account: lo verifica il trigger delle sessioni (ordine)
_SESSIONI_ETICHETTE = text(
    "UPDATE session SET device_label = NULL "
    "WHERE tenant_id = :t AND account_id = :id AND device_label IS NOT NULL"
)
_DISPOSITIVI = text(
    "UPDATE device SET revoked_at = :now, revoked_reason = 'account' "
    "WHERE tenant_id = :t AND account_id = :id AND revoked_at IS NULL"
)
_TITOLI = text(
    "UPDATE offline_grant SET revoked_at = :now, revoked_reason = 'account' "
    "WHERE tenant_id = :t AND account_id = :id AND revoked_at IS NULL"
)
_MARCATORE = text(
    "INSERT INTO deletion_reconciliation_marker (tenant_id, subject_type, subject_ref, action, recorded_at) "
    "VALUES (:t, 'account', :id, :az, :now) ON CONFLICT DO NOTHING"
)
_VECCHI_VALORI = text(
    "SELECT a.username_normalized, a.verified_email, t.code FROM account a "
    "JOIN tenant t ON t.id = a.tenant_id WHERE a.tenant_id = :t AND a.id = :id"
)
# La chiave di un contatore e un HMAC di username o email: dopo l'anonimizzazione non deve piu legarli.
_THROTTLE = text(
    "UPDATE auth_throttle SET key_digest = decode(replace(gen_random_uuid()::text "
    "|| gen_random_uuid()::text, '-', ''), 'hex') "
    "WHERE tenant_id = :t AND kind IN ('account', 'recovery_key') AND key_digest = ANY(CAST(:ks AS bytea[]))"
)
_STATO_PRIVACY = text(
    "SELECT privacy_state, version FROM account WHERE tenant_id = :t AND id = :id FOR NO KEY UPDATE"
)
_MARCATORI = text(
    "SELECT subject_ref, action, recorded_at FROM deletion_reconciliation_marker "
    "WHERE tenant_id = :t AND subject_type = 'account' ORDER BY recorded_at, id"
)
_AUDIT_SISTEMA = text(
    "INSERT INTO security_audit_event (tenant_id, actor_kind, actor_ref, attore_verificato, action_code, "
    "outcome, reason_code, object_code, target_type, target_ref, subject_account_ref, scope_site_id, "
    "correlation_id, client_kind) "
    "VALUES (:t, 'sistema', NULL, true, :azione, 'consentito', NULL, :oggetto, "
    "NULL, NULL, NULL, NULL, :cid, NULL)"
)


class RichiestaPrivacyAccount(BaseModel):
    """Corpo di `POST .../anonymize` e `.../restrict`: solo il motivo, da elenco chiuso."""

    model_config = ConfigDict(extra="forbid")

    reason_code: Motivo


class RichiestaAnteprima(BaseModel):
    """Corpo di `POST .../privacy/actions/preview`: bersaglio, azione e motivo (elenco chiuso)."""

    model_config = ConfigDict(extra="forbid")

    account_id: uuid.UUID
    action: Azione
    reason_code: Motivo


class EffettiAnteprima(BaseModel):
    """Che cosa toccherebbe l'azione: solo UUID e conteggi, mai un dato personale."""

    site_ids: list[uuid.UUID]
    active_sessions: int
    active_devices: int
    irreversible: bool


class AnteprimaAzione(BaseModel):
    """Anteprima monouso, senza effetti sull'account: valida fino a `expires_at`, solo per chi la chiese."""

    preview_id: uuid.UUID
    account_id: uuid.UUID
    action: Azione
    reason_code: Motivo
    target_version: int
    expires_at: datetime
    effects: EffettiAnteprima


class EsitoPrivacyAccount(BaseModel):
    """Esito: id opaco e stato, mai un dato personale (nemmeno quello nuovo)."""

    account_id: uuid.UUID
    privacy_state: Literal["limitato", "anonimizzato"]
    status: Stato
    version: int
    applied: bool


@dataclass(frozen=True)
class Esecuzione:
    esito: EsitoPrivacyAccount
    tenant_id: uuid.UUID
    sessioni_chiuse: int


class ServizioCancellazioneAccount:
    def __init__(
        self,
        servizio: ServizioAccount,
        sessioni: ServizioSessioni | None = None,
        auth: autenticazione.ServizioAutenticazione | None = None,
    ) -> None:
        self.servizio = servizio
        self.sessioni = sessioni
        self.auth = auth  # le chiavi HMAC dei contatori; senza, i contatori restano fino alla scadenza
        self.engine = servizio.engine
        self.registro = servizio.registro
        self.orologio = servizio.orologio

    async def anonimizza(
        self, sessione: Sessione, account_id: uuid.UUID, dati: RichiestaPrivacyAccount, versione: int
    ) -> EsitoPrivacyAccount:
        return await self._applica(sessione, account_id, "anonimizza", dati, versione)

    async def limita(
        self, sessione: Sessione, account_id: uuid.UUID, dati: RichiestaPrivacyAccount, versione: int
    ) -> EsitoPrivacyAccount:
        return await self._applica(sessione, account_id, "limita", dati, versione)

    async def _applica(
        self,
        sessione: Sessione,
        account_id: uuid.UUID,
        azione: Azione,
        dati: RichiestaPrivacyAccount,
        versione: int,
    ) -> EsitoPrivacyAccount:
        try:
            esecuzione = await self._transazione(sessione, account_id, azione, dati, versione)
        except DBAPIError as exc:  # gara persa nel database: si ripete, mai un 500
            if getattr(exc.orig, "sqlstate", None) in (DEADLOCK, SERIALIZZAZIONE):
                raise TransizioneNonValida("conflitto_concorrenza", account_id) from None
            raise
        if esecuzione.sessioni_chiuse and self.sessioni is not None:  # dopo il commit, una sola volta
            await self.sessioni._notifica(esecuzione.tenant_id, None, account_id, None)
        return esecuzione.esito

    async def _transazione(
        self,
        sessione: Sessione,
        account_id: uuid.UUID,
        azione: Azione,
        dati: RichiestaPrivacyAccount,
        versione: int,
    ) -> Esecuzione:
        codice = A_ANONIMIZZA if azione == "anonimizza" else A_LIMITA
        chiave = _chiave(azione)
        adesso = self.orologio()
        async with (
            registra_negazioni(self.registro, sessione, codice, tipo_target=TIPO_BERSAGLIO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await identita.carica_attore(conn, sessione, adesso)
            if attore is None:
                raise NonAutenticato("sessione_non_valida")
            attore, b, visibili, direzioni = await self.autorizza(
                conn, sessione, attore, account_id, chiave, adesso, delegato=False, scrittura=True
            )
            return await self._nucleo(
                conn, attore, b, visibili, direzioni, azione, dati.reason_code, versione, codice, adesso
            )

    # --- Autorizzazione condivisa (rotte della Direzione, anteprima e conferma, esportazione) ---------

    @staticmethod
    def _ruolo_ammesso(attore: Attore, oggetto: str, delegato: bool) -> None:
        """Primo atto, prima di leggere il bersaglio: la Direzione; con `delegato` anche l'Amministrativo con
        almeno una delega GDPR attiva (la sede si controlla dopo). Gli altri: 403 (DEC-51, W-SEC-011)."""
        if attore.ruolo == DIREZIONE:
            return
        if delegato and attore.ruolo == AMMINISTRATIVO:
            if not any(d.tipo == "gdpr" for d in attore.deleghe):
                raise NonConsentito("permesso_negato", oggetto=oggetto)
            return
        raise NonConsentito("ruolo_non_consentito", oggetto=oggetto)

    async def autorizza(
        self,
        conn: Any,
        sessione: Sessione,
        attore: Attore,
        account_id: uuid.UUID,
        chiave: str,
        adesso: datetime,
        *,
        delegato: bool,
        scrittura: bool,
    ) -> tuple[Attore, Bersaglio, frozenset[uuid.UUID], list[uuid.UUID]]:
        """Ruolo, delega, auto-gestione, bersaglio, sedi e chiave del catalogo: tutti i controlli che valgono
        alla richiesta E alla conferma (la delega si rilegge dal database ogni volta, nessuna cache).

        Con `scrittura` si serializzano le Direzioni dell'azienda (almeno una resta). Ritorna l'attore
        (riletto sotto lock), il bersaglio, le sedi visibili e le Direzioni attive bloccate."""
        self._ruolo_ammesso(attore, chiave, delegato)
        if account_id == attore.account_id:  # anche per l'Amministrativo delegato (DEC-51)
            raise NonConsentito("auto_gestione", account_id, oggetto=chiave)
        direzioni: list[uuid.UUID] = []
        if scrittura and attore.ruolo == DIREZIONE:
            # Almeno una Direzione attiva resta: lock per azienda (come `integrity`) e sulle righe delle
            # Direzioni attive (come la sospensione), PRIMA del controllo; poi si rilegge l'attore.
            await conn.execute(_LOCK_DIREZIONE, {"chiave": f"account_direzione:{attore.tenant_id}"})
            direzioni = [r[0] for r in await conn.execute(_BLOCCA_DIREZIONI, {"t": attore.tenant_id})]
            riletto = await identita.carica_attore(conn, sessione, adesso)
            if riletto is None:  # l'altra Direzione, passata prima, lo ha disattivato o limitato
                raise NonAutenticato("sessione_non_valida")
            attore = riletto
            self._ruolo_ammesso(attore, chiave, delegato)
        if attore.ruolo == DIREZIONE:
            b = await self.servizio._bersaglio(conn, attore, account_id, blocca=scrittura)
        else:
            b = await self._bersaglio_delegato(conn, attore, account_id, blocca=scrittura)
        visibili = b.site_ids & attore.site_ids
        if b.ruolo == DIREZIONE and attore.ruolo != DIREZIONE:  # DEC-51
            raise NonConsentito("direzione_non_delegabile", b.id, visibili, chiave)
        if not b.site_ids <= attore.site_ids:
            raise NonConsentito("ambito_insufficiente", b.id, visibili, chiave)
        if not all(permessi.consentito(attore, chiave, s) for s in b.site_ids):
            raise NonConsentito("permesso_negato", b.id, visibili, chiave)
        return attore, b, visibili, direzioni

    @staticmethod
    async def _bersaglio_delegato(
        conn: Any, attore: Attore, account_id: uuid.UUID, *, blocca: bool
    ) -> Bersaglio:
        """Il bersaglio per l'Amministrativo delegato: id assente, di un'altra azienda o senza sedi in comune
        con le sue = 404 uniforme; un account della Direzione si distingue dopo (403, DEC-51)."""
        riga = (
            await conn.execute(
                _PER_ID_BLOCCO if blocca else _PER_ID, {"t": attore.tenant_id, "id": account_id}
            )
        ).one_or_none()
        if riga is None:
            raise NonTrovato
        b = Bersaglio.da_riga(tuple(riga))
        if not b.site_ids & attore.site_ids:
            raise NonTrovato("bersaglio_fuori_ambito", b.id)
        return b

    async def _nucleo(
        self,
        conn: Any,
        attore: Attore,
        b: Bersaglio,
        visibili: frozenset[uuid.UUID],
        direzioni: list[uuid.UUID],
        azione: Azione,
        motivo: str,
        versione: int,
        codice: str,
        adesso: datetime,
    ) -> Esecuzione:
        """L'effetto, UNICO per la rotta della Direzione e per la conferma dell'anteprima: stato, versione,
        blocco legale, ultima Direzione, parte sincrona, evento di stato e audit nella stessa transazione."""
        chiave = _chiave(azione)
        if b.privacy == "anonimizzato" and azione == "limita":
            raise TransizioneNonValida("gia_anonimizzato", b.id, visibili)
        if b.privacy == "anonimizzato" or (b.privacy == "limitato" and azione == "limita"):
            esito = EsitoPrivacyAccount(
                account_id=b.id,
                privacy_state=b.privacy,  # type: ignore[arg-type]
                status=b.stato,  # type: ignore[arg-type]
                version=b.versione,
                applied=False,
            )
            return Esecuzione(esito, attore.tenant_id, 0)
        if b.versione != versione:
            raise VersioneDiversa("versione_diversa", b.id, visibili)
        if b.ruolo == DIREZIONE and b.stato == "attivo" and not [d for d in direzioni if d != b.id]:
            raise TransizioneNonValida("ultimo_direzione", b.id, visibili)
        if azione == "anonimizza" and await self._blocco_attivo(conn, attore.tenant_id, b.id):
            raise TransizioneNonValida("blocco_legale_attivo", b.id, visibili)
        try:
            nuova_versione, sessioni = await self._applica_sincrono(
                conn, attore.tenant_id, b.id, azione, adesso, attore.account_id
            )
        except IntegrityError as exc:
            raise _errore_del_database(exc, b.id, visibili, chiave, attore.ruolo == AMMINISTRATIVO) from exc
        nuovo_stato: Stato = (
            "disattivato" if azione == "anonimizza" or b.stato == "disattivato" else "sospeso"
        )
        await self.servizio._evento(conn, attore, b.id, b.stato, nuovo_stato, motivo, None, adesso)
        evento = evento_audit(
            attore, codice, "consentito", b.id, visibili, motivo, oggetto=chiave, tipo=TIPO_BERSAGLIO
        )
        if evento is not None:
            await self.registro.registra(evento, conn)
        esito = EsitoPrivacyAccount(
            account_id=b.id,
            privacy_state="anonimizzato" if azione == "anonimizza" else "limitato",
            status=nuovo_stato,
            version=nuova_versione,
            applied=True,
        )
        return Esecuzione(esito, attore.tenant_id, sessioni)

    # --- Anteprima e conferma (W-SEC-011; HCM-08 API-024: nessun effetto in anteprima) ----------------

    async def anteprima(self, sessione: Sessione, dati: RichiestaAnteprima) -> AnteprimaAzione:
        """Verifica ruolo, delega, sede, DEC-51 e blocco legale SENZA alcun effetto sull'account e registra
        l'anteprima monouso (15 minuti, legata ad attore, azienda e bersaglio)."""
        chiave = _chiave(dati.action)
        adesso = self.orologio()
        async with (
            registra_negazioni(self.registro, sessione, A_ANTEPRIMA, tipo_target=TIPO_BERSAGLIO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await identita.carica_attore(conn, sessione, adesso)
            if attore is None:
                raise NonAutenticato("sessione_non_valida")
            attore, b, visibili, _ = await self.autorizza(
                conn, sessione, attore, dati.account_id, chiave, adesso, delegato=True, scrittura=False
            )
            if b.privacy == "anonimizzato":  # terminale: nessuna anteprima di una qualunque azione
                raise TransizioneNonValida("gia_anonimizzato", b.id, visibili)
            if dati.action == "anonimizza" and await self._blocco_attivo(conn, attore.tenant_id, b.id):
                raise TransizioneNonValida("blocco_legale_attivo", b.id, visibili)
            p = {"t": attore.tenant_id, "id": b.id}
            sessioni = (await conn.execute(_CONTA_SESSIONI, p)).scalar_one()
            dispositivi = (await conn.execute(_CONTA_DISPOSITIVI, p)).scalar_one()
            scade = adesso + DURATA_ANTEPRIMA
            anteprima_id = (
                await conn.execute(
                    _ANTEPRIMA_CREA,
                    {
                        "t": attore.tenant_id,
                        "a": attore.account_id,
                        "b": b.id,
                        "az": dati.action,
                        "m": dati.reason_code,
                        "v": b.versione,
                        "scade": scade,
                    },
                )
            ).scalar_one()
            evento = evento_audit(
                attore,
                A_ANTEPRIMA,
                "consentito",
                b.id,
                visibili,
                dati.reason_code,
                oggetto=chiave,
                tipo=TIPO_BERSAGLIO,
            )
            if evento is not None:
                await self.registro.registra(evento, conn)
            return AnteprimaAzione(
                preview_id=anteprima_id,
                account_id=b.id,
                action=dati.action,
                reason_code=dati.reason_code,
                target_version=b.versione,
                expires_at=scade,
                effects=EffettiAnteprima(
                    site_ids=sorted(b.site_ids),
                    active_sessions=int(sessioni),
                    active_devices=int(dispositivi),
                    irreversible=dati.action == "anonimizza",
                ),
            )

    async def conferma(self, sessione: Sessione, anteprima_id: uuid.UUID) -> EsitoPrivacyAccount:
        """Conferma un'anteprima: RICONTROLLA ruolo, delega, sede, DEC-51, blocco legale e ultima Direzione
        con lo stato di adesso, la consuma in modo atomico e applica con la STESSA funzione di dominio della
        rotta della Direzione. Negata o fallita = nessun effetto e l'anteprima resta (se non scaduta)."""
        try:
            esecuzione = await self._conferma_tx(sessione, anteprima_id)
        except DBAPIError as exc:
            if getattr(exc.orig, "sqlstate", None) in (DEADLOCK, SERIALIZZAZIONE):
                raise TransizioneNonValida("conflitto_concorrenza", None) from None
            raise
        if esecuzione.sessioni_chiuse and self.sessioni is not None:
            await self.sessioni._notifica(esecuzione.tenant_id, None, esecuzione.esito.account_id, None)
        return esecuzione.esito

    async def _conferma_tx(self, sessione: Sessione, anteprima_id: uuid.UUID) -> Esecuzione:
        adesso = self.orologio()
        async with (
            registra_negazioni(self.registro, sessione, A_CONFERMA, tipo_target=TIPO_BERSAGLIO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await identita.carica_attore(conn, sessione, adesso)
            if attore is None:
                raise NonAutenticato("sessione_non_valida")
            self._ruolo_ammesso(attore, OGG_AZIONE, True)  # prima di leggere l'anteprima
            riga = (
                await conn.execute(
                    _ANTEPRIMA_LEGGI, {"t": attore.tenant_id, "id": anteprima_id, "a": attore.account_id}
                )
            ).one_or_none()
            if riga is None:  # assente, di un'altra persona o di un'altra azienda: stessa risposta
                raise NonTrovato("anteprima_non_trovata")
            azione: Azione = riga.action
            attore, b, visibili, direzioni = await self.autorizza(
                conn, sessione, attore, riga.target_id, _chiave(azione), adesso, delegato=True, scrittura=True
            )
            if riga.consumed_at is not None:
                raise TransizioneNonValida("anteprima_consumata", b.id, visibili)
            if riga.expires_at <= adesso:
                raise TransizioneNonValida("anteprima_scaduta", b.id, visibili)
            await conn.execute(_ANTEPRIMA_CONSUMA, {"t": attore.tenant_id, "id": anteprima_id})
            codice = A_ANONIMIZZA if azione == "anonimizza" else A_LIMITA
            return await self._nucleo(
                conn,
                attore,
                b,
                visibili,
                direzioni,
                azione,
                riga.reason_code,
                riga.target_version,
                codice,
                adesso,
            )

    @staticmethod
    async def _blocco_attivo(conn: Any, tenant_id: uuid.UUID, account_id: uuid.UUID) -> bool:
        riga = await conn.execute(
            text(
                "SELECT 1 FROM legal_hold WHERE tenant_id = :t AND aggregate_ref = :id AND lifted_at IS NULL "
                "LIMIT 1"
            ),
            {"t": tenant_id, "id": account_id},
        )
        return riga.first() is not None

    async def _applica_sincrono(
        self,
        conn: Any,
        tenant_id: uuid.UUID,
        account_id: uuid.UUID,
        azione: Azione,
        adesso: datetime,
        da: uuid.UUID,
    ) -> tuple[int, int]:
        """La parte sincrona, con i soli privilegi del runtime. Ordine: PRIMA lo stato dell'account (il
        trigger delle sessioni ammette l'azzeramento dell'etichetta solo con l'account anonimizzato)."""
        p = {"t": tenant_id, "id": account_id, "now": adesso, "by": da}
        chiavi = await self._chiavi_contatori(conn, tenant_id, account_id) if azione == "anonimizza" else []
        versione = await conn.execute(_ACCOUNT_ANONIMIZZA if azione == "anonimizza" else _ACCOUNT_LIMITA, p)
        nuova = int(versione.scalar_one())
        chiuse = len((await conn.execute(_SESSIONI_CHIUDI, p)).all())
        if azione == "anonimizza":
            await conn.execute(_SESSIONI_ETICHETTE, p)
            await conn.execute(_DISPOSITIVI, p)
            for (
                istruzione
            ) in hub_personale.CANCELLA_ACCOUNT:  # bozze, viste, disposizione, presenza (DEC-113)
                await conn.execute(istruzione, {"t": tenant_id, "id": account_id})
            if chiavi:
                await conn.execute(_THROTTLE, {"t": tenant_id, "ks": chiavi})
        await conn.execute(_TITOLI, p)
        await conn.execute(_MARCATORE, {**p, "az": azione})
        return nuova, chiuse

    async def _chiavi_contatori(self, conn: Any, tenant_id: uuid.UUID, account_id: uuid.UUID) -> list[bytes]:
        """Le chiavi dei contatori di tentativi calcolate dai valori VECCHI (prima di sostituirli)."""
        if self.auth is None:
            return []
        riga = (await conn.execute(_VECCHI_VALORI, {"t": tenant_id, "id": account_id})).one_or_none()
        return _chiavi_da_valori(self.auth, riga)


def _chiavi_da_valori(auth: autenticazione.ServizioAutenticazione, riga: Any) -> list[bytes]:
    if riga is None:
        return []
    chiavi = [auth.chiave("account", autenticazione.chiave_username(riga[0]))]
    codice = autenticazione.normalizza_codice(riga[2] or "")
    if riga[1] and codice:
        chiavi.append(auth.chiave("recovery_key", f"{codice}/{recupero._chiave_email(riga[1])}"))
    return chiavi


def _chiave(azione: str) -> str:
    return CH_CANCELLAZIONE if azione == "anonimizza" else CH_LIMITAZIONE


def _errore_del_database(
    exc: IntegrityError,
    account_id: uuid.UUID,
    sedi: frozenset[uuid.UUID],
    chiave: str,
    delegato: bool = False,
) -> Exception:
    """Mappa il rifiuto del database (23514, HINT con codice fisso): mai 500, mai il testo dell'errore."""
    if getattr(exc.orig, "sqlstate", None) != "23514":
        return exc
    suggerimento = getattr(getattr(exc.orig, "diag", None), "message_hint", None)
    if suggerimento == "attore_non_direzione":
        if delegato:  # delega revocata (o sede tolta) fra il controllo e la scrittura: nessun effetto
            return NonConsentito("permesso_negato", account_id, sedi, chiave)
        return NonAutenticato("sessione_non_valida")  # l'attore non e piu una Direzione attiva
    if suggerimento == "auto_gestione":
        return NonConsentito("auto_gestione", account_id, sedi, chiave)
    if suggerimento == "blocco_legale_attivo":
        return TransizioneNonValida("blocco_legale_attivo", account_id, sedi)
    return TransizioneNonValida("stato_cambiato", account_id, sedi)


# --- Riconciliazione dopo un ripristino (SV-29, INF-027) -------------------------------------------


@dataclass(frozen=True)
class Marcatore:
    """Quanto basta a riapplicare l'operazione: id opaco, azione, istante. Nessun dato personale."""

    account_id: uuid.UUID
    azione: str
    registrato: datetime


@dataclass
class EsitoRiconciliazione:
    riapplicati: list[uuid.UUID] = field(default_factory=list)
    gia_a_posto: int = 0
    assenti: int = 0


def marcatori(engine: Engine, tenant_id: uuid.UUID) -> list[Marcatore]:
    """I marcatori dell'azienda: da conservare anche fuori dal backup (un marcatore scritto dopo il punto di
    ripristino non sta nel backup)."""
    with contesto.transazione(engine, tenant_id) as conn:
        return _leggi_marcatori(conn, tenant_id)


def riconcilia(
    engine: Engine,
    tenant_id: uuid.UUID,
    da_applicare: list[Marcatore] | None = None,
    adesso: datetime | None = None,
    auth: autenticazione.ServizioAutenticazione | None = None,
) -> EsitoRiconciliazione:
    """Riapplica ogni marcatore a un database ripristinato, in UNA transazione per azienda (tutto o niente).

    `engine` e la connessione del proprietario della procedura di ripristino: nessun ruolo applicativo ha
    `account_privacy_core`. `da_applicare` sono i marcatori conservati fuori dal backup; senza, si leggono
    dal database. Un'operazione `anonimizza` precede una `limita` dello stesso account. Idempotente: il
    secondo passaggio non riapplica nulla. Audit `privacy.riconciliazione` di sistema: solo conteggi.
    Con `auth` (servizio con la chiave dei limiti) ruota anche `auth_throttle.key_digest` come la richiesta;
    senza, le chiavi dei contatori della copia ripristinata restano (residuo dichiarato: serve il segreto).
    """
    istante = adesso or datetime.now(UTC)
    if istante.tzinfo is None:
        raise ValueError("istante senza fuso orario")
    esito = EsitoRiconciliazione()
    with contesto.transazione(engine, tenant_id) as conn:
        elenco = da_applicare if da_applicare is not None else _leggi_marcatori(conn, tenant_id)
        for m in sorted(elenco, key=lambda x: (x.azione != "anonimizza", x.registrato, x.account_id)):
            if m.azione not in AZIONI:
                raise ValueError("azione di marcatore sconosciuta")
            riga = conn.execute(_STATO_PRIVACY, {"t": tenant_id, "id": m.account_id}).one_or_none()
            if riga is None:
                esito.assenti += 1
                continue
            if riga.privacy_state == "anonimizzato" or (
                m.azione == "limita" and riga.privacy_state == "limitato"
            ):
                # gia a posto; il marcatore c'e comunque (anche dopo un ripristino che ha riportato indietro
                # la tabella)
                conn.execute(
                    _MARCATORE,
                    {
                        "t": tenant_id,
                        "id": m.account_id,
                        "az": _azione_marcatore(riga.privacy_state, m.azione),
                        "now": istante,
                    },
                )
                esito.gia_a_posto += 1
                continue
            _applica_sincrono_proprietario(conn, tenant_id, m.account_id, m.azione, istante, auth)
            esito.riapplicati.append(m.account_id)
        if esito.riapplicati:
            conn.execute(
                _AUDIT_SISTEMA,
                {
                    "t": tenant_id,
                    "azione": A_RICONCILIA,
                    "oggetto": f"account:r{len(esito.riapplicati)}:p{esito.gia_a_posto}:x{esito.assenti}",
                    "cid": osservabilita.nuovo_id(),
                },
            )
    osservabilita.log().info(
        "privacy.riconciliazione", riapplicati=len(esito.riapplicati), gia_a_posto=esito.gia_a_posto
    )
    return esito


def _azione_marcatore(stato: str, azione: str) -> str:
    return "anonimizza" if stato == "anonimizzato" else azione


def _applica_sincrono_proprietario(
    conn: Any,
    tenant_id: uuid.UUID,
    account_id: uuid.UUID,
    azione: str,
    adesso: datetime,
    auth: autenticazione.ServizioAutenticazione | None = None,
) -> None:
    """Stessa parte sincrona della richiesta, con la connessione del proprietario (nessun attore). Le
    credenziali le toglie poi il job di `hcm_retention`; fino ad allora l'account e disattivato."""
    p = {"t": tenant_id, "id": account_id, "now": adesso, "by": None}
    chiavi: list[bytes] = []
    if (
        azione == "anonimizza" and auth is not None
    ):  # dai valori della copia ripristinata, prima di sostituirli
        chiavi = _chiavi_da_valori(auth, conn.execute(_VECCHI_VALORI, p).one_or_none())
    conn.execute(_ACCOUNT_ANONIMIZZA if azione == "anonimizza" else _ACCOUNT_LIMITA, p)
    conn.execute(_SESSIONI_CHIUDI, p)
    if azione == "anonimizza":
        conn.execute(_SESSIONI_ETICHETTE, p)
        conn.execute(_DISPOSITIVI, p)
        for istruzione in hub_personale.CANCELLA_ACCOUNT:  # tornati con la copia: via come nella richiesta
            conn.execute(istruzione, {"t": tenant_id, "id": account_id})
        if chiavi:
            conn.execute(_THROTTLE, {"t": tenant_id, "ks": chiavi})
    conn.execute(_TITOLI, p)
    conn.execute(_MARCATORE, {**p, "az": azione})


def _leggi_marcatori(conn: Any, tenant_id: uuid.UUID) -> list[Marcatore]:
    righe = conn.execute(_MARCATORI, {"t": tenant_id})
    return [Marcatore(r.subject_ref, r.action, r.recorded_at) for r in righe]
