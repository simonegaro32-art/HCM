/**
 * W-CFG-005 parte app: logo e nome dell'azienda. Aggiornamento con l'impronta, copia locale per l'uso offline,
 * assenza di logo, cancellazione, archivio SQLite (migrazione 5 provata su SQLite vero). Server e rete finti.
 */
import { DatabaseSync } from "node:sqlite";
import type { SQLiteDatabase } from "expo-sqlite";
import { describe, expect, it, vi } from "vitest";

import { MIGRAZIONI } from "../src/db/schema";
import { ArchivioMarchioSqlite } from "../src/marchio/archivio-sqlite";
import {
  ArchivioMarchioMemoria,
  MAX_LOGO_BYTE,
  aggiornaMarchio,
  base64,
  reteMarchioHttp,
  sembraPng,
  sorgenteLogo,
  type ReteMarchio,
  type RispostaMarchio,
} from "../src/marchio/marchio-pura";

const T = "t-1";
const png = (...resto: number[]) => new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10, ...resto]);
const PNG_A = png(1, 2, 3, 4);
const PNG_B = png(9, 8, 7, 6, 5);

/** Rete finta: stato modificabile, conta i download. */
function rete(iniziale: RispostaMarchio | "rete" | "errore", logo: Uint8Array | "rete" | "errore" = PNG_A) {
  const s = { marchio: iniziale, logo, scaricati: 0, letture: 0 };
  const r: ReteMarchio = {
    async leggiMarchio() {
      s.letture += 1;
      return s.marchio;
    },
    async scaricaLogo() {
      s.scaricati += 1;
      return s.logo;
    },
  };
  return { s, r };
}
const conLogo = (nome: string, hash: string): RispostaMarchio => ({ display_name: nome, has_logo: true, logo_sha256: hash });
const senzaLogo = (nome: string): RispostaMarchio => ({ display_name: nome, has_logo: false, logo_sha256: null });

describe("base64 e controlli sull'immagine", () => {
  it("base64 coincide con quello di riferimento per ogni lunghezza (padding compreso)", () => {
    for (let n = 0; n < 40; n += 1) {
      const b = Uint8Array.from({ length: n }, (_, i) => (i * 37 + 11) % 256);
      expect(base64(b)).toBe(Buffer.from(b).toString("base64"));
    }
  });
  it("accetta solo ciò che sembra un PNG di dimensione ammessa", () => {
    expect(sembraPng(PNG_A)).toBe(true);
    expect(sembraPng(new Uint8Array([1, 2, 3]))).toBe(false);
    expect(sembraPng(new Uint8Array([137, 80, 78, 71, 13, 10, 26, 11, 0, 0]))).toBe(false); // firma errata
    expect(sembraPng(new Uint8Array(0))).toBe(false);
    expect(sembraPng(new Uint8Array(MAX_LOGO_BYTE + 1).fill(0).map((_, i) => (i < 8 ? [137, 80, 78, 71, 13, 10, 26, 10][i]! : 0)))).toBe(false);
  });
  it("sorgente del logo: data URI solo se c'è l'immagine", () => {
    expect(sorgenteLogo(null)).toBeNull();
    expect(sorgenteLogo({ nome: "A", hash: null, logoBase64: null })).toBeNull();
    expect(sorgenteLogo({ nome: "A", hash: "h", logoBase64: "QUJD" })).toBe("data:image/png;base64,QUJD");
  });
});

describe("aggiornamento con l'impronta", () => {
  it("primo accesso: legge il marchio, scarica il logo e salva nome, impronta e immagine", async () => {
    const a = new ArchivioMarchioMemoria();
    const { s, r } = rete(conLogo("Casa Serena", "h1"));
    const m = await aggiornaMarchio(T, a, r);
    expect(m).toEqual({ nome: "Casa Serena", hash: "h1", logoBase64: base64(PNG_A) });
    expect(a.righe.get(T)).toEqual(m);
    expect(s.scaricati).toBe(1);
  });

  it("stessa impronta: nessun nuovo download, la copia resta; il nome si aggiorna da solo", async () => {
    const a = new ArchivioMarchioMemoria();
    const { s, r } = rete(conLogo("Casa Serena", "h1"));
    await aggiornaMarchio(T, a, r);
    s.marchio = conLogo("Casa Serena 2", "h1");
    const m = await aggiornaMarchio(T, a, r);
    expect(s.scaricati).toBe(1);
    expect(m).toEqual({ nome: "Casa Serena 2", hash: "h1", logoBase64: base64(PNG_A) });
  });

  it("impronta cambiata: scarica il logo nuovo e sostituisce la copia", async () => {
    const a = new ArchivioMarchioMemoria();
    const { s, r } = rete(conLogo("Casa Serena", "h1"));
    await aggiornaMarchio(T, a, r);
    s.marchio = conLogo("Casa Serena", "h2");
    s.logo = PNG_B;
    const m = await aggiornaMarchio(T, a, r);
    expect(s.scaricati).toBe(2);
    expect(m).toEqual({ nome: "Casa Serena", hash: "h2", logoBase64: base64(PNG_B) });
    expect(a.righe.get(T)).toEqual(m);
  });

  it("logo tolto dal server: resta il solo nome e l'immagine locale sparisce", async () => {
    const a = new ArchivioMarchioMemoria();
    const { s, r } = rete(conLogo("Casa Serena", "h1"));
    await aggiornaMarchio(T, a, r);
    s.marchio = senzaLogo("Casa Serena");
    const m = await aggiornaMarchio(T, a, r);
    expect(m).toEqual({ nome: "Casa Serena", hash: null, logoBase64: null });
    expect(sorgenteLogo(m)).toBeNull();
    expect(s.scaricati).toBe(1);
  });

  it("azienda senza logo: nessun download e solo il nome", async () => {
    const a = new ArchivioMarchioMemoria();
    const { s, r } = rete(senzaLogo("Azienda Prova"));
    expect(await aggiornaMarchio(T, a, r)).toEqual({ nome: "Azienda Prova", hash: null, logoBase64: null });
    expect(s.scaricati).toBe(0);
  });

  it("impronta nuova ma download fallito: si salva il solo nome, mai il logo vecchio con l'impronta nuova", async () => {
    const a = new ArchivioMarchioMemoria();
    const { s, r } = rete(conLogo("Casa Serena", "h1"));
    await aggiornaMarchio(T, a, r);
    s.marchio = conLogo("Casa Serena", "h2");
    s.logo = "errore";
    expect(await aggiornaMarchio(T, a, r)).toEqual({ nome: "Casa Serena", hash: null, logoBase64: null });
    // al giro dopo, col server a posto, il logo si riscarica
    s.logo = PNG_B;
    expect(await aggiornaMarchio(T, a, r)).toEqual({ nome: "Casa Serena", hash: "h2", logoBase64: base64(PNG_B) });
  });

  it("un logo che non è un PNG non si salva", async () => {
    const a = new ArchivioMarchioMemoria();
    const { r } = rete(conLogo("Casa Serena", "h1"), new Uint8Array([1, 2, 3, 4, 5, 6, 7, 8, 9]));
    expect(await aggiornaMarchio(T, a, r)).toEqual({ nome: "Casa Serena", hash: null, logoBase64: null });
  });

  it("offline o errore del server: resta la copia locale, nulla si cancella", async () => {
    const a = new ArchivioMarchioMemoria();
    const { s, r } = rete(conLogo("Casa Serena", "h1"));
    const buona = await aggiornaMarchio(T, a, r);
    for (const guasto of ["rete", "errore"] as const) {
      s.marchio = guasto;
      expect(await aggiornaMarchio(T, a, r)).toEqual(buona);
      expect(a.righe.get(T)).toEqual(buona);
    }
    expect(s.scaricati).toBe(1);
  });

  it("offline al primo uso: nessuna copia, nulla da mostrare (si usa il nome del prodotto)", async () => {
    const a = new ArchivioMarchioMemoria();
    expect(await aggiornaMarchio(T, a, rete("rete").r)).toBeNull();
    expect(a.righe.size).toBe(0);
  });

  it("nome vuoto nella risposta: risposta incoerente, la copia buona resta", async () => {
    const a = new ArchivioMarchioMemoria();
    const { s, r } = rete(conLogo("Casa Serena", "h1"));
    const buona = await aggiornaMarchio(T, a, r);
    s.marchio = senzaLogo("   ");
    expect(await aggiornaMarchio(T, a, r)).toEqual(buona);
  });

  it("ogni azienda ha la propria copia: un'altra azienda non vede il logo della prima", async () => {
    const a = new ArchivioMarchioMemoria();
    await aggiornaMarchio("t-1", a, rete(conLogo("Rossa", "h1"), PNG_A).r);
    await aggiornaMarchio("t-2", a, rete(conLogo("Blu", "h2"), PNG_B).r);
    expect(a.righe.get("t-1")?.nome).toBe("Rossa");
    expect(a.righe.get("t-2")?.logoBase64).toBe(base64(PNG_B));
  });

  it("cancellazione (wipe e uscita): sparisce la copia di tutte le aziende", async () => {
    const a = new ArchivioMarchioMemoria();
    await aggiornaMarchio("t-1", a, rete(conLogo("Rossa", "h1")).r);
    await aggiornaMarchio("t-2", a, rete(senzaLogo("Blu")).r);
    await a.cancellaTutto();
    expect(a.righe.size).toBe(0);
    expect(await a.leggi("t-1")).toBeNull();
  });
});

describe("rete HTTP", () => {
  const BASE = "https://api.prova";
  const risposta = (stato: number, corpo?: BodyInit, tipo = "application/json") => new Response(corpo ?? null, { status: stato, headers: { "content-type": tipo } });

  it("chiama le rotte del contratto con l'intestazione dell'app e legge i campi che servono", async () => {
    const richieste: string[] = [];
    const http = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      richieste.push(`${String(input)} ${(init?.headers as Record<string, string>)["X-HCM-Client"]}`);
      return String(input).endsWith("/logo") ? risposta(200, PNG_A, "image/png") : risposta(200, JSON.stringify({ display_name: "Casa", has_logo: true, logo_sha256: "h1", altro: 1 }));
    }) as unknown as typeof fetch;
    const r = reteMarchioHttp(BASE, http);
    expect(await r.leggiMarchio(T)).toEqual({ display_name: "Casa", has_logo: true, logo_sha256: "h1" });
    expect(await r.scaricaLogo(T)).toEqual(PNG_A);
    expect(richieste).toEqual([`${BASE}/api/v1/tenants/t-1/branding android`, `${BASE}/api/v1/tenants/t-1/branding/logo android`]);
  });

  it("errori: rete assente = «rete»; 403, 404, 500 e corpo malformato = «errore»", async () => {
    const guasta = reteMarchioHttp(BASE, (async () => { throw new TypeError("rete"); }) as unknown as typeof fetch);
    expect(await guasta.leggiMarchio(T)).toBe("rete");
    expect(await guasta.scaricaLogo(T)).toBe("rete");
    for (const stato of [403, 404, 500]) {
      const r = reteMarchioHttp(BASE, (async () => risposta(stato, "{}")) as unknown as typeof fetch);
      expect(await r.leggiMarchio(T)).toBe("errore");
      expect(await r.scaricaLogo(T)).toBe("errore");
    }
    const storta = reteMarchioHttp(BASE, (async () => risposta(200, JSON.stringify({ display_name: 5 }))) as unknown as typeof fetch);
    expect(await storta.leggiMarchio(T)).toBe("errore");
  });
});

describe("archivio SQLite (migrazione 5 su SQLite vero)", () => {
  /** Adattatore minimo da `node:sqlite` alla parte di expo-sqlite che l'archivio usa. */
  function db() {
    const d = new DatabaseSync(":memory:");
    for (const sql of MIGRAZIONI) d.exec(sql);
    const adattato = {
      getFirstAsync: async (sql: string, p: unknown[] = []) => d.prepare(sql).get(...(p as never[])) ?? null,
      runAsync: async (sql: string, p: unknown[] = []) => d.prepare(sql).run(...(p as never[])),
    } as unknown as SQLiteDatabase;
    return { d, archivio: new ArchivioMarchioSqlite(adattato) };
  }

  it("salva, rilegge, aggiorna sulla stessa riga e cancella tutto", async () => {
    const { d, archivio } = db();
    expect(await archivio.leggi(T)).toBeNull();
    await archivio.salva(T, { nome: "Casa Serena", hash: "h1", logoBase64: "QUJD" });
    expect(await archivio.leggi(T)).toEqual({ nome: "Casa Serena", hash: "h1", logoBase64: "QUJD" });
    await archivio.salva(T, { nome: "Casa Serena", hash: null, logoBase64: null });
    expect(await archivio.leggi(T)).toEqual({ nome: "Casa Serena", hash: null, logoBase64: null });
    await archivio.salva("t-2", { nome: "Altra", hash: null, logoBase64: null });
    expect(d.prepare("SELECT count(*) AS n FROM marchio_azienda").get()).toEqual({ n: 2 });
    await archivio.cancellaTutto();
    expect(d.prepare("SELECT count(*) AS n FROM marchio_azienda").get()).toEqual({ n: 0 });
    d.close();
  });

  it("la migrazione 5 non tocca la coda e crea solo la tabella del marchio", () => {
    const d = new DatabaseSync(":memory:");
    for (const sql of MIGRAZIONI.slice(0, 4)) d.exec(sql);
    d.exec("INSERT INTO coda_sync (id, tipo, dati, creata, prossimo_tentativo, stato, tenant_id, account_id) VALUES ('a','prova','{}',1,1,'in_attesa','t-1','a-1')");
    d.exec(MIGRAZIONI[4]!);
    expect(d.prepare("SELECT id FROM coda_sync").all()).toEqual([{ id: "a" }]);
    const colonne = d.prepare("PRAGMA table_info(marchio_azienda)").all().map((c) => c["name"]);
    expect(colonne).toEqual(["tenant_id", "nome", "hash", "logo_base64", "aggiornato"]);
    d.close();
  });
});
