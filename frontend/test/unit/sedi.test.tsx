// Pagina «Sedi» (W-STA-002, HCM-09 UI-CFG-02) su T/sites: elenco, creazione della Direzione, modifica con If-Match,
// 403/404/409/412/422, stati vuoto/errore e sola lettura. Fetch finto, nessuna rete, dati sintetici.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import type { Profilo } from "../../src/api/accesso";
import { creaClient } from "../../src/api/client";
import Sedi from "../../src/pagine/Sedi";
import { json, problema, sedeA, sedeB, TENANT } from "./servitore";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const radice = `/api/v1/tenants/${TENANT}/sites`;
interface Det { id: string; code: string; name: string; timezone: string; address: string | null; version: number; coordinates?: { x: number; y: number; quality: string } | null }
interface Opz { vuoto?: boolean; ruolo?: "direzione" | "amministrativo"; forza?: Record<string, () => Response | Promise<Response>> }

function monta(opz: Opz = {}) {
  const sedi: Det[] = opz.vuoto ? [] : [{ ...sedeA, address: "Via Roma 1", version: 2 }, { ...sedeB, address: null, version: 1 }];
  const chiamate: { metodo: string; percorso: string; ifMatch: string | null; corpo?: Record<string, unknown> }[] = [];
  const fetchFinto = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const r = input instanceof Request ? input : new Request(input, init);
    const percorso = new URL(r.url).pathname;
    const corpo = ["POST", "PATCH"].includes(r.method) ? ((await r.clone().json().catch(() => undefined)) as Record<string, unknown> | undefined) : undefined;
    chiamate.push({ metodo: r.method, percorso, ifMatch: r.headers.get("if-match"), ...(corpo ? { corpo } : {}) });
    const chiave = `${r.method} ${percorso}`;
    const forzata = opz.forza?.[chiave];
    if (forzata) return forzata();
    if (chiave === `GET ${radice}`) return json(200, { items: sedi.map(({ id, code, name, timezone }) => ({ id, code, name, timezone })) });
    if (chiave === `POST ${radice}`) {
      const c = corpo as { code: string; name: string; timezone: string; address?: string };
      if (sedi.some((s) => s.code.toLowerCase() === c.code.toLowerCase())) return problema(409, "codice_sede_esistente");
      if (c.timezone === "Marte/Olimpo") return json(422, { type: "x", title: "x", status: 422, code: "validazione", correlation_id: "c", field_errors: [{ field: "timezone", code: "value_error" }] });
      const nuova = { id: "cccccccc-0000-4000-8000-00000000000c", code: c.code, name: c.name, timezone: c.timezone, address: c.address ?? null, version: 1 };
      sedi.push(nuova);
      return json(201, nuova);
    }
    const m = new RegExp(`^${radice}/([^/]+)$`).exec(percorso);
    const sede = m ? sedi.find((s) => s.id === m[1]) : undefined;
    if (!sede) return problema(404, "sede_non_disponibile");
    if (r.method === "GET") return json(200, sede);
    if (r.method === "PATCH") {
      const h = r.headers.get("if-match");
      if (h === null) return problema(428, "if_match_mancante");
      if (Number(h.replace(/"/g, "")) !== sede.version) return problema(412, "versione_diversa");
      Object.assign(sede, corpo, { version: sede.version + 1 });
      return json(200, sede);
    }
    return problema(404, "non_trovato");
  });
  const sessioneScaduta = vi.fn();
  const suSediCambiate = vi.fn();
  const profilo = { tenant_id: TENANT, role: opz.ruolo ?? "direzione" } as Profilo;
  render(<Sedi client={creaClient("http://api.prova", fetchFinto)} profilo={profilo} sessioneScaduta={sessioneScaduta} suSediCambiate={suSediCambiate} />);
  return { chiamate, sedi, sessioneScaduta, suSediCambiate };
}
const clic = (n: string | RegExp) => fireEvent.click(screen.getByRole("button", { name: n }));
const scrivi = (etichetta: string | RegExp, valore: string) => fireEvent.change(screen.getByLabelText(etichetta), { target: { value: valore } });

test("elenco: codice, nome e fuso; la Direzione puo creare e modificare", async () => {
  monta();
  const t = await screen.findByRole("table", { name: "Sedi dell'azienda" });
  expect(within(t).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Codice", "Nome", "Fuso orario", "Azioni"]);
  expect(within(t).getByText("Sede Alfa")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Nuova sede" })).toBeTruthy();
  expect(screen.getByRole("button", { name: "Modifica Sede Beta" })).toBeTruthy();
});

test("stato vuoto, errore di rete e 503 dicono cosa fare", async () => {
  monta({ vuoto: true });
  expect(await screen.findByText(/Nessuna sede nel tuo ambito\. Usa «Nuova sede»/)).toBeTruthy();
  cleanup();
  monta({ forza: { [`GET ${radice}`]: () => { throw new TypeError("rete"); } } });
  expect((await screen.findByText(/server non raggiungibile/)).textContent).toContain("Il caricamento delle sedi non è stato eseguito");
  cleanup();
  monta({ forza: { [`GET ${radice}`]: () => problema(503, "servizio_non_disponibile") } });
  expect((await screen.findByText(/il servizio non è disponibile/)).textContent).toContain("Errore");
  cleanup();
  const a = monta({ forza: { [`GET ${radice}`]: () => problema(401, "non_autenticato") } });
  await waitFor(() => expect(a.sessioneScaduta).toHaveBeenCalled());
});

test("l'Amministrativo non vede «Nuova sede»; modifica con la delega e il server decide", async () => {
  monta({ ruolo: "amministrativo" });
  await screen.findByRole("table");
  expect(screen.queryByRole("button", { name: "Nuova sede" })).toBeNull();
  expect(screen.getByRole("button", { name: "Modifica Sede Alfa" })).toBeTruthy();
});

test("crea una sede: codice, nome, fuso e indirizzo; esito solo dopo la risposta e l'hub rilegge le sedi", async () => {
  const s = monta();
  await screen.findByRole("table");
  clic("Nuova sede");
  expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Nuova sede" }));
  expect((screen.getByRole("button", { name: "Crea la sede" }) as HTMLButtonElement).disabled).toBe(true);
  scrivi("Codice della sede", "SG");
  scrivi("Nome", "Sede Gamma");
  scrivi("Indirizzo (facoltativo)", " Via Po 3 ");
  clic("Crea la sede");
  expect(await screen.findByText("Fatto: sede Sede Gamma (SG) creata.")).toBeTruthy();
  expect(s.chiamate.find((c) => c.metodo === "POST")?.corpo).toEqual({ code: "SG", name: "Sede Gamma", timezone: "Europe/Rome", address: "Via Po 3" });
  expect(s.suSediCambiate).toHaveBeenCalledTimes(1);
  expect(await screen.findByText("SG")).toBeTruthy();
});

test("creazione: codice non valido senza chiamata; 409 codice gia usato; 422 fuso; 403 passa in sola lettura", async () => {
  const s = monta();
  await screen.findByRole("table");
  clic("Nuova sede");
  scrivi("Codice della sede", "S G!");
  scrivi("Nome", "Sede Gamma");
  clic("Crea la sede");
  expect((await screen.findByRole("alert")).textContent).toContain("Il codice non è valido");
  expect(s.chiamate.filter((c) => c.metodo === "POST")).toHaveLength(0);
  scrivi("Codice della sede", "sa"); // Sede Alfa e SA: maiuscole diverse
  clic("Crea la sede");
  expect((await screen.findByText(/esiste già una sede con questo codice/)).textContent).toContain("Errore");
  scrivi("Codice della sede", "SG");
  scrivi("Fuso orario", "Marte/Olimpo");
  clic("Crea la sede");
  expect((await screen.findByText(/Il fuso orario non è valido/)).textContent).toContain("Errore");
  expect(screen.queryByText(/Fatto:/)).toBeNull();
  cleanup();
  monta({ forza: { [`POST ${radice}`]: () => problema(403, "permesso_negato") } });
  await screen.findByRole("table");
  clic("Nuova sede");
  scrivi("Codice della sede", "SG");
  scrivi("Nome", "Sede Gamma");
  clic("Crea la sede");
  expect((await screen.findByText(/non consente di creare o modificare sedi/)).textContent).toContain("Errore");
  clic("Torna all'elenco");
  expect(await screen.findByText(/Sola lettura/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Nuova sede" })).toBeNull();
  expect(screen.queryByRole("button", { name: /^Modifica/ })).toBeNull();
});

test("modifica: parte dai dati del server, invia solo i campi cambiati con If-Match; indirizzo svuotato = null", async () => {
  const s = monta();
  fireEvent.click(await screen.findByRole("button", { name: "Modifica Sede Alfa" }));
  await screen.findByRole("heading", { name: "Sede Sede Alfa" });
  expect(screen.getByText("Codice (non si cambia)").nextSibling?.textContent).toBe("SA");
  expect(screen.queryByLabelText(/Codice/)).toBeNull();
  expect((screen.getByLabelText("Nome") as HTMLInputElement).value).toBe("Sede Alfa");
  expect((screen.getByRole("button", { name: "Salva la sede" }) as HTMLButtonElement).disabled).toBe(true);
  scrivi("Nome", "Sede Alfa Nord");
  scrivi("Indirizzo (facoltativo)", "");
  clic("Salva la sede");
  expect(await screen.findByText("Fatto: sede Sede Alfa Nord (SA) aggiornata.")).toBeTruthy();
  const p = s.chiamate.find((c) => c.metodo === "PATCH")!;
  expect(p.ifMatch).toBe('"2"');
  expect(p.corpo).toEqual({ name: "Sede Alfa Nord", address: null });
  expect(s.suSediCambiate).toHaveBeenCalledTimes(1);
});

test("modifica del fuso: serve una conferma che spiega l'effetto; 412 ricarica e la nuova versione serve al secondo tentativo", async () => {
  const s = monta();
  fireEvent.click(await screen.findByRole("button", { name: "Modifica Sede Beta" }));
  await screen.findByRole("heading", { name: "Sede Sede Beta" });
  scrivi("Fuso orario", "Europe/London");
  clic("Controlla il cambio di fuso");
  expect(screen.getByText(/cambia l'ora con cui questa sede vede turni, richieste e trasferimenti/)).toBeTruthy();
  expect(s.chiamate.filter((c) => c.metodo === "PATCH")).toHaveLength(0);
  s.sedi[1]!.version = 5; // un'altra persona l'ha modificata
  clic("Conferma il cambio di fuso");
  expect((await screen.findByText(/modificata da un'altra persona/)).textContent).toContain("Errore");
  expect(s.chiamate.filter((c) => c.metodo === "PATCH")[0]!.ifMatch).toBe('"1"');
  await waitFor(() => expect((screen.getByLabelText("Fuso orario") as HTMLInputElement).value).toBe("Europe/Rome")); // ricaricata
  scrivi("Fuso orario", "Europe/London");
  clic("Controlla il cambio di fuso");
  clic("Conferma il cambio di fuso");
  await screen.findByText(/Fatto: sede Sede Beta \(SB\) aggiornata\./);
  expect(s.chiamate.filter((c) => c.metodo === "PATCH")[1]!.ifMatch).toBe('"5"');
});

test("modifica: 404 uniforme e rete spiegati; nessun dato in storage", async () => {
  monta({ forza: { [`GET ${radice}/${sedeB.id}`]: () => problema(404, "sede_non_disponibile") } });
  fireEvent.click(await screen.findByRole("button", { name: "Modifica Sede Beta" }));
  expect((await screen.findByText(/non è più disponibile per il tuo accesso/)).textContent).toContain("Errore");
  clic("Torna all'elenco");
  await screen.findByRole("table");
  expect(Object.keys(localStorage)).toEqual([]);
  expect(Object.keys(sessionStorage)).toEqual([]);
});

test("coordinate: partono dai dati del server; si inviano solo se cambiano, con la qualita; vuote = null; controlli locali", async () => {
  const s = monta();
  fireEvent.click(await screen.findByRole("button", { name: "Modifica Sede Alfa" }));
  await screen.findByRole("heading", { name: "Sede Sede Alfa" });
  // senza coordinate: nessun invio se non cambia nulla, avviso che la ricerca non propone orari
  expect(screen.getByText(/Nessuna coordinata: la ricerca degli slot non potrà proporre orari/)).toBeTruthy();
  expect((screen.getByRole("button", { name: "Salva la sede" }) as HTMLButtonElement).disabled).toBe(true);
  // una sola coordinata o fuori intervallo: errore e pulsante spento, nessuna chiamata
  scrivi("Longitudine (gradi est)", "12,4964");
  expect(screen.getByText(/Scrivi sia la longitudine sia la latitudine/).textContent).toContain("Errore");
  expect((screen.getByRole("button", { name: "Salva la sede" }) as HTMLButtonElement).disabled).toBe(true);
  scrivi("Latitudine (gradi nord)", "91");
  expect(screen.getByText(/latitudine non è valida/).textContent).toContain("Errore");
  scrivi("Latitudine (gradi nord)", "41.9028");
  fireEvent.change(screen.getByLabelText("Qualità delle coordinate"), { target: { value: "alta" } });
  clic("Salva la sede");
  expect(await screen.findByText("Fatto: sede Sede Alfa (SA) aggiornata.")).toBeTruthy();
  const p = s.chiamate.filter((c) => c.metodo === "PATCH");
  expect(p).toHaveLength(1);
  expect(p[0]!.corpo).toEqual({ coordinates: { x: 12.4964, y: 41.9028, quality: "alta" } });
  // di nuovo in modifica: i valori arrivano dal server; svuotare entrambi = coordinates null
  fireEvent.click(await screen.findByRole("button", { name: "Modifica Sede Alfa" }));
  await screen.findByRole("heading", { name: "Sede Sede Alfa" });
  expect((screen.getByLabelText("Longitudine (gradi est)") as HTMLInputElement).value).toBe("12.4964");
  expect((screen.getByLabelText("Qualità delle coordinate") as HTMLSelectElement).value).toBe("alta");
  scrivi("Longitudine (gradi est)", "");
  scrivi("Latitudine (gradi nord)", "");
  clic("Salva la sede");
  await screen.findByText("Fatto: sede Sede Alfa (SA) aggiornata.");
  expect(s.chiamate.filter((c) => c.metodo === "PATCH")[1]!.corpo).toEqual({ coordinates: null });
});
