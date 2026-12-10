// Impostazioni avanzate di un'azienda (UI-GP-02, W-CFG-009): disattivazione e riattivazione con motivo, conferma
// esplicita (codice riscritto) e If-Match. Fetch finto: nessuna rete, nessun dato reale. L07 su browser vero: NOT_RUN.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import { creaClienteGp } from "../../src/piattaforma/api";
import Piattaforma from "../../src/piattaforma/Piattaforma";
import { MOTIVI_DISATTIVAZIONE, MOTIVI_RIATTIVAZIONE } from "../../src/piattaforma/StatoAzienda";
import { creaServitoreGp, PWD_GP, TOTP_GP, type OpzioniGp } from "./servitoreGp";

const ID = "88888888-0000-4000-8000-000000000001";
const PERCORSO = `/api/v1/platform/tenants/${ID}/activation`;
const azienda = (status: "attivo" | "disattivato" = "attivo") => ({ id: ID, code: "AZ-OLD", name: "Azienda Vecchia", status, created_at: "2026-12-01T09:00:00+00:00", version: 3 });

afterEach(() => cleanup());

const scrivi = (etichetta: string | RegExp, valore: string) => fireEvent.change(screen.getByLabelText(etichetta), { target: { value: valore } });

async function apri(o: OpzioniGp) {
  const s = creaServitoreGp(o);
  render(<Piattaforma cliente={creaClienteGp("http://api.prova", s.fetchFinto)} />);
  await screen.findByRole("button", { name: "Accedi alla piattaforma" });
  scrivi("Nome utente", "gp.prova");
  scrivi("Password", PWD_GP);
  fireEvent.click(screen.getByRole("button", { name: "Accedi alla piattaforma" }));
  await screen.findByLabelText("Codice di verifica");
  scrivi("Codice di verifica", TOTP_GP);
  fireEvent.click(screen.getByRole("button", { name: "Verifica codice" }));
  fireEvent.click(await screen.findByRole("button", { name: "Impostazioni avanzate di AZ-OLD" }));
  return s;
}

test("i motivi della UI sono quelli del contratto, in due elenchi distinti", () => {
  expect(MOTIVI_DISATTIVAZIONE.map((m) => m.valore)).toEqual(["richiesta_cliente", "fine_rapporto", "sospetta_compromissione", "inadempimento_contrattuale", "altro_motivo_documentato"]);
  expect(MOTIVI_RIATTIVAZIONE.map((m) => m.valore)).toEqual(["richiesta_cliente", "rapporto_ripreso", "compromissione_risolta", "disattivazione_errata"]);
});

test("disattivazione: effetti spiegati, pulsante attivo solo con motivo e codice giusto, If-Match e stato dopo la risposta", async () => {
  const s = await apri({ aziende: [azienda()] });
  const modulo = await screen.findByRole("form", { name: /disattivazione/ });
  expect(modulo.textContent).toContain("tutte le sessioni");
  expect(modulo.textContent).toContain("I dati restano conservati");
  const pulsante = within(modulo).getByRole("button", { name: "Disattiva l'azienda AZ-OLD" }) as HTMLButtonElement;
  expect(pulsante.disabled).toBe(true);
  scrivi("Motivo", "fine_rapporto");
  scrivi(/riscrivi il codice/, "AZ-ALTRA");
  expect(pulsante.disabled).toBe(true); // codice sbagliato: nessuna chiamata possibile
  scrivi(/riscrivi il codice/, " az-old ");
  expect(pulsante.disabled).toBe(false);
  fireEvent.click(pulsante);
  expect((await screen.findByRole("status")).textContent).toContain("Fatto: azienda AZ-OLD disattivata");
  const chiamata = s.chiamate.find((c) => c.percorso === PERCORSO)!;
  expect(chiamata.corpo).toEqual({ active: false, reason_code: "fine_rapporto", confirm_code: "az-old" });
  expect(chiamata.ifMatch).toBe('"3"');
  expect(chiamata.autorizzazione).toBe("Bearer ticket-gp-1");
  expect(chiamata.credenziali).toBe("omit");
  const riga = await screen.findByRole("row", { name: /AZ-OLD/ });
  await waitFor(() => expect(within(riga).getByText("Disattivata")).toBeTruthy());
  expect(screen.queryByRole("form", { name: /disattivazione/ })).toBeNull();
});

test("riattivazione: motivi di riattivazione e avviso del nuovo accesso", async () => {
  const s = await apri({ aziende: [azienda("disattivato")] });
  const modulo = await screen.findByRole("form", { name: /riattivazione/ });
  expect(modulo.textContent).toContain("le sessioni di prima non tornano valide");
  const opzioni = within(modulo).getAllByRole("option").map((o) => (o as HTMLOptionElement).value).filter(Boolean);
  expect(opzioni).toEqual(MOTIVI_RIATTIVAZIONE.map((m) => m.valore));
  scrivi("Motivo", "disattivazione_errata");
  scrivi(/riscrivi il codice/, "AZ-OLD");
  fireEvent.click(within(modulo).getByRole("button", { name: "Riattiva l'azienda AZ-OLD" }));
  expect((await screen.findByRole("status")).textContent).toContain("riattivata");
  expect(s.chiamate.find((c) => c.percorso === PERCORSO)?.corpo).toMatchObject({ active: true, reason_code: "disattivazione_errata" });
});

test("409: messaggio, elenco ricaricato e modulo chiuso; nessuno stato inventato", async () => {
  const s = await apri({ aziende: [azienda()], stato: 409 });
  scrivi("Motivo", "richiesta_cliente");
  scrivi(/riscrivi il codice/, "AZ-OLD");
  fireEvent.click(screen.getByRole("button", { name: "Disattiva l'azienda AZ-OLD" }));
  expect((await screen.findByRole("alert")).textContent).toContain("è cambiato nel frattempo");
  await waitFor(() => expect(s.conteggio("GET", "/api/v1/platform/tenants")).toBe(2));
  expect(screen.queryByRole("form", { name: /disattivazione/ })).toBeNull();
  expect(within(screen.getByRole("row", { name: /AZ-OLD/ })).getByText("Attiva")).toBeTruthy();
});

test.each([[422, "non corrisponde"], [503, "non è disponibile"]])("stato %i: errore nel modulo, che resta aperto", async (stato, frase) => {
  await apri({ aziende: [azienda()], stato });
  scrivi("Motivo", "richiesta_cliente");
  scrivi(/riscrivi il codice/, "AZ-OLD");
  fireEvent.click(screen.getByRole("button", { name: "Disattiva l'azienda AZ-OLD" }));
  expect((await screen.findByRole("alert")).textContent).toContain(frase);
  expect(screen.getByRole("form", { name: /disattivazione/ })).toBeTruthy();
  expect(screen.queryByRole("status")).toBeNull();
});

test("401 anche dopo il rinnovo: si torna all'accesso del gestore", async () => {
  await apri({ aziende: [azienda()], stato: 401, rinnovo: 401 });
  scrivi("Motivo", "richiesta_cliente");
  scrivi(/riscrivi il codice/, "AZ-OLD");
  fireEvent.click(screen.getByRole("button", { name: "Disattiva l'azienda AZ-OLD" }));
  expect(await screen.findByRole("button", { name: "Accedi alla piattaforma" })).toBeTruthy();
});
