import { describe, expect, it, vi } from "vitest";

import {
  azioniAmmesse, dividiAzioni, filtra, fineConcordata, giorniVista, leggiAgenda, leggiVisita, linkNavigazione, linkTelefono, mancanza, MOTIVI, orario, periodo, previsto, prossima, rientroPossibile, sposta,
  statoDopo, testoEvento, testoFatto, testoRespinta, validaAgenda, validaVisita, type StatoEsecuzione, type Visita, type VoceAgenda, cambiataDopo, ferma,
} from "../src/agenda/agenda-pura";
import { ATTESA_MS } from "../src/rete-pura";
import { giornoLungo, giornoSettimana, lunedi, meseLungo, oggiIn, ora, piuGiorni, piuMesi } from "../src/agenda/date-pura";

const base = {
  id: "v1", site_id: "s1", site_name: "Sede sintetica", timezone: "Europe/Rome", service_date: "2027-01-12",
  agreed_start: "2027-01-12T08:00:00Z", expected_start: "2027-01-12T08:00:00Z", delay: null, duration_s: 1800,
  patient_name: "Nicolò Finto", service_name: "Prelievo", priority: "ordinaria" as const, operators: [{ id: "o1", name: "Ada Finta" }],
  vehicle: { id: "m1", code: "V1" }, execution_state: "da_eseguire" as const, execution: null, revision: "r1", modified: false, version: 3,
};
const voce = (x: Partial<VoceAgenda> = {}): VoceAgenda => ({ ...base, address: "Via Prova 1", city: "Città Finta", ...x });
const visita = (x: Partial<Visita> = {}): Visita => ({
  ...base, confirmation_state: "confermata", execution_events: [], actions_from: "2027-01-12T07:30:00Z", actions_until: "2027-01-12T22:00:00Z", agreement_revision: 1, equipment: ["Borsa"],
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
  it("il consiglio di rientrare in sede c'è solo prima di cominciare (W-OPS-002)", () => {
    const delay = { expected_start: "2027-01-12T08:00:00Z", expected_end: "2027-01-12T08:30:00Z", state: "assorbito" as const, return_to_site_possible: true };
    expect(rientroPossibile(voce({ delay }))).toBe(true);
    expect(previsto(voce({ delay }))).toBeUndefined();
    expect(rientroPossibile(voce({ delay, execution_state: "arrivata" }))).toBe(false);
    expect(rientroPossibile(voce({ delay: { ...delay, return_to_site_possible: false } }))).toBe(false);
    expect(rientroPossibile(voce())).toBe(false);
  });
  it("istruzioni della sede: testo, nessuna, o copia salvata da una versione vecchia (W-HUB-020)", () => {
    expect(validaVisita(visita({ instructions: "Suonare due volte" }))?.instructions).toBe("Suonare due volte");
    expect(validaVisita(visita({ instructions: null }))).not.toBeNull();
    expect(validaVisita(visita())).not.toBeNull();
    expect(validaVisita({ ...visita(), instructions: 3 })).toBeNull();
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
    expect(validaVisita({ ...visita(), actions_until: "domani" })).toBeNull();
    expect(validaVisita({ ...visita(), revision: undefined })).toBeNull();
    expect(validaVisita(visita())).not.toBeNull();
    // un blocco che questa versione non conosce non diventa «si può cominciare»
    expect(validaAgenda({ ...agenda, items: [{ ...voce(), assignment_execution_state: "boh" }] })).toBeNull();
    expect(validaAgenda({ ...agenda, items: [voce({ assignment_execution_state: "in_attesa_comunicazione" })] })).not.toBeNull();
  });
  it("solo chi conserva la risposta dice che cosa ha già (DEC-160)", async () => {
    const urls: string[] = [];
    const f = async (u: string) => (urls.push(u), risposta(200, agenda));
    await leggiAgenda(f, "http://x", "2027-01-11", "2027-01-17", { noto: null });
    await leggiAgenda(f, "http://x", "2027-01-11", "2027-01-17", { noto: "2027-01-12T08:00:00.123456+01:00" });
    expect(urls.map((u) => u.split("&to=2027-01-17")[1])).toEqual(["&keep=true", "&keep=true&known_as_of=2027-01-12T08%3A00%3A00.123456%2B01%3A00"]);
  });
  it("rete assente, permesso tolto e risposta illeggibile sono tre cose diverse", async () => {
    expect(await leggiVisita(async () => Promise.reject(new Error("rete")), "http://x", "v1")).toEqual({ tipo: "rete" });
    expect(await leggiVisita(async () => risposta(403, {}), "http://x", "v1")).toEqual({ tipo: "errore", stato: 403 });
    expect(await leggiVisita(async () => risposta(200, "ciao"), "http://x", "v1")).toEqual({ tipo: "errore", stato: 200 });
  });
});

describe("che cosa ha deciso la sede (DEC-157…159)", () => {
  const vera = { arrived_at: "2027-01-12T08:00:00Z", started_at: "2027-01-12T08:05:00Z", ended_at: null, closed_at: null, reason_code: null, revision: 4, corrected: false, reopened_at: "2027-01-12T09:10:00Z" };
  it("squadra ferma: nessuna azione e si dice di chiamare la sede; una visita cominciata si finisce", () => {
    const adesso = Date.parse("2027-01-12T08:00:00Z");
    for (const s of ["in_attesa_comunicazione", "non_fattibile"] as const) {
      expect(azioniAmmesse(visita({ assignment_execution_state: s }), adesso)).toEqual([]);
      expect(ferma(voce({ assignment_execution_state: s }))).toMatch(/Chiama la sede/);
      expect(azioniAmmesse(visita({ assignment_execution_state: s, execution_state: "in_corso" }), adesso)).toEqual(["fine", "interruzione"]);
      expect(ferma(voce({ assignment_execution_state: s, execution_state: "in_corso" }))).toBeNull();
    }
    expect(ferma(voce())).toBeNull(); // copia di una versione vecchia
    expect(testoRespinta("assegnazione_non_eseguibile")).toMatch(/avvisare chi aveva la visita/);
  });
  it("riaperta e corretta si dicono a parole, con l'ora della sede", () => {
    expect(cambiataDopo(voce({ execution_state: "in_corso", execution: vera }))).toBe("La sede ha riaperto questa visita alle 10:10: quando finite, registrate di nuovo la fine.");
    expect(cambiataDopo(voce({ execution_state: "completata", execution: { ...vera, ended_at: "2027-01-12T09:30:00Z" } }))).toBeNull();
    expect(cambiataDopo(voce({ execution_state: "completata", execution: { ...vera, ended_at: "2027-01-12T09:30:00Z", corrected: true } }))).toBe("Orari corretti dalla sede: arrivo 09:00, inizio 09:05, fine 10:30.");
    const fine = { id: "e", event_type: "fine" as const, occurred_at: "2027-01-12T09:00:00Z", received_at: null, operator_name: "Ada Finta", reason_code: null, note: null };
    expect(testoEvento({ ...fine, invalidated: true }, "Europe/Rome")).toMatch(/Non vale più: la sede ha riaperto la visita$/);
    expect(testoEvento(fine, "Europe/Rome")).not.toMatch(/Non vale/);
  });
});

describe("registrazione (W-OPS-005, W-OPS-006, W-HUB-023)", () => {
  it("le azioni ammesse sono quelle del server: stato, partenza del giro, scadenza (backend esecuzione.py)", () => {
    const t = (iso: string) => Date.parse(iso);
    const dopo = (s: StatoEsecuzione, ora = "2027-01-12T08:00:00Z") => azioniAmmesse(visita({ execution_state: s }), t(ora));
    expect(dopo("da_eseguire")).toEqual(["arrivo", "non_eseguita"]);
    expect(dopo("arrivata")).toEqual(["inizio", "non_eseguita"]);
    expect(dopo("in_corso")).toEqual(["fine", "interruzione"]);
    for (const s of ["completata", "interrotta", "non_eseguita", "non_applicabile"] as const) expect(dopo(s)).toEqual([]);
    expect(dopo("da_eseguire", "2027-01-12T07:29:59Z")).toEqual([]);
    expect(dopo("da_eseguire", "2027-01-12T22:00:01Z")).toEqual([]);
    expect(dopo("in_corso", "2027-01-13T10:00:00Z")).toEqual(["fine", "interruzione"]); // una aperta si chiude sempre
    expect(azioniAmmesse(visita({ confirmation_state: "annullata" }), t("2027-01-12T08:00:00Z"))).toEqual([]);
    expect(azioniAmmesse(visita({ actions_until: null }), t("2027-01-12T08:00:00Z"))).toEqual([]);
    expect(statoDopo("da_eseguire", "fine")).toBeUndefined();
  });
  it("una rete che non risponde mai si ferma dopo l'attesa massima", async () => {
    vi.useFakeTimers();
    const e = leggiVisita((_u, i) => new Promise((_ok, no) => i?.signal?.addEventListener("abort", () => no(new Error("fermata")))), "http://x", "v1");
    await vi.advanceTimersByTimeAsync(ATTESA_MS);
    expect(await e).toEqual({ tipo: "rete" });
    vi.useRealTimers();
  });
  it("si dice che la sede lo vede solo quando l'ha ricevuto", () => {
    expect(testoFatto("arrivo", "inviata")).toBe("Fatto: arrivo registrato.");
    expect(testoFatto("arrivo", "in_attesa")).toContain("salvata sul telefono");
    expect(testoFatto("interruzione", "inviata")).toContain("La sede lo vede");
    expect(testoFatto("interruzione", "in_attesa")).not.toContain("lo vede");
    expect(testoFatto("interruzione", "in_corso")).toBe("Fatto: visita interrotta.");
  });
  it("ogni motivo di rifiuto ha il suo testo", () => {
    const codici = ["azione_non_ammessa", "visita_cambiata", "giro_non_partito", "registrazione_scaduta", "altra_visita_aperta", "non_assegnata", "ora_non_valida", "titolo_non_valido", "ignoto"];
    expect(new Set(codici.map(testoRespinta)).size).toBe(codici.length);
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
    expect(testoEvento({ id: "e", event_type: "non_eseguita", occurred_at: "2027-01-12T08:05:00Z", operator_name: "Ada Finta", reason_code: "paziente_assente", note: null, received_at: null }, "Europe/Rome")).toBe(
      "Non eseguita alle 09:05, registrato da Ada Finta. Il paziente non c'è",
    );
    expect(testoEvento({ id: "e", event_type: "arrivo", occurred_at: "2027-01-12T08:05:00Z", operator_name: "Ada Finta", reason_code: null, note: null, received_at: "2027-01-12T09:40:00Z" }, "Europe/Rome")).toBe(
      "Arrivo alle 09:05, registrato da Ada Finta senza rete, arrivato alla sede alle 10:40",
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
