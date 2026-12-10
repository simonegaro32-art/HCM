// Link delle email (DEC-27/DEC-38: in M04 le email sono finte, il link arriva come URL dell'hub). Il token sta nel
// frammento (`/recupero#t=...`, `/verifica-email#t=...`): il frammento non parte mai verso il server ne verso i log.
// Si legge una sola volta all'avvio e l'indirizzo viene subito ripulito; il token non va in storage ne in console.

export type LinkEmail = { tipo: "recupero" | "verifica-email"; token: string };

const PERCORSI: Record<string, LinkEmail["tipo"]> = { "/recupero": "recupero", "/verifica-email": "verifica-email" };

/** Legge il token dal frammento e toglie percorso e frammento dalla barra dell'indirizzo. `null` se non e un link. */
export function leggiLinkDaUrl(
  luogo: Pick<Location, "pathname" | "hash" | "search">,
  storia: Pick<History, "replaceState">,
): LinkEmail | null {
  const tipo = PERCORSI[luogo.pathname.replace(/\/+$/, "")];
  if (!tipo) return null;
  const token = new URLSearchParams(luogo.hash.replace(/^#/, "")).get("t")?.trim() ?? "";
  storia.replaceState(null, "", "/"); // anche se il token manca: un link rotto non deve restare nella barra
  return token ? { tipo, token } : null;
}
