// Passo 1 di W-CFG-003: cambio password al primo accesso, recupero, link delle email, «Il mio account». Fetch finto,
// nessuna rete, nessun dato reale. Il server finto risponde come il contratto OpenAPI (codici 202/401/403/409/422/429).
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import App from "../../src/App";
import { creaClient } from "../../src/api/client";
import { leggiLinkDaUrl } from "../../src/api/link";
import Radice from "../../src/Radice";
import { CODICE_TOTP, creaServitore, json, problema, PWD, sedeA, type Opzioni } from "./servitore";

const TEMP = "temporanea-1";
const NUOVA = "una-password-lunga-e-nuova";
const SEGRETO = "JBSWY3DPEHPK3PXP";

afterEach(() => {
  cleanup();
  localStorage.clear();
  sessionStorage.clear();
  vi.restoreAllMocks();
});

interface OpzioniAccount extends Opzioni {
  limiteRecupero?: boolean;
  sessioni?: { id: string; current: boolean; device_label: string | null; client_kind: string }[];
}

const ISO = "2026-12-10T09:00:00Z";
function avvia(opz: OpzioniAccount) {
  const base = creaServitore(opz);
  const sessioni = [...(opz.sessioni ?? [{ id: "s-corrente", current: true, device_label: "Questo browser", client_kind: "web" }])];
  const chiamate = base.chiamate;
  const fetchFinto = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const r = input instanceof Request ? input : new Request(input, init);
    const percorso = new URL(r.url).pathname;
    const corpo = r.method === "POST" ? ((await r.clone().json().catch(() => undefined)) as Record<string, string> | undefined) : undefined;
    const chiave = `${r.method} ${percorso}`;
    const registra = () => chiamate.push({ metodo: r.method, percorso, ...(corpo ? { corpo } : {}) });
    const sessioneAperta = base.stato.autenticato;
    if (chiave === "POST /api/v1/auth/login" && corpo?.password === TEMP) {
      registra();
      return json(200, { status: "password_change_required", challenge: "cambio-1" });
    }
    if (chiave === "POST /api/v1/auth/password/initial-change") {
      registra();
      if (corpo?.challenge !== "cambio-1") return problema(401, "sfida_non_valida");
      const n = corpo.new_password ?? "";
      if (n.length < 12) return json(422, { ...problema(422, "validazione").status && { type: "x", title: "x", status: 422, code: "validazione", correlation_id: "c" }, field_errors: [{ field: "new_password", code: "password_troppo_corta" }] });
      if (opz.totp) return json(200, { status: "totp_required", challenge: "sfida-1" });
      base.stato.autenticato = true;
      return json(200, { status: "authenticated" });
    }
    if (chiave === "POST /api/v1/auth/recovery/start") {
      registra();
      return opz.limiteRecupero ? problema(429, "troppe_richieste") : json(202, { status: "accepted" });
    }
    if (chiave === "POST /api/v1/auth/recovery/complete") {
      registra();
      if (corpo?.token !== "tok-ok") return problema(401, "link_non_valido");
      if ((corpo.new_password ?? "").length < 12) return json(422, { type: "x", title: "x", status: 422, code: "validazione", correlation_id: "c", field_errors: [{ field: "new_password", code: "password_comune" }] });
      return json(200, { status: "password_changed" });
    }
    if (chiave === "POST /api/v1/me/email/verification/complete") {
      registra();
      return corpo?.token === "tok-mail" ? json(200, { status: "verified" }) : problema(401, "link_non_valido");
    }
    if (percorso.startsWith("/api/v1/me/") && !sessioneAperta) return problema(401, "non_autenticato");
    if (chiave === "POST /api/v1/me/password/change") {
      registra();
      if (corpo?.current_password !== PWD) return problema(403, "password_corrente_non_valida");
      if ((corpo.new_password ?? "").length < 12) return json(422, { type: "x", title: "x", status: 422, code: "validazione", correlation_id: "c", field_errors: [{ field: "new_password", code: "password_troppo_corta" }] });
      return json(200, { ticket: null, ticket_expires_at: ISO });
    }
    if (chiave === "POST /api/v1/me/totp/setup") {
      registra();
      return base.stato.totp ? problema(409, "totp_gia_attivo") : json(200, { secret: SEGRETO, otpauth_uri: `otpauth://totp/HCM:utente?secret=${SEGRETO}` });
    }
    if (chiave === "POST /api/v1/me/totp/activate") {
      registra();
      if (corpo?.current_password !== PWD) return problema(403, "password_corrente_non_valida");
      if (corpo.code !== CODICE_TOTP) return json(422, { type: "x", title: "x", status: 422, code: "validazione", correlation_id: "c", field_errors: [{ field: "code", code: "codice_non_valido" }] });
      base.stato.totp = true;
      return json(200, { ticket: null, ticket_expires_at: ISO });
    }
    if (chiave === "POST /api/v1/me/totp/disable") {
      registra();
      if (!base.stato.totp) return problema(409, "totp_non_attivo");
      if (corpo?.code !== CODICE_TOTP) return json(422, { type: "x", title: "x", status: 422, code: "validazione", correlation_id: "c", field_errors: [{ field: "code", code: "codice_non_valido" }] });
      base.stato.totp = false;
      return json(200, { ticket: null, ticket_expires_at: ISO });
    }
    if (chiave === "POST /api/v1/me/email/verification/start") {
      registra();
      return corpo?.current_password !== PWD ? problema(403, "password_corrente_non_valida") : json(202, { status: "accepted" });
    }
    if (chiave === "GET /api/v1/me/sessions") {
      registra();
      return json(200, { items: sessioni.map((s) => ({ ...s, issued_at: ISO, last_activity_at: ISO, expires_at: ISO })) });
    }
    if (chiave === "POST /api/v1/me/sessions/revoke-others") {
      registra();
      const n = sessioni.filter((s) => !s.current).length;
      for (let i = sessioni.length - 1; i >= 0; i--) if (!sessioni[i]!.current) sessioni.splice(i, 1);
      return json(200, { revoked: n });
    }
    if (r.method === "DELETE" && percorso.startsWith("/api/v1/me/sessions/")) {
      registra();
      const i = sessioni.findIndex((s) => s.id === percorso.split("/").pop());
      if (i < 0) return problema(404, "sessione_non_trovata");
      sessioni.splice(i, 1);
      return new Response(null, { status: 204 });
    }
    return base.fetchFinto(r);
  });
  const client = creaClient("http://api.prova", fetchFinto);
  return { ...base, fetchFinto, client };
}

const scrivi = (etichetta: string | RegExp, valore: string) => fireEvent.change(screen.getByLabelText(etichetta), { target: { value: valore } });
const clic = (nome: string | RegExp) => fireEvent.click(screen.getByRole("button", { name: nome }));
async function accedi(password: string) {
  await screen.findByRole("button", { name: "Accedi" });
  scrivi("Codice azienda", "AZ1");
  scrivi("Nome utente", "utente.prova");
  scrivi("Password", password);
  clic("Accedi");
}
function nessunSegretoInStorage(...segreti: string[]) {
  const tutto = JSON.stringify({ ...localStorage }) + JSON.stringify({ ...sessionStorage });
  for (const s of segreti) expect(tutto).not.toContain(s);
}

// --- Primo accesso ---

test("primo accesso: password temporanea, cambio password, poi codice TOTP e profilo", async () => {
  const s = avvia({ sedi: [sedeA], totp: true });
  render(<App client={s.client} />);
  await accedi(TEMP);
  await screen.findByRole("heading", { name: "Scegli una nuova password" });
  expect(screen.queryByText(/non ancora disponibile/)).toBeNull();
  // Server autoritativo: password troppo corta -> errore del server mostrato, si resta sul passo.
  scrivi("Nuova password", "corta");
  scrivi("Ripeti la nuova password", "corta");
  clic("Salva nuova password");
  expect((await screen.findByRole("alert")).textContent).toBe("Errore: La password deve avere almeno 12 caratteri.");
  // Le due password diverse non partono nemmeno.
  scrivi("Nuova password", NUOVA);
  scrivi("Ripeti la nuova password", NUOVA + "x");
  clic("Salva nuova password");
  expect((await screen.findByRole("alert")).textContent).toContain("non coincidono");
  expect(s.conteggio("POST", "/api/v1/auth/password/initial-change")).toBe(1);
  scrivi("Ripeti la nuova password", NUOVA);
  clic("Salva nuova password");
  // Il flusso normale prosegue: TOTP, poi la sede.
  const codice = await screen.findByLabelText("Codice di verifica");
  fireEvent.change(codice, { target: { value: CODICE_TOTP } });
  clic("Verifica codice");
  await waitFor(() => expect(within(screen.getByRole("banner")).getByText("Sede Alfa (SA)")).toBeTruthy());
  expect(s.chiamate.filter((c) => c.percorso === "/api/v1/auth/password/initial-change").at(-1)?.corpo).toEqual({ challenge: "cambio-1", new_password: NUOVA });
  nessunSegretoInStorage(NUOVA, TEMP);
});

test("primo accesso senza TOTP: dopo il cambio password si entra", async () => {
  const s = avvia({ sedi: [sedeA] });
  render(<App client={s.client} />);
  await accedi(TEMP);
  await screen.findByRole("heading", { name: "Scegli una nuova password" });
  scrivi("Nuova password", NUOVA);
  scrivi("Ripeti la nuova password", NUOVA);
  clic("Salva nuova password");
  await waitFor(() => expect(within(screen.getByRole("banner")).getByText("Azienda Prova")).toBeTruthy());
});

test("primo accesso: sfida scaduta (401) riporta all'accesso con avviso", async () => {
  const s = avvia({ sedi: [sedeA] });
  const orig = s.fetchFinto.getMockImplementation()!;
  s.fetchFinto.mockImplementation(async (i, n) => {
    const r = i instanceof Request ? i : new Request(i, n);
    if (new URL(r.url).pathname.endsWith("/initial-change")) return problema(401, "sfida_non_valida");
    return orig(r);
  });
  render(<App client={s.client} />);
  await accedi(TEMP);
  await screen.findByLabelText("Nuova password");
  scrivi("Nuova password", NUOVA);
  scrivi("Ripeti la nuova password", NUOVA);
  clic("Salva nuova password");
  expect((await screen.findByRole("alert")).textContent).toContain("scaduta");
  expect(screen.getByRole("button", { name: "Accedi" })).toBeTruthy();
});

// --- Recupero ---

async function recuperoCon(azienda: string, email: string, stato?: number, codice = "x") {
  const s = avvia({ sedi: [sedeA] });
  if (stato) {
    const orig = s.fetchFinto.getMockImplementation()!;
    s.fetchFinto.mockImplementation(async (i, n) => {
      const r = i instanceof Request ? i : new Request(i, n);
      if (new URL(r.url).pathname === "/api/v1/auth/recovery/start") return problema(stato, codice);
      return orig(r);
    });
  }
  render(<App client={s.client} />);
  await screen.findByRole("button", { name: "Accedi" });
  clic("Password dimenticata?");
  scrivi("Codice azienda", azienda);
  scrivi("Email dell'account", email);
  clic("Invia link di recupero");
  return s;
}

test("recupero: la risposta è identica per account esistente e inesistente; nessun segreto in storage", async () => {
  const s1 = await recuperoCon("AZ1", "esiste@esempio.test");
  const testo1 = (await screen.findByRole("status")).textContent;
  cleanup();
  const s2 = await recuperoCon("AZ-SCONOSCIUTA", "nessuno@esempio.test");
  const testo2 = (await screen.findByRole("status")).textContent;
  expect(testo2).toBe(testo1);
  expect(testo2).toContain("Se i dati corrispondono a un account con email verificata");
  expect(s2.chiamate.find((c) => c.percorso === "/api/v1/auth/recovery/start")?.corpo).toEqual({ company_code: "AZ-SCONOSCIUTA", email: "nessuno@esempio.test" });
  expect(s1.conteggio("POST", "/api/v1/auth/recovery/start")).toBe(1);
  nessunSegretoInStorage("esiste@esempio.test", "nessuno@esempio.test");
  clic("Torna all'accesso");
  expect(screen.getByRole("button", { name: "Accedi" })).toBeTruthy();
});

test("recupero: 403 e 422 non dicono «richiesta ricevuta»; 429 resta l'unica differenza", async () => {
  for (const [stato, atteso] of [
    [403, "Errore: controlla i dati e riprova."],
    [422, "Errore: controlla i dati e riprova."],
    [429, "Attenzione: troppi tentativi. Attendi qualche minuto e riprova."],
  ] as const) {
    await recuperoCon("AZ1", "a@esempio.test", stato);
    const avviso = await screen.findByRole("alert");
    expect(avviso.textContent).toBe(atteso);
    expect(screen.queryByText(/richiesta ricevuta/)).toBeNull();
    expect(screen.getByRole("button", { name: "Invia link di recupero" })).toBeTruthy(); // si resta sul modulo
    cleanup();
  }
});

test("recupero: troppi tentativi (429) è l'unica differenza visibile", async () => {
  const s = avvia({ sedi: [sedeA], limiteRecupero: true });
  render(<App client={s.client} />);
  await screen.findByRole("button", { name: "Accedi" });
  clic("Password dimenticata?");
  scrivi("Codice azienda", "AZ1");
  scrivi("Email dell'account", "a@esempio.test");
  clic("Invia link di recupero");
  expect((await screen.findByRole("alert")).textContent).toBe("Attenzione: troppi tentativi. Attendi qualche minuto e riprova.");
});

test("link di recupero: token letto dal frammento e tolto dalla barra, mai in storage", async () => {
  const sostituisci = vi.fn();
  const link = leggiLinkDaUrl({ pathname: "/recupero", hash: "#t=tok-ok", search: "" }, { replaceState: sostituisci });
  expect(link).toEqual({ tipo: "recupero", token: "tok-ok" });
  expect(sostituisci).toHaveBeenCalledWith(null, "", "/");
  // Link rotto: niente token, ma la barra si ripulisce comunque.
  const rotto = vi.fn();
  expect(leggiLinkDaUrl({ pathname: "/recupero", hash: "", search: "" }, { replaceState: rotto })).toBeNull();
  expect(rotto).toHaveBeenCalled();
  // Altri percorsi: nessun effetto.
  const altro = vi.fn();
  expect(leggiLinkDaUrl({ pathname: "/", hash: "#t=x", search: "" }, { replaceState: altro })).toBeNull();
  expect(altro).not.toHaveBeenCalled();
  // Su una vera barra dell'indirizzo (jsdom).
  window.history.replaceState(null, "", "/recupero#t=tok-ok");
  expect(leggiLinkDaUrl(window.location, window.history)?.token).toBe("tok-ok");
  expect(window.location.pathname + window.location.hash).toBe("/");

  const s = avvia({ sedi: [sedeA] });
  render(<Radice link={link} client={s.client} />);
  await screen.findByRole("heading", { name: "Scegli una nuova password" });
  scrivi("Nuova password", "corta-corta");
  scrivi("Ripeti la nuova password", "corta-corta");
  clic("Salva nuova password");
  expect((await screen.findByRole("alert")).textContent).toContain("troppo comune");
  scrivi("Nuova password", NUOVA);
  scrivi("Ripeti la nuova password", NUOVA);
  clic("Salva nuova password");
  await screen.findByRole("heading", { name: "Password cambiata" });
  expect(s.chiamate.filter((c) => c.percorso === "/api/v1/auth/recovery/complete").map((c) => c.corpo)).toEqual([
    { token: "tok-ok", new_password: "corta-corta" },
    { token: "tok-ok", new_password: NUOVA },
  ]);
  nessunSegretoInStorage("tok-ok", NUOVA);
  clic("Vai all'accesso");
  expect(await screen.findByRole("button", { name: "Accedi" })).toBeTruthy();
});

test("link di recupero con token errato o scaduto: messaggio uniforme e codice TOTP inviato solo se scritto", async () => {
  const s = avvia({ sedi: [sedeA] });
  render(<Radice link={{ tipo: "recupero", token: "tok-vecchio" }} client={s.client} />);
  scrivi("Nuova password", NUOVA);
  scrivi("Ripeti la nuova password", NUOVA);
  scrivi(/Codice di verifica/, "123456");
  clic("Salva nuova password");
  expect((await screen.findByRole("alert")).textContent).toContain("link non valido o scaduto");
  expect(s.chiamate.at(-1)?.corpo).toEqual({ token: "tok-vecchio", new_password: NUOVA, totp_code: "123456" });
});

test("link di verifica email: la conferma parte solo dal pulsante", async () => {
  const s = avvia({ sedi: [sedeA] });
  render(<Radice link={{ tipo: "verifica-email", token: "tok-mail" }} client={s.client} />);
  await screen.findByRole("heading", { name: "Conferma dell'indirizzo email" });
  expect(s.conteggio("POST", "/api/v1/me/email/verification/complete")).toBe(0);
  clic("Conferma indirizzo email");
  expect((await screen.findByRole("status")).textContent).toContain("verificato");
  expect(s.chiamate.at(-1)?.corpo).toEqual({ token: "tok-mail" });
});

// --- Il mio account ---

async function apriAccount(opz: OpzioniAccount = { sedi: [sedeA] }) {
  const s = avvia(opz);
  render(<App client={s.client} />);
  await accedi(PWD);
  await waitFor(() => expect(within(screen.getByRole("banner")).getByText("Azienda Prova")).toBeTruthy());
  clic("Il mio account");
  await screen.findByRole("heading", { name: "Il mio account" });
  return s;
}
const sezione = (nome: string) => within(screen.getByRole("heading", { name: nome }).closest("form, section") as HTMLElement);

test("account: cambio password con errori del server, poi riuscito", async () => {
  const s = await apriAccount();
  const f = sezione("Cambio password");
  fireEvent.change(f.getByLabelText("Password attuale"), { target: { value: "sbagliata" } });
  fireEvent.change(f.getByLabelText("Nuova password"), { target: { value: NUOVA } });
  fireEvent.change(f.getByLabelText("Ripeti la nuova password"), { target: { value: NUOVA } });
  fireEvent.click(f.getByRole("button", { name: "Cambia password" }));
  expect((await f.findByRole("alert")).textContent).toBe("Errore: la password attuale non è corretta.");
  fireEvent.change(f.getByLabelText("Password attuale"), { target: { value: PWD } });
  fireEvent.change(f.getByLabelText("Nuova password"), { target: { value: "corta" } });
  fireEvent.change(f.getByLabelText("Ripeti la nuova password"), { target: { value: "corta" } });
  fireEvent.click(f.getByRole("button", { name: "Cambia password" }));
  expect((await f.findByRole("alert")).textContent).toContain("almeno 12 caratteri");
  fireEvent.change(f.getByLabelText("Nuova password"), { target: { value: NUOVA } });
  fireEvent.change(f.getByLabelText("Ripeti la nuova password"), { target: { value: NUOVA } });
  fireEvent.click(f.getByRole("button", { name: "Cambia password" }));
  expect((await f.findByRole("status")).textContent).toContain("password cambiata");
  expect((f.getByLabelText("Password attuale") as HTMLInputElement).value).toBe("");
  expect(s.chiamate.filter((c) => c.percorso === "/api/v1/me/password/change").at(-1)?.corpo).toEqual({ current_password: PWD, new_password: NUOVA });
  nessunSegretoInStorage(NUOVA, PWD);
});

test("account: attivazione del TOTP, segreto visibile solo durante la procedura", async () => {
  const s = await apriAccount();
  const t = sezione("Verifica in due passaggi");
  await t.findByText("non attiva");
  expect(t.queryByRole("heading", { name: "Disattiva" })).toBeNull(); // azione coerente: solo l'attivazione
  expect(screen.queryByText(SEGRETO)).toBeNull();
  fireEvent.click(t.getByRole("button", { name: "Prepara l'attivazione" }));
  expect((await screen.findByText(SEGRETO)).tagName).toBe("CODE");
  expect(screen.getByText(/otpauth:\/\/totp/)).toBeTruthy();
  nessunSegretoInStorage(SEGRETO);
  const f = within(screen.getByRole("heading", { name: "Attivazione in corso" }).closest("form") as HTMLElement);
  fireEvent.change(f.getByLabelText("Password attuale"), { target: { value: PWD } });
  fireEvent.change(f.getByLabelText("Codice dell'app"), { target: { value: "000000" } });
  fireEvent.click(f.getByRole("button", { name: "Attiva verifica in due passaggi" }));
  expect((await f.findByRole("alert")).textContent).toContain("codice non valido");
  expect(screen.getByText(SEGRETO)).toBeTruthy(); // si puo riprovare
  fireEvent.change(f.getByLabelText("Codice dell'app"), { target: { value: CODICE_TOTP } });
  fireEvent.click(f.getByRole("button", { name: "Attiva verifica in due passaggi" }));
  await waitFor(() => expect(screen.queryByText(SEGRETO)).toBeNull());
  expect(screen.getByText(/verifica in due passaggi attivata/)).toBeTruthy();
  await screen.findByRole("heading", { name: "Disattiva" }); // ora lo stato letto dal server e «attiva»
  expect(s.chiamate.find((c) => c.percorso === "/api/v1/me/totp/activate" && c.corpo && (c.corpo as { code: string }).code === CODICE_TOTP)).toBeTruthy();
});

test("account: con il TOTP attivo c'è solo la disattivazione, con password e codice e conferma", async () => {
  const s = await apriAccount({ sedi: [sedeA], totpAttivo: true });
  const t = sezione("Verifica in due passaggi");
  await t.findByText("attiva");
  // Azione coerente: nessuna attivazione offerta, solo la disattivazione.
  expect(screen.queryByRole("button", { name: "Prepara l'attivazione" })).toBeNull();
  expect(screen.queryByRole("heading", { name: "Attiva" })).toBeNull();
  const d = within(screen.getByRole("heading", { name: "Disattiva" }).closest("form") as HTMLElement);
  fireEvent.change(d.getByLabelText("Password attuale"), { target: { value: PWD } });
  fireEvent.change(d.getByLabelText("Codice dell'app"), { target: { value: "111111" } });
  fireEvent.click(d.getByRole("button", { name: "Disattiva verifica in due passaggi" }));
  fireEvent.click(d.getByRole("button", { name: "Conferma: disattiva verifica in due passaggi" }));
  expect((await d.findByRole("alert")).textContent).toContain("codice non valido");
  expect(s.conteggio("POST", "/api/v1/me/totp/disable")).toBe(1);
  fireEvent.change(d.getByLabelText("Codice dell'app"), { target: { value: CODICE_TOTP } });
  fireEvent.click(d.getByRole("button", { name: "Disattiva verifica in due passaggi" }));
  // Prima la conferma con l'effetto, poi la chiamata.
  expect(s.conteggio("POST", "/api/v1/me/totp/disable")).toBe(1);
  expect(d.getByText(/meno protetto/).textContent).toContain("Le altre sessioni aperte verranno chiuse");
  fireEvent.click(d.getByRole("button", { name: "Annulla" }));
  expect(s.conteggio("POST", "/api/v1/me/totp/disable")).toBe(1);
  fireEvent.click(d.getByRole("button", { name: "Disattiva verifica in due passaggi" }));
  fireEvent.click(d.getByRole("button", { name: "Conferma: disattiva verifica in due passaggi" }));
  expect((await t.findByText(/verifica in due passaggi disattivata/)).textContent).toContain("Fatto");
  expect(s.conteggio("POST", "/api/v1/me/totp/disable")).toBe(2);
  // Il server dice ora «non attiva»: compare l'attivazione e sparisce la disattivazione.
  await t.findByText("non attiva");
  expect(screen.getByRole("button", { name: "Prepara l'attivazione" })).toBeTruthy();
  expect(screen.queryByRole("heading", { name: "Disattiva" })).toBeNull();
});

test("account: stato dell'email per il recupero letto dal server", async () => {
  await apriAccount({ sedi: [sedeA], emailVerificata: true });
  expect((await screen.findByText("indirizzo verificato")).tagName).toBe("STRONG");
  cleanup();
  await apriAccount({ sedi: [sedeA] });
  expect((await screen.findByText("nessun indirizzo verificato")).tagName).toBe("STRONG");
});

test("account: annullare l'attivazione cancella il segreto dalla schermata", async () => {
  await apriAccount();
  fireEvent.click(await within(screen.getByRole("heading", { name: "Verifica in due passaggi" }).closest("section") as HTMLElement).findByRole("button", { name: "Prepara l'attivazione" }));
  await screen.findByText(SEGRETO);
  clic("Annulla attivazione");
  expect(screen.queryByText(SEGRETO)).toBeNull();
});

test("account: email di recupero, risposta uniforme", async () => {
  const s = await apriAccount();
  const f = sezione("Email per il recupero della password");
  fireEvent.change(f.getByLabelText("Indirizzo email"), { target: { value: "x@esempio.test" } });
  fireEvent.change(f.getByLabelText("Password attuale"), { target: { value: PWD } });
  fireEvent.click(f.getByRole("button", { name: "Invia link di verifica" }));
  expect((await f.findByRole("status")).textContent).toContain("Se l'indirizzo può essere verificato");
  expect(s.chiamate.at(-1)?.corpo).toEqual({ email: "x@esempio.test", current_password: PWD });
});

test("account: sessioni proprie, chiusura di una e conferma per le altre", async () => {
  const sessioni = [
    { id: "s-corrente", current: true, device_label: "Questo browser", client_kind: "web" },
    { id: "s-tel", current: false, device_label: "Telefono ufficio", client_kind: "android" },
    { id: "s-altro", current: false, device_label: null, client_kind: "web" },
  ];
  const s = await apriAccount({ sedi: [sedeA], sessioni });
  const sez = sezione("Sessioni aperte");
  await sez.findByText("Telefono ufficio");
  expect(sez.getByText("(questa sessione)")).toBeTruthy();
  expect(sez.getAllByRole("button", { name: /Chiudi sessione/ })).toHaveLength(2); // mai sulla corrente
  fireEvent.click(sez.getByRole("button", { name: "Chiudi sessione Telefono ufficio" }));
  expect((await sez.findByRole("status")).textContent).toBe("Fatto: sessione chiusa.");
  await waitFor(() => expect(sez.queryByText("Telefono ufficio")).toBeNull());
  expect(s.conteggio("DELETE", "/api/v1/me/sessions/s-tel")).toBe(1);
  // «Esci dagli altri»: prima la conferma, poi la chiamata.
  fireEvent.click(sez.getByRole("button", { name: "Esci dagli altri dispositivi" }));
  expect(s.conteggio("POST", "/api/v1/me/sessions/revoke-others")).toBe(0);
  expect(sez.getByText(/Verranno chiuse 1 altra sessione/)).toBeTruthy();
  fireEvent.click(sez.getByRole("button", { name: /Conferma: esci dagli altri dispositivi/ }));
  expect((await sez.findByRole("status")).textContent).toBe("Fatto: chiusa 1 sessione.");
  await waitFor(() => expect(sez.getByText("Non ci sono altre sessioni aperte.")).toBeTruthy());
  expect((sez.getByRole("button", { name: "Esci dagli altri dispositivi" }) as HTMLButtonElement).disabled).toBe(true);
});

test("account: 401 su una rotta riporta all'accesso e svuota tutto", async () => {
  const s = await apriAccount();
  const f = sezione("Cambio password");
  s.stato.autenticato = false; // la sessione e scaduta sul server
  fireEvent.change(f.getByLabelText("Password attuale"), { target: { value: PWD } });
  fireEvent.change(f.getByLabelText("Nuova password"), { target: { value: NUOVA } });
  fireEvent.change(f.getByLabelText("Ripeti la nuova password"), { target: { value: NUOVA } });
  fireEvent.click(f.getByRole("button", { name: "Cambia password" }));
  expect((await screen.findByRole("alert")).textContent).toBe("Sessione scaduta. Accedi di nuovo.");
  expect(screen.getByRole("button", { name: "Accedi" })).toBeTruthy();
  expect(screen.queryByRole("heading", { name: "Il mio account" })).toBeNull();
});

test("account: troppi tentativi (429) e servizio non disponibile hanno messaggi chiari", async () => {
  const s = await apriAccount();
  const orig = s.fetchFinto.getMockImplementation()!;
  let stato = 429;
  s.fetchFinto.mockImplementation(async (i, n) => {
    const r = i instanceof Request ? i : new Request(i, n);
    if (new URL(r.url).pathname === "/api/v1/me/password/change") return problema(stato, "x");
    return orig(r);
  });
  const f = sezione("Cambio password");
  const invia = () => {
    fireEvent.change(f.getByLabelText("Password attuale"), { target: { value: PWD } });
    fireEvent.change(f.getByLabelText("Nuova password"), { target: { value: NUOVA } });
    fireEvent.change(f.getByLabelText("Ripeti la nuova password"), { target: { value: NUOVA } });
    fireEvent.click(f.getByRole("button", { name: "Cambia password" }));
  };
  invia();
  expect((await f.findByRole("alert")).textContent).toBe("Attenzione: troppi tentativi. Attendi qualche minuto e riprova.");
  stato = 503;
  invia();
  await waitFor(() => expect(f.getByRole("alert").textContent).toContain("servizio non è disponibile"));
});

test("account: «Torna al lavoro» riporta alla sede e l'uscita chiude l'area account", async () => {
  await apriAccount();
  clic("Torna al lavoro");
  expect(screen.getByRole("navigation", { name: "Pagine della sede" })).toBeTruthy();
  clic("Il mio account");
  clic("Esci");
  expect(await screen.findByRole("button", { name: "Accedi" })).toBeTruthy();
  expect(screen.queryByRole("heading", { name: "Il mio account" })).toBeNull();
});

test("nessuna password, token o segreto finisce in console", async () => {
  const spie = (["log", "info", "warn", "error", "debug"] as const).map((m) => vi.spyOn(console, m).mockImplementation(() => {}));
  const s = avvia({ sedi: [sedeA] });
  render(<App client={s.client} />);
  await accedi(TEMP);
  await screen.findByLabelText("Nuova password");
  scrivi("Nuova password", NUOVA);
  scrivi("Ripeti la nuova password", NUOVA);
  clic("Salva nuova password");
  await waitFor(() => expect(within(screen.getByRole("banner")).getByText("Azienda Prova")).toBeTruthy());
  const scritto = JSON.stringify(spie.flatMap((x) => x.mock.calls));
  for (const v of [TEMP, NUOVA, PWD]) expect(scritto).not.toContain(v);
});

test("link di recupero: 422 totp_richiesto chiede il codice della app e non dice «link non valido»", async () => {
  const s = avvia({ sedi: [sedeA] });
  const orig = s.fetchFinto.getMockImplementation()!;
  s.fetchFinto.mockImplementation(async (i, n) => {
    const r = i instanceof Request ? i : new Request(i, n);
    if (new URL(r.url).pathname === "/api/v1/auth/recovery/complete") {
      return json(422, { type: "x", title: "x", status: 422, code: "totp_richiesto", correlation_id: "c", field_errors: [{ field: "totp_code", code: "totp_richiesto" }] });
    }
    return orig(r);
  });
  render(<Radice link={{ tipo: "recupero", token: "tok-ok" }} client={s.client} />);
  scrivi("Nuova password", NUOVA);
  scrivi("Ripeti la nuova password", NUOVA);
  clic("Salva nuova password");
  const avviso = (await screen.findByRole("alert")).textContent ?? "";
  expect(avviso).toContain("Inserisci il codice di verifica della tua app");
  expect(avviso).not.toContain("link");
  expect(screen.getByRole("button", { name: "Salva nuova password" })).toBeTruthy(); // si puo riprovare con lo stesso token
});

test("nessun token di recupero, segreto TOTP o token email finisce in console o in storage", async () => {
  const spie = (["log", "info", "warn", "error", "debug"] as const).map((m) => vi.spyOn(console, m).mockImplementation(() => {}));
  // Recupero con token, anche con errore del server.
  const r = avvia({ sedi: [sedeA] });
  render(<Radice link={{ tipo: "recupero", token: "tok-ok" }} client={r.client} />);
  scrivi("Nuova password", "corta-corta");
  scrivi("Ripeti la nuova password", "corta-corta");
  clic("Salva nuova password");
  await screen.findByRole("alert");
  scrivi("Nuova password", NUOVA);
  scrivi("Ripeti la nuova password", NUOVA);
  clic("Salva nuova password");
  await screen.findByRole("heading", { name: "Password cambiata" });
  cleanup();
  // Verifica email.
  const m = avvia({ sedi: [sedeA] });
  render(<Radice link={{ tipo: "verifica-email", token: "tok-mail" }} client={m.client} />);
  clic("Conferma indirizzo email");
  await screen.findByRole("status");
  cleanup();
  // TOTP: segreto e URI di configurazione.
  const a = await apriAccount();
  fireEvent.click(await within(screen.getByRole("heading", { name: "Verifica in due passaggi" }).closest("section") as HTMLElement).findByRole("button", { name: "Prepara l'attivazione" }));
  await screen.findByText(SEGRETO);
  const scritto = JSON.stringify(spie.flatMap((x) => x.mock.calls));
  for (const v of ["tok-ok", "tok-mail", SEGRETO, "otpauth://", NUOVA, PWD]) expect(scritto).not.toContain(v);
  nessunSegretoInStorage("tok-ok", "tok-mail", SEGRETO, "otpauth://", NUOVA, PWD);
  expect(a.chiamate.length).toBeGreaterThan(0);
});

test("accesso: a ogni cambio di passo il focus va sul titolo", async () => {
  const s = avvia({ sedi: [sedeA], totp: true });
  render(<App client={s.client} />);
  await screen.findByRole("button", { name: "Accedi" });
  expect(document.activeElement).not.toBe(screen.getByRole("heading", { level: 1 })); // non al primo caricamento
  clic("Password dimenticata?");
  let h1 = screen.getByRole("heading", { level: 1, name: "Recupero della password" });
  expect(h1.getAttribute("tabindex")).toBe("-1");
  expect(document.activeElement).toBe(h1);
  scrivi("Codice azienda", "AZ1");
  scrivi("Email dell'account", "a@esempio.test");
  clic("Invia link di recupero");
  h1 = await screen.findByRole("heading", { level: 1, name: "Controlla la tua email" });
  await waitFor(() => expect(document.activeElement).toBe(h1));
  clic("Torna all'accesso");
  await accedi(TEMP);
  h1 = await screen.findByRole("heading", { level: 1, name: "Scegli una nuova password" });
  await waitFor(() => expect(document.activeElement).toBe(h1));
  scrivi("Nuova password", NUOVA);
  scrivi("Ripeti la nuova password", NUOVA);
  clic("Salva nuova password");
  h1 = await screen.findByRole("heading", { level: 1, name: "Verifica in due passaggi" });
  await waitFor(() => expect(document.activeElement).toBe(h1));
});
