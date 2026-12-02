// Caricamento a richiesta e permessi decisi dal backend (W-ARC-003, CA-ARC-003-01). Fetch finto.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import App from "../../src/App";
import { creaClient } from "../../src/api/client";

afterEach(cleanup);

function server(stato: number, corpo: unknown) {
  return vi.fn(async (richiesta: RequestInfo | URL) => {
    void richiesta;
    return new Response(JSON.stringify(corpo), { status: stato, headers: { "Content-Type": "application/json" } });
  });
}

test("la pagina eventi è un modulo separato caricato solo a richiesta", async () => {
  const fetchFinto = server(200, { eventi: [], cursore: 0, completo: true });
  render(<App client={creaClient("http://api.prova", fetchFinto)} />);
  expect(fetchFinto).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Eventi" }));
  expect(await screen.findByLabelText("eventi")).toBeTruthy();
  const richiesta = fetchFinto.mock.calls[0]![0];
  const url = new URL(richiesta instanceof Request ? richiesta.url : String(richiesta));
  expect(url.pathname).toBe("/api/v1/eventi");
  expect(url.searchParams.get("ambito")).toBe("sede");
});

test.each([401, 403])("risposta %i del backend: accesso negato e nessun dato mostrato", async (codice) => {
  const fetchFinto = server(codice, { detail: "negato", eventi: [{ event_id: "1", event_type: "segreto" }] });
  render(<App client={creaClient("http://api.prova", fetchFinto)} />);
  fireEvent.click(screen.getByRole("button", { name: "Eventi" }));
  expect((await screen.findByRole("alert")).textContent).toContain(`Accesso negato dal server (${codice})`);
  expect(screen.queryByText("segreto")).toBeNull();
});

test("eventi mostrati solo come li restituisce il backend", async () => {
  const fetchFinto = server(200, {
    eventi: [{ event_id: "7", event_type: "visita.confermata", aggregate_id: "a", aggregate_version: 1, occurred_at: "x", kind: "event" }],
    cursore: 7,
    completo: true,
  });
  render(<App client={creaClient("http://api.prova", fetchFinto)} />);
  fireEvent.click(screen.getByRole("button", { name: "Eventi" }));
  expect(await screen.findByText("visita.confermata")).toBeTruthy();
});
