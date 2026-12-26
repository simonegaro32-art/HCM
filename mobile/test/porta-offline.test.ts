import { describe, expect, it } from "vitest";

import {
  puoMostrareContenuto,
  puoOperare,
  TETTO_CHIUSURA_MS,
  type VistaPorta,
} from "../src/auth/porta-offline-pura";
import { TOLLERANZA_OROLOGIO_MS, valutaTitolo } from "../src/auth/titolo-offline-pura";
import { ArchivioMemoria, AzioneNegata, Coda, type Esito, type Trasporto, type VoceInviata } from "../src/sync/coda";
import { portaDiProva, T0, titolo } from "./aiuti-porta";

const ORA = 3_600_000;
const SCADENZA = T0 + 24 * ORA;
const AMBITO = { tenantId: "t-1", accountId: "a-1" };

function vista(t = titolo(), sistema = T0, monotono = 0): VistaPorta {
  return { stato: valutaTitolo(t, { sistema, monotono }).stato, titolo: t };
}
const VISITA = { id: "vis-1", aperta: true };

function nuova(opzioni: Parameters<typeof portaDiProva>[0] = {}) {
  const p = portaDiProva(opzioni);
  let n = 0;
  const archivio = new ArchivioMemoria();
  const coda = new Coda({ ambito: AMBITO, archivio, porta: p.porta, nuovoId: () => `id-${(n += 1)}`, ora: () => p.stato.sistema });
  return { ...p, coda, archivio };
}

class Spia implements Trasporto {
  chiamate = 0;
  inviate: VoceInviata[] = [];
  async invia(voci: readonly VoceInviata[]): Promise<readonly Esito[]> {
    this.chiamate += 1;
    this.inviate.push(...voci);
    return voci.map((v): Esito => ({ id: v.id, esito: "applicato" }));
  }
}

describe("porta offline: puoOperare", () => {
  const i = (ms = 0) => ({ sistema: T0 + ms, monotono: ms });

  it("con titolo valido consente una visita nuova e una già aperta", () => {
    expect(puoOperare(vista(), "nuova", i())).toEqual({ esito: "consenti" });
    expect(puoOperare(vista(), "aperta", i())).toEqual({ esito: "consenti" });
  });

  it("nega il nuovo con titolo scaduto, revocato, assente, non disponibile", () => {
    const scaduto = vista(titolo(), SCADENZA, 24 * ORA);
    expect(puoOperare(scaduto, "nuova", i(24 * ORA))).toEqual({ esito: "nega", motivo: "scaduto" });
    expect(puoOperare(vista(titolo({ revocato: true })), "nuova", i())).toEqual({ esito: "nega", motivo: "revocato" });
    expect(puoOperare({ stato: "assente", titolo: null }, "nuova", i())).toEqual({ esito: "nega", motivo: "assente" });
    expect(puoOperare({ stato: "non_disponibile", titolo: null }, "nuova", i())).toEqual({ esito: "nega", motivo: "non_disponibile" });
  });

  it("nega tutto con l'orologio indietro", () => {
    const t = titolo();
    const indietro = { sistema: T0 - TOLLERANZA_OROLOGIO_MS - 1, monotono: 0 };
    const v = { stato: valutaTitolo(t, indietro).stato, titolo: t };
    expect(v.stato).toBe("scaduto");
    expect(puoOperare(v, "nuova", indietro)).toEqual({ esito: "nega", motivo: "orologio_indietro" });
    expect(puoOperare(v, "aperta", indietro)).toEqual({ esito: "nega", motivo: "orologio_indietro" });
  });

  it("dopo la scadenza si può solo portare a termine la visita aperta, entro il tetto", () => {
    const v: VistaPorta = { stato: "scaduto", titolo: titolo() };
    expect(puoOperare(v, "aperta", i(24 * ORA + TETTO_CHIUSURA_MS))).toEqual({ esito: "solo_chiusura" });
    expect(puoOperare(v, "aperta", i(24 * ORA + TETTO_CHIUSURA_MS + 1))).toEqual({ esito: "nega", motivo: "oltre_tetto" });
    expect(puoOperare(v, "nuova", i(24 * ORA + TETTO_CHIUSURA_MS))).toEqual({ esito: "nega", motivo: "scaduto" });
  });

  it("con titolo revocato, assente o non disponibile nemmeno la visita aperta si chiude", () => {
    expect(puoOperare(vista(titolo({ revocato: true })), "aperta", i())).toEqual({ esito: "nega", motivo: "revocato" });
    expect(puoOperare({ stato: "assente", titolo: null }, "aperta", i())).toEqual({ esito: "nega", motivo: "assente" });
    expect(puoOperare({ stato: "non_disponibile", titolo: null }, "aperta", i())).toEqual({ esito: "nega", motivo: "non_disponibile" });
  });

  it("il contenuto della coda si mostra solo con titolo valido", () => {
    expect(puoMostrareContenuto(vista())).toBe(true);
    expect(puoMostrareContenuto(vista(titolo({ revocato: true })))).toBe(false);
    expect(puoMostrareContenuto({ stato: "scaduto", titolo: titolo() })).toBe(false);
  });
});

describe("coda dietro la porta", () => {
  it("la registrazione è negata con titolo non valido e nulla viene accodato", async () => {
    const x = nuova({ titolo: titolo({ revocato: true }) });
    await expect(x.coda.accoda("prova", {})).rejects.toBeInstanceOf(AzioneNegata);
    expect(await x.archivio.elenca()).toHaveLength(0);
    const y = nuova({ titolo: null });
    await expect(y.coda.accoda("prova", {})).rejects.toMatchObject({ motivo: "assente" });
  });

  it("dopo la scadenza, entro 2 h: la visita aperta si chiude, altro no; la coda non si cancella", async () => {
    const x = nuova();
    await x.coda.accoda("arrivo", { target_id: "vis-1" }, { id: "vis-1", aperta: false });
    x.avanza(24 * ORA + TETTO_CHIUSURA_MS - 1_000);
    expect(valutaTitolo(x.stato.titolo, { sistema: x.stato.sistema, monotono: x.stato.monotono }).stato).toBe("scaduto");
    await expect(x.coda.accoda("prova", { n: 2 })).rejects.toMatchObject({ motivo: "scaduto" });
    await expect(x.coda.accoda("arrivo", { target_id: "vis-2" }, { id: "vis-2", aperta: false })).rejects.toMatchObject({ motivo: "scaduto" });
    expect((await x.archivio.elenca()).length).toBe(1); // la scadenza non ha cancellato nulla
    await x.coda.accoda("fine", { target_id: "vis-1" }, VISITA);
    expect((await x.archivio.elenca()).map((v) => v.tipo)).toEqual(["arrivo", "fine"]);
  });

  it("oltre 2 h dalla scadenza la chiusura è negata e nulla è cancellato", async () => {
    const x = nuova();
    await x.coda.accoda("arrivo", { target_id: "vis-1" }, { id: "vis-1", aperta: false });
    x.avanza(24 * ORA + TETTO_CHIUSURA_MS + 1_000);
    await expect(x.coda.accoda("fine", { target_id: "vis-1" }, VISITA)).rejects.toMatchObject({ motivo: "oltre_tetto" });
    expect(await x.archivio.elenca()).toHaveLength(1);
  });

  it("con titolo revocato la chiusura è negata", async () => {
    const x = nuova();
    x.stato.titolo = titolo({ revocato: true });
    await expect(x.coda.accoda("fine", { target_id: "vis-1" }, VISITA)).rejects.toMatchObject({ motivo: "revocato" });
    expect(await x.archivio.elenca()).toHaveLength(0);
  });
});

describe("invio solo dopo un handshake riuscito (V4)", () => {
  it("senza handshake riuscito non invia e la coda resta intatta", async () => {
    const x = nuova({ handshake: false });
    await x.coda.accoda("prova", { n: 1 });
    const spia = new Spia();
    const esito = await x.coda.sincronizza(spia);
    expect(esito.bloccato).toBe(true);
    expect(spia.chiamate).toBe(0);
    const [voce] = await x.coda.pendenti();
    expect(voce?.tentativi).toBe(0);
    x.stato.handshake = true;
    expect((await x.coda.sincronizza(spia)).confermate).toBe(1);
    expect(spia.chiamate).toBe(1);
  });

  it("con titolo revocato non invia nemmeno dopo un handshake", async () => {
    const x = nuova();
    await x.coda.accoda("prova", {});
    x.stato.titolo = titolo({ revocato: true });
    const spia = new Spia();
    expect((await x.coda.sincronizza(spia)).bloccato).toBe(true);
    expect(spia.chiamate).toBe(0);
    expect(await x.coda.pendenti()).toHaveLength(1);
  });

  it("la scadenza del titolo non cancella la coda né ferma l'invio dopo un handshake riuscito", async () => {
    const x = nuova();
    await x.coda.accoda("prova", {});
    x.avanza(30 * ORA);
    expect(await x.coda.pendenti()).toHaveLength(1);
  });

  it("sincronizza davvero con titolo scaduto e handshake riuscito: invia e conferma", async () => {
    const x = nuova();
    await x.coda.accoda("prova", {});
    x.avanza(30 * ORA); // titolo scaduto
    expect(x.porta.vista().stato).toBe("scaduto");
    const spia = new Spia();
    const esito = await x.coda.sincronizza(spia);
    expect(esito.bloccato).toBe(false);
    expect(esito.confermate).toBe(1);
    expect(spia.chiamate).toBe(1);
    expect(await x.coda.pendenti()).toHaveLength(0);
  });
});
