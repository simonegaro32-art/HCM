/** Cercare nei messaggi dal telefono (W-CHT-020; CA-CHT-020-01, DEC-185…187): lettura, pagine, testi. Dati sintetici. */
import { describe, expect, it } from "vitest";

import { accoda, cerca, conversazioneDi, nonGuardati, perche, PERCHE_NO, titoloTrovato, trovatoDentro, validaRisultati, type Risultati, type Trovato } from "../src/messaggi/ricerca-pura";

const pdf = { id: "f-1", name: "verbale.pdf", media_type: "application/pdf", size_bytes: 10, client_file_id: null };
const voce = (id: string, x: Partial<Trovato> = {}): Trovato => ({
  id, kind: "sede", office_account_id: null, office_name: null, title: null, body: `Testo ${id}`, preview: false, archived_at: null, author_name: "Anna", mine: false, sent_at: "2026-12-14T08:00:00Z", urgent: null, attachments: [], found_in_files: [], ...x,
});
const pagina = (x: Partial<Risultati> = {}): Risultati => ({ items: [], next_cursor: null, searches_files: true, pending_files: 0, partial_files: 0, unreadable_files: 0, ...x });
const rispondi = (stato: number, corpo: unknown) => {
  const chiesti: string[] = [];
  return { chiesti, fetch: async (u: string) => { chiesti.push(u); return new Response(JSON.stringify(corpo), { status: stato }); } };
};

describe("cercare nei messaggi", () => {
  it("manda le parole codificate e il punto da cui ripartire", async () => {
    const s = rispondi(200, pagina({ items: [voce("a")] }));
    expect(await cerca(s.fetch, "https://x", "  è rotto & via ")).toMatchObject({ tipo: "ok" });
    await cerca(s.fetch, "https://x", "a", "c=1");
    expect(s.chiesti).toEqual(["https://x/api/v1/me/chat/search?q=%C3%A8%20rotto%20%26%20via", "https://x/api/v1/me/chat/search?q=a&cursor=c%3D1"]);
  });

  it("dice perché non si può: rete, permesso, parole, altro", async () => {
    const no = async (stato: number, corpo: unknown = {}) => { const e = await cerca(rispondi(stato, corpo).fetch, "https://x", "a"); return e.tipo === "ok" ? "ok" : perche(e); };
    expect([await no(403), await no(422), await no(500), await no(200, { items: "x" })]).toEqual(["negato", "parole", "errore", "errore"]);
    const e = await cerca(async () => { throw new TypeError("rete"); }, "https://x", "a");
    expect(e.tipo !== "ok" && PERCHE_NO[perche(e)]).toContain("solo con la rete");
  });

  it("rifiuta una risposta che non capisce", () => {
    expect(validaRisultati(pagina({ items: [voce("a", { attachments: [pdf], found_in_files: ["f-1"] }), voce("b", { kind: "annuncio", title: "T" }), voce("c", { kind: "individuale", office_account_id: "u" })] }))).not.toBeNull();
    for (const x of [voce("a", { kind: "annuncio" }), voce("a", { kind: "individuale" }), voce("a", { sent_at: "ieri" }), { ...voce("a"), archived_at: undefined }, { ...voce("a"), found_in_files: null }]) expect(validaRisultati({ ...pagina(), items: [x] })).toBeNull();
    expect(validaRisultati({ ...pagina(), pending_files: null })).toBeNull();
  });

  it("aggiunge la pagina dopo senza doppioni", () => {
    const x = accoda(pagina({ items: [voce("c"), voce("b")], next_cursor: "1" }), pagina({ items: [voce("b"), voce("a")] }));
    expect([x.items.map((y) => y.id).join(""), x.next_cursor]).toEqual(["cba", null]);
  });

  it("dal risultato si va alla conversazione giusta, o all'annuncio", () => {
    expect(conversazioneDi(voce("a"))).toEqual({ tipo: "sede" });
    expect(conversazioneDi(voce("a", { kind: "individuale", office_account_id: "u-1", office_name: "Anna" }))).toEqual({ tipo: "individuale", id: "u-1", nome: "Anna" });
    const annuncio = voce("a", { kind: "annuncio", title: "Orario" });
    expect([conversazioneDi(annuncio), titoloTrovato(annuncio)]).toEqual([null, "Annuncio: Orario"]);
  });

  it("dice in quale file ha trovato e che cosa non ha potuto guardare", () => {
    expect(trovatoDentro(voce("a", { attachments: [pdf, { ...pdf, id: "f-2", name: "altro.pdf" }], found_in_files: ["f-1"] }))).toBe("Trovato dentro il file verbale.pdf.");
    expect(trovatoDentro(voce("a", { attachments: [pdf] }))).toBeNull();
    expect(nonGuardati(pagina())).toBeNull();
    expect(nonGuardati(pagina({ pending_files: 1 }))).toContain("1 file si trova solo dal nome: la sede non ha ancora letto");
    expect(nonGuardati(pagina({ unreadable_files: 2 }))).toBe("2 file si trovano solo dal nome: non si riesce a leggere che cosa c'è scritto.");
    expect(nonGuardati(pagina({ partial_files: 1 }))).toBe("1 file è stato letto solo in parte: una parola potrebbe essere nel resto.");
    expect(nonGuardati(pagina({ pending_files: 1, partial_files: 2, unreadable_files: 5 }))).toMatch(/^1 file si trova.*Riprova più tardi\. 2 file sono stati letti solo in parte.* 5 file si trovano solo dal nome: non si riesce/);
    expect(nonGuardati(pagina({ searches_files: false }))).toContain("solo i testi e i nomi");
  });
});
