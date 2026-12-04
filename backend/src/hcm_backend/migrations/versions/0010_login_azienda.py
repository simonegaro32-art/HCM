"""Login con codice azienda (W-SEC-003, DEC-35): risoluzione minima del codice e azienda segnaposto.

REQ-SEC-003; HCM-07 §3 riga 93 (username identici in aziende diverse: serve l'identificativo aziendale);
DAT-019 (RLS fail closed: nessuna funzione generalizzata, `search_path` fisso, permessi stretti).

Nota sulla RLS di `tenant`: la tabella ha RLS abilitata ma NON forzata, quindi il proprietario (il
migrator, che e anche il proprietario della funzione) la aggira e vede tutte le aziende. Per questo la
funzione non restituisce mai righe di `tenant`: solo `(id, attiva)` per UN codice, e il runtime, che
dalla tabella vede solo la propria azienda, non ottiene un elenco.

- `login_azienda_per_codice(p_code text)`: SECURITY DEFINER, proprieta del migrator (che possiede `tenant`,
  senza FORCE sulla tabella del registro). Riceve il codice GIA normalizzato dall'applicazione e restituisce
  UNA riga `(azienda_id, attiva)`: l'id dell'azienda se esiste ed e `attivo`, altrimenti l'id dell'azienda
  segnaposto con `attiva = false`. Azienda ignota e disattivata sono indistinguibili dal risultato: il
  servizio le tratta allo stesso modo (stessa limitazione, stesso Argon2 fittizio, stesso 401). Nessun elenco,
  nessun altro dato dell'azienda. EXECUTE solo a `hcm_runtime` (revocato a PUBLIC).
- Azienda segnaposto (`tenant` con `status = 'disattivato'`, codice non risolvibile): serve solo a dare un
  `tenant_id` valido alla limitazione dei tentativi per codici ignoti o disattivati (`auth_throttle` ha la FK
  verso `tenant`), cosi un codice inventato si limita come uno vero. Non ha account, sedi ne dati; il suo
  codice inizia con `_` e l'applicazione accetta solo codici che iniziano con una lettera o una cifra.

- Unicita coerente col confronto: indice UNIQUE su `lower(code)` (la funzione confronta `lower(code)`);
  due aziende con codici uguali a meno delle maiuscole non possono coesistere.
- CHECK su `account` e `site`: nessuna riga puo avere il `tenant_id` del segnaposto.
- Il ruolo di manutenzione non vede l'azienda segnaposto: la policy `tenant_elenco` si restringe a
  `id <> segnaposto` (il ciclo di manutenzione itera solo aziende vere; nessun ampliamento di accesso).

Rollback: `downgrade` ripristina la policy di 0006, elimina la funzione, i contatori dell'azienda segnaposto
(transitori) e la riga.
Nessun'altra tabella e toccata.

Revision ID: 0010
Revises: 0009
"""

from __future__ import annotations

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

SEGNAPOSTO = "00000000-0000-0000-0000-00000000fa11"
FIRMA = "login_azienda_per_codice(text)"


def upgrade() -> None:
    op.execute(
        f"""
        INSERT INTO tenant (id, code, name, status)
        VALUES ('{SEGNAPOSTO}', '_segnaposto', 'Azienda segnaposto (login con codice ignoto)', 'disattivato')
        """  # noqa: S608
    )
    op.execute(
        f"""
        CREATE FUNCTION login_azienda_per_codice(p_code text)
        RETURNS TABLE (azienda_id uuid, attiva boolean)
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
        DECLARE v_id uuid;
        BEGIN
            SELECT t.id INTO v_id FROM public.tenant t
            WHERE lower(t.code) = p_code AND t.status = 'attivo' AND t.id <> '{SEGNAPOSTO}'::uuid;
            IF v_id IS NULL THEN
                RETURN QUERY SELECT '{SEGNAPOSTO}'::uuid, false;
            ELSE
                RETURN QUERY SELECT v_id, true;
            END IF;
        END
        $$
        """  # noqa: S608
    )
    op.execute("CREATE UNIQUE INDEX tenant_code_lower_key ON tenant (lower(code))")
    for tabella in ("account", "site"):
        op.execute(
            f"ALTER TABLE {tabella} ADD CONSTRAINT {tabella}_non_segnaposto "
            f"CHECK (tenant_id <> '{SEGNAPOSTO}'::uuid)"
        )
    op.execute("DROP POLICY tenant_elenco ON tenant")
    op.execute(
        "CREATE POLICY tenant_elenco ON tenant FOR SELECT TO hcm_maintenance "
        f"USING (id <> '{SEGNAPOSTO}'::uuid)"
    )
    op.execute(f"REVOKE ALL ON FUNCTION {FIRMA} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {FIRMA} TO hcm_runtime")


def downgrade() -> None:
    op.execute(f"DROP FUNCTION {FIRMA}")
    op.execute("DROP INDEX tenant_code_lower_key")
    for tabella in ("account", "site"):
        op.execute(f"ALTER TABLE {tabella} DROP CONSTRAINT {tabella}_non_segnaposto")
    op.execute("DROP POLICY tenant_elenco ON tenant")
    op.execute("CREATE POLICY tenant_elenco ON tenant FOR SELECT TO hcm_maintenance USING (true)")
    op.execute(f"SELECT set_config('hcm.tenant_id', '{SEGNAPOSTO}', true)")
    op.execute(f"DELETE FROM auth_throttle WHERE tenant_id = '{SEGNAPOSTO}'")  # noqa: S608
    op.execute(f"DELETE FROM tenant WHERE id = '{SEGNAPOSTO}'")  # noqa: S608
