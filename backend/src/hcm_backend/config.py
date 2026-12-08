"""Configurazione da variabili d'ambiente. Nessun segreto nel codice o nel repository (AGENTS.md)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import TYPE_CHECKING
from urllib.parse import parse_qs, urlsplit

if TYPE_CHECKING:
    from hcm_backend.allegati import Allegati


AMBIENTI_PROTETTI = frozenset({"staging", "produzione"})
ADATTATORE_EMAIL_FINTO = "finto"


class ConfigurazioneNonSicura(RuntimeError):
    """Configurazione che non rispetta i minimi di sicurezza: il processo non parte (fail-closed)."""


@dataclass(frozen=True)
class Settings:
    """Impostazioni del processo. `database_url` usa il ruolo applicativo, mai un superutente."""

    database_url: str | None
    environment: str
    broker_url: str | None = None
    origini_ws: tuple[str, ...] = ()  # Origin ammessi per il WebSocket dal browser (HCM-08 API-023)
    # Allegati (W-ARC-010): storage S3, antivirus e segreto per firmare i link. Tutti da variabili d'ambiente.
    s3_url: str | None = None
    s3_access_key: str | None = None
    s3_secret_key: str | None = None
    clamav: str | None = None
    firma_allegati: str | None = None
    # Segreti precedenti accettati solo in verifica durante la rotazione (W-SEC-014).
    firma_allegati_precedenti: tuple[str, ...] = ()
    # Autenticazione (W-SEC-003): segreto di firma dei ticket e segreto da cui si ricava la chiave AES-GCM del
    # TOTP; i precedenti servono solo a verificare/decifrare durante la rotazione. Solo da ambiente.
    ticket_chiave: str | None = field(default=None, repr=False)
    ticket_chiavi_precedenti: tuple[str, ...] = field(default=(), repr=False)
    totp_chiave: str | None = field(default=None, repr=False)
    totp_chiavi_precedenti: tuple[str, ...] = field(default=(), repr=False)
    # Recupero dell'accesso (W-SEC-005, DEC-38): indirizzo pubblico dell'hub (base dei link nelle email) e
    # adattatore email. DEC-27: l'unico valore ammesso e `finto` (nessun servizio esterno). Senza entrambi le
    # rotte di recupero e di verifica dell'email rispondono 503.
    url_pubblico: str | None = None
    email_adattatore: str | None = None
    # Gestore piattaforma (W-CFG-001, DEC-55): DSN del ruolo `hcm_platform`, distinto da quello applicativo.
    # Senza, le rotte `/api/v1/platform/*` rispondono 503 (fail closed). Solo da ambiente.
    database_url_piattaforma: str | None = field(default=None, repr=False)

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            database_url=os.environ.get("HCM_DATABASE_URL") or None,
            environment=os.environ.get("HCM_ENVIRONMENT", "dev"),
            broker_url=os.environ.get("HCM_BROKER_URL") or None,
            origini_ws=tuple(o for o in os.environ.get("HCM_WS_ORIGINI", "").split(",") if o),
            s3_url=os.environ.get("HCM_S3_URL") or None,
            s3_access_key=os.environ.get("HCM_S3_ACCESS_KEY") or None,
            s3_secret_key=os.environ.get("HCM_S3_SECRET_KEY") or None,
            clamav=os.environ.get("HCM_CLAMAV") or None,
            firma_allegati=os.environ.get("HCM_FIRMA_ALLEGATI") or None,
            firma_allegati_precedenti=tuple(
                v for v in os.environ.get("HCM_FIRMA_ALLEGATI_PRECEDENTI", "").split(",") if v
            ),
            ticket_chiave=os.environ.get("HCM_TICKET_CHIAVE") or None,
            ticket_chiavi_precedenti=tuple(
                v for v in os.environ.get("HCM_TICKET_CHIAVI_PRECEDENTI", "").split(",") if v
            ),
            totp_chiave=os.environ.get("HCM_TOTP_CHIAVE") or None,
            totp_chiavi_precedenti=tuple(
                v for v in os.environ.get("HCM_TOTP_CHIAVI_PRECEDENTI", "").split(",") if v
            ),
            url_pubblico=os.environ.get("HCM_URL_PUBBLICO") or None,
            email_adattatore=os.environ.get("HCM_EMAIL_ADATTATORE") or None,
            database_url_piattaforma=os.environ.get("HCM_DATABASE_URL_PIATTAFORMA") or None,
        )

    def verifica(self) -> None:
        """Controlli all'avvio (W-SEC-014; HCM-10 INF-007/009). Negli ambienti protetti: database con
        TLS e verifica del certificato, broker e storage cifrati, segreto dei link adeguato.
        I messaggi nominano la variabile, mai il valore."""
        problemi: list[str] = []
        segreti = [self.firma_allegati or "", *self.firma_allegati_precedenti]
        if self.firma_allegati is not None and any(len(v.encode()) < 32 for v in segreti):
            problemi.append("HCM_FIRMA_ALLEGATI(_PRECEDENTI) sotto i 32 byte")
        for nome, corrente, precedenti in (
            ("HCM_TICKET_CHIAVE", self.ticket_chiave, self.ticket_chiavi_precedenti),
            ("HCM_TOTP_CHIAVE", self.totp_chiave, self.totp_chiavi_precedenti),
        ):
            if any(len(v.encode()) < 32 for v in ((corrente,) if corrente else ()) + precedenti):
                problemi.append(f"{nome}(_PRECEDENTI) sotto i 32 byte")
            if precedenti and not corrente:
                problemi.append(f"{nome}_PRECEDENTI senza {nome}")
        if self.ticket_chiave and self.ticket_chiave == self.totp_chiave:
            problemi.append("HCM_TOTP_CHIAVE uguale a HCM_TICKET_CHIAVE")  # chiavi distinte per funzione
        if self.email_adattatore not in (None, ADATTATORE_EMAIL_FINTO):
            problemi.append("HCM_EMAIL_ADATTATORE: solo 'finto' e ammesso (DEC-27)")
        if self.url_pubblico is not None and not self._url_pubblico_valido():
            problemi.append("HCM_URL_PUBBLICO non valido (https obbligatorio fuori da dev, nessun percorso)")
        if self.environment in AMBIENTI_PROTETTI:
            if not self.ticket_chiave:
                problemi.append("HCM_TICKET_CHIAVE assente")  # senza, nessuno puo accedere: non si parte
            if not self.totp_chiave:
                problemi.append("HCM_TOTP_CHIAVE assente")
            if not self.database_url:
                problemi.append("HCM_DATABASE_URL assente")
            elif parse_qs(urlsplit(self.database_url).query).get("sslmode") != ["verify-full"]:
                problemi.append("HCM_DATABASE_URL senza sslmode=verify-full")
            if self.database_url_piattaforma:
                # DEC-60: il pannello di piattaforma e solo locale e CI finche TBD-25 non sceglie dove e come
                # esporlo; negli ambienti protetti non si avvia con il ruolo di piattaforma configurato.
                problemi.append(
                    "HCM_DATABASE_URL_PIATTAFORMA non ammesso qui (DEC-60, TBD-25: solo locale e CI)"
                )
            if self.broker_url and not self.broker_url.startswith("amqps://"):
                problemi.append("HCM_BROKER_URL senza TLS (amqps://)")
            if self.s3_url and not self.s3_url.startswith("https://"):
                problemi.append("HCM_S3_URL senza TLS (https://)")
        if problemi:
            raise ConfigurazioneNonSicura("; ".join(problemi))

    def _url_pubblico_valido(self) -> bool:
        """Base dei link nelle email: https (http solo in `dev`), un host, nessuna credenziale, percorso,
        query o frammento (il link aggiunge il proprio percorso e il token nel frammento)."""
        try:
            parti = urlsplit(self.url_pubblico or "")
            _ = parti.port  # solleva ValueError se la porta e fuori formato
        except ValueError:
            return False
        schemi = {"https"} | ({"http"} if self.environment == "dev" else set())
        return (
            parti.scheme in schemi
            and bool(parti.hostname)
            and parti.username is None
            and parti.password is None
            and parti.path in ("", "/")
            and not parti.query
            and not parti.fragment
        )

    def recupero_configurato(self) -> bool:
        """Recupero e verifica email servibili: indirizzo pubblico e adattatore email (finto) presenti."""
        return bool(self.url_pubblico) and self.email_adattatore == ADATTATORE_EMAIL_FINTO

    def servizio_allegati(self) -> Allegati | None:
        """Servizio allegati se storage, antivirus, database e segreto sono configurati."""
        db, url, ak, sk = self.database_url, self.s3_url, self.s3_access_key, self.s3_secret_key
        av, segreto = self.clamav, self.firma_allegati
        if not (db and url and ak and sk and av and segreto):
            return None
        from hcm_backend.allegati import Allegati, ArchivioS3
        from hcm_backend.antivirus import ClamAV

        precedenti = [p.encode() for p in self.firma_allegati_precedenti]
        return Allegati(db, ArchivioS3(url, ak, sk), ClamAV.da_indirizzo(av), segreto.encode(), precedenti)
