// Muoversi nel menu in Chromium: sezione, eventuale voce di Impostazioni, pagina. Il percorso lo dice src/menu/voci.ts.
// `tasti`: con Invio dopo aver messo il focus, per le prove da sola tastiera.
import type { Locator, Page } from "@playwright/test";
import { CERCA, IMPOSTAZIONI, SEZIONI, type Pagina } from "../../src/menu/voci";
import { NOMI } from "../../src/testi/parole";

const conSegnale = (testo: string) => new RegExp(`^${testo}( \\(.*\\))?$`);
export async function vaiA(page: Page, p: Pagina, tasti = false) {
  const premi = async (b: Locator) => {
    if (!tasti) return b.click();
    await b.focus();
    await page.keyboard.press("Enter");
  };
  const sezione = [...SEZIONI, CERCA].find((g) => g.pagine.includes(p));
  const gruppo = sezione ?? IMPOSTAZIONI.find((g) => g.pagine.includes(p))!;
  await premi(page.getByRole("navigation", { name: "Sezioni" }).getByRole("button", { name: conSegnale(sezione?.nome ?? "Impostazioni") }));
  if (!sezione) await premi(page.getByRole("main").getByRole("button", { name: gruppo.nome, exact: true }));
  if (await page.locator(`main[data-pagina="${p}"]`).count()) return; // la sezione si apre gia qui
  await premi(page.getByRole("navigation", { name: `Pagine di ${gruppo.nome}` }).getByRole("button", { name: conSegnale(NOMI[p]) }));
}
