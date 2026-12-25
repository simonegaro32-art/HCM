// Annullamento (W-HUB-008), ricorrenze (W-HUB-007, W-HUB-024) e trasferimento fra sedi (W-HUB-032): sempre conferma
// esplicita col motivo, anteprima prima delle ricorrenze, nessun «Fatto» prima della risposta del server. Dati sintetici.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { creaClient } from "../../src/api/client";
import { ProviderSede, type ContestoSede } from "../../src/contesto/sede";
import Richieste from "../../src/pagine/Richieste";
import { bozzaSerie, corpoSerie, domaniSede } from "../../src/richieste/serieModello";
import { MOTIVI_ANNULLA, testoErroreVar, testoMotivoAnnulla } from "../../src/richieste/varTesti";
import type { RigaUscita } from "../../src/richieste/api";
import { json, problema, sedeA, sedeB, TENANT } from "./servitore";
import { creaServitoreRichieste, R2, RIC, TRS, type OpzioniRichieste } from "./servitoreRichieste";

beforeEach(() => { for (const m of ["log", "info", "warn", "error", "debug"] as const) vi.spyOn(console, m).mockImplementation(() => undefined); });
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

const S = `/api/v1/tenants/${TENANT}/sites/${sedeA.id}`;
const VISITA = { visit_id: "f2000000-0000-4000-8000-000000000001", agreed_start: "2026-12-21T08:00:00Z", feasibility_state: "fattibile", reason_codes: [], evaluated_at: null, address_changed: false, version: 3 };
const conVisita = (i: number) => (i === 0 ? { planning_state: "confermata", visit: VISITA } : {});
const clic = (n: string | RegExp) => fireEvent.click(screen.getByRole("button", { name: n }));
const scrivi = (e: string | RegExp, v: string) => fireEvent.change(screen.getByLabelText(e), { target: { value: v } });

function monta(opz: OpzioniRichieste = {}) {
  const s = creaServitoreRichieste(opz);
  const contesto: ContestoSede = { tenantId: TENANT, accountId: "22222222-2222-4222-8222-222222222222", sede: sedeA, leggiBozza: () => "", scriviBozza: () => undefined, sessioneScaduta: vi.fn(), sedeNonValida: vi.fn() };
  render(<ProviderSede value={contesto}><Richieste client={creaClient("http://api.prova", s.fetchFinto)} suNegato={vi.fn()} /></ProviderSede>);
  return s;
}
async function apri(opz: OpzioniRichieste = {}) {
  const s = monta(opz);
  const riga = (await screen.findAllByText("Marco Verdi"))[0]!.closest("tr") as HTMLElement;
  fireEvent.click(within(riga).getByRole("button", { name: /^Apri la richiesta/ }));
  await screen.findByRole("table", { name: /Occorrenze della richiesta/ });
  return s;
}
const scritture = (s: ReturnType<typeof creaServitoreRichieste>) => s.chiamate.filter((c) => c.metodo === "POST").map((c) => ({ dove: c.percorso.replace(S, ""), ifMatch: c.ifMatch, corpo: c.corpo }));

describe("annullamento", () => {
  test("visita: avverte che e definitivo, chiede il motivo e solo dopo la risposta dice che cosa e successo", async () => {
    const s = await apri({ occorrenza: conVisita, statoRichiesta: "parzialmente_pianificata" });
    clic(/^Annulla la visita del 21\/12\/2026/);
    expect(document.activeElement).toBe(screen.getByRole("heading", { name: /^Annulla la visita del 21\/12\/2026/ }));
    expect(screen.getByText(/l'annullamento è definitivo\. Operatori e veicolo tornano liberi/)).toBeTruthy();
    clic("Conferma l'annullamento della visita");
    expect(screen.getByText("Errore: Scegli il motivo.")).toBeTruthy();
    expect(scritture(s)).toEqual([]);
    scrivi("Motivo dell'annullamento", "richiesta_paziente");
    clic("Conferma l'annullamento della visita");
    expect(screen.queryByText(/^Fatto/)).toBeNull();
    expect(await screen.findByText(/^Fatto: visita annullata\. Operatori e veicolo sono di nuovo liberi/)).toBeTruthy();
    expect(scritture(s)).toEqual([{ dove: `/visits/${VISITA.visit_id}/cancel`, ifMatch: '"3"', corpo: { reason_code: "richiesta_paziente" } }]);
    const riga = (await screen.findByText(/Motivo: lo chiede il paziente/)).closest("tr")!;
    expect(within(riga).queryAllByRole("button")).toHaveLength(0);
  });

  test("tutte le occorrenze annullate: la richiesta e annullata e non offre piu azioni", async () => {
    await apri();
    for (const d of ["21/12/2026", "23/12/2026", "28/12/2026"]) {
      fireEvent.click(await screen.findByRole("button", { name: new RegExp(`^Annulla l'occorrenza del ${d}`) }));
      scrivi("Motivo dell'annullamento", "decisione_aziendale");
      clic("Conferma l'annullamento dell'occorrenza");
      await waitFor(() => expect(screen.queryByRole("button", { name: new RegExp(`^Annulla l'occorrenza del ${d}`) })).toBeNull());
    }
    expect(await screen.findByText(/Non restano altre occorrenze: la richiesta è annullata/)).toBeTruthy();
    await waitFor(() => expect(screen.queryByRole("button", { name: /Proponi|Riesamina|Cambia da|Termina|Trasferisci|Salva priorità/ })).toBeNull());
  });

  test("senza risposta non dice ne fatto ne fallito; se poi il server rifiuta, invita a rileggere", async () => {
    const o1 = "f0000000-0000-4000-8000-000000000001";
    let giro = 0;
    const s = await apri({ forza: { [`POST ${S}/requests/${R2}/occurrences/${o1}/cancel`]: () => { if (giro++ === 0) throw new TypeError("rete"); return problema(409, "occorrenza_non_annullabile"); } } });
    clic(/^Annulla l'occorrenza del 21\/12\/2026/);
    scrivi("Motivo dell'annullamento", "altro");
    clic("Conferma l'annullamento dell'occorrenza");
    expect(await screen.findByText(/Non sappiamo se il comando è arrivato/)).toBeTruthy();
    clic("Conferma l'annullamento dell'occorrenza");
    expect(await screen.findByText(/il primo comando potrebbe essere già arrivato/)).toBeTruthy();
    const prima = s.chiamate.filter((c) => c.metodo === "GET").length;
    clic("Chiudi senza annullare");
    await waitFor(() => expect(s.chiamate.filter((c) => c.metodo === "GET").length).toBeGreaterThan(prima));
  });

  test("testi: ogni motivo ha un testo, gli errori non mostrano codici e il 412 dice di ricaricare", () => {
    expect(MOTIVI_ANNULLA).toHaveLength(4);
    expect(testoMotivoAnnulla("ricorrenza_modificata")).toMatch(/sostituita/);
    expect(testoMotivoAnnulla("nuovo")).toBe("motivo non indicato");
    const e = (stato: number, code: string, codice?: string) => testoErroreVar({ stato, code, campi: codice ? [{ campo: "x", codice }] : [] }, "Il comando");
    expect(e(409, "visita_non_modificabile")).toMatch(/già annullata, già partita.*Nulla è cambiato/);
    expect(e(412, "versione_diversa")).toMatch(/Nulla è stato applicato/);
    expect(e(422, "richiesta_non_valida", "data_gia_presente")).toMatch(/c'è già un'altra occorrenza/);
    expect(e(422, "richiesta_non_valida", "troppe_occorrenze")).toMatch(/200/);
    for (const [st, c] of [[403, "x"], [404, "x"], [409, "boh_codice"], [422, "boh_codice"], [503, "x"], [500, "x"]] as const) expect(e(st, c)).not.toMatch(/_/);
  });
});

describe("ricorrenze", () => {
  const riga = { line_no: 1, service_name: "Medicazione", window: { start: "08:00", end: "12:00", mode: "inizio" }, recurrence: { id: RIC, weekdays: [3, 1] } } as unknown as RigaUscita;

  test("modello: corpo per le tre variazioni e controlli locali", () => {
    const b = bozzaSerie({ tipo: "futuro" }, riga, "Europe/Rome");
    expect(corpoSerie({ tipo: "futuro" }, b)).toMatchObject({ ok: false, errori: { data: expect.any(String), fine: expect.any(String) } });
    const ok = { ...b, data: "2026-12-23", fineModo: "conteggio" as const, conteggio: "4" };
    expect(corpoSerie({ tipo: "futuro" }, ok)).toEqual({ ok: true, corpo: { future: { from_date: "2026-12-23", weekdays: [1, 3], window: { start: "08:00", end: "12:00" }, occurrence_count: 4 } } });
    expect(corpoSerie({ tipo: "futuro" }, { ...ok, giorni: [], da: "08:07", a: "07:00", conteggio: "201" })).toMatchObject({ ok: false, errori: { giorni: expect.any(String), da: expect.any(String), fine: expect.any(String) } });
    expect(corpoSerie({ tipo: "futuro" }, { ...ok, fineModo: "data", fine: "2026-12-22" })).toMatchObject({ ok: false, errori: { fine: expect.stringMatching(/prima/) } });
    expect(corpoSerie({ tipo: "termine" }, ok)).toEqual({ ok: true, corpo: { termination: { from_date: "2026-12-23" } } });
    const o = { id: "o", intended_date: "2026-12-21", window_start: "2026-12-21T19:00:00Z", window_end: "2026-12-21T23:00:00Z" } as never;
    expect(bozzaSerie({ tipo: "occorrenza", occorrenza: o }, riga, "Europe/Rome")).toMatchObject({ data: "2026-12-21", da: "20:00", a: "24:00" });
    expect(domaniSede("Europe/Rome", Date.parse("2026-12-14T23:30:00Z"))).toBe("2026-12-16");
  });

  test("da una data in avanti: anteprima con cio che nasce, si toglie e resta; cambiare un campo la fa sparire", async () => {
    const s = await apri({
      anteprimaSerie: {
        added: [{ occurrence_id: null, service_date: "2026-12-29", window_start: "2026-12-29T07:00:00Z", window_end: "2026-12-29T11:00:00Z" }],
        removed: [{ occurrence_id: "f0000000-0000-4000-8000-000000000003", service_date: "2026-12-28", window_start: "2026-12-28T07:00:00Z", window_end: "2026-12-28T11:00:00Z" }],
        kept: 1, confirmed_visits: [{ occurrence_id: "f0000000-0000-4000-8000-000000000002", service_date: "2026-12-23", agreed_start: "2026-12-23T08:30:00Z", outcome: "resta" }],
        skipped_dates: [{ service_date: "2026-12-30", reason: "gia_annullata" }],
      },
    });
    clic(/^Cambia da una data in avanti/);
    clic("Calcola l'anteprima");
    expect(screen.getByText("Errore: Scrivi la data.")).toBeTruthy();
    scrivi("Da questa data in avanti", "2026-12-23");
    scrivi("Ultima data", "2026-12-31");
    fireEvent.click(screen.getByLabelText("martedì"));
    clic("Calcola l'anteprima");
    await screen.findByRole("heading", { name: "Che cosa succede se confermi" });
    expect(screen.getByText("29/12/2026, 08:00–12:00")).toBeTruthy();
    expect(screen.getByText("28/12/2026, 08:00–12:00")).toBeTruthy();
    expect(screen.getByText("23/12/2026, 09:30")).toBeTruthy();
    expect(screen.getByText("30/12/2026: è stata annullata a mano e non si ricrea")).toBeTruthy();
    fireEvent.click(screen.getByLabelText("martedì"));
    expect(screen.queryByRole("button", { name: "Conferma la nuova ricorrenza" })).toBeNull();
    clic("Calcola l'anteprima");
    fireEvent.click(await screen.findByRole("button", { name: "Conferma la nuova ricorrenza" }));
    expect(await screen.findByText("Fatto: ricorrenza cambiata. 2 nuove occorrenze da pianificare, 1 annullata.")).toBeTruthy();
    const futuro = { from_date: "2026-12-23", weekdays: [1, 3], window: { start: "08:00", end: "12:00" }, end_date: "2026-12-31" };
    expect(scritture(s).at(-1)).toEqual({ dove: `/recurrences/${RIC}/apply-change`, ifMatch: `"${"a".repeat(64)}"`, corpo: { future: futuro } });
  });

  test("termine: elenca le visite confermate che si annullano e vuole il motivo", async () => {
    const s = await apri({ anteprimaSerie: { confirmed_visits: [{ occurrence_id: "f0000000-0000-4000-8000-000000000002", service_date: "2026-12-23", agreed_start: null, outcome: "si_annulla" }] } });
    clic(/^Termina la ricorrenza/);
    expect(screen.getByText(/comprese le visite già confermate/)).toBeTruthy();
    scrivi("Prima data senza più visite", "2026-12-23");
    clic("Calcola l'anteprima");
    expect(await screen.findByText(/^23\/12\/2026: operatori e veicolo tornano liberi/)).toBeTruthy();
    clic("Conferma il termine della ricorrenza");
    expect(screen.getByText("Errore: Scegli il motivo.")).toBeTruthy();
    scrivi("Motivo del termine", "richiesta_paziente");
    clic("Conferma il termine della ricorrenza");
    expect(await screen.findByText("Fatto: ricorrenza terminata. 1 occorrenza annullata, di cui 1 visita confermata.")).toBeTruthy();
    expect(scritture(s).at(-1)!.corpo).toEqual({ from_date: "2026-12-23", reason_code: "richiesta_paziente" });
  });

  test("una sola occorrenza in attesa si sposta; 412: nulla applicato, si ricalcola", async () => {
    const s = await apri({ occorrenza: conVisita, statoRichiesta: "parzialmente_pianificata", forza: { [`POST ${S}/recurrences/${RIC}/apply-change`]: () => problema(412, "versione_diversa") } });
    expect(screen.queryByRole("button", { name: /^Sposta l'occorrenza del 21/ })).toBeNull(); // confermata: c'e «Modifica»
    clic(/^Sposta l'occorrenza del 23\/12\/2026/);
    scrivi("Nuova data", "2026-12-24");
    clic("Calcola l'anteprima");
    fireEvent.click(await screen.findByRole("button", { name: "Conferma lo spostamento" }));
    expect(await screen.findByText(/Nulla è stato applicato: calcola di nuovo l'anteprima/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Conferma lo spostamento" })).toBeNull();
    expect(scritture(s).at(-1)!.corpo).toEqual({ occurrence: { occurrence_id: "f0000000-0000-4000-8000-000000000002", new_date: "2026-12-24", window: { start: "08:00", end: "12:00" } } });
  });

  test("ricorrenza terminata: si vede da quando e non si cambia piu", async () => {
    await apri({ terminata: "2026-12-28" });
    expect(screen.getByText(/terminata dal 28\/12\/2026/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Cambia da|^Termina|^Sposta/ })).toBeNull();
  });
});

describe("trasferimento fra sedi", () => {
  test("cede la richiesta: dice che da qui non si vedra piu, poi torna all'elenco con l'esito", async () => {
    const s = await apri();
    clic("Trasferisci a un'altra sede");
    fireEvent.change(await screen.findByLabelText("Sede di destinazione"), { target: { value: sedeB.id } });
    clic("Conferma il trasferimento");
    expect(screen.getByText("Errore: Scegli il motivo.")).toBeTruthy();
    scrivi("Motivo del trasferimento", "competenza_territoriale");
    clic("Conferma il trasferimento");
    expect(await screen.findByText(/^Fatto: richiesta trasferita a Sede Beta/)).toBeTruthy();
    expect(scritture(s)).toEqual([{ dove: `/requests/${R2}/transfer`, ifMatch: '"2"', corpo: { to_site_id: sedeB.id, reason_code: "competenza_territoriale" } }]);
    await screen.findAllByText("Giulia Bianchi");
    expect(screen.queryByText("Marco Verdi")).toBeNull();
  });

  test("nessun'altra sede nell'ambito, o solo con un altro fuso: lo dice e non offre la conferma; con visite confermate non si trasferisce", async () => {
    await apri({ sedi: [sedeA, { ...sedeB, timezone: "Europe/London" }] });
    clic("Trasferisci a un'altra sede");
    expect(await screen.findByText(/Non ci sono altre sedi nel tuo ambito/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Conferma il trasferimento" })).toBeNull();
    cleanup();
    await apri({ occorrenza: conVisita, statoRichiesta: "parzialmente_pianificata" });
    expect(screen.queryByRole("button", { name: "Trasferisci a un'altra sede" })).toBeNull();
  });

  test("arrivi: nessun nome del paziente, «Prendi in carico» apre la richiesta pronta da pianificare", async () => {
    const s = monta({ inArrivo: true });
    fireEvent.click(await screen.findByRole("button", { name: "Richieste passate fra sedi" }));
    const riga = (await screen.findByText("Sede Beta")).closest("tr")!;
    expect(riga.textContent).toMatch(/Troppo lavoro in questa sede.*Da prendere in carico.*Urgente \(!\)/);
    expect(screen.queryByText(/Marco Verdi/)).toBeNull();
    fireEvent.click(within(riga).getByRole("button", { name: /^Prendi in carico/ }));
    expect(await screen.findByText("Fatto: richiesta presa in carico. Ora la puoi pianificare.")).toBeTruthy();
    expect(await screen.findByRole("button", { name: "Proponi per la serie" })).toBeTruthy();
    expect(scritture(s)[0]!.dove).toBe(`/request-transfers/${TRS}/claim`);
  });

  test("dettaglio di una richiesta in arrivo: tutto fermo finche non la si prende in carico", async () => {
    await apri({ inArrivo: true });
    expect(screen.queryByRole("button", { name: /Cerca slot|Proponi|Riesamina|Annulla|Sposta|Cambia da|Termina|Trasferisci|Salva/ })).toBeNull();
    clic("Prendi in carico");
    expect(await screen.findByText("Fatto: richiesta presa in carico. Ora la puoi pianificare.")).toBeTruthy();
    expect(await screen.findByRole("button", { name: /^Cerca slot per il 21/ })).toBeTruthy();
  });

  test("cedute: sola lettura; presa da un collega: lo dice e rilegge", async () => {
    const s = monta({ inArrivo: true, forza: { [`POST ${S}/request-transfers/${TRS}/claim`]: () => problema(409, "trasferimento_gia_preso") } });
    fireEvent.click(await screen.findByRole("button", { name: "Richieste passate fra sedi" }));
    fireEvent.click(await screen.findByRole("button", { name: /^Prendi in carico/ }));
    expect(await screen.findByText(/risulta già presa in carico/)).toBeTruthy();
    expect(s.chiamate.filter((c) => c.percorso.endsWith("/request-transfers"))).toHaveLength(2);
    scrivi("Quali vedere", "out");
    expect(await screen.findByRole("table", { name: /Richieste cedute/ })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Prendi|^Apri/ })).toBeNull();
  });
});

describe("risposte perse e comandi in corso", () => {
  const mercoledi = async () => {
    clic(/^Sposta l'occorrenza del 23\/12\/2026/);
    scrivi("Nuova data", "2026-12-24");
    clic("Calcola l'anteprima");
    fireEvent.click(await screen.findByRole("button", { name: "Conferma lo spostamento" }));
  };

  test("ricorrenza: dopo un silenzio un 422 «nessuna variazione» non dice che nulla e cambiato; un 503 resta incerto", async () => {
    const risposte = [() => { throw new TypeError("rete"); }, () => problema(503, "non_disponibile"), () => problema(422, "richiesta_non_valida")];
    const s = await apri({ forza: { [`POST ${S}/recurrences/${RIC}/apply-change`]: () => risposte.shift()!() } });
    await mercoledi();
    expect(await screen.findByText(/Non sappiamo se il comando è arrivato/)).toBeTruthy();
    clic("Conferma lo spostamento");
    await waitFor(() => expect(risposte).toHaveLength(1));
    expect(await screen.findByText(/Non sappiamo se il comando è arrivato/)).toBeTruthy();
    clic("Conferma lo spostamento");
    expect(await screen.findByText(/il primo comando potrebbe essere già arrivato/)).toBeTruthy();
    expect(screen.queryByText(/Nulla è/)).toBeNull();
    expect(scritture(s).filter((c) => c.dove.endsWith("/apply-change"))).toHaveLength(3);
  });

  test("durante un comando gli altri pannelli non si aprono; dopo, le proposte vecchie spariscono", async () => {
    let libera: (r: Response) => void = () => undefined;
    const attesa = new Promise<Response>((r) => { libera = r; });
    await apri({ forza: { [`POST ${S}/recurrences/${RIC}/apply-change`]: () => attesa as unknown as Response } });
    clic(/^Cerca slot per il 23\/12\/2026/);
    await screen.findByRole("heading", { name: /^Risultato della ricerca/ });
    await mercoledi();
    await waitFor(() => expect((screen.getByRole("button", { name: /^Termina la ricorrenza/ }) as HTMLButtonElement).disabled).toBe(true));
    for (const n of [/^Annulla l'occorrenza del 21/, /^Sposta l'occorrenza del 21/, "Trasferisci a un'altra sede", "Salva priorità e scadenza"]) expect((screen.getByRole("button", { name: n }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.queryByText(/^Fatto/)).toBeNull();
    libera(json(200, { recurrence_id: RIC, request_id: R2, request_state: "da_pianificare", added: 0, cancelled: 0, cancelled_visits: 0 }));
    expect(await screen.findByText("Fatto: occorrenza spostata. Le altre non sono cambiate.")).toBeTruthy();
    expect(screen.queryByRole("heading", { name: /^Risultato della ricerca/ })).toBeNull();
    expect((screen.getByRole("button", { name: /^Termina la ricorrenza/ }) as HTMLButtonElement).disabled).toBe(false);
  });

  test("trasferimento arrivato ma senza risposta: chiudendo, i dati della richiesta non restano a video", async () => {
    const s = await apri({ forza: { [`POST ${S}/requests/${R2}/transfer`]: () => { throw new TypeError("rete"); } } });
    clic("Trasferisci a un'altra sede");
    fireEvent.change(await screen.findByLabelText("Sede di destinazione"), { target: { value: sedeB.id } });
    scrivi("Motivo del trasferimento", "altro");
    clic("Conferma il trasferimento");
    await screen.findByText(/Non sappiamo se il comando è arrivato/);
    s.richieste.splice(s.richieste.findIndex((x) => x.id === R2), 1); // era arrivato
    clic("Chiudi senza trasferire");
    expect(await screen.findByText(/la richiesta non è più in questa sede/)).toBeTruthy();
    expect(screen.queryByText(/Marco Verdi/)).toBeNull();
    expect(screen.queryByRole("button", { name: /Cerca slot|Trasferisci/ })).toBeNull();
  });

  test("presa in carico senza risposta: si rilegge e si dice com'e andata", async () => {
    const s = await apri({ inArrivo: true, forza: { [`POST ${S}/request-transfers/${TRS}/claim`]: () => { s.richieste.find((x) => x.id === R2)!.pending_transfer_id = null; throw new TypeError("rete"); } } });
    clic("Prendi in carico");
    expect(await screen.findByText(/risulta presa in carico: ora si può pianificare/)).toBeTruthy();
    expect(await screen.findByRole("button", { name: "Proponi per la serie" })).toBeTruthy();
  });

  test("«Aggiorna le occorrenze» chiude il pannello di annullamento con la versione vecchia", async () => {
    await apri();
    clic(/^Annulla l'occorrenza del 21\/12\/2026/);
    clic("Aggiorna le occorrenze");
    expect(screen.queryByRole("heading", { name: /^Annulla l'occorrenza/ })).toBeNull();
  });
});
