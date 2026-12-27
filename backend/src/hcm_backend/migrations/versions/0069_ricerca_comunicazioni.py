"""Archivio e ricerca delle comunicazioni (W-CHT-020, W-CHT-007; HCM-07 §12 e §19; DEC-185…188; DoR M09 §8).

- `ricerca` (tsvector calcolato dal database) su messaggi, annunci, nomi dei file e testo letto dai file: parole senza accenti, in
  minuscolo, spezzate a ogni segno. Nasce e sparisce con la sua riga: nessuna copia da tenere allineata.
- `tec_indice_allegato` (c'era dalla 0004) tiene il testo letto dai file. `esito` dice com'e andata, `tentativi` ferma un file che fa
  cadere il lettore.
- Niente indice GIN: con l'isolamento forzato PostgreSQL non lo userebbe (l'operatore `@@` non e «leakproof»). Si scorre la sede dal piu
  recente, con `chat_message_archivio_idx`.

Rollback: solo dati derivati. Il testo letto dai file di messaggi e annunci si toglie, e tornando avanti si rilegge.

Revision ID: 0069
Revises: 0068
"""

# ruff: noqa: E501, S608 (SQL della migrazione; frammenti costanti)
from __future__ import annotations

from alembic import op

revision = "0069"
down_revision = "0068"
branch_labels = None
depends_on = None

PAROLA_MASSIMA = 40
VETTORE_MASSIMO = 200_000  # caratteri: PostgreSQL rifiuta un tsvector con piu di 1 MB di parole
ESITI = ("in_corso", "completo", "parziale", "vuoto", "non_leggibile")
COLONNE = {
    "chat_message": "body",
    "announcement": "title || ' ' || body",
    "communication_file": "original_name",
    "tec_indice_allegato": "testo",
}
# le stesse per cio che si cerca e per cio in cui si cerca
FUNZIONI = (
    rf"""
CREATE FUNCTION ricerca_parole(testo text) RETURNS text[] LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE AS $$
    SELECT ARRAY(SELECT DISTINCT pg_catalog.left(p, {PAROLA_MASSIMA}) FROM pg_catalog.unnest(pg_catalog.string_to_array(
        pg_catalog.regexp_replace(pg_catalog.lower(pg_catalog.regexp_replace(
            pg_catalog.normalize(testo, 'NFKD'), '[\u0300-\u036F]', '', 'g')), '[^[:alnum:]]+', ' ', 'g'), ' ')) p WHERE p <> '')
$$
""",
    f"""
CREATE FUNCTION ricerca_vettore(testo text) RETURNS tsvector LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE AS $$
    SELECT pg_catalog.array_to_tsvector(public.ricerca_parole(pg_catalog.left(testo, {VETTORE_MASSIMO})))
$$
""",
)

# Archiviare un annuncio confronta la riga di prima con quella nuova. Una colonna calcolata nella riga nuova e ancora vuota: si lascia
# fuori dal confronto, tanto dipende solo da titolo e testo, che restano controllati.
_CONFRONTO = "ARRAY['version', 'archived_at', 'archived_by']"
_CON_RICERCA = "ARRAY['version', 'archived_at', 'archived_by', 'ricerca']"


def _controllo_annuncio(prima: str, dopo: str) -> None:
    op.execute(
        f"""
        DO $$
        DECLARE v_prima text := pg_get_functiondef('public.announcement_controllo()'::regprocedure);
            v_dopo text := replace(v_prima, {_testo(prima)}, {_testo(dopo)});
        BEGIN
            IF length(v_dopo) - length(v_prima) <> 2 * ({len(dopo)} - {len(prima)}) THEN
                RAISE EXCEPTION 'announcement_controllo diversa dalla 0067';
            END IF;
            EXECUTE v_dopo;
        END
        $$
        """
    )


def _testo(v: str) -> str:
    return "'" + v.replace("'", "''") + "'"


def upgrade() -> None:
    for sql in FUNZIONI:
        op.execute(sql)
    for nome in ("ricerca_parole", "ricerca_vettore"):
        op.execute(f"REVOKE ALL ON FUNCTION {nome}(text) FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {nome}(text) TO hcm_runtime")
    for tabella, testo in COLONNE.items():
        op.execute(
            f"ALTER TABLE {tabella} ADD COLUMN ricerca tsvector NOT NULL GENERATED ALWAYS AS (ricerca_vettore({testo})) STORED"
        )
    _controllo_annuncio(_CONFRONTO, _CON_RICERCA)
    op.execute(
        f"""
        ALTER TABLE tec_indice_allegato
            ADD COLUMN esito text NOT NULL DEFAULT 'completo' CHECK (esito IN ({", ".join(f"'{e}'" for e in ESITI)})),
            ADD COLUMN tentativi smallint NOT NULL DEFAULT 0 CHECK (tentativi >= 0),
            ADD COLUMN aggiornato_il timestamptz NOT NULL DEFAULT now(),
            ADD CONSTRAINT tec_indice_allegato_testo CHECK (testo = '' OR esito IN ('completo', 'parziale'))
        """
    )
    op.execute(
        "CREATE INDEX chat_message_archivio_idx ON chat_message (tenant_id, site_id, sent_at DESC, id DESC)"
    )


def downgrade() -> None:
    op.execute(
        """
        DO $$
        DECLARE v_t uuid;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                DELETE FROM public.tec_indice_allegato i USING public.communication_file f WHERE f.tenant_id = i.tenant_id AND f.id = i.allegato_id;
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
        END
        $$
        """
    )
    op.execute("DROP INDEX chat_message_archivio_idx")
    op.execute(
        "ALTER TABLE tec_indice_allegato DROP CONSTRAINT tec_indice_allegato_testo, DROP COLUMN esito, DROP COLUMN tentativi, DROP COLUMN aggiornato_il"
    )
    _controllo_annuncio(_CON_RICERCA, _CONFRONTO)
    for tabella in COLONNE:
        op.execute(f"ALTER TABLE {tabella} DROP COLUMN ricerca")
    op.execute("DROP FUNCTION ricerca_vettore(text)")
    op.execute("DROP FUNCTION ricerca_parole(text)")
