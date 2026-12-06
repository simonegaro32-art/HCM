"""Adattatore email (W-SEC-005; DEC-27: nessun servizio esterno; HCM-05 ARC-DES-021, HCM-10 INF-017).

L'email passa dall'adattatore `integrazioni.Adattatore` (timeout, tentativi con backoff, circuit breaker),
come ogni integrazione esterna. In M03 esiste un solo provider, `EmailFinta`: tiene gli ultimi messaggi in
memoria, a capienza limitata, e non apre alcuna connessione (TBD-25: il fornitore reale e del titolare).

Regole:
- il corpo e il destinatario non compaiono mai in log, eccezioni, metriche o `repr` (il corpo contiene un
  link con il token di recupero): `MessaggioEmail` li esclude dal `repr` e l'adattatore registra solo il
  nome del servizio e dell'operazione;
- un guasto dell'adattatore (timeout, errore transitorio, circuito aperto, errore permanente) non solleva
  mai verso il chiamante: `Posta.invia` risponde `fallito` e lo stato di consegna della sfida lo registra
  (API-029); il recupero manuale da parte di un responsabile resta possibile (FT-06, INF-017).
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Any, Literal

from hcm_backend import integrazioni

SERVIZIO = "email"
CAPIENZA_FINTA = 200
Consegna = Literal["inviato", "fallito"]


@dataclass(frozen=True)
class MessaggioEmail:
    """Un messaggio. Destinatario e corpo (che porta il link con il token) sono fuori dal `repr`."""

    destinatario: str = field(repr=False)
    oggetto: str
    corpo: str = field(repr=False)
    categoria: str  # recupero | verifica | avviso: codice fisso, utile alle prove


class EmailFinta:
    """Provider finto (DEC-27): conserva gli ultimi `capienza` messaggi in memoria. Mai su disco o in rete."""

    nome = "email_finta"

    def __init__(self, capienza: int = CAPIENZA_FINTA) -> None:
        self._messaggi: deque[MessaggioEmail] = deque(maxlen=capienza)

    async def esegui(self, operazione: str, dati: dict[str, Any]) -> dict[str, Any]:
        if operazione != "invia":
            raise integrazioni.ErroreProvider("operazione non supportata")
        self._messaggi.append(MessaggioEmail(**dati))
        return {"accettato": True}

    def messaggi(self) -> list[MessaggioEmail]:
        return list(self._messaggi)

    def per_destinatario(self, destinatario: str) -> list[MessaggioEmail]:
        return [m for m in self._messaggi if m.destinatario == destinatario]

    def svuota(self) -> None:
        self._messaggi.clear()


class Posta:
    """Invio di email attraverso l'adattatore. Non solleva per i guasti del provider."""

    def __init__(self, adattatore: integrazioni.Adattatore, finta: EmailFinta | None = None) -> None:
        self.adattatore = adattatore
        self.finta = finta  # solo con il provider finto: per le prove

    @classmethod
    def con_provider_finto(
        cls, politica: integrazioni.Politica | None = None, capienza: int = CAPIENZA_FINTA
    ) -> Posta:
        finta = EmailFinta(capienza)
        return cls(integrazioni.Adattatore(SERVIZIO, finta, politica), finta)

    async def invia(self, messaggio: MessaggioEmail) -> Consegna:
        dati = {
            "destinatario": messaggio.destinatario,
            "oggetto": messaggio.oggetto,
            "corpo": messaggio.corpo,
            "categoria": messaggio.categoria,
        }
        try:
            await self.adattatore.chiama("invia", dati)
        except (integrazioni.ProviderNonDisponibile, integrazioni.ErroreProvider):
            return "fallito"
        return "inviato"
