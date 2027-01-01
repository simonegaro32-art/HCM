"""Il lettore: legge in sottofondo il testo dei file mandati in messaggi e annunci (W-CHT-020; DEC-187, DEC-188; DoR M09 §8).

- Processo a parte (`worker.py --loop testi`, servizio `lettore`): una scansione puo occupare il processore per minuti, e non deve far
  aspettare urgenze, ricalcoli o revoche. Finche e fermo tutto il resto funziona: la ricerca dice quanti file mancano.
- Solo file puliti e gia mandati, dal piu recente; pochi per azienda a ogni giro, cosi nessuna aspetta tutte le altre.
- La presa si scrive prima di aprire il file: se il lettore o il programma cade, o il contenuto non e quello atteso, dopo `PRESA` si
  riprova, e dopo `TENTATIVI` il file resta «non leggibile». Un guasto che non dipende dal file (archivio, disco, programmi mancanti) non
  conta: si riprova dopo `PRESA`, e intanto si passa agli altri.
- Un file tolto intanto non lascia testo: si riguarda lo stato nella stessa transazione che lo scrive.
- Nome e testo non vanno mai in log o eventi: solo l'id e l'esito.
"""

# ruff: noqa: E501, S608 (testo lungo; SQL composto solo da frammenti costanti)
from __future__ import annotations

import ctypes
import hashlib
import os
import uuid
from collections import Counter
from typing import Any

from sqlalchemy import Engine, text

from hcm_backend import allegati, contesto, jobs, osservabilita, testo_file

PER_GIRO = 5  # per azienda
TENTATIVI = 3
ERRORE = "errore"  # non e un esito del file: e andato male il lettore o l'archivio
PRESA = "15 minutes"  # piu di quanto dura una lettura (`testo_file.TEMPO_FILE_S` e un passo)

_DA_LEGGERE = text(
    "SELECT f.id, f.media_type, c.sha256 FROM communication_file f "
    "JOIN communication_attachment k ON k.tenant_id = f.tenant_id AND k.file_id = f.id "
    "JOIN tec_allegato c ON c.tenant_id = f.tenant_id AND c.id = f.id AND c.stato = 'pulito' "
    "LEFT JOIN tec_indice_allegato i ON i.tenant_id = f.tenant_id AND i.allegato_id = f.id "
    f"WHERE f.tenant_id = :t AND (i.allegato_id IS NULL OR (i.esito = 'in_corso' AND i.aggiornato_il < now() - interval '{PRESA}')) "
    "ORDER BY f.created_at DESC, f.id LIMIT :lim"
)
_PRENDI = text(
    "INSERT INTO tec_indice_allegato AS i (allegato_id, tenant_id, testo, esito, tentativi) VALUES (:i, :t, '', 'in_corso', 1) "
    "ON CONFLICT (allegato_id) DO UPDATE SET tentativi = i.tentativi + 1, aggiornato_il = now() "
    f"WHERE i.esito = 'in_corso' AND i.aggiornato_il < now() - interval '{PRESA}' RETURNING i.tentativi"
)
_RIMANDA = text(
    "INSERT INTO tec_indice_allegato AS i (allegato_id, tenant_id, testo, esito, tentativi) VALUES (:i, :t, '', 'in_corso', 0) "
    f"ON CONFLICT (allegato_id) DO UPDATE SET aggiornato_il = now() WHERE i.esito = 'in_corso' AND i.aggiornato_il < now() - interval '{PRESA}'"
)
_RESTITUISCI = text(
    "UPDATE tec_indice_allegato SET tentativi = tentativi - 1 WHERE tenant_id = :t AND allegato_id = :i AND esito = 'in_corso' AND tentativi = :n"
)
_ANCORA = text("SELECT stato FROM tec_allegato WHERE tenant_id = :t AND id = :i FOR SHARE")
_SCRIVI = text(
    "UPDATE tec_indice_allegato SET testo = :testo, esito = :esito, aggiornato_il = now() "
    "WHERE tenant_id = :t AND allegato_id = :i AND esito = 'in_corso' AND tentativi = :n"
)
_TOGLI = text("DELETE FROM tec_indice_allegato WHERE tenant_id = :t AND allegato_id = :i")


def _leggi_uno(engine: Engine, archivio: allegati.Archivio, t: uuid.UUID, r: Any) -> str | None:
    """L'esito; None se intanto l'ha preso un altro lettore o il file non c'e piu."""
    dati: bytes | None
    try:
        dati = archivio.leggi(allegati.ALLEGATI, f"{t}/{r.id}")
    except allegati.OggettoMancante:
        dati = None
    except Exception as exc:  # uno che non si riesce a prendere non deve fermare quelli prima di lui
        osservabilita.log().warning(
            "lettura.archivio_non_risponde",
            allegato_id=str(r.id),
            errore=exc.__class__.__name__,
            codice_s3=(getattr(exc, "response", None) or {}).get("Error", {}).get("Code"),
        )
        with contesto.transazione(engine, t) as conn:
            conn.execute(_RIMANDA, {"t": t, "i": r.id})
        return ERRORE
    if dati is None:
        osservabilita.log().error("lettura.contenuto_mancante", allegato_id=str(r.id))
    elif hashlib.sha256(dati).hexdigest() != r.sha256:
        osservabilita.log().error("lettura.contenuto_diverso", allegato_id=str(r.id))
        dati = None
    with contesto.transazione(engine, t) as conn:
        n = conn.execute(_PRENDI, {"t": t, "i": r.id}).scalar_one_or_none()
    if n is None:
        return None
    letto = testo_file.Letto("", "non_leggibile")
    if n <= TENTATIVI:
        if dati is None:
            return ERRORE  # dopo un ripristino gli allegati possono arrivare piu tardi
        try:
            letto = testo_file.leggi(r.media_type, dati)
        except testo_file.Interrotto as exc:
            osservabilita.log().warning(
                "lettura.interrotta", allegato_id=str(r.id), programma=str(exc), tentativo=n
            )
            return ERRORE
        except Exception:
            with contesto.transazione(engine, t) as conn:
                conn.execute(_RESTITUISCI, {"t": t, "i": r.id, "n": n})
            raise
    with contesto.transazione(engine, t) as conn:
        if conn.execute(_ANCORA, {"t": t, "i": r.id}).scalar_one() != "pulito":
            conn.execute(_TOGLI, {"t": t, "i": r.id})
            return None
        conn.execute(_SCRIVI, {"t": t, "i": r.id, "n": n, "testo": letto.testo, "esito": letto.esito})
    osservabilita.log().info("lettura.file", allegato_id=str(r.id), lettura=letto.esito, tentativo=n)
    return letto.esito


def leggi_azienda(engine: Engine, archivio: allegati.Archivio, t: uuid.UUID) -> Counter[str]:
    esiti: Counter[str] = Counter()
    with contesto.transazione(engine, t) as conn:
        righe = conn.execute(_DA_LEGGERE, {"t": t, "lim": PER_GIRO}).all()
    for r in righe:
        try:
            esito = _leggi_uno(engine, archivio, t, r)
        except testo_file.StrumentoMancante:
            raise
        except Exception as exc:  # resta preso: si riprova dopo `PRESA`
            osservabilita.log().error("lettura.fallita", allegato_id=str(r.id), errore=exc.__class__.__name__)
            esito = ERRORE
        if esito is not None:
            esiti[esito] += 1
    return esiti


def leggi_tutte(dsn: str, dsn_manutenzione: str, archivio: allegati.Archivio) -> str:
    """La manutenzione legge solo l'elenco delle aziende attive; tutto il resto usa il ruolo applicativo."""
    engine = jobs._engine(dsn)
    guasti: list[testo_file.StrumentoMancante] = []

    def azienda(t: uuid.UUID) -> Counter[str]:
        if guasti:
            return Counter()
        try:
            return leggi_azienda(engine, archivio, t)
        except testo_file.StrumentoMancante as exc:  # vale per tutte: il giro si ferma e lo dice
            guasti.append(exc)
            return Counter()

    x = contesto.per_ogni_tenant(jobs._engine(dsn_manutenzione), azienda)
    if guasti:
        raise guasti[0]
    letti = sum(x.per_tenant.values(), Counter[str]())
    return (
        f"testi: aziende {len(x.per_tenant)}, letti {letti.total() - letti['non_leggibile'] - letti[ERRORE]}, "
        f"non leggibili {letti['non_leggibile']}, errori {len(x.errori) + letti[ERRORE]}"
    )


def _proteggi_ambiente() -> None:
    """I programmi che aprono i file girano con lo stesso utente: cosi non possono leggere le credenziali di questo processo
    (`/proc/<pid>/environ`) ne la sua memoria. PR_SET_DUMPABLE = 4."""
    if ctypes.CDLL(None, use_errno=True).prctl(4, 0, 0, 0, 0) != 0:
        raise RuntimeError("prctl non riuscita: il lettore non parte")


def tick() -> str:
    """Job di `worker.py --loop testi`. Un errore non ferma il ciclo: si riprova al giro successivo."""
    try:
        dsn, manutenzione = os.environ["HCM_DATABASE_URL"], os.environ["HCM_MAINT_DATABASE_URL"]
        s3 = [os.environ[f"HCM_S3_{n}"] for n in ("URL", "ACCESS_KEY", "SECRET_KEY")]
    except KeyError as exc:
        raise RuntimeError(f"variabile mancante: {exc.args[0]}") from None
    testo_file.verifica_strumenti()
    _proteggi_ambiente()
    try:
        return leggi_tutte(dsn, manutenzione, allegati.ArchivioS3(*s3))
    except Exception as exc:
        osservabilita.log().warning("lettura.tick_fallito", errore=exc.__class__.__name__)
        return f"testi: errore {exc.__class__.__name__}"
