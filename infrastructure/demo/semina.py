"""Dati INVENTATI della demo locale (L13, D33).

Gira nel container dell'API: python - < infrastructure/demo/semina.py
Con un argomento aggiunge visite di oggi a una demo che esiste gia, per provare l'app sull'emulatore (M08):
- `giro`: due visite di seguito, con partenza dalla sede entro pochi minuti;
- `passaggio`: una visita fra tre ore o poco piu, da passare a un'altra persona prima che la squadra parta.

Passa solo dalle rotte pubbliche dell'API, come farebbe una persona dall'hub: nessuna scrittura diretta nel
database, quindi valgono permessi, controlli e storico veri. Nomi, telefoni e indirizzi non appartengono a
nessuno; i telefoni usano un prefisso non assegnato. Ambiente: HCM_DEMO_PASSWORD (uguale per tutti) e
HCM_DEMO_TOTP (segreto del gestore, base32).
"""

from __future__ import annotations

import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from hcm_backend import totp, viaggi

BASE = os.environ.get("HCM_DEMO_API", "http://127.0.0.1:8000") + "/api/v1"
PASSWORD = os.environ["HCM_DEMO_PASSWORD"]
SEGRETO = os.environ.get("HCM_DEMO_TOTP", "")  # solo per creare l'azienda
FUSO = ZoneInfo("Europe/Rome")
AZIENDA = "demo"
# Gli unici operatori con un accesso all'app: codice -> nome utente. Stessa qualifica: una visita dell'una la puo fare l'altra.
APP = {"OP1": "anna.neri", "OP5": "elena.azzurri"}


class Errore(Exception):
    def __init__(self, stato: int, testo: str) -> None:
        super().__init__(f"HTTP {stato}: {testo[:300]}")
        self.stato = stato


def chiama(
    metodo: str, via: str, corpo: Any = None, *, ticket: str | None = None, **intestazioni: str
) -> Any:
    h = {"Content-Type": "application/json", **{k.replace("_", "-"): v for k, v in intestazioni.items()}}
    if ticket:
        h["Authorization"] = f"Bearer {ticket}"
    dati = None if corpo is None else json.dumps(corpo).encode()
    r = urllib.request.Request(BASE + via, data=dati, method=metodo, headers=h)  # noqa: S310
    try:
        with urllib.request.urlopen(r, timeout=30) as risposta:  # noqa: S310
            testo = risposta.read()
            return json.loads(testo) if testo else None
    except urllib.error.HTTPError as exc:
        raise Errore(exc.code, exc.read().decode(errors="replace")) from None


def accedi(username: str, temporanea: str = PASSWORD) -> str:
    """Al primo accesso la password temporanea si cambia subito con quella della demo."""
    e = chiama("POST", "/auth/login", {"company_code": AZIENDA, "username": username, "password": temporanea})
    if e["status"] == "password_change_required":
        cambio = {"challenge": e["challenge"], "new_password": PASSWORD}
        e = chiama("POST", "/auth/password/initial-change", cambio)
    if e["status"] != "authenticated":
        raise SystemExit(f"accesso di {username} non riuscito: {e['status']}")
    return str(e["ticket"])


def codice_gestore() -> str:
    return totp.codice(base64.b32decode(SEGRETO + "=" * (-len(SEGRETO) % 8)), datetime.now(UTC))


def attiva_azienda() -> dict[str, Any]:
    sfida = chiama("POST", "/platform/auth/login", {"username": "gestore", "password": PASSWORD})
    verifica = {"challenge": sfida["challenge"], "code": codice_gestore()}
    sessione = chiama("POST", "/platform/auth/totp/verify", verifica)
    return dict(
        chiama(
            "POST",
            "/platform/tenants",
            {
                "code": AZIENDA,
                "name": "Assistenza Demo",
                "first_site": {"code": "ROMA", "name": "Roma Centro", "timezone": "Europe/Rome"},
                "first_director": {"username": "direzione", "display_name": "Diana Direzione"},
            },
            ticket=sessione["ticket"],
        )
    )


def crea_accesso(fai: Any, via: str, codice: str) -> None:
    """L'accesso all'app di un operatore che non ne ha ancora uno."""
    versione = fai("GET", via)["version"]
    nuovo = {"new_account": {"username": APP[codice]}}
    r = fai("POST", f"{via}/account", nuovo, If_Match=f'"{versione}"')
    accedi(APP[codice], r["password_temporanea"])


def accesso_pronto(fai: Any, t: str, account_id: str) -> str:
    """Il nome utente vero dell'accesso, dopo aver provato che entra con la password della demo; se no la si rimette."""
    a = fai("GET", f"{t}/accounts/{account_id}")
    try:
        accedi(a["username"])
    except Errore as exc:
        if exc.stato != 401:
            raise
        r = fai("POST", f"{t}/accounts/{account_id}/reset-password", If_Match=f'"{a["version"]}"')
        accedi(a["username"], r["password_temporanea"])
    return str(a["username"])


def conferma(fai: Any, s: str, occ: str, p: dict[str, Any], cambia_mezzo: bool = False) -> bool:
    """Conferma una proposta con l'accordo (inventato) del paziente. Falso: non va piu bene, vale quella dopo.
    `cambia_mezzo`: se quel giorno la persona guida altro, si assegna a mano approvando il cambio (BR-VEH-002)."""
    verifica = {"occurrence_id": occ, "channel": "telefono", "outcome": "accettato"}
    verifica["declared_at"] = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    corpo = {"selected_occurrence_ids": [occ], "patient_verifications": [verifica]}
    chiavi = {"If_Match": f'"{p["digest"]}"', "Idempotency_Key": str(uuid.uuid4())}
    try:
        fai("POST", f"{s}/planning/proposals/{p['id']}/confirm", corpo, **chiavi)
        return True
    except Errore as exc:  # p.es. cambio di veicolo da approvare: vale lo slot successivo
        if exc.stato not in (409, 422):
            raise
        if not (cambia_mezzo and "cambio_mezzo_da_approvare" in str(exc)):
            print(f"Proposta scartata: {exc}", file=sys.stderr)
            return False
    c = p["changes"][0]
    chi = [
        {k: x[k] for k in ("occurrence_role_slot_id", "operator_id", "member_role")} for x in c["assignments"]
    ]
    scelta = {"start": c["proposed_start"], "vehicle_id": c["vehicle_id"], "assignments": chi}
    m = fai("POST", f"{s}/planning/manual-previews", {"occurrence_id": occ, **scelta})
    if not m["feasible"]:
        return False
    cambi = [{k: x[k] for k in ("operator_id", "other_vehicle_id")} for x in m["vehicle_changes"]]
    corpo = {"patient_verification": verifica, "approved_vehicle_changes": cambi}
    chiavi = {"If_Match": f'"{m["digest"]}"', "Idempotency_Key": str(uuid.uuid4())}
    try:
        fai("POST", f"{s}/planning/manual-previews/{m['id']}/confirm", corpo, **chiavi)
        return True
    except Errore as exc:
        if exc.stato not in (409, 422):
            raise
        print(f"Proposta scartata: {exc}", file=sys.stderr)
        return False


def main() -> None:
    adesso = datetime.now(FUSO)
    oggi = adesso.date()
    azienda = attiva_azienda()
    t, s = f"/tenants/{azienda['id']}", f"/tenants/{azienda['id']}/sites/{azienda['first_site']['id']}"
    sede = azienda["first_site"]["id"]
    d = accedi("direzione", azienda["first_director"]["temporary_password"])

    def fai(metodo: str, via: str, corpo: Any = None, **h: str) -> Any:
        return chiama(metodo, via, corpo, ticket=d, **h)

    ostia = fai("POST", f"{t}/sites", {"code": "OSTIA", "name": "Ostia", "timezone": "Europe/Rome"})
    for username, nome in (("laura.conti", "Laura Conti"), ("marco.riva", "Marco Riva")):
        corpo = {"username": username, "display_name": nome, "role_code": "amministrativo"}
        a = fai("POST", f"{t}/accounts", {**corpo, "site_ids": [sede, ostia["id"]]})
        accedi(username, a["password_temporanea"])
    fai("POST", "/me/context", {"site_id": sede})
    det = fai("GET", s)
    parte = {k: det[k] for k in ("name", "timezone", "address")}
    parte.update(
        address="Via Inventata 1, Roma", coordinates={"x": 12.4964, "y": 41.9028, "quality": "manuale"}
    )
    fai("PATCH", s, parte, If_Match=f'"{det["version"]}"')

    q = {
        c: fai("POST", f"{t}/qualifications", {"code": c, "label": n})["id"]
        for c, n in (
            ("INF", "Infermiere"),
            ("OSS", "Operatore sociosanitario"),
            ("FIS", "Fisioterapista"),
            ("LOG", "Logopedista"),
        )
    }
    borse = {
        c: fai("POST", f"{t}/equipment-types", {"code": c, "label": n})["id"]
        for c, n in (("BORSA", "Borsa medicazioni"), ("SOLLEVA", "Sollevatore portatile"))
    }
    servizi = {}
    for codice, nome, minuti, ruoli, dotazioni in (
        ("MED", "Medicazione", 30, {"INF": 1}, ["BORSA"]),
        ("IGI", "Igiene personale", 45, {"OSS": 1}, []),
        ("FIS", "Fisioterapia", 45, {"FIS": 1}, []),
        ("LOG", "Logopedia", 45, {"LOG": 1}, []),
        ("MOB", "Mobilizzazione a due", 30, {"OSS": 2}, ["SOLLEVA"]),
    ):
        revisione = {
            "duration_s": minuti * 60,
            "roles": [{"qualification_id": q[k], "count": n} for k, n in ruoli.items()],
            "equipment": [{"equipment_type_id": borse[x]} for x in dotazioni],
        }
        servizi[codice] = fai("POST", f"{t}/services", {"code": codice, "name": nome, "revision": revisione})[
            "id"
        ]
    fai("PUT", f"{s}/checklists/standard", {"equipment_type_ids": [borse["BORSA"]]})

    operatori = {}
    for codice, nome, cognome, qualifiche, dotazioni, guida in (
        ("OP1", "Anna", "Neri", ["INF"], ["BORSA"], True),
        ("OP2", "Bruno", "Gialli", ["OSS"], ["SOLLEVA"], True),
        ("OP3", "Carla", "Viola", ["OSS"], ["SOLLEVA"], True),
        ("OP4", "Dario", "Bianco", ["FIS"], [], True),
        ("OP5", "Elena", "Azzurri", ["INF"], ["BORSA"], True),
        ("OP6", "Fabio", "Celeste", ["OSS"], [], False),
        ("OP7", "Gaia", "Lilla", ["LOG"], [], True),
    ):
        corpo = {"code": codice, "first_name": nome, "last_name": cognome, "driving_eligible": guida}
        o = fai("POST", f"{s}/operators", corpo)["operator"]
        via = f"{s}/operators/{o['id']}"
        ids = {"qualification_ids": [q[x] for x in qualifiche]}
        o = fai("PUT", f"{via}/qualifications", ids, If_Match=f'"{o["version"]}"')
        if dotazioni:
            versione = fai("GET", via)["version"]
            ids = {"equipment_type_ids": [borse[x] for x in dotazioni]}
            fai("PUT", f"{via}/equipment", ids, If_Match=f'"{versione}"')
        if codice in APP:
            crea_accesso(fai, via, codice)
        operatori[codice] = o["id"]

    veicoli = {
        c: fai("POST", f"{s}/vehicles", {"code": c, "plate": p})["id"]
        for c, p in (("PANDA-1", "ZZ001ZZ"), ("PANDA-2", "ZZ002ZZ"), ("DOBLO-1", "ZZ003ZZ"))
    }

    # Turni di 14 giorni, domenica esclusa. Oggi il turno e lungo e c'e sempre: la home non e vuota.
    for n in range(15):
        g = oggi + timedelta(days=n)
        if g.isoweekday() == 7 and n:
            continue
        for i, op in enumerate(operatori.values()):
            inizio, fine = (
                ("07:00", "21:00") if n == 0 else (("08:00", "15:00") if i % 2 else ("10:00", "18:00"))
            )
            segmenti = [{"kind": "lavoro", "start": inizio, "end": fine}]
            fai(
                "POST",
                f"{s}/shifts",
                {"operator_id": op, "service_date": g.isoformat(), "segments": segmenti},
            )

    pazienti = {}
    for cognome, nome, via_, civico, x, y in (
        ("Bianchi", "Rosa", "Via del Girasole", "12", 12.5110, 41.9100),
        ("Verdi", "Ugo", "Via della Betulla", "3", 12.4820, 41.8950),
        ("Marini", "Teresa", "Piazza del Mirto", "7", 12.5230, 41.8890),
        ("Fontana", "Piero", "Via del Cedro", "45", 12.4700, 41.9150),
        ("Rinaldi", "Lucia", "Viale dell'Acero", "21", 12.5350, 41.9050),
        ("Greco", "Aldo", "Via del Timo", "9", 12.4600, 41.8850),
        ("Sartori", "Nadia", "Via della Ginestra", "30", 12.5050, 41.8800),
        ("Costa", "Emilio", "Via del Larice", "18", 12.4900, 41.9250),
        # due vicini di casa lontani dalla sede: le loro visite finiscono nello stesso giro (DEC-119)
        ("Moretti", "Ines", "Via del Sambuco", "5", 12.6000, 41.9300),
        ("Serra", "Paolo", "Via del Ginepro", "14", 12.6050, 41.9310),
        # solo per le visite di prova dell'app: vicini fra loro (giro unico) e a distanze diverse dalla sede, cosi a
        # ogni ora uno dei tre fa partire dopo pochi minuti
        ("Ferri", "Olga", "Via del Mughetto", "2", 12.4600, 41.8800),
        ("Longo", "Dino", "Via dell'Erica", "11", 12.4382, 41.8663),
        ("Galli", "Rosa", "Via della Salvia", "7", 12.4163, 41.8526),
    ):
        domicilio = {
            "street": via_, "civic": civico, "city": "Roma", "coordinates": {"east": x, "north": y},
            "geocode_quality": "manuale", "access_notes": "Suonare al citofono (dato inventato)",
        }  # fmt: skip
        telefono = f"0000{100000 + len(pazienti)}"
        corpo = {"first_name": nome, "last_name": cognome, "phone": telefono, "address": domicilio}
        pazienti[cognome] = fai("POST", f"{s}/patients", corpo)["id"]

    # I prossimi giorni con turni, tutti diversi anche se la demo parte di sabato o di domenica.
    prossimi = [g for g in (oggi + timedelta(days=n) for n in range(1, 8)) if g.isoweekday() != 7]

    def richiesta(
        paziente: str, servizio: str, quando: date, da: str, a: str, *, urgente: bool = False,
        ricorrenza: dict[str, Any] | None = None, invia: bool = True,
    ) -> str:  # fmt: skip
        riga: dict[str, Any] = {
            "service_id": servizi[servizio],
            "window": {"start": da, "end": a, "mode": "inizio"},
        }
        riga.update({"recurrence": ricorrenza} if ricorrenza else {"requested_date": quando.isoformat()})
        corpo = {
            "patient_id": pazienti[paziente],
            "priority": "urgente" if urgente else "ordinaria",
            "lines": [riga],
        }
        r = fai("POST", f"{s}/requests", corpo, Idempotency_Key=str(uuid.uuid4()))
        if invia:
            fai("PATCH", f"{s}/requests/{r['id']}", {"state": "da_pianificare"}, If_Match=f'"{r["version"]}"')
        return str(r["id"])

    def pianifica(rid: str) -> bool:
        """Cerca gli slot e conferma il primo che va bene, con l'accordo (inventato) del paziente."""
        occ = fai("GET", f"{s}/requests/{rid}/occurrences")["items"][0]["id"]
        proposte = fai("POST", f"{s}/planning/slot-searches", {"occurrence_id": occ})["proposals"]
        return any(conferma(fai, s, occ, p) for p in proposte)

    confermate = 0
    # le visite di oggi stanno nel futuro, ma non subito, e non toccano a chi ha l'app: restano liberi mezzi e persone per le
    # visite di prova del giro e del passaggio. Di sera non ce ne sono
    ora = adesso.hour + 3
    if ora <= 18:
        for i, (paziente, servizio) in enumerate((("Bianchi", "LOG"), ("Verdi", "IGI"), ("Marini", "FIS"))):
            confermate += pianifica(
                richiesta(paziente, servizio, oggi, f"{ora + min(i, 1)}:00".zfill(5), "20:00")
            )
    for paziente, servizio, quando, da, a in (
        ("Fontana", "MED", prossimi[0], "09:00", "13:00"),
        ("Rinaldi", "IGI", prossimi[0], "10:00", "14:00"),
        ("Greco", "MOB", prossimi[0], "11:00", "15:00"),
        ("Sartori", "FIS", prossimi[1], "11:00", "16:00"),
        ("Costa", "MED", prossimi[1], "10:00", "15:00"),
        ("Bianchi", "IGI", prossimi[2], "10:00", "14:00"),
        ("Verdi", "MED", prossimi[4], "10:00", "15:00"),
        ("Moretti", "MED", prossimi[3], "10:30", "12:00"),
        ("Serra", "MED", prossimi[3], "11:15", "12:30"),
    ):
        confermate += pianifica(richiesta(paziente, servizio, quando, da, a))

    if confermate == 0:
        raise SystemExit("Nessuna visita confermata: i motivi sono qui sopra.")

    # Lasciate da fare per la prova guidata: una ordinaria (UA-01), una ricorrente oltre i turni (UA-02), una
    # urgente e una bozza non ancora inviata.
    # Prestazioni e giorni scelti perche nessuno cambi veicolo nel turno (servirebbe un'approvazione).
    richiesta("Greco", "MED", prossimi[2], "10:00", "14:00")
    lunga = {"weekdays": [1, 3, 5], "start_date": (oggi + timedelta(days=1)).isoformat()}
    lunga["end_date"] = (oggi + timedelta(days=28)).isoformat()
    richiesta("Sartori", "LOG", oggi, "10:00", "14:00", ricorrenza=lunga)
    # Una serie che possono fare persone diverse: la proposta dice chi ci va e quante volte (DEC-133).
    breve = {**lunga, "end_date": (oggi + timedelta(days=14)).isoformat()}
    richiesta("Fontana", "IGI", oggi, "10:00", "13:00", ricorrenza=breve)
    richiesta("Costa", "MOB", prossimi[0], "10:00", "15:00", urgente=True)
    richiesta("Rinaldi", "FIS", prossimi[2], "10:00", "14:00", invia=False)

    # Un guasto dopo le conferme: apre un conflitto operativo da sistemare durante la prova.
    visite = fai("GET", f"{s}/visits?from={prossimi[0]}&to={prossimi[0]}&limit=100")["items"]
    if visite:
        mezzo = visite[0]["vehicle"]["id"]
        inizio = datetime.fromisoformat(visite[0]["agreed_start"].replace("Z", "+00:00")) - timedelta(hours=2)
        fermo = {
            "reason_code": "guasto",
            "starts_at": max(inizio, datetime.now(UTC) + timedelta(minutes=5)).isoformat(),
        }
        fermo["ends_at"] = (inizio + timedelta(hours=10)).isoformat()
        fai("POST", f"{s}/vehicles/{mezzo}/unavailability", fermo)

    o = fai("GET", f"{t}/onboarding")
    o = fai("POST", f"{t}/onboarding/parameters/confirm", If_Match=f'"{o["version"]}"')
    fai("POST", f"{t}/onboarding/complete", If_Match=f'"{o["version"]}"')
    aperti = fai("GET", f"{s}/planning/conflicts?state=aperto")["open_count"]
    print(
        f"Creati {len(operatori)} operatori, {len(veicoli)} veicoli, {len(pazienti)} pazienti, "
        f"{confermate} visite, {aperti} conflitti."
    )


def visite_di_oggi(passaggio: bool) -> None:
    """Visite di oggi per provare l'app. Si registra solo dalla partenza del giro (DEC-146): il primo paziente e quello, fra gli
    inventati, che fa partire prima. Un turno di oggi piu corto si allunga: la demo si usa anche giorni dopo averla creata."""
    adesso = datetime.now(FUSO)
    oggi = adesso.date()
    limite = 19 if passaggio else 22
    if adesso.hour >= limite:
        raise SystemExit(f"Dopo le {limite} queste visite finirebbero oltre mezzanotte: riprova domani.")
    d = accedi("direzione")

    def fai(metodo: str, via: str, corpo: Any = None, **h: str) -> Any:
        return chiama(metodo, via, corpo, ticket=d, **h)

    io = fai("GET", "/me")
    t = f"/tenants/{io['tenant_id']}"
    s = f"{t}/sites/{next(x['id'] for x in io['sites'] if x['code'] == 'ROMA')}"
    fai("POST", "/me/context", {"site_id": s.rsplit("/", 1)[1]})

    persone = {}
    # la visita da passare comincia fino a sei ore da adesso, poi c'e il ritorno: serve tutto il resto della giornata. Chi
    # finisse prima non la potrebbe fare quando le visite del giorno occupano i mezzi fra le 18 e le 20
    fine = adesso + timedelta(hours=24 if passaggio else 6)
    for o in fai("GET", f"{s}/operators?limit=100")["items"]:
        if o["code"] not in APP or o["status"] != "attivo":
            continue
        if o["account_id"] is None:  # demo creata prima di M08
            crea_accesso(fai, f"{s}/operators/{o['id']}", o["code"])
            persone[o["id"]] = APP[o["code"]]
        else:
            persone[o["id"]] = accesso_pronto(fai, t, o["account_id"])
        turni = fai("GET", f"{s}/shifts?from={oggi}&to={oggi}&operator_id={o['id']}")["items"]
        da = f"{adesso:%H}:00"
        a = f"{fine:%H}:00" if fine.date() == oggi else "24:00"
        if not turni:
            corpo = {"operator_id": o["id"], "service_date": oggi.isoformat()}
            fai("POST", f"{s}/shifts", {**corpo, "segments": [{"kind": "lavoro", "start": da, "end": a}]})
            continue
        # il turno si allunga soltanto: pause e buchi gia inseriti restano
        segmenti = [
            {"kind": x["kind"], "start": x["local_start"], "end": x["local_end"]}
            for x in turni[0]["segments"]
        ]
        prima_ora, ultima_ora = min(x["start"] for x in segmenti), max(x["end"] for x in segmenti)
        in_piu = [(da, prima_ora)] if da < prima_ora else []
        in_piu += [(ultima_ora, a)] if ultima_ora < a else []
        if in_piu:
            segmenti += [{"kind": "lavoro", "start": x, "end": y} for x, y in in_piu]
            fai("PATCH", f"{s}/shifts/{turni[0]['id']}", {"segments": segmenti})
    if not persone or (passaggio and len(persone) < 2):
        raise SystemExit(
            "Anna Neri ed Elena Azzurri devono essere attive nell'hub (pagina Operatori): riattivale e riprova."
        )

    c = fai("GET", s)["coordinates"]
    casa = viaggi.Punto(c["x"], c["y"])
    impegnati = {x["patient_id"] for x in fai("GET", f"{s}/visits?from={oggi}&to={oggi}&limit=100")["items"]}
    # chi ha gia una richiesta aperta o una visita nei prossimi giorni viene per ultimo: serve alle prove dell'ufficio
    aperte = fai("GET", f"{s}/requests?state=da_pianificare&limit=100")["items"]
    dal, al = oggi + timedelta(days=1), oggi + timedelta(days=8)
    aperte += fai("GET", f"{s}/visits?from={dal}&to={al}&limit=100")["items"]
    in_attesa = {x["patient_id"] for x in aperte}
    luoghi: dict[str, viaggi.Punto] = {}
    nomi: dict[str, str] = {}
    for x in fai("GET", f"{s}/patients?limit=100")["items"]:
        dove = (fai("GET", f"{s}/patients/{x['id']}")["address"] or {}).get("coordinates")
        if dove and x["id"] not in impegnati:
            luoghi[x["id"]] = viaggi.Punto(dove["east"], dove["north"])
            nomi[x["id"]] = f"{x['last_name']} {x['first_name']}"
    medicazione = next(x["id"] for x in fai("GET", f"{t}/services?limit=100")["items"] if x["code"] == "MED")

    def attesa(i: str) -> int:
        """Minuti da adesso alla partenza, per il primo quarto d'ora a cui si arriva da `i` (5 minuti di margine)."""
        strada = viaggi.minuti(casa, luoghi[i], adesso, FUSO.key) + 5
        return -(adesso.minute + 2 + strada) % 15 + 2

    def di_seguito(i: str, j: str) -> bool:
        """Da `i` si arriva da `j` prima passando di strada che tornando in sede: solo allora il giro e uno."""

        def via(a: viaggi.Punto, b: viaggi.Punto) -> int:
            return viaggi.minuti(a, b, adesso, FUSO.key)

        diretta = -(-via(luoghi[i], luoghi[j]) // 15) * 15  # le visite cominciano ai quarti d'ora
        return i != j and diretta < via(luoghi[i], casa) + via(casa, luoghi[j])

    def visita(i: str, da: datetime, seguito: bool) -> dict[str, Any] | None:
        """Una medicazione nell'ora dopo `da`, al primo orario libero di chi ha l'app. `seguito`: nel giro di una
        visita gia fissata; altrimenti con un'uscita sua. Se non si trova, la richiesta si annulla."""
        da = da.replace(minute=da.minute // 15 * 15)
        a = da + timedelta(hours=1)
        finestra = {
            "start": f"{da:%H:%M}",
            "end": f"{a:%H:%M}" if a.date() == oggi else "24:00",
            "mode": "inizio",
        }
        riga = {"service_id": medicazione, "window": finestra, "requested_date": oggi.isoformat()}
        corpo = {"patient_id": i, "priority": "ordinaria", "lines": [riga]}
        r = fai("POST", f"{s}/requests", corpo, Idempotency_Key=str(uuid.uuid4()))
        fai("PATCH", f"{s}/requests/{r['id']}", {"state": "da_pianificare"}, If_Match=f'"{r["version"]}"')
        occorrenze = f"{s}/requests/{r['id']}/occurrences"
        occ = fai("GET", occorrenze)["items"][0]["id"]
        proposte = fai("POST", f"{s}/planning/slot-searches", {"occurrence_id": occ})["proposals"]
        for p in sorted(proposte, key=lambda p: str(p["changes"][0]["proposed_start"])):
            cambio = dict(p["changes"][0])
            sua = all(x["operator_id"] in persone for x in cambio["assignments"])
            if sua and bool(cambio["joined_block_ids"]) == seguito and conferma(fai, s, occ, p, True):
                return cambio
        versione = fai("GET", occorrenze)["items"][0]["version"]
        motivo = {"reason_code": "errore_inserimento"}
        fai("POST", f"{occorrenze}/{occ}/cancel", motivo, If_Match=f'"{versione}"')
        return None

    def ora(iso: str) -> datetime:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(FUSO)

    def prima_possibile(
        pazienti: list[str], da: datetime, seguito: bool
    ) -> tuple[str, dict[str, Any]] | None:
        for i in pazienti:
            if (v := visita(i, da, seguito)) is not None:
                return i, v
        return None

    candidati = sorted(
        luoghi,
        key=lambda i: (
            not passaggio and not any(di_seguito(i, j) for j in luoghi),
            i in in_attesa,
            attesa(i),
        ),
    )
    # da passare: fra tre ore, o poco dopo se in quell'ora chi ha l'app e gia in giro con le visite del giorno
    inizi = [adesso + timedelta(hours=h) for h in ((3, 4, 5) if passaggio else (0,))]
    prima = next(
        (x for da in inizi if da.date() == oggi and (x := prima_possibile(candidati, da, False)) is not None),
        None,
    )
    if prima is None:
        raise SystemExit(
            "Nessun orario libero adesso: concludi nell'app le visite gia cominciate, oppure riprova fra un po'."
        )
    primo, v = prima
    fatte = [prima]
    if not passaggio:
        vicini = sorted(
            luoghi.keys() - {primo},
            key=lambda i: (
                not di_seguito(primo, i),
                i in in_attesa,
                viaggi.distanza_km(luoghi[primo], luoghi[i]),
            ),
        )
        seconda = prima_possibile(vicini, ora(v["proposed_end"]), True)
        fatte += [seconda] if seconda else []
    print("Visite di oggi:")
    for i, x in fatte:
        print(f"  {ora(x['proposed_start']):%H:%M}  {nomi[i]}")
    print(f"Partenza dalla sede: {ora(v['planned_departure']):%H:%M}")
    print(f"Nell'app entra come: {persone[v['assignments'][0]['operator_id']]}")
    if not passaggio and len(fatte) == 1:
        raise SystemExit(
            "La seconda visita non ci stava: puoi provare con questa, oppure riprovare fra un po'."
        )


if __name__ == "__main__":
    inizio = time.monotonic()
    try:
        if len(sys.argv) > 1:
            visite_di_oggi(sys.argv[1] == "passaggio")
            raise SystemExit(0)
        main()
    except Errore as exc:
        print(f"Errore nella creazione dei dati: {exc}", file=sys.stderr)
        raise SystemExit(1) from None
    print(f"Dati creati in {time.monotonic() - inizio:.0f} secondi.")
