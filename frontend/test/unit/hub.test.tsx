// Accesso, shell e contesto per sede (W-HUB-016). Fetch finto: nessuna rete, nessun dato reale.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import App from "../../src/App";
import { creaClient } from "../../src/api/client";
import { CODICE_TOTP, creaServitore, json, problema, PWD, sedeA, sedeB, type Opzioni } from "./servitore";

afterEach(() => {
  cleanup();
  localStorage.clear();
  sessionStorage.clear();
});

function avvia(opzioni: Opzioni) {
  const s = creaServitore(opzioni);
  const montato = render(<App client={creaClient("http://api.prova", s.fetchFinto)} />);
  return { ...s, ...montato };
}

const intestazione = () => within(screen.getByRole("banner"));
const scrivi = (etichetta: string, valore: string) => fireEvent.change(screen.getByLabelText(etichetta), { target: { value: valore } });
async function accedi(password = PWD) {
  await screen.findByRole("button", { name: "Accedi" });
  scrivi("Codice azienda", "AZ1");
  scrivi("Nome utente", "utente.prova");
  scrivi("Password", password);
  fireEvent.click(screen.getByRole("button", { name: "Accedi" }));
}
async function scegli(sede: { id: string; name: string }) {
  fireEvent.click(await screen.findByRole("radio", { name: new RegExp(sede.name) }));
  fireEvent.click(screen.getByRole("button", { name: `Conferma sede ${sede.name}` }));
}

test("accesso riuscito con una sola sede: sede selezionata da sola e visibile con l'azienda", async () => {
  const s = avvia({ sedi: [sedeA] });
  await accedi();
  await waitFor(() => expect(intestazione().getByText("Sede Alfa (SA)")).toBeTruthy());
  expect(intestazione().getByText("Azienda Prova")).toBeTruthy();
  expect(s.chiamate.find((c) => c.percorso === "/api/v1/auth/login")?.corpo).toEqual({ company_code: "AZ1", username: "utente.prova", password: PWD });
  expect(s.conteggio("POST", "/api/v1/me/context")).toBe(1);
  expect(screen.queryByRole("radio")).toBeNull();
  expect(screen.queryByRole("button", { name: "Cambia sede" })).toBeNull();
});

test("accesso rifiutato: messaggio in italiano che non dice quale campo è sbagliato", async () => {
  const s = avvia({ sedi: [sedeA] });
  await accedi(PWD + "-errata");
  const allarme = await screen.findByRole("alert");
  expect(allarme.textContent).toBe("Errore: accesso non riuscito. Controlla codice azienda, nome utente e password e riprova.");
  expect(screen.getByRole("button", { name: "Accedi" })).toBeTruthy();
  expect(s.conteggio("GET", "/api/v1/me")).toBe(1); // solo la verifica iniziale: nessuna sessione aperta
});

test("passo TOTP: codice errato rifiutato, codice giusto apre la sessione", async () => {
  avvia({ sedi: [sedeA], totp: true });
  await accedi();
  const campo = await screen.findByLabelText("Codice di verifica");
  fireEvent.change(campo, { target: { value: "000000" } });
  fireEvent.click(screen.getByRole("button", { name: "Verifica codice" }));
  expect((await screen.findByRole("alert")).textContent).toContain("codice non valido o scaduto");
  fireEvent.change(screen.getByLabelText("Codice di verifica"), { target: { value: CODICE_TOTP } });
  fireEvent.click(screen.getByRole("button", { name: "Verifica codice" }));
  await waitFor(() => expect(intestazione().getByText("Azienda Prova")).toBeTruthy());
});

test("più sedi: scelta esplicita, nessun cambio prima della conferma; l'ultima sede non si ricorda", async () => {
  const s = avvia({ sedi: [sedeA, sedeB] });
  await accedi();
  fireEvent.click(await screen.findByRole("radio", { name: /Sede Alfa/ }));
  expect(intestazione().getByText("da scegliere")).toBeTruthy();
  expect(s.conteggio("POST", "/api/v1/me/context")).toBe(0);
  fireEvent.click(screen.getByRole("button", { name: "Conferma sede Sede Alfa" }));
  await waitFor(() => expect(intestazione().getByText("Sede Alfa (SA)")).toBeTruthy());
  expect(s.chiamate.find((c) => c.percorso === "/api/v1/me/context")?.corpo).toEqual({ site_id: sedeA.id });
  expect(localStorage.length + sessionStorage.length).toBe(0);
  // nuova sessione (stato server azzerato, contesto assente): la sede torna da scegliere
  cleanup();
  const nuovo = avvia({ sedi: [sedeA, sedeB], autenticato: true });
  expect(await screen.findByRole("radio", { name: /Sede Beta/ })).toBeTruthy();
  expect(nuovo.stato.contesto).toBeNull();
});

test("cambio sede: annulla le richieste in volo e nessun dato di A compare sotto B", async () => {
  const segnali: AbortSignal[] = [];
  const ambiti: (string | null)[] = [];
  const inVolo: ((r: Response) => void)[] = [];
  const s = avvia({
    sedi: [sedeA, sedeB],
    autenticato: true,
    eventi: (richiesta, contesto) => {
      if (contesto === sedeA.id) {
        segnali.push(richiesta.signal);
        ambiti.push(new URL(richiesta.url).searchParams.get("ambito"));
        return new Promise<Response>((ok) => inVolo.push(ok)); // resta in volo, ignora l'annullamento
      }
      ambiti.push(new URL(richiesta.url).searchParams.get("ambito"));
      return json(200, { eventi: [{ event_id: "2", event_type: "evento-beta", aggregate_id: "a", aggregate_version: 1, occurred_at: "x", kind: "event" }], cursore: 2, completo: true });
    },
  });
  await scegli(sedeA);
  fireEvent.click(await screen.findByRole("button", { name: "Eventi" }));
  await waitFor(() => expect(segnali).toHaveLength(1));
  expect(segnali[0]!.aborted).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Cambia sede" }));
  expect(segnali[0]!.aborted).toBe(true); // annullata appena si lascia la sede, prima ancora della conferma
  await scegli(sedeB);
  await waitFor(() => expect(intestazione().getByText("Sede Beta (SB)")).toBeTruthy());
  // la risposta tardiva di A arriva dopo il cambio: non deve comparire
  await act(async () => {
    inVolo[0]!(json(200, { eventi: [{ event_id: "1", event_type: "evento-alfa", aggregate_id: "a", aggregate_version: 1, occurred_at: "x", kind: "event" }], cursore: 1, completo: true }));
  });
  expect(screen.queryByText("evento-alfa")).toBeNull();
  fireEvent.click(await screen.findByRole("button", { name: "Eventi" }));
  expect(await screen.findByText("evento-beta")).toBeTruthy();
  expect(ambiti).toEqual([`site:${sedeA.id}`, `site:${sedeB.id}`]);
  expect(screen.queryByText("evento-alfa")).toBeNull();
  expect(s.conteggio("POST", "/api/v1/me/context")).toBe(2);
});

test("bozze solo in memoria, separate per sede, svuotate all'uscita", async () => {
  avvia({ sedi: [sedeA, sedeB] });
  await accedi();
  await scegli(sedeA);
  fireEvent.change(await screen.findByLabelText("Appunto non salvato"), { target: { value: "nota di A" } });
  fireEvent.click(screen.getByRole("button", { name: "Cambia sede" }));
  await scegli(sedeB);
  const campoB = (await screen.findByLabelText("Appunto non salvato")) as HTMLTextAreaElement;
  expect(campoB.value).toBe("");
  fireEvent.change(campoB, { target: { value: "nota di B" } });
  fireEvent.click(screen.getByRole("button", { name: "Cambia sede" }));
  await scegli(sedeA);
  expect(((await screen.findByLabelText("Appunto non salvato")) as HTMLTextAreaElement).value).toBe("nota di A");
  expect(localStorage.length + sessionStorage.length).toBe(0);
  fireEvent.click(screen.getByRole("button", { name: "Esci" }));
  await accedi();
  await scegli(sedeA);
  expect(((await screen.findByLabelText("Appunto non salvato")) as HTMLTextAreaElement).value).toBe("");
});

test.each([
  [409, "contesto_sede_diverso", "non corrisponde più a quella di questa sessione"],
  [404, "sede_non_trovata", "non è più disponibile per il tuo accesso"],
])("%i su una rotta di sede: si torna alla scelta della sede con messaggio chiaro", async (stato, codice, testo) => {
  const s = avvia({ sedi: [sedeA, sedeB], autenticato: true, eventi: () => problema(stato, codice) });
  await scegli(sedeA);
  fireEvent.click(await screen.findByRole("button", { name: "Eventi" }));
  expect((await screen.findByRole("alert")).textContent).toContain(testo);
  expect(await screen.findByRole("radio", { name: /Sede Beta/ })).toBeTruthy();
  expect(intestazione().getByText("da scegliere")).toBeTruthy();
  expect(screen.queryByLabelText("Appunto non salvato")).toBeNull();
  await waitFor(() => expect(s.conteggio("GET", "/api/v1/tenants/11111111-1111-4111-8111-111111111111/sites")).toBe(1));
});

test("401 su una rotta: si torna all'accesso e lo stato è pulito", async () => {
  avvia({ sedi: [sedeA, sedeB], autenticato: true, eventi: () => problema(401, "non_autenticato") });
  await scegli(sedeA);
  fireEvent.change(await screen.findByLabelText("Appunto non salvato"), { target: { value: "riservato" } });
  fireEvent.click(screen.getByRole("button", { name: "Eventi" }));
  expect((await screen.findByRole("alert")).textContent).toBe("Sessione scaduta. Accedi di nuovo.");
  expect(screen.getByRole("button", { name: "Accedi" })).toBeTruthy();
  expect(screen.queryByRole("banner")).toBeNull();
  expect(screen.queryByText("riservato")).toBeNull();
});

test("Operatore senza sedi: nessun selettore, nessuna chiamata di cambio sede", async () => {
  const s = avvia({ sedi: [sedeA, sedeB], ruolo: "O" });
  await accedi();
  expect(await within(await screen.findByRole("banner")).findByText("Azienda Prova")).toBeTruthy();
  expect(screen.queryByRole("radio")).toBeNull();
  expect(screen.queryByRole("button", { name: /sede/i })).toBeNull();
  expect(screen.getByText("Nessuna sede selezionabile con questo accesso.")).toBeTruthy();
  expect(s.conteggio("POST", "/api/v1/me/context")).toBe(0);
});

test("sessione già aperta con contesto di sede: l'hub la riprende dal server, non da memoria locale", async () => {
  avvia({ sedi: [sedeA, sedeB], autenticato: true, contesto: sedeB.id });
  await screen.findByRole("banner");
  expect(intestazione().getByText("Sede Beta (SB)")).toBeTruthy();
});

test("uscita non confermata dal server (logout 403): stato locale pulito e avviso all'accesso", async () => {
  avvia({ sedi: [sedeA, sedeB], logout: 403 });
  await accedi();
  await scegli(sedeA);
  fireEvent.change(await screen.findByLabelText("Appunto non salvato"), { target: { value: "nota di A" } });
  fireEvent.click(screen.getByRole("button", { name: "Esci" }));
  expect((await screen.findByRole("alert")).textContent).toBe("Uscita non confermata dal server: riprova o chiudi il browser.");
  expect(screen.getByRole("button", { name: "Accedi" })).toBeTruthy();
  expect(screen.queryByLabelText("Appunto non salvato")).toBeNull();
});

test("uscita durante un cambio sede in corso: la risposta tardiva non riporta al lavoro", async () => {
  let rilascia: (r: Response) => void = () => {};
  const s = creaServitore({ sedi: [sedeA, sedeB], autenticato: true });
  const base = s.fetchFinto.getMockImplementation()!;
  let inAttesa = false;
  s.fetchFinto.mockImplementation(async (input, init) => {
    const r = input instanceof Request ? input : new Request(input, init);
    if (r.method === "POST" && new URL(r.url).pathname === "/api/v1/me/context" && inAttesa) {
      return new Promise<Response>((ok) => { rilascia = ok; });
    }
    return base(input, init);
  });
  render(<App client={creaClient("http://api.prova", s.fetchFinto)} />);
  await scegli(sedeA);
  await waitFor(() => expect(intestazione().getByText("Sede Alfa (SA)")).toBeTruthy());
  fireEvent.click(screen.getByRole("button", { name: "Cambia sede" }));
  inAttesa = true;
  await scegli(sedeB);
  await waitFor(() => expect(intestazione().getByText("cambio in corso…")).toBeTruthy());
  fireEvent.click(screen.getByRole("button", { name: "Esci" }));
  await screen.findByRole("button", { name: "Accedi" });
  await act(async () => { rilascia(json(200, { site_id: sedeB.id })); });
  expect(screen.getByRole("button", { name: "Accedi" })).toBeTruthy();
  expect(screen.queryByRole("banner")).toBeNull();
});
