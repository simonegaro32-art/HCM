// Visite in fila nello stesso giro (W-OPT-007, UI-VIS-01, UI-VIS-02, UI-REQ-07): il tragitto casa per casa nel dettaglio, le
// altre visite del giro nella proposta e nella modifica. Dati sintetici, nessuna rete.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, test, vi } from "vitest";
import { creaClient } from "../../src/api/client";
import DettaglioVisita from "../../src/hub/DettaglioVisita";
import Giro from "../../src/hub/Giro";
import { testoEvento } from "../../src/hub/testi";
import Conferma from "../../src/richieste/Conferma";
import Modifica from "../../src/richieste/Modifica";
import { stessoAccordo } from "../../src/richieste/modModello";
import type { Proposta } from "../../src/richieste/pianApi";
import { giroProposto, stessoGiro } from "../../src/richieste/pianModello";
import { json, sedeA, TENANT } from "./servitore";
import { creaHub, evento, visita, type OpzioniHub } from "./servitoreHub";
import { accordo, creaServitoreModifiche, NOMI, VEA, VIS } from "./servitoreModifiche";

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

const ALTRA = "f2000000-0000-4000-8000-000000000002";
const TERZA = "f2000000-0000-4000-8000-000000000003";
const TAPPE = [{ visit_id: ALTRA, start: "2026-12-21T07:00:00Z", end: "2026-12-21T07:30:00Z" }, { visit_id: TERZA, start: "2026-12-21T09:15:00Z", end: "2026-12-21T09:45:00Z" }];

function monta(opz: OpzioniHub) {
  const hub = creaHub({ visite: [visita()], ...opz });
  const fetchFinto = vi.fn(async (i: RequestInfo | URL, init?: RequestInit) => (await hub.risposta(i instanceof Request ? i : new Request(i, init))) ?? json(200, { items: [], next_cursor: null }));
  const vai = vi.fn();
  render(<DettaglioVisita ctx={{ client: creaClient("http://api.prova", fetchFinto), tenantId: TENANT, siteId: sedeA.id, fuso: "Europe/Rome", fallimento: () => "errore" }} id={VIS} nomi={NOMI} vai={vai} suChiudi={vi.fn()} suCambiata={vi.fn()} />);
  return vai;
}
const righe = async (nome: RegExp) => within(await screen.findByRole("table", { name: nome })).getAllByRole("row").slice(1).map((r) => r.textContent);

describe("dettaglio della visita", () => {
  test("tre visite in fila: dalla sede, casa per casa, fino al rientro; le altre si aprono", async () => {
    const vai = monta({
      storia: [evento({ event_type: "visita.giro_aggiornato", reason_code: null, before_after_minimal: { after: { revisione: "7" } } })],
      giro: {
        planned_departure: "2026-12-21T06:45:00Z", planned_return: "2026-12-21T09:57:00Z", return_travel_min: 12, return_buffer_min: 0,
        stops: [
          { visit_id: ALTRA, travel_min: 10, buffer_min: 5, arrival: "2026-12-21T07:00:00Z", start: "2026-12-21T07:00:00Z", end: "2026-12-21T07:30:00Z" },
          { visit_id: VIS, travel_min: 8, buffer_min: 5, arrival: "2026-12-21T07:43:00Z", start: "2026-12-21T08:00:00Z", end: "2026-12-21T08:30:00Z" },
          { visit_id: TERZA, travel_min: 3, buffer_min: 0, arrival: "2026-12-21T08:33:00Z", start: "2026-12-21T09:15:00Z", end: "2026-12-21T09:45:00Z" },
        ],
      },
    });
    expect(await righe(/3 visite di seguito/)).toEqual([
      "Partenza dalla sede07:45Punto di partenza",
      "Un'altra visita Apri08:00–08:3010 min di strada più 5 di margine",
      "Questa visita09:00–09:308 min di strada più 5 di margine, poi 17 min di attesa",
      "Un'altra visita Apri10:15–10:453 min di strada, poi 42 min di attesa",
      "Rientro in sede10:5712 min di strada",
    ]);
    expect(await screen.findByText(/^Giro aggiornato/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Apri la visita delle 10:15" }));
    expect(vai).toHaveBeenCalledWith({ t: "visita", id: TERZA });
  });

  test("una visita da sola: partenza e rientro in sede; senza coordinate il tempo non e zero", async () => {
    monta({ giro: { return_travel_min: null, return_buffer_min: null, stops: [{ visit_id: VIS, travel_min: null, buffer_min: null, arrival: "2026-12-21T08:00:00Z", start: "2026-12-21T08:00:00Z", end: "2026-12-21T08:30:00Z" }] } });
    const r = await righe(/solo questa visita/);
    expect(r).toHaveLength(3);
    expect(r[1]).toContain("tempo di strada non calcolabile");
    expect(r[2]).toContain("tempo di strada non calcolabile");
    expect(r.join()).not.toMatch(/\b0 min/);
  });
});

test("di una visita annullata si vede il giro di allora, e lo si dice", () => {
  const giro = {
    vehicle_id: VEA, planned_departure: "2026-12-21T06:45:00Z", planned_return: "2026-12-21T09:57:00Z", return_travel_min: 12, return_buffer_min: 0,
    stops: [{ visit_id: VIS, travel_min: 10, buffer_min: 5, arrival: "2026-12-21T07:00:00Z", start: "2026-12-21T07:00:00Z", end: "2026-12-21T07:30:00Z" }],
  };
  render(<Giro giro={giro} visita={VIS} fuso="Europe/Rome" fermo={false} annullata suApri={vi.fn()} />);
  expect(screen.getByRole("table", { name: /^Il giro com'era prima dell'annullamento/ })).toBeTruthy();
});

describe("proposta e modifica", () => {
  test("testi: nessuno se l'uscita e sua; singolare e plurale; evento riconosciuto", () => {
    expect(stessoGiro({}, "Europe/Rome")).toBeUndefined();
    expect(stessoGiro({ other_stops: [] }, "Europe/Rome")).toBeUndefined();
    expect(stessoGiro({ other_stops: TAPPE.slice(0, 1) }, "Europe/Rome")).toBe("Nello stesso giro della visita già confermata delle 08:00–08:30");
    expect(stessoGiro({ other_stops: TAPPE }, "Europe/Rome")).toBe("Nello stesso giro di 2 visite già confermate (08:00–08:30, 10:15–10:45)");
    expect(testoEvento({ event_type: "visita.giro_aggiornato", aggregate_type: "visita" })).toMatch(/^Giro aggiornato/);
  });

  test("il giro cambiato per un'altra visita non e una modifica di questa", () => {
    expect(stessoAccordo(accordo(), accordo({ other_stops: TAPPE, joined_block_ids: [TERZA] }))).toBe(true);
    expect(stessoAccordo(accordo(), accordo({ duration_s: 2400 }))).toBe(false);
  });

  test("conferma: dice con quali visite sta nel giro e che non cambiano", () => {
    const p: Proposta = { id: TERZA, run_id: ALTRA, rank: 1, kind: "slot", state: "disponibile", feasibility_result: "fattibile", expires_at: "2026-12-14T09:15:00Z", digest: "a".repeat(64), route_in_progress: false, changes: [accordo({ other_stops: TAPPE })] };
    render(<Conferma ctx={{ client: creaClient("http://api.prova", vi.fn()), tenantId: TENANT, siteId: sedeA.id, fuso: "Europe/Rome", fallimento: () => "", suNegato: () => undefined }} proposta={p} etichetta={() => "21/12/2026"} nomiOperatori={NOMI.operatori} nomiVeicoli={{ [VEA]: "MEZZO-1" }} suAggiornata={vi.fn()} suConfermata={vi.fn()} suChiudi={vi.fn()} />);
    expect(screen.getByText("Nello stesso giro di 2 visite già confermate (08:00–08:30, 10:15–10:45): orario e squadra già confermati non cambiano.")).toBeTruthy();
  });

  test("piu visite nuove nello stesso giro: si dice con quali, e che il giro si ricalcola se se ne conferma una parte", () => {
    const n1 = accordo({ occurrence_id: VIS, same_route_occurrence_ids: [ALTRA] });
    const n2 = accordo({ occurrence_id: ALTRA, same_route_occurrence_ids: [VIS], proposed_start: "2026-12-21T08:15:00Z", proposed_end: "2026-12-21T08:45:00Z" });
    expect(giroProposto(accordo(), [n1, n2], "Europe/Rome")).toBeUndefined();
    expect(giroProposto(n1, [n1, n2], "Europe/Rome")).toBe("Nello stesso giro di un'altra visita di questa proposta (09:15–09:45)");
    const n3 = accordo({ occurrence_id: VIS, same_route_occurrence_ids: [TERZA, ALTRA] });
    expect(giroProposto(n3, [n3, accordo({ occurrence_id: TERZA, proposed_start: "2026-12-21T10:00:00Z", proposed_end: "2026-12-21T10:30:00Z" }), n2], "Europe/Rome")).toBe("Nello stesso giro di altre 2 visite di questa proposta (09:15–09:45, 11:00–11:30)");
    const p: Proposta = { id: TERZA, run_id: ALTRA, rank: 1, kind: "serie", state: "disponibile", feasibility_result: "fattibile", expires_at: "2026-12-14T09:15:00Z", digest: "a".repeat(64), route_in_progress: false, changes: [n1, n2] };
    render(<Conferma ctx={{ client: creaClient("http://api.prova", vi.fn()), tenantId: TENANT, siteId: sedeA.id, fuso: "Europe/Rome", fallimento: () => "", suNegato: () => undefined }} proposta={p} etichetta={(id) => (id === VIS ? "prima" : "seconda")} nomiOperatori={NOMI.operatori} nomiVeicoli={{ [VEA]: "MEZZO-1" }} suAggiornata={vi.fn()} suConfermata={vi.fn()} suChiudi={vi.fn()} />);
    const spunta = (n: string) => screen.getByLabelText(`Conferma l'occorrenza del ${n}`) as HTMLInputElement;
    for (const n of ["prima", "seconda"]) if (!spunta(n).checked) fireEvent.click(spunta(n));
    expect(screen.getAllByText(/di questa proposta/)).toHaveLength(2);
    expect(screen.queryByText(/il giro si ricalcola/)).toBeNull();
    fireEvent.click(spunta("seconda"));
    expect(screen.getAllByText(/il giro si ricalcola con quelle che confermi/)).toHaveLength(1);
  });

  test("modifica: quante altre visite cambiano giro, prima di confermare", async () => {
    const s = creaServitoreModifiche({ coinvolte: [ALTRA, TERZA], altreTappe: TAPPE });
    render(<Modifica ctx={{ client: creaClient("http://api.prova", s.fetchFinto), tenantId: TENANT, siteId: sedeA.id, fuso: "Europe/Rome", fallimento: () => "" }} bersaglio={{ visitId: VIS }} etichetta="21/12/2026" nomi={NOMI} suConfermata={vi.fn()} suChiudi={vi.fn()} />);
    fireEvent.change(await screen.findByLabelText("Inizio"), { target: { value: "2026-12-21T10:00" } });
    fireEvent.click(screen.getByRole("button", { name: "Calcola l'anteprima" }));
    await screen.findByRole("heading", { name: /si può fare$/ });
    expect(screen.getByText(/Si aggiorna anche il giro di altre 2 visite: orario e squadra restano gli stessi/)).toBeTruthy();
    const giro = screen.getByRole("rowheader", { name: "Giro" }).closest("tr") as HTMLElement;
    expect(within(giro).getAllByRole("cell").map((c) => c.textContent)).toEqual(["Un'uscita solo per questa visita", "Nello stesso giro di 2 visite già confermate (08:00–08:30, 10:15–10:45)"]);
  });
});
