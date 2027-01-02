/**
 * Il server torna a un'ora precedente (W-ARC-019, SY-10; DEC-222): il telefono rimanda da solo ciò che il server ha dimenticato, con
 * gli stessi id e nell'ordine giusto. Stesse prove sull'archivio in memoria e su quello vero, con le migrazioni vere.
 */
import { DatabaseSync } from "node:sqlite";
import type { SQLiteDatabase } from "expo-sqlite";
import { describe, expect, it } from "vitest";

import { MARGINE_RIPRISTINO_MS, leggiRisposta } from "../src/auth/titolo-offline-pura";
import { MIGRAZIONI } from "../src/db/schema";
import { ArchivioSqlite } from "../src/sync/archivio-sqlite";
import { ArchivioMemoria, Coda, TENUTA_CONFERMATE_MS, type Archivio, type Trasporto, type VoceInviata } from "../src/sync/coda";
import { trasportoHttp } from "../src/sync/trasporto";
import { portaDiProva, T0 } from "./aiuti-porta";

const AMBITO = { tenantId: "t-1", accountId: "a-1" };
const ALTRO = { tenantId: "t-1", accountId: "a-2" };
const MIN = 60_000;

function sqlite(): Archivio {
  const d = new DatabaseSync(":memory:");
  for (const sql of MIGRAZIONI) d.exec(sql);
  return new ArchivioSqlite({
    getAllAsync: async (q: string, x: never[] = []) => d.prepare(q).all(...x).map((r) => ({ ...r })),
    runAsync: async (q: string, x: never[] = []) => d.prepare(q).run(...x),
  } as unknown as SQLiteDatabase);
}

/** Come il server vero: applica una volta sola, e dopo `torna` non sa più niente di ciò che ha ricevuto da quell'ora in poi. */
class Server {
  ora = T0;
  ricevute = new Map<string, { quando: number; tipo: string }>();
  arrivi: VoceInviata[][] = [];
  conflitto = new Set<string>();
  readonly trasporto: Trasporto = {
    invia: async (voci) => {
      this.arrivi.push([...voci]);
      return voci.map((v) => {
        const nota = this.ricevute.has(v.id);
        this.ricevute.set(v.id, { quando: this.ora, tipo: v.tipo });
        if (this.conflitto.has(v.id)) return { id: v.id, esito: "conflitto" as const, motivo: "visita_cambiata", ricevuta: this.ora };
        return { id: v.id, esito: nota ? ("duplicato" as const) : ("applicato" as const), ricevuta: this.ora };
      });
    },
  };
  torna(a: number): void {
    for (const [id, r] of this.ricevute) if (r.quando >= a) this.ricevute.delete(id);
  }
}

function mondo(archivio: Archivio, ambito = AMBITO) {
  const p = portaDiProva();
  let n = 0;
  const coda = new Coda({ archivio, porta: p.porta, ambito, nuovoId: () => `${ambito.accountId}-${++n}`, ora: () => p.stato.sistema });
  return { ...p, coda, server: new Server(), archivio };
}

describe.each([
  ["memoria", (): Archivio => new ArchivioMemoria()],
  ["SQLite", sqlite],
])("SY-10 con l'archivio in %s", (_nome, crea) => {
  it("ciò che il server ha dimenticato riparte prima del resto, con gli stessi id e nell'ordine in cui è stato fatto", async () => {
    const { coda, server } = mondo(crea());
    const fai = async (tipo: string, ora: number) => {
      const id = await coda.accoda(tipo, { target_id: "v", tipo });
      server.ora = ora;
      await coda.sincronizza(server.trasporto, { subito: true });
      return id;
    };
    const prima = await fai("visit.arrival", T0);
    const arrivo = await fai("visit.start", T0 + 20 * MIN);
    const fine = await fai("visit.end", T0 + 30 * MIN);
    const inAttesa = await coda.accoda("visit.arrival", { target_id: "w" }); // fatta mentre il server era fermo
    expect(server.ricevute.size).toBe(3);

    server.torna(T0 + 10 * MIN);
    server.ora = T0 + 120 * MIN;
    const punto = { da: T0 + 10 * MIN, a: T0 + 60 * MIN };
    expect(await coda.riprendi(punto)).toBe(2);
    expect((await coda.pendenti()).map((v) => v.id)).toEqual([arrivo, fine, inAttesa]);
    server.arrivi = [];
    await coda.sincronizza(server.trasporto);
    expect(server.arrivi.flat().map((v) => v.id)).toEqual([arrivo, fine, inAttesa]);
    expect([...server.ricevute.keys()].sort()).toEqual([prima, arrivo, fine, inAttesa].sort());

    // lo stesso avviso arriva a ogni handshake per sette giorni: non rimanda di nuovo
    expect(await coda.riprendi(punto)).toBe(0);
    // un secondo ripristino, più tardi, ritrova anche queste
    expect(await coda.riprendi({ da: T0 + 110 * MIN, a: T0 + 200 * MIN })).toBe(3);
    expect((await coda.pendenti()).map((v) => v.id)).toEqual([arrivo, fine, inAttesa]);
  });

  it("una registrazione che il server ha ancora torna come duplicato, e non si conta due volte", async () => {
    const { coda, server } = mondo(crea());
    await coda.accoda("visit.arrival", { target_id: "v" });
    await coda.sincronizza(server.trasporto);
    expect(await coda.riprendi({ da: T0 - MIN, a: T0 + MIN })).toBe(1);
    server.ora = T0 + 5 * MIN;
    expect(await coda.sincronizza(server.trasporto)).toMatchObject({ confermate: 1, conflitti: 0 });
    expect(server.ricevute.size).toBe(1);
    expect(await coda.nonInviate()).toBe(0);
  });

  it("un conflitto che l'ufficio non ha più si rimanda, letto o no dall'operatore", async () => {
    const { coda, server } = mondo(crea());
    const letto = await coda.accoda("visit.end", { target_id: "v" });
    const daLeggere = await coda.accoda("visit.end", { target_id: "w" });
    server.conflitto = new Set([letto, daLeggere]);
    await coda.sincronizza(server.trasporto);
    await coda.scarta(letto);
    expect(await coda.riprendi({ da: T0 - MIN, a: T0 + MIN })).toBe(2);
    expect(await coda.conflitti()).toEqual([]);
    expect((await coda.pendenti()).map((v) => v.id)).toEqual([letto, daLeggere]);
  });

  it("una voce da verificare torna da verificare: il ripristino non la fa valere", async () => {
    const { coda, server } = mondo(crea());
    const id = await coda.accoda("visit.arrival", { target_id: "v" });
    await coda.marcaDaVerificare();
    await coda.sincronizza(server.trasporto);
    expect(server.arrivi[0]![0]!.daVerificare).toBe(true);
    await coda.riprendi({ da: T0 - MIN, a: T0 + MIN });
    expect((await coda.daVerificare()).map((v) => v.id)).toEqual([id]);
    expect(await coda.pendenti()).toEqual([]);
  });

  it("vale solo per il proprio account, e dopo otto giorni il telefono non tiene più niente", async () => {
    const archivio = crea();
    const mio = mondo(archivio);
    const suo = mondo(archivio, ALTRO);
    for (const x of [mio, suo]) {
      await x.coda.accoda("visit.arrival", { target_id: "v" });
      await x.coda.sincronizza(x.server.trasporto);
      expect(await x.coda.nonInviate()).toBe(0); // non conta come lavoro da mandare: si può uscire
    }
    expect(await mio.coda.riprendi({ da: T0 - MIN, a: T0 + MIN })).toBe(1);
    expect(await suo.coda.pendenti()).toEqual([]);
    await archivio.scordaConfermate(T0);
    expect(await suo.coda.riprendi({ da: T0 - MIN, a: T0 + MIN })).toBe(1);
    await suo.coda.sincronizza(suo.server.trasporto);
    suo.avanza(TENUTA_CONFERMATE_MS + MIN);
    suo.server.ora = suo.stato.sistema;
    suo.stato.titolo = { ...suo.stato.titolo!, expiresAt: suo.stato.sistema + MIN };
    await suo.coda.accoda("visit.start", { target_id: "v" });
    await suo.coda.sincronizza(suo.server.trasporto); // ogni conferma cancella le copie vecchie
    expect(await suo.coda.riprendi({ da: 0, a: suo.stato.sistema + MIN })).toBe(1);
  });

  it("se la copia non si salva la voce resta in coda: mai confermata e dimenticata", async () => {
    const archivio = crea();
    const { coda, server } = mondo(archivio);
    await coda.accoda("visit.arrival", { target_id: "v" });
    archivio.tieniConfermata = async () => {
      throw new Error("disco pieno");
    };
    expect(await coda.sincronizza(server.trasporto)).toMatchObject({ confermate: 0, daRitentare: 1 });
    expect(await coda.nonInviate()).toBe(1);
  });
});

describe("che cosa dice il server", () => {
  const base = { server_time: new Date(T0).toISOString(), presented_grant_status: "assente", device_revoked: false, grants: [] };
  const iso = (ms: number) => new Date(ms).toISOString();

  it("il ripristino si legge con cinque minuti di margine; assente o null: niente", () => {
    expect(leggiRisposta({ ...base, restore: { recovered_to: iso(T0), reopened_at: iso(T0 + MIN) } })!.ripristino).toEqual({ da: T0 - MARGINE_RIPRISTINO_MS, a: T0 + MIN });
    for (const c of [base, { ...base, restore: null }]) expect(leggiRisposta(c)!.ripristino).toBeNull();
  });

  it("un avviso illeggibile rende la risposta non valida: non si perde niente in silenzio", () => {
    for (const restore of [{}, { recovered_to: iso(T0) }, { recovered_to: "ieri", reopened_at: iso(T0) }, "si"]) expect(leggiRisposta({ ...base, restore })).toBeNull();
  });

  it("l'ora di ricezione viene dal server", async () => {
    const results = [
      { client_event_id: "a", outcome: "applied", code: null, received_at: iso(T0 + 7) },
      { client_event_id: "b", outcome: "conflict", code: "x", received_at: iso(T0 + 8) },
      { client_event_id: "c", outcome: "duplicate", code: null },
    ];
    const t = trasportoHttp("http://x", async () => new Response(JSON.stringify({ results })));
    const voci = ["a", "b", "c"].map((id) => ({ id, tipo: "visit.arrival", dati: { target_id: "v" }, creata: 1, daVerificare: false }));
    expect(await t.invia(voci)).toEqual([
      { id: "a", esito: "applicato", ricevuta: T0 + 7 }, { id: "b", esito: "conflitto", motivo: "x", ricevuta: T0 + 8 }, { id: "c", esito: "duplicato" },
    ]);
  });
});
