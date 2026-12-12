// Prove dell'hub in Chromium (L07, DEC-65). API simulata con page.route, dati sintetici. Percorsi: accesso con cambio
// password al primo accesso e scelta sede; parametri (fuori dal consigliato, ripristino); elenco e creazione account
// con password temporanea mostrata una volta; tastiera e focus; nessun dato in localStorage o sessionStorage.
import { expect, test, type Page } from "@playwright/test";
import { PNG_BLU, PNG_ROSSO, PWD_NUOVA, PWD_PRIMO_ACCESSO, PWD_TEMP_CREATA, sedeA, sedeB, simulaApi, TENANT } from "./api";

const NOME_PARAM = "Margine di viaggio in percentuale";

async function nessunDatoNelBrowser(page: Page) {
  const dati = await page.evaluate(() => ({
    locale: Object.entries(localStorage),
    sessione: Object.entries(sessionStorage),
  }));
  expect(dati.locale, "localStorage deve restare vuoto").toEqual([]);
  expect(dati.sessione, "sessionStorage deve restare vuoto").toEqual([]);
}

test("accesso con cambio della password temporanea e poi scelta della sede", async ({ page }) => {
  const api = simulaApi(page, { sedi: [sedeA, sedeB], primoAccesso: true });
  await api.pronto;
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Accesso a HCM" })).toBeVisible();

  await page.getByLabel("Codice azienda").fill("AZIENDA-PROVA");
  await page.getByLabel("Nome utente").fill("nuovo.utente");
  await page.getByLabel("Password", { exact: true }).fill(PWD_PRIMO_ACCESSO);
  await page.getByRole("button", { name: "Accedi" }).click();

  const titoloCambio = page.getByRole("heading", { name: "Scegli una nuova password" });
  await expect(titoloCambio).toBeVisible();
  await expect(titoloCambio).toBeFocused(); // il focus passa al titolo del nuovo passo

  // Password diverse: errore, nessuna chiamata al server.
  await page.getByLabel("Nuova password", { exact: true }).fill(PWD_NUOVA);
  await page.getByLabel("Ripeti la nuova password").fill("diversa-diversa-1");
  await page.getByRole("button", { name: "Salva nuova password" }).click();
  await expect(page.getByRole("alert")).toContainText("non coincidono");
  expect(api.conteggio("POST", "/api/v1/auth/password/initial-change")).toBe(0);

  await page.getByLabel("Ripeti la nuova password").fill(PWD_NUOVA);
  await page.getByRole("button", { name: "Salva nuova password" }).click();

  // Due sedi: la sede non e attiva finche il server non risponde alla scelta.
  await expect(page.getByRole("heading", { name: "Scegli la sede" })).toBeVisible();
  await expect(page.getByText("da scegliere")).toBeVisible();
  await expect(page.getByText("Azienda Prova")).toBeVisible();
  const conferma = page.getByRole("button", { name: "Conferma sede" });
  await expect(conferma).toBeDisabled();
  await page.getByLabel("Sede Beta (SB)").check();
  await page.getByRole("button", { name: "Conferma sede Sede Beta" }).click();

  await expect(page.getByText("Sede Beta (SB)")).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Pagine della sede" })).toBeVisible();
  expect(api.stato.contesto).toBe(sedeB.id);
  expect(api.stato.passwordCambiata).toBe(true);
  await nessunDatoNelBrowser(page);
  expect(api.esterne).toEqual([]);
});

test("parametri: conferma fuori dal consigliato e ripristino del valore dell'azienda", async ({ page }) => {
  const api = simulaApi(page, { sedi: [sedeA], autenticato: true });
  await api.pronto;
  await page.goto("/");
  await expect(page.getByText("Sede Alfa (SA)")).toBeVisible(); // sede unica: attivata dal server
  await page.getByRole("navigation", { name: "Pagine della sede" }).getByRole("button", { name: "Parametri" }).click();

  const voce = page.getByRole("listitem", { name: NOME_PARAM });
  await expect(voce).toBeVisible();
  await expect(page.getByRole("button", { name: "Azienda", exact: true })).toHaveCount(0); // 403 sull'azienda: scheda nascosta
  await expect(voce.getByRole("button", { name: /Ripristina/ })).toHaveCount(0);

  await voce.getByRole("button", { name: `Modifica ${NOME_PARAM}` }).click();
  await page.getByLabel(/Nuovo valore/).fill("25");
  await page.getByRole("button", { name: "Controlla la modifica" }).click();
  const conferma = page.getByRole("group", { name: /Conferma della modifica/ });
  await expect(conferma).toContainText("fuori dall'intervallo consigliato");
  expect(api.conteggio("PUT", `/api/v1/tenants/${TENANT}/sites/${sedeA.id}/parameters/travel_buffer_percent`)).toBe(0);
  await conferma.getByRole("button", { name: "Salva fuori dal consigliato" }).click();

  await expect(page.getByText(/valore salvato \(25%\)/)).toBeVisible();
  const put = api.chiamate.find((c) => c.metodo === "PUT");
  expect(put?.ifMatch).toBe('"0"');
  expect(put?.corpo).toEqual({ value: 25, confirm_outside_recommended: true });
  await expect(voce.getByText("(valore di questa sede)")).toBeVisible();

  await voce.getByRole("button", { name: /Ripristina il valore dell'azienda/ }).click();
  const ripristino = page.getByRole("group", { name: /Conferma del ripristino/ });
  expect(api.conteggio("DELETE", `/api/v1/tenants/${TENANT}/sites/${sedeA.id}/parameters/travel_buffer_percent`)).toBe(0);
  await ripristino.getByRole("button", { name: "Conferma il ripristino" }).click();
  await expect(page.getByText(/ora questa sede usa il valore dell'azienda/)).toBeVisible();
  await expect(voce.getByRole("button", { name: /Ripristina/ })).toHaveCount(0);
  expect(api.chiamate.find((c) => c.metodo === "DELETE")?.ifMatch).toBe('"1"');
  await nessunDatoNelBrowser(page);
  expect(api.esterne).toEqual([]);
});

test("account: elenco e creazione con password temporanea mostrata una sola volta", async ({ page }) => {
  const api = simulaApi(page, { sedi: [sedeA, sedeB], autenticato: true });
  await api.pronto;
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Scegli la sede" })).toBeVisible();
  await page.getByLabel("Sede Alfa (SA)").check();
  await page.getByRole("button", { name: "Conferma sede Sede Alfa" }).click();
  await page.getByRole("button", { name: "Account", exact: true }).click();

  await expect(page.getByRole("heading", { name: "Account", exact: true })).toBeVisible();
  const tabella = page.getByRole("table", { name: "Account che puoi gestire" });
  await expect(tabella.getByRole("row", { name: /Anna Verdi/ })).toBeVisible();
  await expect(tabella.getByRole("row", { name: /Utente Prova/ })).toBeVisible();

  await page.getByRole("button", { name: "Nuovo account" }).click();
  await page.getByLabel("Nome utente").fill("marco.rossi");
  await page.getByLabel("Nome e cognome").fill("Marco Rossi");
  await page.getByLabel("Ruolo").selectOption("operatore");
  await page.getByRole("button", { name: "Crea account" }).click();
  await expect(page.getByText("Errore: scegli almeno una sede.")).toBeVisible();
  expect(api.conteggio("POST", `/api/v1/tenants/${TENANT}/accounts`)).toBe(0);
  await page.getByLabel("Sede Alfa (SA)").check();
  await page.getByRole("button", { name: "Crea account" }).click();

  const titolo = page.getByRole("heading", { name: "Account creato: password temporanea" });
  await expect(titolo).toBeVisible();
  await expect(titolo).toBeFocused();
  await expect(page.getByText(PWD_TEMP_CREATA)).toBeVisible();
  await expect(page.getByText("si vede solo ora")).toBeVisible();
  await nessunDatoNelBrowser(page);

  await page.getByRole("button", { name: "Chiudi e dimentica la password" }).click();
  await expect(page.getByText(PWD_TEMP_CREATA)).toHaveCount(0);
  await expect(page.getByRole("table", { name: "Account che puoi gestire" }).getByRole("row", { name: /Marco Rossi/ })).toBeVisible();
  expect(await page.content()).not.toContain(PWD_TEMP_CREATA); // la password non resta nel documento
  await nessunDatoNelBrowser(page);
  expect(api.esterne).toEqual([]);
});

test("tastiera: Tab raggiunge i controlli principali e il focus e visibile", async ({ page }) => {
  const api = simulaApi(page, { sedi: [sedeA], autenticato: true });
  await api.pronto;
  await page.goto("/");
  await expect(page.getByText("Sede Alfa (SA)")).toBeVisible();

  const nomi: string[] = [];
  const contorni: string[] = [];
  for (let i = 0; i < 12; i++) {
    await page.keyboard.press("Tab");
    const info = await page.evaluate(() => {
      const e = document.activeElement as HTMLElement;
      const s = getComputedStyle(e);
      if (e === document.body) return null; // finito il giro dei controlli della pagina
      return { nome: e.getAttribute("aria-label") ?? e.textContent?.trim() ?? e.tagName, contorno: `${s.outlineStyle} ${s.outlineWidth}` };
    });
    if (!info) break;
    nomi.push(info.nome);
    contorni.push(info.contorno);
  }
  for (const atteso of ["Account", "Il mio account", "Esci", "Appunto", "Eventi", "Parametri"]) {
    expect(nomi, `Tab deve raggiungere «${atteso}»`).toContain(atteso);
  }
  contorni.forEach((c, i) => expect(c, `contorno di «${nomi[i]}»`).toMatch(/^solid 3px$/));

  // Con la tastiera si apre la pagina Parametri e si arriva al pulsante di modifica.
  await page.getByRole("button", { name: "Parametri" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("listitem", { name: NOME_PARAM })).toBeVisible();
  await page.getByRole("button", { name: `Modifica ${NOME_PARAM}` }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByLabel(/Nuovo valore/)).toBeVisible();
  await nessunDatoNelBrowser(page);
  expect(api.esterne).toEqual([]);
});

test("cataloghi: la Direzione aggiunge una qualifica e disattiva una qualifica in uso dopo aver visto le prestazioni", async ({ page }) => {
  const api = simulaApi(page, { sedi: [sedeA], autenticato: true });
  await api.pronto;
  await page.goto("/");
  await expect(page.getByText("Sede Alfa (SA)")).toBeVisible();
  await page.getByRole("button", { name: "Cataloghi", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Cataloghi" })).toBeVisible();
  const infermiere = page.getByRole("row", { name: /INF/ });
  await expect(infermiere).toContainText("Medicazione (MED)");

  await page.getByLabel("Codice", { exact: true }).fill("OSS");
  await page.getByLabel("Nome", { exact: true }).fill("Operatore socio-sanitario");
  await page.getByRole("button", { name: "Aggiungi qualifica" }).click();
  await expect(page.getByText("Aggiunta: Operatore socio-sanitario (OSS).")).toBeVisible();
  await expect(page.getByRole("row", { name: /OSS/ })).toContainText("Nessuna prestazione");

  await infermiere.getByRole("button", { name: "Disattiva Infermiere" }).click();
  const conferma = page.getByRole("group", { name: /Conferma della disattivazione/ });
  await expect(conferma).toContainText("richiesta da 1 prestazione");
  await expect(conferma).toContainText("Medicazione (MED)");
  expect(api.chiamate.filter((c) => c.metodo === "PATCH").length).toBe(0); // niente prima della conferma
  await conferma.getByRole("button", { name: "Conferma la disattivazione" }).click();
  await expect(infermiere).toContainText("Disattivato");
  const patch = api.chiamate.find((c) => c.metodo === "PATCH");
  expect(patch?.ifMatch).toBe('"1"');
  expect(patch?.corpo).toEqual({ active: false });
  await nessunDatoNelBrowser(page);
  expect(api.esterne).toEqual([]);
});

test("cataloghi: l'Amministrativo senza delega su tutte le sedi riceve 403 e la pagina passa in sola lettura", async ({ page }) => {
  const api = simulaApi(page, { sedi: [sedeA], autenticato: true, ruolo: "amministrativo" });
  await api.pronto;
  await page.goto("/");
  await expect(page.getByText("Sede Alfa (SA)")).toBeVisible();
  await page.getByRole("button", { name: "Cataloghi", exact: true }).click();
  await expect(page.getByRole("row", { name: /INF/ })).toContainText("Infermiere");
  await expect(page.getByText(/Sola lettura/)).toHaveCount(0);
  await page.getByLabel("Codice").fill("LOG");
  await page.getByLabel("Nome").fill("Logopedista");
  await page.getByRole("button", { name: "Aggiungi qualifica" }).click();
  await expect(page.getByText(/Sola lettura/)).toBeVisible();
  await expect(page.getByRole("button", { name: /^(Rinomina|Disattiva|Riattiva|Aggiungi)/ })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Storico di Infermiere" })).toBeVisible();
});

test("marchio: due aziende con nome e logo diversi, ognuna vede il proprio; la Direzione carica e toglie il logo", async ({ browser }) => {
  const apri = async (marchio: Parameters<typeof simulaApi>[1]["marchio"]) => {
    const contesto = await browser.newContext({ baseURL: "http://127.0.0.1:4173", locale: "it-IT" });
    const page = await contesto.newPage();
    const api = simulaApi(page, { sedi: [sedeA], autenticato: true, marchio });
    await api.pronto;
    await page.goto("/");
    await expect(page.getByText("Sede Alfa (SA)")).toBeVisible();
    return { page, api, contesto };
  };
  const rossa = await apri({ nome: "Casa Rossa", logo: PNG_ROSSO, registro: "Rossa Srl" });
  const blu = await apri({ registro: "Blu Spa", logo: PNG_BLU });
  const intestazione = (p: Page) => p.getByRole("banner");
  const sorgente = (p: Page) => intestazione(p).getByRole("img").evaluate(async (img: HTMLImageElement) => {
    await img.decode();
    const c = document.createElement("canvas");
    c.width = 1; c.height = 1;
    const x = c.getContext("2d")!;
    x.drawImage(img, 0, 0);
    return Array.from(x.getImageData(0, 0, 1, 1).data.slice(0, 3));
  });
  await expect(intestazione(rossa.page).getByText("Casa Rossa")).toBeVisible();
  await expect(intestazione(rossa.page).getByRole("img", { name: "Logo di Casa Rossa" })).toBeVisible();
  await expect(intestazione(blu.page).getByText("Blu Spa")).toBeVisible();
  await expect(intestazione(blu.page).getByRole("img", { name: "Logo di Blu Spa" })).toBeVisible();
  expect(await sorgente(rossa.page)).toEqual([200, 30, 30]);
  expect(await sorgente(blu.page)).toEqual([30, 60, 200]);

  // La Direzione di «Blu» cambia nome e sostituisce il logo: l'intestazione cambia solo dopo la risposta.
  const page = blu.page;
  await page.getByRole("button", { name: "Logo e nome", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Logo e nome" })).toBeVisible();
  await page.getByLabel("Nome mostrato", { exact: true }).fill("Blu Assistenza");
  await page.getByRole("button", { name: "Salva il nome" }).click();
  await expect(page.getByText("Nome mostrato cambiato: Blu Assistenza.")).toBeVisible();
  await expect(intestazione(page).getByText("Blu Assistenza")).toBeVisible();

  await page.getByLabel("Nuovo logo (PNG)").setInputFiles({ name: "logo.png", mimeType: "image/png", buffer: PNG_ROSSO });
  await page.getByRole("button", { name: "Carica il logo" }).click();
  await expect(page.getByText("Logo caricato.")).toBeVisible();
  expect(await sorgente(page)).toEqual([200, 30, 30]);
  expect(blu.api.chiamate.find((c) => c.metodo === "PUT")?.ifMatch).toBe('"2"');

  // Un file che non e PNG si ferma prima dell'invio.
  await page.getByLabel("Nuovo logo (PNG)").setInputFiles({ name: "foto.jpg", mimeType: "image/jpeg", buffer: Buffer.from("x") });
  await expect(page.getByRole("alert")).toContainText("non è un PNG");
  expect(blu.api.chiamate.filter((c) => c.metodo === "PUT").length).toBe(1);

  await page.getByRole("button", { name: "Togli il logo" }).click();
  expect(blu.api.chiamate.filter((c) => c.metodo === "DELETE").length).toBe(0);
  await page.getByRole("button", { name: "Conferma: togli il logo" }).click();
  await expect(page.getByText("Logo tolto.")).toBeVisible();
  await expect(intestazione(page).getByRole("img")).toHaveCount(0);
  await expect(intestazione(page).getByText("Blu Assistenza")).toBeVisible();
  // L'altra azienda non e cambiata.
  await expect(intestazione(rossa.page).getByRole("img", { name: "Logo di Casa Rossa" })).toBeVisible();
  await nessunDatoNelBrowser(page);
  expect([...rossa.api.esterne, ...blu.api.esterne]).toEqual([]);
  await rossa.contesto.close();
  await blu.contesto.close();
});

test("marchio: l'Amministrativo senza delega su tutte le sedi riceve 403 e la pagina passa in sola lettura", async ({ page }) => {
  const api = simulaApi(page, { sedi: [sedeA], autenticato: true, ruolo: "amministrativo" });
  await api.pronto;
  await page.goto("/");
  await expect(page.getByText("Sede Alfa (SA)")).toBeVisible();
  await page.getByRole("button", { name: "Logo e nome", exact: true }).click();
  await expect(page.getByText(/Sola lettura/)).toHaveCount(0);
  await page.getByLabel("Nome mostrato", { exact: true }).fill("Nuovo nome");
  await page.getByRole("button", { name: "Salva il nome" }).click();
  await expect(page.getByText(/Sola lettura/)).toBeVisible();
  await expect(page.getByRole("button", { name: /^(Salva il nome|Carica il logo|Togli il logo)/ })).toHaveCount(0);
});

test("configurazione iniziale: si apre al primo accesso, riprende dal passo salvato, conferma i parametri e completa", async ({ page }) => {
  const api = simulaApi(page, { sedi: [sedeA], autenticato: true, onboarding: { prestazione: true } });
  await api.pronto;
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Configurazione iniziale" })).toBeVisible();
  const passi = page.getByRole("navigation", { name: "Passi della configurazione iniziale" });
  await expect(passi.getByRole("button", { name: "Parametri (da fare)" })).toBeVisible();
  await expect(passi.getByText("Operatori (in arrivo)")).toBeVisible();

  // Interrompere: si salva il passo e si ricarica la pagina; si riprende da li.
  await passi.getByRole("button", { name: /Parametri/ }).click();
  await expect(page.getByRole("heading", { name: "Parametri", level: 3 })).toBeVisible();
  expect(api.ob.passo).toBe("parametri");
  await page.reload();
  await expect(page.getByRole("heading", { name: "Parametri", level: 3 })).toBeVisible();

  await page.getByRole("button", { name: "Conferma i parametri attuali" }).click();
  await page.getByRole("group", { name: "Conferma dei parametri" }).getByRole("button", { name: "Conferma i parametri" }).click();
  await expect(page.getByText("Parametri confermati.", { exact: true }).first()).toBeVisible();

  await page.getByRole("button", { name: "Vai al passo successivo: Verifica e completamento" }).click();
  await expect(page.getByText("È tutto pronto per completare.")).toBeVisible();
  await page.getByRole("button", { name: "Completa la configurazione iniziale" }).click();
  await page.getByRole("button", { name: "Conferma: completa la configurazione" }).click();

  // Interfaccia ordinaria: il wizard e la sua voce spariscono.
  await expect(page.getByRole("navigation", { name: "Pagine della sede" })).toBeVisible();
  await expect(page.getByRole("banner").getByRole("button", { name: "Configurazione iniziale" })).toHaveCount(0);
  expect(api.ob.completato).toBe(true);
  expect(api.chiamate.filter((c) => c.metodo !== "GET" && c.percorso.includes("/onboarding")).map((c) => c.ifMatch)).toEqual(['"0"', '"1"', '"2"', '"3"']);
  await nessunDatoNelBrowser(page);
  expect(api.esterne).toEqual([]);
});

test("operatori: la Direzione crea un operatore con due qualifiche e lo ritrova nell'elenco", async ({ page }) => {
  const api = simulaApi(page, { sedi: [sedeA], autenticato: true });
  api.qualifiche.push({ id: "a0000000-0000-4000-8000-000000000002", code: "OSS", label: "Operatore socio-sanitario", active: true, version: 1 });
  await api.pronto;
  await page.goto("/");
  await expect(page.getByText("Sede Alfa (SA)")).toBeVisible();
  await page.getByRole("button", { name: "Operatori", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Operatori", exact: true })).toBeVisible();
  await expect(page.getByText(/Non c'è ancora nessun operatore in questa sede/)).toBeVisible();

  await page.getByRole("button", { name: "Nuovo operatore" }).click();
  await expect(page.getByRole("heading", { name: "Nuovo operatore" })).toBeFocused();
  await page.getByLabel("Codice operatore").fill("OP-100");
  await page.getByLabel("Nome", { exact: true }).fill("Elena");
  await page.getByLabel("Cognome").fill("Verdi");
  await page.getByLabel(/Infermiere/).check();
  await page.getByLabel(/Operatore socio-sanitario/).check();
  await page.getByRole("button", { name: "Crea operatore" }).click();
  await expect(page.getByText(/Fatto: operatore Verdi Elena \(OP-100\) creato\./)).toBeVisible();

  // Prima la creazione, poi l'assegnazione delle due qualifiche con la versione appena restituita.
  const post = api.chiamate.find((c) => c.metodo === "POST" && c.percorso.endsWith("/operators"));
  expect(post?.corpo).toEqual({ code: "OP-100", first_name: "Elena", last_name: "Verdi", driving_eligible: true });
  const put = api.chiamate.find((c) => c.metodo === "PUT" && c.percorso.endsWith("/qualifications"));
  expect(put?.ifMatch).toBe('"1"');
  expect(put?.corpo).toEqual({ qualification_ids: ["a0000000-0000-4000-8000-000000000001", "a0000000-0000-4000-8000-000000000002"] });

  await page.getByRole("button", { name: "Torna all'elenco" }).click();
  const riga = page.getByRole("row", { name: /OP-100/ });
  await expect(riga).toContainText("Verdi Elena");
  await expect(riga).toContainText("Infermiere (INF), Operatore socio-sanitario (OSS)");
  await nessunDatoNelBrowser(page);
  expect(api.esterne).toEqual([]);
});
