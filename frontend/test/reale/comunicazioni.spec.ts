// UA-09 (G-M09) contro il server vero: urgente dal telefono, presa in carico, passaggio automatico a un collega, soluzione letta
// dall'operatore, annuncio con chi l'ha aperto, avvisi solo in turno. L'operatore è `elena.azzurri`: gli allegati usano l'altra.
// Nessuna dipendenza dall'ora del giorno: in turno o no, telefono e ufficio devono dire la stessa cosa.
import { expect, test, type Page } from "@playwright/test";
import { entra, pagina } from "./aiuti";
import { Telefono } from "./telefono";

const messaggi = async (page: Page) => {
  await page.getByRole("button", { name: /^Messaggi/ }).first().click(); // nel menu, col numero di quelli da leggere
  await expect(page.getByRole("heading", { name: "Messaggi con gli operatori" })).toBeVisible();
};

test("UA-09: un urgente trova sempre chi se ne occupa; annuncio e avvisi solo in turno", async ({ browser, playwright, baseURL }) => {
  test.setTimeout(5 * 60_000);
  const tel = await Telefono.accendi(await playwright.request.newContext({ baseURL: baseURL! }), "elena.azzurri");
  const laura = await entra(browser, "laura.conti");
  await pagina(laura, "mio");
  await expect(laura.getByText("Per le urgenze sei:").locator("..")).toHaveText(/sei:\s*disponibile$/, { timeout: 15_000 });
  await tel.messaggio("Ho bisogno di una mano", true);
  const caso = async () => (await tel.conversazioni()).items.find((c) => c.kind === "sede")!.urgent_cases[0]!;
  expect((await caso()).state).toBe("in_attesa"); // non si assegna da sola

  await messaggi(laura);
  const voce = (page: Page) => page.getByRole("listitem").filter({ hasText: "Ho bisogno di una mano" }).filter({ has: page.getByText("Che cosa è successo") });
  await voce(laura).getByRole("button", { name: "Prendi in carico" }).click();
  await expect.poll(async () => (await caso()).state).toBe("in_carico");
  const primo = (await caso()).assigned_name;

  const marco = await entra(browser, "marco.riva");
  await pagina(marco, "mio");
  await expect(marco.getByText("Per le urgenze sei:").locator("..")).toHaveText(/sei:\s*disponibile$/, { timeout: 15_000 });
  await pagina(laura, "mio");
  await laura.getByRole("button", { name: "Non sono disponibile" }).click();
  await expect.poll(async () => (await caso()).assigned_name, { timeout: 15_000 }).not.toBe(primo); // passa da sola
  expect((await caso()).state).toBe("in_carico");

  await messaggi(marco);
  await voce(marco).getByRole("button", { name: "Risolvi" }).click({ timeout: 45_000 });
  await marco.getByLabel(/^Com'è finita/).fill("Arriva una collega fra dieci minuti");
  await marco.getByRole("button", { name: "Segna come risolta" }).click();
  await expect.poll(async () => (await caso()).outcome).toBe("Arriva una collega fra dieci minuti");

  await test.step("l'ufficio sa se l'app può avvisare adesso", async () => {
    await marco.getByRole("navigation", { name: "Conversazioni" }).getByRole("button", { name: /Azzurri Elena/ }).first().click();
    await marco.getByLabel(/^Messaggio per/).fill("Tutto a posto?");
    await marco.getByRole("button", { name: "Invia", exact: true }).click();
    await expect.poll(async () => (await tel.conversazioni()).unread_count).toBeGreaterThan(0); // in turno o no il messaggio arriva
    await expect(async () => {
      const t = await tel.turno();
      expect(t.avvisa).toBe(t.dentro);
      await expect(marco.getByText(/adesso non è in turno, quindi l'app non lo segnala/)).toHaveCount(t.avvisa ? 0 : 1, { timeout: 2_000 });
    }).toPass({ timeout: 40_000 });
  });

  await test.step("annuncio: letto dal telefono, l'ufficio vede chi l'ha aperto", async () => {
    await pagina(laura, "annunci");
    await laura.getByRole("button", { name: "Scrivi un annuncio" }).click();
    await laura.getByLabel("Titolo").fill("Riunione di UA-09");
    await laura.getByLabel("Testo").fill("Giovedì alle 15 in sede.");
    await laura.getByRole("button", { name: "Pubblica l'annuncio" }).click();
    await expect.poll(async () => (await tel.annunci()).map((a) => a.title)).toContain("Riunione di UA-09");
    await tel.apriAnnuncio((await tel.annunci()).find((a) => a.title === "Riunione di UA-09")!.id);
    const annuncio = laura.getByRole("article").filter({ hasText: "Riunione di UA-09" });
    await annuncio.getByRole("button", { name: "Vedi chi l'ha aperto" }).click();
    await expect(annuncio.getByText(/Azzurri Elena/)).toBeVisible();
  });
});
