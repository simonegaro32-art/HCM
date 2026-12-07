import { describe, expect, it } from "vitest";

import {
  puoMostrareContenuto,
  puoOperare,
  statoOperazione,
  TETTO_CHIUSURA_MS,
  type OperazioneAperta,
  type VistaPorta,
} from "../src/auth/porta-offline-pura";
import { TOLLERANZA_OROLOGIO_MS, valutaTitolo } from "../src/auth/titolo-offline-pura";
import { ArchivioMemoria, AzioneNegata, Coda, type Esito, type Trasporto, type VoceInviata } from "../src/sync/coda";
import { ArchivioOperazioneMemoria } from "../src/sync/operazione-aperta";
import { portaDiProva, T0, titolo } from "./aiuti-porta";

const ORA = 3_600_000;
const SCADENZA = T0 + 24 * ORA;
const AMBITO = { tenantId: "t-1", accountId: "a-1" };
const ALTRO = { tenantId: "t-1", accountId: "a-2" };

function vista(t = titolo(), sistema = T0, monotono = 0): VistaPorta {
  return { stato: valutaTitolo(t, { sistema, monotono }).stato, titolo: t };
}
const aperta: OperazioneAperta = { operazioneId: "op-1", apertaIlServerStimato: T0, apertaConGrantId: "g-1" };

function nuova(opzioni: Parameters<typeof portaDiProva>[0] = {}) {
  const p = portaDiProva(opzioni);
  let n = 0;
  const archivio = new ArchivioMemoria();
  const coda = new Coda({ ambito: AMBITO, archivio, porta: p.porta, nuovoId: () => `id-${(n += 1)}`, ora: () => p.stato.sistema });
  return { ...p, coda, archivio, operazioni: p.porta.operazioni };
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

  it("consente evento e apertura con titolo valido", () => {
    expect(puoOperare(vista(), null, "evento", i())).toEqual({ esito: "consenti" });
    expect(puoOperare(vista(), null, "apri", i())).toEqual({ esito: "consenti" });
  });

  it("nega l'apertura con titolo scaduto, revocato, assente, non disponibile", () => {
    const scaduto = vista(titolo(), SCADENZA, 24 * ORA);
    expect(puoOperare(scaduto, null, "apri", i(24 * ORA))).toEqual({ esito: "nega", motivo: "scaduto" });
    expect(puoOperare(vista(titolo({ revocato: true })), null, "apri", i())).toEqual({ esito: "nega", motivo: "revocato" });
    expect(puoOperare({ stato: "assente", titolo: null }, null, "apri", i())).toEqual({ esito: "nega", motivo: "assente" });
    expect(puoOperare({ stato: "non_disponibile", titolo: null }, null, "apri", i())).toEqual({ esito: "nega", motivo: "non_disponibile" });
  });

  it("nega l'apertura e l'evento con l'orologio indietro", () => {
    const t = titolo();
    const indietro = { sistema: T0 - TOLLERANZA_OROLOGIO_MS - 1, monotono: 0 };
    const v = { stato: valutaTitolo(t, indietro).stato, titolo: t };
    expect(v.stato).toBe("scaduto");
    expect(puoOperare(v, null, "apri", indietro)).toEqual({ esito: "nega", motivo: "orologio_indietro" });
    expect(puoOperare(v, null, "evento", indietro)).toEqual({ esito: "nega", motivo: "orologio_indietro" });
  });

  it("nega l'evento di prova con titolo non valido", () => {
    expect(puoOperare(vista(titolo({ revocato: true })), null, "evento", i())).toMatchObject({ esito: "nega" });
    expect(puoOperare({ stato: "assente", titolo: null }, null, "evento", i())).toMatchObject({ esito: "nega" });
    expect(puoOperare(vista(titolo(), SCADENZA, 24 * ORA), aperta, "evento", i(24 * ORA))).toMatchObject({ esito: "nega" });
  });

  it("nega una seconda apertura", () => {
    expect(puoOperare(vista(), aperta, "apri", i())).toEqual({ esito: "nega", motivo: "gia_aperta" });
  });

  it("dopo la scadenza si può solo chiudere, entro il tetto", () => {
    const t = titolo();
    const dentro = i(24 * ORA + TETTO_CHIUSURA_MS);
    expect(puoOperare({ stato: "scaduto", titolo: t }, aperta, "chiudi", dentro)).toEqual({ esito: "solo_chiusura" });
    const fuori = i(24 * ORA + TETTO_CHIUSURA_MS + 1);
    expect(puoOperare({ stato: "scaduto", titolo: t }, aperta, "chiudi", fuori)).toEqual({ esito: "nega", motivo: "oltre_tetto" });
    expect(puoOperare({ stato: "scaduto", titolo: t }, null, "chiudi", dentro)).toEqual({ esito: "nega", motivo: "nessuna_operazione" });
  });

  it("con titolo revocato la chiusura è negata e l'operazione è da verificare", () => {
    const v = vista(titolo({ revocato: true }));
    expect(puoOperare(v, aperta, "chiudi", i())).toEqual({ esito: "nega", motivo: "revocato" });
    expect(statoOperazione(v, aperta, i())).toBe("da_verificare");
    expect(statoOperazione(vista(), aperta, i())).toBe("in_corso");
    expect(statoOperazione(vista(), null, i())).toBe("nessuna");
    expect(statoOperazione({ stato: "scaduto", titolo: titolo() }, aperta, i(24 * ORA + ORA))).toBe("solo_chiusura");
  });

  it("il contenuto della coda si mostra solo con titolo valido", () => {
    expect(puoMostrareContenuto(vista())).toBe(true);
    expect(puoMostrareContenuto(vista(titolo({ revocato: true })))).toBe(false);
    expect(puoMostrareContenuto({ stato: "scaduto", titolo: titolo() })).toBe(false);
  });
});

describe("coda dietro la porta", () => {
  it("l'evento di prova è negato con titolo non valido e nulla viene accodato", async () => {
    const x = nuova({ titolo: titolo({ revocato: true }) });
    await expect(x.coda.accoda("prova", {})).rejects.toBeInstanceOf(AzioneNegata);
    expect(await x.archivio.elenca()).toHaveLength(0);
    const y = nuova({ titolo: null });
    await expect(y.coda.accoda("prova", {})).rejects.toMatchObject({ motivo: "assente" });
  });

  it("apertura, chiusura con titolo valido: nessun dopo_scadenza, grant dell'apertura", async () => {
    const x = nuova();
    const id = await x.coda.apriOperazione();
    expect(await x.coda.operazioneAperta()).toMatchObject({ operazioneId: id, apertaConGrantId: "g-1", apertaIlServerStimato: T0 });
    await expect(x.coda.apriOperazione()).rejects.toMatchObject({ motivo: "gia_aperta" });
    await x.coda.chiudiOperazione();
    const voci = await x.archivio.elenca();
    expect(voci.map((v) => v.tipo)).toEqual(["operazione_apri", "operazione_chiudi"]);
    expect(JSON.parse(voci[1]!.dati)).toEqual({ operazione_id: id, grant_id: "g-1" });
    expect(await x.coda.operazioneAperta()).toBeNull();
  });

  it("chiusura dopo la scadenza entro 2 h: consentita e marcata dopo_scadenza; la coda non si cancella", async () => {
    const x = nuova();
    const id = await x.coda.apriOperazione();
    await x.coda.accoda("prova", { n: 1 });
    x.avanza(24 * ORA + TETTO_CHIUSURA_MS - 1_000);
    expect(valutaTitolo(x.stato.titolo, { sistema: x.stato.sistema, monotono: x.stato.monotono }).stato).toBe("scaduto");
    await expect(x.coda.accoda("prova", { n: 2 })).rejects.toBeInstanceOf(AzioneNegata);
    await expect(x.coda.apriOperazione()).rejects.toBeInstanceOf(AzioneNegata);
    expect((await x.archivio.elenca()).length).toBe(2); // la scadenza non ha cancellato nulla
    await x.coda.chiudiOperazione();
    const voci = await x.archivio.elenca();
    expect(voci).toHaveLength(3);
    expect(JSON.parse(voci[2]!.dati)).toEqual({ operazione_id: id, grant_id: "g-1", dopo_scadenza: true });
  });

  it("oltre 2 h dalla scadenza la chiusura è negata: l'operazione resta e nulla è cancellato", async () => {
    const x = nuova();
    await x.coda.apriOperazione();
    x.avanza(24 * ORA + TETTO_CHIUSURA_MS + 1_000);
    await expect(x.coda.chiudiOperazione()).rejects.toMatchObject({ motivo: "oltre_tetto" });
    expect(await x.coda.operazioneAperta()).not.toBeNull();
    expect(await x.archivio.elenca()).toHaveLength(1);
    expect(statoOperazione(x.porta.vista(), await x.coda.operazioneAperta(), x.porta.istanti())).toBe("da_verificare");
  });

  it("con titolo revocato la chiusura è negata", async () => {
    const x = nuova();
    await x.coda.apriOperazione();
    x.stato.titolo = titolo({ revocato: true });
    await expect(x.coda.chiudiOperazione()).rejects.toMatchObject({ motivo: "revocato" });
    expect(await x.coda.operazioneAperta()).not.toBeNull();
  });

  it("il marcatore sopravvive al riavvio (stesso archivio) e quello di un altro account è ignorato", async () => {
    const operazioni = new ArchivioOperazioneMemoria();
    const a = nuova({ operazioni });
    const id = await a.coda.apriOperazione();
    // "riavvio": nuova istanza di Coda sullo stesso archivio del marcatore
    const riavviata = new Coda({ ambito: AMBITO, archivio: a.archivio, porta: a.porta, nuovoId: () => "zzz" });
    expect((await riavviata.operazioneAperta())?.operazioneId).toBe(id);
    await expect(riavviata.apriOperazione()).rejects.toMatchObject({ motivo: "gia_aperta" });
    const altro = new Coda({ ambito: ALTRO, archivio: a.archivio, porta: a.porta, nuovoId: () => "yyy" });
    expect(await altro.operazioneAperta()).toBeNull();
    await expect(altro.chiudiOperazione()).rejects.toMatchObject({ motivo: "nessuna_operazione" });
    expect((await riavviata.operazioneAperta())?.operazioneId).toBe(id);
  });

  it("al massimo un marcatore per account: salva sostituisce", async () => {
    const o = new ArchivioOperazioneMemoria();
    await o.salva(AMBITO, aperta);
    await o.salva(AMBITO, { ...aperta, operazioneId: "op-2" });
    expect((await o.leggi(AMBITO))?.operazioneId).toBe("op-2");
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
});
