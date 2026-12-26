// Urgenze (W-URG-001, W-URG-002, UI-REQ-06): ricerca urgente con i livelli, visite che ritardano dette prima di scegliere,
// una verifica per ogni paziente coinvolto, avviso per la squadra gia in giro. Fetch finto, nessuna rete.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { creaClient } from "../../src/api/client";
import { ProviderSede, type ContestoSede } from "../../src/contesto/sede";
import Richieste from "../../src/pagine/Richieste";
import { aOraLocale } from "../../src/richieste/modello";
import { costruisciConferma, ritardoPrevisto, testoImpatto } from "../../src/richieste/pianModello";
import { testoErrorePian, testoLivello } from "../../src/richieste/pianTesti";
import { problema, sedeA, TENANT } from "./servitore";
import { visita } from "./servitoreHub";
import { RICERCA, ricerca } from "./datiScenari";
import { creaServitoreScenari } from "./servitoreScenari";
import { creaServitoreRichieste, type OpzioniRichieste, type UrgenzaFinta } from "./servitoreRichieste";

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

const ROMA = "Europe/Rome";
const O1 = "f0000000-0000-4000-8000-000000000001";
const V1 = "f2000000-0000-4000-8000-000000000011";
const V2 = "f2000000-0000-4000-8000-000000000012";
const impatto = (id: string, dalle: string, alle: string, min: number) => ({ visit_id: id, agreed_start: `2026-12-21T${dalle}:00Z`, previous_start: `2026-12-21T${dalle}:00Z`, expected_start: `2026-12-21T${alle}:00Z`, delay_minutes: min, max_delay_minutes: 30 });
const IMPATTI = [impatto(V1, "10:15", "10:23", 8), impatto(V2, "11:00", "11:01", 1)];
const LIVELLI = [
  { level: "territorio", outcome: "trovati", complete: true, codes: {} },
  { level: "sede", outcome: "esaurito", complete: true, codes: { veicolo_indisponibile: 3 } },
  { level: "riorganizzazione", outcome: "non_disponibile", complete: false, codes: {} },
];
const SUL_TERRITORIO: UrgenzaFinta = { search_level: "territorio", urgent_impacts: IMPATTI, route_in_progress: true };

const scenari = creaServitoreScenari({ ricerca: ricerca({ affected: [], scenarios: ricerca().scenarios.slice(0, 1).map((x) => ({ ...x, changes: [{ ...x.changes[0]!, visit_id: null, previous_start: null, previous_vehicle_id: null, previous_operator_ids: [], start_changed: true, patient_verification_required: true }, x.changes[1]!] })) }) });
async function apri(opz: OpzioniRichieste = {}) {
  const s = creaServitoreRichieste({ pian: { urgenti: [SUL_TERRITORIO, { search_level: "sede" }], livelli: LIVELLI }, ...opz });
  const f = vi.fn(async (i: RequestInfo | URL, init?: RequestInit) => {
    const r = i instanceof Request ? i : new Request(i, init);
    const id = /\/visits\/([^/]+)$/.exec(new URL(r.url).pathname)?.[1];
    if (id === V1) return new Response(JSON.stringify(visita({ id: V1, patient_name: "Rosa Bianchi" })), { status: 200, headers: { "Content-Type": "application/json" } });
    if (r.url.includes("/planning/scenario")) return scenari.fetchFinto(r);
    if (id === V2) return problema(404, "risorsa_non_disponibile");
    return s.fetchFinto(r);
  });
  const contesto: ContestoSede = { tenantId: TENANT, accountId: "22222222-2222-4222-8222-222222222222", sede: sedeA, leggiBozza: () => "", scriviBozza: () => undefined, sessioneScaduta: vi.fn(), sedeNonValida: vi.fn() };
  render(<ProviderSede value={contesto}><Richieste client={creaClient("http://api.prova", f)} suNegato={vi.fn()} /></ProviderSede>);
  const riga = (await screen.findAllByText("Marco Verdi"))[0]!.closest("tr") as HTMLElement;
  fireEvent.click(within(riga).getByRole("button", { name: /^Apri la richiesta/ }));
  await screen.findByRole("table", { name: /Occorrenze della richiesta/ });
  return s;
}
const clic = (n: string | RegExp) => fireEvent.click(screen.getByRole("button", { name: n }));
const cerca = async () => { clic(/^Cerca slot per il 21\/12\/2026/); await screen.findByRole("heading", { name: /^Risultato della ricerca/ }); };
const scrivi = (nome: string, esito = "accettato") => {
  fireEvent.change(screen.getByLabelText(new RegExp(`^Canale della verifica, ${nome}`)), { target: { value: "telefono" } });
  fireEvent.change(screen.getByLabelText(new RegExp(`^Esito della verifica, ${nome}`)), { target: { value: esito } });
  fireEvent.change(screen.getByLabelText(new RegExp(`^Quando hai sentito il paziente, ${nome}`)), { target: { value: aOraLocale(new Date(Date.now() - 60_000).toISOString(), ROMA) } });
};
const confermate = (s: { chiamate: { percorso: string }[] }) => s.chiamate.filter((c) => c.percorso.endsWith("/confirm"));

test("richiesta urgente: usa la ricerca urgente, dice dove ha cercato e chi ritarda prima di scegliere", async () => {
  const s = await apri();
  await cerca();
  expect(s.chiamate.filter((c) => c.percorso.endsWith("/urgent-searches"))).toHaveLength(1);
  expect(s.chiamate.some((c) => c.percorso.endsWith("/slot-searches"))).toBe(false);
  expect(screen.getByText("Squadre che hanno già un giro quel giorno: trovati degli orari.")).toBeTruthy();
  expect(screen.getByText("Partenza apposta dalla sede: nessun orario possibile. Orari scartati: nessun veicolo libero (3 orari).")).toBeTruthy();
  expect(screen.getByText(/^Riorganizzare le visite già confermate: non serve, un orario c'è già/)).toBeTruthy();
  expect(screen.getByText(/comincerebbe alle 11:23, 8 minuti dopo l'orario concordato/)).toBeTruthy();
  expect(screen.getByText(/comincerebbe alle 12:01, 1 minuto dopo l'orario concordato/)).toBeTruthy();
  expect(screen.getByText(/Questa squadra è già in giro/)).toBeTruthy();
  expect(screen.getByText(/Nessuna visita già confermata cambia orario/)).toBeTruthy();
  // a mano non si ritardano altre visite: il pulsante resta solo per la proposta che parte dalla sede
  expect(screen.queryByRole("button", { name: "Cambia a mano la proposta 1" })).toBeNull();
  expect(screen.getByRole("button", { name: "Cambia a mano la proposta 2" })).toBeTruthy();
});

test("conferma: senza la verifica di ogni paziente ritardato non parte niente; poi il corpo le contiene tutte", async () => {
  const s = await apri();
  await cerca();
  clic("Anteprima e conferma dello slot 1");
  await screen.findByRole("heading", { name: "Visite già confermate che ritardano" });
  // chi chiamare: il nome se si puo leggere, altrimenti lo si dice
  expect(await screen.findByRole("group", { name: "Visita delle 11:15, Rosa Bianchi" })).toBeTruthy();
  expect(await screen.findByText(/Il nome del paziente non è disponibile/)).toBeTruthy();
  scrivi("21/12/2026");
  scrivi("visita delle 11:15");
  clic("Conferma le visite");
  expect(await screen.findByText(/controlla la verifica col paziente delle visite segnate/)).toBeTruthy();
  await waitFor(() => expect(document.activeElement).toBe(screen.getByLabelText("Canale della verifica, visita delle 12:00")));
  scrivi("visita delle 12:00", "rifiutato");
  clic("Conferma le visite");
  expect(await screen.findByText(/Senza il sì di questo paziente la proposta non si può confermare/)).toBeTruthy();
  expect(confermate(s)).toHaveLength(0);
  scrivi("visita delle 12:00");
  clic("Conferma le visite");
  await screen.findByRole("heading", { name: "Esito del server" });
  expect(confermate(s)).toHaveLength(1);
  const corpo = (confermate(s)[0] as unknown as { corpo: { affected_visit_verifications: { visit_id: string; outcome: string }[] } }).corpo;
  expect(corpo.affected_visit_verifications.map((v) => [v.visit_id, v.outcome])).toEqual([[V1, "accettato"], [V2, "accettato"]]);
});

test("proposta urgente senza ritardi: nessuna verifica in piu nel corpo", async () => {
  const s = await apri();
  await cerca();
  clic("Anteprima e conferma dello slot 2");
  await screen.findByRole("heading", { name: /^Anteprima e conferma della proposta/ });
  expect(screen.queryByRole("heading", { name: "Visite già confermate che ritardano" })).toBeNull();
  scrivi("21/12/2026");
  clic("Conferma le visite");
  await screen.findByRole("heading", { name: "Esito del server" });
  expect((confermate(s)[0] as unknown as { corpo: object }).corpo).not.toHaveProperty("affected_visit_verifications");
});

test("il giro parte mentre si sentono i pazienti: l'avviso arriva con l'esito del server", async () => {
  await apri({ pian: { urgenti: [{ search_level: "sede" }], livelli: LIVELLI, partitoAllaConferma: true } });
  await cerca();
  clic("Anteprima e conferma dello slot 1");
  await screen.findByRole("heading", { name: /^Anteprima e conferma della proposta/ });
  expect(screen.queryByText(/Questa squadra è già in giro/)).toBeNull();
  scrivi("21/12/2026");
  clic("Conferma le visite");
  await screen.findByRole("heading", { name: "Esito del server" });
  expect(screen.getByText(/Questa squadra è già in giro/)).toBeTruthy();
});

test("nessun orario: si dice che resta in attesa; la richiesta non piu urgente ha il suo errore", async () => {
  await apri({ pian: { classe: "SEARCH_EXHAUSTED_SUBDOMAIN", urgenti: [], livelli: LIVELLI.slice(1) } });
  await cerca();
  expect(screen.getByText(/nemmeno ritardando le visite già confermate fino al massimo consentito/)).toBeTruthy();
  expect(testoErrorePian({ stato: 409, code: "richiesta_non_urgente", campi: [] } as never, "La ricerca")).toContain("non è più urgente");
});

test("richiesta ordinaria: ricerca di sempre, nessun livello", async () => {
  const s = await apri({ priorita: "ordinaria", pian: {} });
  await cerca();
  expect(s.chiamate.some((c) => c.percorso.endsWith("/urgent-searches"))).toBe(false);
  expect(screen.queryByText("Dove abbiamo cercato:")).toBeNull();
});

test("testi: livelli incompleti, ritardo previsto, impatto; una verifica mancante non passa mai in silenzio", () => {
  expect(testoLivello({ level: "sede", outcome: "parziale", complete: false, codes: {} })).toBe("Partenza apposta dalla sede: nessun orario trovato, ma il tempo è finito prima di guardarli tutti. Cerca di nuovo.");
  expect(testoLivello({ level: "territorio", outcome: "dati_mancanti", complete: true, codes: {} })).toContain("non è stato possibile calcolare il viaggio");
  expect(testoLivello({ level: "sede", outcome: "dati_mancanti", complete: true, codes: { turni_mancanti: 4 } })).toBe("Partenza apposta dalla sede: per quel giorno la sede non ha ancora nessun turno.");
  expect(ritardoPrevisto({ agreed_start: "2026-12-21T09:00:00Z", expected_start: "2026-12-21T09:00:00Z" }, ROMA)).toBeUndefined();
  expect(ritardoPrevisto({ agreed_start: "2026-12-21T09:00:00Z", expected_start: "2026-12-21T09:07:30Z" }, ROMA)).toEqual({ ora: "10:07", minuti: "8 minuti" });
  expect(testoImpatto(IMPATTI[0]!, ROMA)).toBe("La visita già confermata delle 11:15 comincerebbe alle 11:23, 8 minuti dopo l'orario concordato");
  const cambio = { occurrence_id: O1, proposed_start: "2026-12-21T09:00:00Z" } as never;
  const buona = { canale: "telefono" as const, esito: "accettato" as const, quando: "2026-12-14T09:30" };
  const c = costruisciConferma([cambio], new Set([O1]), { [O1]: buona }, ROMA, Date.parse("2026-12-14T09:00:00Z"), IMPATTI);
  expect(c.ok).toBe(false);
  if (!c.ok) expect(Object.keys(c.errori)).toEqual([V1, V2]);
});

test("nessun orario libero: gli scenari che fanno posto si vedono qui, con il paziente nuovo da sentire", async () => {
  await apri({ pian: { urgenti: [], classe: "SEARCH_EXHAUSTED_SUBDOMAIN", riorganizza: RICERCA, livelli: [{ level: "riorganizzazione", outcome: "trovati", complete: true, codes: {} }] } });
  await cerca();
  expect(screen.getByText(/Riorganizzare le visite già confermate: si può fare posto/)).toBeTruthy();
  expect(screen.getByText(/come fare posto spostando visite già confermate/)).toBeTruthy();
  await screen.findByRole("table", { name: /Scenari a confronto/ });
  expect(screen.queryByRole("button", { name: "Cerca di nuovo" })).toBeNull();
  clic("Vedi lo scenario 1");
  expect(screen.getByRole("rowheader", { name: "La visita urgente nuova" })).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Motivo della riorganizzazione"), { target: { value: "esigenza_operativa" } });
  fireEvent.change(screen.getByLabelText("Come hai sentito il paziente"), { target: { value: "telefono" } });
  fireEvent.change(screen.getByLabelText("Risposta del paziente"), { target: { value: "accettato" } });
  clic("Usa l'ora attuale");
  clic("Conferma lo scenario");
  await screen.findByText(/^Fatto: riorganizzazione confermata/);
});
