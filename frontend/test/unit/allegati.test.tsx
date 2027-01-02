// File nei messaggi e negli annunci dell'hub (W-CHT-003, W-CHT-010; CA-CHT-003-01): si parte solo con i file pronti, rifiuti spiegati,
// niente doppioni, ciò che è scelto resta cambiando pagina, si apre solo su richiesta. Server finto, dati sintetici.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import App from "../../src/App";
import { creaClient } from "../../src/api/client";
import { anteprima, dimensione, MAX_BYTE, nonAmmesso } from "../../src/messaggi/file";
import { creaServitore, problema, sedeA, type Opzioni } from "./servitore";
import { allegato, annuncio, conversazione, messaggio } from "./servitoreHub";
import { apriPagina } from "./menu";

const creati: Blob[] = [];
beforeEach(() => {
  creati.length = 0;
  URL.createObjectURL = vi.fn((b: Blob) => `blob:prova/${creati.push(b)}`) as typeof URL.createObjectURL;
  URL.revokeObjectURL = vi.fn();
});
afterEach(() => { cleanup(); vi.useRealTimers(); vi.restoreAllMocks(); });

function avvia(hub: Opzioni["hub"]) {
  const s = creaServitore({ sedi: [sedeA], autenticato: true, contesto: sedeA.id, hub: hub! });
  render(<App client={creaClient("http://api.prova", s.fetchFinto)} />);
  return s;
}
type Server = ReturnType<typeof avvia>;
const clic = (nome: RegExp | string) => fireEvent.click(screen.getByRole("button", { name: nome }));
const apri = async (nome: RegExp | string) => fireEvent.click(await screen.findByRole("button", { name: nome }));
const scegli = (...file: File[]) => fireEvent.change(screen.getByLabelText(/^Allegati \(/), { target: { files: file } });
const pdf = (nome = "turni.pdf", testo = "%PDF-1.7") => new File([testo], nome, { type: "" });
const invia = () => screen.getByRole("button", { name: "Invia" }) as HTMLButtonElement;
const da = (s: Server, coda: string) => s.hub.chiamate.filter((c) => c.metodo === "POST" && c.coda === coda);
const daMandare = () => within(screen.getByRole("list", { name: "File da mandare" }));
const risposta = (stato: "pronto" | "in_verifica" | "rifiutato") => () => Promise.resolve(new Response(JSON.stringify({ client_file_id: "x", state: stato, name: "a.pdf", media_type: "application/pdf", size_bytes: 1 }), { status: 200, headers: { "Content-Type": "application/json" } }));
const rete = () => Promise.reject(new TypeError("rete"));
const chat = () => conversazione(1, [messaggio(1, "Ciao")]);

test("si manda anche solo un file; il nome non va nell'indirizzo; il messaggio parte quando è pronto", async () => {
  let libera = () => undefined as void;
  const attesa = new Promise<void>((r) => { libera = r; });
  const s = avvia({ chat: [chat()], forza: { "POST /files": [async () => { await attesa; return problema(503, "x"); }] } });
  await apri(/^Messaggi/);
  await apri(/Neri Anna/);
  expect(invia().disabled).toBe(true);
  scegli(pdf("Turni è.pdf"));
  await daMandare().findByText("Caricamento in corso…");
  expect(invia().disabled).toBe(true);
  libera();
  await daMandare().findByText(/il servizio degli allegati non è disponibile/);
  expect(invia().disabled).toBe(true);
  clic("Riprova Turni è.pdf");
  await daMandare().findByText("Pronto");
  const [a, b] = da(s, "/files");
  expect(a!.query.get("client_file_id")).toBe(b!.query.get("client_file_id"));
  expect([...b!.query.keys()]).toEqual(["client_file_id"]);
  expect(b!.corpo).toEqual({ byte: 8, tipo: "application/pdf", nome: "Turni è.pdf" });
  fireEvent.click(invia());
  await waitFor(() => expect(within(screen.getByRole("log")).getByText("Turni è.pdf")).toBeTruthy());
  expect(da(s, "/conversations/messages")[0]!.corpo).toMatchObject({ body: "", attachments: [b!.query.get("client_file_id")] });
  expect(screen.queryByRole("list", { name: "File da mandare" })).toBeNull();
  await screen.findByRole("button", { name: /Neri Anna.*1 allegato/ });
});

test("i file scelti restano cambiando conversazione, anche se intanto finiscono di arrivare", async () => {
  let libera = () => undefined as void;
  const attesa = new Promise<void>((r) => { libera = r; });
  avvia({ chat: [chat()], forza: { "POST /files": [async () => { await attesa; return risposta("pronto")(); }] } });
  await apri(/^Messaggi/);
  await apri(/Neri Anna/);
  scegli(pdf());
  await apriPagina("annunci");
  await apri(/^Messaggi/);
  await apri(/Neri Anna/);
  await daMandare().findByText("Caricamento in corso…");
  libera();
  await daMandare().findByText("Pronto");
  clic("Togli turni.pdf");
  expect(screen.queryByRole("list", { name: "File da mandare" })).toBeNull();
  expect(document.activeElement).toBe(screen.getByLabelText(/^Allegati \(/));
});

test("antivirus fermo: si aspetta e si richiede da soli; un file rifiutato non si manda", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const s = avvia({ chat: [chat()], forza: { "POST /files": [risposta("in_verifica"), risposta("rifiutato")], "POST /files/check": [rete, risposta("pronto")] } });
  await apri(/^Messaggi/);
  await apri(/Neri Anna/);
  scegli(pdf("a.pdf"));
  await daMandare().findByText(/Controllo antivirus in corso/);
  expect(invia().disabled).toBe(true);
  await act(() => vi.advanceTimersByTimeAsync(5_000));
  await daMandare().findByText(/Controllo antivirus in corso/); // senza rete resta com'è
  await act(() => vi.advanceTimersByTimeAsync(5_000));
  await daMandare().findByText("Pronto");
  expect(invia().disabled).toBe(false);
  scegli(pdf("b.pdf"));
  await daMandare().findByText(/controllo antivirus ha trovato un problema/);
  expect(screen.queryByRole("button", { name: "Riprova b.pdf" })).toBeNull();
  expect(invia().disabled).toBe(true);
  clic("Togli b.pdf");
  expect(invia().disabled).toBe(false);
  expect(da(s, "/conversations/messages")).toHaveLength(0);
});

test("formati, dimensione e numero si dicono prima di caricare", async () => {
  const s = avvia({ chat: [chat()] });
  await apri(/^Messaggi/);
  await apri(/Neri Anna/);
  scegli(pdf("programma.exe"), pdf("vuoto.pdf", ""));
  await daMandare().findByText(/non è una foto JPG o PNG/);
  daMandare().getByText("Errore: il file è vuoto.");
  expect(da(s, "/files")).toHaveLength(0);
  scegli(pdf("1.pdf"), pdf("2.pdf"), pdf("3.pdf"), pdf("4.pdf"));
  await screen.findByText(/al più 5 allegati/);
  expect(daMandare().getAllByRole("listitem")).toHaveLength(5);
  expect((screen.getByLabelText(/^Allegati \(/) as HTMLInputElement).disabled).toBe(true);
  expect(nonAmmesso({ name: "a.JPG", size: MAX_BYTE })).toBeUndefined();
  expect(nonAmmesso({ name: "a.jpg", size: MAX_BYTE + 1 })).toContain("10 MB");
});

test("dopo una risposta persa lo stesso contenuto è lo stesso invio, con altri file è un altro", async () => {
  const s = avvia({ chat: [chat()], forza: { "POST /conversations/messages": [rete, rete] } });
  await apri(/^Messaggi/);
  await apri(/Neri Anna/);
  scegli(pdf("a.pdf"));
  await daMandare().findByText("Pronto");
  fireEvent.click(invia());
  await screen.findByText(/non arriverà due volte/);
  fireEvent.click(invia());
  await waitFor(() => expect(da(s, "/conversations/messages")).toHaveLength(2));
  await waitFor(() => expect(invia().disabled).toBe(false));
  scegli(pdf("b.pdf"));
  await waitFor(() => expect(daMandare().getAllByText("Pronto")).toHaveLength(2));
  fireEvent.click(invia());
  await waitFor(() => expect(da(s, "/conversations/messages")).toHaveLength(3));
  const [a, b, c] = da(s, "/conversations/messages").map((x) => x.corpo!["client_message_id"]);
  expect(a).toBe(b);
  expect(c).not.toBe(a);
});

test("un allegato scaduto si scopre inviando e si dice quale", async () => {
  avvia({ chat: [chat()], forza: { "POST /conversations/messages": [() => Promise.resolve(problema(409, "allegato_non_pronto"))], "POST /files/check": [() => Promise.resolve(problema(404, "risorsa_non_disponibile"))] } });
  await apri(/^Messaggi/);
  await apri(/Neri Anna/);
  scegli(pdf());
  await daMandare().findByText("Pronto");
  fireEvent.click(invia());
  await screen.findByText(/un allegato non è più pronto/);
  await daMandare().findByText(/passato troppo tempo/);
  expect(invia().disabled).toBe(true);
});

test("i file ricevuti si aprono solo se si chiede: foto nella pagina, PDF in un'altra scheda, il resto si salva", async () => {
  const c = conversazione(1, [messaggio(1, "", { attachments: [allegato(1, "scala.jpg", "image/jpeg"), allegato(2), allegato(3, "ore.xlsx", "application/x")] })]);
  const s = avvia({ chat: [c], forza: { [`GET /files/${allegato(2).id}/content`]: [() => Promise.resolve(problema(404, "file_non_disponibile"))] } });
  const scheda = vi.spyOn(window, "open").mockReturnValue({} as Window);
  const salvati: string[] = [];
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { salvati.push(this.download); });
  await apri(/^Messaggi/);
  await apri(/Neri Anna.*1 da leggere/);
  await screen.findByText("scala.jpg");
  const chieste = () => s.hub.chiamate.filter((x) => x.coda.endsWith("/content")).length;
  expect(chieste()).toBe(0);
  clic("Mostra scala.jpg");
  expect((await screen.findByRole("img", { name: "Foto scala.jpg" })).getAttribute("src")).toBe("blob:prova/1");
  expect(creati[0]!.type).toBe("image/jpeg");
  clic("Nascondi scala.jpg");
  expect(screen.queryByRole("img", { name: "Foto scala.jpg" })).toBeNull();
  expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:prova/1");
  clic("Apri turni.pdf");
  await screen.findByText("Errore: il file non è più disponibile per te.");
  clic("Apri turni.pdf");
  await waitFor(() => expect(scheda).toHaveBeenCalledWith("blob:prova/2", "_blank"));
  expect(salvati).toEqual([]);
  scheda.mockReturnValue(null); // il browser vieta la scheda nuova
  await waitFor(() => expect(screen.queryByText("Caricamento…")).toBeNull());
  clic("Apri turni.pdf");
  await waitFor(() => expect(salvati).toEqual(["turni.pdf"]));
  expect(screen.queryByRole("button", { name: /^(Apri|Mostra) ore.xlsx/ })).toBeNull();
  clic("Scarica ore.xlsx");
  await waitFor(() => expect(salvati).toEqual(["turni.pdf", "ore.xlsx"]));
});

test("annuncio con allegato: la bozza tiene anche i file; buttata via, spariscono", async () => {
  const s = avvia({ annunci: [annuncio(1, { attachments: [allegato(1)] })] });
  await apriPagina("annunci");
  await screen.findByRole("button", { name: "Apri turni.pdf" });
  clic("Scrivi un annuncio");
  scegli(pdf("via.pdf"));
  await daMandare().findByText("Pronto");
  clic("Butta via la bozza");
  await apri("Scrivi un annuncio");
  expect(screen.queryByRole("list", { name: "File da mandare" })).toBeNull();
  scegli(pdf("nuovo.pdf"));
  await daMandare().findByText("Pronto");
  await apri(/^Messaggi/);
  await apriPagina("annunci");
  await screen.findByRole("list", { name: "File da mandare" });
  await daMandare().findByText("Pronto");
  fireEvent.change(screen.getByLabelText(/^Titolo/), { target: { value: "Turni" } });
  fireEvent.change(screen.getByLabelText(/^Testo/), { target: { value: "Ecco i turni" } });
  clic("Pubblica l'annuncio");
  await screen.findByText("Fatto: annuncio «Turni» pubblicato.");
  await within(await screen.findByRole("article", { name: "Turni" })).findByText("nuovo.pdf");
  expect(da(s, "/announcements")[0]!.corpo!["attachments"]).toHaveLength(1);
});

test("senza permesso si vede che un file c'è, ma non si apre e non se ne mandano", async () => {
  avvia({ chat: [conversazione(1, [messaggio(1, "Ecco", { attachments: [allegato(1)] })])], chatA: { can_attach: false } });
  await apri(/^Messaggi/);
  await apri(/Neri Anna/);
  await screen.findByText("turni.pdf");
  expect(screen.queryByRole("button", { name: /turni.pdf/ })).toBeNull();
  expect(screen.queryByLabelText(/^Allegati \(/)).toBeNull();
});

test("perso il permesso, i file già scelti si vedono e si possono togliere", async () => {
  const dati: Partial<{ can_attach: boolean }> = {};
  avvia({ chat: [chat()], chatA: dati });
  await apri(/^Messaggi/);
  await apri(/Neri Anna/);
  scegli(pdf("a.pdf"));
  await daMandare().findByText("Pronto");
  dati.can_attach = false;
  await apriPagina("annunci");
  await apri(/^Messaggi/);
  await apri(/Neri Anna/);
  await screen.findByText(/non puoi più allegare/);
  expect((screen.getByLabelText(/^Allegati \(/) as HTMLInputElement).disabled).toBe(true);
  clic("Togli a.pdf");
  await waitFor(() => expect(screen.queryByLabelText(/^Allegati \(/)).toBeNull());
});

test("senza rete dopo una risposta persa si può riprovare", async () => {
  avvia({ chat: [chat()], forza: { "POST /files": [rete], "POST /files/check": [rete] } });
  await apri(/^Messaggi/);
  await apri(/Neri Anna/);
  scegli(pdf("a.pdf"));
  fireEvent.click(await screen.findByRole("button", { name: "Riprova a.pdf" }));
  await daMandare().findByText("Pronto");
});

test("troppi file in attesa o corpo arrivato a metà: si può riprovare", async () => {
  avvia({ chat: [chat()], forza: { "POST /files": [() => Promise.resolve(problema(409, "troppi_file_in_attesa")), () => Promise.resolve(problema(400, "richiesta_interrotta"))] } });
  await apri(/^Messaggi/);
  await apri(/Neri Anna/);
  scegli(pdf("a.pdf"));
  await daMandare().findByText(/riprova domani/);
  clic("Riprova a.pdf");
  await daMandare().findByText(/non è riuscito. Riprova/);
  clic("Riprova a.pdf");
  await daMandare().findByText("Pronto");
});

test("testi", () => {
  expect(dimensione(10)).toBe("1 KB");
  expect(dimensione(1.5 * 1024 * 1024)).toBe("1,5 MB");
  expect(anteprima({ preview: "Ciao", attachment_count: 0 })).toBe("Ciao");
  expect(anteprima({ preview: "Ciao", attachment_count: 2 })).toBe("Ciao (2 allegati)");
});
