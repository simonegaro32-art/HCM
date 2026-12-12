// «Logo e nome» (W-CFG-005, UI-CFG-02): intestazione con logo e nome, pagina di modifica, errori del server, sola lettura.
// Fetch finto, nessuna rete: ogni esito viene dalla risposta finta.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { components } from "@hcm/api-types";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import App from "../../src/App";
import { creaClient } from "../../src/api/client";
import { controllaFile } from "../../src/marchio/testi";
import MarchioPagina from "../../src/pagine/Marchio";
import { creaServitore, problema, sedeA } from "./servitore";
import { creaServitoreMarchio, fingiOggettiUrl, PNG_A, PNG_B, REGISTRO, type OpzioniMarchio } from "./servitoreMarchio";

let url: ReturnType<typeof fingiOggettiUrl>;
beforeEach(() => { url = fingiOggettiUrl(); });
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

type Profilo = components["schemas"]["ProfiloPubblico"];
const profilo = (role: string): Profilo => ({
  account_id: "22222222-2222-4222-8222-222222222222", role, display_name: "Utente Prova", site_ids: [sedeA.id], session_id: null,
  tenant_id: "11111111-1111-4111-8111-111111111111", tenant_name: REGISTRO, sites: [sedeA], context_site_id: sedeA.id, totp_active: false, recovery_email_verified: false,
});

/** Hub completo con sessione gia aperta e il marchio finto composto col server finto dell'hub. */
function montaApp(opz: OpzioniMarchio = {}, ruolo: "D" | "A" | "O" = "D") {
  const m = creaServitoreMarchio(opz);
  const s = creaServitore({ sedi: [sedeA], autenticato: true, contesto: sedeA.id, ruolo });
  const fetchFinto = async (i: RequestInfo | URL, init?: RequestInit) => {
    const r = i instanceof Request ? i : new Request(i, init);
    return (await m.gestisci(r)) ?? s.fetchFinto(r);
  };
  const montato = render(<App client={creaClient("http://api.prova", fetchFinto as typeof fetch)} />);
  return { ...m, ...montato };
}
function montaPagina(role: string, opz: OpzioniMarchio = {}) {
  const m = creaServitoreMarchio(opz);
  const aggiornato = vi.fn();
  const sessioneScaduta = vi.fn();
  render(<MarchioPagina client={creaClient("http://api.prova", m.fetchFinto)} profilo={profilo(role)} logoUrl={null} suAggiornato={aggiornato} sessioneScaduta={sessioneScaduta} />);
  return { ...m, aggiornato, sessioneScaduta };
}
const intestazione = () => within(screen.getByRole("banner"));
const apriPagina = async () => {
  await screen.findByRole("banner");
  fireEvent.click(await intestazione().findByRole("button", { name: "Logo e nome" }));
  await screen.findByRole("heading", { name: "Logo e nome" });
};
const banner = () => screen.findByRole("banner");
const png = (nome = "logo.png", tipo = "image/png", byte: Uint8Array = PNG_A) => new File([byte as BlobPart], nome, { type: tipo });
const scegli = async (f: File) => {
  const campo = await screen.findByLabelText("Nuovo logo (PNG)");
  fireEvent.change(campo, { target: { files: [f] } });
};

// --- Intestazione ---

test("intestazione: logo e nome mostrati accanto al marchio comune; testo alternativo = nome; object URL revocato allo smontaggio", async () => {
  const s = montaApp({ nome: "Casa Serena", logo: PNG_A });
  await banner();
  const img = await intestazione().findByRole("img", { name: "Logo di Casa Serena" });
  expect(img.getAttribute("src")).toBe(url.creati[0]);
  expect(intestazione().getByText("HCM Hub")).toBeTruthy();
  expect(intestazione().getByText("Casa Serena")).toBeTruthy();
  expect(s.chiamate.filter((c) => c.metodo === "GET" && c.percorso.endsWith("/logo")).length).toBe(1);
  cleanup();
  expect(url.revocati).toEqual(url.creati);
  expect(url.vivi.size).toBe(0);
});

test("intestazione: senza logo solo il nome (anche quello di registro) e nessuna richiesta del logo", async () => {
  const s = montaApp();
  await banner();
  await waitFor(() => expect(s.chiamate.some((c) => c.percorso.endsWith("/branding"))).toBe(true));
  expect(await intestazione().findByText(REGISTRO)).toBeTruthy();
  expect(intestazione().queryByRole("img")).toBeNull();
  expect(s.chiamate.some((c) => c.percorso.endsWith("/logo"))).toBe(false);
});

test("intestazione: errore nel caricare il logo = solo il nome, senza messaggi", async () => {
  montaApp({ nome: "Casa Serena", logo: PNG_A, forza: { [`GET /api/v1/tenants/11111111-1111-4111-8111-111111111111/branding/logo`]: () => problema(500, "errore") } });
  await banner();
  expect(await intestazione().findByText("Casa Serena")).toBeTruthy();
  await waitFor(() => expect(url.creati.length).toBe(0));
  expect(intestazione().queryByRole("img")).toBeNull();
  expect(screen.queryByRole("alert")).toBeNull();
});

test("intestazione: se il marchio non si legge resta il nome di registro del profilo", async () => {
  montaApp({ forza: { [`GET /api/v1/tenants/11111111-1111-4111-8111-111111111111/branding`]: () => problema(503, "db") } });
  await banner();
  expect(await intestazione().findByText(REGISTRO)).toBeTruthy();
  expect(screen.queryByRole("alert")).toBeNull();
});

test("voce «Logo e nome»: a Direzione e Amministrativo, non all'Operatore (che vede comunque il marchio)", async () => {
  montaApp({ nome: "Casa Serena" }, "O");
  await banner();
  expect(await intestazione().findByText("Casa Serena")).toBeTruthy();
  expect(intestazione().queryByRole("button", { name: "Logo e nome" })).toBeNull();
  cleanup();
  montaApp({}, "A");
  await banner();
  expect(await intestazione().findByRole("button", { name: "Logo e nome" })).toBeTruthy();
});

// --- Pagina ---

test("controllo locale del file: solo PNG fino a 256 KB (aiuto, il server decide)", () => {
  expect(controllaFile({ type: "image/png", size: 1000 }, 262144)).toBeUndefined();
  expect(controllaFile({ type: "image/jpeg", size: 1000 }, 262144)).toMatch(/PNG/);
  expect(controllaFile({ type: "image/png", size: 262145 }, 262144)).toMatch(/256 KB/);
});

test("pagina: nome mostrato cambiato, intestazione aggiornata subito, poi vuoto = nome di registro; If-Match con la versione letta", async () => {
  const s = montaApp();
  await apriPagina();
  const campo = (await screen.findByLabelText("Nome mostrato", { selector: "input" })) as HTMLInputElement;
  expect(campo.value).toBe("");
  expect(screen.getByText(/nome di registro: Azienda Prova/)).toBeTruthy();
  fireEvent.change(campo, { target: { value: "  Casa Serena  " } });
  fireEvent.click(screen.getByRole("button", { name: "Salva il nome" }));
  expect(await screen.findByText("Nome mostrato cambiato: Casa Serena.")).toBeTruthy();
  expect(intestazione().getByText("Casa Serena")).toBeTruthy();
  const p1 = s.chiamate.find((c) => c.metodo === "PATCH");
  expect(p1?.ifMatch).toBe('"0"');
  expect(p1?.corpo).toEqual({ display_name: "Casa Serena" });
  fireEvent.change(campo, { target: { value: "" } });
  fireEvent.click(screen.getByRole("button", { name: "Salva il nome" }));
  expect(await screen.findByText("Si usa di nuovo il nome di registro.")).toBeTruthy();
  const patch = s.chiamate.filter((c) => c.metodo === "PATCH");
  expect(patch[1]?.ifMatch).toBe('"1"');
  expect(patch[1]?.corpo).toEqual({ display_name: null });
  expect(intestazione().getByText(REGISTRO)).toBeTruthy();
});

test("pagina: carica un PNG, anteprima e intestazione cambiano solo dopo la risposta; poi lo sostituisce", async () => {
  const s = montaApp({ nome: "Casa Serena" });
  await apriPagina();
  expect(await screen.findByText(/Nessun logo: nell'intestazione compare solo il nome/)).toBeTruthy();
  await scegli(png());
  const carica = screen.getByRole("button", { name: "Carica il logo" }) as HTMLButtonElement;
  expect(carica.disabled).toBe(false);
  expect(s.chiamate.some((c) => c.metodo === "PUT")).toBe(false);
  fireEvent.click(carica);
  expect(await screen.findByText("Logo caricato.")).toBeTruthy();
  const put = s.chiamate.find((c) => c.metodo === "PUT");
  expect(put).toMatchObject({ ifMatch: '"1"', tipo: "image/png", byte: PNG_A.length });
  await waitFor(() => expect(screen.getAllByRole("img", { name: "Logo di Casa Serena" }).length).toBe(2)); // intestazione e anteprima
  await scegli(png("altro.png", "image/png", PNG_B));
  fireEvent.click(screen.getByRole("button", { name: "Carica il logo" }));
  await waitFor(() => expect(s.chiamate.filter((c) => c.metodo === "PUT").length).toBe(2));
  expect(s.chiamate.filter((c) => c.metodo === "PUT")[1]?.byte).toBe(PNG_B.length);
  expect(s.chiamate.filter((c) => c.metodo === "PUT")[1]?.ifMatch).toBe('"2"');
  await waitFor(() => expect(url.revocati.length).toBeGreaterThan(0)); // il vecchio object URL e revocato
});

test("pagina: un file che non e PNG o e troppo grande si ferma prima dell'invio", async () => {
  const s = montaApp({ nome: "Casa Serena" });
  await apriPagina();
  await scegli(png("foto.jpg", "image/jpeg"));
  expect((await screen.findByRole("alert")).textContent).toMatch(/non è un PNG/);
  expect((screen.getByRole("button", { name: "Carica il logo" }) as HTMLButtonElement).disabled).toBe(true);
  await scegli(png("grande.png", "image/png", new Uint8Array(262145)));
  expect((await screen.findByRole("alert")).textContent).toMatch(/256 KB/);
  expect(s.chiamate.some((c) => c.metodo === "PUT")).toBe(false);
});

test.each([
  ["logo_non_png", /non è un PNG/],
  ["logo_danneggiato", /danneggiato/],
  ["logo_troppo_grande", /256 KB/],
  ["logo_dimensioni", /1024×1024 pixel/],
])("pagina: il server rifiuta con %s e il testo e in italiano semplice, senza codici", async (codice, atteso) => {
  montaApp({ nome: "Casa Serena", rifiutaLogo: codice });
  await apriPagina();
  await scegli(png());
  fireEvent.click(screen.getByRole("button", { name: "Carica il logo" }));
  const avviso = await screen.findByRole("alert");
  expect(avviso.textContent).toMatch(atteso);
  expect(avviso.textContent).not.toContain(codice);
  expect(screen.queryByText("Logo caricato.")).toBeNull();
});

test("pagina: la rimozione chiede conferma e usa If-Match; l'intestazione resta col solo nome", async () => {
  const s = montaApp({ nome: "Casa Serena", logo: PNG_A });
  await banner();
  await intestazione().findByRole("img", { name: "Logo di Casa Serena" });
  await apriPagina();
  fireEvent.click(await screen.findByRole("button", { name: "Togli il logo" }));
  expect(s.chiamate.some((c) => c.metodo === "DELETE")).toBe(false);
  const conferma = screen.getByRole("group", { name: "Conferma della rimozione del logo" });
  fireEvent.click(within(conferma).getByRole("button", { name: "Annulla" }));
  expect(screen.queryByRole("group", { name: "Conferma della rimozione del logo" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Togli il logo" }));
  fireEvent.click(screen.getByRole("button", { name: "Conferma: togli il logo" }));
  expect(await screen.findByText("Logo tolto.")).toBeTruthy();
  expect(s.chiamate.find((c) => c.metodo === "DELETE")?.ifMatch).toBe('"1"');
  await waitFor(() => expect(screen.queryAllByRole("img")).toHaveLength(0)); // intestazione e anteprima si aggiornano dopo la risposta
  expect(intestazione().getByText("Casa Serena")).toBeTruthy();
});

test("pagina: 412 ricarica i dati e avvisa; nessun «salvato»", async () => {
  const m = creaServitoreMarchio({ nome: "Casa Serena" });
  const aggiornato = vi.fn();
  render(<MarchioPagina client={creaClient("http://api.prova", m.fetchFinto)} profilo={profilo("direzione")} logoUrl={null} suAggiornato={aggiornato} sessioneScaduta={vi.fn()} />);
  const campo = (await screen.findByLabelText("Nome mostrato", { selector: "input" })) as HTMLInputElement;
  m.stato.version += 1; // qualcun altro ha scritto nel frattempo
  m.stato.nome = "Altro Nome";
  fireEvent.change(campo, { target: { value: "Il mio" } });
  fireEvent.click(screen.getByRole("button", { name: "Salva il nome" }));
  expect((await screen.findByRole("alert")).textContent).toMatch(/Qualcun altro ha cambiato/);
  await waitFor(() => expect((screen.getByLabelText("Nome mostrato", { selector: "input" }) as HTMLInputElement).value).toBe("Altro Nome"));
  expect(screen.queryByText(/Nome mostrato cambiato/)).toBeNull();
  expect(aggiornato).toHaveBeenLastCalledWith(expect.objectContaining({ display_name: "Altro Nome", version: 2 }));
});

test("pagina: 428 e trattato come 412 (ricarica e avvisa)", async () => {
  montaPagina("direzione", { nome: "Casa Serena", forza: { "PATCH /api/v1/tenants/11111111-1111-4111-8111-111111111111/branding": () => problema(428, "if_match_richiesto") } });
  const campo = await screen.findByLabelText("Nome mostrato", { selector: "input" });
  fireEvent.change(campo, { target: { value: "Nuovo" } });
  fireEvent.click(screen.getByRole("button", { name: "Salva il nome" }));
  expect((await screen.findByRole("alert")).textContent).toMatch(/Abbiamo ricaricato/);
});

test("pagina: il primo 403 passa in sola lettura (niente pulsanti di scrittura)", async () => {
  montaPagina("amministrativo", { nome: "Casa Serena", sola: true });
  expect(screen.queryByText(/Sola lettura/)).toBeNull(); // il client non deduce permessi che il server non ha negato
  const campo = await screen.findByLabelText("Nome mostrato", { selector: "input" });
  fireEvent.change(campo, { target: { value: "Nuovo" } });
  fireEvent.click(screen.getByRole("button", { name: "Salva il nome" }));
  expect(await screen.findByText(/Sola lettura/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: /Salva il nome|Carica il logo|Togli il logo/ })).toBeNull();
  expect((screen.getByLabelText("Nome mostrato", { selector: "input" }) as HTMLInputElement).disabled).toBe(true);
});

test("pagina: chi non e Direzione né Amministrativo vede solo i dati, senza pulsanti", async () => {
  montaPagina("operatore", { nome: "Casa Serena", logo: PNG_A });
  expect(await screen.findByText(/Sola lettura/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: /Salva il nome|Carica il logo|Togli il logo/ })).toBeNull();
});

test("pagina: errore di lettura con «Riprova»; 401 porta all'accesso", async () => {
  const m = montaPagina("direzione", { forza: { "GET /api/v1/tenants/11111111-1111-4111-8111-111111111111/branding": () => problema(401, "non_autenticato") } });
  await waitFor(() => expect(m.sessioneScaduta).toHaveBeenCalled());
  expect(await screen.findByRole("button", { name: "Riprova a caricare" })).toBeTruthy();
});
