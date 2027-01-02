// Archivio e ricerca nell'hub (W-CHT-020, W-CHT-007; CA-CHT-020-01, CA-CHT-007-01): parole e filtri, dove si è trovato, che cosa non si è
// potuto guardare, messaggi vicini, ritorno ai risultati. Server finto, dati sintetici.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import App from "../../src/App";
import { creaClient } from "../../src/api/client";
import { OPA } from "./datiVisite";
import { creaServitore, problema, sedeA, type Opzioni } from "./servitore";
import { allegato, conversazione, messaggio, trovato } from "./servitoreHub";

afterEach(cleanup);

async function avvia(hub: Opzioni["hub"]) {
  const s = creaServitore({ sedi: [sedeA], autenticato: true, contesto: sedeA.id, hub: hub! });
  render(<App client={creaClient("http://api.prova", s.fetchFinto)} />);
  fireEvent.click(await screen.findByRole("button", { name: /^Messaggi/ }));
  fireEvent.click(await screen.findByRole("button", { name: "Cerca nell'archivio" }));
  await waitFor(() => expect(ricerche(s)).toHaveLength(1));
  return s;
}
type Server = ReturnType<typeof creaServitore>;
const ricerche = (s: Server) => s.hub.chiamate.filter((c) => c.coda === "/chat/search").map((c) => Object.fromEntries(c.query));
const cerca = () => fireEvent.click(within(screen.getByRole("main")).getByRole("button", { name: "Cerca" })); // non quello del menu
const clic = (nome: RegExp | string) => fireEvent.click(screen.getByRole("button", { name: nome }));
const scegli = (etichetta: string, valore: string) => fireEvent.change(screen.getByLabelText(etichetta), { target: { value: valore } });
const risultati = async () => within(await screen.findByRole("list", { name: "Risultati" })).getAllByRole("heading", { level: 3 }).map((h) => h.textContent);

test("si apre con l'archivio più recente; parole e filtri vanno al server e si possono togliere", async () => {
  const s = await avvia({ archivio: [{ items: [trovato(1)] }, {}, { items: [trovato(1)] }] });
  expect(await risultati()).toEqual(["Neri Anna: canale della sede"]);
  expect(ricerche(s)).toEqual([{}]);
  scegli("Parole da cercare (facoltative)", "  guanti ");
  scegli("Dove", "sede");
  scegli("Operatore", OPA);
  scegli("Dal giorno", "2026-12-01");
  scegli("Al giorno", "2026-12-14");
  scegli("Allegati", "pdf");
  scegli("Urgenza", "risolta");
  expect(ricerche(s)).toHaveLength(1); // si cerca solo premendo
  cerca();
  await screen.findByText("Nessun risultato. Prova con meno parole o meno filtri.");
  expect(ricerche(s)[1]).toEqual({ q: "guanti", kind: "sede", operator: OPA, from: "2026-12-01", to: "2026-12-14", attachment: "pdf", urgent: "risolta" });
  clic("Togli parole e filtri");
  await waitFor(() => expect(ricerche(s)[2]).toEqual({}));
  expect((screen.getByLabelText("Dove") as HTMLSelectElement).value).toBe("");
});

test("si dice in quale file si è trovato e che cosa non si è potuto guardare", async () => {
  const [a, b] = [allegato(1, "verbale.pdf"), allegato(2, "altro.pdf")];
  await avvia({ archivio: [{}, { items: [trovato(1, { attachments: [a, b], found_in_files: [a.id] }), trovato(2, { kind: "annuncio", title: "Orario", operator_name: null, archived_at: "2026-12-10T08:00:00Z" })], pending_files: 1, partial_files: 1, unreadable_files: 2 }, { searches_files: false }] });
  scegli("Parole da cercare (facoltative)", "guanti");
  cerca();
  await screen.findByText("Trovato dentro il file «verbale.pdf».");
  expect(await risultati()).toEqual(["Neri Anna: canale della sede", "Annuncio: Orario"]);
  expect(screen.getByText(/^Attenzione: 1 allegato non è ancora stato letto e per ora si trova solo dal nome/)).toBeTruthy();
  expect(screen.getAllByText(/^In archivio dal .*: non vale più\.$/)).toHaveLength(1);
  expect(screen.getByText(/^1 allegato è stato letto solo in parte/)).toBeTruthy();
  expect(screen.getByText(/^2 allegati non si riescono a leggere e si trovano solo dal nome/)).toBeTruthy();
  expect(screen.getAllByRole("button", { name: "Apri la conversazione" })).toHaveLength(1); // un annuncio non ne ha
  cerca();
  await screen.findByText(/^Con il tuo accesso la ricerca guarda i testi e i nomi dei file/);
});

test("messaggi vicini, conversazione e ritorno ai risultati", async () => {
  const c = conversazione(1, Array.from({ length: 30 }, (_, i) => messaggio(i + 1, `Numero ${i + 1}`)), { letti: 30 });
  const s = await avvia({ chat: [c], archivio: [{ items: [trovato(10, { id: c.messaggi[9]!.id, body: "Numero 10" })] }] });
  fireEvent.click(await screen.findByRole("button", { name: "Leggi i messaggi vicini" }));
  const zona = within(await screen.findByRole("region", { name: "Messaggi vicini" }));
  expect(zona.getAllByText(/^Numero/).map((x) => x.textContent)).toEqual(Array.from({ length: 11 }, (_, i) => `Numero ${i + 5}`));
  expect(zona.getAllByText(/quello trovato/)).toHaveLength(1);
  expect(s.hub.chiamate.some((x) => x.coda.endsWith("/read-cursor"))).toBe(false); // rileggere da qui non segna letto
  clic("Apri la conversazione");
  await screen.findByRole("heading", { name: "Neri Anna: canale della sede" });
  expect(screen.queryByRole("heading", { name: "Cercare nell'archivio" })).toBeNull();
  clic("Torna ai risultati della ricerca");
  expect(document.activeElement?.textContent).toBe("Cercare nell'archivio");
  expect(screen.getByRole("region", { name: "Messaggi vicini" })).toBeTruthy(); // com'era
  expect(ricerche(s)).toHaveLength(1);
  clic("Torna ai messaggi");
  expect(document.activeElement?.textContent).toBe("Messaggi con gli operatori");
});

test("i più vecchi si aggiungono senza doppioni, con i filtri della ricerca fatta", async () => {
  const s = await avvia({ archivio: [{}, { items: [trovato(3), trovato(2)], next_cursor: "dopo" }, { items: [trovato(2), trovato(1)] }] });
  scegli("Parole da cercare (facoltative)", "uno");
  cerca();
  await screen.findByText(/^I più recenti: 2 risultati/);
  scegli("Parole da cercare (facoltative)", "altro"); // scritto e non cercato
  clic("Mostra i più vecchi");
  await screen.findByText(/^3 risultati/);
  expect(ricerche(s)[2]).toEqual({ q: "uno", cursor: "dopo" });
  expect(screen.queryByRole("button", { name: "Mostra i più vecchi" })).toBeNull();
});

test("errori: si dice che cosa correggere, e i risultati di prima non restano sotto", async () => {
  const non = (campo: string, codice: string) => () => new Response(JSON.stringify({ type: "about:blank", title: "x", status: 422, code: "dato_non_valido", correlation_id: "c-1", field_errors: [{ field: campo, code: codice }] }), { status: 422, headers: { "Content-Type": "application/json" } });
  const primo = () => new Response(JSON.stringify({ items: [trovato(1)], next_cursor: null, searches_files: true, pending_files: 0, partial_files: 0, unreadable_files: 0, as_of: "2026-12-14T09:05:00Z" }), { status: 200, headers: { "Content-Type": "application/json" } });
  await avvia({ forza: { "GET /chat/search": [primo, non("q", "ricerca_senza_parole"), non("to", "periodo_non_valido"), () => Promise.reject(new TypeError("rete")), () => problema(403, "permesso_negato")] } });
  await risultati();
  for (const atteso of [/da una a otto parole/, /il periodo non è valido/, /non raggiungibile|connessione|server/i, /non consente di cercare/]) {
    cerca();
    await waitFor(() => expect(screen.getByRole("alert").textContent).toMatch(atteso));
    expect(screen.queryByRole("list", { name: "Risultati" })).toBeNull();
  }
});
