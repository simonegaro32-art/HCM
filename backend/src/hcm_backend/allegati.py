"""Allegati: quarantena, antivirus, link firmati a scadenza, rimozione coordinata (W-ARC-010, REQ-ARC-010).

HCM-05 tabella file; HCM-10 INF-012; ARCH-VAL-015.
- Ogni file entra nel bucket di quarantena; esce verso il bucket degli allegati solo se l'antivirus
  dice "pulito". Antivirus non raggiungibile = resta in quarantena (fallimento chiuso).
- Formati ammessi controllati sui primi byte, non sul nome; dimensione massima (valore provvisorio).
- Download solo tramite l'API con link firmato (HMAC, legato a tenant, allegato e scadenza): link
  scaduto, alterato o di un altro tenant rifiutato; un allegato rimosso non è più scaricabile anche
  con un link ancora valido (il controllo è sul database a ogni download).
- Rimozione coordinata: stato, indice di ricerca ed evento in outbox in una transazione; poi
  cancellazione dallo storage, ritentata da `riconcilia_rimozioni` se lo storage non risponde.
- Chiavi degli oggetti generate dal server (tenant/id), mai dal nome del file.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Protocol

from sqlalchemy import Connection, Engine, create_engine, text

from hcm_backend import contesto, osservabilita
from hcm_backend.antivirus import AntivirusNonDisponibile, Esito
from hcm_backend.db import sync_url

QUARANTENA, ALLEGATI = "hcm-quarantena", "hcm-allegati"
DIMENSIONE_MASSIMA = 20 * 1024 * 1024  # provvisoria (TBD-25)
FIRME_FORMATO: dict[str, bytes | None] = {
    "application/pdf": b"%PDF-",
    "image/png": b"\x89PNG\r\n\x1a\n",
    "image/jpeg": b"\xff\xd8\xff",
    "text/plain": None,  # testo UTF-8 verificato a parte
}


class FormatoNonAmmesso(Exception):
    pass


class TroppoGrande(Exception):
    pass


class LinkNonValido(Exception):
    """Link scaduto, alterato o di un altro tenant: stessa risposta per non dare indizi."""


class NonDisponibile(Exception):
    """Allegato inesistente, in quarantena, infetto o rimosso."""


class Archivio(Protocol):
    def metti(self, bucket: str, chiave: str, dati: bytes) -> None: ...

    def leggi(self, bucket: str, chiave: str) -> bytes: ...

    def elimina(self, bucket: str, chiave: str) -> None: ...


class Scanner(Protocol):
    def scansiona(self, dati: bytes) -> Esito: ...


class OggettoMancante(Exception):
    """L'archivio risponde, ma quell'oggetto non c'e: diverso da un archivio che non risponde."""


class ArchivioS3:
    """Storage compatibile S3 (SeaweedFS in dev/CI). Credenziali solo da variabili d'ambiente."""

    def __init__(self, url: str, access_key: str, secret_key: str) -> None:
        import boto3
        from botocore.config import Config

        self.client: Any = boto3.client(
            "s3",
            endpoint_url=url,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            region_name="us-east-1",
            config=Config(
                signature_version="s3v4", s3={"addressing_style": "path"}, retries={"max_attempts": 3}
            ),
        )

    def assicura_bucket(self) -> None:
        esistenti = {b["Name"] for b in self.client.list_buckets().get("Buckets", [])}
        for bucket in (QUARANTENA, ALLEGATI):
            if bucket not in esistenti:
                self.client.create_bucket(Bucket=bucket)

    def metti(self, bucket: str, chiave: str, dati: bytes) -> None:
        self.client.put_object(Bucket=bucket, Key=chiave, Body=dati)

    def leggi(self, bucket: str, chiave: str) -> bytes:
        from botocore.exceptions import ClientError

        try:
            corpo: bytes = self.client.get_object(Bucket=bucket, Key=chiave)["Body"].read()
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "NoSuchKey":
                raise OggettoMancante(bucket) from exc
            raise
        return corpo

    def elimina(self, bucket: str, chiave: str) -> None:
        self.client.delete_object(Bucket=bucket, Key=chiave)


def verifica_formato(tipo_mime: str, dati: bytes) -> None:
    if len(dati) == 0:
        raise FormatoNonAmmesso("file vuoto")
    if len(dati) > DIMENSIONE_MASSIMA:
        raise TroppoGrande(str(len(dati)))
    if tipo_mime not in FIRME_FORMATO:
        raise FormatoNonAmmesso(tipo_mime)
    firma = FIRME_FORMATO[tipo_mime]
    if firma is not None and not dati.startswith(firma):
        raise FormatoNonAmmesso("contenuto diverso dal tipo dichiarato")
    if firma is None:
        try:
            dati.decode("utf-8")
        except UnicodeDecodeError:
            raise FormatoNonAmmesso("testo non UTF-8") from None


@dataclass(frozen=True)
class Link:
    tenant_id: uuid.UUID
    allegato_id: uuid.UUID
    scade: int
    firma: str

    def query(self) -> dict[str, str]:
        return {"t": str(self.tenant_id), "scade": str(self.scade), "firma": self.firma}


class Allegati:
    def __init__(
        self,
        dsn: str,
        archivio: Archivio,
        scanner: Scanner,
        segreto: bytes,
        precedenti: Sequence[bytes] = (),
    ) -> None:
        """`segreto` firma i nuovi link; `precedenti` li verifica soltanto (rotazione, W-SEC-014).

        Rotazione senza interruzioni: il nuovo segreto diventa attivo e il vecchio passa tra i precedenti
        finché i link già emessi non scadono (minuti), poi si toglie. Gli allegati non sono cifrati con
        questo segreto, quindi la rotazione non tocca i dati.
        """
        if any(len(s) < 32 for s in (segreto, *precedenti)):
            raise ValueError("segreto di firma troppo corto (minimo 32 byte)")
        self.engine: Engine = create_engine(
            sync_url(dsn), pool_pre_ping=True, pool_size=2, max_overflow=3, hide_parameters=True
        )
        self.archivio, self.scanner, self._segreto = archivio, scanner, segreto
        self._verifica = (segreto, *precedenti)

    @contextmanager
    def _tx(self, tenant_id: uuid.UUID) -> Iterator[Connection]:
        with contesto.transazione(self.engine, tenant_id) as conn:
            yield conn

    # --- caricamento e scansione ---

    def carica(self, tenant_id: uuid.UUID, tipo_mime: str, dati: bytes) -> uuid.UUID:
        """Mette il file in quarantena. Non è scaricabile finché la scansione non lo dichiara pulito."""
        tenant_id = contesto.tenant_di(
            tenant_id
        )  # prima di toccare lo storage: nessun oggetto con tenant invalido
        verifica_formato(tipo_mime, dati)
        allegato_id = uuid.uuid4()
        self.archivio.metti(QUARANTENA, f"{tenant_id}/{allegato_id}", dati)
        with self._tx(tenant_id) as conn:
            conn.execute(
                text(
                    "INSERT INTO tec_allegato (id, tenant_id, tipo_mime, dimensione, sha256) "
                    "VALUES (:id, :t, :m, :d, :h)"
                ),
                {
                    "id": allegato_id,
                    "t": tenant_id,
                    "m": tipo_mime,
                    "d": len(dati),
                    "h": hashlib.sha256(dati).hexdigest(),
                },
            )
        osservabilita.log().info("allegato.in_quarantena", allegato_id=str(allegato_id), dimensione=len(dati))
        return allegato_id

    def stato(self, tenant_id: uuid.UUID, allegato_id: uuid.UUID) -> str:
        with self._tx(tenant_id) as conn:
            return (
                conn.execute(
                    text("SELECT stato FROM tec_allegato WHERE id = :id"), {"id": allegato_id}
                ).scalar()
                or "inesistente"
            )

    def scansiona(self, tenant_id: uuid.UUID, allegato_id: uuid.UUID) -> str:
        """Scansiona un file in quarantena e restituisce il nuovo stato."""
        chiave = f"{tenant_id}/{allegato_id}"
        with self._tx(tenant_id) as conn:
            riga = conn.execute(
                text("SELECT stato, tipo_mime, sha256 FROM tec_allegato WHERE id = :id"), {"id": allegato_id}
            ).one_or_none()
        if riga is None or riga.stato != "in_quarantena":
            return riga.stato if riga else "inesistente"
        dati = self.archivio.leggi(QUARANTENA, chiave)
        if hashlib.sha256(dati).hexdigest() != riga.sha256:
            raise NonDisponibile("contenuto in quarantena alterato")
        try:
            esito = self.scanner.scansiona(dati)
        except AntivirusNonDisponibile:
            osservabilita.log().warning("allegato.scansione_non_eseguita", allegato_id=str(allegato_id))
            return "in_quarantena"
        if not esito.pulito:
            with self._tx(tenant_id) as conn:
                conn.execute(
                    text(
                        "UPDATE tec_allegato SET stato = 'infetto', firma_virus = :f, aggiornato_il = now() "
                        "WHERE id = :id AND stato = 'in_quarantena'"
                    ),
                    {"f": esito.firma, "id": allegato_id},
                )
            osservabilita.log().warning(
                "allegato.infetto", allegato_id=str(allegato_id), firma_virus=esito.firma
            )
            return "infetto"
        self.archivio.metti(ALLEGATI, chiave, dati)
        with self._tx(tenant_id) as conn:
            uscito = conn.execute(
                text(
                    "UPDATE tec_allegato SET stato = 'pulito', aggiornato_il = now() "
                    "WHERE id = :id AND stato = 'in_quarantena' RETURNING id"
                ),
                {"id": allegato_id},
            ).one_or_none()
            if uscito is None:  # intanto un'altra scansione ha finito, o il file e stato tolto
                adesso = conn.execute(
                    text("SELECT stato FROM tec_allegato WHERE id = :id"), {"id": allegato_id}
                ).scalar_one()
            elif riga.tipo_mime == "text/plain":
                conn.execute(
                    text(
                        "INSERT INTO tec_indice_allegato (allegato_id, tenant_id, testo) VALUES (:id, :t, :x)"
                    ),
                    {"id": allegato_id, "t": tenant_id, "x": dati.decode("utf-8")},
                )
        if uscito is None:
            if adesso == "rimosso":
                self.archivio.elimina(ALLEGATI, chiave)
                self.archivio.elimina(QUARANTENA, chiave)
            return str(adesso)
        self.archivio.elimina(QUARANTENA, chiave)
        return "pulito"

    # --- link firmati e download ---

    def _firma(
        self, tenant_id: uuid.UUID, allegato_id: uuid.UUID, scade: int, segreto: bytes | None = None
    ) -> str:
        msg = f"{tenant_id}|{allegato_id}|{scade}".encode()
        return hmac.new(segreto or self._segreto, msg, hashlib.sha256).hexdigest()

    def link(
        self, tenant_id: uuid.UUID, allegato_id: uuid.UUID, durata: int = 300, ora: float | None = None
    ) -> Link:
        """Link di download a scadenza breve (durata provvisoria). Da emettere solo dopo l'autorizzazione."""
        scade = int((time.time() if ora is None else ora) + durata)
        return Link(tenant_id, allegato_id, scade, self._firma(tenant_id, allegato_id, scade))

    def scarica(
        self, tenant_id: uuid.UUID, allegato_id: uuid.UUID, scade: int, firma: str, ora: float | None = None
    ) -> tuple[str, bytes]:
        valida = False
        for segreto in self._verifica:  # tutti confrontati: il tempo non rivela quale chiave combacia
            valida |= hmac.compare_digest(self._firma(tenant_id, allegato_id, scade, segreto), firma)
        if not valida or scade < (time.time() if ora is None else ora):
            raise LinkNonValido()
        with self._tx(tenant_id) as conn:
            # Azienda disattivata (W-CFG-009, D7-ii): il link firmato, ancora valido per firma e scadenza, non
            # serve piu; stesso errore di un link non valido. Finestra TOCTOU dichiarata: un download gia
            # autorizzato prima del commit della disattivazione si completa (READ COMMITTED).
            if (
                conn.execute(
                    text("SELECT status = 'attivo' FROM tenant WHERE id = :t"), {"t": tenant_id}
                ).scalar()
                is not True
            ):
                raise LinkNonValido()
            riga = conn.execute(
                text("SELECT stato, tipo_mime FROM tec_allegato WHERE id = :id"), {"id": allegato_id}
            ).one_or_none()
        if riga is None or riga.stato != "pulito":
            raise NonDisponibile()
        return riga.tipo_mime, self.archivio.leggi(ALLEGATI, f"{tenant_id}/{allegato_id}")

    # --- ricerca e rimozione coordinata ---

    def cerca(self, tenant_id: uuid.UUID, testo: str) -> list[uuid.UUID]:
        with self._tx(tenant_id) as conn:
            righe = conn.execute(
                text(
                    "SELECT i.allegato_id FROM tec_indice_allegato i "
                    "JOIN tec_allegato a ON a.id = i.allegato_id "
                    "WHERE a.stato = 'pulito' AND i.testo ILIKE '%' || :q || '%' ORDER BY i.allegato_id"
                ),
                {"q": testo},
            )
            return [r.allegato_id for r in righe]

    def rimuovi(self, tenant_id: uuid.UUID, allegato_id: uuid.UUID) -> None:
        with self._tx(tenant_id) as conn:
            fatto = conn.execute(
                text(
                    "UPDATE tec_allegato SET stato = 'rimosso', aggiornato_il = now() "
                    "WHERE id = :id AND stato <> 'rimosso' RETURNING id"
                ),
                {"id": allegato_id},
            ).one_or_none()
            if fatto is None:
                raise NonDisponibile()
            conn.execute(text("DELETE FROM tec_indice_allegato WHERE allegato_id = :id"), {"id": allegato_id})
            conn.execute(
                text(
                    "INSERT INTO tec_outbox (tenant_id, tipo, aggregato_id, payload) "
                    "VALUES (:t, 'allegato.rimosso', :a, CAST(:p AS jsonb))"
                ),
                {"t": tenant_id, "a": allegato_id, "p": json.dumps({})},
            )
        self._elimina_oggetti(tenant_id, allegato_id)

    def _elimina_oggetti(self, tenant_id: uuid.UUID, allegato_id: uuid.UUID) -> bool:
        chiave = f"{tenant_id}/{allegato_id}"
        try:
            self.archivio.elimina(ALLEGATI, chiave)
            self.archivio.elimina(QUARANTENA, chiave)
        except Exception as exc:  # storage non raggiungibile: ci pensa riconcilia_rimozioni
            osservabilita.log().warning("allegato.eliminazione_rinviata", errore=exc.__class__.__name__)
            return False
        with self._tx(tenant_id) as conn:
            conn.execute(
                text("UPDATE tec_allegato SET oggetto_eliminato = true WHERE id = :id"), {"id": allegato_id}
            )
        return True

    def riconcilia_rimozioni(self, tenant_id: uuid.UUID) -> int:
        with self._tx(tenant_id) as conn:
            ids = [
                r.id
                for r in conn.execute(
                    text("SELECT id FROM tec_allegato WHERE stato = 'rimosso' AND NOT oggetto_eliminato")
                )
            ]
        return sum(self._elimina_oggetti(tenant_id, i) for i in ids)
