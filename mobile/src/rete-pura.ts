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
