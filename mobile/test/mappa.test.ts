/**
 * Mappa del giorno (W-APP-004), arrivo suggerito (W-OPS-011) e correzione dell'indirizzo (W-OPS-012). Dati sintetici.
 */
import { describe, expect, it } from "vitest";

import { linkNavigazione, validaAgenda, type Correzione, type Giro, type Indirizzo, type Visita } from "../src/agenda/agenda-pura";
import { bozzaDa, contenutoCorrezione, correzioneDa, leggiPunto, preparaProposta, testoCorrezione } from "../src/domicilio/domicilio-pura";
import { disegna, distanzaM, giornata, puntoVisita, riepilogo, testoDistanza, testoDurata, testoTratto, vicina, VICINO_M } from "../src/mappa/mappa-pura";

const A = { x: 9.19, y: 45.46 };
const T = Date.parse("2027-01-12T08:00:00Z");
const indirizzo: Indirizzo = { street: "Via Prova", civic: "1", city: "Città Finta", postal_code: "00100", floor: null, lift: null, parking: null, intercom: null, access_notes: null, contact_name: null, contact_phone: null };
const visita = (id: string, x: Partial<Visita> = {}): Visita => ({
  id, site_id: "s1", site_name: "Sede", timezone: "Europe/Rome", service_date: "2027-01-12", agreed_start: "2027-01-12T08:00:00Z", expected_start: "2027-01-12T08:00:00Z", delay: null, duration_s: 1800, patient_name: "Finto", service_name: "Prelievo",
  priority: "ordinaria", operators: [], vehicle: null, execution_state: "da_eseguire", execution: null, revision: "r1", modified: false, version: 1, confirmation_state: "confermata", execution_events: [],
  actions_from: "2027-01-12T07:30:00Z", actions_until: "2027-01-12T22:00:00Z", agreement_revision: 1, equipment: [], address: indirizzo, coordinates: A, address_proposal: null, ...x,
});
const giro = (id: string, partenza: string, ...stops: Giro["stops"]): Giro => ({ id, site_id: "s1", timezone: "Europe/Rome", site_coordinates: A, departure: partenza, planned_return: "2027-01-12T10:00:00Z", expected_return: "2027-01-12T10:00:00Z", stops, return_travel_s: 600, return_distance_m: 1000 });
const tratto = (visit_id: string, distance_m: number | null = 2000) => ({ visit_id, travel_s: 900, distance_m });
const correzione = (x: Partial<Correzione> = {}): Correzione => ({ street: null, civic: null, city: null, coordinates: null, state: "in_attesa", ...x });

describe("la giornata sulla mappa", () => {
  it("numeri e ordine sono quelli della sede, giro per giro; in fondo le visite senza giro", () => {
    const g = giornata([giro("g2", "2027-01-12T13:00:00Z", tratto("d")), giro("g1", "2027-01-12T07:30:00Z", tratto("b"), tratto("a"), tratto("altrui"))], [visita("a"), visita("b", { agreed_start: "2027-01-12T09:00:00Z" }), visita("c"), visita("d")]);
    expect(g.map((x) => [x.giro?.id ?? null, ...x.tappe.map((t) => `${t.n}${t.visita.id}`)])).toEqual([["g1", "1b", "2a"], ["g2", "3d"], [null, "4c"]]);
  });
  it("il giro di un altro giorno non compare", () => expect(giornata([giro("g1", "2027-01-13T07:30:00Z", tratto("z"))], [])).toEqual([]));
  it("il riepilogo conta anche il ritorno; se di un tratto non si sa la distanza non la inventa", () => {
    const di = (...t: Giro["stops"]) => riepilogo(giornata([giro("g1", "2027-01-12T07:30:00Z", ...t)], [visita("a"), visita("b")]));
    expect(di(tratto("a"), tratto("b"))).toEqual({ secondi: 2400, metri: 5000 });
    expect(di(tratto("a"), tratto("b", null))).toEqual({ secondi: 2400, metri: null });
    expect(riepilogo(giornata([], [visita("a")]))).toBeNull();
  });
  it("testi", () => {
    expect([testoDurata(20), testoDurata(2400), testoDurata(3600), testoDurata(5400)]).toEqual(["1 min", "40 min", "1 h", "1 h 30 min"]);
    expect([testoDistanza(4), testoDistanza(126), testoDistanza(1360)]).toEqual(["10 m", "130 m", "1,4 km"]);
    expect(testoTratto({ travel_s: 0, distance_m: 0 })).toBe("Stesso posto della tappa prima");
    expect(testoTratto({ travel_s: 900, distance_m: null })).toBe("Circa 15 min di strada");
  });
  it("il disegno sta nel foglio, con il nord in alto, e non divide per zero", () => {
    expect(disegna([], 320, 300, 32)).toBeNull();
    expect(disegna([A], 0, 300, 32)).toBeNull(); // prima che lo schermo dica quanto è largo
    expect(disegna([A], 320, 300, 32)!.dove(A)).toEqual({ x: 160, y: 150 });
    const B = { x: 9.3, y: 45.5 };
    const d = disegna([A, B], 320, 300, 32)!;
    for (const p of [d.dove(A), d.dove(B)]) expect(p.x >= 31.9 && p.x <= 288.1 && p.y >= 31.9 && p.y <= 268.1).toBe(true);
    expect(d.dove(B).y).toBeLessThan(d.dove(A).y);
    // la barra vale quello che c'è scritto
    const [a, b] = [d.dove(A), d.dove(B)];
    expect((Math.hypot(b.x - a.x, b.y - a.y) / d.scala.lunga) * Number.parseFloat(d.scala.testo) * 1000 / distanzaM(A, B)).toBeCloseTo(1, 1);
  });
  it("una copia di una versione vecchia, senza mappa, resta leggibile; una forma sbagliata no", () => {
    const voce = { ...visita("a"), address: "Via Prova 1", city: "Città Finta" };
    const { coordinates: _c, address_proposal: _p, ...vecchia } = voce;
    const corpo = (items: unknown[], x: object = {}) => ({ items, truncated: false, as_of: "2027-01-12T08:00:00Z", ...x });
    expect(validaAgenda(corpo([vecchia]))).not.toBeNull();
    expect(validaAgenda(corpo([voce], { routes: [giro("g1", "2027-01-12T07:30:00Z", tratto("a"))] }))).not.toBeNull();
    expect(validaAgenda(corpo([voce], { routes: [{ ...giro("g1", "2027-01-12T07:30:00Z"), stops: [{}] }] }))).toBeNull();
    expect(validaAgenda(corpo([{ ...voce, coordinates: { x: "9", y: 45 } }]))).toBeNull();
    expect(validaAgenda(corpo([{ ...voce, address_proposal: { state: "boh" } }]))).toBeNull();
  });
});

describe("arrivo suggerito (CA-OPS-011-01)", () => {
  const passi = (m: number) => ({ x: A.x, y: A.y + m / 111_195 });
  it("vicino suggerisce la visita, lontano no; senza posizione non dice nulla", () => {
    expect(vicina([visita("a")], passi(VICINO_M - 5), T)?.id).toBe("a");
    expect(vicina([visita("a")], passi(VICINO_M + 5), T)).toBeUndefined();
    expect(vicina([visita("a")], null, T)).toBeUndefined();
  });
  it("solo se l'arrivo si può registrare davvero", () => {
    expect(vicina([visita("a", { execution_state: "arrivata" })], A, T)).toBeUndefined();
    expect(vicina([visita("a", { confirmation_state: "annullata" })], A, T)).toBeUndefined();
    expect(vicina([visita("a", { assignment_execution_state: "in_attesa_comunicazione" })], A, T)).toBeUndefined();
    expect(vicina([visita("a")], A, Date.parse("2027-01-12T07:00:00Z"))).toBeUndefined(); // il giro non è partito
  });
  it("fra due vicine vince la più vicina, poi la prima in orario", () => {
    expect(vicina([visita("a", { coordinates: passi(60) }), visita("b", { coordinates: passi(20) })], A, T)?.id).toBe("b");
    expect(vicina([visita("a", { agreed_start: "2027-01-12T09:00:00Z" }), visita("b")], A, T)?.id).toBe("b");
  });
  it("vale il punto corretto; con un altro indirizzo senza punto non si indovina", () => {
    const B = { x: 9.3, y: 45.5 };
    expect(vicina([visita("a", { address_proposal: correzione({ coordinates: B }) })], B, T)?.id).toBe("a");
    expect(vicina([visita("a", { address_proposal: correzione({ coordinates: B }) })], A, T)).toBeUndefined();
    expect(puntoVisita(visita("a", { address_proposal: correzione({ street: "Via Nuova", civic: "2", city: "Città Finta" }) }))).toBeNull();
    expect(vicina([visita("a", { coordinates: null })], A, T)).toBeUndefined();
  });
});

describe("correzione dell'indirizzo (W-OPS-012)", () => {
  it("legge il punto come lo copia Google Maps, anche con le virgole italiane", () => {
    for (const t of ["45.4642, 9.19", "45.4642,9.19", "(45.4642, 9.19)", "45,4642 9,19", "45,4642; 9,19", " 45.4642 9.19 "]) expect(leggiPunto(t), t).toEqual({ x: 9.19, y: 45.4642 });
    expect(leggiPunto("-33.9, -151.2")).toEqual({ x: -151.2, y: -33.9 });
    for (const t of ["", "Via Prova", "45.4642", "95.1, 9.1", "45.1, 200", "45,4642,9,19"]) expect(leggiPunto(t), t).toBeNull();
  });
  it("si manda solo ciò che cambia, e serve almeno una cosa", () => {
    const b = bozzaDa(indirizzo, null);
    expect(preparaProposta(b, indirizzo, A)).toEqual({ manca: expect.stringContaining("uguale") });
    expect(preparaProposta({ ...b, street: "  " }, indirizzo, A)).toEqual({ manca: expect.stringContaining("Servono via") });
    expect(preparaProposta({ ...b, punto: "qui" }, indirizzo, A)).toEqual({ manca: expect.stringContaining("non si legge") });
    expect(preparaProposta({ ...b, punto: "9.19, 45.4642" }, indirizzo, A)).toEqual({ manca: expect.stringContaining("prima il numero nord") });
    const soloPunto = preparaProposta({ ...b, punto: "45.47, 9.2", nota: " dietro  il cancello " }, indirizzo, A);
    expect("proposta" in soloPunto && contenutoCorrezione(soloPunto.proposta)).toEqual({ east: "9.200000", north: "45.470000", source: "segno", note: "dietro il cancello" });
    const testo = preparaProposta({ ...b, civic: "10 " }, indirizzo, A);
    expect("proposta" in testo && contenutoCorrezione(testo.proposta)).toEqual({ street: "Via Prova", civic: "10", city: "Città Finta", postal_code: "00100" });
    // un'altra città con il CAP lasciato com'era: il CAP non si manda
    const altrove = preparaProposta({ ...b, city: "Altra Città" }, indirizzo, A);
    expect("proposta" in altrove && contenutoCorrezione(altrove.proposta)).toEqual({ street: "Via Prova", civic: indirizzo.civic, city: "Altra Città" });
    // correggere di nuovo non perde il punto già segnalato, finché la sede non ha deciso
    const prima = correzioneDa({ east: "9.2", north: "45.47", source: "segno" });
    expect(bozzaDa(indirizzo, prima).punto).toBe("45.470000, 9.200000");
    expect(bozzaDa(indirizzo, { ...prima, state: "approvata" }).punto).toBe("");
    expect(bozzaDa(indirizzo, correzioneDa({ street: "Via Nuova", civic: "2", city: "Città Finta", postal_code: "00200" })).postal_code).toBe("00200");
  });
  it("la navigazione va subito al posto corretto, senza mai il nome del paziente", () => {
    const dove = (c: Correzione | null) => decodeURIComponent(new URL(linkNavigazione(indirizzo, c)).searchParams.get("destination")!);
    expect(dove(null)).toBe("Via Prova 1, 00100 Città Finta");
    expect(dove(correzioneDa({ street: "Via Nuova", civic: "2", city: "Altra Città" }))).toBe("Via Nuova 2, Altra Città");
    expect(dove(correzioneDa({ street: "Via Nuova", civic: "2", city: "Altra Città", east: "9.2", north: "45.47", source: "segno" }))).toBe("45.47,9.2");
  });
  it("dice se è da controllare o già corretto", () => {
    expect(testoCorrezione(correzione({ coordinates: A }))).toContain("un punto diverso sulla mappa. La sede deve ancora");
    expect(testoCorrezione(correzione({ street: "Via Nuova", civic: "2", city: "Altra", state: "approvata" }))).toBe("La sede ha corretto l'indirizzo del paziente: Via Nuova 2, Altra.");
  });
});
