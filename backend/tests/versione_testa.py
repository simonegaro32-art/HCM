"""Versione di testa delle migrazioni per i test (DoR M06 §1.2 punto 12).

Un solo posto da aggiornare quando nasce una migrazione. `test_versione_testa_coincide_con_lo_script`
confronta la costante con la testa REALE dello script Alembic: una costante dimenticata fa fallire quel
test (e tutti gli altri che la usano), mai passare in silenzio. Nessuna prova e indebolita: i test
continuano ad asserire un valore esatto, non «qualunque versione»."""

from __future__ import annotations

VERSIONE_TESTA = "0060"
