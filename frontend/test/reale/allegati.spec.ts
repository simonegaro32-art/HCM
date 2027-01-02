// Allegati fra telefono e ufficio con archivio e antivirus veri (W-CHT-003, CA-CHT-003-01): la foto dell'operatore si vede nell'hub, il
// PDF dell'ufficio arriva al telefono uguale. Quello che c'è scritto nel PDF si ritrova nell'archivio, letto dal lettore vero
// (W-CHT-020, CA-CHT-020-01). Nessuna dipendenza dall'ora del giorno.
import { expect, test } from "@playwright/test";
import { entra } from "./aiuti";
import { Telefono } from "./telefono";

const FOTO = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==", "base64");
/** Un PDF vero di una pagina con una riga di testo. */
function pdf(testo: string): Buffer {
  const corpo = `BT /F1 14 Tf 40 700 Td (${testo}) Tj ET`;
  const oggetti = [
    "<</Type/Catalog/Pages 2 0 R>>",
    "<</Type/Pages/Kids[3 0 R]/Count 1>>",
    "<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
    `<</Length ${corpo.length}>>\nstream\n${corpo}\nendstream`,
    "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
  ];
  let fuori = "%PDF-1.4\n";
  const inizi = oggetti.map((o, i) => { const qui = fuori.length; fuori += `${i + 1} 0 obj\n${o}\nendobj\n`; return qui; });
  const tavola = inizi.map((i) => `${String(i).padStart(10, "0")} 00000 n \n`).join("");
  return Buffer.from(`${fuori}xref\n0 6\n0000000000 65535 f \n${tavola}trailer\n<</Size 6/Root 1 0 R>>\nstartxref\n${fuori.length}\n%%EOF\n`, "latin1");
}
const PDF = pdf("Il deambulatore pieghevole si ritira in sede");

test("allegati: la foto dal telefono si apre nell'ufficio, il PDF dell'ufficio arriva al telefono", async ({ browser, playwright, baseURL }) => {
  test.setTimeout(6 * 60_000);
  const tel = await Telefono.accendi(await playwright.request.newContext({ baseURL: baseURL! }), "anna.neri");
  await tel.messaggioConFile("Il citofono è rotto", "citofono.png", "image/png", FOTO);

  const page = await entra(browser, "laura.conti");
  await page.getByRole("button", { name: /^Messaggi/ }).first().click(); // nel menu, col numero di quelli da leggere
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

  // il lettore passa ogni 20 secondi: si ripete la ricerca finché il contenuto si trova
  await page.getByRole("button", { name: "Cerca nell'archivio" }).click();
  await page.getByLabel(/^Parole da cercare/).fill("deambulatore piegh");
  await expect(async () => {
    await page.getByRole("main").getByRole("button", { name: "Cerca", exact: true }).click();
    await expect(page.getByText("Trovato dentro il file «istruzioni.pdf».")).toBeVisible({ timeout: 3_000 });
  }).toPass({ timeout: 120_000, intervals: [5_000] });
  expect(await tel.trovati("deambulatore piegh")).toContain("istruzioni.pdf");
});
