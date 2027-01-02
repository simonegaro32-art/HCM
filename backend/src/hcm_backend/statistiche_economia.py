"""Lettura di costi e ricavi stimati per le statistiche (W-REP-005; REQ-REP-005, KPI-LOG-10; HCM-11 §8; DEC-198...200; DoR M10 §6).
Solo l'istruzione SQL: accesso, sedi, limiti e rotta stanno in `statistiche.py`, nomi e calcoli in `indicatori.py`.

- Quantita del piano confermato (ore di visita, viaggio, attesa, chilometri) per la tariffa valida in quel momento. Viaggi e attese veri
  non si misurano, quindi nessun costo effettivo (HCM-11 §8.1). Il margine di sicurezza sui viaggi sta a parte.
- Tariffa di un'ora: quella della persona, altrimenti quella della qualifica del posto coperto. I giorni in cui una tariffa cambia
  dividono il tempo in tratti (`tempi`): ogni pezzo di giro usa la tariffa del suo tratto, nel calendario della sua sede.
- Viaggi e attese di una persona si dividono fra le sue visite del giro in proporzione alla durata; i chilometri fra le visite del giro,
  una volta per mezzo. Cio che non ha una visita a cui andare resta «non attribuito»: il costo non sparisce (HCM-11 §8.2).
- Due prospetti distinti. Il periodo: cio che e successo fra i suoi confini, tagliato. Le visite: tutto il costo di quelle con orario
  concordato nel periodo. Non si sommano fra loro.
- Una tariffa o una distanza che manca non vale zero: il giro o la visita resta fuori dal totale, e si conta quanti sono.
"""

# ruff: noqa: E501, S608 (SQL; solo frammenti costanti, ogni valore e un parametro)
from __future__ import annotations

from sqlalchemy import text

from hcm_backend.statistiche_filtri import filtri


def _ore(intervallo: str) -> str:
    return f"COALESCE(extract(epoch FROM upper({intervallo}) - lower({intervallo})), 0) / 3600"


def _molte(chiave: str) -> str:
    """Non aggiunge e non toglie righe: dice al database che qui saranno molte. Senza, ne prevede una o quattro e poi confronta ogni riga con
    ogni altra: un anno di giri superava i 15 secondi."""
    return f"CROSS JOIN LATERAL generate_series(1, CASE WHEN {chiave} IS NULL THEN 0 ELSE 1 END)"


CONTA = text(
    f"""
WITH ambito AS (
    SELECT x.*, tstzrange(x.da, x.a) AS periodo
    FROM unnest(CAST(:sedi AS uuid[]), CAST(:da AS timestamptz[]), CAST(:a AS timestamptz[]), CAST(:fusi AS text[])) AS x(site_id, da, a, fuso)
),
tratti AS (
    SELECT dal, lead(dal) OVER (ORDER BY dal) AS al FROM (
        SELECT CAST('-infinity' AS date) AS dal
        UNION SELECT effective_from FROM economic_rate_revision WHERE tenant_id = :t AND superseded_at IS NULL AND effective_from <= CAST(:g1 AS date) + 2
    ) d
),
tempi AS MATERIALIZED (
    SELECT f.fuso, t.dal, tstzrange(CAST(t.dal AS timestamp) AT TIME ZONE f.fuso, CAST(t.al AS timestamp) AT TIME ZONE f.fuso) AS quando
    FROM (SELECT DISTINCT fuso FROM ambito) f CROSS JOIN tratti t
),
-- la tariffa di ogni voce in ogni tratto: l'ultima cominciata, che puo anche dire «nessuna»
tariffe AS MATERIALIZED (
    SELECT DISTINCT ON (t.dal, r.rate_kind, v.voce) t.dal, r.rate_kind AS tipo, v.voce, r.value AS euro
    FROM tratti t JOIN economic_rate_revision r ON r.tenant_id = :t AND r.superseded_at IS NULL AND r.effective_from <= t.dal
    CROSS JOIN LATERAL (SELECT COALESCE(r.qualification_id, r.operator_id, r.service_id) AS voce) v
    ORDER BY t.dal, r.rate_kind, v.voce, r.effective_from DESC
),
-- un giorno in piu ai bordi: una visita concordata nel periodo puo stare in un giro appena fuori
giri AS MATERIALIZED (
    SELECT z.*, z.scritte = z.attese AND z.senza_deviazioni AS completo FROM (
    SELECT b.id, b.site_id, x.periodo, x.fuso, c.occupied_range && x.periodo AS nel_periodo, NOT b.rewritten_en_route AS senza_deviazioni,
        (SELECT count(*) - 1 FROM route_stop f WHERE f.tenant_id = :t AND f.route_block_id = b.id) AS attese,
        (SELECT count(*) FROM route_leg l WHERE l.tenant_id = :t AND l.route_block_id = b.id
            AND l.planned_arrival - l.planned_departure >= make_interval(secs => l.nominal_travel_s + l.buffer_s)) AS scritte
    FROM ambito x
    JOIN vehicle_commitment c ON c.tenant_id = :t AND c.site_id = x.site_id AND c.active
        AND c.occupied_range && tstzrange(x.da - interval '1 day', x.a + interval '1 day')
    JOIN route_block b ON b.tenant_id = :t AND b.id = c.route_block_id
    ) z
    {_molte("z.id")}
),
-- le visite di ogni giro; a parte, perche `_molte` valga prima di cercare chi le copre: senza, confronta ogni posto con ogni giro
tappe AS MATERIALIZED (
    SELECT g.id AS giro, f.visit_schedule_revision_id AS revisione, f.planned_start, f.planned_departure
    FROM giri g JOIN route_stop f ON f.tenant_id = :t AND f.route_block_id = g.id AND f.kind = 'visita'
    {_molte("f.id")}
),
-- una riga per persona e posto coperto
posti AS MATERIALIZED (
    SELECT f.giro, a.visit_id, a.operator_id, p.qualification_id, tstzrange(f.planned_start, f.planned_departure) AS quando,
        extract(epoch FROM f.planned_departure - f.planned_start) AS peso
    FROM tappe f
    JOIN visit_role_assignment a ON a.tenant_id = :t AND a.visit_schedule_revision_id = f.revisione AND a.route_block_id = f.giro
    JOIN occurrence_role_slot p ON p.tenant_id = :t AND p.id = a.occurrence_role_slot_id
    {_molte("a.id")}
),
quote AS MATERIALIZED (
    SELECT giro, operator_id, visit_id, qualification_id, peso / sum(peso) OVER (PARTITION BY giro, operator_id) AS quota FROM posti WHERE peso > 0
),
quote_mezzo AS MATERIALIZED (
    SELECT giro, visit_id, peso / sum(peso) OVER (PARTITION BY giro) AS quota FROM (SELECT DISTINCT giro, visit_id, peso FROM posti WHERE peso > 0) d
),
-- la prima tratta comprende la preparazione del mezzo, che non e viaggio: si conta all'indietro dall'arrivo
strada AS MATERIALIZED (
    SELECT g.id AS giro, g.periodo, g.fuso, l.planned_distance_m AS metri, l.planned_arrival AS arrivo,
        l.planned_arrival - make_interval(secs => l.buffer_s) AS fine, l.planned_arrival - make_interval(secs => l.buffer_s + l.nominal_travel_s) AS partenza
    FROM giri g JOIN route_leg l ON l.tenant_id = :t AND l.route_block_id = g.id WHERE g.completo
),
-- con il tratto di tariffa in cui la tratta comincia; a parte, perche `_molte` valga prima di dividere i chilometri fra le visite
tratte AS MATERIALIZED (
    SELECT s.giro, s.periodo, s.partenza, s.metri, e.dal FROM strada s JOIN tempi e ON e.fuso = s.fuso AND e.quando @> s.partenza {_molte("s.giro")}
),
pause AS MATERIALIZED (
    SELECT r.site_id, r.operator_id, range_agg(s.period) AS ore
    FROM shift_revision r JOIN shift_segment s ON s.tenant_id = r.tenant_id AND s.shift_revision_id = r.id AND s.kind = 'pausa'
    WHERE r.tenant_id = :t AND r.superseded_at IS NULL AND r.service_date >= CAST(:g0 AS date) - 2 AND r.service_date <= CAST(:g1 AS date) + 1
    GROUP BY r.site_id, r.operator_id
),
pezzi AS (
    SELECT s.giro, m.operator_id, k.tipo, k.quando
    FROM strada s JOIN route_block_member m ON m.tenant_id = :t AND m.route_block_id = s.giro
    CROSS JOIN LATERAL (VALUES ('viaggio', tstzrange(s.partenza, s.fine)), ('margine', tstzrange(s.fine, s.arrivo))) k(tipo, quando)
    UNION ALL
    SELECT g.id, m.operator_id, 'attesa', k.quando
    FROM giri g
    JOIN route_stop f ON f.tenant_id = :t AND f.route_block_id = g.id AND f.kind = 'visita' AND f.planned_arrival < f.planned_start
    JOIN route_block_member m ON m.tenant_id = :t AND m.route_block_id = g.id
    LEFT JOIN pause p ON p.operator_id = m.operator_id AND p.site_id = g.site_id
    CROSS JOIN LATERAL unnest(tstzmultirange(tstzrange(f.planned_arrival, f.planned_start)) - COALESCE(p.ore, '{{}}')) k(quando)
    WHERE g.completo
),
-- prima si sommano le ore per persona e tratto, poi si dividono fra le visite: molte meno righe
comuni AS MATERIALIZED (
    SELECT w.giro, w.operator_id, w.tipo, e.dal, sum({_ore("w.quando * e.quando")}) AS tutto, sum({_ore("w.quando * e.quando * g.periodo")}) AS parte
    FROM pezzi w JOIN giri g ON g.id = w.giro JOIN tempi e ON e.fuso = g.fuso AND e.quando && w.quando
    GROUP BY w.giro, w.operator_id, w.tipo, e.dal
),
-- `tutto`: la quantita intera; `parte`: quella dentro il periodo. Una tratta conta nel giorno in cui si parte (DEC-197)
quantita AS (
    SELECT c.giro, c.tipo, q.visit_id, c.operator_id, q.qualification_id, c.dal, c.tutto * COALESCE(q.quota, 1) AS tutto, c.parte * COALESCE(q.quota, 1) AS parte
    FROM comuni c LEFT JOIN quote q ON q.giro = c.giro AND q.operator_id = c.operator_id
    UNION ALL
    SELECT p.giro, 'servizio', p.visit_id, p.operator_id, p.qualification_id, e.dal, {_ore("p.quando * e.quando")}, {_ore("p.quando * e.quando * g.periodo")}
    FROM posti p JOIN giri g ON g.id = p.giro JOIN tempi e ON e.fuso = g.fuso AND e.quando && p.quando
    UNION ALL
    SELECT s.giro, 'chilometri', q.visit_id, NULL, NULL, s.dal, s.metri * COALESCE(q.quota, 1) / 1000,
        CASE WHEN s.periodo @> s.partenza THEN s.metri * COALESCE(q.quota, 1) / 1000 ELSE 0 END
    FROM tratte s LEFT JOIN quote_mezzo q ON q.giro = s.giro
),
costi AS MATERIALIZED (
    SELECT q.giro, q.tipo, q.visit_id, q.qualification_id,
        CASE WHEN q.tutto = 0 THEN 0 ELSE q.tutto * z.euro END AS tutto, CASE WHEN q.parte = 0 THEN 0 ELSE q.parte * z.euro END AS parte,
        q.tutto > 0 AND z.euro IS NULL AS senza_tariffa, q.parte > 0 AND z.euro IS NULL AS senza_tariffa_parte
    FROM quantita q
    LEFT JOIN tariffe i ON i.dal = q.dal AND i.tipo = 'orario_operatore' AND i.voce = q.operator_id
    LEFT JOIN tariffe u ON u.dal = q.dal AND u.tipo = 'orario_qualifica' AND u.voce = q.qualification_id
    LEFT JOIN tariffe k ON k.dal = q.dal AND k.tipo = 'chilometro' AND q.tipo = 'chilometri'
    CROSS JOIN LATERAL (SELECT CASE WHEN q.tipo = 'chilometri' THEN k.euro ELSE COALESCE(i.euro, u.euro) END AS euro) z
),
-- il periodo, giro per giro
parti AS MATERIALIZED (
    SELECT giro, tipo, sum(parte) AS euro, bool_or(parte IS NULL) AS manca, bool_or(senza_tariffa_parte) AS senza_tariffa FROM costi GROUP BY giro, tipo
),
voci(voce, tipi) AS (VALUES
    ('servizio', ARRAY['servizio']), ('viaggio', ARRAY['viaggio']), ('attesa', ARRAY['attesa']), ('chilometri', ARRAY['chilometri']), ('margine', ARRAY['margine']),
    ('personale', ARRAY['servizio', 'viaggio', 'attesa']), ('logistica', ARRAY['viaggio', 'attesa', 'chilometri']),
    ('totale', ARRAY['servizio', 'viaggio', 'attesa', 'chilometri'])
),
per_giro AS MATERIALIZED (
    SELECT v.voce, g.id, (v.voce = 'servizio' OR g.completo) AND NOT COALESCE(bool_or(p.manca), false) AS noto,
        COALESCE(bool_or(p.senza_tariffa), false) AS senza_tariffa, COALESCE(sum(p.euro), 0) AS euro
    FROM voci v CROSS JOIN giri g LEFT JOIN parti p ON p.giro = g.id AND p.tipo = ANY(v.tipi)
    WHERE g.nel_periodo GROUP BY v.voce, g.id, g.completo
),
periodo AS (
    SELECT voce, jsonb_build_array(count(*) FILTER (WHERE noto), count(*), count(*) FILTER (WHERE senza_tariffa), COALESCE(sum(euro) FILTER (WHERE noto), 0)) AS v
    FROM per_giro GROUP BY voce
),
-- dove va a finire il costo totale: le quattro parti fanno il totale
destinazioni AS (
    SELECT z.dove, sum(c.parte) AS euro
    FROM costi c JOIN per_giro g ON g.id = c.giro AND g.voce = 'totale' AND g.noto
    LEFT JOIN visit v ON v.tenant_id = :t AND v.id = c.visit_id
    LEFT JOIN visit_execution e ON e.tenant_id = :t AND e.visit_id = v.id AND e.active
    CROSS JOIN LATERAL (SELECT CASE WHEN v.id IS NULL THEN 'unattributed' WHEN v.lifecycle_state = 'annullata' OR e.state IN ('interrotta', 'non_eseguita') THEN 'unproductive'
        WHEN e.state = 'completata' THEN 'completed' ELSE 'open' END AS dove) z
    WHERE c.tipo <> 'margine' GROUP BY z.dove
),
-- le visite con orario concordato nel periodo, con tutto il loro costo
visite AS MATERIALIZED (
    SELECT v.id, l.service_id, e.state = 'completata' AS completata, e.started_at, x.fuso
    FROM ambito x
    JOIN visit v ON v.tenant_id = :t AND v.site_id = x.site_id
    JOIN visit_agreement_revision a ON a.tenant_id = v.tenant_id AND a.visit_id = v.id AND a.id = v.current_agreement_id
    JOIN visit_execution e ON e.tenant_id = v.tenant_id AND e.visit_id = v.id AND e.active AND e.state IN ('completata', 'interrotta', 'non_eseguita')
    JOIN occurrence o ON o.tenant_id = v.tenant_id AND o.id = v.occurrence_id
    JOIN service_request r ON r.tenant_id = o.tenant_id AND r.id = o.request_id
    JOIN request_line l ON l.tenant_id = o.tenant_id AND l.id = o.request_line_id
    WHERE v.lifecycle_state = 'confermata' AND a.agreed_start >= x.da AND a.agreed_start < x.a AND {filtri("o.intended_date")}
),
costo_visita AS MATERIALIZED (
    SELECT c.visit_id, bool_or(c.senza_tariffa) AS senza_tariffa, bool_or(c.senza_tariffa) FILTER (WHERE c.tipo <> 'servizio') AS senza_tariffa_strada,
        CASE WHEN bool_and(g.completo AND c.tutto IS NOT NULL) THEN sum(c.tutto) END AS costo,
        CASE WHEN bool_and(g.completo AND (c.tutto IS NOT NULL OR c.tipo = 'servizio')) THEN COALESCE(sum(c.tutto) FILTER (WHERE c.tipo <> 'servizio'), 0) END AS strada
    FROM costi c JOIN giri g ON g.id = c.giro WHERE c.tipo <> 'margine' AND c.visit_id IS NOT NULL GROUP BY c.visit_id
),
per_visita AS MATERIALIZED (
    SELECT v.id, v.service_id, v.completata, c.costo, c.strada, COALESCE(c.senza_tariffa, false) AS senza_tariffa,
        COALESCE(c.senza_tariffa_strada, false) AS senza_tariffa_strada, k.euro AS ricavo
    FROM visite v LEFT JOIN costo_visita c ON c.visit_id = v.id
    LEFT JOIN tempi e ON v.completata AND e.fuso = v.fuso AND e.quando @> v.started_at
    LEFT JOIN tariffe k ON k.dal = e.dal AND k.tipo = 'ricavo_prestazione' AND k.voce = v.service_id
),
-- una riga per prestazione e una per tutte insieme (service_id nullo)
prestazioni AS (
    SELECT service_id, count(*) FILTER (WHERE completata) AS completate,
        count(costo) FILTER (WHERE completata) AS con_costo, COALESCE(sum(costo) FILTER (WHERE completata), 0) AS costo,
        count(strada) FILTER (WHERE completata) AS con_strada, COALESCE(sum(strada) FILTER (WHERE completata), 0) AS strada,
        count(ricavo) AS con_ricavo, COALESCE(sum(ricavo), 0) AS ricavo,
        count(*) FILTER (WHERE costo IS NOT NULL AND ricavo IS NOT NULL) AS con_margine,
        COALESCE(sum(ricavo) FILTER (WHERE costo IS NOT NULL), 0) AS ricavo_margine, COALESCE(sum(costo) FILTER (WHERE ricavo IS NOT NULL), 0) AS costo_margine,
        count(*) FILTER (WHERE completata AND senza_tariffa) AS costo_senza_tariffa, count(*) FILTER (WHERE completata AND senza_tariffa_strada) AS strada_senza_tariffa,
        count(*) FILTER (WHERE completata AND (senza_tariffa OR ricavo IS NULL)) AS margine_senza_tariffa,
        count(*) FILTER (WHERE NOT completata) AS improduttive, count(costo) FILTER (WHERE NOT completata) AS improduttive_con_costo,
        COALESCE(sum(costo) FILTER (WHERE NOT completata), 0) AS costo_improduttive
    FROM per_visita GROUP BY GROUPING SETS ((service_id), ())
),
mancanti AS (
    SELECT DISTINCT CASE WHEN c.tipo = 'chilometri' THEN 'chilometro' WHEN c.qualification_id IS NULL THEN 'orario_operatore' ELSE 'orario_qualifica' END AS tipo, c.qualification_id AS voce
    FROM costi c LEFT JOIN visite v ON v.id = c.visit_id
    WHERE (c.senza_tariffa_parte AND NOT CAST(:filtrato AS boolean)) OR (c.senza_tariffa AND v.id IS NOT NULL)
    UNION
    SELECT 'ricavo_prestazione', service_id FROM per_visita WHERE completata AND ricavo IS NULL
)
SELECT
    (SELECT COALESCE(jsonb_object_agg(voce, v), '{{}}') FROM periodo) AS periodo,
    (SELECT COALESCE(jsonb_object_agg(dove, euro), '{{}}') FROM destinazioni) AS destinazioni,
    (SELECT to_jsonb(p) FROM prestazioni p WHERE p.service_id IS NULL) AS visite,
    (SELECT COALESCE(jsonb_agg(to_jsonb(p) || jsonb_build_object('nome', s.name) ORDER BY s.name, s.id), '[]')
        FROM prestazioni p JOIN service_catalog s ON s.tenant_id = :t AND s.id = p.service_id) AS prestazioni,
    (SELECT COALESCE(jsonb_agg(jsonb_build_array(m.tipo, COALESCE(q.label, s.name)) ORDER BY m.tipo, COALESCE(q.label, s.name)), '[]')
        FROM mancanti m LEFT JOIN qualification q ON q.tenant_id = :t AND q.id = m.voce LEFT JOIN service_catalog s ON s.tenant_id = :t AND s.id = m.voce) AS mancanti
"""
)

__all__ = ["CONTA"]
