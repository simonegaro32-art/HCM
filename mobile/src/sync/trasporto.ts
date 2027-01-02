/**
 * Invio delle registrazioni al server (W-OPS-007, DEC-148): `POST /me/sync/commands`, al più 50 per volta, nell'ordine della coda.
 *
 * - `applied` e `duplicate` confermano; `conflict` e `rejected` restano sul telefono finché l'operatore non li legge;
 * - `retryable`, `dependency_pending` e le voci senza esito si ritentano con lo stesso id;
 * - nessuna risposta = `ReteAssente`; 409 `handshake_richiesto` = `HandshakeRichiesto`; il resto è un errore del server.
 */
import { chiama, type Fetch } from "../rete-pura";
import type { Esito, Trasporto, VoceInviata } from "./coda";

export class ReteAssente extends Error {}
export class HandshakeRichiesto extends Error {}

/** Contenuto di una voce della coda che questo trasporto sa inviare. */
export interface DatiComando {
  readonly target_id: string;
  readonly observed_version?: number;
  readonly agreement_revision?: number;
  /** Ora del server stimata quando la cosa è avvenuta. */
  readonly occurred_at: string;
  readonly payload: Readonly<Record<string, string>>;
}

const TIPO = /^(visit|checklist|incident|shift|address|chat)\./;
const CONFERMATO = new Set(["applied", "duplicate"]);

function leggiEsito(r: unknown): Esito | null {
  if (typeof r !== "object" || r === null) return null;
  const { client_event_id: id, outcome, code, received_at } = r as Record<string, unknown>;
  if (typeof id !== "string") return null;
  const motivo = typeof code === "string" ? code : "sconosciuto";
  const ms = typeof received_at === "string" ? Date.parse(received_at) : NaN;
  const ricevuta = Number.isFinite(ms) ? { ricevuta: ms } : {};
  if (CONFERMATO.has(String(outcome))) return { id, esito: outcome === "applied" ? "applicato" : "duplicato", ...ricevuta };
  if (outcome === "conflict") return { id, esito: "conflitto", motivo, ...ricevuta };
  if (outcome === "rejected") return { id, esito: "rifiutato", motivo };
  if (outcome === "dependency_pending") return { id, esito: "attesa", motivo };
  return null;
}

export function trasportoHttp(baseUrl: string, fetch: Fetch): Trasporto {
  async function manda(voci: readonly VoceInviata[]): Promise<Esito[]> {
    const commands = voci.map((v) => ({ client_event_id: v.id, schema_version: 1, type: v.tipo, ...(v.dati as DatiComando), ...(v.daVerificare ? { to_review: true } : {}) }));
    const x = await chiama(fetch, `${baseUrl}/api/v1/me/sync/commands`, {
      method: "POST",
      headers: { "content-type": "application/json", "X-HCM-Client": "android" },
      body: JSON.stringify({ commands }),
    });
    if (x === null) throw new ReteAssente("il server non risponde");
    const { r, corpo } = x;
    if (r.status === 409 && (corpo as { code?: unknown } | null)?.code === "handshake_richiesto") throw new HandshakeRichiesto("handshake richiesto");
    if (r.status === 422) {
      // Una voce che il server non sa leggere non deve fermare per sempre le altre: si trova inviandole una alla volta.
      if (voci.length === 1) return [{ id: voci[0]!.id, esito: "rifiutato", motivo: "comando_non_valido" }];
      const esiti: Esito[] = [];
      for (const v of voci) {
        try {
          esiti.push(...(await manda([v])));
        } catch {
          break; // le altre restano in coda, nell'ordine
        }
        if (!esiti.some((e) => e.id === v.id)) break;
      }
      return esiti;
    }
    const risultati = (corpo as { results?: unknown } | null)?.results;
    if (!r.ok || !Array.isArray(risultati)) throw new Error(`invio non riuscito: ${r.status}`);
    return risultati.map(leggiEsito).filter((e): e is Esito => e !== null);
  }
  return {
    async invia(voci) {
      // Voci di prova delle versioni precedenti: il server non le conosce.
      const note = voci.filter((v) => TIPO.test(v.tipo));
      const altre = voci.filter((v) => !TIPO.test(v.tipo)).map((v): Esito => ({ id: v.id, esito: "rifiutato", motivo: "tipo_non_supportato" }));
      return note.length === 0 ? altre : [...altre, ...(await manda(note))];
    },
  };
}
