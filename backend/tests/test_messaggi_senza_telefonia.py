"""Nessuna telefonia nei messaggi (W-CHT-001, W-CHT-016; CA-CHT-001-01, CA-CHT-016-01): nessuna rotta di
chiamata nell'API, nessuna libreria VoIP nell'hub e nell'app, nessun collegamento telefonico nelle pagine dei
messaggi. Il numero si legge nella visita: da li l'app apre il telefono e HomeCare non registra nulla."""

from __future__ import annotations

import json
import re
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
VOCI = re.compile(
    r"voip|webrtc|(?<![a-z])sip(?![a-z])|twilio|dialer|callkit|telephony|call[-_]?log|phone[-_]?calls?", re.I
)
COLLEGAMENTO = re.compile(r"tel:|linkTelefono|Linking|getUserMedia|RTCPeerConnection")
SORGENTI = {".ts", ".tsx", ".py"}


def _file(*cartelle: str) -> list[Path]:
    return [p for c in cartelle for p in (RADICE / c).rglob("*") if p.suffix in SORGENTI]


def test_ca_cht_001_api_senza_chiamate() -> None:
    contratto = json.loads((RADICE / "backend" / "openapi.json").read_text("utf-8"))
    rotte = [r for r in contratto["paths"] if VOCI.search(r) or re.search(r"/(calls?|dial)(/|$)", r)]
    schemi = [s for s in contratto["components"]["schemas"] if VOCI.search(s)]
    assert rotte == [] and schemi == []
    messaggi = {s: v for s, v in contratto["components"]["schemas"].items() if s.startswith("Mes")}
    assert messaggi
    campi = {c for v in messaggi.values() for c in v.get("properties", {})}
    assert not [
        c for c in campi if re.search(r"phone|call|visit|patient|request", c)
    ]  # nemmeno CA-CHT-009-01


def test_ca_cht_016_nessuna_libreria_e_nessun_dialer_nei_messaggi() -> None:
    for pacchetto in ("frontend", "mobile"):
        p = json.loads((RADICE / pacchetto / "package.json").read_text("utf-8"))
        nomi = [*p.get("dependencies", {}), *p.get("devDependencies", {})]
        assert [n for n in nomi if VOCI.search(n)] == []
    pagine = [
        *_file("frontend/src/messaggi", "mobile/src/messaggi"),
        RADICE / "frontend/src/pagine/Messaggi.tsx",
        RADICE / "mobile/src/schermate/Chat.tsx",
    ]
    assert len(pagine) >= 5
    assert [str(p) for p in pagine if COLLEGAMENTO.search(p.read_text("utf-8"))] == []


def test_ca_cht_016_il_numero_si_apre_solo_dalla_visita() -> None:
    sorgenti = {str(p.relative_to(RADICE)): p.read_text("utf-8") for p in _file("frontend/src", "mobile/src")}
    usano = [nome for nome, testo in sorgenti.items() if re.search(r"linkTelefono\(|[\"'`]tel:", testo)]
    assert sorted(usano) == ["mobile/src/agenda/agenda-pura.ts", "mobile/src/schermate/Visita.tsx"]
