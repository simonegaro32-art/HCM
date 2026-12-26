/** Una chiamata al server con un'attesa massima: con una rete pessima non si aspetta per sempre. */
export type Fetch = (input: string, init?: RequestInit) => Promise<Response>;

export const ATTESA_MS = 20_000;

/** `null`: nessuna risposta entro `ATTESA_MS`, vale come senza rete. */
export async function chiama(fetch: Fetch, url: string, init: RequestInit): Promise<{ r: Response; corpo: unknown } | null> {
  const c = new AbortController();
  let fine: ReturnType<typeof setTimeout> | undefined;
  // la corsa ferma l'attesa anche se è il rinnovo della sessione, dentro `fetch`, a non rispondere
  const scaduta = new Promise<null>((ok) => {
    fine = setTimeout(() => {
      c.abort();
      ok(null);
    }, ATTESA_MS);
  });
  const lettura = async () => {
    try {
      const r = await fetch(url, { ...init, signal: c.signal });
      return { r, corpo: (await r.json().catch(() => null)) as unknown };
    } catch {
      return null;
    }
  };
  try {
    return await Promise.race([lettura(), scaduta]);
  } finally {
    clearTimeout(fine);
  }
}

/**
 * Il `fetch` della sessione con un limite di tempo su OGNI chiamata, rinnovo e controllo dell'accesso compresi: sono promesse
 * condivise, e una sola che non finisce mai fermerebbe tutti gli invii. Il limite vale anche per la lettura del corpo.
 */
export function conLimite(http: typeof fetch, limite = ATTESA_MS): typeof fetch {
  return async (input, init) => {
    const c = new AbortController();
    const esterno = init?.signal ?? (typeof input === "object" && "signal" in input ? input.signal : null);
    if (esterno?.aborted) c.abort();
    else esterno?.addEventListener("abort", () => c.abort());
    const scaduta = new Promise<never>((_, no) => {
      setTimeout(() => {
        c.abort();
        no(new TypeError("nessuna risposta in tempo"));
      }, limite);
    });
    scaduta.catch(() => undefined); // se la risposta è già arrivata non interessa a nessuno
    return Promise.race([http(input, { ...init, signal: c.signal }), scaduta]);
  };
}
