"""Filtri sulle visite, uguali per ogni lettura delle statistiche (DEC-192 p.4; HCM-11 STAT-006). Solo frammenti SQL costanti: i valori
sono i parametri `:prestazione`, `:tipo` e `:priorita`. Chi li usa chiama `r` la richiesta, `l` la riga e `x` la sede con il suo `fuso`."""

# ruff: noqa: E501 (SQL)
from __future__ import annotations


def priorita(giorno: str) -> str:
    """La priorita che la richiesta `r` aveva alla fine di `giorno` (data locale della sede `x`). Ne esistono due e ogni evento e un
    cambio vero: un numero dispari di cambi dopo quel momento vuol dire l'altra."""
    return f"""(SELECT CASE WHEN count(*) % 2 = 0 THEN r.priority WHEN r.priority = 'urgente' THEN 'ordinaria' ELSE 'urgente' END
        FROM request_event e WHERE e.tenant_id = r.tenant_id AND e.request_id = r.id AND e.action = 'priorita_modificata'
          AND e.created_at >= CAST({giorno} + 1 AS timestamp) AT TIME ZONE x.fuso)"""  # noqa: S608


def filtri(giorno: str) -> str:
    """Filtri facoltativi, uguali per tutte le coorti."""
    return (
        "(CAST(:prestazione AS uuid) IS NULL OR l.service_id = :prestazione) AND (CAST(:tipo AS text) IS NULL OR l.kind = :tipo) "
        f"AND (CAST(:priorita AS text) IS NULL OR {priorita(giorno)} = :priorita)"
    )
