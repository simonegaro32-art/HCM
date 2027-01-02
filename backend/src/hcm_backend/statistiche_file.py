"""Il risultato delle statistiche come documento da scaricare (W-REP-007; REQ-REP-007; HCM-11 STAT-017, STAT-020; DEC-207).

Parte pura: dal risultato gia calcolato alle tabelle, senza rileggere i fatti. I tre formati vengono dallo stesso risultato, quindi hanno
gli stessi numeri, basi e unita (ST-T28). Ogni file dice periodo, se e finito, sedi, filtri, ora dei dati, versione del metodo, su quanti fatti e calcolato
ogni numero; PDF ed Excel anche che cosa vuol dire. Nessun nome di persona: nel risultato non ce ne sono.

Titoli, nomi delle righe e motivi sono gli stessi dell'hub (`frontend/src/statistiche`): lo prova `test_statistiche_file.py`.
"""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from hcm_backend import indicatori
from hcm_backend.documento import Cella, Documento, Numero, Tabella, numero
from hcm_backend.indicatori import RepMisura
from hcm_backend.statistiche import RepEsito, RepParte

GRUPPI: dict[indicatori.Gruppo, str] = {
    "domanda": "Richieste e prestazioni",
    "esiti": "Come sono andate le visite",
    "puntualita": "Puntualità",
    "durata": "Durata",
    "attesa": "Attesa",
    "urgenze": "Urgenze",
    "continuita": "Continuità",
    "operatori": "Operatori",
    "mezzi": "Mezzi",
    "viaggi": "Viaggi",
    "costi": "Costi dei giri del periodo",
    "margini": "Costi, ricavi e margini delle visite",
}
# indicatori che danno piu numeri: il nome di ogni riga
MISURE: dict[tuple[str, str], str] = {
    ("KPI-VIS-14", "rate"): "Visite in ritardo, in percentuale",
    ("KPI-VIS-15", "mean"): "Anticipo medio",
    ("KPI-VIS-20", "count"): "Urgenze richieste",
    ("KPI-VIS-20", "satisfied"): "Urgenze completate",
    ("KPI-VIS-20", "rate"): "Urgenze completate, in percentuale",
    ("KPI-RIS-13", "people"): "Ore impegnate fuori da quelle lavorabili",
    ("KPI-RIS-13", "vehicles"): "Ore impegnate con il mezzo fermo",
    ("KPI-RIS-07", "planned"): "Ore di visita previste",
    ("KPI-RIS-07", "actual"): "Ore di visita svolte",
    ("KPI-RIS-06", "actual"): "Ore impegnate effettive",
    ("KPI-RIS-06", "actual_rate"): "Uso effettivo delle ore lavorabili",
    ("KPI-RIS-11", "count"): "Mezzi usati",
    ("KPI-RIS-11", "planned"): "Ore di uso dei mezzi",
    ("KPI-RIS-11", "difference"): "Ore disponibili rimaste dei mezzi",
    ("KPI-RIS-12", "planned_rate"): "Uso delle ore disponibili dei mezzi",
    ("KPI-RIS-12", "actual_rate"): "Uso effettivo dei mezzi",
    ("KPI-LOG-01", "planned"): "Chilometri previsti",
    ("KPI-LOG-01", "actual"): "Chilometri effettivi",
    ("KPI-LOG-02", "planned"): "Viaggio dei mezzi previsto",
    ("KPI-LOG-02", "buffer"): "Margine di sicurezza sui viaggi",
    ("KPI-LOG-02", "actual"): "Viaggio dei mezzi effettivo",
    ("KPI-LOG-03", "planned"): "Viaggio delle persone previsto",
    ("KPI-LOG-03", "actual"): "Viaggio delle persone effettivo",
    ("KPI-LOG-04", "planned"): "Attese previste durante i giri",
    ("KPI-LOG-04", "actual"): "Attese effettive",
    ("KPI-LOG-05", "planned"): "Rientri in sede previsti",
    ("KPI-LOG-05", "actual"): "Rientri in sede effettivi",
    ("KPI-LOG-06", "planned_rate"): "Viaggio rispetto alle visite, previsto",
    ("KPI-LOG-06", "actual_rate"): "Viaggio rispetto alle visite, effettivo",
    ("KPI-ECO-03", "buffer"): "Margine di sicurezza sui viaggi, non compreso nel costo",
    ("KPI-ECO-13", "completed"): "Per visite completate",
    ("KPI-ECO-13", "unproductive"): "Per visite annullate, interrotte o non eseguite",
    ("KPI-ECO-13", "open"): "Per visite senza un esito",
    ("KPI-ECO-13", "unattributed"): "Di nessuna visita",
}
ESITI = {"annullata": "Annullata", "interrotta": "Interrotta", "non_eseguita": "Non eseguita"}
MOTIVI = {
    "paziente_assente": "Paziente assente", "contatto_non_riuscito": "Contatto non riuscito", "paziente_rifiuta": "Il paziente ha rifiutato",
    "accesso_impossibile": "Impossibile entrare", "attrezzatura_mancante": "Attrezzatura mancante", "paziente": "Causa legata al paziente",
    "attrezzatura": "Problema con l'attrezzatura", "operatore": "Problema di un operatore", "ambiente": "Problema nell'ambiente", "altro": "Altro motivo",
}  # fmt: skip
MOTIVI_ANNULLA = {
    "richiesta_paziente": "Lo chiede il paziente", "errore_inserimento": "Inserita per errore", "decisione_aziendale": "Decisione dell'azienda",
    "altro": "Altro", "ricorrenza_modificata": "Sostituita da una modifica della ricorrenza",
}  # fmt: skip
_UNITA: dict[indicatori.Unita, tuple[str, int]] = {
    "richieste": ("", 0), "prestazioni": ("", 0), "visite": ("", 0), "percento": ("%", 1), "minuti": ("min", 1), "ore": ("ore", 1), "ore_persona": ("ore", 1),
    "ore_mezzo": ("ore", 1), "km": ("km", 1), "rientri": ("", 0), "persone": ("", 0), "mezzi": ("", 0), "euro": ("€", 2), "euro_visita": ("€", 2),
}  # fmt: skip
_NOME_UNITA: dict[indicatori.Unita, str] = {
    "ore_persona": "ore per persona", "ore_mezzo": "ore per mezzo", "euro_visita": "euro a visita",
}  # fmt: skip
_BASI = {"actual": "effettivo", "planned": "previsto", "estimated": "stimato"}
_QUALITA = {"complete": "completo", "partial": "parziale", "unavailable": "non disponibile", "not_applicable": "non applicabile"}  # fmt: skip
_PERCHE: dict[indicatori.MotivoQualita, str] = {
    "zero_denominator": "nel periodo non c'è niente su cui calcolarlo",
    "insufficient_coverage": "non tutte le visite si possono usare",
    "pending_outcome": "alcune visite non hanno ancora un esito",
    "filter_not_supported": "non dipende dai filtri scelti",
    "missing_data": "mancano dei dati",
    "not_measured": "il programma non lo misura",
    "missing_rate": "mancano delle tariffe",
}
_DIFFERENZE = {
    "missing_value": "Non calcolabile", "partial_total": "Non si confronta: uno dei due totali è parziale",
    "period_not_finished": "Non si confronta: uno dei due periodi non è finito",
}  # fmt: skip
_STATI = {
    "concluso": "",
    "in_corso": "Attenzione: il periodo non è ancora finito, quindi i numeri cambieranno.",
    "futuro": "Attenzione: il periodo non è ancora cominciato. Ci sono solo le visite e le prestazioni già previste.",
}
_TARIFFE = {
    "orario_qualifica": "costo orario", "orario_operatore": "costo orario di chi è salito su un mezzo senza una visita sua",
    "chilometro": "costo al chilometro", "ricavo_prestazione": "ricavo",
}  # fmt: skip
_STATO = {"concluso": "concluso", "in_corso": "non finito", "futuro": "non cominciato"}
NON_CALCOLABILE, NON_MOSTRATO, NON_CONFRONTATO = "Non calcolabile", "Non mostrato", "Non si confronta"


def gruppo(m: RepMisura) -> indicatori.Gruppo:
    """Le ore con il mezzo fermo stanno fra i mezzi, come nella pagina."""
    return "mezzi" if m.measure == "vehicles" else indicatori.REGISTRO[m.metric_key].gruppo


def nome(m: RepMisura) -> str:
    return MISURE.get((m.metric_key, m.measure), indicatori.REGISTRO[m.metric_key].nome)


def _valore(v: float | None, unita: indicatori.Unita, manca: str = NON_CALCOLABILE) -> Cella:
    simbolo, cifre = _UNITA[unita]
    return manca if v is None else Numero(v, cifre, simbolo)


def _nota(m: RepMisura) -> str:
    """Su che cosa e calcolato, o perche manca."""
    q, pezzi = m.quality, []
    cifre = 2 if m.unit.startswith("euro") else 0 if m.metric_key.startswith("KPI-VIS") else 1
    if m.numerator is not None and m.denominator is not None:
        sotto = numero(m.denominator, cifre if m.unit == "percento" else 0)
        pezzi.append(
            f"{numero(m.numerator, cifre)} su {sotto}" if m.unit == "percento" else f"media su {sotto}"
        )
    if q.status != "complete":
        perche = _PERCHE[q.reason] if q.reason else ""
        if q.status == "partial":
            pezzi.append(f"dato parziale, {q.valid_count} su {q.expected_count}: {perche}")
        else:
            pezzi.append(perche)
    testo = "; ".join(p for p in pezzi if p)
    return testo[:1].upper() + testo[1:]


def _giorni(da: date, a: date) -> str:
    """Tutti e due compresi, come si leggono."""
    return f"dal {da:%d/%m/%Y} al {a - timedelta(days=1):%d/%m/%Y}"


def _manca_sempre(m: RepMisura) -> bool:
    return m.quality.reason == "not_measured" or (
        m.quality.reason == "missing_data" and m.quality.expected_count is None
    )


def _chiave(m: RepMisura) -> tuple[str, indicatori.Misura]:
    return m.metric_key, m.measure


def _nome_parte(p: RepParte) -> str:
    return p.site.name if p.site else _giorni(p.period_start, p.period_end)


def _colonne(e: RepEsito) -> tuple[list[str], Callable[[RepMisura], list[Cella]]]:
    """Le colonne dopo il nome, e come riempirle per una riga."""
    if not e.parts:
        return ["Valore"], lambda m: [_valore(m.value, m.unit)]
    misure = [{_chiave(m): m for m in p.results} for p in e.parts]

    def di(i: int, m: RepMisura) -> Cella:
        x = misure[i].get(_chiave(m))
        return _valore(x.value, m.unit) if x else NON_CONFRONTATO

    diverse = e.parts[0].differences
    if diverse is not None:
        per_chiave = {(d.metric_key, d.measure): d for d in diverse}

        def differenza(m: RepMisura) -> Cella:
            d = per_chiave.get(_chiave(m))
            if d is None:
                return NON_CONFRONTATO
            if d.absolute is None:
                return _DIFFERENZE[d.reason or "missing_value"]
            simbolo, cifre = _UNITA[m.unit]
            return Numero(d.absolute, cifre, "punti" if m.unit == "percento" else simbolo)

        return (
            ["Questo periodo", f"Periodo {_nome_parte(e.parts[0])}", "Differenza"],
            lambda m: [_valore(m.value, m.unit), di(0, m), differenza(m)],
        )
    quante = range(len(e.parts))
    return (
        [*(_nome_parte(p) for p in e.parts), "Tutte insieme"],
        lambda m: [*(di(i, m) for i in quante), _valore(m.value, m.unit)],
    )


def _nel_tempo(e: RepEsito, parti: Sequence[RepParte]) -> bool:
    return bool(parti) and parti[0].site is None and parti[0].differences is None


def _parziali(righe: Sequence[RepMisura], colonne: Sequence[tuple[str, Sequence[RepMisura]]]) -> list[str]:
    """Dove un numero e calcolato solo su una parte dei fatti: nelle tabelle a piu colonne non c'e posto accanto al numero."""
    note = []
    for m in righe:
        dove = [
            f"{titolo} ({x.quality.valid_count} su {x.quality.expected_count})"
            for titolo, misure in colonne
            for x in misure
            if _chiave(x) == _chiave(m) and x.quality.status == "partial"
        ]
        if dove:
            altri = f" e altri {len(dove) - 12}" if len(dove) > 12 else ""
            note.append(f"Dato parziale per «{nome(m)}»: {', '.join(dove[:12])}{altri}.")
    return note


def _tabelle(e: RepEsito) -> list[Tabella]:
    viste = [m for m in e.results if not _manca_sempre(m) and m.quality.reason != "filter_not_supported"]
    parti = e.parts or []
    if _nel_tempo(e, parti):  # un indicatore per tabella, una riga per pezzo
        tabelle = []
        for g, titolo in GRUPPI.items():
            righe = [m for m in viste if gruppo(m) == g and m.metric_key in indicatori.CONFRONTABILI]
            if not righe:
                continue
            corpo: list[list[Cella]] = []
            for p in parti:
                sue = {_chiave(m): m for m in p.results}
                stato = {"concluso": "", "in_corso": " (non finito)", "futuro": " (non cominciato)"}
                corpo.append(
                    [_nome_parte(p) + stato[p.period_state], *(_valore(x.value if (x := sue.get(_chiave(m))) else None, m.unit) for m in righe)]
                )  # fmt: skip
            corpo.append(["Tutto il periodo", *(_valore(m.value, m.unit) for m in righe)])
            colonne = [*((_nome_parte(p), p.results) for p in parti), ("tutto il periodo", e.results)]
            tabelle.append(
                Tabella(titolo, ["Periodo", *(nome(m) for m in righe)], corpo, _parziali(righe, colonne))
            )
        return tabelle
    intestazioni, celle = _colonne(e)
    tabelle = []
    for g, titolo in GRUPPI.items():
        del_gruppo = [m for m in viste if gruppo(m) == g]
        if del_gruppo and parti:
            tutto = "questo periodo" if parti[0].differences is not None else "tutte insieme"
            colonne = [*((_nome_parte(p), p.results) for p in parti), (tutto, e.results)]
            t = Tabella(
                titolo,
                ["Indicatore", *intestazioni],
                [[nome(m), *celle(m)] for m in del_gruppo],
                _parziali(del_gruppo, colonne),
            )
        elif del_gruppo:
            t = Tabella(
                titolo,
                ["Indicatore", "Su che cosa è calcolato", *intestazioni],
                [[nome(m), _nota(m), *celle(m)] for m in del_gruppo],
                larghe=2,
            )
        else:
            t = None
        if t is not None:
            tabelle.append(t)
        if g == "esiti" and e.reasons:
            tabelle.append(_motivi(e.reasons))
        if g == "operatori" and e.qualifications:
            tabelle.append(_qualifiche(e.qualifications))
        if g == "margini" and e.services:
            tabelle.append(_prestazioni(e.services))
    return tabelle


def motivo(esito: str, codice: str) -> str:
    return (MOTIVI_ANNULLA if esito == "annullata" else MOTIVI).get(codice, "Motivo non indicato")


def _motivi(righe: Sequence[object]) -> Tabella:
    from hcm_backend.statistiche import RepMotivo

    corpo: list[list[Cella]] = [
        [ESITI[r.outcome], motivo(r.outcome, r.reason_code), Numero(r.count), Numero(r.share, 1, "%")]
        for r in righe
        if isinstance(r, RepMotivo)
    ]
    return Tabella("Perché le visite non sono state completate", ["Esito", "Motivo", "Visite", "Parte di quell'esito"], corpo)  # fmt: skip


def _qualifiche(righe: Sequence[indicatori.RepQualifica]) -> Tabella:
    def cella(q: indicatori.RepQualifica, campo: indicatori.Nascosto, unita: indicatori.Unita) -> Cella:
        return _valore(getattr(q, campo), unita, NON_MOSTRATO if campo in q.hidden else NON_CALCOLABILE)

    corpo: list[list[Cella]] = [
        [
            q.name, Numero(q.people), cella(q, "available_hours", "ore"), cella(q, "saturation", "percento"),
            cella(q, "planned_service_hours", "ore"), cella(q, "actual_service_hours", "ore"),
        ]
        for q in righe
    ]  # fmt: skip
    note = [indicatori.REGISTRO_QUALIFICHE.definizione]
    parziali = [q for q in righe if q.actual_quality.status != "complete"]
    if parziali:
        note.append(f"Ore di visita svolte: dato parziale per {', '.join(f'{q.name} ({q.actual_quality.valid_count} visite su {q.actual_quality.expected_count})' for q in parziali)}.")  # fmt: skip
    if any(q.hidden for q in righe):
        note.append("«Non mostrato»: il numero riguarda una persona sola, o permetterebbe di ricavare quello di una persona sola.")  # fmt: skip
    return Tabella(
        "Operatori per qualifica",
        ["Qualifica", "Persone", "Ore lavorabili", "Parte impegnata", "Ore di visita previste", "Ore di visita svolte"],
        corpo,
        note,
    )  # fmt: skip


def _prestazioni(righe: Sequence[indicatori.RepPrestazione]) -> Tabella:
    corpo: list[list[Cella]] = [
        [
            p.name, Numero(p.completed), _valore(p.mean_cost, "euro"), _valore(p.revenue, "euro"), _valore(p.margin, "euro"),
            _valore(p.margin_rate, "percento"), _valore(p.unproductive_cost, "euro") if p.unproductive else "Nessuna",
        ]
        for p in righe
    ]  # fmt: skip
    note = [indicatori.REGISTRO_PRESTAZIONI.definizione]
    for p in righe:
        conosciuti = (("costo", p.cost_count), ("ricavo", p.revenue_count), ("margine", p.margin_count))
        parziali = [f"{k} su {n} visite" for k, n in conosciuti if 0 < n < p.completed]
        if 0 < p.unproductive_count < p.unproductive:
            parziali.append(f"visite non riuscite: {p.unproductive_count} su {p.unproductive}")
        if parziali:
            note.append(f"{p.name}, {p.completed} visite completate: {', '.join(parziali)}.")
    return Tabella(
        "Per prestazione",
        ["Prestazione", "Visite completate", "Costo medio", "Ricavo", "Margine", "Margine in percentuale", "Costo delle visite non riuscite"],
        corpo,
        note,
    )  # fmt: skip


DETTAGLIO = (
    "Primo giorno", "Ultimo giorno", "Sede", "Gruppo", "Codice", "Misura", "Indicatore", "Voce", "Valore", "Unità", "Numeratore", "Denominatore", "Base",
    "Qualità", "Fatti usati", "Fatti attesi", "Motivo", "Dati aggiornati al", "Versione", "Stato del periodo", "Filtri",
)  # fmt: skip


def _perche_prestazione(campo: str, valore: float | None, usati: int, attesi: int) -> str:
    if usati < attesi:
        return "mancano delle tariffe" if campo == "revenue" else "mancano delle tariffe, o i tempi o i chilometri di alcuni giri"  # fmt: skip
    if valore is not None:
        return ""
    return "il ricavo è zero" if campo == "margin_rate" and attesi else _PERCHE["zero_denominator"]


def _dettaglio(e: RepEsito, letti: str, filtri: str) -> Tabella:
    """Una riga per ogni numero, comprese le parti di un confronto: i metadati stanno nelle colonne. Un valore che manca e vuoto."""
    righe: list[list[Cella]] = []
    tutte = ", ".join(s.name for s in e.sites)

    def n(v: float | None, cifre: int = 2) -> Cella:
        return None if v is None else Numero(v, cifre)

    def metti(da: date, a: date, stato: str, sede: str, misure: Sequence[RepMisura]) -> None:
        for m in misure:
            v, q = indicatori.REGISTRO[m.metric_key], m.quality
            righe.append(
                [
                    f"{da:%d/%m/%Y}", f"{a - timedelta(days=1):%d/%m/%Y}", sede, GRUPPI[gruppo(m)], m.metric_key, m.measure, nome(m), "",
                    n(m.value, _UNITA[m.unit][1]), _NOME_UNITA.get(m.unit, m.unit), n(m.numerator), n(m.denominator), _BASI[v.base],
                    _QUALITA[q.status], n(q.valid_count, 0), n(q.expected_count, 0), _PERCHE[q.reason] if q.reason else "", letti, e.metric_version, _STATO[stato], filtri,
                ]
            )  # fmt: skip

    def elenco(chiave: str, voce: str, misura: str, valore: float | None, unita: str, perche: str = "", usati: int | None = None, attesi: int | None = None) -> None:  # fmt: skip
        v = indicatori.ELENCHI[chiave]
        qualita = "non disponibile" if valore is None else "parziale" if usati is not None and attesi is not None and usati < attesi else "completo"  # fmt: skip
        righe.append(
            [
                f"{e.period_start:%d/%m/%Y}", f"{e.period_end - timedelta(days=1):%d/%m/%Y}", tutte, GRUPPI[v.gruppo], chiave, misura, v.nome, voce,
                n(valore), unita, None, None, _BASI[v.base], qualita, n(usati, 0), n(attesi, 0), perche, letti, e.metric_version, _STATO[e.period_state], filtri,
            ]
        )  # fmt: skip

    metti(e.period_start, e.period_end, e.period_state, tutte, e.results)
    for r in e.reasons or []:
        voce = f"{ESITI[r.outcome]}: {motivo(r.outcome, r.reason_code)}"
        elenco(indicatori.MOTIVI, voce, "count", r.count, "visite")
        elenco(indicatori.MOTIVI, voce, "share", r.share, "percento")
    for q in e.qualifications or []:
        elenco(indicatori.QUALIFICHE, q.name, "people", q.people, "persone")
        campi: tuple[tuple[indicatori.Nascosto, str], ...] = (
            ("available_hours", "ore per persona"), ("saturation", "percento"), ("planned_service_hours", "ore per persona"), ("actual_service_hours", "ore per persona"),
        )  # fmt: skip
        for campo, unita in campi:
            sole = "non mostrato: riguarda una persona sola" if campo in q.hidden else ""
            k = q.actual_quality if campo == "actual_service_hours" else None
            perche = sole or (
                _PERCHE[k.reason]
                if k and k.reason
                else ""
                if k or getattr(q, campo) is not None
                else _PERCHE["zero_denominator"]
            )
            elenco(indicatori.QUALIFICHE, q.name, campo, getattr(q, campo), unita, perche, k.valid_count if k else None, k.expected_count if k else None)  # fmt: skip
    for p in e.services or []:
        elenco(indicatori.PRESTAZIONI, p.name, "completed", p.completed, "visite")
        for campo_p, unita, quanti, su in (
            ("cost", "euro", p.cost_count, p.completed), ("mean_cost", "euro a visita", p.cost_count, p.completed), ("revenue", "euro", p.revenue_count, p.completed),
            ("margin", "euro", p.margin_count, p.completed), ("margin_rate", "percento", p.margin_count, p.completed),
            ("unproductive", "visite", p.unproductive, p.unproductive), ("unproductive_cost", "euro", p.unproductive_count, p.unproductive),
        ):  # fmt: skip
            elenco(
                indicatori.PRESTAZIONI,
                p.name,
                campo_p,
                getattr(p, campo_p),
                unita,
                _perche_prestazione(campo_p, getattr(p, campo_p), quanti, su),
                quanti,
                su,
            )
    for parte in e.parts or []:
        metti(
            parte.period_start,
            parte.period_end,
            parte.period_state,
            parte.site.name if parte.site else tutte,
            parte.results,
        )
        for d in parte.differences or []:
            v = indicatori.REGISTRO[d.metric_key]
            m = next(x for x in e.results if _chiave(x) == (d.metric_key, d.measure))
            unita = "punti percentuali" if m.unit == "percento" else _NOME_UNITA.get(m.unit, m.unit)
            righe.append(
                [
                    f"{e.period_start:%d/%m/%Y}", f"{e.period_end - timedelta(days=1):%d/%m/%Y}", tutte, GRUPPI[gruppo(m)], d.metric_key, d.measure, nome(m),
                    f"Differenza con il periodo {_giorni(parte.period_start, parte.period_end)}", n(d.absolute), unita, None, None, _BASI[v.base],
                    "completo" if d.absolute is not None else "non disponibile", None, None, _DIFFERENZE[d.reason] if d.reason else "", letti, e.metric_version, _STATO[e.period_state], filtri,
                ]
            )  # fmt: skip
    return Tabella("Dettaglio", DETTAGLIO, righe)


def _tariffe(e: RepEsito) -> str:
    mancanti = [*(e.missing_rates or []), *(t for p in e.parts or [] for t in p.missing_rates or [])]
    voci = dict.fromkeys(_TARIFFE[t.kind] + (f" di {t.name}" if t.name else "") for t in mancanti)
    return f"Tariffe che mancano, per tutto il periodo o in parte: {', '.join(voci)}." if voci else ""


def documento(e: RepEsito, titolo: str | None, prestazione: str | None, fuso: str) -> Documento:
    """`prestazione`: il nome di quella del filtro. `fuso`: in che ora scrivere quando sono stati letti i dati."""
    ora: datetime = e.data_as_of.astimezone(ZoneInfo(fuso))
    letti = f"{ora:%d/%m/%Y %H:%M}"
    f = e.filters
    filtri = [
        f"prestazione {prestazione}" if prestazione else "",
        f"priorità {f.priority}" if f.priority else "",
        f"solo richieste {'singole' if f.kind == 'singola' else 'ricorrenti'}" if f.kind else "",
    ]
    quali = ", ".join(x for x in filtri if x) or "nessuno"
    dati = [
        ("Periodo", _giorni(e.period_start, e.period_end)),
        ("Sede" if len(e.sites) == 1 else "Sedi", ", ".join(s.name for s in e.sites)),
        ("Filtri", quali),
        ("Dati aggiornati al", letti),
        ("Versione del metodo di calcolo", e.metric_version),
    ]
    if e.parts and e.parts[0].differences is not None:
        p = e.parts[0]
        quanto = (
            f"{(p.period_end - p.period_start).days} giorni contro {(e.period_end - e.period_start).days}"
        )
        dati.insert(1, ("Confronto con il periodo", f"{_giorni(p.period_start, p.period_end)} ({quanto})"))
    usati = {m.metric_key for m in e.results}
    usati |= {k for k, righe in ((indicatori.MOTIVI, e.reasons), (indicatori.QUALIFICHE, e.qualifications), (indicatori.PRESTAZIONI, e.services)) if righe is not None}  # fmt: skip
    stimati = usati & indicatori.ECONOMIA
    mai = [nome(m) for m in e.results if _manca_sempre(m)]
    senza = any(m.quality.reason == "filter_not_supported" for m in e.results)
    avvisi = [
        _STATI[e.period_state],
        "I costi sono stime: il piano confermato per le tariffe inserite. Non sono paghe, fatture o contabilità." if stimati else "",
        _tariffe(e),
        "I numeri che non dipendono dai filtri scelti non ci sono." if senza else "",
        f"Il programma non può ancora calcolare: {', '.join(x[:1].lower() + x[1:] for x in mai)}." if mai else "",
    ]  # fmt: skip
    registro = {**indicatori.REGISTRO, **indicatori.ELENCHI}
    definizioni = Tabella(
        "Che cosa vuol dire ogni indicatore",
        ["Indicatore", "Definizione", "Codice", "Base"],
        [[v.nome, v.definizione, k, _BASI[v.base]] for k, v in registro.items() if k in usati],
        larghe=2,
    )
    return Documento(
        titolo or "Statistiche",
        dati,
        [a for a in avvisi if a],
        _tabelle(e),
        _dettaglio(e, letti, quali),
        definizioni,
        ora,
    )
