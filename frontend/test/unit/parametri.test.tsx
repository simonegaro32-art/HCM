// Pagina «Parametri» (W-CFG-004, UI-CFG-03): caricamento, origine, conferma, 422/412/401/403, reset, accessibilita.
// Fetch finto: nessuna rete. Il server e autoritativo: ogni esito di questi test viene dalla risposta finta.
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { components } from "@hcm/api-types";
import { afterEach, expect, test, vi } from "vitest";
import { creaClient } from "../../src/api/client";
import Lavoro from "../../src/componenti/Lavoro";
import { ProviderSede, type ContestoSede } from "../../src/contesto/sede";
import Parametri from "../../src/pagine/Parametri";
import { descrivi, ETICHETTE } from "../../src/parametri/etichette";
import { json, problema, sedeA, TENANT } from "./servitore";

type PA = components["schemas"]["ParametroAzienda"];
type PS = components["schemas"]["ParametroSede"];
type Def = components["schemas"]["DefinizionePubblica"];

afterEach(cleanup);

const defPercent: Def = { key: "travel_buffer_percent", datatype: "integer", unit: "percent", minimum: 0, maximum: 50, recommended_minimum: 5, recommended_maximum: 20, initial_value: 10, definition_version: 1, provisional: true };
const defOrario: Def = { key: "plan_check_d1_time", datatype: "time", unit: "time_of_day", minimum: "12:00", maximum: "20:00", recommended_minimum: "14:00", recommended_maximum: "18:00", initial_value: "16:00", definition_version: 1, provisional: true };
const defBool: Def = { key: "travel_buffer_enabled", datatype: "boolean", unit: null, minimum: null, maximum: null, recommended_minimum: null, recommended_maximum: null, initial_value: true, definition_version: 1, provisional: true };
const defIgnota: Def = { key: "chiave_<b>nuova</b>", datatype: "integer", unit: "minutes", minimum: 0, maximum: 9, recommended_minimum: 0, recommended_maximum: 9, initial_value: 1, definition_version: 1, provisional: true };

const storico = [{ revision_no: 1, value: 12, reset_to_inherited: false, created_at: "2026-12-01T09:30:00Z", actor_account_id: "33333333-3333-4333-8333-333333333333" }];
const pa = (definition: Def, value: PA["value"], over: Partial<PA> = {}): PA => ({ definition, value, origin: "initial", revision_no: 0, outside_recommended: false, history: [], ...over });
const ps = (definition: Def, value: PS["value"], over: Partial<PS> = {}): PS => ({
  definition, value, origin: "initial", inherited_value: value, inherited_origin: "initial", inherited_revision_no: 0, site_revision_no: 0, outside_recommended: false, history: [], ...over,
});

const URL_T = `/api/v1/tenants/${TENANT}/parameters`;
const URL_S = `/api/v1/tenants/${TENANT}/sites/${sedeA.id}/parameters`;

interface Chiamata { metodo: string; percorso: string; ifMatch: string | null; corpo?: Record<string, unknown> }
type Gestore = (r: Request, corpo: Record<string, unknown> | undefined) => Response | Promise<Response>;

function monta(gestori: Record<string, Gestore>) {
  const chiamate: Chiamata[] = [];
  const fetchFinto = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const r = input instanceof Request ? input : new Request(input, init);
    const percorso = new URL(r.url).pathname;
    const corpo = r.method === "PUT" ? ((await r.clone().json()) as Record<string, unknown>) : undefined;
    chiamate.push({ metodo: r.method, percorso, ifMatch: r.headers.get("if-match"), ...(corpo ? { corpo } : {}) });
    const g = gestori[`${r.method} ${percorso}`];
    return g ? g(r, corpo) : problema(404, "non_trovato");
  });
  const sessioneScaduta = vi.fn();
  const sedeNonValida = vi.fn();
  const contesto: ContestoSede = { tenantId: TENANT, accountId: "acc", sede: sedeA, leggiBozza: () => "", scriviBozza: () => {}, sessioneScaduta, sedeNonValida };
  const client = creaClient("http://api.prova", fetchFinto);
  const resa = render(<ProviderSede value={contesto}><Parametri client={client} /></ProviderSede>);
  return { chiamate, sessioneScaduta, sedeNonValida, ...resa, client, contesto };
}

const elencoS = (...v: PS[]) => ({ [`GET ${URL_S}`]: () => json(200, { items: v }) });
const elencoT = (...v: PA[]) => ({ [`GET ${URL_T}`]: () => json(200, { items: v }) });
const voce = async (nome: string) => within(await screen.findByRole("listitem", { name: nome }));
const clic = (n: string) => fireEvent.click(screen.getByRole("button", { name: n }));

test("catalogo: ogni chiave del contratto ha etichetta e spiegazione; chiave ignota mostrata in modo sicuro", () => {
  const dir = dirname(fileURLToPath(import.meta.url));
  const sorgente = readFileSync(join(dir, "..", "..", "..", "backend", "src", "hcm_backend", "parametri.py"), "utf8");
  const chiavi = [...sorgente.matchAll(/Definizione\(\s*"([a-z0-9_]+)"/g)].map((m) => m[1] as string);
  expect(chiavi.length).toBe(12);
  for (const k of chiavi) {
    const e = ETICHETTE[k];
    expect(e, k).toBeTruthy();
    expect(e!.etichetta.length).toBeGreaterThan(3);
    expect(e!.spiegazione.length).toBeGreaterThan(10);
    expect(descrivi(k).nota).toBe(true);
  }
  expect(Object.keys(ETICHETTE).sort()).toEqual([...chiavi].sort()); // nessuna etichetta orfana
  for (const k of ["__proto__", "constructor", "toString", "x"]) expect(descrivi(k).nota).toBe(false);
});

test("caricamento sede: valore efficace, origine, ereditato, intervalli, avviso fuori dal consigliato", async () => {
  monta({
    ...elencoS(
      ps(defPercent, 30, { origin: "site", site_revision_no: 2, inherited_value: 10, inherited_origin: "company", outside_recommended: true, history: storico }),
      ps(defOrario, "16:00"),
    ),
    [`GET ${URL_T}`]: () => problema(403, "ruolo_non_ammesso"),
  });
  const v = await voce("Margine di viaggio in percentuale");
  expect(v.getByText("30%")).toBeTruthy();
  expect(v.getByText("(valore di questa sede)")).toBeTruthy();
  expect(v.getByText("10%")).toBeTruthy(); // ereditato
  expect(v.getByText("(valore dell'azienda)")).toBeTruthy();
  expect(v.getByText("0% – 50%")).toBeTruthy();
  expect(v.getByText("5% – 20%")).toBeTruthy();
  expect(v.getByText("Intervallo consigliato (provvisorio)")).toBeTruthy();
  expect(v.getByText(/fuori dall'intervallo consigliato/).textContent).toContain("Attenzione");
  expect(v.getByText(/Percentuale che si aggiunge/)).toBeTruthy();
  const o = await voce("Orario del controllo del giorno prima");
  expect(o.getAllByText("(valore iniziale)").length).toBe(2);
  expect(o.queryByText(/fuori dall'intervallo consigliato/)).toBeNull();
  expect(o.queryByRole("button", { name: /Ripristina/ })).toBeNull(); // nessun override da togliere
  expect(v.getByRole("button", { name: /Ripristina il valore dell'azienda/ })).toBeTruthy();
  // storico leggibile
  expect(v.getByText("Impostato a 12%")).toBeTruthy();
});

test("403 su GET azienda: la scheda «Azienda» non si mostra; 200: si mostra", async () => {
  const a = monta({ ...elencoS(ps(defPercent, 10)), [`GET ${URL_T}`]: () => problema(403, "ruolo_non_ammesso") });
  await voce("Margine di viaggio in percentuale");
  await waitFor(() => expect(a.chiamate.some((c) => c.percorso === URL_T)).toBe(true));
  expect(screen.queryByRole("button", { name: "Azienda" })).toBeNull();
  expect(screen.getByRole("button", { name: "Sede attiva" })).toBeTruthy();
  cleanup();
  monta({ ...elencoS(ps(defPercent, 10)), ...elencoT(pa(defPercent, 12, { origin: "company", revision_no: 1 })) });
  fireEvent.click(await screen.findByRole("button", { name: "Azienda" }));
  const v = await voce("Margine di viaggio in percentuale");
  expect(v.getByText("12%")).toBeTruthy();
  expect(v.getByText("(valore dell'azienda)")).toBeTruthy();
  expect(v.queryByRole("button", { name: /Ripristina/ })).toBeNull();
});

test("modifica normale: validazione locale, conferma vecchio → nuovo, If-Match e corpo, esito solo dopo il server", async () => {
  let rispondi!: (r: Response) => void;
  const m = monta({
    ...elencoS(ps(defPercent, 10, { site_revision_no: 0 })),
    ...elencoT(),
    [`PUT ${URL_S}/travel_buffer_percent`]: () => new Promise<Response>((ok) => { rispondi = ok; }),
  });
  const v = await voce("Margine di viaggio in percentuale");
  fireEvent.click(v.getByRole("button", { name: "Modifica Margine di viaggio in percentuale" }));
  const campo = screen.getByLabelText(/Nuovo valore/);
  expect(campo.getAttribute("aria-describedby")).toBeTruthy();
  // validazione locale: nessuna chiamata
  fireEvent.change(campo, { target: { value: "abc" } });
  clic("Controlla la modifica");
  expect((await screen.findByRole("alert")).textContent).toContain("numero intero");
  expect(campo.getAttribute("aria-invalid")).toBe("true");
  fireEvent.change(campo, { target: { value: "51" } });
  clic("Controlla la modifica");
  expect((await screen.findByRole("alert")).textContent).toContain("tra 0% e 50%");
  fireEvent.change(campo, { target: { value: "10" } });
  clic("Controlla la modifica");
  expect((await screen.findByRole("alert")).textContent).toContain("uguale a quello attuale");
  fireEvent.change(campo, { target: { value: "15" } });
  clic("Controlla la modifica");
  const conf = screen.getByRole("group", { name: /Conferma della modifica/ });
  expect(conf.textContent).toContain("10% diventa 15%");
  expect(within(conf).queryByText(/fuori dall'intervallo consigliato/)).toBeNull();
  expect(m.chiamate.filter((c) => c.metodo === "PUT").length).toBe(0);
  fireEvent.click(within(conf).getByRole("button", { name: "Conferma e salva" }));
  await waitFor(() => expect((within(conf).getByRole("button", { name: "Conferma e salva" }) as HTMLButtonElement).disabled).toBe(true));
  expect(screen.queryByText(/valore salvato/)).toBeNull(); // nessun "salvato" prima della risposta
  rispondi(json(200, ps(defPercent, 15, { origin: "site", site_revision_no: 1, inherited_value: 10, history: storico })));
  expect((await screen.findByText(/valore salvato \(15%\)/)).textContent).toContain("Margine di viaggio in percentuale");
  const put = m.chiamate.find((c) => c.metodo === "PUT")!;
  expect(put.ifMatch).toBe('"0"');
  expect(put.corpo).toEqual({ value: 15, confirm_outside_recommended: false });
  expect((await voce("Margine di viaggio in percentuale")).getByText("(valore di questa sede)")).toBeTruthy();
});

test("fuori dal consigliato: la conferma lo dice e invia confirm_outside_recommended true", async () => {
  const m = monta({
    ...elencoS(ps(defPercent, 10, { site_revision_no: 4, origin: "site" })),
    ...elencoT(),
    [`PUT ${URL_S}/travel_buffer_percent`]: () => json(200, ps(defPercent, 25, { origin: "site", site_revision_no: 5, outside_recommended: true })),
  });
  const v = await voce("Margine di viaggio in percentuale");
  fireEvent.click(v.getByRole("button", { name: /^Modifica/ }));
  fireEvent.change(screen.getByLabelText(/Nuovo valore/), { target: { value: "25" } });
  clic("Controlla la modifica");
  const conf = screen.getByRole("group", { name: /Conferma della modifica/ });
  expect(within(conf).getByText(/fuori dall'intervallo consigliato \(5% – 20%, provvisorio\)/)).toBeTruthy();
  fireEvent.click(within(conf).getByRole("button", { name: "Salva fuori dal consigliato" }));
  await screen.findByText(/valore salvato \(25%\)/);
  expect(m.chiamate.find((c) => c.metodo === "PUT")).toMatchObject({ ifMatch: '"4"', corpo: { value: 25, confirm_outside_recommended: true } });
  expect((await voce("Margine di viaggio in percentuale")).getByText(/fuori dall'intervallo consigliato/)).toBeTruthy();
});

test("422 conferma_richiesta dal server: si torna alla conferma con l'avviso e si rinvia con la conferma", async () => {
  let n = 0;
  const m = monta({
    ...elencoS(ps(defPercent, 10)),
    ...elencoT(),
    [`PUT ${URL_S}/travel_buffer_percent`]: (_r, corpo) =>
      corpo?.confirm_outside_recommended !== true && n++ === 0
        ? json(422, { type: "about:blank", title: "t", status: 422, code: "validazione", correlation_id: "c", field_errors: [{ field: "confirm_outside_recommended", code: "conferma_richiesta" }] })
        : json(200, ps(defPercent, 15, { origin: "site", site_revision_no: 1 })),
  });
  const v = await voce("Margine di viaggio in percentuale");
  fireEvent.click(v.getByRole("button", { name: /^Modifica/ }));
  fireEvent.change(screen.getByLabelText(/Nuovo valore/), { target: { value: "15" } });
  clic("Controlla la modifica");
  clic("Conferma e salva");
  expect((await screen.findByRole("alert")).textContent).toContain("richiede di confermare");
  expect(screen.getByText(/Attenzione: il nuovo valore è fuori/)).toBeTruthy();
  clic("Salva fuori dal consigliato");
  await screen.findByText(/valore salvato/);
  expect(m.chiamate.filter((c) => c.metodo === "PUT").map((c) => c.corpo?.confirm_outside_recommended)).toEqual([false, true]);
});

test("422 fuori_limiti e margine_viaggio_incoerente: messaggi chiari, nessun salvataggio annunciato", async () => {
  let codice = "fuori_limiti";
  monta({
    ...elencoS(ps(defPercent, 10)),
    ...elencoT(),
    [`PUT ${URL_S}/travel_buffer_percent`]: () => json(422, { type: "x", title: "t", status: 422, code: "validazione", correlation_id: "c", field_errors: [{ field: "value", code: codice }] }),
  });
  const v = await voce("Margine di viaggio in percentuale");
  fireEvent.click(v.getByRole("button", { name: /^Modifica/ }));
  fireEvent.change(screen.getByLabelText(/Nuovo valore/), { target: { value: "15" } });
  clic("Controlla la modifica");
  clic("Conferma e salva");
  expect((await screen.findByRole("alert")).textContent).toContain("fuori dai limiti ammessi");
  expect(screen.getByLabelText(/Nuovo valore/)).toBeTruthy(); // si torna alla modifica
  codice = "margine_viaggio_incoerente";
  clic("Controlla la modifica");
  clic("Conferma e salva");
  await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("margine massimo non può essere inferiore"));
  expect(screen.queryByText(/valore salvato/)).toBeNull();
});

test("412: i dati si ricaricano e l'utente e avvisato", async () => {
  let letture = 0;
  monta({
    [`GET ${URL_S}`]: () => json(200, { items: [letture++ === 0 ? ps(defPercent, 10, { site_revision_no: 1, origin: "site" }) : ps(defPercent, 18, { site_revision_no: 2, origin: "site" })] }),
    ...elencoT(),
    [`PUT ${URL_S}/travel_buffer_percent`]: () => problema(412, "versione_cambiata"),
  });
  const v = await voce("Margine di viaggio in percentuale");
  fireEvent.click(v.getByRole("button", { name: /^Modifica/ }));
  fireEvent.change(screen.getByLabelText(/Nuovo valore/), { target: { value: "15" } });
  clic("Controlla la modifica");
  clic("Conferma e salva");
  expect((await screen.findByRole("alert")).textContent).toContain("cambiato da qualcun altro");
  const dopo = await voce("Margine di viaggio in percentuale");
  expect(dopo.getAllByText("18%").length).toBeGreaterThan(0);
  expect(screen.queryByText(/valore salvato/)).toBeNull();
});

test("ripristino: conferma, DELETE con If-Match della revisione di sede, poi valore dell'azienda", async () => {
  const m = monta({
    ...elencoS(ps(defPercent, 30, { origin: "site", site_revision_no: 3, inherited_value: 10, inherited_origin: "company", outside_recommended: true })),
    ...elencoT(),
    [`DELETE ${URL_S}/travel_buffer_percent`]: () => json(200, ps(defPercent, 10, { origin: "company", site_revision_no: 4, inherited_value: 10, inherited_origin: "company" })),
  });
  const v = await voce("Margine di viaggio in percentuale");
  fireEvent.click(v.getByRole("button", { name: /Ripristina il valore dell'azienda/ }));
  const conf = screen.getByRole("group", { name: /Conferma del ripristino/ });
  expect(conf.textContent).toContain("30%");
  expect(conf.textContent).toContain("10%");
  expect(m.chiamate.some((c) => c.metodo === "DELETE")).toBe(false);
  fireEvent.click(within(conf).getByRole("button", { name: "Conferma il ripristino" }));
  await screen.findByText(/ora questa sede usa il valore dell'azienda/);
  expect(m.chiamate.find((c) => c.metodo === "DELETE")?.ifMatch).toBe('"3"');
  const dopo = await voce("Margine di viaggio in percentuale");
  expect(dopo.queryByRole("button", { name: /Ripristina/ })).toBeNull();
  expect(dopo.queryByText(/fuori dall'intervallo consigliato/)).toBeNull();
});

test("409 nessun_override sul ripristino: ricarica e messaggio; 409 contesto diverso: torna alla scelta sede", async () => {
  let letture = 0;
  const m = monta({
    [`GET ${URL_S}`]: () => json(200, { items: [letture++ === 0 ? ps(defPercent, 30, { origin: "site", site_revision_no: 3 }) : ps(defPercent, 10)] }),
    ...elencoT(),
    [`DELETE ${URL_S}/travel_buffer_percent`]: () => problema(409, "nessun_override"),
  });
  const v = await voce("Margine di viaggio in percentuale");
  fireEvent.click(v.getByRole("button", { name: /Ripristina il valore dell'azienda/ }));
  clic("Conferma il ripristino");
  expect((await screen.findByRole("alert")).textContent).toContain("usa già quello dell'azienda");
  expect(m.sedeNonValida).not.toHaveBeenCalled();
  cleanup();
  const n = monta({
    ...elencoS(ps(defPercent, 30, { origin: "site", site_revision_no: 3 })),
    ...elencoT(),
    [`DELETE ${URL_S}/travel_buffer_percent`]: () => problema(409, "contesto_sede_diverso"),
  });
  const w = await voce("Margine di viaggio in percentuale");
  fireEvent.click(w.getByRole("button", { name: /Ripristina il valore dell'azienda/ }));
  clic("Conferma il ripristino");
  await waitFor(() => expect(n.sedeNonValida).toHaveBeenCalledWith(409));
});

test("401 sulla lettura e sulla scrittura: torna all'accesso", async () => {
  const a = monta({ [`GET ${URL_S}`]: () => problema(401, "non_autenticato"), [`GET ${URL_T}`]: () => problema(401, "non_autenticato") });
  await waitFor(() => expect(a.sessioneScaduta).toHaveBeenCalled());
  cleanup();
  const b = monta({
    ...elencoS(ps(defPercent, 10)),
    ...elencoT(),
    [`PUT ${URL_S}/travel_buffer_percent`]: () => problema(401, "non_autenticato"),
  });
  const v = await voce("Margine di viaggio in percentuale");
  fireEvent.click(v.getByRole("button", { name: /^Modifica/ }));
  fireEvent.change(screen.getByLabelText(/Nuovo valore/), { target: { value: "15" } });
  clic("Controlla la modifica");
  clic("Conferma e salva");
  await waitFor(() => expect(b.sessioneScaduta).toHaveBeenCalled());
});

test("scheda Azienda: PUT su T con If-Match della revisione aziendale; orario e booleano con il controllo adatto", async () => {
  const m = monta({
    ...elencoS(ps(defOrario, "16:00"), ps(defBool, true)),
    ...elencoT(pa(defOrario, "16:00", { revision_no: 2, origin: "company" }), pa(defBool, true)),
    [`PUT ${URL_T}/plan_check_d1_time`]: () => json(200, pa(defOrario, "19:00", { revision_no: 3, origin: "company", outside_recommended: true })),
    [`PUT ${URL_T}/travel_buffer_enabled`]: () => json(200, pa(defBool, false, { revision_no: 1, origin: "company" })),
  });
  fireEvent.click(await screen.findByRole("button", { name: "Azienda" }));
  const o = await voce("Orario del controllo del giorno prima");
  fireEvent.click(o.getByRole("button", { name: /^Modifica/ }));
  const campo = screen.getByLabelText("Nuovo valore") as HTMLInputElement;
  expect(campo.type).toBe("time");
  fireEvent.change(campo, { target: { value: "21:00" } });
  clic("Controlla la modifica");
  expect((await screen.findByRole("alert")).textContent).toContain("tra 12:00 e 20:00");
  fireEvent.change(campo, { target: { value: "19:00" } });
  clic("Controlla la modifica");
  expect(screen.getByRole("group", { name: /Conferma/ }).textContent).toContain("16:00 diventa 19:00");
  clic("Salva fuori dal consigliato");
  await screen.findByText(/valore salvato \(19:00\)/);
  expect(m.chiamate.find((c) => c.percorso === `${URL_T}/plan_check_d1_time`)).toMatchObject({ ifMatch: '"2"', corpo: { value: "19:00", confirm_outside_recommended: true } });
  const b = await voce("Margine di viaggio attivo");
  fireEvent.click(b.getByRole("button", { name: /^Modifica/ }));
  const radio = screen.getByRole("radio", { name: "Non attivo" });
  fireEvent.click(radio);
  clic("Controlla la modifica");
  expect(screen.getByRole("group", { name: /Conferma/ }).textContent).toContain("Attivo diventa Non attivo");
  clic("Conferma e salva");
  await screen.findByText(/Margine di viaggio attivo: valore salvato \(Non attivo\)/);
  expect(m.chiamate.find((c) => c.percorso === `${URL_T}/travel_buffer_enabled`)).toMatchObject({ ifMatch: '"0"', corpo: { value: false, confirm_outside_recommended: false } });
});

test("chiave ignota: testo neutro, markup non interpretato, sola lettura", async () => {
  monta({ ...elencoS(ps(defIgnota, 3)), ...elencoT() });
  const v = await voce("Parametro non ancora descritto");
  expect(v.getByText("chiave_<b>nuova</b>")).toBeTruthy(); // come testo, non come elemento
  expect(v.queryByRole("button", { name: /^Modifica/ })).toBeNull();
  expect(document.querySelector("b")).toBeNull();
});

test("stati: errore di rete e elenco vuoto", async () => {
  monta({ [`GET ${URL_S}`]: () => { throw new TypeError("rete"); }, ...elencoT() });
  expect((await screen.findByRole("alert")).textContent).toContain("Server non raggiungibile");
  cleanup();
  monta({ ...elencoS(), ...elencoT() });
  expect(await screen.findByText("Nessun parametro da mostrare.")).toBeTruthy();
});

test("raggiungibile dalla shell: voce «Parametri» nella navigazione della sede", async () => {
  const gestori = { ...elencoS(ps(defPercent, 10)), ...elencoT() };
  const m = monta(gestori);
  cleanup();
  const client = m.client;
  render(<ProviderSede value={m.contesto}><Lavoro client={client} vai={() => undefined} /></ProviderSede>);
  fireEvent.click(screen.getByRole("button", { name: "Parametri" }));
  expect((await screen.findByRole("heading", { name: "Parametri", level: 2 })).textContent).toBe("Parametri");
  await voce("Margine di viaggio in percentuale");
  expect(screen.getByRole("button", { name: "Parametri" }).getAttribute("aria-current")).toBe("page");
});
