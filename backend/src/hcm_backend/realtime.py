"""Aggiornamenti in tempo reale (W-ARC-008, REQ-ARC-008; HCM-05 ARC-DES-015; HCM-08 API-022/023).

Flusso: scrittura di dominio + riga di outbox nello stesso commit → relay (pubblica sul broker con
conferma, poi segna la riga) → scambio fanout "hcm.eventi" (ogni replica API riceve tutto) → Hub della
replica → WebSocket dei client autorizzati per quel tenant e ambito.

- PostgreSQL resta l'autorità: il client che perde la connessione recupera con il cursore (id
  dell'outbox), via WebSocket (`subscribe` con `dopo`) o REST. Nessun ordine globale garantito.
- Deduplica: un evento già inviato su una connessione (id ≤ ultimo inviato) non si rinvia; un relay
  caduto dopo la pubblicazione e prima della marcatura produce solo duplicati innocui.
- Autorizzazione di ogni consegna: l'autenticatore verifica l'identita del ticket (`consentito`); le
  riduzioni dei permessi sono applicate alle connessioni aperte da chi le esegue, dopo il commit
  (`revoca_account`, `rivaluta_account`): subito nel suo processo, e negli altri con lo scambio `hcm.revoche`
  (DEC-217). Nessuna rilettura del database a ogni consegna. Se il broker e fermo, gli altri processi se ne
  accorgono al ricontrollo della connessione, entro 60 secondi.
- Il messaggio pubblico non contiene payload: solo id, tipo, aggregato, versione e ora.
"""

from __future__ import annotations

import asyncio
import json
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

from kombu.connection import Connection
from kombu.entity import Exchange, Queue
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.websockets import WebSocket

from hcm_backend import contesto, osservabilita
from hcm_backend.db import sync_url

SCAMBIO = Exchange("hcm.eventi", type="fanout", durable=True)
# Revoche di sessione fra repliche (W-SEC-004): solo identificativi opachi, mai payload di dominio.
SCAMBIO_REVOCHE = Exchange("hcm.revoche", type="fanout", durable=True)
FRAME_REVOCA = "session_revoked"
FRAME_WIPE = "device_wipe_requested"  # DEC-43: sessione limitata, il client rinnova e rifa l handshake
INTERVALLO_RICONTROLLO = 60.0  # secondi: il WebSocket rilegge la propria sessione dal database
LIMITE_RECUPERO = 500


@dataclass(frozen=True)
class Evento:
    id: int
    tenant_id: uuid.UUID
    ambito: str
    tipo: str
    aggregato_id: uuid.UUID
    versione: int | None
    creato_il: datetime

    def pubblico(self) -> dict[str, Any]:
        return {
            "kind": "event",
            "event_id": str(self.id),
            "event_type": self.tipo,
            "aggregate_id": str(self.aggregato_id),
            "aggregate_version": self.versione,
            "occurred_at": self.creato_il.isoformat(),
        }

    def messaggio(self) -> dict[str, Any]:
        return {**self.pubblico(), "tenant_id": str(self.tenant_id), "ambito": self.ambito}

    @classmethod
    def da_messaggio(cls, m: dict[str, Any]) -> Evento:
        return cls(
            id=int(m["event_id"]),
            tenant_id=uuid.UUID(m["tenant_id"]),
            ambito=str(m["ambito"]),
            tipo=str(m["event_type"]),
            aggregato_id=uuid.UUID(m["aggregate_id"]),
            versione=m.get("aggregate_version"),
            creato_il=datetime.fromisoformat(m["occurred_at"]),
        )

    @classmethod
    def da_riga(cls, r: Any) -> Evento:
        payload = r.payload if isinstance(r.payload, dict) else json.loads(r.payload)
        return cls(r.id, r.tenant_id, r.ambito, r.tipo, r.aggregato_id, payload.get("versione"), r.creato_il)


_COLONNE = "id, tenant_id, ambito, tipo, aggregato_id, payload, creato_il"


async def eventi_dopo(
    engine: AsyncEngine, tenant_id: uuid.UUID, ambito: str, dopo: int, limite: int = LIMITE_RECUPERO
) -> list[Evento]:
    """Eventi committati del tenant e dell'ambito con id maggiore del cursore (recupero)."""
    async with contesto.transazione_async(engine, tenant_id) as conn:
        rows = await conn.execute(
            text(f"SELECT {_COLONNE} FROM tec_outbox WHERE ambito = :a AND id > :d ORDER BY id LIMIT :l"),  # noqa: S608
            {"a": ambito, "d": dopo, "l": limite},
        )
        return [Evento.da_riga(r) for r in rows]


# --- Relay: outbox → broker ---------------------------------------------------------------------

_ENGINES: dict[str, Engine] = {}
_ATTIVA = text("SELECT status = 'attivo' FROM tenant WHERE id = :t")


def _engine(dsn: str) -> Engine:
    if dsn not in _ENGINES:
        _ENGINES[dsn] = create_engine(sync_url(dsn), pool_pre_ping=True, hide_parameters=True)
    return _ENGINES[dsn]


def relay(dsn: str, tenant_id: uuid.UUID, broker_url: str, limite: int = 100) -> int:
    """Pubblica gli eventi non ancora pubblicati del tenant e li segna. Restituisce quanti.

    Pubblicazione con conferma del broker dentro la transazione: se il broker rifiuta, nulla è segnato;
    se il processo cade dopo la pubblicazione, l'evento si ripubblica e i consumatori lo deduplicano.
    """
    with contesto.transazione(_engine(dsn), tenant_id) as conn:
        if conn.execute(_ATTIVA, {"t": tenant_id}).scalar() is not True:
            return (
                0  # azienda disattivata (W-CFG-009): gli eventi restano nell'outbox fino alla riattivazione
            )
        rows = conn.execute(
            text(
                f"SELECT {_COLONNE} FROM tec_outbox WHERE pubblicato_il IS NULL "  # noqa: S608
                "ORDER BY id LIMIT :l FOR UPDATE SKIP LOCKED"
            ),
            {"l": limite},
        ).all()
        if not rows:
            return 0
        eventi = [Evento.da_riga(r) for r in rows]
        with Connection(broker_url, transport_options={"confirm_publish": True}) as broker:
            producer = broker.Producer(serializer="json")
            for e in eventi:
                producer.publish(e.messaggio(), exchange=SCAMBIO, declare=[SCAMBIO], retry=True)
        conn.execute(
            text("UPDATE tec_outbox SET pubblicato_il = now() WHERE id = ANY(:ids)"),
            {"ids": [e.id for e in eventi]},
        )
    osservabilita.log().info("realtime.relay", pubblicati=len(eventi))
    return len(eventi)


def relay_tutti(
    dsn_manutenzione: str, broker_url: str, limite: int = 100
) -> contesto.RisultatoManutenzione[int]:
    """Relay su tutti i tenant con il ruolo di manutenzione (residuo M02, W-ARC-005).

    Stesso percorso di `relay` per ciascun tenant: contesto impostato dall'helper unico, nessuna policy
    speciale. Il guasto di un tenant (o del broker) non segna eventi come pubblicati né ferma gli altri.
    """
    return contesto.per_ogni_tenant(
        _engine(dsn_manutenzione), lambda t: relay(dsn_manutenzione, t, broker_url, limite)
    )


def pubblica_revoca(broker_url: str, messaggio: dict[str, str]) -> None:
    """Pubblica una revoca di sessione sullo scambio fanout, con conferma del broker. Solo id opachi:
    `t` (azienda), `s` (sessione) oppure `a` (account) con `x` (sessione da lasciare); `k` dice che cosa fare
    se non e una chiusura: `wipe`, `azienda`, `permessi` (rileggi gli ambiti di `a`), `sedi` (di tutti)."""
    # Tentativi e attese brevi: un broker irraggiungibile non deve bloccare la risposta di una revoca.
    with Connection(broker_url, connect_timeout=2, transport_options={"confirm_publish": True}) as broker:
        broker.Producer(serializer="json").publish(
            messaggio,
            exchange=SCAMBIO_REVOCHE,
            declare=[SCAMBIO_REVOCHE],
            retry=True,
            retry_policy={"max_retries": 1, "interval_start": 0, "interval_step": 0.2, "interval_max": 0.2},
        )


# --- Ricevitore: broker → Hub di questa replica ---------------------------------------------------


class Ricevitore(threading.Thread):
    """Consuma lo scambio fanout con una coda esclusiva per replica: ogni replica riceve ogni evento."""

    def __init__(
        self,
        broker_url: str,
        callback: Callable[[dict[str, Any]], None],
        scambio: Exchange = SCAMBIO,
    ) -> None:
        super().__init__(daemon=True, name=f"hcm-ricevitore-{scambio.name}")
        self.broker_url, self.callback = broker_url, callback
        self.coda = Queue(f"{scambio.name}.{uuid.uuid4().hex}", scambio, exclusive=True, auto_delete=True)
        self.pronto = threading.Event()
        self._stop = threading.Event()

    def _ricevuto(self, body: Any, message: Any) -> None:
        try:
            self.callback(body)
        finally:
            message.ack()

    def run(self) -> None:
        while not self._stop.is_set():
            try:
                with (
                    Connection(self.broker_url) as conn,
                    conn.Consumer([self.coda], callbacks=[self._ricevuto]),
                ):
                    self.pronto.set()
                    while not self._stop.is_set():
                        try:
                            conn.drain_events(timeout=0.5)
                        except TimeoutError:
                            continue
            except Exception as exc:  # broker giù: si riprova; gli eventi persi si recuperano col cursore
                osservabilita.log().warning("realtime.ricevitore_errore", errore=exc.__class__.__name__)
                self._stop.wait(1)

    def ferma(self) -> None:
        self._stop.set()


# --- Autorizzazione e Hub ------------------------------------------------------------------------


@dataclass(frozen=True)
class Sessione:
    id: str
    tenant_id: uuid.UUID
    # Account autenticato (W-SEC-002). Opzionale per le sessioni tecniche e i test precedenti; i comandi
    # sugli account lo richiedono. Ruolo e stato non stanno qui: si rileggono dal database a ogni richiesta.
    account_id: uuid.UUID | None = None
    # Revisione di autenticazione dell'account al momento dell'emissione (W-SEC-002): se nel database e
    # diversa (sospensione, riattivazione, cambio di ambiti) la sessione non vale piu.
    auth_revision: int | None = None
    # Predefinito VERO (fail closed): una sessione ricavata da un ticket del server richiede la sessione
    # persistente (W-SEC-004). Solo le sessioni tecniche e gli autenticatori di prova dei test lo dichiarano
    # esplicitamente False.
    da_ticket: bool = True


class Autorizzazione(Protocol):
    def verifica_ticket(self, ticket: str) -> Sessione | None: ...

    def consentito(self, sessione: Sessione, ambito: str) -> bool: ...


class NessunaAutorizzazione:
    """Predefinita finché non esistono account e ambiti reali (M03): rifiuta tutto."""

    def verifica_ticket(self, ticket: str) -> Sessione | None:
        return None

    def consentito(self, sessione: Sessione, ambito: str) -> bool:
        return False


@dataclass(eq=False)
class Connessione:
    websocket: WebSocket
    sessione: Sessione
    ambiti: dict[str, int] = field(default_factory=dict)  # ambito → ultimo id inviato
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    compito: asyncio.Task[Any] | None = None  # chi serve la connessione: annullarlo la chiude
    staccata: bool = False


ATTESA_CLIENTE = 5.0  # secondi: chi non riceve entro questo tempo si stacca, e si ricollega col cursore


class Hub:
    def __init__(self, autorizzazione: Autorizzazione) -> None:
        self.autorizzazione = autorizzazione
        self.connessioni: set[Connessione] = set()

    def aggiungi(
        self, websocket: WebSocket, sessione: Sessione, compito: asyncio.Task[Any] | None = None
    ) -> Connessione:
        c = Connessione(websocket, sessione, compito=compito)
        self.connessioni.add(c)
        return c

    def rimuovi(self, c: Connessione) -> None:
        self.connessioni.discard(c)

    def _stacca(self, c: Connessione, motivo: str) -> None:
        """Il client non riceve piu: un avviso non puo arrivargli e non deve fermare quelli degli altri."""
        self.rimuovi(c)
        c.staccata = True
        osservabilita.log().warning("ws.staccata", motivo=motivo)  # mai id: dice quante e perche
        if c.compito is not None:
            c.compito.cancel()

    async def invia(self, c: Connessione, evento: Evento) -> None:
        """Chiamare con c.lock acquisito. Rivaluta l'autorizzazione e scarta i duplicati."""
        if evento.ambito not in c.ambiti:
            return
        if not self.autorizzazione.consentito(c.sessione, evento.ambito):
            del c.ambiti[evento.ambito]
            await c.websocket.send_json({"kind": "scope_changed", "ambito": evento.ambito})
            return
        if evento.id <= c.ambiti[evento.ambito]:
            return
        await c.websocket.send_json(evento.pubblico())
        c.ambiti[evento.ambito] = evento.id

    async def consegna(self, evento: Evento) -> None:
        async def una(c: Connessione) -> None:
            try:
                async with asyncio.timeout(ATTESA_CLIENTE), c.lock:
                    if c in self.connessioni:  # staccata o chiusa mentre si aspettava
                        await self.invia(c, evento)
            except TimeoutError:
                self._stacca(c, "consegna")
            except Exception:  # client già disconnesso: recupererà col cursore
                self.rimuovi(c)

        # insieme: ogni evento si mette subito in fila su ogni connessione, nell'ordine in cui arriva
        await asyncio.gather(
            *(
                una(c)
                for c in list(self.connessioni)
                if c.sessione.tenant_id == evento.tenant_id and evento.ambito in c.ambiti
            )
        )

    async def _chiudi(self, c: Connessione, frame: str = FRAME_REVOCA) -> None:
        self.rimuovi(c)
        try:
            async with asyncio.timeout(ATTESA_CLIENTE):
                await c.websocket.send_json({"kind": frame})
                await c.websocket.close(code=1008)
        except TimeoutError:
            self._stacca(c, "revoca")
        except Exception:  # noqa: S110 (già chiusa)
            pass

    async def _chiudi_tutte(self, da_chiudere: list[Connessione], frame: str = FRAME_REVOCA) -> int:
        await asyncio.gather(*(self._chiudi(c, frame) for c in da_chiudere))
        return len(da_chiudere)

    async def revoca(self, sessione_id: str) -> int:
        da_chiudere = [c for c in self.connessioni if c.sessione.id == sessione_id]
        return await self._chiudi_tutte(da_chiudere)

    async def revoca_sessione(self, tenant_id: uuid.UUID, sessione_id: str, frame: str = FRAME_REVOCA) -> int:
        """Chiude i WebSocket di UNA sessione (revoca singola, logout). Solo di questo tenant (W-SEC-004).
        `frame`: ultimo messaggio (`session_revoked`, oppure `device_wipe_requested` per una sessione
        limitata dal wipe: il client rinnova e rifa l'handshake senza uscire)."""
        da_chiudere = [
            c for c in self.connessioni if c.sessione.id == sessione_id and c.sessione.tenant_id == tenant_id
        ]
        return await self._chiudi_tutte(da_chiudere, frame)

    async def revoca_account(
        self, tenant_id: uuid.UUID, account_id: uuid.UUID, tranne: str | None = None
    ) -> int:
        """Chiude i WebSocket dell'account (sospensione, disattivazione). Solo di questo tenant e account.
        `tranne`: id di una sessione da lasciare aperta (revoca delle altre sessioni).

        Vale per le connessioni di questo processo; le altre le raggiunge lo scambio `hcm.revoche`.
        """
        da_chiudere = [
            c
            for c in self.connessioni
            if c.sessione.account_id == account_id
            and c.sessione.tenant_id == tenant_id
            and (tranne is None or c.sessione.id != tranne)
        ]
        return await self._chiudi_tutte(da_chiudere)

    async def revoca_azienda(self, tenant_id: uuid.UUID) -> int:
        """Chiude TUTTI i WebSocket dell'azienda (disattivazione da parte della piattaforma, W-CFG-009).

        Vale per le connessioni di questa replica; le altre le raggiunge lo scambio di revoca (`hcm.revoche`,
        col broker) o, in sua assenza, il ricontrollo periodico della sessione (che rilegge anche lo stato e
        la revisione dell'azienda): residuo dichiarato come per le altre revoche.
        """
        da_chiudere = [c for c in self.connessioni if c.sessione.tenant_id == tenant_id]
        return await self._chiudi_tutte(da_chiudere)

    async def rivaluta_account(
        self,
        tenant_id: uuid.UUID,
        account_id: uuid.UUID,
        consentito: Callable[[str], bool] | None,
        revisione: int | None = None,
        sessione_id: str | None = None,
    ) -> int:
        """Rivaluta gli ambiti delle connessioni di un account dopo una riduzione dei permessi (W-SEC-001).

        `consentito(ambito)` esprime l'autorizzazione ATTUALE dell'account, riletta dal DB dopo il commit
        (`permessi.ambito_consentito` sull'attore corrente); `None` se l'account non e piu attivo: le
        connessioni si chiudono. Per ogni ambito non piu consentito si toglie la sottoscrizione e si invia
        `scope_changed`: da quel momento nessun altro evento di quell'ambito arriva alla connessione.
        Una connessione il cui ticket ha una `auth_revision` diversa da `revisione` (l'attuale dell'account:
        e avanzata, quindi il ticket non vale piu) si chiude, come `revoca_account`. Vale per le connessioni
        di questo processo; le altre le raggiunge lo scambio `hcm.revoche`. Restituisce quante connessioni
        sono state toccate. `sessione_id`: solo le connessioni di quella sessione.
        """
        connessioni = [
            c
            for c in list(self.connessioni)
            if c.sessione.account_id == account_id
            and c.sessione.tenant_id == tenant_id
            and (sessione_id is None or c.sessione.id == sessione_id)
        ]

        async def una(c: Connessione) -> bool:
            try:
                # col lock: dopo una sottoscrizione o una consegna in corso, e prima degli eventi successivi
                async with asyncio.timeout(ATTESA_CLIENTE), c.lock:
                    if consentito is None or (
                        revisione is not None and c.sessione.auth_revision != revisione
                    ):
                        await self._chiudi(c)
                        return True
                    persi = [a for a in list(c.ambiti) if not consentito(a)]
                    for ambito in persi:
                        del c.ambiti[ambito]
                        await c.websocket.send_json({"kind": "scope_changed", "ambito": ambito})
                    return bool(persi)
            except TimeoutError:
                self._stacca(c, "riduzione")
                return True
            except Exception:  # client gia disconnesso: recupera col cursore, la connessione non vale piu
                self.rimuovi(c)
                return False

        return sum(await asyncio.gather(*(una(c) for c in connessioni)))
