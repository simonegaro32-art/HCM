/** Messaggi e annunci da leggere: l'app lo dice solo in turno (W-CHT-013, W-CHT-015; CA-CHT-013-01, CA-CHT-015-01; DEC-189). */
import { describe, expect, it } from "vitest";

import { testoNovita, validaAvvisi } from "../src/avvisi/avvisi-pura";
import type { Annuncio } from "../src/annunci/annunci-pura";
import { arrivatePrima, type Istantanea } from "../src/lavoro/lavoro-pura";
import type { Conversazione } from "../src/messaggi/messaggi-pura";

const T = (ora: string) => `2026-12-07T${ora}:00Z`;
const ADESSO = Date.parse(T("15:00"));
const con = (da: number, sent_at: string): Conversazione => ({
  id: `c-${sent_at}`, kind: "sede", site_id: "s", office_account_id: null, office_name: null, last_sequence: 3, read_sequence: 3 - da, unread_count: da,
  last_message: { author_side: "ufficio", author_name: "Anna", preview: "x", sent_at }, can_write: true,
});
const annuncio = (published_at: string, x: Partial<Annuncio> = {}): Annuncio => ({ id: `a-${published_at}`, title: "T", preview: "", author_name: "Anna", published_at, expires_at: null, archived_at: null, opened_at: null, ...x });
const stato = (items: Conversazione[], annunci: Annuncio[], lette: [string, number][] = []) =>
  ({ chat: { dati: { items } }, annunci: { dati: { items: annunci } }, chatLette: new Map(lette), messaggi: new Map(), annunciAperti: new Map() }) as unknown as Istantanea;

describe("la striscia dei messaggi", () => {
  it("in turno dice quanti; fuori turno niente, nemmeno se c'è molto da leggere", () => {
    expect(testoNovita(1, 0, false, true)).toBe("1 messaggio da leggere.");
    expect(testoNovita(0, 2, false, true)).toBe("2 annunci da leggere.");
    expect(testoNovita(3, 1, true, true)).toBe("Arrivati mentre non eri in turno: 3 messaggi e 1 annuncio da leggere.");
    expect(testoNovita(0, 0, true, true)).toBeNull();
    expect(testoNovita(9, 9, true, false)).toBeNull();
  });

  it("il riepilogo del rientro vale solo se è arrivato tutto prima del turno", () => {
    const prima = [con(2, T("12:30"))];
    expect(arrivatePrima(stato(prima, [annuncio(T("12:00"))]), T("13:00"), ADESSO)).toBe(true);
    expect(arrivatePrima(stato([...prima, con(1, T("13:00"))], []), T("13:00"), ADESSO)).toBe(false);
    expect(arrivatePrima(stato(prima, [annuncio(T("14:00"))]), T("13:00"), ADESSO)).toBe(false);
    // già letti, aperti o scaduti non contano, anche se la sede non lo sa ancora
    const letta = con(1, T("14:00"));
    expect(arrivatePrima(stato([...prima, letta], [annuncio(T("14:00"), { opened_at: T("14:01") }), annuncio(T("14:10"), { expires_at: T("14:30") })], [[letta.id, 3]]), T("13:00"), ADESSO)).toBe(true);
    // una copia salvata da una versione di prima non lo dice
    for (const x of [undefined, null]) expect(arrivatePrima(stato(prima, []), x, ADESSO)).toBe(false);
  });

  it("l'inizio del turno è facoltativo, ma se c'è è un istante", () => {
    const buona = { items: [], unread_count: 0, on_shift: true, as_of: T("15:00") };
    for (const x of [{}, { on_shift_since: null }, { on_shift_since: T("13:00") }]) expect(validaAvvisi({ ...buona, ...x })).not.toBeNull();
    for (const x of [3, "ieri"]) expect(validaAvvisi({ ...buona, on_shift_since: x })).toBeNull();
  });
});
