// Aiuti delle prove contro il server vero: accesso, navigazione, codice TOTP del gestore. Le credenziali sono quelle della
// demo locale, generate all'avvio e passate per variabile d'ambiente: mai scritte qui.
import { createHmac } from "node:crypto";
import { expect, type Browser, type Locator, type Page } from "@playwright/test";

function obbligatoria(nome: string): string {
  const v = process.env[nome];
  if (!v) throw new Error(`Manca ${nome}: lanciare le prove con scripts/ci/hub_reale.sh`);
  return v;
}
export const password = () => obbligatoria("HCM_E2E_PASSWORD");

/** Codice TOTP a 6 cifre (RFC 6238, SHA-1, 30 s) dal segreto base32 della demo. */
export function codiceTotp(adesso = Date.now()): string {
  const alfabeto = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  const bit = [...obbligatoria("HCM_E2E_TOTP").replace(/=+$/, "")].map((c) => alfabeto.indexOf(c).toString(2).padStart(5, "0")).join("");
  const chiave = Buffer.from((bit.match(/.{8}/g) ?? []).map((b) => parseInt(b, 2)));
  const passo = Buffer.alloc(8);
  passo.writeBigUInt64BE(BigInt(Math.floor(adesso / 30_000)));
  const h = createHmac("sha1", chiave).update(passo).digest();
  return String((h.readUInt32BE(h[19]! & 15) & 0x7fffffff) % 1_000_000).padStart(6, "0");
}

/** Accesso in una finestra separata: ogni persona ha i suoi cookie. */
export async function entra(browser: Browser, utente: string): Promise<Page> {
  const page = await (await browser.newContext()).newPage();
  await page.goto("/");
  await page.getByLabel("Codice azienda").fill("demo");
  await page.getByLabel("Nome utente").fill(utente);
  await page.getByLabel("Password", { exact: true }).fill(password());
  await page.getByRole("button", { name: "Accedi" }).click();
  await page.getByLabel("Roma Centro (ROMA)").check();
  await page.getByRole("button", { name: /Conferma sede/ }).click();
  await expect(page.getByRole("heading", { name: /Oggi in sede/ })).toBeVisible();
  return page;
}

export const pagina = (page: Page, nome: string) =>
  page.getByRole("navigation", { name: "Pagine della sede" }).getByRole("button", { name: nome, exact: true }).click();

/** Apre dalle visite la prima visita del paziente nei prossimi giorni e restituisce il suo pannello. */
export async function apriVisita(page: Page, paziente: string): Promise<Locator> {
  await pagina(page, "Visite");
  for (let i = 0; i < 2; i++) {
    await page.getByLabel("Trova fra queste visite").fill(paziente);
    const apri = page.getByRole("table").getByRole("button").first();
    if (await apri.waitFor({ timeout: 3_000 }).then(() => true, () => false)) {
      await apri.click();
      const pannello = page.getByRole("region", { name: new RegExp(`Visita del .*${paziente}`) });
      await expect(pannello).toBeVisible();
      return pannello;
    }
    await page.getByRole("button", { name: "Settimana dopo" }).click();
  }
  throw new Error(`nessuna visita di ${paziente} in due settimane`);
}
