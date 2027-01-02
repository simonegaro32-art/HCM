// Muoversi nel menu come fa una persona: sezione, poi pagina. Il percorso lo dice src/menu/voci.ts, cosi le prove non lo ripetono.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { expect } from "vitest";
import { CERCA, IMPOSTAZIONI, SEZIONI, type Pagina } from "../../src/menu/voci";
import { NOMI } from "../../src/testi/parole";

const inizia = (testo: string) => new RegExp(`^${testo}( \\(.*\\))?$`);
const sezioni = () => within(screen.getByRole("navigation", { name: "Sezioni" }));

function gruppoDi(p: Pagina) {
  const sezione = [...SEZIONI, CERCA].find((g) => g.pagine.includes(p));
  const voce = IMPOSTAZIONI.find((g) => g.pagine.includes(p));
  return { primo: sezione?.nome ?? "Impostazioni", gruppo: (sezione ?? voce)!, inImpostazioni: !sezione };
}
/** Apre la sezione della pagina; falso se per questa persona la sezione non c'e. */
function apriSezione(p: Pagina): boolean {
  const { primo, gruppo, inImpostazioni } = gruppoDi(p);
  const s = sezioni().queryByRole("button", { name: inizia(primo) });
  if (!s) return false;
  fireEvent.click(s);
  if (!inImpostazioni) return true;
  const voce = screen.queryByRole("button", { name: gruppo.nome });
  if (voce) fireEvent.click(voce);
  return voce !== null;
}
const aperta = () => screen.getByRole("main").dataset["pagina"];
const nellaSezione = (p: Pagina) => {
  const nav = screen.queryByRole("navigation", { name: `Pagine di ${gruppoDi(p).gruppo.nome}` });
  return nav && within(nav).queryByRole("button", { name: inizia(NOMI[p]) });
};
export function vaiA(p: Pagina) {
  expect(apriSezione(p), `sezione di «${NOMI[p]}»`).toBe(true);
  const voce = nellaSezione(p);
  if (voce) fireEvent.click(voce);
  expect(aperta(), `pagina «${NOMI[p]}»`).toBe(p);
}
export async function apriPagina(p: Pagina) {
  await waitFor(() => expect(sezioni().getByRole("button", { name: inizia(gruppoDi(p).primo) })).toBeTruthy());
  vaiA(p);
}
/** La pagina si raggiunge dal menu? Apre la sua sezione per guardare. */
export function haPagina(p: Pagina): boolean {
  return apriSezione(p) && (nellaSezione(p) !== null || aperta() === p); // una pagina sola: la sezione la apre subito
}
export function esci() {
  vaiA("mio");
  fireEvent.click(screen.getByRole("button", { name: "Esci" }));
}
