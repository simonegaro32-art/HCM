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
import { creaServitore, sedeA, sedeB, type Opzioni } from "./servitore";

afterEach(cleanup);
const TUTTE = Object.keys(NOMI) as Pagina[];
const avvia = async (opz: Partial<Opzioni> = {}) => {
  const s = creaServitore({ sedi: [sedeA], autenticato: true, ...opz });
  render(<App client={creaClient("http://api.prova", s.fetchFinto)} />);
  await screen.findByRole("navigation", { name: "Sezioni" });
  return s;
};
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

test("nei testi non tornano i nomi di prima delle pagine (docs/design/02_Parole.md)", () => {
  const RITIRATI = /Conflitti operativi|conflitti operativi|Cataloghi|Formati Excel|Il mio account|Storico della sede|pagina Parametri|Torna al lavoro/;
  const src = join(__dirname, "../../src");
  const trovati = (readdirSync(src, { recursive: true }) as string[]).filter((f) => /\.tsx?$/.test(f)).flatMap((f) =>
    readFileSync(join(src, f), "utf8").split("\n").filter((r) => !/^\s*(\/\/|\*|\/\*|import|export|interface|type|const \w*Cataloghi)/.test(r)).flatMap((r) =>
      [...r.matchAll(/"[^"]*"|`[^`]*`|>[^<{]+</g)].filter((m) => RITIRATI.test(m[0]) && !/^"\.{1,2}\//.test(m[0])).map((m) => `${f}: ${m[0]}`)));
  expect(trovati).toEqual([]);
});
