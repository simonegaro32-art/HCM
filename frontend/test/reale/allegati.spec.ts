// Allegati fra telefono e ufficio con archivio e antivirus veri (W-CHT-003, CA-CHT-003-01): la foto dell'operatore si vede nell'hub, il
// PDF dell'ufficio arriva al telefono uguale. Nessuna dipendenza dall'ora del giorno.
import { expect, test } from "@playwright/test";
import { entra } from "./aiuti";
import { Telefono } from "./telefono";

const FOTO = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==", "base64");
const PDF = Buffer.from("%PDF-1.7\n% documento inventato per la prova\n%%EOF\n");

test("allegati: la foto dal telefono si apre nell'ufficio, il PDF dell'ufficio arriva al telefono", async ({ browser, playwright, baseURL }) => {
  test.setTimeout(6 * 60_000);
  const tel = await Telefono.accendi(await playwright.request.newContext({ baseURL: baseURL! }), "anna.neri");
  await tel.messaggioConFile("Il citofono è rotto", "citofono.png", "image/png", FOTO);

  const page = await entra(browser, "laura.conti");
  await page.getByRole("navigation", { name: "Pagine della sede" }).getByRole("button", { name: /^Messaggi/ }).click(); // col numero di quelli da leggere
  await page.getByRole("button", { name: /Neri Anna/ }).first().click();
  await expect(page.getByRole("log").getByText("Il citofono è rotto")).toBeVisible();
  await page.getByRole("button", { name: "Mostra citofono.png" }).click();
  const foto = page.getByRole("img", { name: "Foto citofono.png" });
  await expect(foto).toBeVisible();
  expect(await foto.evaluate((i: HTMLImageElement) => i.naturalWidth)).toBe(1); // si legge davvero

  await page.getByLabel(/^Allegati \(/).setInputFiles({ name: "istruzioni.pdf", mimeType: "application/pdf", buffer: PDF });
  await expect(page.getByRole("list", { name: "File da mandare" })).toContainText("Pronto", { timeout: 60_000 });
  await page.getByRole("button", { name: "Invia", exact: true }).click();
  await expect(page.getByRole("log").getByText("istruzioni.pdf")).toBeVisible();
  expect((await tel.fileRicevuto("istruzioni.pdf")).equals(PDF)).toBe(true);
});
