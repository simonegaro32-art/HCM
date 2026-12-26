// Effetti sul giro in corso nel dettaglio della visita (W-OPS-001/002/005, W-HUB-019/020, DEC-153…156): orario previsto e consiglio
// di rientro, proposte gia pronte, comandi ammessi, note e recupero. Dati sintetici, nessuna rete.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, test, vi } from "vitest";
import type { components } from "@hcm/api-types";
import { creaClient } from "../../src/api/client";
import DettaglioVisita from "../../src/hub/DettaglioVisita";
import { json, sedeA, TENANT } from "./servitore";
import { creaHub, RIC, visita, type OpzioniHub, type Visita } from "./servitoreHub";
import { NOMI, VIS } from "./servitoreModifiche";

type S = components["schemas"];
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

function monta(over: Partial<Visita> = {}, opz: OpzioniHub = {}) {
  const hub = creaHub({ visite: [visita(over)], ...opz });
  const vai = vi.fn();
  const fetchFinto = vi.fn(async (i: RequestInfo | URL, init?: RequestInit) => {
    const r = i instanceof Request ? i : new Request(i, init);
    return (await hub.risposta(r)) ?? json(200, { items: [], next_cursor: null });
  });
  render(<DettaglioVisita ctx={{ client: creaClient("http://api.prova", fetchFinto), tenantId: TENANT, siteId: sedeA.id, fuso: "Europe/Rome", fallimento: (e, a, spiega?: (p: never, a: string) => string) => (e.tipo === "problema" && spiega ? spiega(e.problema as never, a) : "errore") }} id={VIS} nomi={NOMI} vai={vai} suChiudi={vi.fn()} suCambiata={vi.fn()} />);
  return { hub, vai };
}
const ritardo = (over: Partial<S["VisRitardo"]> = {}): S["VisRitardo"] => ({ expected_start: "2026-12-21T08:20:00Z", expected_end: "2026-12-21T08:50:00Z", state: "orario_mancato", return_to_site_possible: false, ...over });
const passo = (event_type: "arrivo" | "inizio", occurred_at: string): S["VisEventoEsecuzione"] => ({ id: `e-${event_type}`, event_type, occurred_at, received_at: occurred_at, operator_id: "o", operator_name: "Anna Neri", reason_code: null, note: null, invalidated: false });
const nota = (body: string | null, revision: number, editable = true): S["NotTesto"] => ({ body, revision, editable, history: revision ? [{ revision, body, author_name: "Carla Verdi", created_at: "2026-12-14T09:00:00Z" }] : [] });

describe("orari previsti", () => {
  test("in ritardo: orario previsto e proposte gia pronte, senza cercarle di nuovo", async () => {
    const { hub } = monta({ delay: ritardo() }, { ricerche: [{ id: "s-1", affected_visit_ids: [VIS], available_scenarios: 2, reference_at: "2026-12-21T07:50:00Z", result_class: "FEASIBLE", source: "ritardo" }] });
    expect(await screen.findByText(/comincerà alle 09:20 e finirà alle 09:50/)).toBeTruthy();
    expect(await screen.findByRole("button", { name: "Vedi le proposte" })).toBeTruthy();
    expect(hub.chiamate.find((c) => c.coda === "/planning/scenario-searches")?.query.get("visit_id")).toBe(VIS);
    fireEvent.click(screen.getByRole("button", { name: "Vedi le proposte" }));
    expect(await screen.findByRole("region", { name: "Riorganizzare le visite dopo il ritardo" })).toBeTruthy();
    await waitFor(() => expect(hub.chiamate.some((c) => c.coda === "/planning/scenario-searches/s-1")).toBe(true));
    expect(hub.chiamate.some((c) => c.metodo === "POST")).toBe(false);
  });
  test("ricerca senza proposte: nessun invito a guardarle", async () => {
    const { hub } = monta({ delay: ritardo() }, { ricerche: [{ id: "s-1", affected_visit_ids: [VIS], available_scenarios: 0, reference_at: "2026-12-21T07:50:00Z", result_class: "INFEASIBLE_PROVEN", source: "ritardo" }] });
    await waitFor(() => expect(hub.chiamate.some((c) => c.coda === "/planning/scenario-searches")).toBe(true));
    await screen.findByText(/comincerà alle 09:20/);
    expect(screen.queryByRole("button", { name: "Vedi le proposte" })).toBeNull();
  });
  test("solo il consiglio di rientrare: nessun ritardo e nessuna ricerca", async () => {
    const { hub } = monta({ delay: ritardo({ expected_start: "2026-12-21T08:00:00Z", expected_end: "2026-12-21T08:30:00Z", state: "assorbito", return_to_site_possible: true }) });
    expect(await screen.findByText(/ha il tempo di rientrare in sede/)).toBeTruthy();
    expect(screen.queryByText("Orario previsto adesso:")).toBeNull();
    expect(hub.chiamate.some((c) => c.coda === "/planning/scenario-searches")).toBe(false);
  });
});

describe("che cosa si puo fare", () => {
  test("giro partito, visita non cominciata: si modifica e si annulla; passata l'ora no", async () => {
    monta();
    expect(await screen.findByRole("button", { name: "Annulla la visita" })).toBeTruthy();
    cleanup();
    monta({}, { dettaglio: { changeable: false, cancellable: false } });
    expect(await screen.findByText(/L'ora d'inizio è passata/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Annulla la visita" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Modifica la visita" })).toBeNull();
    expect(screen.getByRole("button", { name: "Segnala un ritardo" })).toBeTruthy();
    cleanup();
    // squadra ancora ferma: passata l'ora si puo solo annullare (DEC-159)
    monta({}, { dettaglio: { changeable: false, cancellable: true } });
    expect(await screen.findByRole("button", { name: "Annulla la visita" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Modifica la visita" })).toBeNull();
  });
  test("cominciata: solo la fine prevista, e l'inizio non si manda", async () => {
    const { hub } = monta({ execution_state: "in_corso", execution: { arrived_at: "2026-12-21T08:00:00Z", started_at: "2026-12-21T08:02:00Z", ended_at: null, closed_at: null, reason_code: null, revision: 1, corrected: false, reopened_at: null } }, { esecuzione: [passo("arrivo", "2026-12-21T08:00:00Z"), passo("inizio", "2026-12-21T08:02:00Z")], forza: { [`POST /visits/${VIS}/delays`]: [() => json(200, { visits: [] })] } });
    fireEvent.click(await screen.findByRole("button", { name: "Cambia la fine prevista" }));
    expect(screen.queryByLabelText("Inizio previsto")).toBeNull();
    const fine = screen.getByLabelText<HTMLInputElement>("Fine prevista");
    expect(fine.value).toBe("2026-12-21T09:32");
    fireEvent.change(fine, { target: { value: "2026-12-21T09:15" } });
    fireEvent.change(screen.getByLabelText("Motivo"), { target: { value: "altro" } });
    fireEvent.click(screen.getByRole("button", { name: "Salva la fine prevista" }));
    await waitFor(() => expect(hub.chiamate.some((c) => c.coda.endsWith("/delays"))).toBe(true));
    const corpo = hub.chiamate.find((c) => c.coda.endsWith("/delays"))!.corpo!;
    expect("expected_start" in corpo).toBe(false);
    expect(Date.parse(String(corpo["expected_end"]))).toBe(Date.parse("2026-12-21T08:15:00Z"));
  });
});

describe("recupero in giornata", () => {
  const saltata: Partial<Visita> = { execution_state: "non_eseguita", execution: { arrived_at: null, started_at: null, ended_at: null, closed_at: "2026-12-21T08:10:00Z", reason_code: "paziente_assente", revision: 1, corrected: false, reopened_at: null } };
  test("si chiede con un pulsante e si va a cercare l'orario nella richiesta", async () => {
    const { hub, vai } = monta(saltata, { dettaglio: { recoverable: true, changeable: false } });
    fireEvent.click(await screen.findByRole("button", { name: "Recupera in giornata" }));
    await waitFor(() => expect(vai).toHaveBeenCalledWith({ t: "richiesta", id: RIC }));
    expect(hub.chiamate.filter((c) => c.coda.endsWith("/recovery")).length).toBe(1);
  });
  test("gia chiesto o gia confermato: si apre quello", async () => {
    const altra = "f2000000-0000-4000-8000-000000000009";
    const { vai } = monta(saltata, { dettaglio: { changeable: false, recovery: { occurrence_id: "o", planning_state: "confermata", visit_id: altra } } });
    fireEvent.click(await screen.findByRole("button", { name: "Apri la visita di recupero" }));
    expect(vai).toHaveBeenCalledWith({ t: "visita", id: altra });
    expect(screen.queryByRole("button", { name: "Recupera in giornata" })).toBeNull();
  });
  test("troppo tardi: lo dice in parole", async () => {
    monta(saltata, { dettaglio: { recoverable: true, changeable: false }, forza: { [`POST /visits/${VIS}/recovery`]: [() => json(409, { type: "about:blank", title: "x", status: 409, code: "recupero_troppo_tardi", correlation_id: "c" })] } });
    fireEvent.click(await screen.findByRole("button", { name: "Recupera in giornata" }));
    expect(await screen.findByText(/non sta più nel resto della giornata/)).toBeTruthy();
  });
});

describe("note", () => {
  const sezione = async (nome: string) => within(await screen.findByRole("region", { name: nome }));
  test("istruzioni e nota interna separate; si salva la versione letta", async () => {
    const { hub } = monta({}, { note: { internal: nota("Pagamento in sospeso", 1), instructions: nota(null, 0) } });
    expect((await sezione("Nota interna dell'ufficio")).getByText("Pagamento in sospeso")).toBeTruthy();
    const i = await sezione("Istruzioni per l'operatore");
    fireEvent.click(i.getByRole("button", { name: "Scrivi le istruzioni" }));
    expect(i.getByText(/Non scrivere informazioni sulla salute/)).toBeTruthy();
    fireEvent.change(i.getByLabelText("Testo"), { target: { value: "Suonare due volte" } });
    fireEvent.click(i.getByRole("button", { name: "Salva le istruzioni" }));
    expect(await screen.findByText(/^Fatto: istruzioni salvate/)).toBeTruthy();
    expect(hub.chiamate.find((c) => c.metodo === "PATCH")?.corpo).toEqual({ kind: "istruzioni", body: "Suonare due volte", observed_revision: 0 });
    expect(i.getByText("Suonare due volte")).toBeTruthy();
  });
  test("un altro ha salvato: si vede la sua versione, il testo scritto resta e si salva sopra", async () => {
    const { hub } = monta({}, { note: { internal: nota("Prima", 1), instructions: nota(null, 0) } });
    const i = await sezione("Nota interna dell'ufficio");
    fireEvent.click(i.getByRole("button", { name: "Scrivi la nota interna" }));
    fireEvent.change(i.getByLabelText("Testo"), { target: { value: "La mia" } });
    hub.note.internal = { ...nota("Di un collega", 2), history: [...nota("Di un collega", 2).history, ...nota("Prima", 1).history] };
    fireEvent.click(i.getByRole("button", { name: "Salva la nota" }));
    expect(await i.findByText(/un'altra persona ha salvato/)).toBeTruthy();
    expect(i.getByText("Di un collega")).toBeTruthy();
    expect(i.getByLabelText<HTMLTextAreaElement>("Testo").value).toBe("La mia");
    fireEvent.click(i.getByRole("button", { name: "Salva la nota" }));
    expect(await i.findByText("Fatto: nota salvata.")).toBeTruthy();
    expect(i.getByText("Versioni precedenti (2)")).toBeTruthy();
  });
  test("senza il permesso la nota interna non c'e, e non si scrive", async () => {
    monta({}, { note: { internal: null, instructions: nota("Citofono 4", 1, false) } });
    expect(await screen.findByText("Citofono 4")).toBeTruthy();
    expect(screen.queryByText("Nota interna dell'ufficio")).toBeNull();
    expect(screen.queryByRole("button", { name: "Scrivi le istruzioni" })).toBeNull();
  });
});
