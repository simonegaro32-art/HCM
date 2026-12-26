import { describe, expect, it, vi } from "vitest";

import {
  ATTESA_MS, chiaveInvio, dividiAzioni, filtra, fineConcordata, giaRegistrata, giorniVista, leggiAgenda, leggiVisita, linkNavigazione, linkTelefono, mancanza, MOTIVI, orario, periodo, previsto,
  prossima, registra, sposta, testoEsito, testoEvento, validaAgenda, validaVisita, type Visita, type VoceAgenda,
} from "../src/agenda/agenda-pura";
import { giornoLungo, giornoSettimana, lunedi, meseLungo, oggiIn, ora, piuGiorni, piuMesi } from "../src/agenda/date-pura";

const base = {
  id: "v1", site_id: "s1", site_name: "Sede sintetica", timezone: "Europe/Rome", service_date: "2027-01-12",
  agreed_start: "2027-01-12T08:00:00Z", expected_start: "2027-01-12T08:00:00Z", delay: null, duration_s: 1800,
  patient_name: "Nicolò Finto", service_name: "Prelievo", priority: "ordinaria" as const, operators: [{ id: "o1", name: "Ada Finta" }],
  vehicle: { id: "m1", code: "V1" }, execution_state: "da_eseguire" as const, execution: null, version: 3,
};
const voce = (x: Partial<VoceAgenda> = {}): VoceAgenda => ({ ...base, address: "Via Prova 1", city: "Città Finta", ...x });
const visita = (x: Partial<Visita> = {}): Visita => ({
  ...base, confirmation_state: "confermata", execution_events: [], actions: ["arrivo", "non_eseguita"], actions_from: "2027-01-12T07:30:00Z", equipment: ["Borsa"],
  address: { street: "Via Prova", civic: "1/A", city: "Città Finta", postal_code: "00100", floor: null, lift: null, parking: null, intercom: null, access_notes: null, contact_name: null, contact_phone: null },
  ...x,
});
const risposta = (stato: number, corpo: unknown) => ({ ok: stato >= 200 && stato < 300, status: stato, json: async () => corpo }) as Response;

describe("date dell'agenda", () => {
  it("il giorno e l'ora sono quelli della sede, anche a cavallo della mezzanotte e del cambio d'ora", () => {
    expect(oggiIn("Europe/Rome", Date.parse("2027-01-11T23:30:00Z"))).toBe("2027-01-12");
    expect(ora("2027-01-11T23:05:00Z", "Europe/Rome")).toBe("00:05");
    expect(ora("2027-07-01T08:00:00Z", "Europe/Rome")).toBe("10:00");
    expect(piuGiorni("2027-03-27", 2)).toBe("2027-03-29"); // in mezzo cambia l'ora legale
  });
  it("settimana dal lunedì, mesi e testi", () => {
    expect(giornoSettimana("2027-01-11")).toBe(0);
    expect(lunedi("2027-01-17")).toBe("2027-01-11");
    expect(piuMesi("2027-01-31", 1)).toBe("2027-02-01");
    expect(piuMesi("2027-01-31", -1)).toBe("2026-12-01");
    expect(giornoLungo("2027-01-12")).toBe("martedì 12 gennaio");
    expect(meseLungo("2027-01-12")).toBe("gennaio 2027");
  });
});

describe("viste e periodo (W-APP-003)", () => {
  it("il mese sono 42 giorni da lunedì, la settimana 7", () => {
    expect(giorniVista("mese", "2027-01-12")).toHaveLength(42);
    expect(giorniVista("mese", "2027-01-12")[0]).toBe("2026-12-28");
    expect(giorniVista("settimana", "2027-01-12")).toEqual(["2027-01-11", "2027-01-12", "2027-01-13", "2027-01-14", "2027-01-15", "2027-01-16", "2027-01-17"]);
  });
  it("il periodo resta nei limiti del server; oggi legge anche ieri, per le visite ancora aperte, e i giorni dopo", () => {
    expect(periodo("giorno", "2027-01-12", "2027-01-12")).toEqual({ da: "2027-01-11", a: "2027-01-19" });
    expect(periodo("giorno", "2027-01-13", "2027-01-12")).toEqual({ da: "2027-01-13", a: "2027-01-13" });
    expect(periodo("mese", "2026-12-20", "2027-01-12")).toEqual({ da: "2026-12-12", a: "2027-01-10" });
    expect(periodo("mese", "2027-04-20", "2027-01-12")?.a).toBe("2027-04-12");
    expect(periodo("giorno", "2027-06-01", "2027-01-12")).toBeUndefined();
  });
  it("prima e dopo", () => {
    expect(sposta("giorno", "2027-01-12", 1)).toBe("2027-01-13");
    expect(sposta("settimana", "2027-01-12", -1)).toBe("2027-01-05");
    expect(sposta("mese", "2027-01-31", 1)).toBe("2027-02-01");
  });
  it("la ricerca ignora accenti e maiuscole, il filtro separa da fare e concluse", () => {
    const voci = [voce(), voce({ id: "v2", patient_name: null, service_name: "Medicazione", execution_state: "completata" })];
    expect(filtra(voci, "nicolo PRELIEVO", "tutte").map((v) => v.id)).toEqual(["v1"]);
    expect(filtra(voci, "completata", "tutte").map((v) => v.id)).toEqual(["v2"]);
    expect(filtra(voci, "", "da_fare").map((v) => v.id)).toEqual(["v1"]);
    expect(filtra(voci, "", "concluse").map((v) => v.id)).toEqual(["v2"]);
    expect(filtra(voci, "nessuno", "tutte")).toEqual([]);
  });
  it("la prossima è quella aperta, poi la prima ancora da fare", () => {
    const adesso = Date.parse("2027-01-12T09:00:00Z");
    const fatta = voce({ id: "a", execution_state: "completata" });
    const daFare = voce({ id: "b" });
    const inCorso = voce({ id: "c", execution_state: "in_corso" });
    expect(prossima([fatta, daFare, inCorso], adesso, "2027-01-12")?.id).toBe("c");
    expect(prossima([fatta, daFare], adesso, "2027-01-12")?.id).toBe("b");
    const ieri = { service_date: "2027-01-11", agreed_start: "2027-01-11T08:00:00Z" };
    expect(prossima([voce({ id: "i", ...ieri }), daFare], adesso, "2027-01-12")?.id).toBe("b");
    expect(prossima([voce({ id: "i", ...ieri, execution_state: "arrivata" }), daFare], adesso, "2027-01-12")?.id).toBe("i");
    // alle 00:05 quella delle 23:45 di ieri è ancora la prossima, quella delle 20:00 no
    const notte = Date.parse("2027-01-11T23:05:00Z");
    const tardi = voce({ id: "t", ...ieri, agreed_start: "2027-01-11T22:45:00Z" });
    expect(prossima([voce({ id: "s", ...ieri, agreed_start: "2027-01-11T19:00:00Z" }), tardi, daFare], notte, "2027-01-12")?.id).toBe("t");
    expect(prossima([fatta], adesso, "2027-01-12")).toBeUndefined();
    expect(prossima([daFare], fineConcordata(daFare) + 13 * 3_600_000, "2027-01-12")).toBeUndefined();
  });
  it("orario concordato e orario previsto restano distinti (CA-SCH-003)", () => {
    expect(orario(voce())).toBe("09:00–09:30");
    expect(previsto(voce())).toBeUndefined();
    expect(previsto(voce({ delay: { expected_start: "2027-01-12T08:20:00Z", expected_end: "2027-01-12T08:50:00Z", state: "assorbito" } }))).toBe("2027-01-12T08:20:00Z");
  });
});

describe("letture", () => {
  const agenda = { items: [voce()], truncated: false, as_of: "2027-01-12T07:00:00Z" };
  it("chiede il periodo e accetta solo la forma attesa", async () => {
    const urls: string[] = [];
    const e = await leggiAgenda(async (u) => (urls.push(u), risposta(200, agenda)), "http://x", "2027-01-11", "2027-01-17");
    expect(urls).toEqual(["http://x/api/v1/me/agenda?from=2027-01-11&to=2027-01-17"]);
    expect(e.tipo).toBe("ok");
    expect(validaAgenda({ ...agenda, items: [{ ...voce(), execution_state: "boh" }] })).toBeNull();
    expect(validaAgenda({ ...agenda, items: [{ ...voce(), agreed_start: "domani" }] })).toBeNull();
    expect(validaAgenda({ items: [] })).toBeNull();
    expect(validaVisita({ ...visita(), actions: ["cancella"] })).toBeNull();
    expect(validaVisita(visita())).not.toBeNull();
  });
  it("rete assente, permesso tolto e risposta illeggibile sono tre cose diverse", async () => {
    expect(await leggiVisita(async () => Promise.reject(new Error("rete")), "http://x", "v1")).toEqual({ tipo: "rete" });
    expect(await leggiVisita(async () => risposta(403, {}), "http://x", "v1")).toEqual({ tipo: "errore", stato: 403 });
    expect(await leggiVisita(async () => risposta(200, "ciao"), "http://x", "v1")).toEqual({ tipo: "errore", stato: 200 });
  });
});

describe("registrazione (W-OPS-005, W-OPS-006, W-HUB-023)", () => {
  it("manda azione, versione vista e id dell'invio, senza orario del telefono", async () => {
    let corpo: unknown;
    let url = "";
    const dopo = visita({ execution_state: "arrivata", actions: ["inizio", "non_eseguita"] });
    const e = await registra(async (u, i) => ((url = u), (corpo = JSON.parse(String(i?.body))), risposta(200, { event_id: "e", repeated: false, visit: dopo })), "http://x", visita(), { azione: "arrivo", nota: "  " }, "id-1");
    expect(url).toBe("http://x/api/v1/me/visits/v1/events");
    expect(corpo).toEqual({ action: "arrivo", observed_version: 3, client_event_id: "id-1" });
    expect(e).toEqual({ tipo: "ok", visita: dopo });
  });
  it("il rifiuto porta il codice del server; senza risposta si dice che non si sa", async () => {
    const rifiuto = await registra(async () => risposta(409, { code: "altra_visita_aperta" }), "http://x", visita(), { azione: "arrivo" }, "i");
    expect(rifiuto).toEqual({ tipo: "rifiutata", codice: "altra_visita_aperta" });
    const rete = await registra(async () => Promise.reject(new Error("rete")), "http://x", visita(), { azione: "arrivo" }, "i");
    expect(rete).toEqual({ tipo: "rete" });
    expect(testoEsito({ tipo: "rete" })).toContain("non so se la registrazione è arrivata");
    const testi = ["azione_non_ammessa", "visita_cambiata", "giro_non_partito", "registrazione_scaduta", "altra_visita_aperta", "da_rileggere", "ignoto"].map((codice) => testoEsito({ tipo: "rifiutata", codice }));
    expect(new Set(testi).size).toBe(testi.length);
  });
  it("se la risposta si perde, la rilettura dice se l'azione era arrivata", () => {
    const e = { id: "e1", event_type: "arrivo" as const, occurred_at: "2027-01-12T08:00:00Z", operator_name: "Ada Finta", reason_code: null, note: null };
    expect(giaRegistrata(visita(), visita({ execution_events: [e] }), "arrivo")).toBe(true);
    expect(giaRegistrata(visita(), visita(), "arrivo")).toBe(false);
    expect(giaRegistrata(visita({ execution_events: [e] }), visita({ execution_events: [e] }), "arrivo")).toBe(false);
  });
  it("una rete che non risponde mai si ferma dopo l'attesa massima", async () => {
    vi.useFakeTimers();
    const e = registra((_u, i) => new Promise((_ok, no) => i?.signal?.addEventListener("abort", () => no(new Error("fermata")))), "http://x", visita(), { azione: "arrivo" }, "i");
    await vi.advanceTimersByTimeAsync(ATTESA_MS);
    expect(await e).toEqual({ tipo: "rete" });
    vi.useRealTimers();
  });
  it("riuscita ma illeggibile: si rilegge, non si dice fallita", async () => {
    expect(await registra(async () => risposta(200, null), "http://x", visita(), { azione: "fine" }, "i")).toEqual({ tipo: "rifiutata", codice: "da_rileggere" });
  });
  it("lo stesso contenuto ha la stessa chiave, un contenuto diverso no", () => {
    const k = chiaveInvio(visita(), { azione: "non_eseguita", motivo: "altro", nota: " x " });
    expect(chiaveInvio(visita(), { azione: "non_eseguita", motivo: "altro", nota: "x" })).toBe(k);
    expect(chiaveInvio(visita(), { azione: "non_eseguita", motivo: "paziente_assente", nota: "x" })).not.toBe(k);
    expect(chiaveInvio(visita({ version: 4 }), { azione: "non_eseguita", motivo: "altro", nota: "x" })).not.toBe(k);
  });
  it("il motivo serve per non eseguita e interruzione; la nota solo per interruzione con «altro»", () => {
    expect(mancanza({ azione: "arrivo" })).toBeNull();
    expect(mancanza({ azione: "non_eseguita" })).toBe("Scegli il motivo.");
    expect(mancanza({ azione: "non_eseguita", motivo: "altro" })).toBeNull();
    expect(mancanza({ azione: "interruzione", motivo: "altro", nota: " " })).toContain("Scrivi");
    expect(mancanza({ azione: "interruzione", motivo: "altro", nota: "caldaia rotta" })).toBeNull();
    expect(MOTIVI.interruzione).not.toContain("paziente_assente");
  });
  it("una sola azione principale, le altre a parte", () => {
    expect(dividiAzioni(["arrivo", "non_eseguita"])).toEqual({ principale: "arrivo", altre: ["non_eseguita"] });
    expect(dividiAzioni(["fine", "interruzione"])).toEqual({ principale: "fine", altre: ["interruzione"] });
    expect(dividiAzioni([])).toEqual({ principale: undefined, altre: [] });
  });
  it("l'evento dice che cosa, quando, chi e perché", () => {
    expect(testoEvento({ id: "e", event_type: "non_eseguita", occurred_at: "2027-01-12T08:05:00Z", operator_name: "Ada Finta", reason_code: "paziente_assente", note: null }, "Europe/Rome")).toBe(
      "Non eseguita alle 09:05, registrato da Ada Finta. Il paziente non c'è",
    );
  });
});

describe("collegamenti fuori dall'app (W-OPS-013)", () => {
  it("a Google Maps va solo l'indirizzo, mai il nome del paziente o la prestazione", () => {
    const url = linkNavigazione(visita().address);
    expect(url).toBe("https://www.google.com/maps/dir/?api=1&destination=Via%20Prova%201%2FA%2C%2000100%20Citt%C3%A0%20Finta");
    expect(url).not.toMatch(/Finto|Prelievo|v1/);
  });
  it("il telefono si compone solo se è un numero", () => {
    expect(linkTelefono("+39 06 123-456")).toBe("tel:+3906123456");
    expect(linkTelefono("chiedere in portineria")).toBeUndefined();
    expect(linkTelefono(null)).toBeUndefined();
  });
});
