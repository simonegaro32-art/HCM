/** W-SEC-007 (DEC-44): il wipe cancella titoli e marcature di revoca di TUTTI gli account del telefono. */
import { describe, expect, it } from "vitest";

import { CHIAVE_INDICE_AMBITI, creaArchiviPerAmbito, type ContenitoreChiavi } from "../src/auth/ambiti-pura";

class Kv implements ContenitoreChiavi {
  m = new Map<string, string>();
  async leggi(k: string) {
    return this.m.get(k) ?? null;
  }
  async salva(k: string, v: string) {
    this.m.set(k, v);
  }
  async cancella(k: string) {
    this.m.delete(k);
  }
}
const A = { tenantId: "t-1", accountId: "a-1" };
const B = { tenantId: "t-2", accountId: "a/2" };

describe("archivi per account con indice", () => {
  it("cancellaTutti toglie titoli e revoche di due account e l'indice; altre chiavi restano", async () => {
    const kv = new Kv();
    await kv.salva("hcm.installazione.v1", "uuid");
    const x = creaArchiviPerAmbito(kv);
    await x.titolo.salva(A, "tA");
    await x.titolo.salva(B, "tB");
    await x.revoca.imposta(B);
    expect(await x.titolo.leggi(A)).toBe("tA");
    expect(await x.revoca.leggi(B)).toBe(true);
    await x.cancellaTutti();
    expect([...kv.m.keys()]).toEqual(["hcm.installazione.v1"]);
    expect(await x.titolo.leggi(B)).toBeNull();
    expect(await x.revoca.leggi(B)).toBe(false);
  });

  it("l'indice sopravvive al riavvio (nuova istanza sullo stesso contenitore)", async () => {
    const kv = new Kv();
    await creaArchiviPerAmbito(kv).titolo.salva(A, "tA");
    const dopo = creaArchiviPerAmbito(kv);
    await dopo.revoca.imposta(B);
    await dopo.cancellaTutti();
    expect(kv.m.size).toBe(0);
  });

  it("scritture ravvicinate non perdono voci d'indice; indice corrotto vale vuoto", async () => {
    const kv = new Kv();
    const x = creaArchiviPerAmbito(kv);
    await Promise.all([x.titolo.salva(A, "1"), x.titolo.salva(B, "2"), x.revoca.imposta(A)]);
    await x.cancellaTutti();
    expect(kv.m.size).toBe(0);
    await kv.salva(CHIAVE_INDICE_AMBITI, "non json");
    await x.cancellaTutti();
    expect(kv.m.size).toBe(0);
  });

  it("cancellazione fallita a metà: l'indice resta, il secondo giro completa", async () => {
    const kv = new Kv();
    const x = creaArchiviPerAmbito(kv);
    await x.titolo.salva(A, "tA");
    await x.titolo.salva(B, "tB");
    const orig = kv.cancella.bind(kv);
    let prima = true;
    kv.cancella = async (k) => {
      if (prima && k.startsWith("hcm.titolo.v1.t-2")) {
        prima = false;
        throw new Error("errore");
      }
      await orig(k);
    };
    await expect(x.cancellaTutti()).rejects.toThrow();
    expect(kv.m.has(CHIAVE_INDICE_AMBITI)).toBe(true);
    await x.cancellaTutti();
    expect(kv.m.size).toBe(0);
  });
});
