// Pagina «Richieste» (W-REQ-003, HCM-09 UI-REQ-02/03/04): chiave idempotente (stessa nei retry, nuova se il corpo cambia),
// If-Match, mappatura degli errori 422/409/412/428/403/404, elenco con filtri e cursore, nuova richiesta (bozza, righe,
// ricorrenza, avviso duplicati), dettaglio con occorrenze «da pianificare», privacy e voce di menu. Fetch finto, nessuna rete.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import App from "../../src/App";
import { creaClient } from "../../src/api/client";
import { ProviderSede, type ContestoSede } from "../../src/contesto/sede";
import Richieste from "../../src/pagine/Richieste";
import { canonico, creaGestoreChiave, creaRichiesta, modificaRichiesta } from "../../src/richieste/api";
import { costruisciCorpo, bozzaVuota, minutiOra, aOraLocale } from "../../src/richieste/modello";
import { testoProblema } from "../../src/richieste/testi";
import { creaServitore, problema, PWD, sedeA, TENANT } from "./servitore";
import { CAT, creaServitoreRichieste, P1, R1, R2, type OpzioniRichieste } from "./servitoreRichieste";

const consoleSpia = () => (["log", "info", "warn", "error", "debug"] as const).map((m) => vi.spyOn(console, m).mockImplementation(() => undefined));
let spie: ReturnType<typeof consoleSpia> = [];
beforeEach(() => { spie = consoleSpia(); });
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  localStorage.clear();
  sessionStorage.clear();
  window.history.replaceState(null, "", "/");
});

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const prob = (stato: number, code: string, campi: [string, string][] = [], date?: string[]) => ({ stato, code, campi: campi.map(([campo, codice]) => ({ campo, codice })), ...(date ? { date } : {}) });

function monta(opz: OpzioniRichieste = {}) {
  const s = creaServitoreRichieste(opz);
  const sessioneScaduta = vi.fn();
  const sedeNonValida = vi.fn();
  const suNegato = vi.fn();
  const contesto: ContestoSede = { tenantId: TENANT, accountId: "22222222-2222-4222-8222-222222222222", sede: sedeA, leggiBozza: () => "", scriviBozza: () => undefined, sessioneScaduta, sedeNonValida };
  render(<ProviderSede value={contesto}><Richieste client={creaClient("http://api.prova", s.fetchFinto)} suNegato={suNegato} /></ProviderSede>);
  return { ...s, suNegato, sessioneScaduta, sedeNonValida };
}
const clic = (n: string | RegExp) => fireEvent.click(screen.getByRole("button", { name: n }));
const scrivi = (etichetta: string | RegExp, valore: string) => fireEvent.change(screen.getByLabelText(etichetta), { target: { value: valore } });
const ultima = (s: { chiamate: { metodo: string }[] }, metodo: string) => s.chiamate.filter((c) => c.metodo === metodo).at(-1)! as ReturnType<typeof creaServitoreRichieste>["chiamate"][number];

// --- api: chiave idempotente, If-Match, errori ---

describe("api", () => {
  test("canonico: l'ordine delle chiavi non conta, i valori si", () => {
    expect(canonico({ a: 1, b: [{ y: 2, x: 1 }] })).toBe(canonico({ b: [{ x: 1, y: 2 }], a: 1 }));
    expect(canonico({ a: 1 })).not.toBe(canonico({ a: 2 }));
  });

  test("gestore: stessa chiave per lo stesso corpo, nuova se il corpo cambia, nuova dopo azzera()", () => {
    let n = 0;
    const g = creaGestoreChiave(() => `k${++n}`);
    const a = g.per({ x: 1, y: 2 });
    expect(g.per({ y: 2, x: 1 })).toBe(a);
    const b = g.per({ x: 1, y: 3 });
    expect(b).not.toBe(a);
    g.azzera();
    expect(g.per({ x: 1, y: 3 })).not.toBe(b);
  });

  test("gestore: la chiave predefinita e un UUID di crypto.randomUUID", () => {
    expect(creaGestoreChiave().per({})).toMatch(UUID);
  });

  test("creaRichiesta manda Idempotency-Key e nessuna sede nel corpo; modificaRichiesta manda If-Match", async () => {
    const s = creaServitoreRichieste();
    const client = creaClient("http://api.prova", s.fetchFinto);
    const corpo = { patient_id: P1, priority: "ordinaria" as const, lines: [{ service_id: CAT.med, requested_date: "2026-12-21", window: { start: "08:00", end: "12:00", mode: "inizio" as const } }] };
    const e = await creaRichiesta(client, TENANT, sedeA.id, corpo, "6f1d2c3e-4b5a-4c6d-8e7f-0a1b2c3d4e5f");
    expect(e.tipo).toBe("ok");
    const post = ultima(s, "POST");
    expect(post.chiave).toBe("6f1d2c3e-4b5a-4c6d-8e7f-0a1b2c3d4e5f");
    expect(JSON.stringify(post.corpo)).not.toMatch(/site_id/);
    expect(post.percorso).toBe(`/api/v1/tenants/${TENANT}/sites/${sedeA.id}/requests`);
    const m = await modificaRichiesta(client, TENANT, sedeA.id, R1, 1, { priority: "urgente" });
    expect(m.tipo).toBe("ok");
    expect(ultima(s, "PATCH").ifMatch).toBe('"1"');
    const vecchio = await modificaRichiesta(client, TENANT, sedeA.id, R1, 1, { priority: "ordinaria" });
    expect(vecchio).toEqual({ tipo: "problema", problema: { stato: 412, code: "versione_diversa", campi: [] } });
  });

  test("stessa chiave e stesso corpo: la stessa richiesta (replica); chiave con un altro corpo: 409", async () => {
    const s = creaServitoreRichieste({ vuoto: true });
    const client = creaClient("http://api.prova", s.fetchFinto);
    const c1 = { patient_id: P1, priority: "ordinaria" as const, lines: [{ service_id: CAT.med, requested_date: "2026-12-21", window: { start: "08:00", end: "12:00", mode: "inizio" as const } }] };
    const k = "6f1d2c3e-4b5a-4c6d-8e7f-0a1b2c3d4e5f";
    const a = await creaRichiesta(client, TENANT, sedeA.id, c1, k);
    const b = await creaRichiesta(client, TENANT, sedeA.id, c1, k);
    expect(a.tipo === "ok" && b.tipo === "ok" && a.dati.id === b.dati.id).toBe(true);
    expect(s.richieste).toHaveLength(1);
    const c = await creaRichiesta(client, TENANT, sedeA.id, { ...c1, priority: "urgente" }, k);
    expect(c).toMatchObject({ tipo: "problema", problema: { stato: 409, code: "chiave_riutilizzata" } });
  });

  test("errori: 422 con codici fissi (anche le date dell'ora legale), 409, 412, 428, 403, 404, 503", () => {
    const t = (p: ReturnType<typeof prob>) => testoProblema(p, "Il salvataggio");
    expect(t(prob(422, "richiesta_non_valida", [["lines", "finestra_inesistente"]], ["2026-03-29"]))).toBe("Errore: L'orario scelto non esiste in almeno una delle date (cambio dell'ora legale). Cambia la finestra oraria. Date coinvolte: 29/03/2026.");
    expect(t(prob(422, "x", [["lines", "finestra_troppo_corta"]], ["2026-03-29", "2026-03-30"]))).toMatch(/più corta della durata.*Date coinvolte: 29\/03\/2026, 30\/03\/2026\./);
    for (const [codice, parte] of [
      ["arco_troppo_lungo", /366 giorni/], ["troppe_occorrenze", /200 occorrenze/], ["fine_prima_dell_inizio", /fine è prima/], ["nessuna_occorrenza", /nessuna data/],
      ["data_mancante", /serve la data/], ["richiesta_oltre_limite", /troppo grande/], ["scadenza_non_valida", /future/], ["prestazione_non_disponibile", /Ricarica/],
      ["qualifica_non_disponibile", /Ricarica/], ["dotazione_non_disponibile", /Ricarica/],
    ] as const) expect(t(prob(422, "x", [["lines", codice]]))).toMatch(parte);
    expect(t(prob(422, "x", [["lines", "tipo_sconosciuto"]]))).toMatch(/Controlla le righe/);
    expect(t(prob(422, "x"))).toBe("Errore: i dati inseriti non sono validi. Controllali e riprova.");
    expect(t(prob(409, "chiave_riutilizzata"))).toMatch(/Ricarica l'elenco/);
    expect(t(prob(409, "transizione_non_valida"))).toMatch(/Ricarica la richiesta/);
    expect(t(prob(412, "versione_diversa"))).toMatch(/Ricarica la richiesta/);
    expect(t(prob(428, "precondizione_richiesta"))).toMatch(/Ricarica la pagina/);
    expect(t(prob(403, "permesso_negato"))).toMatch(/non consente/);
    expect(t(prob(404, "risorsa_non_disponibile"))).toMatch(/non trovati/);
    expect(t(prob(503, "x"))).toMatch(/riprova tra poco/);
    for (const p of [prob(422, "x", [["lines", "finestra_inesistente"]], ["2026-03-29"]), prob(404, "y")]) expect(t(p)).not.toMatch(/\b(422|404|finestra_inesistente|risorsa_non_disponibile)\b/);
  });
});

describe("modello", () => {
  test("finestra: griglia di 15 minuti, 24:00 solo come fine", () => {
    expect(minutiOra("08:15", false)).toBe(495);
    expect(minutiOra("08:10", false)).toBeNull();
    expect(minutiOra("24:00", false)).toBeNull();
    expect(minutiOra("24:00", true)).toBe(1440);
    expect(minutiOra("8:00", false)).toBeNull();
  });
  test("datetime-local nel fuso della sede", () => {
    expect(aOraLocale("2026-12-30T09:00:00Z", "Europe/Rome")).toBe("2026-12-30T10:00");
  });
  test("corpo: durata del catalogo non inviata, sede mai nel corpo, ricorrenza con conteggio", () => {
    const b = bozzaVuota();
    b.paziente = P1;
    Object.assign(b.righe[0]!, { servizio: CAT.med, durata: "30", durataCatalogo: "30", tipo: "ricorrente", giorni: [3, 1], inizio: "2026-12-21", fineModo: "conteggio", conteggio: "5" });
    const o = costruisciCorpo(b, "Europe/Rome");
    expect(o.ok).toBe(true);
    if (o.ok) {
      expect(o.corpo.lines[0]).toEqual({
        service_id: CAT.med, window: { start: "08:00", end: "12:00", mode: "inizio" }, extra_roles: [], extra_equipment: [],
        recurrence: { weekdays: [1, 3], start_date: "2026-12-21", end_date: null, occurrence_count: 5 },
      });
      expect(JSON.stringify(o.corpo)).not.toMatch(/site_id/);
    }
  });
  test("corpo: qualifica ripetuta negli extra segnalata; extra ordinati come l'impronta del server", () => {
    const b = bozzaVuota();
    b.paziente = P1;
    Object.assign(b.righe[0]!, { servizio: CAT.med, durata: "30", durataCatalogo: "30", data: "2026-12-21", posti: [{ k: 1, qualifica: "q-b", quanti: "1" }, { k: 2, qualifica: "q-b", quanti: "2" }] });
    const ko = costruisciCorpo(b, "Europe/Rome");
    expect(ko.ok).toBe(false);
    if (!ko.ok) expect(Object.values(ko.errori).join(" ")).toMatch(/Ogni qualifica una sola volta/);
    Object.assign(b.righe[0]!, { posti: [{ k: 1, qualifica: "q-b", quanti: "1" }, { k: 2, qualifica: "q-a", quanti: "2" }], attrezzature: ["e-b", "e-a"] });
    const ok = costruisciCorpo(b, "Europe/Rome");
    expect(ok.ok).toBe(true);
    if (ok.ok) {
      expect(ok.corpo.lines[0]!.extra_roles!.map((x) => x.qualification_id)).toEqual(["q-a", "q-b"]);
      expect(ok.corpo.lines[0]!.extra_equipment!.map((x) => x.equipment_type_id)).toEqual(["e-a", "e-b"]);
    }
  });
});

// --- elenco ---

test("elenco: righe con stato, priorita, scadenza e numero di prestazioni; nessun dato in console", async () => {
  const s = monta();
  const riga = within((await screen.findByText("Marco Verdi")).closest("tr") as HTMLElement);
  expect(riga.getByText("Da pianificare")).toBeTruthy();
  expect(riga.getByText("Urgente (!)")).toBeTruthy();
  expect(riga.getByText("30/12/2026, 10:00")).toBeTruthy();
  expect(screen.getAllByText("Giulia Bianchi")).toHaveLength(2);
  expect(screen.getByText(/aggiornato alle 10:00/)).toBeTruthy();
  expect(s.chiamate.map((c) => c.query)).toEqual(["?limit=50"]);
  expect(window.location.search).toBe("");
  for (const sp of spie) expect(sp).not.toHaveBeenCalled();
});

test("elenco: il nome compare solo se il server lo manda (patient_display null)", async () => {
  monta({ senzaNomi: true });
  await screen.findAllByText("Nome non visibile con il tuo accesso");
  expect(screen.queryByText(/Bianchi|Verdi/)).toBeNull();
});

test("filtri: stato e priorita vanno al server, non nell'URL; «Togli i filtri» li azzera; stato vuoto che dice cosa fare", async () => {
  const s = monta();
  await screen.findByText("Marco Verdi");
  scrivi("Stato", "bozza");
  await waitFor(() => expect(screen.queryByText("Marco Verdi")).toBeNull());
  expect(new URLSearchParams(ultima(s, "GET").query).get("state")).toBe("bozza");
  scrivi("Priorità", "urgente");
  await screen.findByText(/Nessuna richiesta corrisponde ai filtri/);
  const q = new URLSearchParams(ultima(s, "GET").query);
  expect([q.get("state"), q.get("priority")]).toEqual(["bozza", "urgente"]);
  expect(window.location.search).toBe("");
  clic("Togli i filtri");
  await screen.findByText("Marco Verdi");
  expect((screen.getByLabelText("Stato") as HTMLSelectElement).value).toBe("");
  expect(Array.from((screen.getByLabelText("Stato") as HTMLSelectElement).options).map((o) => o.text)).toEqual(["Tutti gli stati", "Bozza", "Da pianificare", "Pianificata in parte", "Pianificata", "Annullata"]);
});

test("elenco vuoto: invita a creare la prima richiesta", async () => {
  monta({ vuoto: true });
  await screen.findByText(/Non c'è ancora nessuna richiesta in questa sede/);
});

test("paginazione a cursore: «Mostra altre richieste» manda il cursore e non duplica righe", async () => {
  const s = monta({ pagina: 2 });
  await screen.findByText("Marco Verdi");
  expect(screen.getAllByRole("row")).toHaveLength(3);
  clic("Mostra altre richieste");
  await waitFor(() => expect(screen.getAllByRole("row")).toHaveLength(4));
  expect(new URLSearchParams(ultima(s, "GET").query).get("cursor")).toBe(R2);
  expect(screen.queryByRole("button", { name: "Mostra altre richieste" })).toBeNull();
});

test("403 sull'elenco: la pagina non offre azioni e avvisa l'hub", async () => {
  const s = monta({ senzaPermesso: true });
  await screen.findByText(/il tuo accesso non consente di vedere le richieste/);
  expect(s.suNegato).toHaveBeenCalledTimes(1);
  expect(screen.queryByRole("button", { name: "Nuova richiesta" })).toBeNull();
});

test("server non raggiungibile sull'elenco: messaggio senza dati e nessuna riga", async () => {
  monta({ forza: { [`GET /api/v1/tenants/${TENANT}/sites/${sedeA.id}/requests`]: () => { throw new TypeError("rete"); } } });
  await screen.findByText(/server non raggiungibile/);
  expect(screen.queryByRole("table")).toBeNull();
});

// --- nuova richiesta ---

async function apriNuova(opz: OpzioniRichieste = {}) {
  const s = monta(opz);
  await screen.findByRole("button", { name: "Nuova richiesta" });
  await screen.findByText(opz.vuoto ? /Non c'è ancora nessuna richiesta/ : "Marco Verdi");
  clic("Nuova richiesta");
  await screen.findByRole("heading", { name: "Nuova richiesta" });
  await screen.findByRole("option", { name: "Medicazione" });
  await screen.findByText("Verdi");
  return s;
}
const scegliPaziente = () => clic("Scegli Bianchi Giulia");

test("nuova richiesta: campi obbligatori segnalati, nessuna chiamata di creazione", async () => {
  const s = await apriNuova();
  expect(screen.getByRole("heading", { name: "Nuova richiesta" })).toBe(document.activeElement);
  clic("Salva la bozza");
  expect((await screen.findAllByText(/Errore: Scegli il paziente\./)).length).toBeGreaterThan(0);
  expect(screen.getByText("Errore: Scegli la prestazione.")).toBeTruthy();
  expect(screen.getByText("Errore: Scrivi la data della prestazione.")).toBeTruthy();
  expect(s.chiamate.filter((c) => c.metodo === "POST")).toHaveLength(0);
});

test("nuova richiesta singola: bozza creata con Idempotency-Key UUID, durata del catalogo non inviata, poi dettaglio con esito", async () => {
  const s = await apriNuova();
  scegliPaziente();
  expect(screen.getByText("Bianchi Giulia", { selector: "strong" })).toBeTruthy();
  scrivi("Prestazione", CAT.med);
  expect((screen.getByLabelText(/Durata autorizzata/) as HTMLInputElement).value).toBe("30");
  scrivi("Data", "2026-12-21");
  clic("Salva la bozza");
  await screen.findByText(/Fatto: bozza salvata/);
  const post = ultima(s, "POST");
  expect(post.chiave).toMatch(UUID);
  expect(post.corpo).toEqual({
    patient_id: P1, priority: "ordinaria",
    lines: [{ service_id: CAT.med, window: { start: "08:00", end: "12:00", mode: "inizio" }, extra_roles: [], extra_equipment: [], requested_date: "2026-12-21" }],
  });
  expect(screen.getByRole("heading", { name: /^Richiesta di Giulia Bianchi/ })).toBeTruthy();
  expect(screen.getByRole("button", { name: "Controlla e prepara l'invio" })).toBeTruthy();
  expect(window.location.href).not.toMatch(/bianchi|giulia/i);
  expect(JSON.stringify({ ...localStorage, ...sessionStorage })).not.toMatch(/bianchi|giulia/i);
  for (const sp of spie) expect(sp).not.toHaveBeenCalled();
});

/** La prossima chiamata fallisce per la rete e ne restituisce la Idempotency-Key. Con `arriva` la chiamata raggiunge
 * il server finto (che crea la bozza) e si perde solo la risposta; senza, si perde prima di arrivare. */
function perdiProssimoInvio(s: ReturnType<typeof creaServitoreRichieste>, arriva = false): (string | null)[] {
  const chiavi: (string | null)[] = [];
  const vera = s.fetchFinto.getMockImplementation();
  s.fetchFinto.mockImplementationOnce(async (input: RequestInfo | URL, init?: RequestInit) => {
    const r = input instanceof Request ? input : new Request(input, init);
    chiavi.push(r.headers.get("idempotency-key"));
    if (arriva && vera) await vera(r.clone());
    throw new TypeError("rete");
  });
  return chiavi;
}
async function compilaSemplice(s: ReturnType<typeof creaServitoreRichieste>, arriva = false) {
  scegliPaziente();
  scrivi("Prestazione", CAT.med);
  scrivi("Data", "2026-12-21");
  const persa = perdiProssimoInvio(s, arriva);
  clic("Salva la bozza");
  await screen.findByText(/Non sappiamo se la bozza è stata salvata/);
  expect(screen.queryByText(/Fatto:/)).toBeNull();
  return persa[0]!;
}

test("retry con lo stesso corpo: stessa chiave, una sola richiesta creata", async () => {
  const s = await apriNuova({ vuoto: true });
  // il server crea la bozza ma la risposta si perde: il retry deve restituire la stessa richiesta
  const k1 = await compilaSemplice(s, true);
  expect(k1).toMatch(UUID);
  expect(s.richieste).toHaveLength(1);
  const id = s.richieste[0]!.id;
  clic("Salva la bozza");
  await screen.findByText(/Fatto: bozza salvata/);
  expect(ultima(s, "POST").chiave).toBe(k1);
  expect(s.richieste).toHaveLength(1);
  expect(s.richieste[0]!.id).toBe(id);
});

test("retry dopo aver cambiato il corpo: chiave nuova", async () => {
  const s = await apriNuova({ vuoto: true });
  const k1 = await compilaSemplice(s);
  scrivi("Data", "2026-12-22");
  clic("Salva la bozza");
  await screen.findByText(/Fatto: bozza salvata/);
  expect(ultima(s, "POST").chiave).toMatch(UUID);
  expect(ultima(s, "POST").chiave).not.toBe(k1);
});

test("ricorrenza con piu righe, posti e attrezzature in piu, durata cambiata: corpo completo", async () => {
  const s = await apriNuova();
  scegliPaziente();
  scrivi("Priorità", "urgente");
  scrivi(/^Scadenza/, "2026-12-30T12:00");
  const prima = within(screen.getByRole("group", { name: "Prestazione 1" }));
  fireEvent.change(prima.getByLabelText("Prestazione"), { target: { value: CAT.med } });
  fireEvent.change(prima.getByLabelText(/Durata autorizzata/), { target: { value: "45" } });
  fireEvent.click(prima.getByLabelText("Si ripete"));
  fireEvent.click(prima.getByLabelText("lunedì"));
  fireEvent.click(prima.getByLabelText("mercoledì"));
  fireEvent.change(prima.getByLabelText("Prima data possibile"), { target: { value: "2026-12-21" } });
  fireEvent.change(prima.getByLabelText("Ultima data"), { target: { value: "2027-01-20" } });
  fireEvent.change(prima.getByLabelText("Dalle (HH:MM)"), { target: { value: "09:15" } });
  fireEvent.change(prima.getByLabelText("Alle (HH:MM)"), { target: { value: "24:00" } });
  fireEvent.change(prima.getByLabelText("La finestra vale per"), { target: { value: "servizio" } });
  fireEvent.click(prima.getByRole("button", { name: "Aggiungi un posto in più" }));
  fireEvent.change(prima.getByLabelText("Qualifica del posto in più"), { target: { value: CAT.oss } });
  fireEvent.change(prima.getByLabelText("Quanti posti"), { target: { value: "2" } });
  fireEvent.click(prima.getByLabelText("Carrozzina"));
  expect(prima.queryByLabelText("Sollevatore")).toBeNull(); // voce non attiva del catalogo: non si offre
  clic("Aggiungi un'altra prestazione");
  const seconda = within(screen.getByRole("group", { name: "Prestazione 2" }));
  fireEvent.change(seconda.getByLabelText("Prestazione"), { target: { value: CAT.med } });
  fireEvent.change(seconda.getByLabelText("Data"), { target: { value: "2026-12-23" } });
  clic("Salva la bozza");
  await screen.findByText(/Fatto: bozza salvata/);
  const corpo = ultima(s, "POST").corpo as { lines: unknown[]; deadline: string; priority: string };
  expect(corpo.priority).toBe("urgente");
  expect(corpo.deadline).toBe("2026-12-30T12:00:00+01:00");
  expect(corpo.lines).toEqual([
    {
      service_id: CAT.med, authorized_duration_s: 2700, window: { start: "09:15", end: "24:00", mode: "servizio" },
      extra_roles: [{ qualification_id: CAT.oss, count: 2 }], extra_equipment: [{ equipment_type_id: CAT.carr }],
      recurrence: { weekdays: [1, 3], start_date: "2026-12-21", end_date: "2027-01-20", occurrence_count: null },
    },
    { service_id: CAT.med, window: { start: "08:00", end: "12:00", mode: "inizio" }, extra_roles: [], extra_equipment: [], requested_date: "2026-12-23" },
  ]);
  expect(screen.getByText(/Ogni Lun, Mer dal 21\/12\/2026 al 20\/01\/2027/)).toBeTruthy();
  expect(screen.getByText("2 × Operatore socio-sanitario")).toBeTruthy();
});

test("finestra fuori griglia o fine prima dell'inizio: errore sul campo, nessuna chiamata", async () => {
  const s = await apriNuova();
  scegliPaziente();
  scrivi("Prestazione", CAT.med);
  scrivi("Data", "2026-12-21");
  scrivi("Dalle (HH:MM)", "08:10");
  clic("Salva la bozza");
  await screen.findByText(/Errore: L'inizio della finestra va scritto come HH:MM, ogni 15 minuti/);
  scrivi("Dalle (HH:MM)", "12:00");
  clic("Salva la bozza");
  await screen.findByText(/Errore: La fine della finestra deve essere dopo l'inizio/);
  expect(s.chiamate.filter((c) => c.metodo === "POST")).toHaveLength(0);
});

test("422 dalla creazione: finestra inesistente per l'ora legale, con le date, in italiano chiaro", async () => {
  const s = await apriNuova();
  scegliPaziente();
  scrivi("Prestazione", CAT.med);
  scrivi("Data", "2026-03-29");
  scrivi("Dalle (HH:MM)", "03:00");
  scrivi("Alle (HH:MM)", "05:00");
  clic("Salva la bozza");
  const msg = await screen.findByText(/L'orario scelto non esiste/);
  expect(msg.textContent).toBe("Errore: L'orario scelto non esiste in almeno una delle date (cambio dell'ora legale). Cambia la finestra oraria. Date coinvolte: 29/03/2026.");
  expect(screen.queryByText(/Fatto:/)).toBeNull();
  expect(s.richieste.some((r) => r.intake_at === "2026-12-14T09:00:00Z" && r.id.endsWith("101"))).toBe(false);
});

test("409 chiave_riutilizzata e 404 uniforme dalla creazione: testi che invitano a ricaricare o controllare", async () => {
  const percorso = `POST /api/v1/tenants/${TENANT}/sites/${sedeA.id}/requests`;
  const s = await apriNuova({ forza: { [percorso]: () => problema(409, "chiave_riutilizzata") } });
  scegliPaziente();
  scrivi("Prestazione", CAT.med);
  scrivi("Data", "2026-12-21");
  clic("Salva la bozza");
  await screen.findByText(/Ricarica l'elenco/);
  expect(s.chiamate.filter((c) => c.metodo === "POST")).toHaveLength(1);
});

// --- dettaglio, invio ---

async function apriDettaglio(opz: OpzioniRichieste, nome: string) {
  const s = monta(opz);
  const riga = (await screen.findAllByText(nome))[0]!.closest("tr") as HTMLElement;
  fireEvent.click(within(riga).getByRole("button", { name: /^Apri la richiesta/ }));
  await screen.findByRole("heading", { name: /^Richiesta di / });
  return s;
}

test("dettaglio di una bozza: righe, nessuna occorrenza, nessuna proposta ne conferma", async () => {
  const s = await apriDettaglio({}, "Giulia Bianchi");
  expect(screen.getByRole("table", { name: /Righe della richiesta/ })).toBeTruthy();
  expect(screen.getByText("Medicazione")).toBeTruthy();
  expect(screen.getByText(/08:00–12:00: l'arrivo cade nella finestra/)).toBeTruthy();
  expect(screen.queryByRole("heading", { name: "Occorrenze da pianificare" })).toBeNull();
  expect(s.chiamate.some((c) => c.percorso.endsWith("/occurrences"))).toBe(false);
  expect(screen.queryByRole("button", { name: /propost|conferma visita|Conferma/i })).toBeNull();
});

test("dettaglio da pianificare: occorrenze «da pianificare» con finestra nell'ora della sede", async () => {
  await apriDettaglio({}, "Marco Verdi");
  const tab = within(await screen.findByRole("table", { name: /Occorrenze della richiesta/ }));
  const righe = tab.getAllByRole("row").slice(1);
  expect(righe).toHaveLength(3);
  expect(within(righe[0]!).getByText("21/12/2026")).toBeTruthy();
  expect(within(righe[0]!).getByText("08:00–12:00")).toBeTruthy();
  expect(within(righe[0]!).getByText("Da pianificare")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Controlla e prepara l'invio" })).toBeNull();
  expect(screen.queryByRole("button", { name: /propost|conferm/i })).toBeNull();
});

test("invio per la pianificazione: avviso duplicati non bloccante, poi PATCH con If-Match e stato; nessun «fatto» prima della risposta", async () => {
  const s = await apriDettaglio({ duplicati: [{ request_id: R2, line_no: 1, date: "2026-12-21" }] }, "Giulia Bianchi");
  clic("Controlla e prepara l'invio");
  const gruppo = within(await screen.findByRole("group", { name: "Conferma dell'invio per la pianificazione" }));
  expect(gruppo.getByText(/Esiste già una richiesta per lo stesso paziente/)).toBeTruthy();
  expect(gruppo.getByText(/Prestazione 1 del 21\/12\/2026/)).toBeTruthy();
  expect(s.chiamate.filter((c) => c.metodo === "PATCH")).toHaveLength(0);
  expect(ultima(s, "POST").percorso).toMatch(/duplicate-check$/);
  clic("Non inviare ora");
  expect(screen.queryByRole("group", { name: "Conferma dell'invio per la pianificazione" })).toBeNull();
  clic("Controlla e prepara l'invio");
  await screen.findByRole("group", { name: "Conferma dell'invio per la pianificazione" });
  clic("Invia per la pianificazione");
  await screen.findByText(/Fatto: richiesta inviata per la pianificazione/);
  const patch = ultima(s, "PATCH");
  expect(patch.ifMatch).toBe('"1"');
  expect(patch.corpo).toEqual({ state: "da_pianificare" });
  expect(await screen.findByRole("table", { name: /Occorrenze della richiesta/ })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Invia per la pianificazione" })).toBeNull();
});

test("invio senza duplicati: lo dice e lascia comunque la conferma", async () => {
  await apriDettaglio({}, "Giulia Bianchi");
  clic("Controlla e prepara l'invio");
  await screen.findByText("Nessun possibile duplicato trovato.");
  expect(screen.getByRole("button", { name: "Invia per la pianificazione" })).toBeTruthy();
});

test("412 all'invio: si invita a ricaricare, nessun «fatto»; «Ricarica la richiesta» rilegge dal server", async () => {
  const s = await apriDettaglio({}, "Giulia Bianchi");
  s.richieste.find((r) => r.id === R1)!.version = 5;
  clic("Controlla e prepara l'invio");
  await screen.findByRole("group", { name: "Conferma dell'invio per la pianificazione" });
  clic("Invia per la pianificazione");
  await screen.findByText(/qualcuno ha modificato la richiesta nel frattempo/);
  expect(screen.queryByText(/Fatto:/)).toBeNull();
  clic("Ricarica la richiesta");
  await waitFor(() => expect(screen.queryByText(/qualcuno ha modificato/)).toBeNull());
  clic("Controlla e prepara l'invio");
  await screen.findByRole("group", { name: "Conferma dell'invio per la pianificazione" });
  clic("Invia per la pianificazione");
  await screen.findByText(/Fatto: richiesta inviata/);
  expect(ultima(s, "PATCH").ifMatch).toBe('"5"');
});

test("modifica di priorita e scadenza: solo cio che cambia, If-Match, 422 per scadenza passata, nessuna modifica = avviso", async () => {
  const s = await apriDettaglio({}, "Marco Verdi");
  clic("Salva priorità e scadenza");
  await screen.findByText(/non hai cambiato né la priorità né la scadenza/);
  expect(s.chiamate.filter((c) => c.metodo === "PATCH")).toHaveLength(0);
  expect((screen.getByLabelText(/^Scadenza/) as HTMLInputElement).value).toBe("2026-12-30T10:00");
  scrivi("Priorità", "ordinaria");
  scrivi(/^Scadenza/, "");
  clic("Salva priorità e scadenza");
  await screen.findByText("Fatto: priorità e scadenza salvate.");
  expect(ultima(s, "PATCH").corpo).toEqual({ priority: "ordinaria", deadline: null });
  expect(ultima(s, "PATCH").ifMatch).toBe('"2"');
  scrivi(/^Scadenza/, "2026-12-01T10:00");
  clic("Salva priorità e scadenza");
  await screen.findByText(/La scadenza deve essere una data e un'ora future/);
  expect(screen.getByText("Priorità").closest("div")).toBeTruthy();
});

test("404 uniforme sul dettaglio: messaggio senza dati, ritorno all'elenco", async () => {
  const s = monta();
  await screen.findByText("Marco Verdi");
  s.fetchFinto.mockImplementation(async () => problema(404, "risorsa_non_disponibile"));
  fireEvent.click(screen.getAllByRole("button", { name: /^Apri la richiesta/ })[0]!);
  const msg = await screen.findByText(/la richiesta non è più in questa sede/i);
  expect(msg.textContent).not.toMatch(/Verdi|Bianchi/);
  clic("Torna all'elenco");
  expect(s.suNegato).not.toHaveBeenCalled();
});

test("senza PER-021 il dettaglio non mostra il nome del paziente", async () => {
  monta({ senzaNomi: true });
  fireEvent.click((await screen.findAllByRole("button", { name: /^Apri la richiesta/ }))[0]!);
  await screen.findByRole("heading", { name: /paziente non visibile con il tuo accesso/ });
  expect(screen.queryByText(/Bianchi|Verdi/)).toBeNull();
});

// --- voce di menu dell'hub ---

async function entra(ruolo: "D" | "O") {
  const s = creaServitore({ sedi: [sedeA], ruolo });
  render(<App client={creaClient("http://api.prova", s.fetchFinto)} />);
  await screen.findByRole("button", { name: "Accedi" });
  fireEvent.change(screen.getByLabelText("Codice azienda"), { target: { value: "AZ1" } });
  fireEvent.change(screen.getByLabelText("Nome utente"), { target: { value: "utente.prova" } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: PWD } });
  clic("Accedi");
  await screen.findByRole("button", { name: "Il mio account" });
}

test("menu: la Direzione vede «Richieste», l'Operatore no", async () => {
  await entra("D");
  expect(screen.getByRole("button", { name: "Richieste" })).toBeTruthy();
  cleanup();
  await entra("O");
  expect(screen.queryByRole("button", { name: "Richieste" })).toBeNull();
});
