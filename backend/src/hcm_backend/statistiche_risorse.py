"""Lettura dei fatti su operatori, mezzi e viaggi per le statistiche (W-REP-003, W-REP-004; REQ-REP-003, REQ-REP-004; HCM-11 §6, §7,
§8.2; STAT-008...010; DEC-195...197; DoR M10 §5). Solo l'istruzione SQL: accesso, sedi, limiti e rotta stanno in `statistiche.py`, nomi e
calcoli in `indicatori.py`.

- Una sola istruzione: tutti i numeri su operatori, mezzi e viaggi di una risposta vedono gli stessi fatti.
- Disponibilita D di una persona in una sede: turni in vigore (i segmenti `lavoro`, gia senza pause) nel tempo in cui lavora per quella
  sede, meno assenze e periodi da non attivo. Impegno I: giri confermati in vigore, dalla partenza al rientro. I dentro D e I fuori D
  restano distinti (CON-03): un'assenza dopo la conferma non cancella l'impegno.
- Un mezzo con due persone occupa il mezzo una volta; una persona con due qualifiche vale una persona nel totale.
- Un giro ricomposto senza tempi di viaggio non ha tratte scritte; uno riscritto con la squadra per strada non ha quelle della deviazione
  verso la visita tolta (DEC-154); un rientro accorciato per stare nell'impegno di prima dura meno dei suoi minuti. Restano fuori da viaggi e attese e si contano fra i mancanti.
- I chilometri sono quelli salvati con la tratta quando il giro e stato confermato: nessuna chiamata, nessuna distanza ricavata dai minuti.
- Le tratte si attribuiscono al giorno in cui si parte; i tempi si tagliano ai confini del periodo.
"""

# ruff: noqa: E501, S608 (SQL; solo frammenti costanti, ogni valore e un parametro)
from __future__ import annotations

from sqlalchemy import text


def _durata(intervalli: str) -> str:
    """Secondi coperti da un insieme di intervalli."""
    return f"(SELECT COALESCE(sum(extract(epoch FROM upper(z) - lower(z))), 0) FROM unnest({intervalli}) z)"


def _secondi(intervallo: str) -> str:
    """Secondi di un intervallo solo; vuoto = zero."""
    return f"COALESCE(extract(epoch FROM upper({intervallo}) - lower({intervallo})), 0)"


def _non_attivo(tabella: str, risorsa: str) -> str:
    """Quando la risorsa `k` non era attiva, dai cambi di stato registrati."""
    return f"""COALESCE((SELECT range_agg(tstzrange(s.da, s.a)) FROM (
        SELECT e.status_after, e.created_at AS da, lead(e.created_at) OVER (ORDER BY e.created_at, e.id) AS a
        FROM {tabella} e WHERE e.tenant_id = :t AND e.{risorsa} = k.{risorsa} AND e.status_after IS NOT NULL
    ) s WHERE s.status_after = 'non_attivo' AND (s.a IS NULL OR s.a > s.da)), '{{}}')"""


CONTA = text(
    f"""
WITH ambito AS (
    SELECT x.*, tstzrange(x.da, x.a) AS periodo
    FROM unnest(CAST(:sedi AS uuid[]), CAST(:da AS timestamptz[]), CAST(:a AS timestamptz[]), CAST(:fusi AS text[])) AS x(site_id, da, a, fuso)
),
-- turni in vigore, tagliati al periodo
turni AS (
    SELECT r.site_id, r.operator_id, range_agg(s.period * x.periodo) AS ore
    FROM ambito x
    JOIN shift_revision r ON r.tenant_id = :t AND r.site_id = x.site_id AND r.superseded_at IS NULL
        AND r.service_date >= CAST(:g0 AS date) - 1 AND r.service_date <= CAST(:g1 AS date)
    JOIN shift_segment s ON s.tenant_id = r.tenant_id AND s.shift_revision_id = r.id AND s.kind = 'lavoro' AND s.period && x.periodo
    GROUP BY r.site_id, r.operator_id
),
persone AS MATERIALIZED (
    SELECT k.site_id, k.operator_id, k.ore
        * (CASE WHEN o.main_site_id = k.site_id THEN tstzmultirange(tstzrange(NULL, NULL)) - f.ovunque ELSE '{{}}' END + f.qui)
        - COALESCE((SELECT range_agg(u.period) FROM operator_unavailability u
            WHERE u.tenant_id = :t AND u.operator_id = k.operator_id AND u.cancelled_at IS NULL), '{{}}')
        - {_non_attivo("operator_event", "operator_id")} AS libere
    FROM turni k
    JOIN operator o ON o.tenant_id = :t AND o.id = k.operator_id
    CROSS JOIN LATERAL (
        SELECT COALESCE(range_agg(a.period), '{{}}') AS ovunque,
            COALESCE(range_agg(a.period) FILTER (WHERE a.destination_site_id = k.site_id), '{{}}') AS qui
        FROM operator_site_assignment a WHERE a.tenant_id = :t AND a.operator_id = k.operator_id AND a.cancelled_at IS NULL
    ) f
),
capacita AS (
    SELECT count(DISTINCT operator_id) FILTER (WHERE s > 0) AS operatori, COALESCE(sum(s), 0) AS s_disponibili
    FROM (SELECT operator_id, {_durata("libere")} AS s FROM persone) d
),
-- il database vieta due impegni attivi della stessa persona insieme: le durate si possono sommare
impegni AS MATERIALIZED (
    SELECT c.route_block_id, c.operator_id, c.occupied_range * x.periodo AS quando, COALESCE(d.libere, '{{}}') AS libere, x.fuso
    FROM ambito x
    JOIN operator_commitment c ON c.tenant_id = :t AND c.site_id = x.site_id AND c.active AND c.occupied_range && x.periodo
    LEFT JOIN persone d ON d.site_id = c.site_id AND d.operator_id = c.operator_id
),
impegno AS (
    SELECT COALESCE(sum({_secondi("quando")}), 0) AS s_impegnate,
        COALESCE(sum({_durata("tstzmultirange(quando) * libere")}), 0) AS s_impegnate_dentro
    FROM impegni
),
usi AS (
    SELECT c.route_block_id, k.vehicle_id, c.site_id, c.occupied_range * x.periodo AS quando, x.periodo, x.da, x.a,
        COALESCE((SELECT range_agg(u.period) FROM vehicle_unavailability u
            WHERE u.tenant_id = :t AND u.vehicle_id = k.vehicle_id AND u.cancelled_at IS NULL), '{{}}')
        + {_non_attivo("vehicle_event", "vehicle_id")} AS fermo
    FROM ambito x
    JOIN vehicle_commitment c ON c.tenant_id = :t AND c.site_id = x.site_id AND c.active AND c.occupied_range && x.periodo
    CROSS JOIN LATERAL (SELECT c.vehicle_id) k
),
mezzi AS (
    SELECT count(DISTINCT vehicle_id) AS mezzi_usati, COALESCE(sum({_secondi("quando")}), 0) AS s_mezzi,
        COALESCE(sum({_durata("tstzmultirange(quando) * fermo")}), 0) AS s_mezzi_fermi
    FROM usi
),
giri AS MATERIALIZED (
    SELECT z.*, z.scritte = z.attese AND z.senza_deviazioni AS completo FROM (
    SELECT u.route_block_id AS id, u.site_id, u.periodo, u.da, u.a, b.planned_return, NOT b.rewritten_en_route AS senza_deviazioni,
        (SELECT count(*) FROM route_block_member m WHERE m.tenant_id = :t AND m.route_block_id = b.id) AS persone,
        (SELECT count(*) - 1 FROM route_stop f WHERE f.tenant_id = :t AND f.route_block_id = b.id) AS attese,
        (SELECT count(*) FROM route_leg l WHERE l.tenant_id = :t AND l.route_block_id = b.id
            AND l.planned_arrival - l.planned_departure >= make_interval(secs => l.nominal_travel_s + l.buffer_s)) AS scritte
    FROM usi u JOIN route_block b ON b.tenant_id = :t AND b.id = u.route_block_id
    ) z
),
-- un rientro a mezzanotte in punto chiude il giorno che finisce
uscite AS (
    SELECT count(*) AS giri, count(*) FILTER (WHERE completo) AS giri_con_tempi,
        count(*) FILTER (WHERE planned_return <= a) AS rientri,
        COALESCE(sum(attese) FILTER (WHERE NOT completo), 0) AS tratte_mancanti
    FROM giri
),
-- la prima tratta comprende la preparazione del mezzo, che non e viaggio: si conta all'indietro dall'arrivo
tratte AS (
    SELECT g.persone, l.planned_distance_m AS metri, v.partenza >= g.da AND v.partenza < g.a AS parte_qui,
        {_secondi("tstzrange(v.partenza, v.arrivo) * g.periodo")} AS viaggio,
        {_secondi("tstzrange(v.arrivo, l.planned_arrival) * g.periodo")} AS margine
    FROM giri g JOIN route_leg l ON l.tenant_id = :t AND l.route_block_id = g.id
    CROSS JOIN LATERAL (SELECT l.planned_arrival - make_interval(secs => l.buffer_s) AS arrivo,
        l.planned_arrival - make_interval(secs => l.buffer_s + l.nominal_travel_s) AS partenza) v
    WHERE g.completo
),
strada AS (
    SELECT COALESCE(sum(metri) FILTER (WHERE parte_qui), 0) AS metri, count(*) FILTER (WHERE parte_qui) AS tratte,
        count(metri) FILTER (WHERE parte_qui) AS tratte_con_metri, COALESCE(sum(viaggio), 0) AS s_viaggio,
        COALESCE(sum(margine), 0) AS s_margine, COALESCE(sum(viaggio * persone), 0) AS s_viaggio_persone
    FROM tratte
),
pause AS MATERIALIZED (
    SELECT r.site_id, r.operator_id, range_agg(s.period) AS ore
    FROM shift_revision r JOIN shift_segment s ON s.tenant_id = r.tenant_id AND s.shift_revision_id = r.id AND s.kind = 'pausa'
    WHERE r.tenant_id = :t AND r.superseded_at IS NULL AND r.service_date >= CAST(:g0 AS date) - 1 AND r.service_date <= CAST(:g1 AS date)
    GROUP BY r.site_id, r.operator_id
),
soste AS (
    SELECT COALESCE(sum({
        _durata(
            "tstzmultirange(tstzrange(f.planned_arrival, f.planned_start) * g.periodo) - COALESCE(p.ore, '{}')"
        )
    }), 0) AS s_attesa_persone
    FROM giri g
    JOIN route_stop f ON f.tenant_id = :t AND f.route_block_id = g.id AND f.kind = 'visita' AND f.planned_arrival < f.planned_start
    JOIN route_block_member m ON m.tenant_id = :t AND m.route_block_id = g.id
    LEFT JOIN pause p ON p.operator_id = m.operator_id AND p.site_id = g.site_id
    WHERE g.completo
),
-- una riga per persona e posto coperto
servizio AS MATERIALIZED (
    SELECT a.visit_id, a.route_block_id, a.operator_id, p.qualification_id, g.completo AS con_tempi,
        {_secondi("tstzrange(f.planned_start, f.planned_departure) * g.periodo")} AS s,
        extract(epoch FROM f.planned_departure - f.planned_start) AS peso
    FROM giri g
    JOIN route_stop f ON f.tenant_id = :t AND f.route_block_id = g.id AND f.kind = 'visita'
    JOIN visit_role_assignment a ON a.tenant_id = :t AND a.visit_schedule_revision_id = f.visit_schedule_revision_id
    JOIN occurrence_role_slot p ON p.tenant_id = :t AND p.id = a.occurrence_role_slot_id
),
-- visite con un servizio previsto nel periodo o svolte nel periodo. Chi ha lavorato si sa solo con un posto solo (TBD-STAT-02)
svolte AS MATERIALIZED (
    SELECT v.id, q.qualification_id, q.operator_id, q.posti, e.state,
        CASE WHEN e.ended_at > e.started_at THEN {
        _secondi("tstzrange(e.started_at, e.ended_at) * x.periodo")
    } ELSE 0 END AS s,
        COALESCE(e.state = 'non_eseguita' OR (e.ended_at IS NOT NULL AND e.state IN ('completata', 'interrotta') AND q.posti = 1), false) AS nota
    FROM ambito x
    JOIN visit v ON v.tenant_id = :t AND v.site_id = x.site_id AND v.lifecycle_state = 'confermata'
    LEFT JOIN visit_execution e ON e.tenant_id = v.tenant_id AND e.visit_id = v.id AND e.active
    CROSS JOIN LATERAL (
        SELECT count(*) AS posti, (array_agg(p.qualification_id))[1] AS qualification_id, (array_agg(a.operator_id))[1] AS operator_id
        FROM visit_role_assignment a JOIN occurrence_role_slot p ON p.tenant_id = a.tenant_id AND p.id = a.occurrence_role_slot_id
        WHERE a.tenant_id = v.tenant_id AND a.visit_schedule_revision_id = v.current_schedule_revision_id
    ) q
    WHERE v.id IN (SELECT visit_id FROM servizio WHERE s > 0) OR (e.started_at < x.a AND e.ended_at > x.da)
),
carico AS (
    SELECT COALESCE((SELECT sum(s) FROM servizio), 0) AS s_servizio, COALESCE((SELECT sum(s) FROM servizio WHERE con_tempi), 0) AS s_servizio_con_tempi,
        count(*) AS visite_servizio, count(*) FILTER (WHERE nota) AS visite_note,
        count(*) FILTER (WHERE NOT nota AND state IN ('completata', 'interrotta')) AS visite_in_piu,
        COALESCE(sum(s) FILTER (WHERE nota), 0) AS s_svolto
    FROM svolte
),
-- viaggi e attese di un giro si dividono fra le qualifiche dei posti coperti, in proporzione alla durata (HCM-11 §8.2)
quote AS (
    SELECT route_block_id, operator_id, qualification_id, sum(peso) / sum(sum(peso)) OVER (PARTITION BY route_block_id, operator_id) AS quota
    FROM servizio GROUP BY route_block_id, operator_id, qualification_id HAVING sum(peso) > 0
),
possedute AS (
    SELECT k.operator_id, k.qualification_id, x.fuso,
        range_agg(tstzrange(CAST(k.valid_from AS timestamp) AT TIME ZONE x.fuso, CAST(k.valid_to AS timestamp) AT TIME ZONE x.fuso)) AS quando
    FROM (SELECT DISTINCT fuso FROM ambito) x CROSS JOIN operator_qualification k
    WHERE k.tenant_id = :t AND (k.valid_to IS NULL OR k.valid_to > k.valid_from)
    GROUP BY k.operator_id, k.qualification_id, x.fuso
),
-- una riga per persona e qualifica; le qualifiche si sovrappongono, quindi queste ore non si sommano fra loro
per_persona AS (
    SELECT h.qualification_id, d.operator_id, {
        _durata("d.libere * h.quando")
    } AS disponibili, 0 AS impegnate, 0 AS previsto, 0 AS svolto
    FROM persone d JOIN ambito x ON x.site_id = d.site_id JOIN possedute h ON h.operator_id = d.operator_id AND h.fuso = x.fuso
    UNION ALL
    SELECT q.qualification_id, i.operator_id, 0, q.quota * {
        _durata("tstzmultirange(i.quando) * i.libere * h.quando")
    }, 0, 0
    FROM impegni i JOIN quote q ON q.route_block_id = i.route_block_id AND q.operator_id = i.operator_id
    JOIN possedute h ON h.operator_id = i.operator_id AND h.qualification_id = q.qualification_id AND h.fuso = i.fuso
    UNION ALL
    SELECT qualification_id, operator_id, 0, 0, s, 0 FROM servizio
    UNION ALL
    SELECT qualification_id, operator_id, 0, 0, 0, s FROM svolte WHERE nota AND posti = 1
),
note AS MATERIALIZED (
    SELECT p.qualification_id, count(DISTINCT v.id) AS visite, count(DISTINCT v.id) FILTER (WHERE v.nota) AS note,
        count(DISTINCT v.id) FILTER (WHERE NOT v.nota AND v.state IN ('completata', 'interrotta')) AS in_piu FROM svolte v
    JOIN visit w ON w.tenant_id = :t AND w.id = v.id
    JOIN visit_role_assignment a ON a.tenant_id = :t AND a.visit_schedule_revision_id = w.current_schedule_revision_id
    JOIN occurrence_role_slot p ON p.tenant_id = :t AND p.id = a.occurrence_role_slot_id
    GROUP BY p.qualification_id
),
qualifiche AS (
    SELECT p.qualification_id, n.label, count(DISTINCT p.operator_id) FILTER (WHERE p.disponibili > 0 OR p.previsto > 0 OR p.svolto > 0) AS persone, sum(p.disponibili) AS disponibili, sum(p.impegnate) AS impegnate,
        sum(p.previsto) AS previsto, sum(p.svolto) AS svolto,
        -- quante persone ci sono dietro ogni numero: con una sola non si mostra
        jsonb_build_array(count(DISTINCT p.operator_id) FILTER (WHERE p.disponibili > 0), count(DISTINCT p.operator_id) FILTER (WHERE p.impegnate > 0),
            count(DISTINCT p.operator_id) FILTER (WHERE p.previsto > 0), count(DISTINCT p.operator_id) FILTER (WHERE p.svolto > 0)) AS dietro,
        COALESCE((SELECT jsonb_build_array(g.note, g.visite, g.in_piu) FROM note g WHERE g.qualification_id = p.qualification_id), '[0, 0, 0]') AS visite
    FROM per_persona p JOIN qualification n ON n.tenant_id = :t AND n.id = p.qualification_id
    GROUP BY p.qualification_id, n.label HAVING sum(p.disponibili + p.previsto + p.svolto) > 0
)
SELECT c.*, i.*, m.*, u.*, s.*, w.*, k.*,
    (SELECT COALESCE(jsonb_agg(jsonb_build_array(label, persone, disponibili, impegnate, previsto, svolto, visite, dietro) ORDER BY label, qualification_id), '[]')
        FROM qualifiche) AS qualifiche
FROM capacita c CROSS JOIN impegno i CROSS JOIN mezzi m CROSS JOIN uscite u CROSS JOIN strada s CROSS JOIN soste w CROSS JOIN carico k
"""
)

__all__ = ["CONTA"]
