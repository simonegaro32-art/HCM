/**
 * Archivi per account (titolo offline, marcatura di revoca) con indice persistente degli account che hanno scritto
 * qualcosa (W-SEC-007, DEC-44). SecureStore non elenca le chiavi: senza indice il wipe non saprebbe cancellare i dati
 * di un account diverso da quello corrente. Logica pura: il contenitore chiave/valore è iniettato.
 *
 * Ordine: l'account si registra nell'indice PRIMA della scrittura, così un arresto a metà può lasciare una voce
 * d'indice in più (innocua) ma mai un dato senza voce d'indice. La cancellazione toglie l'indice per ultimo.
 */
import type { ArchivioRevocaPendente, ArchivioTitolo, Identita } from "./gestore-pura";

export interface ContenitoreChiavi {
  leggi(chiave: string): Promise<string | null>;
  salva(chiave: string, valore: string): Promise<void>;
  cancella(chiave: string): Promise<void>;
}

export const CHIAVE_INDICE_AMBITI = "hcm.ambiti.v1";

const pulisci = (s: string) => s.replace(/[^A-Za-z0-9._-]/g, "_");
export const chiaveTitolo = (i: Identita) => pulisci(`hcm.titolo.v1.${i.tenantId}.${i.accountId}`);
export const chiaveRevoca = (i: Identita) => pulisci(`hcm.revoca.pendente.v1.${i.tenantId}.${i.accountId}`);

export interface ArchiviPerAmbito {
  readonly titolo: ArchivioTitolo;
  readonly revoca: ArchivioRevocaPendente;
  /** Cancella titolo e marcatura di revoca di TUTTI gli account registrati, poi l'indice. Idempotente. */
  cancellaTutti(): Promise<void>;
}

export function creaArchiviPerAmbito(kv: ContenitoreChiavi): ArchiviPerAmbito {
  const leggiIndice = async (): Promise<Identita[]> => {
    const grezzo = await kv.leggi(CHIAVE_INDICE_AMBITI);
    if (grezzo === null) return [];
    try {
      const v = JSON.parse(grezzo) as unknown;
      if (!Array.isArray(v)) return [];
      return v.flatMap((e: unknown) => {
        const o = e as { tenantId?: unknown; accountId?: unknown } | null;
        return o !== null && typeof o === "object" && typeof o.tenantId === "string" && typeof o.accountId === "string"
          ? [{ tenantId: o.tenantId, accountId: o.accountId }]
          : [];
      });
    } catch {
      return [];
    }
  };
  // Scritture dell'indice serializzate: due registrazioni ravvicinate non si perdono.
  let coda: Promise<unknown> = Promise.resolve();
  const registra = (i: Identita): Promise<void> => {
    const lavoro = coda.then(async () => {
      const indice = await leggiIndice();
      if (indice.some((e) => e.tenantId === i.tenantId && e.accountId === i.accountId)) return;
      await kv.salva(CHIAVE_INDICE_AMBITI, JSON.stringify([...indice, { tenantId: i.tenantId, accountId: i.accountId }]));
    });
    coda = lavoro.catch(() => undefined);
    return lavoro;
  };
  return {
    titolo: {
      leggi: (i) => kv.leggi(chiaveTitolo(i)),
      salva: async (i, v) => {
        await registra(i);
        await kv.salva(chiaveTitolo(i), v);
      },
      cancella: (i) => kv.cancella(chiaveTitolo(i)),
    },
    revoca: {
      leggi: async (i) => (await kv.leggi(chiaveRevoca(i))) !== null,
      imposta: async (i) => {
        await registra(i);
        await kv.salva(chiaveRevoca(i), "1");
      },
      cancella: (i) => kv.cancella(chiaveRevoca(i)),
    },
    cancellaTutti: async () => {
      await coda;
      for (const i of await leggiIndice()) {
        await kv.cancella(chiaveTitolo(i));
        await kv.cancella(chiaveRevoca(i));
      }
      await kv.cancella(CHIAVE_INDICE_AMBITI);
    },
  };
}
