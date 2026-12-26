/** W-REQ-005 parte app (D18): lettura della checklist, testi. La spunta è in lavoro.test.ts. */
import { describe, expect, it, vi } from "vitest";

import { leggiChecklist, leggiRisposta, riepilogo, testoStato, type VoceMia } from "../src/checklist/checklist-pura";

const voce = (stato: VoceMia["status"], revision = 1): VoceMia => ({
  item_id: "i-1", equipment_type_id: "t-1", label: "Borsa", origins: ["standard_sede"], status: stato, last_checked_at: null, revision,
});
const risposta = (stato: number, corpo: unknown) => new Response(JSON.stringify(corpo), { status: stato, headers: { "content-type": "application/json" } });

describe("checklist dell'app", () => {
  it("legge la checklist del giorno e rifiuta una risposta di forma inattesa", async () => {
    const corpo = { service_date: "2026-12-14", checklists: [{ checklist_id: "c-1", site_id: "s-1", site_name: "Sede Alfa", service_date: "2026-12-14", items: [voce("non_controllato")] }] };
    const f = vi.fn(async (_u: string, _i?: RequestInit) => risposta(200, corpo));
    const e = await leggiChecklist(f, "http://api", "2026-12-14");
    expect(e).toEqual({ tipo: "ok", dati: corpo });
    expect(f.mock.calls[0]![0]).toBe("http://api/api/v1/me/checklists/daily?service_date=2026-12-14");
    expect(leggiRisposta({ service_date: "x", checklists: [{ checklist_id: "c", site_name: "s", items: [{ ...voce("disponibile"), status: "forse" }] }] })).toBeNull();
    expect(await leggiChecklist(async () => { throw new TypeError("rete"); }, "http://api")).toEqual({ tipo: "rete" });
    expect(await leggiChecklist(async () => risposta(403, {}), "http://api")).toEqual({ tipo: "errore", stato: 403 });
  });

  it("testi a parole, mai solo colore; riepilogo delle mancanze", () => {
    expect([testoStato("non_controllato"), testoStato("disponibile"), testoStato("non_disponibile")]).toEqual(["Da controllare", "Ce l'ho", "Manca"]);
    expect(riepilogo([])).toBe("Oggi non hai attrezzature da controllare.");
    expect(riepilogo([voce("non_controllato"), voce("non_disponibile")])).toBe("Da controllare: 1, mancanti: 1 (segnalate in sede).");
    expect(riepilogo([voce("disponibile")])).toBe("Tutto controllato.");
    // finché la spunta è sul telefono non si dice che la sede lo sa
    expect(riepilogo([voce("non_disponibile")], 1)).toBe("Tutto controllato, mancanti: 1.");
  });
});
