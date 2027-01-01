-- Una visita SINTETICA confermata per adesso, con il giro già partito: serve alla prova dell'app sull'emulatore
-- (scripts/ci/android_server_prova.sh; W-APP-002/003, W-OPS-005). Solo per database di prova usa e getta: scrive da
-- superutente senza passare dalla proposta e dalla conferma. Lo stesso file è provato con l'API vera in
-- backend/tests/test_agenda_api.py, così un cambio di schema si vede prima dell'emulatore.
-- Da impostare prima, nella stessa transazione: hcm.prova_azienda, _sede, _operatore, _account (id).
SET LOCAL session_replication_role = replica;
CREATE TEMP TABLE prova ON COMMIT DROP AS
SELECT current_setting('hcm.prova_azienda')::uuid t, current_setting('hcm.prova_sede')::uuid s,
  current_setting('hcm.prova_operatore')::uuid op, current_setting('hcm.prova_account')::uuid acc,
  date_trunc('minute', now()) inizio, gen_random_uuid() qual, gen_random_uuid() prest, gen_random_uuid() prest_rev,
  gen_random_uuid() paz, gen_random_uuid() ind, gen_random_uuid() rich, gen_random_uuid() riga, gen_random_uuid() occ,
  gen_random_uuid() posto, gen_random_uuid() foto, gen_random_uuid() verifica, gen_random_uuid() visita,
  gen_random_uuid() accordo, gen_random_uuid() rev, gen_random_uuid() vrev, gen_random_uuid() mezzo, gen_random_uuid() giro;
INSERT INTO qualification (id, tenant_id, code, label) SELECT qual, t, 'PROVA', 'Qualifica di prova' FROM prova;
INSERT INTO service_catalog (id, tenant_id, code, name, current_revision_id)
  SELECT prest, t, 'PROVA', 'Prestazione di prova', prest_rev FROM prova;
INSERT INTO patient (id, tenant_id, first_name, last_name, phone, created_by)
  SELECT paz, t, 'Paziente', 'Sintetico', '055 0100123', acc FROM prova;
INSERT INTO patient_address (id, tenant_id, patient_id, street, civic, city, coordinates, geocode_quality, created_by)
  SELECT ind, t, paz, 'Via Inventata', '7', 'Cittanova Fittizia', point(11.26, 43.78), 'manuale', acc FROM prova;
INSERT INTO patient_site_access (tenant_id, patient_id, site_id, access_basis, granted_by)
  SELECT t, paz, s, 'creazione', acc FROM prova;
INSERT INTO service_request (id, tenant_id, site_id, patient_id, priority, state, created_by)
  SELECT rich, t, s, paz, 'ordinaria', 'pianificata', acc FROM prova;
INSERT INTO request_line (id, tenant_id, request_id, line_no, kind, requested_date, service_id, service_revision_id,
    authorized_duration_s, window_start_min, window_end_min, window_mode)
  SELECT riga, t, rich, 1, 'singola', inizio::date, prest, prest_rev, 1800, 0, 1440, 'inizio' FROM prova;
INSERT INTO occurrence (id, tenant_id, site_id, request_id, request_line_id, occurrence_key, intended_date, window_start,
    window_end, planning_state)
  SELECT occ, t, s, rich, riga, 's:' || inizio::date, inizio::date, inizio, inizio + interval '15 minutes', 'confermata' FROM prova;
INSERT INTO occurrence_role_slot (id, tenant_id, occurrence_id, slot_no, qualification_id, origin)
  SELECT posto, t, occ, 1, qual, 'catalogo' FROM prova;
INSERT INTO visit_address_snapshot (id, tenant_id, site_id, source_address_id, street, civic, city, coordinates, geocode_quality)
  SELECT foto, t, s, ind, 'Via Inventata', '7', 'Cittanova Fittizia', point(11.26, 43.78), 'manuale' FROM prova;
INSERT INTO appointment_change_verification (id, tenant_id, site_id, visit_id, channel, outcome, declared_at,
    patient_contact_verified_by)
  SELECT verifica, t, s, visita, 'telefono', 'accettato', now(), acc FROM prova;
INSERT INTO visit (id, tenant_id, site_id, occurrence_id, lifecycle_state, confirmed_at, current_agreement_id,
    current_schedule_revision_id)
  SELECT visita, t, s, occ, 'confermata', now(), accordo, vrev FROM prova;
INSERT INTO visit_agreement_revision (id, tenant_id, site_id, visit_id, revision_no, agreed_start, duration_s,
    service_revision_id, address_snapshot_id, patient_verification_id, confirmed_by)
  SELECT accordo, t, s, visita, 1, inizio, 1800, prest_rev, foto, verifica, acc FROM prova;
INSERT INTO schedule_revision (id, tenant_id, site_id, revision_no, cause, approved_by)
  SELECT rev, t, s, 1, 'conferma', acc FROM prova;
INSERT INTO visit_schedule_revision (id, tenant_id, site_id, visit_id, schedule_revision_id, agreement_revision_id, state,
    feasibility_at_commit)
  SELECT vrev, t, s, visita, rev, accordo, 'corrente', 'fattibile' FROM prova;
INSERT INTO vehicle (id, tenant_id, site_id, code) SELECT mezzo, t, s, 'PROVA' FROM prova;
INSERT INTO route_block (id, tenant_id, site_id, schedule_revision_id, vehicle_id, planned_departure, planned_return,
    start_anchor_kind, end_anchor_kind)
  SELECT giro, t, s, rev, mezzo, inizio - interval '30 minutes', inizio + interval '2 hours', 'sede', 'sede' FROM prova;
INSERT INTO route_block_member (tenant_id, site_id, route_block_id, operator_id, member_role)
  SELECT t, s, giro, op, 'conducente' FROM prova;
INSERT INTO visit_role_assignment (tenant_id, site_id, visit_id, visit_schedule_revision_id, occurrence_id,
    occurrence_role_slot_id, operator_id, route_block_id)
  SELECT t, s, visita, vrev, occ, posto, op, giro FROM prova;
-- Da qui con i trigger veri: scrivere le istruzioni avvisa l'operatore (M08 ondata 5).
SET LOCAL session_replication_role = origin;
SELECT set_config('hcm.tenant_id', t::text, true) FROM prova;
INSERT INTO visit_note_revision (tenant_id, site_id, visit_id, note_kind, revision_no, body, author_account_id)
  SELECT t, s, visita, 'istruzioni', 1, 'Suonare due volte al cancello', acc FROM prova;
-- il turno di adesso: solo in turno l'app segnala avvisi, messaggi e annunci (DEC-189)
WITH turno AS (
  INSERT INTO shift_revision (tenant_id, site_id, operator_id, service_date, revision_no, source_kind, created_by)
  SELECT t, s, op, inizio::date, 1, 'manuale', acc FROM prova RETURNING id, tenant_id)
INSERT INTO shift_segment (tenant_id, shift_revision_id, period, kind)
  SELECT tenant_id, id, tstzrange(now() - interval '6 hours', now() + interval '6 hours', '[)'), 'lavoro' FROM turno;
