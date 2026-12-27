// Hub e telefono sullo stesso server (UA-06, UA-07; W-OPS-004, CA-OPS-004-01): ciò che l'operatore registra compare all'ufficio una
// volta sola, con mappa, orari previsti e avvisi. Usa il giro di `scripts/demo.sh giro`, che parte dopo pochi minuti: la prova lo
// aspetta, perché prima della partenza non si registra niente (DEC-146). Dopo le 22 quel giro non si può creare: prova saltata.
import { expect, test } from "@playwright/test";
import { entra, pagina } from "./aiuti";
import { Telefono } from "./telefono";

const utente = process.env["HCM_E2E_OPERATORE"] ?? "";
const PERSONE: Record<string, string> = { "anna.neri": "Neri Anna", "elena.azzurri": "Azzurri Elena" };

test("UA-06 e UA-07: il giro registrato dal telefono si vede nell'ufficio, una volta sola", async ({ browser, playwright, baseURL }) => {
  test.skip(utente === "", "Nessun giro di prova: si crea solo prima delle 22");
  test.setTimeout(12 * 60_000);
  const persona = PERSONE[utente]!;
  const tel = await Telefono.accendi(await playwright.request.newContext({ baseURL: baseURL! }), utente);
  const { items, routes } = await tel.agenda();
  const giro = routes.filter((r) => r.stops.length === 2).sort((a, b) => a.departure.localeCompare(b.departure))[0]!;
  const [prima, seconda] = giro.stops.map((t) => items.find((v) => v.id === t.visit_id)!) as [typeof items[number], typeof items[number]];
  expect(prima.patient_name).not.toBe(""); // la visita confermata è già sul telefono

  const partenza = Date.parse(giro.departure);
  if (partenza > Date.now()) {
    expect((await tel.dettaglio(prima.id)).actions).toEqual([]); // prima della partenza non si registra
    await new Promise((fatto) => setTimeout(fatto, partenza - Date.now() + 2_000));
  }

  const page = await entra(browser, "laura.conti");
  const mappa = page.getByRole("button", { name: "Mappa dei mezzi", exact: true });
  await test.step("il mezzo è fuori, con la posizione simulata", async () => {
    await mappa.click();
    const riga = page.getByRole("region", { name: "Elenco dei mezzi" }).getByRole("row", { name: new RegExp(persona) });
    await expect(async () => {
      await page.getByRole("button", { name: "Aggiorna la mappa" }).click({ timeout: 1_000 });
      await expect(riga).toContainText(/Ricevuto alle \d{2}:\d{2}/, { timeout: 2_000 }); // il programma emette ogni minuto
    }).toPass({ timeout: 90_000, intervals: [5_000] });
    await expect(page.getByText("Posizione simulata (prova).")).toBeVisible();
  });

  await tel.registra("visit.arrival_confirmed", prima.id);
  await tel.registra("visit.started", prima.id);
  const visita = page.getByRole("region", { name: new RegExp(`Visita del .*${prima.patient_name}`) });
  const registrato = visita.getByRole("region", { name: "Che cosa è successo sul posto" });
  const apriDallaMappa = async () => {
    await mappa.click({ timeout: 5_000 });
    await page.getByRole("region", { name: /^Giro del mezzo/ }).filter({ hasText: prima.patient_name }).getByRole("button", { name: /^Apri la visita 1/ }).click({ timeout: 5_000 });
  };
  await apriDallaMappa();
  await expect(registrato.getByRole("rowheader")).toHaveText(["Arrivo", "Inizio"]);
  // il lavoro in sottofondo ha ricalcolato gli orari previsti: la visita è cominciata prima dell'orario concordato
  await expect(async () => {
    await apriDallaMappa();
    await expect(visita.locator("dt", { hasText: "Orario previsto adesso:" }).locator("+ dd")).toContainText("cominciata alle", { timeout: 2_000 });
  }).toPass({ timeout: 30_000 });

  await tel.registra("visit.completed", prima.id);
  await tel.registra("visit.not_performed", seconda.id, { reason: "paziente_assente", note: "Nessuno al citofono" });
  await tel.segnala({ category: "traffico", note: "Strada chiusa" });

  await test.step("l'ufficio trova la visita non fatta e l'imprevisto", async () => {
    // il numero si rilegge ogni 30 secondi; una visita di oggi non fatta è urgente e il menu lo aggiunge: «(2 da leggere, 1 urgente)»
    await page.getByRole("button", { name: /^Avvisi \(\d+ da leggere[,)]/ }).click({ timeout: 45_000 });
    const elenco = page.getByRole("region", { name: "Elenco degli avvisi" });
    await expect(elenco.getByRole("row", { name: /Imprevisto segnalato da un operatore/ })).toContainText("Strada chiusa");
    const mancata = elenco.getByRole("row", { name: /Visita non eseguita/ });
    await expect(mancata).toHaveCount(1); // un problema, un avviso
    await mancata.getByRole("button", { name: "Apri la visita" }).click();
    const seconda_ = page.getByRole("region", { name: new RegExp(`Visita del .*${seconda.patient_name}`) });
    await expect(seconda_.getByRole("region", { name: "Che cosa è successo sul posto" })).toContainText("Nessuno al citofono");
  });

  await test.step("una sola fine, per l'ufficio e per il telefono", async () => {
    const stati = (await tel.agenda()).items.filter((v) => v.id === prima.id || v.id === seconda.id).map((v) => v.execution_state);
    expect(stati.sort()).toEqual(["completata", "non_eseguita"]);
    await apriDallaMappa(); // il mezzo sta ancora rientrando
    await expect(registrato.getByRole("rowheader")).toHaveText(["Arrivo", "Inizio", "Fine"]);
  });
});

test("UA-08: visita passata a un'altra persona mentre chi l'aveva è senza rete; la squadra nuova aspetta che l'ufficio lo avvisi", async ({ browser, playwright, baseURL }) => {
  const prima = process.env["HCM_E2E_PASSAGGIO"] ?? "";
  test.skip(prima === "", "Nessuna visita da passare: si crea solo prima delle 19");
  const dopo = Object.keys(PERSONE).find((u) => u !== prima)!;
  const api = () => playwright.request.newContext({ baseURL: baseURL! });
  const tel = await Telefono.accendi(await api(), prima);
  const { items, routes } = await tel.agenda();
  const giro = routes.filter((r) => r.stops.length === 1).sort((a, b) => b.departure.localeCompare(a.departure))[0]!;
  const v = items.find((x) => x.id === giro.stops[0]!.visit_id)!;
  expect((await tel.dettaglio(v.id)).actions).toEqual([]); // parte fra ore: prima della partenza non si registra (DEC-146)
  await tel.agenda(); // il telefono conferma di averla; da qui non si collega più

  const page = await entra(browser, "laura.conti");
  await pagina(page, "Visite");
  await page.getByLabel("Trova fra queste visite").fill(v.patient_name);
  await page.getByRole("table").getByRole("button").first().click();
  const visita = page.getByRole("region", { name: new RegExp(`Visita del .*${v.patient_name}`) });
  await expect(visita.getByRole("table", { name: /^La visita sui telefoni/ }).getByRole("row", { name: new RegExp(PERSONE[prima]!) })).toContainText("Arrivata al telefono");
  await visita.getByRole("button", { name: "Modifica la visita" }).click();
  // nei menu il nome viene prima del cognome
  await visita.getByLabel("Operatore", { exact: true }).selectOption({ label: PERSONE[dopo]!.split(" ").reverse().join(" ") });
  await visita.getByRole("button", { name: "Calcola l'anteprima" }).click();
  await expect(visita.getByRole("heading", { name: "Anteprima: si può fare" })).toBeVisible();
  await visita.getByLabel("Motivo della modifica").selectOption({ index: 1 });
  for (const c of await visita.getByLabel(/^Approvo il cambio di veicolo/).all()) await c.check(); // se quel giorno guida altro
  await visita.getByRole("button", { name: "Conferma la modifica" }).click();
  await expect(visita.getByText(/^Fatto: visita modificata/)).toBeVisible();
  await expect(visita.getByText("Attenzione: la squadra nuova non può cominciare")).toBeVisible();

  const nuova = await Telefono.accendi(await api(), dopo);
  const stato = async () => (await nuova.agenda()).items.find((x) => x.id === v.id)?.assignment_execution_state;
  expect(await stato()).toBe("in_attesa_comunicazione");
  await visita.getByRole("button", { name: `Ho avvisato ${PERSONE[prima]!}` }).click();
  await visita.getByRole("button", { name: "Conferma: è avvisato" }).click();
  await expect(visita.getByText(/La squadra nuova può cominciare\./)).toBeVisible();
  expect(await stato()).toBe("eseguibile");
  expect((await tel.agenda()).items.some((x) => x.id === v.id)).toBe(false); // al ritorno della rete non è più nella sua agenda
});
