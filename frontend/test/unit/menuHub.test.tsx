// Menu dell'hub (DEC-220): quattro sezioni, Cerca e Impostazioni con sei voci; ogni pagina di prima si raggiunge ancora, in un posto solo.
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import App from "../../src/App";
import { creaClient } from "../../src/api/client";
import { CERCA, gruppiVisibili, IMPOSTAZIONI, SEZIONI, type Chi, type Pagina } from "../../src/menu/voci";
import { NOMI } from "../../src/testi/parole";
import { apriPagina, haPagina, vaiA } from "./menu";
import { conflitto } from "./servitoreConflitti";
import { creaServitore, json, problema, sedeA, sedeB, TENANT, type Opzioni } from "./servitore";
import { V2 } from "./datiScenari";
import { avviso, visita } from "./servitoreHub";

afterEach(cleanup);
const TUTTE = Object.keys(NOMI) as Pagina[];
const avvia = async (opz: Partial<Opzioni> = {}) => {
  const s = creaServitore({ sedi: [sedeA], autenticato: true, ...opz });
  render(<App client={creaClient("http://api.prova", s.fetchFinto)} />);
  await screen.findByRole("navigation", { name: "Sezioni" });
  return s;
};
/** Come `avvia`, con risposte scritte qui per alcuni indirizzi: «METODO /percorso». */
const avviaCon = async (risposte: Record<string, () => Response | Promise<Response>>, opz: Partial<Opzioni> = {}) => {
  const s = creaServitore({ sedi: [sedeA, sedeB], autenticato: true, contesto: sedeA.id, ...opz });
  const f = async (i: RequestInfo | URL, init?: RequestInit) => {
    const r = i instanceof Request ? i : new Request(i, init);
    return risposte[`${r.method} ${new URL(r.url).pathname}`]?.() ?? s.fetchFinto(r);
  };
  render(<App client={creaClient("http://api.prova", f as typeof fetch)} />);
  await screen.findByRole("navigation", { name: "Sezioni" });
};
const TEN = `/api/v1/tenants/${TENANT}`;
const CONFLITTI_A = `GET ${TEN}/sites/${sedeA.id}/planning/conflicts`;
const voci = (nome: string) => within(screen.getByRole("navigation", { name: nome })).getAllByRole("button").map((b) => b.textContent);

test("ogni pagina sta in un posto solo e i gruppi sono quelli approvati", () => {
  expect([...SEZIONI, CERCA, ...IMPOSTAZIONI].flatMap((g) => g.pagine).sort()).toEqual([...TUTTE].sort());
  expect(SEZIONI.map((g) => g.nome)).toEqual(["Agenda", "Pazienti", "Squadra", "Messaggi"]);
  expect(IMPOSTAZIONI.map((g) => g.nome)).toEqual(["Azienda", "Prestazioni e regole", "Persone e accessi", "Statistiche", "Archivio", "Il mio profilo"]);
});

test("la Direzione vede sei voci in alto e raggiunge tutte le pagine; Impostazioni ne ha sei", async () => {
  await avvia();
  await waitFor(() => expect(voci("Sezioni")).toHaveLength(6));
  for (const p of TUTTE.filter((x) => x !== "onboarding")) expect(haPagina(p), NOMI[p]).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Impostazioni" }));
  const righe = within(screen.getByRole("heading", { name: "Impostazioni" }).parentElement!).getAllByRole("button");
  expect(righe).toHaveLength(6);
  expect(screen.getByRole("button", { name: "Impostazioni" }).getAttribute("aria-current")).toBe("page");
});

test("l'Amministrativo non vede Statistiche né Permessi; un 403 nasconde la pagina solo per quella sede", async () => {
  await avvia({ ruolo: "A" });
  expect(haPagina("statistiche")).toBe(false);
  expect(haPagina("permessi")).toBe(false);
  expect(haPagina("account")).toBe(true);
  const chi = (aperta: Chi["aperta"]): Chi => ({ ruolo: "amministrativo", conSede: true, daConfigurare: false, aperta, negata: (p) => p === "pazienti" });
  expect(gruppiVisibili(SEZIONI, chi("inizio")).map((g) => g.nome)).not.toContain("Pazienti");
  expect(gruppiVisibili(SEZIONI, chi("pazienti")).map((g) => g.nome)).toContain("Pazienti"); // aperta: la pagina spiega il rifiuto
});

test("l'Operatore ha solo il suo profilo, con l'uscita", async () => {
  await avvia({ ruolo: "O" });
  expect(voci("Sezioni")).toEqual(["Impostazioni"]);
  fireEvent.click(screen.getByRole("button", { name: "Impostazioni" }));
  fireEvent.click(screen.getByRole("button", { name: "Il mio profilo" }));
  expect(await screen.findByRole("button", { name: "Esci" })).toBeTruthy();
});

test("senza sede scelta si arriva al profilo e si torna alla scelta", async () => {
  await avvia({ sedi: [sedeA, sedeB] });
  await screen.findByRole("radio", { name: /Sede Alfa/ });
  expect(haPagina("visite")).toBe(false);
  vaiA("mio");
  expect(screen.queryByRole("radio")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Scegli la sede" }));
  expect(await screen.findByRole("radio", { name: /Sede Alfa/ })).toBeTruthy();
});

test("mentre si cambia sede una voce del menu riporta alla sede di prima", async () => {
  await avvia({ sedi: [sedeA, sedeB], contesto: sedeA.id });
  fireEvent.click(await screen.findByRole("button", { name: "Cambia sede" }));
  expect(screen.getByRole("heading", { name: "Cambia sede" })).toBeTruthy();
  await apriPagina("bozze");
  expect(await screen.findByRole("heading", { name: "Bozze" })).toBeTruthy();
});

test("accanto ad Agenda la cosa piu grave che aspetta, da ogni pagina; con un errore lo dice, senza permesso niente", async () => {
  const agenda = (nome: string) => screen.findByRole("button", { name: nome });
  await avvia({ hub: { avvisi: [avviso(1, { severity: "urgente" }), avviso(2)] } });
  await apriPagina("pazienti");
  await agenda("Agenda (1 urgente)");
  cleanup();
  await avvia({ hub: { avvisi: [avviso(1)] } });
  await apriPagina("pazienti");
  await agenda("Agenda (da sistemare)");
  cleanup();
  await avviaCon({ [`GET ${TEN}/notifications`]: () => problema(503, "x") });
  await agenda("Agenda (avvisi non aggiornati)");
  cleanup();
  await avviaCon({ [`GET ${TEN}/notifications`]: () => problema(403, "permesso_negato") });
  await waitFor(() => expect(screen.queryByRole("button", { name: /^Avvisi/ })).toBeNull());
  await agenda("Agenda");
});

test("un 403 toglie la pagina e il suo numero in quella sede; nell'altra sede la pagina c'e", async () => {
  let permesso = true;
  await avviaCon({ [CONFLITTI_A]: () => (permesso ? json(200, { items: [conflitto(1)], next_cursor: null, open_count: 1, as_of: "2026-12-14T09:00:00Z" }) : problema(403, "permesso_negato")) });
  await screen.findByRole("button", { name: "Agenda (da sistemare)" });
  permesso = false;
  vaiA("conflitti");
  await screen.findByRole("button", { name: "Agenda" }); // il numero di prima non resta
  expect(voci("Pagine di Agenda")).toContain("Visite con problemi"); // aperta: dice perche
  vaiA("bozze");
  expect(haPagina("conflitti")).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Cambia sede" }));
  fireEvent.click(await screen.findByRole("radio", { name: /Sede Beta/ }));
  fireEvent.click(screen.getByRole("button", { name: /^Conferma/ }));
  await screen.findByText(/^Sede Beta/);
  await waitFor(() => expect(haPagina("conflitti")).toBe(true));
});

test("finche una conferma e in viaggio menu, pagine e cambio di sede aspettano", async () => {
  let rispondi: (r: Response) => void = () => undefined;
  await avviaCon({ [`POST ${TEN}/sites/${sedeA.id}/visits/${V2}/delays`]: () => new Promise((ok) => { rispondi = ok; }) }, {
    hub: {
      visite: [visita({ id: V2, execution_state: "in_corso", execution: { arrived_at: "2026-12-21T08:00:00Z", started_at: "2026-12-21T08:02:00Z", ended_at: null, closed_at: null, reason_code: null, revision: 1, corrected: false, reopened_at: null } })],
      esecuzione: [{ id: "e1", event_type: "inizio", occurred_at: "2026-12-21T08:02:00Z", received_at: "2026-12-21T08:02:00Z", operator_id: "o", operator_name: "Anna Neri", reason_code: null, note: null, invalidated: false }],
      quadro: { to_inform: [{ notice_id: "h1", visit_id: V2, agreed_start: "2026-12-21T08:00:00Z", operator_name: "Gialli Bruno", cause: "riassegnata", blocking: true }] },
    },
  });
  fireEvent.click(within(await screen.findByRole("region", { name: "Operatori da avvisare" })).getByRole("button", { name: /^Apri la visita/ }));
  fireEvent.click(await screen.findByRole("button", { name: "Cambia la fine prevista" }));
  fireEvent.change(screen.getByLabelText("Fine prevista"), { target: { value: "2026-12-21T09:45" } });
  fireEvent.change(screen.getByLabelText("Motivo"), { target: { value: "altro" } });
  const menu = () => ["Sezioni", "Pagine di Agenda"].flatMap((n) => within(screen.getByRole("navigation", { name: n })).getAllByRole<HTMLButtonElement>("button")).concat(screen.getByRole<HTMLButtonElement>("button", { name: "Cambia sede" }));
  expect(menu().some((b) => b.disabled)).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Salva la fine prevista" }));
  await waitFor(() => expect(menu().every((b) => b.disabled)).toBe(true));
  rispondi(problema(503, "x"));
  await waitFor(() => expect(menu().some((b) => b.disabled)).toBe(false));
});

test("un cambio di sede non riuscito si legge anche se intanto si e aperta un'altra pagina", async () => {
  let rispondi: (r: Response) => void = () => undefined;
  await avviaCon({ "POST /api/v1/me/context": () => new Promise((ok) => { rispondi = ok; }) });
  fireEvent.click(await screen.findByRole("button", { name: "Cambia sede" }));
  fireEvent.click(await screen.findByRole("radio", { name: /Sede Beta/ }));
  fireEvent.click(screen.getByRole("button", { name: /^Conferma/ }));
  vaiA("mio");
  await waitFor(() => rispondi(problema(503, "x")));
  fireEvent.click(await screen.findByRole("button", { name: "Agenda" }));
  await screen.findByText("Errore: cambio sede non riuscito. Riprova.");
});

test("tolta l'unica sede, resta scritto perche", async () => {
  await avviaCon({ [`GET ${TEN}/sites`]: () => json(200, { items: [] }), [`GET ${TEN}/sites/${sedeA.id}/drafts`]: () => problema(404, "sede_non_disponibile") }, { sedi: [sedeA] });
  await screen.findByText("Nessuna sede selezionabile con questo accesso.");
  expect(screen.getByText(/La sede non è più disponibile per il tuo accesso/)).toBeTruthy();
});

test("se il server non dice come risulti per le urgenze, si legge da ogni pagina e nel profilo", async () => {
  await avviaCon({ [`PUT ${TEN}/sites/${sedeA.id}/admin-presence/self`]: () => problema(503, "x") });
  await apriPagina("bozze");
  await screen.findByText("non aggiornato, il server non risponde");
  vaiA("mio");
  await screen.findByRole("heading", { name: "Disponibilità per le urgenze" });
  expect(screen.getByText("non aggiornato, il server non risponde")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Non sono disponibile" })).toBeNull();
});

test("nei testi non tornano i nomi di prima delle pagine (docs/design/02_Parole.md)", () => {
  const RITIRATI = /Conflitti operativi|conflitti operativi|Cataloghi|Formati Excel|Il mio account|Storico della sede|pagina Parametri|Torna al lavoro/;
  const src = join(__dirname, "../../src");
  const trovati = (readdirSync(src, { recursive: true }) as string[]).filter((f) => /\.tsx?$/.test(f)).flatMap((f) =>
    readFileSync(join(src, f), "utf8").split("\n").filter((r) => !/^\s*(\/\/|\*|\/\*|import|export|interface|type|const \w*Cataloghi)/.test(r)).flatMap((r) =>
      [...r.matchAll(/"[^"]*"|`[^`]*`|>[^<{]+</g)].filter((m) => RITIRATI.test(m[0]) && !/^"\.{1,2}\//.test(m[0])).map((m) => `${f}: ${m[0]}`)));
  expect(trovati).toEqual([]);
});
