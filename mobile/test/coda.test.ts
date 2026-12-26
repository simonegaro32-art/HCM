import { portaAperta } from "./aiuti-porta";
import { describe, expect, it, vi } from "vitest";

import { type Ambito, ArchivioMemoria, Coda, type Esito, type Trasporto, type VoceInviata } from "../src/sync/coda";

const AMBITO: Ambito = { tenantId: "t-1", accountId: "a-1" };

function orologio(inizio = 1_000_000) {
  let t = inizio;
  return { ora: () => t, avanza: (ms: number) => (t += ms) };
}

function contatoreId() {
  let n = 0;
  return () => `id-${String(++n).padStart(4, "0")}`;
}

/** Server finto: applica ogni ID una sola volta (idempotenza lato server attesa da ARCH-VAL-011). */
class ServerFinto implements Trasporto {
  readonly applicati = new Map<string, VoceInviata>();
  readonly richieste: VoceInviata[][] = [];
  perdiAck = 0;
  rete = true;
  conflitti = new Set<string>();

  async invia(voci: readonly VoceInviata[]): Promise<readonly Esito[]> {
    if (!this.rete) throw new Error("rete assente");
    this.richieste.push([...voci]);
    const esiti: Esito[] = voci.map((v): Esito => {
      if (this.conflitti.has(v.id)) return { id: v.id, esito: "conflitto", motivo: "visita già confermata" };
      if (this.applicati.has(v.id)) return { id: v.id, esito: "duplicato" };
      this.applicati.set(v.id, v);
      return { id: v.id, esito: "applicato" };
    });
    if (this.perdiAck > 0) {
      this.perdiAck -= 1;
      throw new Error("ACK perso");
    }
    return esiti;
  }
}

function nuovaCoda(archivio = new ArchivioMemoria(), tempo = orologio(), nuovoId = contatoreId()) {
  return { coda: new Coda({ porta: portaAperta(), ambito: AMBITO, archivio, nuovoId, ora: tempo.ora, attesaBaseMs: 1_000, attesaMassimaMs: 8_000 }), archivio, tempo };
}

describe("coda di sincronizzazione offline", () => {
  it("conserva le operazioni offline e le invia in ordine quando torna la rete", async () => {
    const { coda } = nuovaCoda();
    const server = new ServerFinto();
    server.rete = false;
    await coda.accoda("evento", { n: 1 });
    await coda.accoda("evento", { n: 2 });

    const offline = await coda.sincronizza(server);
    expect(offline.erroreRete).toBe(true);
    expect(await coda.pendenti()).toHaveLength(2);

    server.rete = true;
    // Prima dell'attesa non si ritenta.
    expect((await coda.sincronizza(server)).inviate).toBe(0);
  });

  it("ritenta dopo l'attesa esponenziale e svuota la coda alla conferma", async () => {
    const { coda, tempo } = nuovaCoda();
    const server = new ServerFinto();
    server.rete = false;
    await coda.accoda("evento", { n: 1 });
    await coda.accoda("evento", { n: 2 });
    await coda.sincronizza(server);
    const [prima] = await coda.pendenti();
    expect(prima?.tentativi).toBe(1);
    expect(prima?.prossimoTentativo).toBe(tempo.ora() + 1_000);

    await coda.sincronizza(server); // ancora presto
    tempo.avanza(1_000);
    await coda.sincronizza(server); // rete ancora assente: secondo tentativo, attesa 2 s
    const [seconda] = await coda.pendenti();
    expect(seconda?.tentativi).toBe(2);
    expect(seconda?.prossimoTentativo).toBe(tempo.ora() + 2_000);

    server.rete = true;
    tempo.avanza(2_000);
    const esito = await coda.sincronizza(server);
    expect(esito).toMatchObject({ inviate: 2, confermate: 2, erroreRete: false });
    expect(await coda.pendenti()).toHaveLength(0);
    expect(server.richieste.at(-1)?.map((v) => v.dati)).toEqual([{ n: 1 }, { n: 2 }]);
  });

  it("limita l'attesa al massimo configurato", async () => {
    const { coda, tempo } = nuovaCoda();
    const server = new ServerFinto();
    server.rete = false;
    await coda.accoda("evento", {});
    for (let i = 0; i < 10; i += 1) {
      await coda.sincronizza(server);
      tempo.avanza(60_000);
    }
    const [voce] = await coda.pendenti();
    expect(voce?.tentativi).toBe(10);
    expect(voce!.prossimoTentativo - (tempo.ora() - 60_000)).toBe(8_000);
  });

  it("ACK perso: il reinvio usa lo stesso ID e il server applica una sola volta", async () => {
    const { coda, tempo } = nuovaCoda();
    const server = new ServerFinto();
    const id = await coda.accoda("evento", { n: 1 });
    server.perdiAck = 1;

    expect((await coda.sincronizza(server)).erroreRete).toBe(true);
    expect(server.applicati.has(id)).toBe(true);
    expect(await coda.pendenti()).toHaveLength(1);

    tempo.avanza(1_000);
    const esito = await coda.sincronizza(server);
    expect(esito.confermate).toBe(1);
    expect(server.richieste.flat().map((v) => v.id)).toEqual([id, id]);
    expect(server.applicati.size).toBe(1);
    expect(await coda.pendenti()).toHaveLength(0);
  });

  it("due dispositivi con duplicati: una sola applicazione per ID", async () => {
    const server = new ServerFinto();
    const a = nuovaCoda(undefined, undefined, () => `A-${crypto.randomUUID()}`);
    const b = nuovaCoda(undefined, undefined, () => `B-${crypto.randomUUID()}`);
    await a.coda.accoda("evento", { da: "A" });
    await b.coda.accoda("evento", { da: "B" });
    server.perdiAck = 2;
    await a.coda.sincronizza(server);
    await b.coda.sincronizza(server);
    a.tempo.avanza(1_000);
    b.tempo.avanza(1_000);
    await a.coda.sincronizza(server);
    await b.coda.sincronizza(server);
    expect(server.applicati.size).toBe(2);
    expect(server.richieste.flat()).toHaveLength(4);
    expect(await a.coda.pendenti()).toHaveLength(0);
    expect(await b.coda.pendenti()).toHaveLength(0);
  });

  it("un conflitto non sovrascrive e non cancella: la voce resta con il motivo", async () => {
    const { coda, tempo } = nuovaCoda();
    const server = new ServerFinto();
    const ok = await coda.accoda("evento", { n: 1 });
    const ko = await coda.accoda("evento", { n: 2 });
    server.conflitti.add(ko);

    const esito = await coda.sincronizza(server);
    expect(esito).toMatchObject({ confermate: 1, conflitti: 1 });
    expect(server.applicati.has(ok)).toBe(true);
    expect(server.applicati.has(ko)).toBe(false);
    const conflitti = await coda.conflitti();
    expect(conflitti.map((v) => [v.id, v.motivo])).toEqual([[ko, "conflitto: visita già confermata"]]);
    expect(JSON.parse(conflitti[0]!.dati)).toEqual({ n: 2 });

    // Le voci in conflitto non vengono reinviate automaticamente.
    tempo.avanza(60_000);
    expect((await coda.sincronizza(server)).inviate).toBe(0);
  });

  it("una voce senza esito nella risposta resta in coda (come ACK perso)", async () => {
    const { coda, tempo } = nuovaCoda();
    const a = await coda.accoda("evento", { n: 1 });
    await coda.accoda("evento", { n: 2 });
    const parziale: Trasporto = { invia: async () => [{ id: a, esito: "applicato" }] };
    const esito = await coda.sincronizza(parziale);
    expect(esito).toMatchObject({ confermate: 1, daRitentare: 1 });
    const [rimasta] = await coda.pendenti();
    expect(rimasta?.tentativi).toBe(1);
    expect(rimasta?.prossimoTentativo).toBe(tempo.ora() + 1_000);
  });

  it("i pendenti sopravvivono al riavvio dell'app (stesso archivio, nuova coda)", async () => {
    const archivio = new ArchivioMemoria();
    const prima = nuovaCoda(archivio);
    await prima.coda.accoda("evento", { n: 1 });
    const dopo = nuovaCoda(archivio, prima.tempo, () => "altro");
    expect((await dopo.coda.pendenti()).map((v) => v.dati)).toEqual(['{"n":1}']);
  });

  it("sincronizzazioni sovrapposte non inviano due volte", async () => {
    const { coda } = nuovaCoda();
    await coda.accoda("evento", {});
    let rilascia: () => void = () => {};
    const chiamate: number[] = [];
    const lento: Trasporto = {
      invia: (voci) =>
        new Promise((ok) => {
          chiamate.push(voci.length);
          rilascia = () => ok(voci.map((v) => ({ id: v.id, esito: "applicato" as const })));
        }),
    };
    const uno = coda.sincronizza(lento);
    const due = await coda.sincronizza(lento);
    expect(due.inviate).toBe(0);
    await vi.waitFor(() => expect(chiamate).toHaveLength(1));
    rilascia();
    expect((await uno).confermate).toBe(1);
    expect(chiamate).toEqual([1]);
  });

  it("nessuna voce supera quella prima: un arrivo che aspetta trattiene l'inizio", async () => {
    const { coda, tempo } = nuovaCoda();
    const server = new ServerFinto();
    server.rete = false;
    const arrivo = await coda.accoda("evento", { n: 1 });
    await coda.sincronizza(server); // l'arrivo ora aspetta un nuovo tentativo
    server.rete = true;
    const inizio = await coda.accoda("evento", { n: 2 });
    expect((await coda.sincronizza(server)).inviate).toBe(0);
    tempo.avanza(1_000);
    await coda.sincronizza(server);
    expect(server.richieste.flat().map((v) => v.id)).toEqual([arrivo, inizio]);
  });

  it("subito: con il server tornato non si aspetta il prossimo tentativo", async () => {
    const { coda } = nuovaCoda();
    const server = new ServerFinto();
    server.rete = false;
    await coda.accoda("evento", {});
    await coda.sincronizza(server);
    server.rete = true;
    expect((await coda.sincronizza(server)).inviate).toBe(0);
    expect((await coda.sincronizza(server, { subito: true })).confermate).toBe(1);
  });

  it("l'ordine è quello di inserimento anche se l'orologio del telefono torna indietro", async () => {
    const { coda, tempo } = nuovaCoda();
    await coda.accoda("evento", { n: 1 });
    tempo.avanza(-500_000);
    await coda.accoda("evento", { n: 2 });
    expect((await coda.pendenti()).map((v) => v.dati)).toEqual(['{"n":1}', '{"n":2}']);
  });

  it("se il telefono non riesce ad annotare la conferma la voce resta, e il reinvio è un duplicato", async () => {
    const archivio = new ArchivioMemoria();
    const tempo = orologio();
    let rotto = true;
    const viste: string[] = [];
    const coda = new Coda({
      porta: portaAperta(), ambito: AMBITO, archivio, nuovoId: contatoreId(), ora: tempo.ora, attesaBaseMs: 1_000,
      suConferma: async (v) => {
        if (rotto) throw new Error("disco pieno");
        viste.push(v.id);
      },
    });
    const server = new ServerFinto();
    const id = await coda.accoda("evento", {});
    expect(await coda.sincronizza(server)).toMatchObject({ confermate: 0, daRitentare: 1 });
    expect(await coda.pendenti()).toHaveLength(1);
    rotto = false;
    tempo.avanza(1_000);
    expect(await coda.sincronizza(server)).toMatchObject({ confermate: 1 });
    expect(viste).toEqual([id]);
    expect(server.applicati.size).toBe(1);
  });

  it("scarta toglie solo una voce respinta, mai una in attesa", async () => {
    const { coda } = nuovaCoda();
    const server = new ServerFinto();
    const ko = await coda.accoda("evento", {});
    server.conflitti.add(ko);
    await coda.sincronizza(server);
    const attesa = await coda.accoda("evento", {});
    expect(await coda.scarta(attesa)).toBe(false);
    expect(await coda.scarta(ko)).toBe(true);
    expect(await coda.conflitti()).toHaveLength(0);
    expect(await coda.pendenti()).toHaveLength(1);
  });

  it("rispetta la dimensione del lotto", async () => {
    const archivio = new ArchivioMemoria();
    const coda = new Coda({ porta: portaAperta(), ambito: AMBITO, archivio, nuovoId: contatoreId(), lotto: 2 });
    const server = new ServerFinto();
    for (let i = 0; i < 5; i += 1) await coda.accoda("evento", { i });
    expect((await coda.sincronizza(server)).inviate).toBe(2);
    expect(await coda.pendenti()).toHaveLength(3);
  });

  it("rifiuta input non validi e ID duplicati", async () => {
    const { coda } = nuovaCoda(undefined, undefined, () => "fisso");
    await expect(coda.accoda(" ", {})).rejects.toThrow("tipo obbligatorio");
    await expect(coda.accoda("evento", undefined)).rejects.toThrow("non serializzabili");
    await coda.accoda("evento", {});
    await expect(coda.accoda("evento", {})).rejects.toThrow("ID già presente");
    expect(() => new Coda({ porta: portaAperta(), ambito: AMBITO, archivio: new ArchivioMemoria(), nuovoId: contatoreId(), lotto: 0 })).toThrow();
  });
});
