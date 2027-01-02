// Prove dell'hub in Chromium (L07, DEC-65). API simulata con page.route, dati sintetici. Percorsi: accesso con cambio
// password al primo accesso e scelta sede; parametri (fuori dal consigliato, ripristino); elenco e creazione account
// con password temporanea mostrata una volta; tastiera e focus; nessun dato in localStorage o sessionStorage.
import { expect, test, type Page } from "@playwright/test";
import { RICORRENZA, PNG_BLU, PNG_ROSSO, PWD_NUOVA, PWD_PRIMO_ACCESSO, PWD_TEMP_CREATA, sedeA, sedeB, simulaApi, TENANT } from "./api";
import { VISITE } from "../unit/datiScenari";
import { allegato, annuncio, avviso, visita, conversazione, mappa, messaggio, proposta, trovato, urgenza } from "../unit/servitoreHub";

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
  const put = api.chiamate.find((c) => c.metodo === "PUT" && !c.percorso.includes("/admin-presence/")); // il segnale dell'hub parte da solo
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
  await expect(page.getByRole("button", { name: "Personalizza i riquadri" })).toBeVisible(); // la pagina iniziale si carica dopo la testata

  const nomi: string[] = [];
  const contorni: string[] = [];
  // Limite di sicurezza del giro: cresce con le voci del menu (Turni, W-STA-005; Richieste, W-REQ-003; hub amministrativo, W-HUB-001).
  for (let i = 0; i < 40; i++) {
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
  for (const atteso of ["Account", "Il mio account", "Esci", "Inizio", "Visite", "Cerca", "Storico", "Bozze", "Eventi", "Parametri", "Personalizza i riquadri"]) {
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
  expect(blu.api.chiamate.find((c) => c.metodo === "PUT" && !c.percorso.includes("/admin-presence/"))?.ifMatch).toBe('"2"');

  // Un file che non e PNG si ferma prima dell'invio.
  await page.getByLabel("Nuovo logo (PNG)").setInputFiles({ name: "foto.jpg", mimeType: "image/jpeg", buffer: Buffer.from("x") });
  await expect(page.getByRole("alert")).toContainText("non è un PNG");
  expect(blu.api.chiamate.filter((c) => c.metodo === "PUT" && !c.percorso.includes("/admin-presence/")).length).toBe(1);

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
  await expect(passi.getByRole("button", { name: "Operatori (fatto)" })).toBeVisible();
  await expect(passi.getByText(/in arrivo/)).toHaveCount(0);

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

test("pazienti: la Direzione crea un paziente, lo trova con la ricerca e lo modifica; nessun nome nell'indirizzo della pagina", async ({ page }) => {
  const api = simulaApi(page, { sedi: [sedeA], autenticato: true });
  await api.pronto;
  await page.goto("/");
  await expect(page.getByText("Sede Alfa (SA)")).toBeVisible();
  await page.getByRole("button", { name: "Pazienti", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Pazienti", exact: true })).toBeVisible();
  await expect(page.getByText(/Non c'è ancora nessun paziente in questa sede/)).toBeVisible();

  await page.getByRole("button", { name: "Nuovo paziente" }).click();
  await expect(page.getByRole("heading", { name: "Nuovo paziente" })).toBeFocused();
  await page.getByRole("button", { name: "Crea paziente" }).click();
  await expect(page.getByText("Errore: Scrivi il nome.")).toBeVisible();
  await page.getByLabel("Nome", { exact: true }).fill("Giulia");
  await page.getByLabel("Cognome").fill("Bianchi");
  await page.getByLabel("Telefono", { exact: true }).fill("3331112222");
  await page.getByRole("button", { name: "Crea paziente" }).click();
  await expect(page.getByText("Fatto: paziente creato.")).toBeVisible();
  const post = api.chiamate.find((c) => c.metodo === "POST" && c.percorso.endsWith("/patients"));
  expect(post?.corpo).toEqual({ first_name: "Giulia", last_name: "Bianchi", phone: "3331112222" });

  await page.getByLabel("Telefono", { exact: true }).fill("3335556666");
  await page.getByRole("button", { name: "Salva anagrafica" }).click();
  await expect(page.getByText("Fatto: anagrafica salvata.")).toBeVisible();
  const patch = api.chiamate.find((c) => c.metodo === "PATCH" && c.percorso.includes("/patients/"));
  expect(patch?.ifMatch).toBe('"1"');

  await page.getByRole("button", { name: "Torna all'elenco" }).click();
  await page.getByLabel(/Cerca per nome/).fill("bianchi");
  await page.getByRole("button", { name: "Cerca", exact: true }).click();
  await expect(page.getByRole("row", { name: /Bianchi Giulia 3335556666/ })).toBeVisible();
  expect(new URL(page.url()).search).toBe("");
  expect(page.url()).not.toMatch(/bianchi/i);
  await nessunDatoNelBrowser(page);
  expect(api.esterne).toEqual([]);
});

test("richieste: la Direzione crea una bozza con ricorrenza, controlla i duplicati, la invia alla pianificazione e la filtra; nessun dato nell'indirizzo", async ({ page }) => {
  const api = simulaApi(page, { sedi: [sedeA], autenticato: true, prestazioni: true });
  await api.pronto;
  api.pazienti.push({ id: "c0000000-0000-4000-8000-000000000101", first_name: "Giulia", last_name: "Bianchi", phone: "3331112222", version: 1 });
  await page.goto("/");
  await expect(page.getByText("Sede Alfa (SA)")).toBeVisible();
  await page.getByRole("button", { name: "Richieste", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Richieste", exact: true })).toBeVisible();
  await expect(page.getByText(/Non c'è ancora nessuna richiesta in questa sede/)).toBeVisible();

  await page.getByRole("button", { name: "Nuova richiesta" }).click();
  await expect(page.getByRole("heading", { name: "Nuova richiesta" })).toBeFocused();
  await page.getByRole("button", { name: "Scegli Bianchi Giulia" }).click();
  await page.getByLabel("Prestazione", { exact: true }).selectOption({ label: "Medicazione" });
  await page.getByRole("button", { name: "Salva la bozza" }).click();
  await expect(page.getByText("Errore: Scrivi la data della prestazione.")).toBeVisible();
  await page.getByLabel("Si ripete").check();
  await page.getByLabel("lunedì").check();
  await page.getByLabel("mercoledì").check();
  await page.getByLabel("Prima data possibile").fill("2026-12-21");
  await page.getByLabel("Dopo un numero di occorrenze").check();
  await page.getByLabel("Numero di occorrenze", { exact: true }).fill("3");
  await page.getByLabel("Priorità", { exact: true }).selectOption("urgente");
  await page.getByRole("button", { name: "Salva la bozza" }).click();
  await expect(page.getByText(/Fatto: bozza salvata/)).toBeVisible();
  const post = api.chiamate.find((c) => c.metodo === "POST" && c.percorso.endsWith("/requests"));
  expect(post?.chiave).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
  expect(JSON.stringify(post?.corpo)).not.toContain("site_id");
  expect(post?.corpo).toMatchObject({ priority: "urgente", lines: [{ recurrence: { weekdays: [1, 3], start_date: "2026-12-21", occurrence_count: 3, end_date: null } }] });

  await page.getByRole("button", { name: "Controlla e prepara l'invio" }).click();
  await expect(page.getByRole("group", { name: "Conferma dell'invio per la pianificazione" })).toBeVisible();
  await page.getByRole("button", { name: "Invia per la pianificazione" }).click();
  await expect(page.getByText(/Fatto: richiesta inviata per la pianificazione/)).toBeVisible();
  expect(api.chiamate.find((c) => c.metodo === "PATCH" && c.percorso.includes("/requests/"))?.ifMatch).toBe('"1"');
  await expect(page.getByRole("table", { name: /Occorrenze della richiesta/ }).getByRole("row")).toHaveCount(4);

  await page.getByRole("button", { name: "Torna all'elenco" }).click();
  await page.getByLabel("Stato", { exact: true }).selectOption("bozza");
  await expect(page.getByText(/Nessuna richiesta corrisponde ai filtri/)).toBeVisible();
  await page.getByLabel("Stato", { exact: true }).selectOption("da_pianificare");
  await expect(page.getByRole("row", { name: /Giulia Bianchi Da pianificare Urgente/ })).toBeVisible();
  expect(new URL(page.url()).search).toBe("");
  expect(page.url()).not.toMatch(/bianchi|giulia/i);
  await nessunDatoNelBrowser(page);
  expect(api.esterne).toEqual([]);
});

test("richieste: finestra inesistente per l'ora legale con le date; la tastiera raggiunge il modulo", async ({ page }) => {
  const api = simulaApi(page, { sedi: [sedeA], autenticato: true, prestazioni: true });
  await api.pronto;
  api.pazienti.push({ id: "c0000000-0000-4000-8000-000000000101", first_name: "Giulia", last_name: "Bianchi", phone: "3331112222", version: 1 });
  await page.goto("/");
  await expect(page.getByText("Sede Alfa (SA)")).toBeVisible();
  const voce = page.getByRole("button", { name: "Richieste", exact: true });
  await voce.focus();
  await expect(voce).toBeFocused();
  await page.keyboard.press("Enter");
  await page.getByRole("button", { name: "Nuova richiesta" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Nuova richiesta" })).toBeFocused();
  await page.getByRole("button", { name: "Scegli Bianchi Giulia" }).click();
  await page.getByLabel("Prestazione", { exact: true }).selectOption({ label: "Medicazione" });
  await page.getByLabel("Data", { exact: true }).fill("2026-03-29");
  await page.getByLabel("Dalle (HH:MM)", { exact: true }).fill("03:00");
  await page.getByLabel("Alle (HH:MM)", { exact: true }).fill("05:00");
  await page.getByRole("button", { name: "Salva la bozza" }).click();
  await expect(page.getByText(/L'orario scelto non esiste.*Date coinvolte: 29\/03\/2026\./)).toBeVisible();
  await expect(page.getByText(/Fatto:/)).toHaveCount(0);
  expect(api.richiesteServizio).toHaveLength(0);
});

async function scegliSedeAlfa(page: Page) {
  await expect(page.getByRole("heading", { name: "Scegli la sede" })).toBeVisible();
  await page.getByLabel("Sede Alfa (SA)").check();
  await page.getByRole("button", { name: "Conferma sede Sede Alfa" }).click();
  await expect(page.getByText("Sede Alfa (SA)")).toBeVisible();
}

test("trasferimenti: chiede una persona all'altra sede nell'ora locale, poi accetta una richiesta per figura scegliendo la persona", async ({ page }) => {
  const api = simulaApi(page, { sedi: [sedeA, sedeB], autenticato: true });
  const INF = "a0000000-0000-4000-8000-000000000001";
  api.operatori.push({ id: "d0000000-0000-4000-8000-000000000001", code: "OP-001", first_name: "Giulia", last_name: "Bianchi", main_site_id: sedeA.id, status: "attivo", status_reason_code: null, driving_eligible: true, account_id: null, qualifications: [{ qualification_id: INF, code: "INF", label: "Infermiere", valid_from: "2026-12-01" }], equipment: [], missing_equipment: [], version: 1 });
  // richiesta in arrivo per figura (la sede Beta chiede un Infermiere alla sede Alfa)
  api.richieste.push({ id: "a1000000-0000-4000-8000-000000000900", origin_site_id: sedeA.id, destination_site_id: sedeB.id, operator_id: null, qualification_id: INF, starts_at: "2026-12-21T07:00:00Z", ends_at: "2026-12-28T17:00:00Z", state: "in_attesa", requested_at: "2026-12-11T10:00:00Z", requested_by: "22222222-2222-4222-8222-222222222222", decided_at: null, decided_by: null, assignment_id: null, version: 3 });
  await api.pronto;
  await page.goto("/");
  await scegliSedeAlfa(page);
  await page.getByRole("button", { name: "Operatori", exact: true }).click();
  await page.getByRole("button", { name: "Richieste di trasferimento" }).click();
  await expect(page.getByRole("heading", { name: "Richieste di trasferimento" })).toBeVisible();

  // In arrivo: la figura chiesta dalla sede Beta; accettazione con scelta della persona e If-Match della versione letta.
  await expect(page.getByRole("rowheader", { name: "Una figura: Infermiere" })).toBeVisible();
  await expect(page.getByRole("cell", { name: "21/12/2026, 08:00", exact: true })).toBeVisible(); // 07:00 UTC = ora di Roma
  await page.getByRole("button", { name: /^Accetta la richiesta dal 21\/12\/2026, 08:00/ }).click();
  const pannello = page.getByRole("group", { name: "Accettare la richiesta" });
  await expect(pannello).toBeFocused();
  await expect(pannello.getByRole("button", { name: "Conferma l'accettazione" })).toBeDisabled();
  await pannello.getByLabel("Persona da trasferire").selectOption({ label: "Bianchi Giulia (OP-001)" });
  await pannello.getByRole("button", { name: "Conferma l'accettazione" }).click();
  await expect(page.getByText(/Fatto: richiesta accettata\. Il trasferimento verso Sede Beta \(SB\) è registrato\./)).toBeVisible();
  const accetta = api.chiamate.find((c) => c.percorso.endsWith("/accept"));
  expect(accetta?.ifMatch).toBe('"3"');
  expect(accetta?.corpo).toEqual({ operator_id: "d0000000-0000-4000-8000-000000000001" });

  // Nuova richiesta per persona: periodo nell'ora di Roma, inviato con offset +01:00; compare fra le uscite.
  await page.getByRole("button", { name: "Chiedi un operatore a un'altra sede" }).click();
  await expect(page.getByRole("heading", { name: "Chiedi un operatore a un'altra sede" })).toBeFocused();
  await page.getByLabel("Sede a cui chiedere").selectOption({ label: "Sede Beta (SB)" });
  await page.getByLabel("Persona", { exact: true }).selectOption({ label: "Rossi Sara (B-001) – Infermiere" });
  await page.getByLabel(/^Inizio/).fill("2026-12-22T08:00");
  await page.getByLabel(/^Fine/).fill("2026-12-23T18:00");
  await page.getByRole("button", { name: "Controlla la richiesta" }).click();
  await expect(page.getByText(/chiedere a Sede Beta \(SB\) Rossi Sara \(B-001\), dal 22\/12\/2026, 08:00 al 23\/12\/2026, 18:00/)).toBeVisible();
  expect(api.conteggio("POST", `/api/v1/tenants/${TENANT}/sites/${sedeA.id}/transfer-requests`)).toBe(0);
  await page.getByRole("button", { name: "Invia la richiesta" }).click();
  await expect(page.getByText(/Fatto: richiesta inviata a Sede Beta \(SB\)/)).toBeVisible();
  const nuova = api.chiamate.find((c) => c.metodo === "POST" && c.percorso.endsWith("/transfer-requests"));
  expect(nuova?.corpo).toEqual({ origin_site_id: sedeB.id, operator_id: "b0000000-0000-4000-8000-000000000001", starts_at: "2026-12-22T08:00:00+01:00", ends_at: "2026-12-23T18:00:00+01:00" });
  await expect(page.getByLabel("Quali richieste")).toHaveValue("out");
  await expect(page.getByRole("rowheader", { name: "Persona: Rossi Sara (B-001)" })).toBeVisible();

  // Ritiro con conferma e If-Match; un'azione gia decisa da altri darebbe 409/412 (provato nei test unitari).
  await page.getByRole("button", { name: /^Ritira la richiesta dal 22\/12\/2026, 08:00/ }).click();
  await page.getByRole("button", { name: "Conferma il ritiro" }).click();
  await expect(page.getByText("Fatto: richiesta ritirata.")).toBeVisible();
  await nessunDatoNelBrowser(page);
  expect(api.esterne).toEqual([]);
});

test("sedi: la Direzione crea una sede e la ritrova nell'elenco; il menu Sedi e raggiungibile da tastiera", async ({ page }) => {
  const api = simulaApi(page, { sedi: [sedeA], autenticato: true });
  await api.pronto;
  await page.goto("/");
  await expect(page.getByText("Sede Alfa (SA)")).toBeVisible();
  const voce = page.getByRole("button", { name: "Sedi", exact: true });
  await voce.focus();
  await expect(voce).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Sedi", exact: true })).toBeVisible();
  await expect(page.getByRole("row", { name: /SA Sede Alfa/ })).toBeVisible();
  await page.getByRole("button", { name: "Nuova sede" }).click();
  await expect(page.getByRole("heading", { name: "Nuova sede" })).toBeFocused();
  await page.getByLabel("Codice della sede").fill("SG");
  await page.getByLabel("Nome", { exact: true }).fill("Sede Gamma");
  await page.getByRole("button", { name: "Crea la sede" }).click();
  await expect(page.getByText("Fatto: sede Sede Gamma (SG) creata.")).toBeVisible();
  await expect(page.getByRole("row", { name: /SG Sede Gamma Europe\/Rome/ })).toBeVisible();
  expect(api.chiamate.find((c) => c.metodo === "POST" && c.percorso.endsWith("/sites"))?.corpo).toEqual({ code: "SG", name: "Sede Gamma", timezone: "Europe/Rome" });
  await nessunDatoNelBrowser(page);
  expect(api.esterne).toEqual([]);
});

// --- Pianificazione (W-HUB-006, UI-REQ-05/07) ---

async function apriRichiestaDaPianificare(page: Page, sedi = [sedeA], priorita = "ordinaria") {
  const api = simulaApi(page, { sedi, autenticato: true, prestazioni: true });
  await api.pronto;
  api.pazienti.push({ id: "c0000000-0000-4000-8000-000000000101", first_name: "Giulia", last_name: "Bianchi", phone: "3331112222", version: 1 });
  api.richiesteServizio.push({
    id: "e0000000-0000-4000-8000-000000000100", patient_id: "c0000000-0000-4000-8000-000000000101", patient_display: "Giulia Bianchi", priority: priorita, deadline: null, state: "da_pianificare", version: 2,
    lines: [{ line_no: 1, kind: "ricorrente", requested_date: null, service_id: "c0000000-0000-4000-8000-000000000001", service_revision_id: "d0000000-0000-4000-8000-000000000001", service_name: "Medicazione", authorized_duration_s: 1800, window: { start: "08:00", end: "12:00", mode: "inizio" }, recurrence: { id: RICORRENZA, ended_from: null, weekdays: [1, 3], start_date: "2026-12-21", end_date: null, occurrence_count: 3 }, extra_roles: [], extra_equipment: [], occurrences: 3 }] as never,
  });
  await page.goto("/");
  if (sedi.length > 1) {
    await page.getByLabel("Sede Alfa (SA)").check();
    await page.getByRole("button", { name: "Conferma sede Sede Alfa" }).click();
  }
  await expect(page.getByText("Sede Alfa (SA)")).toBeVisible();
  await page.getByRole("button", { name: "Richieste", exact: true }).click();
  await page.getByRole("button", { name: /^Apri la richiesta/ }).click();
  await expect(page.getByRole("table", { name: /Occorrenze della richiesta/ })).toBeVisible();
  return api;
}
async function compilaVerifica(page: Page, data: string) {
  await page.getByLabel(new RegExp(`^Canale della verifica, ${data}`)).selectOption("telefono");
  await page.getByLabel(new RegExp(`^Esito della verifica, ${data}`)).selectOption("accettato");
  await page.getByRole("button", { name: new RegExp(`^Usa l'ora attuale per ${data}`) }).click();
}

test("pianificazione: conferma parziale della serie con verifica per occorrenza, da tastiera; l'esito compare solo dopo il server", async ({ page }) => {
  const api = await apriRichiestaDaPianificare(page);
  await page.getByRole("button", { name: "Proponi per la serie" }).click();
  await expect(page.getByRole("heading", { name: /^Risultato della ricerca per tutta la serie/ })).toBeFocused();
  await expect(page.getByText(/Questa è solo una proposta: non è ancora una visita/).first()).toBeVisible();
  await page.getByRole("button", { name: "Anteprima e conferma della serie" }).click();
  await expect(page.getByRole("heading", { name: /^Anteprima e conferma della proposta/ })).toBeFocused();
  await expect(page.getByText("Non confermata")).toBeVisible();
  // l'ultima occorrenza si toglie dalla selezione con la tastiera
  const ultima = page.getByLabel(/^Conferma l'occorrenza del 28\/12\/2026/);
  await ultima.focus();
  await page.keyboard.press("Space");
  await expect(ultima).not.toBeChecked();
  await expect(page.getByLabel(/^Canale della verifica, 28\/12\/2026/)).toHaveCount(0);
  await page.getByRole("button", { name: "Conferma le visite" }).click();
  await expect(page.getByText(/Scegli il canale della verifica col paziente/).first()).toBeVisible();
  expect(api.chiamate.some((c) => c.percorso.endsWith("/confirm"))).toBe(false);
  await compilaVerifica(page, "21/12/2026");
  await compilaVerifica(page, "23/12/2026");
  await page.getByRole("button", { name: "Conferma le visite" }).click();
  await expect(page.getByRole("heading", { name: "Esito del server" })).toBeFocused();
  await expect(page.getByText(/Fatto: il server ha confermato 2 visite/).first()).toBeVisible();
  await expect(page.getByText("Confermata dal server")).toBeVisible();
  const conf = api.chiamate.filter((c) => c.percorso.endsWith("/confirm"));
  expect(conf).toHaveLength(1);
  expect(conf[0]!.chiave).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
  expect(conf[0]!.ifMatch).toMatch(/^"a{63}\d"$/);
  expect((conf[0]!.corpo as { selected_occurrence_ids: string[] }).selected_occurrence_ids).toEqual(["f0000000-0000-4000-8000-000000000000", "f0000000-0000-4000-8000-000000000001"]);
  // la richiesta e riletta: resta da pianificare solo l'occorrenza non confermata
  await expect(page.getByRole("table", { name: /Occorrenze della richiesta/ }).getByRole("row")).toHaveCount(2);
  await nessunDatoNelBrowser(page);
  expect(api.esterne).toEqual([]);
});

test("urgenza: la visita che ritarda si vede prima di scegliere e vuole la sua verifica col paziente", async ({ page }) => {
  const api = await apriRichiestaDaPianificare(page, [sedeA], "urgente");
  await page.getByRole("button", { name: /^Cerca slot per il 21\/12\/2026/ }).click();
  await expect(page.getByText(/delle 10:15 comincerebbe alle 10:23, 8 minuti dopo l'orario concordato/)).toBeVisible();
  await expect(page.getByText(/Questa squadra è già in giro/)).toBeVisible();
  await page.getByRole("button", { name: "Anteprima e conferma dello slot 1" }).click();
  await compilaVerifica(page, "21/12/2026");
  await page.getByRole("button", { name: "Conferma le visite" }).click();
  // il focus va alla verifica che manca, e niente e partito
  await expect(page.getByLabel("Canale della verifica, visita delle 10:15")).toBeFocused();
  expect(api.chiamate.some((c) => c.percorso.endsWith("/confirm"))).toBe(false);
  await compilaVerifica(page, "visita delle 10:15");
  await page.getByRole("button", { name: "Conferma le visite" }).click();
  await expect(page.getByRole("heading", { name: "Esito del server" })).toBeVisible();
  const [conf] = api.chiamate.filter((c) => c.percorso.endsWith("/confirm"));
  expect((conf!.corpo as { affected_visit_verifications: unknown[] }).affected_visit_verifications).toHaveLength(1);
  await nessunDatoNelBrowser(page);
  expect(api.esterne).toEqual([]);
});

test("pianificazione: 412 sulla conferma, «Aggiorna proposta» rilegge il digest e la seconda conferma riesce; nessuna visita prima", async ({ page }) => {
  const api = await apriRichiestaDaPianificare(page);
  await page.getByRole("button", { name: /^Cerca slot per il 21\/12\/2026/ }).click();
  await expect(page.getByRole("button", { name: /^Anteprima e conferma dello slot/ })).toHaveCount(5);
  await page.getByRole("button", { name: "Altri slot" }).click();
  await expect(page.getByRole("button", { name: /^Anteprima e conferma dello slot/ })).toHaveCount(6);
  await page.getByRole("button", { name: "Anteprima e conferma dello slot 1" }).click();
  await compilaVerifica(page, "21/12/2026");
  const prop = [...api.pian.proposte.values()][0]!;
  const vecchio = prop.digest;
  prop.digest = "b".repeat(64);
  await page.getByRole("button", { name: "Conferma le visite" }).click();
  await expect(page.getByText(/la proposta è cambiata dopo che l'hai letta/)).toBeVisible();
  await expect(page.getByRole("heading", { name: "Esito del server" })).toHaveCount(0);
  await expect(page.getByText("Non confermata")).toBeVisible();
  await page.getByRole("button", { name: "Aggiorna proposta" }).click();
  await expect(page.getByText(/Proposta aggiornata: controlla gli slot e conferma di nuovo/)).toBeVisible();
  await page.getByRole("button", { name: "Conferma le visite" }).click();
  await expect(page.getByRole("heading", { name: "Esito del server" })).toBeVisible();
  await expect(page.getByText(/Fatto: il server ha confermato 1 visita/).first()).toBeVisible();
  const conf = api.chiamate.filter((c) => c.percorso.endsWith("/confirm"));
  expect(conf.map((c) => c.ifMatch)).toEqual([`"${vecchio}"`, `"${"b".repeat(64)}"`]);
  expect(conf[0]!.chiave).not.toBe(conf[1]!.chiave);
});

test("pianificazione: «Altre date» mostra le date alternative come indicazione, non confermabili", async ({ page }) => {
  const api = await apriRichiestaDaPianificare(page);
  api.pian.alternative.push({ service_date: "2026-12-22", first_start: "2026-12-22T08:00:00Z", slots_count: 4 });
  await page.getByRole("button", { name: /^Cerca slot per il 21\/12\/2026/ }).click();
  await page.getByRole("button", { name: "Altre date" }).click();
  await expect(page.getByRole("heading", { name: "Date alternative" })).toBeVisible();
  const riga = page.getByRole("table", { name: /Date vicine/ }).getByRole("row", { name: /22\/12\/2026/ });
  await expect(riga).toContainText("09:00");
  await expect(page.getByText(/non si confermano da qui/)).toBeVisible();
  expect(api.chiamate.filter((c) => c.percorso.endsWith("/slot-searches") && c.metodo === "POST").map((c) => (c.corpo as { include_alternative_dates: boolean }).include_alternative_dates)).toEqual([false, true]);
});

test("conflitti operativi: dal numero nel menu al rimedio in anteprima e alla verifica, solo con la tastiera; nessun dato nell'indirizzo", async ({ page }) => {
  const api = simulaApi(page, { sedi: [sedeA], autenticato: true, conflitto: { fattibile: true } });
  await api.pronto;
  await page.goto("/");
  const voce = page.getByRole("button", { name: "Conflitti operativi (1 aperto)" });
  await voce.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("row", { name: /Veicolo fermato dopo la conferma.*Confermata per il 21\/12\/2026.*Non fattibile \(!\)/ })).toBeVisible();
  await page.getByRole("button", { name: /^Apri il conflitto/ }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Conflitto: Veicolo fermato dopo la conferma" })).toBeFocused();
  await page.getByRole("button", { name: "Cerca rimedi" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Rimedi trovati: 1" })).toBeFocused();
  await expect(page.getByText(/nulla è stato salvato e la visita non è cambiata/)).toBeVisible();
  await page.getByRole("button", { name: "Segna verificato" }).click();
  await page.getByRole("button", { name: "Conferma la verifica" }).click();
  await expect(page.getByText("Fatto: conflitto segnato come verificato.")).toBeVisible();
  await expect(page.getByText(/Nessun conflitto aperto in questa sede/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Conflitti operativi", exact: true })).toBeVisible();
  expect(new URL(page.url()).search).toBe("");
  await nessunDatoNelBrowser(page);
  expect(api.esterne).toEqual([]);
});

test("modifica assistita: dal rimedio del conflitto alla conferma, solo con la tastiera; prima della conferma nulla cambia", async ({ page }) => {
  const api = simulaApi(page, { sedi: [sedeA], autenticato: true, conflitto: { fattibile: false } });
  await api.pronto;
  await page.goto("/");
  const premi = async (nome: string | RegExp) => { await page.getByRole("button", { name: nome }).focus(); await page.keyboard.press("Enter"); };
  await premi("Conflitti operativi (1 aperto)");
  await premi(/^Apri il conflitto/);
  await premi("Cerca rimedi");
  await premi("Usa il rimedio 1: altro veicolo");
  await expect(page.getByRole("heading", { name: /^Modifica della visita/ })).toBeFocused();
  await expect(page.getByRole("heading", { name: "Anteprima: si può fare" })).toBeVisible();
  await expect(page.getByText("Cambia: veicolo.")).toBeVisible();
  await premi("Conferma la modifica");
  const motivo = page.getByLabel("Motivo della modifica");
  await expect(motivo).toBeFocused();
  expect(api.chiamate.filter((c) => c.percorso.endsWith("/confirm"))).toEqual([]);
  await motivo.selectOption({ label: "Operatore o veicolo non disponibile" });
  await premi("Conferma la modifica");
  await expect(page.getByText(/^Fatto: visita modificata/)).toBeVisible();
  await expect(page.getByText(/Nessun conflitto aperto in questa sede/)).toBeVisible();
  expect(api.chiamate.filter((c) => c.percorso.endsWith("/confirm")).map((c) => c.corpo)).toEqual([{ reason_code: "indisponibilita_risorsa", patient_verification: null, approved_vehicle_changes: [] }]);
  expect(new URL(page.url()).search).toBe("");
  await nessunDatoNelBrowser(page);
  expect(api.esterne).toEqual([]);
});

test("scenari a confronto: dal conflitto alla conferma solo con la tastiera; prima della conferma nulla cambia", async ({ page }) => {
  const api = simulaApi(page, { sedi: [sedeA], autenticato: true, conflitto: { fattibile: false }, hub: { visite: VISITE } });
  await api.pronto;
  await page.goto("/");
  const premi = async (nome: string | RegExp) => { await page.getByRole("button", { name: nome }).focus(); await page.keyboard.press("Enter"); };
  await premi("Conflitti operativi (1 aperto)");
  await premi(/^Apri il conflitto/);
  await premi("Riorganizza il giro");
  await expect(page.getByRole("heading", { name: "Scenari trovati: 2" })).toBeFocused();
  await expect(page.getByRole("row", { name: "Visite che restano da sistemare 0 1 (!)" })).toBeVisible();
  await premi("Vedi lo scenario 2");
  await expect(page.getByRole("heading", { name: "Scenario 2: che cosa cambia" })).toBeFocused();
  await premi("Conferma lo scenario");
  await expect(page.getByLabel("Motivo della riorganizzazione")).toBeFocused();
  await page.getByLabel("Motivo della riorganizzazione").selectOption({ label: "Operatore o veicolo non disponibile" });
  await page.getByLabel(/^Approvo il cambio di veicolo/).focus();
  await page.keyboard.press("Space");
  await page.getByLabel("Come hai sentito il paziente").selectOption({ label: "Telefono" });
  await page.getByLabel("Risposta del paziente").selectOption({ label: "Il paziente accetta" });
  await premi("Usa l'ora attuale");
  expect(api.chiamate.filter((c) => c.percorso.endsWith("/confirm"))).toEqual([]);
  if (process.env["HCM_FOTO"]) await page.screenshot({ path: process.env["HCM_FOTO"], fullPage: true });
  await premi("Conferma lo scenario");
  await expect(page.getByText(/^Fatto: riorganizzazione confermata/)).toBeVisible();
  expect(new URL(page.url()).search).toBe("");
  await nessunDatoNelBrowser(page);
  expect(api.esterne).toEqual([]);
});

test("annullamento, termine della ricorrenza e trasferimento solo con la tastiera; nulla cambia prima della conferma", async ({ page }) => {
  const api = await apriRichiestaDaPianificare(page, [sedeA, sedeB]);
  const premi = async (nome: string | RegExp) => { await page.getByRole("button", { name: nome }).focus(); await page.keyboard.press("Enter"); };
  const scritture = () => api.chiamate.filter((c) => c.metodo === "POST" && /cancel$|recurrences|transfer$/.test(c.percorso));
  await premi(/^Annulla l'occorrenza del 21\/12\/2026/);
  await expect(page.getByRole("heading", { name: /^Annulla l'occorrenza del 21\/12\/2026/ })).toBeFocused();
  await premi("Conferma l'annullamento dell'occorrenza");
  await expect(page.getByLabel("Motivo dell'annullamento")).toBeFocused();
  expect(scritture()).toEqual([]);
  await page.getByLabel("Motivo dell'annullamento").selectOption({ label: "Lo chiede il paziente" });
  await premi("Conferma l'annullamento dell'occorrenza");
  await expect(page.getByText("Fatto: occorrenza annullata.")).toBeVisible();
  await expect(page.getByRole("row", { name: /21\/12\/2026.*Annullata il.*Motivo: lo chiede il paziente/ })).toBeVisible();

  await premi(/^Termina la ricorrenza/);
  await page.getByLabel("Prima data senza più visite").fill("2026-12-28");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Che cosa succede se confermi" })).toBeFocused();
  await page.getByLabel("Motivo del termine").selectOption({ label: "Altro" });
  await premi("Conferma il termine della ricorrenza");
  await expect(page.getByText(/^Fatto: ricorrenza terminata\. 1 occorrenza annullata\./)).toBeVisible();

  await premi("Trasferisci a un'altra sede");
  await page.getByLabel("Sede di destinazione").selectOption({ label: "Sede Beta (SB)" });
  await page.getByLabel("Motivo del trasferimento").selectOption({ label: "Altro" });
  await premi("Conferma il trasferimento");
  await expect(page.getByText(/^Fatto: richiesta trasferita a Sede Beta/)).toBeVisible();
  await expect(page.getByText("Giulia Bianchi")).toHaveCount(0);
  expect(scritture().map((c) => c.percorso.split("/").at(-1))).toEqual(["cancel", "preview-change", "terminate", "transfer"]);
  await nessunDatoNelBrowser(page);
  expect(api.esterne).toEqual([]);
});

test("visite e ricerca solo da tastiera: il titolo della visita riceve il focus, alla chiusura si torna all'elenco", async ({ page }) => {
  const api = simulaApi(page, { sedi: [sedeA], autenticato: true, hub: { visite: [visita({ agreed_start: new Date().toISOString() })] } });
  await api.pronto;
  await page.goto("/");
  const nav = page.getByRole("navigation", { name: "Pagine della sede" });
  await expect(page.getByRole("heading", { name: /Oggi in sede/ })).toBeVisible();
  await nav.getByRole("button", { name: "Visite", exact: true }).focus();
  await page.keyboard.press("Enter");
  const apri = page.getByRole("table").getByRole("button").first();
  await expect(apri).toBeVisible();
  await apri.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: /^Visita del/ })).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("button", { name: "Chiudi la visita" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: /^Visita del/ })).toHaveCount(0);
  await expect(page.locator(":focus")).toHaveCount(1); // il focus non si perde

  await nav.getByRole("button", { name: "Cerca", exact: true }).focus();
  await page.keyboard.press("Enter");
  await page.getByLabel("Che cosa cerchi").focus();
  await page.keyboard.type("a");
  await page.keyboard.press("Enter");
  await expect(page.getByText("Scrivi almeno 2 caratteri.")).toBeVisible();
  await nessunDatoNelBrowser(page);
  expect(api.esterne).toEqual([]);
});

test("giro in corso solo da tastiera: note separate e recupero in giornata; nulla parte prima del salvataggio", async ({ page }) => {
  const api = simulaApi(page, { sedi: [sedeA], autenticato: true, hub: {
    visite: [visita({ agreed_start: new Date().toISOString(), execution_state: "non_eseguita", execution: { arrived_at: null, started_at: null, ended_at: null, closed_at: new Date().toISOString(), reason_code: "paziente_assente", revision: 1, corrected: false, reopened_at: null } })],
    dettaglio: { changeable: false, cancellable: false, recoverable: true },
  } });
  await api.pronto;
  await page.goto("/");
  const premi = async (nome: string) => { await page.getByRole("button", { name: nome, exact: true }).focus(); await page.keyboard.press("Enter"); };
  const scritture = () => api.chiamate.filter((c) => /notes$|recovery$/.test(c.percorso) && c.metodo !== "GET");
  await premi("Visite");
  const apri = page.getByRole("table").getByRole("button").first();
  await expect(apri).toBeVisible();
  await apri.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Istruzioni per l'operatore" })).toBeVisible();
  await premi("Scrivi la nota interna");
  await expect(page.getByLabel("Testo")).toBeFocused();
  await page.keyboard.type("Richiamare alle 15");
  expect(scritture()).toEqual([]);
  await premi("Salva la nota");
  await expect(page.getByText("Fatto: nota salvata.")).toBeVisible();
  await expect(page.getByText("Richiamare alle 15")).toBeVisible();
  await expect(page.getByRole("button", { name: "Annulla la visita" })).toHaveCount(0);
  await premi("Recupera in giornata");
  await expect.poll(() => scritture().map((c) => `${c.metodo} ${c.percorso.split("/").at(-1)}`)).toEqual(["PATCH notes", "POST recovery"]);
  await nessunDatoNelBrowser(page);
  expect(api.esterne).toEqual([]);
});

test("rettifiche solo da tastiera: orari corretti dopo l'anteprima, nulla parte prima della conferma", async ({ page }) => {
  const id = visita().id;
  const orari = { arrived_at: "2026-12-21T08:00:10Z", started_at: "2026-12-21T08:02:00Z", ended_at: "2026-12-21T08:32:00Z" };
  const json = (corpo: unknown) => () => new Response(JSON.stringify(corpo), { status: 200, headers: { "Content-Type": "application/json" } });
  const api = simulaApi(page, { sedi: [sedeA], autenticato: true, hub: {
    visite: [visita({ agreed_start: new Date().toISOString(), execution_state: "completata", execution: { ...orari, closed_at: orari.ended_at, reason_code: null, revision: 3, corrected: false, reopened_at: null } })],
    dettaglio: { changeable: false, cancellable: false },
    forza: {
      [`POST /visits/${id}/actual-time-corrections/preview`]: [json({ before: { times: orari, duration_s: 1800, start_delay_min: 2 }, after: { times: orari, duration_s: 2580, start_delay_min: 2 }, overlaps: [] })],
      [`POST /visits/${id}/actual-time-corrections`]: [json({ visit_id: id, execution_state: "completata", execution_revision: 4 })],
    },
  } });
  await api.pronto;
  await page.goto("/");
  const premi = async (nome: string) => { await page.getByRole("button", { name: nome, exact: true }).focus(); await page.keyboard.press("Enter"); };
  const scritture = () => api.chiamate.filter((c) => c.metodo === "POST" && /preview$|corrections$/.test(c.percorso)).map((c) => c.percorso.split("/").at(-1));
  await premi("Visite");
  const apri = page.getByRole("table").getByRole("button").first();
  await expect(apri).toBeVisible();
  await apri.focus();
  await page.keyboard.press("Enter");
  await premi("Correggi gli orari veri");
  await expect(page.getByRole("heading", { name: "Correggere gli orari veri" })).toBeFocused();
  await page.getByLabel("Fine", { exact: true }).fill("2026-12-21T09:45");
  await page.getByLabel("Motivo", { exact: true }).selectOption({ label: "Orario registrato sbagliato" });
  await premi("Vedi che cosa cambia");
  await expect(page.getByRole("heading", { name: "Che cosa cambia" })).toBeFocused();
  expect(scritture()).toEqual(["preview"]);
  await premi("Conferma la correzione");
  await expect(page.getByText(/^Fatto: orari corretti/)).toBeVisible();
  expect(scritture()).toEqual(["preview", "actual-time-corrections"]);
  await nessunDatoNelBrowser(page);
  expect(api.esterne).toEqual([]);
});

test("chi va avvisato solo da tastiera: si dice come gli si e parlato, niente parte prima della conferma", async ({ page }) => {
  const TS = "2026-12-21T08:00:10Z";
  const api = simulaApi(page, { sedi: [sedeA], autenticato: true, hub: {
    visite: [visita({ agreed_start: new Date().toISOString(), assignment_execution_state: "in_attesa_comunicazione" })],
    dettaglio: {
      handovers: [{ id: "h-1", operator_id: "o", operator_name: "Gialli Bruno", cause: "riassegnata", blocking: true, state: "aperto", created_at: TS, informed_at: null, channel: null, verified_at: null, verified_by_name: null }],
      deliveries: [{ operator_id: "p", operator_name: "Neri Anna", state: "aggiornamento_non_consegnato", received_at: TS, opened: false }],
    },
    forza: { "POST /planning/assignment-notices/h-1/verify-communication": [() => new Response(JSON.stringify({ assignment_execution_state: "eseguibile" }), { status: 200, headers: { "Content-Type": "application/json" } })] },
  } });
  await api.pronto;
  await page.goto("/");
  const premi = async (nome: string) => { await page.getByRole("button", { name: nome, exact: true }).focus(); await page.keyboard.press("Enter"); };
  const conferme = () => api.chiamate.filter((c) => c.metodo === "POST" && c.percorso.endsWith("/verify-communication")).length;
  await premi("Visite");
  const apri = page.getByRole("table").getByRole("button").first();
  await expect(apri).toBeVisible();
  await expect(page.getByRole("table")).toContainText("Squadra ferma");
  await apri.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("region", { name: "Da avvisare" })).toContainText("la squadra nuova non può cominciare");
  await premi("Ho avvisato Gialli Bruno");
  await expect(page.getByLabel("Come")).toBeFocused();
  expect(conferme()).toBe(0);
  await premi("Conferma: è avvisato");
  await expect(page.getByText("Fatto: Gialli Bruno risulta avvisato. La squadra nuova può cominciare.")).toBeVisible();
  expect(conferme()).toBe(1);
  await nessunDatoNelBrowser(page);
  expect(api.esterne).toEqual([]);
});

test("avvisi: dal numero nel menu alla visita di un'altra sede solo con la tastiera; testo ingrandito senza tagli; nessun dato nell'indirizzo", async ({ page }) => {
  const altrove = avviso(2, { site_id: sedeB.id, site_name: sedeB.name });
  const api = simulaApi(page, { sedi: [sedeA, sedeB], autenticato: true, hub: { visite: [visita()], avvisi: [avviso(1, { read: true }), altrove] } });
  await api.pronto;
  await page.goto("/");
  await page.getByLabel("Sede Alfa (SA)").check();
  await page.getByRole("button", { name: "Conferma sede Sede Alfa" }).click();
  await page.getByRole("button", { name: "Avvisi (1 da leggere)" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Avvisi di tutte le tue sedi" })).toBeVisible();
  await page.setViewportSize({ width: 640, height: 800 }); // come un ingrandimento al 200%
  const largo = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(largo).toBeLessThanOrEqual(0);
  await page.getByRole("row", { name: /Sede Beta/ }).getByRole("button", { name: "Apri la visita (passa alla sede Sede Beta)" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByText("Sede Beta (SB)")).toBeVisible();
  await expect(page.getByRole("heading", { name: /Visita del 21\/12\/2026/ })).toBeFocused();
  expect(api.stato.contesto).toBe(sedeB.id);
  expect(new URL(page.url()).search).toBe("");
  await nessunDatoNelBrowser(page);
  expect(api.esterne).toEqual([]);
});

test("messaggi: si legge e si risponde solo con la tastiera; testo ingrandito senza tagli; nessun dato nell'indirizzo", async ({ page }) => {
  const lungo = Array.from({ length: 30 }, (_, i) => messaggio(i + 1, i === 29 ? `Il citofono non va ${"x".repeat(120)}` : `Messaggio ${i + 1}`));
  const api = simulaApi(page, { sedi: [sedeA], autenticato: true, hub: { chat: [conversazione(1, lungo, { letti: 29 })] } });
  await api.pronto;
  await page.goto("/");
  await page.getByRole("button", { name: "Messaggi (1 da leggere)" }).focus();
  await page.keyboard.press("Enter");
  await page.getByRole("button", { name: /Neri Anna/ }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Neri Anna: canale della sede" })).toBeFocused();
  await expect(page.getByRole("log").getByText(/Il citofono non va/)).toBeInViewport(); // si parte dal più nuovo
  await expect(page.getByRole("button", { name: "Messaggi", exact: true })).toBeVisible(); // letto
  await page.setViewportSize({ width: 640, height: 800 }); // come un ingrandimento al 200%
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
  await page.getByLabel("Messaggio per Neri Anna").focus();
  await page.keyboard.type("Suona al vicino");
  await page.keyboard.press("Tab"); // gli allegati, facoltativi
  await page.keyboard.press("Tab");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("log").getByText("Suona al vicino")).toBeInViewport();
  expect(new URL(page.url()).search).toBe("");
  await nessunDatoNelBrowser(page);
  expect(api.esterne).toEqual([]);
});

test("allegati: si scelgono, si mandano e si aprono solo con la tastiera; testo ingrandito senza tagli; niente nell'indirizzo", async ({ page }) => {
  const foto = allegato(1, `scala ${"x".repeat(100)}.png`, "image/png");
  const api = simulaApi(page, { sedi: [sedeA], autenticato: true, hub: { contenuto: new Uint8Array(PNG_ROSSO), chat: [conversazione(1, [messaggio(1, "", { attachments: [foto, allegato(2, "ore.pdf")] })], { letti: 1 })] } });
  await api.pronto;
  await page.goto("/");
  const premi = async (nome: string | RegExp) => { await page.getByRole("button", { name: nome }).first().focus(); await page.keyboard.press("Enter"); };
  await premi("Messaggi");
  await premi(/Neri Anna.*2 allegati/);
  await page.getByLabel(/^Allegati \(/).setInputFiles([
    { name: `Turni ${"y".repeat(100)}.pdf`, mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.7") },
    { name: "programma.exe", mimeType: "application/octet-stream", buffer: Buffer.from("MZ") },
  ]);
  const scelti = page.getByRole("list", { name: "File da mandare" });
  await expect(scelti).toContainText("Pronto");
  await expect(scelti).toContainText("non è una foto JPG o PNG");
  await expect(page.getByRole("button", { name: "Invia", exact: true })).toBeDisabled();
  await page.setViewportSize({ width: 640, height: 800 }); // come un ingrandimento al 200%
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
  if (process.env["HCM_SCATTI"]) await page.screenshot({ path: `${process.env["HCM_SCATTI"]}/allegati.png`, fullPage: true });
  await premi("Togli programma.exe");
  await expect(page.getByLabel(/^Allegati \(/)).toBeFocused();
  await premi(/^Mostra scala/);
  await expect(page.getByRole("img", { name: /^Foto scala/ })).toBeVisible();
  await expect(page.getByRole("button", { name: /^Nascondi scala/ })).toBeFocused();
  const scaricato = page.waitForEvent("download");
  await premi("Scarica ore.pdf");
  expect((await scaricato).suggestedFilename()).toBe("ore.pdf");
  await premi(/^Invia$/);
  await expect(page.getByRole("log").getByText(/^Turni y/)).toBeVisible();
  await expect(scelti).toHaveCount(0);
  expect(new URL(page.url()).search).toBe("");
  await nessunDatoNelBrowser(page);
  expect(api.esterne).toEqual([]);
});

test("annunci solo con la tastiera: pubblicare, vedere chi ha aperto, archiviare; testo ingrandito senza tagli", async ({ page }) => {
  const vecchio = annuncio(1, { title: `Riunione ${"x".repeat(100)}`, opened_count: 1, not_opened_count: 1 });
  const api = simulaApi(page, { sedi: [sedeA], autenticato: true, hub: { annunci: [vecchio], apertureDi: { [vecchio.id]: [{ operator_name: "Neri Anna", first_opened_at: "2026-12-14T08:30:00Z", received_at: "2026-12-14T09:00:00Z" }] } } });
  await api.pronto;
  await page.goto("/");
  const premi = async (nome: string | RegExp) => { await page.getByRole("button", { name: nome, exact: true }).first().focus(); await page.keyboard.press("Enter"); };
  const largo = () => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  await premi("Annunci");
  await premi("Scrivi un annuncio");
  await expect(page.getByLabel("Titolo")).toBeFocused();
  await page.keyboard.type("Chiusura del 24");
  await page.keyboard.press("Tab");
  await page.keyboard.type(`La sede chiude alle 13 ${"y".repeat(120)}`);
  if (process.env["HCM_SCATTI"]) await page.screenshot({ path: `${process.env["HCM_SCATTI"]}/annunci-nuovo.png`, fullPage: true });
  await premi("Pubblica l'annuncio");
  await expect(page.locator("p[role=status]")).toContainText("«Chiusura del 24» pubblicato");
  await expect(page.getByRole("heading", { name: "Annunci per gli operatori" })).toBeFocused();
  await page.setViewportSize({ width: 640, height: 800 }); // come un ingrandimento al 200%
  const riunione = page.getByRole("article", { name: /^Riunione/ });
  await riunione.getByRole("button", { name: "Vedi chi l'ha aperto" }).focus();
  await page.keyboard.press("Enter");
  await expect(riunione).toContainText("Neri Anna: 14/12/2026, 09:30, senza rete");
  await riunione.getByRole("button", { name: "Archivia" }).focus();
  await page.keyboard.press("Enter");
  await expect(riunione.getByRole("button", { name: "Sì, archivia" })).toBeFocused();
  expect(await largo()).toBeLessThanOrEqual(0);
  if (process.env["HCM_SCATTI"]) await page.screenshot({ path: `${process.env["HCM_SCATTI"]}/annunci.png`, fullPage: true });
  await page.keyboard.press("Enter");
  await expect(riunione).toHaveCount(0);
  await premi("Archivio");
  await expect(riunione).toContainText("Archiviato il");
  await expect(riunione.getByRole("button", { name: "Archivia" })).toHaveCount(0);
  expect(new URL(page.url()).search).toBe("");
  await nessunDatoNelBrowser(page);
  expect(api.esterne).toEqual([]);
});

test("messaggi urgenti solo con la tastiera: dall'avviso in ogni pagina a «risolta»; testo ingrandito senza tagli", async ({ page }) => {
  const u = urgenza(1, { preview: `La porta è chiusa ${"x".repeat(100)}` });
  const api = simulaApi(page, { sedi: [sedeA], autenticato: true, hub: { visite: [visita()], urgenze: [u, urgenza(2, { state: "in_carico", assigned_name: "Collega Prova" })], chat: [conversazione(1, [messaggio(1, u.preview, { urgent: u })])] } });
  await api.pronto;
  await page.goto("/");
  const premi = async (nome: string | RegExp) => { await page.getByRole("button", { name: nome }).first().focus(); await page.keyboard.press("Enter"); };
  const largo = () => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  await expect(page.getByRole("alert")).toContainText("1 urgente da prendere in carico");
  if (process.env["HCM_SCATTI"]) await page.screenshot({ path: `${process.env["HCM_SCATTI"]}/urgenze-striscia.png` });
  await premi("Apri i messaggi urgenti");
  const zona = page.getByRole("region", { name: "Messaggi urgenti" });
  await expect(zona).toContainText("nessuno l'ha ancora presa in carico");
  if (process.env["HCM_SCATTI"]) await page.screenshot({ path: `${process.env["HCM_SCATTI"]}/urgenze.png`, fullPage: true });
  await premi("Prendi in carico");
  await expect(zona).toContainText("In carico a te");
  await page.setViewportSize({ width: 640, height: 800 }); // come un ingrandimento al 200%
  expect(await largo()).toBeLessThanOrEqual(0);
  await premi("Risolvi");
  await page.getByLabel(/^Com'è finita/).focus();
  await page.keyboard.type("Ha aperto la figlia");
  await page.keyboard.press("Tab");
  await page.keyboard.press("Enter");
  await expect(zona).toContainText("Fatto: urgenza di Neri Anna risolta.");
  expect(await largo()).toBeLessThanOrEqual(0);
  await premi(/^Non sono disponibile$/);
  await expect(page.getByText("non disponibile", { exact: true })).toBeVisible();
  if (process.env["HCM_SCATTI"]) await page.screenshot({ path: `${process.env["HCM_SCATTI"]}/urgenze-stretta.png`, fullPage: true });
  expect(new URL(page.url()).search).toBe("");
  await nessunDatoNelBrowser(page);
  expect(api.esterne).toEqual([]);
});

test("mappa dei mezzi e indirizzo corretto solo con la tastiera; testo ingrandito senza tagli; nessuna mappa esterna", async ({ page }) => {
  const api = simulaApi(page, { sedi: [sedeA], autenticato: true, hub: { visite: [visita()], mappa: mappa(), proposte: [proposta()] } });
  await api.pronto;
  await page.goto("/");
  const premi = async (nome: string) => { await page.getByRole("button", { name: nome, exact: true }).focus(); await page.keyboard.press("Enter"); };
  await premi("Mappa dei mezzi");
  await expect(page.getByRole("region", { name: "Elenco dei mezzi" })).toContainText("quell'uscita è a rischio");
  // i segni stanno dentro il foglio
  const foglio = (await page.getByRole("img", { name: /Schema con la sede/ }).boundingBox())!;
  for (const g of await page.locator(".mappa-mezzo, .mappa-visita, .mappa-sede").all()) {
    const b = (await g.boundingBox())!;
    expect(b.x >= foglio.x && b.y >= foglio.y && b.x + b.width <= foglio.x + foglio.width + 1 && b.y + b.height <= foglio.y + foglio.height + 1).toBe(true);
  }
  if (process.env["HCM_SCATTI"]) await page.screenshot({ path: `${process.env["HCM_SCATTI"]}/mappa.png`, fullPage: true });
  await page.setViewportSize({ width: 640, height: 800 }); // come un ingrandimento al 200%
  const largo = () => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(await largo()).toBeLessThanOrEqual(0);
  await premi("Indirizzi da controllare");
  await expect(page.getByRole("article", { name: "Rosa Bianchi" })).toContainText("Via Prova 10");
  expect(await largo()).toBeLessThanOrEqual(0);
  await premi("Controlla e correggi l'indirizzo");
  if (process.env["HCM_SCATTI"]) await page.screenshot({ path: `${process.env["HCM_SCATTI"]}/indirizzi.png`, fullPage: true });
  await premi("Conferma la correzione");
  await expect(page.getByText("Fatto: l'indirizzo di Rosa Bianchi è corretto.")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Indirizzi da controllare" })).toBeFocused();
  expect(new URL(page.url()).search).toBe("");
  await nessunDatoNelBrowser(page);
  expect(api.esterne).toEqual([]);
});

test("archivio dei messaggi: si cerca, si rilegge e si torna solo con la tastiera; testo ingrandito senza tagli; parole mai nell'indirizzo", async ({ page }) => {
  const c = conversazione(1, Array.from({ length: 12 }, (_, i) => messaggio(i + 1, `Messaggio ${i + 1}`)), { letti: 12 });
  const file = allegato(1, `verbale ${"x".repeat(100)}.pdf`);
  const items = [trovato(8, { id: c.messaggi[7]!.id, body: `Ecco ${"y".repeat(150)}`, attachments: [file], found_in_files: [file.id] }), trovato(9, { kind: "annuncio", conversation_id: null, operator_name: null, operator_id: null, sequence: null, title: "Orario estivo", body: "Dal lunedì" })];
  const api = simulaApi(page, { sedi: [sedeA], autenticato: true, hub: { chat: [c], archivio: [{}, { items, pending_files: 1 }] } });
  await api.pronto;
  await page.goto("/");
  const premi = async (nome: string | RegExp) => { await page.getByRole("button", { name: nome }).first().focus(); await page.keyboard.press("Enter"); };
  await premi(/^Messaggi/);
  await premi("Cerca nell'archivio");
  await expect(page.getByRole("heading", { name: "Cercare nell'archivio" })).toBeFocused();
  await expect(page.getByRole("button", { name: "Cerca", exact: true })).toBeEnabled(); // finché la pagina carica i più recenti, Invio non cerca
  await page.getByLabel(/^Parole da cercare/).focus();
  await page.keyboard.type("guanti");
  await page.keyboard.press("Enter");
  const risultati = page.getByRole("list", { name: "Risultati" });
  await expect(risultati).toContainText("Trovato dentro il file");
  await premi("Leggi i messaggi vicini");
  await expect(page.getByRole("region", { name: "Messaggi vicini" })).toContainText("quello trovato");
  await expect(page.getByText("· quello trovato")).toBeInViewport();
  if (process.env["HCM_SCATTI"]) await page.screenshot({ path: `${process.env["HCM_SCATTI"]}/archivio.png`, fullPage: true });
  await page.setViewportSize({ width: 640, height: 800 }); // come un ingrandimento al 200%
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
  await premi("Apri la conversazione");
  await expect(page.getByRole("heading", { name: "Neri Anna: canale della sede" })).toBeFocused();
  await premi("Torna ai risultati della ricerca");
  await expect(risultati).toBeVisible();
  expect(new URL(page.url()).search).toBe("");
  await nessunDatoNelBrowser(page);
  expect(api.esterne).toEqual([]);
});

test("esporta: si scelgono elenco, colonne e formato e si scarica solo con la tastiera; testo ingrandito senza tagli; niente nell'indirizzo", async ({ page }) => {
  const api = simulaApi(page, { sedi: [sedeA], autenticato: true });
  await api.pronto;
  const col = (key: string, label: string, base = true) => ({ key, label, default: base });
  const modello = { id: "ef000000-0000-4000-8000-000000000001", version: 1, label: "Visite urgenti della settimana", dataset: "visite", columns: ["inizio", "paziente", "operatori"], format: "xlsx", filters: { priority: "urgente" }, period: "prossimi_7" };
  const corpi: unknown[] = [];
  await page.route("**/export-templates", (r) => r.fulfill({ json: { items: [modello], unusable: [] } }));
  await page.route("**/sites/*/exports", (r) => {
    if (r.request().method() === "POST") { corpi.push(r.request().postDataJSON()); return r.fulfill({ contentType: "text/csv", body: "Inizio\r\n" }); }
    return r.fulfill({ json: { max_days: 366, max_pdf_columns: 8, items: [{ dataset: "visite", label: "Visite", needs_period: true, max_rows: 5000, note: "", filters: ["visit_state", "priority", "service_id", "operator_id", "vehicle_id"], columns: [
      col("inizio", "Inizio concordato"), col("durata", "Durata (min)"), col("paziente", "Paziente"), col("indirizzo", "Indirizzo", false), col("telefono", "Telefono", false), col("prestazione", "Prestazione"), col("operatori", "Operatori"), col("veicolo", "Veicolo"), col("stato", "Stato"), col("iniziata", "Inizio effettivo", false),
    ] }] } });
  });
  await page.goto("/");
  const premi = async (nome: string) => { await page.getByRole("button", { name: nome, exact: true }).focus(); await page.keyboard.press("Enter"); };
  await premi("Esporta");
  await premi("Usa: Visite urgenti della settimana");
  await expect(page.getByRole("heading", { name: /^Che cosa esportare, dal modello/ })).toBeFocused();
  await page.getByRole("checkbox", { name: "Indirizzo" }).focus();
  await page.keyboard.press("Space");
  await page.getByLabel("Formato").focus();
  await page.keyboard.type("CSV");
  const attesa = page.waitForEvent("download");
  await premi("Scarica il file");
  expect((await attesa).suggestedFilename()).toMatch(/^visite_SA_\d{4}-\d\d-\d\d_\d{4}-\d\d-\d\d_filtrato\.csv$/);
  await expect(page.getByText(/^Fatto: il file è pronto/)).toBeVisible();
  expect(corpi).toMatchObject([{ dataset: "visite", columns: ["inizio", "paziente", "indirizzo", "operatori"], format: "csv", filters: { priority: "urgente" } }]);
  const scatto = async (nome: string) => { if (process.env["HCM_SCATTI"]) await page.screenshot({ path: `${process.env["HCM_SCATTI"]}/${nome}.png`, fullPage: true }); };
  await scatto("esporta");
  for (const width of [640, 390]) { // 640: come un ingrandimento al 200%
    await page.setViewportSize({ width, height: 800 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
  }
  await scatto("esporta-390");
  expect(new URL(page.url()).search).toBe("");
  await nessunDatoNelBrowser(page);
  expect(api.esterne).toEqual([]);
});
