// Scenari di accettazione del titolare (UA-01, UA-02, UA-04, UA-05, UA-10, UA-12) e pagine dell'hub, contro API e PostgreSQL veri.
// Automatizzano i passi della guida L13: non sostituiscono la prova guidata, che resta del titolare.
import { readFile } from "node:fs/promises";
import { expect, test, type Page } from "@playwright/test";
import { apriVisita, codiceTotp, entra, pagina, password } from "./aiuti";

async function verificaPaziente(page: Page) {
  await page.getByLabel(/^Canale della verifica/).first().selectOption({ label: "Telefono" });
  await page.getByLabel(/^Esito della verifica/).first().selectOption("accettato");
  await page.getByRole("button", { name: /^Usa l'ora attuale per/ }).first().click();
}

test("pagina iniziale: conflitto in evidenza, visite di oggi, da pianificare e risorse", async ({ browser }) => {
  const page = await entra(browser, "laura.conti");
  await expect(page.getByRole("heading", { name: /^Da sistemare \(\d+ conflitt/ })).toBeVisible();
  await expect(page.getByText("Veicolo fermato dopo la conferma").first()).toBeVisible();
  await expect(page.getByText(/di cui urgenti/)).toBeVisible();
  await expect(page.getByRole("button", { name: /Neri Anna/ })).toBeVisible();
});

test("UA-01: da una richiesta alla visita confermata, subito in agenda anche per la collega", async ({ browser }) => {
  const laura = await entra(browser, "laura.conti");
  await laura.getByRole("button", { name: /^Medicazione del/ }).first().click();
  await expect(laura.getByRole("heading", { name: /Richiesta di Greco Aldo/ })).toBeVisible();
  await laura.getByRole("button", { name: /^Cerca slot per il/ }).click();
  const slot = laura.getByRole("button", { name: /^Anteprima e conferma dello slot/ });
  await expect(slot).toHaveCount(5);

  // Quante ne vede la collega prima: a certe ore il giro di prova dell'app ha già dato una visita allo stesso paziente.
  const marco = await entra(browser, "marco.riva");
  await pagina(marco, "Cerca");
  await marco.getByLabel("Che cosa cerchi").fill("Greco");
  const cerca = async () => {
    await marco.getByRole("search", { name: "Ricerca nella sede" }).getByRole("button", { name: "Cerca" }).click();
    await expect(marco.getByText("Risultati per «Greco» in questa sede.")).toBeVisible();
  };
  await cerca();
  const sue = marco.getByRole("region", { name: "Visite" }).getByText(/Medicazione, confermata/);
  const prima = await sue.count();

  await slot.first().click();
  const anteprima = laura.getByRole("region", { name: /^Anteprima e conferma della proposta/ });
  await expect(anteprima.getByText(/Veicolo (PANDA|DOBLO)-\d\. Equipaggio: /)).toBeVisible();

  // Senza la verifica col paziente non parte nulla.
  await anteprima.getByRole("button", { name: "Conferma le visite" }).click();
  await expect(anteprima.getByRole("alert").first()).toBeVisible();
  await verificaPaziente(laura);
  await anteprima.getByRole("button", { name: "Conferma le visite" }).click();
  await expect(laura.getByText("Fatto: il server ha confermato 1 visita.")).toBeVisible();

  await cerca();
  await expect(sue).toHaveCount(prima + 1);
});

test("UA-02: serie oltre i turni inseriti, si confermano solo le occorrenze coperte", async ({ browser }) => {
  const page = await entra(browser, "laura.conti");
  await page.getByRole("button", { name: /^Logopedia del/ }).first().click();
  await expect(page.getByRole("heading", { name: /Richiesta di Sartori Nadia/ })).toBeVisible();
  await page.getByRole("button", { name: "Proponi per la serie" }).click();
  // le date senza turni aspettano i turni (DEC-135) e non sono dichiarate impossibili
  await expect(page.getByText("Turni non ancora caricati")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText(/^Chi ci va: /)).toBeVisible();
  await page.getByRole("button", { name: "Anteprima e conferma della serie" }).click();
  await verificaPaziente(page);
  await page.getByRole("button", { name: "Copia la prima verifica sulle altre spuntate" }).click();
  await page.getByRole("button", { name: "Conferma le visite" }).click();
  await expect(page.getByText(/Fatto: il server ha confermato \d+ visite\./)).toBeVisible({ timeout: 20_000 });
  await expect(page.getByRole("button", { name: /^Cerca slot per il/ }).first()).toBeVisible(); // le altre restano in attesa
});

test("UA-05: due amministrativi sulla stessa visita, conflitto leggibile e nessuna sovrascrittura", async ({ browser }) => {
  const [laura, marco] = [await entra(browser, "laura.conti"), await entra(browser, "marco.riva")];
  for (const p of [laura, marco]) {
    await (await apriVisita(p, "Costa")).getByRole("button", { name: "Modifica la visita" }).click();
    await expect(p.getByRole("heading", { name: /^Modifica della visita/ })).toBeVisible();
  }
  // Ognuno prepara la sua modifica: durata più corta (sempre fattibile), stessa visita.
  for (const [p, minuti] of [[laura, "25"], [marco, "20"]] as const) {
    await p.getByLabel("Durata in minuti").fill(minuti);
    await p.getByRole("button", { name: "Calcola l'anteprima" }).click();
    await expect(p.getByRole("heading", { name: "Anteprima: si può fare" })).toBeVisible();
    await p.getByLabel("Motivo della modifica").selectOption({ index: 1 });
    await p.getByLabel("Come hai sentito il paziente").selectOption({ label: "Telefono" });
    await p.getByLabel("Risposta del paziente").selectOption("accettato");
    await p.getByRole("button", { name: "Usa l'ora attuale" }).click();
  }
  await expect(marco.getByText(/Laura Conti/).first()).toBeVisible({ timeout: 35_000 }); // presenza della collega
  await laura.getByRole("button", { name: "Conferma la modifica" }).click();
  await expect(laura.getByText(/Fatto: visita modificata/)).toBeVisible();
  await marco.getByRole("button", { name: "Conferma la modifica" }).click();
  await expect(marco.getByRole("alert").first()).toBeVisible();
  await expect(marco.getByText(/Fatto: visita modificata/)).toHaveCount(0);

  // Vale la modifica di Laura; la bozza di Marco e ancora sua e segnala che la visita e cambiata.
  const vista = await apriVisita(await entra(browser, "laura.conti"), "Costa");
  await expect(vista.getByText(/\(25 min\)/)).toBeVisible();
  await pagina(marco, "Bozze");
  await expect(marco.getByRole("button", { name: /^Riprendi: / })).toHaveCount(1);
  await pagina(laura, "Bozze");
  await expect(laura.getByRole("button", { name: /^Riprendi: / })).toHaveCount(0);
});

test("viste salvate e storico: la vista resta dopo un nuovo accesso, lo storico mostra chi ha fatto cosa", async ({ browser }) => {
  const page = await entra(browser, "marco.riva");
  await pagina(page, "Visite");
  await page.getByRole("group", { name: "Filtri" }).getByLabel("Stato").selectOption({ label: "Tutte" });
  await page.getByRole("button", { name: "Salva come nuova vista" }).click();
  await page.getByLabel("Nome della vista").fill("Tutti gli stati");
  await page.getByRole("form", { name: "Dati della vista" }).getByRole("button", { name: /Salva/ }).click();
  await expect(page.getByLabel("Vista", { exact: true })).toContainText("Tutti gli stati");
  const ancora = await entra(browser, "marco.riva");
  await pagina(ancora, "Visite");
  await expect(ancora.getByLabel("Vista", { exact: true })).toContainText("Tutti gli stati");
  await pagina(ancora, "Storico");
  await expect(ancora.getByRole("table").getByText("Laura Conti").first()).toBeVisible();
});

test("UA-10, statistiche: la Direzione calcola sulle due sedi, le sedi una per volta fanno il totale, l'ufficio non ha la voce", async ({ browser }) => {
  const page = await entra(browser, "direzione");
  await page.getByRole("button", { name: "Statistiche", exact: true }).click();
  const oggi = new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Rome" }).format(new Date());
  await page.getByLabel("Periodo").selectOption("date");
  await page.getByLabel("Primo giorno").fill(oggi);
  await page.getByLabel("Ultimo giorno (compreso)").fill(new Date(Date.parse(oggi) + 13 * 86_400_000).toISOString().slice(0, 10));
  const calcola = async () => {
    await page.getByRole("button", { name: "Calcola", exact: true }).click();
    await expect(page.getByText(/ancora quelli di prima/)).toHaveCount(0);
    await expect(page.getByRole("heading", { name: /^Dal / })).toBeVisible();
    return Number((await page.getByRole("row", { name: /^Visite confermate/ }).getByRole("cell").first().innerText()).replace(/\./g, ""));
  };
  const tutte = await calcola();
  expect(tutte).toBeGreaterThan(0);
  // gli stessi giri, letti dai fatti veri: ore e chilometri ci sono, l'effettivo non si inventa
  for (const nome of [/^Ore lavorabili /, /^Mezzi usati/, /^Chilometri previsti/, /^Viaggio dei mezzi previsto/]) {
    await expect(page.getByRole("row", { name: nome }).getByRole("cell").first()).toHaveText(/[1-9]/);
  }
  await expect(page.getByText(/^Non misurati: chilometri effettivi/)).toBeVisible();
  await expect(page.getByRole("table", { name: "Operatori per qualifica" })).toBeVisible();
  await expect(page.getByText(/il periodo non è ancora finito/)).toBeVisible();
  await expect(page.getByRole("main")).not.toContainText(/Neri|Gialli|[Cc]lassifica|[Gg]raduatoria/); // le persone non si confrontano
  // le tariffe si scrivono una volta e da quel momento i costi ci sono, sugli stessi giri
  await page.getByRole("button", { name: "Tariffe per costi e ricavi" }).click();
  const scrivi = async (voce: string, campo: string, euro: string) => {
    await page.getByRole("button", { name: voce, exact: true }).click();
    await page.getByLabel(campo, { exact: true }).fill(euro);
    await page.getByRole("button", { name: "Salva tariffa" }).click();
    await expect(page.getByText(/^Fatto: /)).toBeVisible();
  };
  const qualifiche = page.getByRole("table", { name: "Costo orario per qualifica" }).getByRole("button");
  await expect(qualifiche.first()).toBeVisible();
  for (const nome of await qualifiche.evaluateAll((b) => b.map((x) => x.getAttribute("aria-label") ?? ""))) await scrivi(nome, "Euro all'ora", "20,50");
  await scrivi((await page.getByRole("button", { name: /: Costo al chilometro$/ }).getAttribute("aria-label")) ?? "", "Euro al chilometro", "0,45");
  await page.getByRole("button", { name: "Torna alle statistiche" }).click();
  await expect(page.getByText(/hai cambiato le tariffe/)).toBeVisible();
  await calcola();
  await expect(page.getByText(/hai cambiato le tariffe/)).toHaveCount(0);
  for (const nome of [/^Costo diretto stimato/, /^Costo dei chilometri/]) {
    await expect(page.getByRole("row", { name: nome }).getByRole("cell").first()).toHaveText(/[1-9].*€$/);
  }
  await page.getByLabel("Ostia").uncheck();
  const una = await calcola();
  await expect(page.getByText(/^Sede: Roma Centro\./)).toBeVisible();
  expect(una).toBeGreaterThan(0);
  await page.getByLabel("Ostia").check();
  await page.getByLabel("Roma Centro").uncheck();
  const altra = await calcola();
  await expect(page.getByText(/^Sede: Ostia\./)).toBeVisible();
  expect(una + altra).toBe(tutte);
  await expect((await entra(browser, "laura.conti")).getByRole("button", { name: "Statistiche", exact: true })).toHaveCount(0);
});

test("UA-10, statistiche: le sedi a confronto e i giorni uno per uno tornano con il totale, la vista salvata si ritrova al nuovo accesso", async ({ browser }) => {
  const page = await entra(browser, "direzione");
  await page.getByRole("button", { name: "Statistiche", exact: true }).click();
  const oggi = new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Rome" }).format(new Date());
  const fra = (giorni: number) => new Date(Date.parse(oggi) + giorni * 86_400_000).toISOString().slice(0, 10);
  const calcola = async () => {
    await page.getByRole("button", { name: "Calcola", exact: true }).click();
    await expect(page.getByText(/ancora quelli di prima/)).toHaveCount(0);
    await expect(page.getByRole("heading", { name: /^Dal / })).toBeVisible();
  };
  const numeri = async (riga: RegExp, tabella: string) =>
    (await page.getByRole("table", { name: tabella }).getByRole("row", { name: riga }).getByRole("cell").allInnerTexts()).map((t) => Number(t.replace(/\./g, "")));
  await page.getByLabel("Periodo").selectOption("date");
  await page.getByLabel("Primo giorno").fill(oggi);
  await page.getByLabel("Ultimo giorno (compreso)").fill(fra(13));

  await page.getByLabel("Che cosa vedere").selectOption({ label: "Confronto fra le sedi" });
  await calcola();
  const [ostia, roma, tutte] = await numeri(/^Visite confermate/, "Come sono andate le visite");
  expect(tutte).toBeGreaterThan(0);
  expect(ostia! + roma!).toBe(tutte);

  await page.getByLabel("Che cosa vedere").selectOption({ label: "Andamento nel tempo" });
  await page.getByLabel("Indicatore da seguire").selectOption({ label: "Come sono andate le visite: Visite confermate" });
  await page.getByLabel("Un punto").selectOption({ label: "Ogni giorno" });
  await calcola();
  await expect(page.getByRole("img", { name: /^Visite confermate/ })).toBeVisible();
  const giorni = await numeri(/^\d/, "Andamento");
  expect(giorni).toHaveLength(14);
  expect(giorni.reduce((a, b) => a + b, 0)).toBe(tutte);

  await page.getByLabel("Che cosa vedere").selectOption({ label: "Confronto con un altro periodo" });
  await calcola();
  await expect(page.getByText(/^Confronto con il periodo dal /)).toBeVisible();

  // disposizione e vista restano sul server: si ritrovano entrando da un'altra finestra, e i numeri si chiedono di nuovo
  await page.getByRole("button", { name: "Disponi la pagina" }).click();
  await page.getByRole("checkbox", { name: "Puntualità", exact: true }).uncheck();
  await page.getByRole("button", { name: "Salva disposizione" }).click();
  await expect(page.getByText(/^Fatto: disposizione salvata/)).toBeVisible();
  await page.getByRole("button", { name: "Salva questa vista" }).click();
  await page.getByLabel("Nome della vista").fill("Due settimane");
  await page.getByLabel("Apri le statistiche con questa vista").check();
  await page.getByRole("button", { name: "Salva vista", exact: true }).click();
  await expect(page.getByText(/^Fatto: vista «Due settimane» salvata/)).toBeVisible();
  const altra = await entra(browser, "direzione");
  await altra.getByRole("button", { name: "Statistiche", exact: true }).click();
  await expect(altra.getByLabel("Viste salvate")).toHaveValue("Due settimane");
  await expect(altra.getByLabel("Che cosa vedere")).toHaveValue("periodo");
  await expect(altra.getByRole("heading", { name: /^Dal / })).toHaveCount(0);
  await altra.getByRole("button", { name: "Calcola", exact: true }).click();
  await expect(altra.getByRole("table", { name: "Come sono andate le visite" })).toBeVisible();
  await expect(altra.getByRole("table", { name: "Puntualità" })).toHaveCount(0);
});

test("UA-12: il gestore attiva un'azienda, la sua Direzione entra e non vede i dati delle altre", async ({ browser }) => {
  const gestore = await (await browser.newContext()).newPage();
  await gestore.goto("/#/piattaforma");
  await gestore.getByLabel("Nome utente").fill("gestore");
  await gestore.getByLabel("Password", { exact: true }).fill(password());
  await gestore.getByRole("button", { name: "Accedi alla piattaforma" }).click();
  await gestore.getByLabel("Codice di verifica").fill(codiceTotp());
  await gestore.getByRole("button", { name: "Verifica codice" }).click();
  await expect(gestore.getByRole("heading", { name: "Crea una nuova azienda" })).toBeVisible();
  await gestore.getByLabel("Codice azienda").fill("nuova");
  await gestore.getByLabel("Nome dell'azienda").fill("Assistenza Nuova");
  await gestore.getByLabel("Codice della sede").fill("MI");
  await gestore.getByLabel("Nome della sede").fill("Milano");
  await gestore.getByLabel("Nome utente della Direzione").fill("dirigente");
  await gestore.getByLabel("Nome visualizzato della Direzione").fill("Dora Dirigente");
  await gestore.getByRole("button", { name: "Crea azienda e scarica il PDF" }).click();
  const temporanea = await gestore.getByRole("dialog").or(gestore.getByRole("alertdialog")).or(gestore.getByRole("region", { name: "Credenziali del primo accesso" })).locator("code").first().innerText();

  const d = await (await browser.newContext()).newPage();
  await d.goto("/");
  await d.getByLabel("Codice azienda").fill("nuova");
  await d.getByLabel("Nome utente").fill("dirigente");
  await d.getByLabel("Password", { exact: true }).fill(temporanea);
  await d.getByRole("button", { name: "Accedi" }).click();
  await d.getByLabel("Nuova password", { exact: true }).fill(password());
  await d.getByLabel("Ripeti la nuova password").fill(password());
  await d.getByRole("button", { name: "Salva nuova password" }).click();
  await expect(d.getByText("Assistenza Nuova").first()).toBeVisible();
  await d.getByRole("button", { name: "Pazienti", exact: true }).click();
  await expect(d.getByRole("heading", { name: "Pazienti" }).first()).toBeVisible();
  await expect(d.getByText("Bianchi")).toHaveCount(0);
});

test("due visite vicine stanno nello stesso giro: il tragitto va da una casa all'altra, senza ripassare dalla sede", async ({ browser }) => {
  const page = await entra(browser, "laura.conti");
  const visita = await apriVisita(page, "Serra");
  const giro = visita.getByRole("table", { name: /2 visite di seguito/ });
  await expect(giro.getByRole("rowheader")).toHaveText(["Partenza dalla sede", /^Un'altra visita/, "Questa visita", "Rientro in sede"]);
  await expect(giro.getByText(/^\d+ min di strada/)).toHaveCount(3);
  await giro.getByRole("button", { name: /^Apri la visita delle/ }).click();
  const vicina = page.getByRole("region", { name: /Visita del .*Moretti/ });
  await expect(vicina.getByRole("table", { name: /2 visite di seguito/ }).getByRole("rowheader")).toHaveText(["Partenza dalla sede", "Questa visita", /^Un'altra visita/, "Rientro in sede"]);
});

test("UA-04: un operatore manca, il sistema propone come riorganizzare le sue visite e cambia solo dopo la conferma", async ({ browser }) => {
  const page = await entra(browser, "laura.conti");
  const visita = await apriVisita(page, "Serra");
  const operatore = (await visita.locator("dt", { hasText: "Operatori:" }).locator("+ dd").innerText()).replace(" (guida)", "");
  const [, giorno, mese, anno] = (await visita.getByRole("heading").first().innerText()).match(/(\d{2})\/(\d{2})\/(\d{4})/)!;

  await page.getByRole("button", { name: "Operatori", exact: true }).click();
  await page.getByRole("button", { name: `Apri ${operatore}` }).click();
  await page.getByLabel("Motivo dell'assenza").selectOption({ label: "Assenza imprevista" });
  await page.getByLabel("Assente dal (facoltativo)").fill(`${anno}-${mese}-${giorno}T00:00`);
  await page.getByLabel("Assente fino al (facoltativo)").fill(`${anno}-${mese}-${giorno}T23:00`);
  await page.getByRole("button", { name: "Registra assenza" }).click();
  await expect(page.getByText("Attenzione: 2 visite confermate non si possono più fare come sono")).toBeVisible();

  await page.getByRole("button", { name: "Cerca come riorganizzarle" }).click();
  await expect(page.getByRole("heading", { name: /^Scenari trovati: [1-3]$/ })).toBeVisible({ timeout: 30_000 });
  await page.getByRole("button", { name: "Vedi lo scenario 1" }).click();
  await page.getByLabel("Motivo della riorganizzazione").selectOption({ label: "Operatore o veicolo non disponibile" });
  await expect(page.getByText("Nessun orario cambia: non serve sentire i pazienti.")).toBeVisible();
  await page.getByRole("button", { name: "Conferma lo scenario" }).click();
  await expect(page.getByText(/^Fatto: riorganizzazione confermata/)).toBeVisible();

  // Un'altra persona fa la visita, allo stesso orario e ancora nello stesso giro della vicina.
  const dopo = await apriVisita(await entra(browser, "marco.riva"), "Serra");
  await expect(dopo.locator("dt", { hasText: "Operatori:" }).locator("+ dd")).not.toContainText(operatore);
  await expect(dopo.getByRole("table", { name: /2 visite di seguito/ })).toBeVisible();
});

test("urgenza: il sistema dice dove ha cercato, propone gli orari e nulla cambia prima della conferma", async ({ browser }) => {
  const page = await entra(browser, "laura.conti");
  await page.getByRole("button", { name: /^Mobilizzazione a due del/ }).first().click();
  await expect(page.getByRole("heading", { name: /Richiesta di Costa Emilio/ })).toBeVisible();
  await page.getByRole("button", { name: /^Cerca slot per il/ }).click();
  await expect(page.getByText(/^Squadre che hanno già un giro quel giorno: /)).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText(/^Partenza apposta dalla sede: /)).toBeVisible();
  await expect(page.getByRole("button", { name: /^Anteprima e conferma dello slot/ }).first()).toBeVisible();
});

test("serie: la proposta dice chi ci va e quante volte", async ({ browser }) => {
  const page = await entra(browser, "laura.conti");
  await page.getByRole("button", { name: /^Igiene personale del/ }).first().click();
  await expect(page.getByRole("heading", { name: /Richiesta di Fontana Piero/ })).toBeVisible();
  await page.getByRole("button", { name: "Proponi per la serie" }).click();
  await expect(page.getByText(/^Chi ci va: /)).toBeVisible({ timeout: 30_000 });
  await expect(page.getByRole("button", { name: "Anteprima e conferma della serie" })).toBeVisible();
});

test("UA-10, statistiche: un numero si approfondisce fino a una sede, un modello prepara in coda il report e il file ha gli stessi numeri", async ({ browser }) => {
  const page = await entra(browser, "direzione");
  await page.getByRole("button", { name: "Statistiche", exact: true }).click();
  const oggi = new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Rome" }).format(new Date());
  const ultimo = new Date(Date.parse(oggi) + 13 * 86_400_000).toISOString().slice(0, 10);
  await page.getByLabel("Che cosa vedere").selectOption({ label: "I numeri del periodo" });
  await page.getByLabel("Periodo").selectOption("date");
  await page.getByLabel("Primo giorno").fill(oggi);
  await page.getByLabel("Ultimo giorno (compreso)").fill(ultimo);
  await page.getByRole("button", { name: "Calcola", exact: true }).click();
  const esiti = page.getByRole("table", { name: "Come sono andate le visite" }).getByRole("row", { name: /^Visite confermate/ }).getByRole("cell");
  const tutte = Number((await esiti.first().innerText()).replace(/\./g, ""));
  expect(tutte).toBeGreaterThan(0);
  const scarica = async (nome: RegExp) => {
    const [file] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: nome }).click()]);
    return { nome: file.suggestedFilename(), dati: await readFile(await file.path()) };
  };
  const pdf = await scarica(/^Scarica PDF$/);
  expect(pdf.nome).toBe(`statistiche_${oggi}_${ultimo}.pdf`);
  expect(pdf.dati.subarray(0, 8).toString()).toBe("%PDF-1.4");

  // dal totale alle sedi, da una sede ai suoi numeri, e indietro
  await page.getByLabel("Numero", { exact: true }).selectOption({ label: "Come sono andate le visite: Visite confermate" });
  await page.getByRole("button", { name: "Vedi sede per sede" }).click();
  await expect(page.getByText(/^Una colonna per sede/)).toBeVisible();
  const [ostia] = await esiti.allInnerTexts();
  await page.getByLabel("Sede", { exact: true }).selectOption({ label: "Ostia" });
  await page.getByRole("button", { name: "Vedi i numeri di questa sede" }).click();
  await expect(page.getByText(/^Sede: Ostia\./)).toBeVisible();
  await expect(esiti.first()).toHaveText(ostia!);
  await page.getByRole("button", { name: "Torna ai numeri di prima" }).click();
  await page.getByRole("button", { name: "Torna ai numeri di prima" }).click();
  await expect(esiti.first()).toHaveText(tutte.toLocaleString("it-IT"));

  // il modello ricorda le scelte; il report passa dalla coda a bassa priorità
  await page.getByRole("button", { name: "Report", exact: true }).click();
  await page.getByRole("button", { name: "Salva un modello" }).click();
  await page.getByLabel("Nome del modello").fill("Due settimane");
  await page.getByLabel("Formato").selectOption("csv");
  await page.getByRole("button", { name: "Salva modello" }).click();
  await expect(page.getByText("Fatto: modello «Due settimane» salvato.")).toBeVisible();
  await page.getByRole("button", { name: "Prepara: Due settimane" }).click();
  await page.getByRole("button", { name: "Prepara il report" }).click();
  await expect(page.getByText(/^Dal .* Pronto, si può scaricare/)).toBeVisible({ timeout: 60_000 });
  const csv = (await scarica(/^Scarica CSV: Due settimane/)).dati.toString("utf-8").split("\r\n").map((r) => r.split(";"));
  const colonna = (nome: string) => csv[0]!.indexOf(nome);
  const righe = csv.filter((r) => r[colonna("Codice")] === "KPI-VIS-03");
  expect(righe).toHaveLength(1);
  expect(Number(righe[0]![colonna("Valore")])).toBe(tutte);
});

test("esporta: l'elenco dei pazienti esce solo per la sede aperta, e il modello salvato vale anche nell'altra", async ({ browser }) => {
  const page = await entra(browser, "direzione");
  await pagina(page, "Esporta");
  const scarica = async () => {
    const [file] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Scarica il file" }).click()]);
    const dati = await readFile(await file.path());
    return { nome: file.suggestedFilename(), dati, righe: dati.toString("utf-8").replace(/^\uFEFF/, "").trim().split("\r\n").map((r) => r.split(";")) };
  };
  await page.getByLabel("Periodo").selectOption({ label: "Prossimi 7 giorni, oggi compreso" });
  const visite = await scarica(); // in PDF, con le colonne proposte
  expect(visite.nome).toMatch(/^visite_.*\.pdf$/);
  expect(visite.dati.subarray(0, 8).toString()).toBe("%PDF-1.4");

  await page.getByLabel("Elenco", { exact: true }).selectOption({ label: "Pazienti" });
  await page.getByLabel("Formato").selectOption("csv");
  for (const c of ["Telefono", "Indirizzo", "CAP", "Città"]) await page.getByRole("checkbox", { name: c, exact: true }).uncheck();
  await page.getByRole("button", { name: "Salva come nuovo modello" }).click();
  await page.getByLabel("Nome del modello").fill("Chi seguiamo");
  await page.getByRole("button", { name: "Salva modello" }).click();
  await expect(page.getByText("Fatto: modello «Chi seguiamo» salvato.")).toBeVisible();
  const roma = (await scarica()).righe;
  expect(roma[0]).toEqual(["Cognome", "Nome"]);
  expect(roma.some(([cognome]) => cognome === "Greco")).toBe(true);

  await page.getByRole("button", { name: "Cambia sede" }).click();
  await page.getByLabel(/^Ostia/).check();
  await page.getByRole("button", { name: /Conferma sede/ }).click();
  await pagina(page, "Esporta");
  await page.getByRole("button", { name: "Usa: Chi seguiamo" }).click();
  expect((await scarica()).righe).toEqual([["Cognome", "Nome"]]); // la demo non ha pazienti a Ostia: quelli di Roma non escono
});
