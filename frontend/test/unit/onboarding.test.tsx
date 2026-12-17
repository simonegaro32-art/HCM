// Configurazione iniziale (W-CFG-010, UI-CFG-01): wizard aperto al primo accesso, passo salvato e ripreso, minimi
// dal server, conferma dei parametri, completamento e ritorno all'interfaccia ordinaria. Fetch finto, nessuna rete.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { components } from "@hcm/api-types";
import { afterEach, expect, test, vi } from "vitest";
import App from "../../src/App";
import { creaClient } from "../../src/api/client";
import OnboardingPagina from "../../src/pagine/Onboarding";
import { creaServitore, sedeA, TENANT } from "./servitore";
import { creaServitoreOnboarding, type OpzioniOnboarding } from "./servitoreOnboarding";

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

type Profilo = components["schemas"]["ProfiloPubblico"];
const profilo = (role: string): Profilo => ({
  account_id: "22222222-2222-4222-8222-222222222222", role, display_name: "Utente Prova", site_ids: [sedeA.id], session_id: null,
  tenant_id: TENANT, tenant_name: "Azienda Prova", sites: [sedeA], context_site_id: sedeA.id, totp_active: false, recovery_email_verified: false,
});

function montaPagina(role = "direzione", opz: OpzioniOnboarding = {}) {
  const o = creaServitoreOnboarding(opz);
  const vai = vi.fn();
  const suCompletato = vi.fn();
  const sessioneScaduta = vi.fn();
  render(<OnboardingPagina client={creaClient("http://api.prova", o.fetchFinto)} profilo={profilo(role)} vai={vai} suCompletato={suCompletato} sessioneScaduta={sessioneScaduta} />);
  return { ...o, vai, suCompletato, sessioneScaduta };
}

function montaApp(opz: OpzioniOnboarding = {}, ruolo: "D" | "A" | "O" = "D") {
  const o = creaServitoreOnboarding(opz);
  const s = creaServitore({ sedi: [sedeA], autenticato: true, contesto: sedeA.id, ruolo });
  const fetchFinto = async (i: RequestInfo | URL, init?: RequestInit) => {
    const r = i instanceof Request ? i : new Request(i, init);
    return (await o.gestisci(r)) ?? s.fetchFinto(r);
  };
  render(<App client={creaClient("http://api.prova", fetchFinto as typeof fetch)} />);
  return o;
}

const passi = () => within(screen.getByRole("navigation", { name: "Passi della configurazione iniziale" }));

test("passi nell'ordine, stato a parole, passi delle risorse selezionabili (DEC-86), passo salvato evidenziato", async () => {
  montaPagina("direzione", { passo: "qualifiche", veicolo: false });
  await screen.findByRole("heading", { name: "Qualifiche", level: 3 });
  const voci = passi().getAllByRole("listitem").map((li) => li.textContent);
  expect(voci).toEqual([
    "Nome e logo (facoltativo)", "Sedi (fatto)", "Qualifiche (da fare)", "Operatori (fatto)", "Veicoli (da fare)",
    "Prestazioni (da fare)", "Turni (facoltativo)", "Parametri (da fare)", "Verifica e completamento (facoltativo)",
  ]);
  expect(passi().getByRole("button", { name: /Qualifiche/ }).getAttribute("aria-current")).toBe("step");
  expect(screen.queryByText(/In arrivo/)).toBeNull(); // nessun passo e piu «in arrivo»
});

test("passo Veicoli: spiega il minimo, apre la pagina Veicoli; in Verifica dice cosa manca", async () => {
  const s = montaPagina("direzione", { passo: "veicoli", veicolo: false, operatore: false });
  await screen.findByRole("heading", { name: "Veicoli", level: 3 });
  expect(screen.getByText(/Serve almeno un veicolo attivo/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Apri Veicoli" }));
  expect(s.vai).toHaveBeenCalledWith("veicoli");
  fireEvent.click(passi().getByRole("button", { name: /Verifica/ }));
  await screen.findByRole("heading", { name: "Verifica e completamento", level: 3 });
  expect(screen.getByText(/Manca almeno un operatore attivo con una qualifica/)).toBeTruthy();
  expect(screen.getByText(/Manca almeno un veicolo attivo/)).toBeTruthy();
});

test("scegliere un passo lo salva sul server con If-Match; il pulsante della pagina standard apre Cataloghi", async () => {
  const s = montaPagina();
  await screen.findByRole("heading", { name: "Nome e logo", level: 3 });
  fireEvent.click(screen.getByRole("button", { name: "Vai al passo successivo: Sedi" }));
  await screen.findByRole("heading", { name: "Sedi", level: 3 });
  fireEvent.click(passi().getByRole("button", { name: /Qualifiche/ }));
  await screen.findByRole("heading", { name: "Qualifiche", level: 3 });
  expect(s.chiamate.filter((c) => c.metodo === "PUT").map((c) => [c.ifMatch, c.corpo])).toEqual([
    ['"0"', { current_step: "sedi" }],
    ['"1"', { current_step: "qualifiche" }],
  ]);
  fireEvent.click(screen.getByRole("button", { name: "Apri Cataloghi" }));
  expect(s.vai).toHaveBeenCalledWith("cataloghi");
});

test("parametri: la Direzione conferma in due tempi; chi non puo vede il perche", async () => {
  const s = montaPagina("direzione", { passo: "parametri" });
  await screen.findByRole("heading", { name: "Parametri", level: 3 });
  fireEvent.click(screen.getByRole("button", { name: "Conferma i parametri attuali" }));
  const gruppo = screen.getByRole("group", { name: "Conferma dei parametri" });
  expect(s.chiamate.some((c) => c.percorso.endsWith("/confirm"))).toBe(false); // niente prima della conferma
  fireEvent.click(within(gruppo).getByRole("button", { name: "Conferma i parametri" }));
  await screen.findByText("Parametri confermati.", { selector: "p" });
  expect(screen.getByRole("status").textContent).toBe("Parametri confermati.");
  cleanup();
  montaPagina("amministrativo", { passo: "parametri", puoConfermare: false });
  await screen.findByText("I parametri li conferma la Direzione con mandato su tutte le sedi.");
  expect(screen.queryByRole("button", { name: /Conferma i parametri/ })).toBeNull();
});

test("verifica: con i minimi mancanti il completamento e disabilitato e la lista dice cosa fare", async () => {
  montaPagina("direzione", { passo: "verifica", qualifica: true });
  await screen.findByRole("heading", { name: "Verifica e completamento", level: 3 });
  const lista = screen.getAllByRole("listitem").map((li) => li.textContent);
  expect(lista).toContain("Manca almeno una prestazione attiva: aggiungila in Cataloghi.");
  expect(lista).toContain("I parametri non sono ancora confermati dalla Direzione.");
  expect((screen.getByRole("button", { name: "Completa la configurazione iniziale" }) as HTMLButtonElement).disabled).toBe(true);
});

test("completamento: conferma, risposta del server, poi si torna all'hub normale", async () => {
  const s = montaPagina("direzione", { passo: "verifica", qualifica: true, prestazione: true, confermati: true });
  await screen.findByText("È tutto pronto per completare.");
  fireEvent.click(screen.getByRole("button", { name: "Completa la configurazione iniziale" }));
  fireEvent.click(within(screen.getByRole("group", { name: "Conferma del completamento" })).getByRole("button", { name: "Conferma: completa la configurazione" }));
  await waitFor(() => expect(s.suCompletato).toHaveBeenCalledTimes(1));
  expect(s.chiamate.find((c) => c.percorso.endsWith("/complete"))?.ifMatch).toBe('"1"');
});

test("409 al completamento: si rilegge e si spiega senza dare nulla per fatto", async () => {
  const s = montaPagina("direzione", { passo: "verifica", qualifica: true, prestazione: true, confermati: true });
  await screen.findByText("È tutto pronto per completare.");
  s.stato.prestazione = false; // qualcuno ha disattivato l'ultima prestazione nel frattempo
  fireEvent.click(screen.getByRole("button", { name: "Completa la configurazione iniziale" }));
  fireEvent.click(screen.getByRole("button", { name: "Conferma: completa la configurazione" }));
  await screen.findByText(/Mancano ancora dei passi/);
  expect(s.suCompletato).not.toHaveBeenCalled();
  expect(screen.getAllByRole("listitem").map((li) => li.textContent)).toContain("Manca almeno una prestazione attiva: aggiungila in Cataloghi.");
});

test("412: si ricarica e si avvisa", async () => {
  const s = montaPagina("direzione", { passo: "sedi" });
  await screen.findByRole("heading", { name: "Sedi", level: 3 });
  s.stato.version = 7; // un'altra scheda ha salvato
  s.stato.passo = "prestazioni";
  fireEvent.click(passi().getByRole("button", { name: /Qualifiche/ }));
  await screen.findByText(/Qualcun altro ha cambiato la configurazione iniziale/);
  await screen.findByRole("heading", { name: "Prestazioni", level: 3 });
});

test("403 in lettura: messaggio chiaro, nessun passo", async () => {
  montaPagina("amministrativo", { negato: true });
  await screen.findByText("Errore: Il tuo accesso non consente la configurazione iniziale.");
  expect(screen.queryByRole("navigation", { name: "Passi della configurazione iniziale" })).toBeNull();
});

test("hub: al primo accesso della Direzione si apre la configurazione iniziale e si riprende dal passo salvato", async () => {
  montaApp({ passo: "prestazioni" });
  await screen.findByRole("heading", { name: "Configurazione iniziale" });
  await screen.findByRole("heading", { name: "Prestazioni", level: 3 });
  const banner = within(screen.getByRole("banner"));
  expect(banner.getByRole("button", { name: "Configurazione iniziale" }).getAttribute("aria-current")).toBe("page");
  fireEvent.click(banner.getByRole("button", { name: "Torna al lavoro" }));
  await screen.findByRole("heading", { name: "Appunto provvisorio" });
  expect(banner.getByRole("button", { name: "Configurazione iniziale" })).toBeTruthy(); // si puo riprendere
});

test("hub: il pulsante Apri Parametri porta alla pagina Parametri della sede", async () => {
  montaApp({ passo: "parametri" });
  await screen.findByRole("heading", { name: "Parametri", level: 3 });
  fireEvent.click(screen.getByRole("button", { name: "Apri Parametri" }));
  await waitFor(() => expect(screen.getByRole("button", { name: "Parametri" }).getAttribute("aria-current")).toBe("page"));
});

test("hub: completato o non autorizzato = nessuna voce e nessun wizard", async () => {
  montaApp({ completato: true });
  await screen.findByRole("heading", { name: "Appunto provvisorio" });
  await new Promise((r) => setTimeout(r, 20));
  expect(within(screen.getByRole("banner")).queryByRole("button", { name: "Configurazione iniziale" })).toBeNull();
  cleanup();
  montaApp({ negato: true }, "A");
  await screen.findByRole("heading", { name: "Appunto provvisorio" });
  await new Promise((r) => setTimeout(r, 20));
  expect(within(screen.getByRole("banner")).queryByRole("button", { name: "Configurazione iniziale" })).toBeNull();
});

test("hub: l'Operatore non chiede nemmeno lo stato dell'onboarding", async () => {
  const o = montaApp({}, "O");
  await screen.findByRole("banner");
  await new Promise((r) => setTimeout(r, 20));
  expect(o.chiamate).toEqual([]);
});

test("hub: dopo il completamento la voce sparisce e si torna al lavoro", async () => {
  montaApp({ passo: "verifica", qualifica: true, prestazione: true, confermati: true });
  await screen.findByText("È tutto pronto per completare.");
  fireEvent.click(screen.getByRole("button", { name: "Completa la configurazione iniziale" }));
  fireEvent.click(screen.getByRole("button", { name: "Conferma: completa la configurazione" }));
  await screen.findByRole("heading", { name: "Appunto provvisorio" });
  expect(within(screen.getByRole("banner")).queryByRole("button", { name: "Configurazione iniziale" })).toBeNull();
});
