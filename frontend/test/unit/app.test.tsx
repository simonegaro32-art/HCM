// Caricamento a richiesta e permessi decisi dal backend (W-ARC-003, CA-ARC-003-01). Fetch finto.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import App from "../../src/App";
import { creaClient } from "../../src/api/client";
import { creaServitore, json, sedeA } from "./servitore";

afterEach(cleanup);

function avvia(eventi?: Parameters<typeof creaServitore>[0]["eventi"]) {
  const s = creaServitore({ sedi: [sedeA], autenticato: true, ...(eventi ? { eventi } : {}) });
  render(<App client={creaClient("http://api.prova", s.fetchFinto)} />);
  return s;
}

test("la pagina eventi è un modulo separato caricato solo a richiesta", async () => {
  const s = avvia(() => json(200, { eventi: [], cursore: 0, completo: true }));
  await screen.findByRole("button", { name: "Eventi" });
  expect(s.conteggio("GET", "/api/v1/eventi")).toBe(0);
  fireEvent.click(screen.getByRole("button", { name: "Eventi" }));
  expect(await screen.findByText("Nessun evento per questa sede.")).toBeTruthy();
  expect(s.conteggio("GET", "/api/v1/eventi")).toBe(1);
});

test("risposta 403 del backend: accesso negato e nessun dato mostrato", async () => {
  avvia(() => json(403, { detail: "negato", eventi: [{ event_id: "1", event_type: "segreto" }] }));
  fireEvent.click(await screen.findByRole("button", { name: "Eventi" }));
  expect((await screen.findByRole("alert")).textContent).toContain("accesso negato dal server (403)");
  expect(screen.queryByText("segreto")).toBeNull();
});

test("eventi mostrati solo come li restituisce il backend", async () => {
  avvia(() => json(200, { eventi: [{ event_id: "7", event_type: "visita.confermata", aggregate_id: "a", aggregate_version: 1, occurred_at: "x", kind: "event" }], cursore: 7, completo: true }));
  fireEvent.click(await screen.findByRole("button", { name: "Eventi" }));
  expect(await screen.findByText("visita.confermata")).toBeTruthy();
});
