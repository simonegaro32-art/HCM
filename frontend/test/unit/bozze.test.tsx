// Bozze personali e presenza dentro i moduli (W-HUB-010, W-HUB-011): salvataggio automatico, ripresa, scarto, due finestre,
// eliminazione dopo la conferma. Server finti, dati sintetici.
import { act, cleanup, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { creaClient } from "../../src/api/client";
import { ProviderSede, type ContestoSede } from "../../src/contesto/sede";
import { PAUSA_MS, RIPROVA_MS, useBozza } from "../../src/hub/useBozza";
import Richieste from "../../src/pagine/Richieste";
import Modifica, { type PropsModifica } from "../../src/richieste/Modifica";
import { problema, sedeA, TENANT } from "./servitore";
import { creaHub, evento, IO, PAZ, visita, type OpzioniHub } from "./servitoreHub";
import { creaServitoreModifiche, NOMI, OPA, OPB, POSTO, VIS } from "./servitoreModifiche";
import { creaServitoreRichieste } from "./servitoreRichieste";

afterEach(() => { cleanup(); vi.restoreAllMocks(); });
const DOPO = { timeout: 4000 };
const clic = (n: string | RegExp) => fireEvent.click(screen.getByRole("button", { name: n }));
const vuota = { inizio: "", minuti: "", veicolo: "", operatori: {}, conducente: "", domicilio: false };
const bozza = (over = {}) => ({ id: "ee200000-0000-4000-8000-000000000001", kind: "modifica_visita" as const, visit_id: VIS, request_id: null, base_version: 1, patient_name: null, agreed_start: null, stale: false, created_at: "2026-12-14T08:00:00Z", updated_at: "2026-12-14T08:30:00Z", version: 3, new_request: null, visit_change: { ...vuota, minuti: "45" }, ...over });

function modifica(opz: OpzioniHub = {}, prop: Partial<PropsModifica> = {}) {
  const hub = creaHub({ visite: [visita({ version: 4 })], ...opz });
  const s = creaServitoreModifiche();
  const finto = async (i: RequestInfo | URL, init?: RequestInit) => {
    const r = i instanceof Request ? i : new Request(i, init);
    return (await hub.risposta(r)) ?? s.fetchFinto(r);
  };
  const suConfermata = vi.fn();
  const v = render(<Modifica ctx={{ client: creaClient("http://api.prova", finto), tenantId: TENANT, siteId: sedeA.id, fuso: "Europe/Rome", fallimento: () => "x" }} bersaglio={{ visitId: VIS }} etichetta="x" nomi={NOMI} suConfermata={suConfermata} suChiudi={vi.fn()} {...prop} />);
  return { ...hub, anteprime: s.anteprime, suConfermata, smonta: v.unmount };
}
const scritture = (s: { chiamate: { metodo: string; coda: string }[] }) => s.chiamate.filter((c) => c.metodo !== "GET" && c.coda.startsWith("/drafts"));

test("visita: aprire non crea bozze; una modifica si salva da sola con i soli campi toccati e la versione letta", async () => {
  const s = modifica();
  await screen.findByLabelText("Inizio");
  await waitFor(() => expect(s.chiamate.some((c) => c.coda === `/visits/${VIS}`)).toBe(true));
  await new Promise((r) => setTimeout(r, 1700));
  expect(scritture(s)).toHaveLength(0);
  fireEvent.change(screen.getByLabelText("Operatore"), { target: { value: OPB } });
  await waitFor(() => expect(s.bozze).toHaveLength(1), DOPO);
  expect(s.bozze[0]).toMatchObject({ visit_id: VIS, base_version: 4, visit_change: { ...vuota, operatori: { [POSTO]: OPB } } });
  expect(await screen.findByText(/Bozza salvata alle/)).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Durata in minuti"), { target: { value: "45" } });
  await waitFor(() => expect(s.bozze[0]!.version).toBe(2), DOPO);
  expect(scritture(s).at(-1)).toMatchObject({ metodo: "PATCH", ifMatch: '"1"' });
});

test("visita: chiudendo prima della pausa l'ultima modifica si salva lo stesso", async () => {
  const s = modifica();
  await screen.findByLabelText("Inizio");
  await waitFor(() => expect(s.chiamate.some((c) => c.coda === `/visits/${VIS}`)).toBe(true));
  await new Promise((r) => setTimeout(r, 50));
  fireEvent.change(screen.getByLabelText("Durata in minuti"), { target: { value: "60" } });
  s.smonta();
  await waitFor(() => expect(s.bozze[0]?.visit_change?.minuti).toBe("60"));
});

test("visita: con una bozza si sceglie; finche non si sceglie non si sovrascrive; riprenderla ricalcola l'anteprima", async () => {
  const s = modifica({ bozze: [bozza({ stale: true })] });
  await screen.findByRole("group", { name: "Bozza da riprendere" });
  fireEvent.change(screen.getByLabelText("Operatore"), { target: { value: OPB } });
  await new Promise((r) => setTimeout(r, 1700));
  expect(scritture(s)).toHaveLength(0);
  clic("Riprendi la bozza");
  await screen.findByRole("heading", { name: "Anteprima: si può fare" });
  expect((screen.getByLabelText("Durata in minuti") as HTMLInputElement).value).toBe("45");
  expect((screen.getByLabelText("Operatore") as HTMLSelectElement).value).toBe(OPA); // valeva la visita, non la modifica non salvata
  expect(screen.getByText(/la visita è cambiata dopo questa bozza/)).toBeTruthy();
  expect(s.anteprime.at(-1)).toMatchObject({ duration_s: 2700 });
});

test("visita: scartare elimina e poi si ricomincia con una bozza nuova; dalla pagina Bozze si riprende da sola", async () => {
  const s = modifica({ bozze: [bozza()] });
  await screen.findByRole("group", { name: "Bozza da riprendere" });
  clic("Scarta la bozza");
  await waitFor(() => expect(s.bozze).toHaveLength(0));
  await waitFor(() => expect(screen.queryByRole("group", { name: "Bozza da riprendere" })).toBeNull());
  fireEvent.change(screen.getByLabelText("Durata in minuti"), { target: { value: "50" } });
  await waitFor(() => expect(s.bozze).toHaveLength(1), DOPO);
  cleanup();
  modifica({ bozze: [bozza()] }, { riprendi: bozza().id });
  await screen.findByRole("heading", { name: "Anteprima: si può fare" });
  expect((screen.getByLabelText("Durata in minuti") as HTMLInputElement).value).toBe("45");
});

test("visita: la bozza cambiata in un'altra finestra non si sovrascrive; dopo la conferma la bozza sparisce", async () => {
  const s = modifica({ forza: { [`PATCH /drafts/${bozza().id}`]: [() => problema(412, "versione_superata")] }, bozze: [bozza()] }, { riprendi: bozza().id });
  await screen.findByRole("heading", { name: "Anteprima: si può fare" });
  fireEvent.change(screen.getByLabelText("Durata in minuti"), { target: { value: "50" } });
  expect(await screen.findByText(/cambiata o eliminata in un'altra finestra/, undefined, DOPO)).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Durata in minuti"), { target: { value: "30" } });
  await new Promise((r) => setTimeout(r, 1700));
  expect(scritture(s)).toHaveLength(1);
  fireEvent.change(screen.getByLabelText("Operatore"), { target: { value: OPB } });
  clic("Calcola l'anteprima");
  await screen.findByRole("heading", { name: "Anteprima: si può fare" });
  fireEvent.change(screen.getByLabelText("Motivo della modifica"), { target: { value: "indisponibilita_risorsa" } });
  clic("Conferma la modifica");
  await waitFor(() => expect(s.suConfermata).toHaveBeenCalled());
  await waitFor(() => expect(s.bozze).toHaveLength(0));
});

test("presenza: nome e ora di chi lavora sulla stessa visita, senza bloccare; alla chiusura lo si toglie", async () => {
  const s = modifica({ altri: [{ account_id: evento().actor_account_id, display_name: "Anna Verdi", opened_at: "2026-12-14T09:00:00Z" }] });
  expect(await screen.findByText(/Anna Verdi \(dalle 10:00\) sta lavorando sulla stessa visita/)).toBeTruthy();
  await screen.findByLabelText("Inizio");
  expect((screen.getByRole("button", { name: "Calcola l'anteprima" }) as HTMLButtonElement).disabled).toBe(false);
  s.smonta();
  await waitFor(() => expect(s.chiamate.filter((c) => c.coda === "/edit-presence").at(-1)!.corpo).toEqual({ aggregate_type: "visita", aggregate_id: VIS, action: "chiudi" }));
});

function nuova(opz: OpzioniHub, iniziale?: string) {
  const hub = creaHub(opz);
  const s = creaServitoreRichieste({});
  const finto = async (i: RequestInfo | URL, init?: RequestInit) => {
    const r = i instanceof Request ? i : new Request(i, init);
    return (await hub.risposta(r)) ?? s.fetchFinto(r);
  };
  const contesto: ContestoSede = { tenantId: TENANT, accountId: IO, sede: sedeA, leggiBozza: () => "", scriviBozza: () => undefined, sessioneScaduta: vi.fn(), sedeNonValida: vi.fn() };
  render(<ProviderSede value={contesto}><Richieste client={creaClient("http://api.prova", finto)} bozzaIniziale={iniziale} /></ProviderSede>);
  return { ...hub, richieste: s };
}

test("nuova richiesta: si salva da sola, senza nomi; il modulo vuoto non crea bozze", async () => {
  const s = nuova({});
  fireEvent.click(await screen.findByRole("button", { name: "Nuova richiesta" }));
  await screen.findByRole("option", { name: "Medicazione" });
  await screen.findByRole("button", { name: "Scegli Bianchi Giulia" });
  await new Promise((r) => setTimeout(r, 1700));
  expect(s.bozze).toHaveLength(0);
  clic("Scegli Bianchi Giulia");
  fireEvent.change(screen.getByLabelText("Priorità"), { target: { value: "urgente" } });
  await waitFor(() => expect(s.bozze).toHaveLength(1), DOPO);
  expect(s.bozze[0]!.new_request).toMatchObject({ priorita: "urgente" });
  expect(JSON.stringify(scritture(s))).not.toContain("Bianchi");
});

test("nuova richiesta ripresa: modulo com'era; un paziente non piu visibile si sceglie di nuovo", async () => {
  const riga = { k: 4, servizio: "", durata: "40", durataCatalogo: "", posti: [], attrezzature: [], tipo: "singola" as const, data: "2027-01-10", giorni: [], inizio: "", fineModo: "data" as const, fine: "", conteggio: "", da: "09:00", a: "11:00", modo: "inizio" as const };
  const b = bozza({ kind: "nuova_richiesta", visit_id: null, base_version: null, visit_change: null, new_request: { paziente: PAZ, priorita: "urgente", scadenza: "", righe: [riga] } });
  const s = nuova({ bozze: [b as never] }, b.id);
  expect(await screen.findByText(/il paziente della bozza non è più disponibile/)).toBeTruthy();
  await screen.findByRole("option", { name: "Medicazione" });
  expect((screen.getByLabelText("Priorità") as HTMLSelectElement).value).toBe("urgente");
  expect((screen.getByDisplayValue("2027-01-10") as HTMLInputElement).type).toBe("date");
  await new Promise((r) => setTimeout(r, 1700));
  expect(scritture(s)).toHaveLength(0);
});

test.each(["nuova_richiesta", "modifica_visita"] as const)("risposta persa (%s): si riprova da soli, senza doppioni e senza fermarsi", async (tipo) => {
  vi.useFakeTimers();
  try {
    const hub = creaHub();
    let perdi = true;
    const finto = async (i: RequestInfo | URL, init?: RequestInit) => {
      const r = i instanceof Request ? i : new Request(i, init);
      const esito = await hub.risposta(r);
      if (perdi && r.method !== "GET") throw new TypeError("rete"); // il server ha scritto, la risposta non arriva
      return esito!;
    };
    const { result } = renderHook(() => useBozza({ client: creaClient("http://api.prova", finto as typeof fetch), tenantId: TENANT, siteId: sedeA.id }));
    const corpo = (minuti: string) => (tipo === "modifica_visita"
      ? { visit_id: VIS, base_version: 1, visit_change: { ...vuota, minuti } }
      : { new_request: { paziente: PAZ, priorita: "ordinaria" as const, scadenza: "", righe: [{ k: 1, servizio: "", durata: minuti, durataCatalogo: "", posti: [], attrezzature: [], tipo: "singola" as const, data: "", giorni: [], inizio: "", fineModo: "data" as const, fine: "", conteggio: "", da: "", a: "", modo: "inizio" as const }] } });
    const passa = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
    act(() => result.current.cambia(corpo("45")));
    await passa(PAUSA_MS + 50);
    expect(result.current.stato).toEqual({ t: "errore", motivo: "rete" });
    perdi = false;
    await passa(RIPROVA_MS + 50); // nessuno tocca niente: si riallinea da solo
    expect(result.current.stato.t).toBe("salvata");
    expect(hub.bozze).toHaveLength(1);
    perdi = true; // ora si perde la risposta di una modifica alla bozza, e intanto si continua a scrivere
    act(() => result.current.cambia(corpo("50")));
    await passa(PAUSA_MS + 50);
    perdi = false;
    act(() => result.current.cambia(corpo("55")));
    await passa(PAUSA_MS + 50);
    expect(result.current.stato.t).toBe("salvata");
    expect(hub.bozze).toHaveLength(1);
    expect(JSON.stringify(hub.bozze[0])).toContain('"55"');
    await act(async () => { expect(await result.current.elimina()).toBe(true); });
    expect(hub.bozze).toHaveLength(0);
  } finally { vi.useRealTimers(); }
});
