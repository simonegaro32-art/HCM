// Trasferimenti tra sedi (W-STA-002, DEC-72/73, HCM-09 UI-RES-02): sede e trasferimenti nel dettaglio operatore, sola
// lettura dalla destinazione, richieste in arrivo e in uscita, creazione per persona o figura; 403/404/409/412/422,
// stati vuoto/caricamento/errore, ora locale della sede e risposte superate. Fetch finto, nessuna rete, dati sintetici.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { creaClient } from "../../src/api/client";
import { ProviderSede, type ContestoSede } from "../../src/contesto/sede";
import Operatori from "../../src/pagine/Operatori";
import { daOraLocale, quandoSede } from "../../src/trasferimenti/ora";
import { json, problema, sedeA, sedeB, TENANT } from "./servitore";
import { Q } from "./servitoreOperatori";
import { ass, CAND1, CAND2, creaServitoreTrasferimenti, OP1, OP2, OP_OSPITE, rich, sedeC, type OpzioniTrasferimenti } from "./servitoreTrasferimenti";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const radice = `/api/v1/tenants/${TENANT}/sites/${sedeA.id}`;

function monta(opz: OpzioniTrasferimenti = {}) {
  const s = creaServitoreTrasferimenti(opz);
  const sessioneScaduta = vi.fn();
  const sedeNonValida = vi.fn();
  const suNegato = vi.fn();
  const contesto: ContestoSede = { tenantId: TENANT, accountId: "22222222-2222-4222-8222-222222222222", sede: sedeA, leggiBozza: () => "", scriviBozza: () => undefined, sessioneScaduta, sedeNonValida };
  const client = creaClient("http://api.prova", s.fetchFinto);
  render(<ProviderSede value={contesto}><Operatori client={client} suNegato={suNegato} /></ProviderSede>);
  return { ...s, sessioneScaduta, sedeNonValida, suNegato };
}
const clic = (n: string | RegExp) => fireEvent.click(screen.getByRole("button", { name: n }));
const scrivi = (etichetta: string | RegExp, valore: string) => fireEvent.change(screen.getByLabelText(etichetta), { target: { value: valore } });
const apri = async (nome: RegExp) => { fireEvent.click(await screen.findByRole("button", { name: nome })); await screen.findByRole("heading", { name: /^Operatore / }); };
const sezione = async () => within(await screen.findByRole("region", { name: "Sede e trasferimenti" }));
const vaiRichieste = async () => { fireEvent.click(await screen.findByRole("button", { name: "Richieste di trasferimento" })); await screen.findByRole("heading", { name: "Richieste di trasferimento" }); };
const ultima = (s: { chiamate: { metodo: string }[] }, metodo: string) => s.chiamate.filter((c) => c.metodo === metodo).at(-1) as { metodo: string; percorso: string; ifMatch: string | null; corpo?: Record<string, unknown>; query: string };

const PROGRAMMATO = ass("f0000000-0000-4000-8000-000000000001", "2026-12-20T07:00:00Z", "2026-12-27T17:00:00Z");
const IN_CORSO = ass("f0000000-0000-4000-8000-000000000002", "2026-12-11T07:00:00Z", "2026-12-14T17:00:00Z", { version: 3 });
const FINITO = ass("f0000000-0000-4000-8000-000000000003", "2026-12-01T07:00:00Z", "2026-12-05T17:00:00Z", { ended_early: true });

// --- Ora locale della sede ---

test("ora locale: l'offset e quello del fuso della sede (inverno, estate, mezz'ora) e un'ora inesistente si rifiuta", () => {
  expect(daOraLocale("2026-12-20T08:00", "Europe/Rome")).toMatchObject({ tipo: "ok", iso: "2026-12-20T08:00:00+01:00" });
  expect(daOraLocale("2026-07-15T08:00", "Europe/Rome")).toMatchObject({ tipo: "ok", iso: "2026-07-15T08:00:00+02:00" });
  expect(daOraLocale("2026-12-20T08:00", "Asia/Kolkata")).toMatchObject({ tipo: "ok", iso: "2026-12-20T08:00:00+05:30" });
  expect(daOraLocale("2026-12-20T08:00", "America/Sao_Paulo")).toMatchObject({ tipo: "ok", iso: "2026-12-20T08:00:00-03:00" });
  // salto dell'ora legale (2027-03-28 alle 02:00 sono le 03:00): 02:30 non esiste
  expect(daOraLocale("2027-03-28T02:30", "Europe/Rome")).toEqual({ tipo: "errore", motivo: "inesistente" });
  // fine dell'ora legale (2026-10-25): 02:30 si ripete, vale la prima volta (+02:00)
  expect(daOraLocale("2026-10-25T02:30", "Europe/Rome")).toMatchObject({ iso: "2026-10-25T02:30:00+02:00" });
  expect(daOraLocale("", "Europe/Rome")).toEqual({ tipo: "errore", motivo: "mancante" });
  const ok = daOraLocale("2026-12-20T08:00", "Europe/Rome");
  expect(ok.tipo === "ok" && new Date(ok.iso).toISOString()).toBe("2026-12-20T07:00:00.000Z");
  expect(quandoSede("2026-12-20T07:00:00Z", "Europe/Rome")).toBe("20/12/2026, 08:00");
  expect(quandoSede("2026-12-20T07:00:00Z", "America/Sao_Paulo")).toBe("20/12/2026, 04:00");
});

// --- UI-RES-02: sede e trasferimenti ---

test("sede e trasferimenti: sede principale ed effettiva, periodi nell'ora della sede e stati", async () => {
  monta({ assegnazioni: [PROGRAMMATO, IN_CORSO, FINITO] });
  await apri(/^Apri Bianchi Giulia/);
  const z = await sezione();
  expect(z.getByText("Sede principale").nextSibling?.textContent).toBe("Sede Alfa (SA)");
  // trasferimento in corso verso la sede B: la sede di oggi e B e l'operatore risulta in uscita
  expect(z.getByText("Sede oggi").nextSibling?.textContent).toBe("Sede Beta (SB)");
  expect(z.getByText("Situazione").nextSibling?.textContent).toBe("In trasferimento presso Sede Beta (SB)");
  const t = await z.findByRole("table", { name: /Periodi di trasferimento \(ora di Sede Alfa \(SA\)\)/ });
  const righe = within(t).getAllByRole("row").slice(1).map((r) => within(r).getAllByRole("cell").map((c) => c.textContent));
  expect(righe[0]!.slice(0, 5)).toEqual(["20/12/2026, 08:00", "27/12/2026, 18:00", "Sede Alfa (SA)", "Sede Beta (SB)", "Programmato"]);
  expect(righe[1]!.slice(4, 5)).toEqual(["In corso"]);
  expect(righe[2]!.slice(4, 5)).toEqual(["Chiuso in anticipo"]);
});

test("senza trasferimenti: stato vuoto che lo dice; nessun errore", async () => {
  monta();
  await apri(/^Apri Bianchi Giulia/);
  const z = await sezione();
  expect(await z.findByText("Nessun trasferimento registrato per questo operatore.")).toBeTruthy();
  expect(z.getByText("Situazione").nextSibling?.textContent).toBe("Nella sede principale");
});

test("periodi: caricamento, errore di rete e 503 con messaggio chiaro; i dati dell'operatore restano", async () => {
  monta({ forzaAsync: { [`GET ${radice}/operators/${OP1}/site-assignments`]: () => { throw new TypeError("rete"); } } });
  await apri(/^Apri Bianchi Giulia/);
  const z = await sezione();
  expect((await z.findByText(/server non raggiungibile/)).textContent).toContain("Il caricamento dei periodi non è stato eseguito");
  expect(screen.getByRole("button", { name: "Salva i dati" })).toBeTruthy();
  cleanup();
  monta({ forzaAsync: { [`GET ${radice}/operators/${OP1}/site-assignments`]: () => problema(503, "servizio_non_disponibile") } });
  await apri(/^Apri Bianchi Giulia/);
  expect((await (await sezione()).findByText(/il servizio non è disponibile/)).textContent).toContain("Errore");
});

test("trasferimento diretto: anteprima, poi conferma; l'orario parte con l'offset della sede e l'esito si vede dopo la risposta", async () => {
  const s = monta();
  await apri(/^Apri Bianchi Giulia/);
  const z = await sezione();
  await z.findByText("Nessun trasferimento registrato per questo operatore.");
  expect(screen.queryByRole("option", { name: /Sede Alfa/ })).toBeNull(); // non si trasferisce alla sede stessa
  expect(Array.from((screen.getByLabelText("Sede di destinazione") as HTMLSelectElement).options).map((o) => o.textContent)).toEqual(["Scegli una sede", "Sede Beta (SB)", "Sede Gamma (SC)"]);
  expect((screen.getByRole("button", { name: "Controlla il trasferimento" }) as HTMLButtonElement).disabled).toBe(true);
  scrivi("Sede di destinazione", sedeB.id);
  scrivi(/^Inizio/, "2026-12-20T08:00");
  scrivi(/^Fine/, "2026-12-27T18:00");
  clic("Controlla il trasferimento");
  expect(screen.getByText(/passerà a Sede Beta \(SB\) dal 20\/12\/2026, 08:00 al 27\/12\/2026, 18:00 \(ora di Sede Alfa \(SA\)\)/)).toBeTruthy();
  expect(s.conteggio("POST", `${radice}/operators/${OP1}/site-assignments`)).toBe(0); // niente prima della conferma
  clic("Conferma il trasferimento");
  expect(await screen.findByText(/Fatto: trasferimento registrato verso Sede Beta \(SB\)/)).toBeTruthy();
  expect(ultima(s, "POST").corpo).toEqual({ destination_site_id: sedeB.id, starts_at: "2026-12-20T08:00:00+01:00", ends_at: "2026-12-27T18:00:00+01:00" });
  expect(await z.findByRole("button", { name: /^Annulla il trasferimento dal 20\/12\/2026, 08:00/ })).toBeTruthy(); // l'elenco si e riletto
});

test("trasferimento diretto: estate con +02:00, ora inesistente, fine prima dell'inizio e periodo incompleto", async () => {
  const s = monta();
  await apri(/^Apri Bianchi Giulia/);
  await (await sezione()).findByText("Nessun trasferimento registrato per questo operatore.");
  scrivi("Sede di destinazione", sedeB.id);
  scrivi(/^Inizio/, "2027-03-28T02:30");
  scrivi(/^Fine/, "2027-03-29T10:00");
  clic("Controlla il trasferimento");
  expect((await screen.findByRole("alert")).textContent).toContain("l'ora scelta non esiste");
  scrivi(/^Inizio/, "2027-03-29T12:00");
  clic("Controlla il trasferimento");
  expect((await screen.findByRole("alert")).textContent).toContain("la fine deve essere dopo l'inizio");
  scrivi(/^Inizio/, "2027-07-01T08:00");
  scrivi(/^Fine/, "2027-07-02T08:00");
  clic("Controlla il trasferimento");
  clic("Conferma il trasferimento");
  await screen.findByText(/Fatto: trasferimento registrato/);
  expect(ultima(s, "POST").corpo).toMatchObject({ starts_at: "2027-07-01T08:00:00+02:00", ends_at: "2027-07-02T08:00:00+02:00" });
});

test("trasferimento diretto: 403 spiega la richiesta; 409 periodo sovrapposto; 422 operatore non idoneo; nessun esito falso", async () => {
  const a = monta({ negaDiretto: true });
  await apri(/^Apri Bianchi Giulia/);
  await (await sezione()).findByText("Nessun trasferimento registrato per questo operatore.");
  const compila = () => { scrivi("Sede di destinazione", sedeB.id); scrivi(/^Inizio/, "2026-12-20T08:00"); scrivi(/^Fine/, "2026-12-27T18:00"); clic("Controlla il trasferimento"); clic("Conferma il trasferimento"); };
  compila();
  expect((await screen.findByText(/serve poter gestire gli operatori di entrambe le sedi/)).textContent).toContain("Errore");
  expect(a.assegnazioni).toHaveLength(0);
  expect(screen.queryByText(/Fatto:/)).toBeNull();
  cleanup();

  monta({ assegnazioni: [PROGRAMMATO] });
  await apri(/^Apri Bianchi Giulia/);
  await (await sezione()).findByText(/Periodi di trasferimento/);
  compila();
  expect((await screen.findByText(/ha già un altro trasferimento/)).textContent).toContain("Errore");
  cleanup();

  monta({ forzaAsync: { [`POST ${radice}/operators/${OP1}/site-assignments`]: () => json(422, { type: "x", title: "x", status: 422, code: "validazione", correlation_id: "c", field_errors: [{ field: "operator_id", code: "operatore_non_idoneo" }] }) } });
  await apri(/^Apri Bianchi Giulia/);
  await (await sezione()).findByText("Nessun trasferimento registrato per questo operatore.");
  compila();
  expect((await screen.findByText(/non può essere trasferita/)).textContent).toContain("Errore");
});

test("annullamento di un trasferimento programmato: conferma, If-Match con la versione letta e messaggio solo dopo la risposta", async () => {
  const s = monta({ assegnazioni: [{ ...PROGRAMMATO, version: 2 }] });
  await apri(/^Apri Bianchi Giulia/);
  const z = await sezione();
  fireEvent.click(await z.findByRole("button", { name: /^Annulla il trasferimento dal/ }));
  expect(s.conteggio("POST", `${radice}/operators/${OP1}/site-assignments/${PROGRAMMATO.id}/end`)).toBe(0);
  expect(z.getByText(/il trasferimento non è ancora iniziato e verrà annullato/)).toBeTruthy();
  fireEvent.click(z.getByRole("button", { name: "Conferma l'annullamento" }));
  expect(await z.findByText("Fatto: trasferimento annullato.")).toBeTruthy();
  expect(ultima(s, "POST").ifMatch).toBe('"2"');
  expect(await z.findByText("Annullato")).toBeTruthy();
});

test("fine anticipata di un trasferimento in corso; 412 ricarica e dice che e cambiato; 409 se e gia chiuso", async () => {
  const s = monta({ assegnazioni: [IN_CORSO] });
  await apri(/^Apri Bianchi Giulia/);
  const z = await sezione();
  fireEvent.click(await z.findByRole("button", { name: /^Chiudi ora il trasferimento dal/ }));
  expect(z.getByText(/finirà adesso: l'operatore torna alla sede principale/)).toBeTruthy();
  s.assegnazioni[0]!.version = 9; // un'altra persona lo ha modificato
  fireEvent.click(z.getByRole("button", { name: "Conferma la chiusura" }));
  expect((await z.findByText(/modificato da un'altra persona/)).textContent).toContain("Errore");
  expect(ultima(s, "POST").ifMatch).toBe('"3"');
  // dopo il ricaricamento la versione e quella nuova
  fireEvent.click(await z.findByRole("button", { name: /^Chiudi ora/ }));
  fireEvent.click(z.getByRole("button", { name: "Conferma la chiusura" }));
  expect(await z.findByText(/Fatto: trasferimento chiuso/)).toBeTruthy();
  expect(ultima(s, "POST").ifMatch).toBe('"9"');
  expect(await z.findByText("Chiuso in anticipo")).toBeTruthy();
  cleanup();

  const b = monta({ assegnazioni: [IN_CORSO] });
  await apri(/^Apri Bianchi Giulia/);
  const zb = await sezione();
  fireEvent.click(await zb.findByRole("button", { name: /^Chiudi ora/ }));
  b.assegnazioni[0]!.ends_at = "2026-12-12T09:00:00Z"; // intanto e finito da solo
  fireEvent.click(zb.getByRole("button", { name: "Conferma la chiusura" }));
  expect((await zb.findByText(/già stato deciso, ritirato, chiuso o annullato/)).textContent).toContain("Errore");
});

test("dalla sede di destinazione il dettaglio e in sola lettura: niente moduli, account o cronologia; si puo chiudere il trasferimento", async () => {
  const s = monta({ assegnazioni: [ass("f0000000-0000-4000-8000-0000000000aa", "2026-12-11T07:00:00Z", "2026-12-14T17:00:00Z", { operator_id: OP_OSPITE, origin_site_id: sedeB.id, destination_site_id: sedeA.id })] });
  expect(await screen.findByText("Ricevuto da Sede Beta")).toBeTruthy(); // nell'elenco
  await apri(/^Apri Conti Luca/);
  expect(screen.getByText("Dati dell'operatore (sola lettura)")).toBeTruthy();
  expect(screen.getByText(/questo operatore è di un'altra sede/)).toBeTruthy();
  expect(screen.getByText("Operatore socio-sanitario (OSS)")).toBeTruthy();
  for (const nome of ["Salva i dati", "Salva qualifiche", "Collega l'account", "Crea e collega l'account"]) expect(screen.queryByRole("button", { name: nome })).toBeNull();
  expect(screen.queryByLabelText("Nome")).toBeNull();
  expect(screen.queryByRole("heading", { name: "Cronologia" })).toBeNull();
  expect(screen.queryByRole("heading", { name: "Trasferimento diretto" })).toBeNull();
  const z = await sezione();
  expect(z.getByText("Situazione").nextSibling?.textContent).toBe("Ricevuto da Sede Beta (SB)");
  expect(z.getByText(/Sola lettura: l'operatore appartiene a un'altra sede/)).toBeTruthy();
  // chiusura dalla destinazione (DEC-73 A): poi l'operatore non e piu visibile e lo si dice
  fireEvent.click(await z.findByRole("button", { name: /^Chiudi ora/ }));
  fireEvent.click(z.getByRole("button", { name: "Conferma la chiusura" }));
  expect(await z.findByText(/Fatto: trasferimento chiuso/)).toBeTruthy();
  expect(s.chiamate.filter((c) => ["PATCH", "PUT"].includes(c.metodo))).toHaveLength(0);
});

test("periodi: 404 uniforme dopo la fine del trasferimento dice che l'operatore non e piu visibile", async () => {
  monta({ forzaAsync: { [`GET ${radice}/operators/${OP_OSPITE}/site-assignments`]: () => problema(404, "risorsa_non_disponibile") } });
  await apri(/^Apri Conti Luca/);
  expect((await (await sezione()).findByText(/non è più visibile da questa sede/)).textContent).toContain("Errore");
});

// --- Richieste di trasferimento ---

const R_IN_PERSONA = rich("a1000000-0000-4000-8000-000000000001", sedeA.id, sedeB.id, { operator_id: OP1 });
const R_IN_FIGURA = rich("a1000000-0000-4000-8000-000000000002", sedeA.id, sedeC.id, { qualification_id: Q.inf, version: 4, starts_at: "2026-12-21T07:00:00Z" });
const R_IN_ACCETTATA = rich("a1000000-0000-4000-8000-000000000003", sedeA.id, sedeB.id, { operator_id: OP1, state: "accettata", version: 2, assignment_id: PROGRAMMATO.id });
const R_IN_SCADUTA = rich("a1000000-0000-4000-8000-000000000004", sedeA.id, sedeB.id, { qualification_id: Q.oss, starts_at: "2026-12-01T07:00:00Z", ends_at: "2026-12-02T07:00:00Z" });
const R_OUT_PERSONA = rich("a1000000-0000-4000-8000-000000000005", sedeB.id, sedeA.id, { operator_id: CAND1, version: 2 });
const R_OUT_FIGURA = rich("a1000000-0000-4000-8000-000000000006", sedeB.id, sedeA.id, { qualification_id: Q.oss });
const TUTTE = [R_IN_PERSONA, R_IN_FIGURA, R_IN_ACCETTATA, R_IN_SCADUTA, R_OUT_PERSONA, R_OUT_FIGURA];

test("richieste: stato vuoto che dice cosa fare, sia in arrivo sia in uscita, e con filtro", async () => {
  monta({ vuoto: true });
  await vaiRichieste();
  expect(await screen.findByText(/Nessuna richiesta in arrivo con stato «In attesa»/)).toBeTruthy();
  scrivi("Stato", "");
  expect(await screen.findByText(/Nessuna richiesta in arrivo: nessuna sede ha chiesto un operatore di questa sede/)).toBeTruthy();
  scrivi("Quali richieste", "out");
  expect(await screen.findByText(/Nessuna richiesta in uscita\. Usa «Chiedi un operatore a un'altra sede»/)).toBeTruthy();
});

test("richieste: 403 chiude la pagina e avvisa l'hub; errore di rete e 503 con messaggio chiaro", async () => {
  const a = monta({ senzaPermesso: true });
  fireEvent.click(await screen.findByRole("button", { name: "Richieste di trasferimento" }));
  await waitFor(() => expect(a.suNegato).toHaveBeenCalled());
  cleanup();
  monta({ forzaAsync: { [`GET ${radice}/transfer-requests`]: () => { throw new TypeError("rete"); } } });
  await vaiRichieste();
  expect((await screen.findByText(/server non raggiungibile/)).textContent).toContain("L'elenco non è stato eseguito");
  cleanup();
  monta({ forzaAsync: { [`GET ${radice}/transfer-requests`]: () => problema(503, "servizio_non_disponibile") } });
  await vaiRichieste();
  expect((await screen.findByText(/il servizio non è disponibile/)).textContent).toContain("Errore");
});

test("richieste in arrivo: persona con nome, figura con qualifica, stato «scaduta» come lo manda il server, azioni solo se in attesa", async () => {
  const s = monta({ richieste: TUTTE });
  s.scadute.add(R_IN_SCADUTA.id);
  await vaiRichieste();
  scrivi("Stato", "");
  const t = await screen.findByRole("table", { name: /Richieste in arrivo \(ora di Sede Alfa \(SA\), aggiornato alle 10:30\)/ });
  const righe = within(t).getAllByRole("row").slice(1);
  expect(righe).toHaveLength(4);
  const testi = righe.map((r) => within(r).getAllByRole("cell").map((c) => c.textContent));
  expect(within(righe[0]!).getByRole("rowheader").textContent).toBe("Persona: Bianchi Giulia (OP-001)");
  expect(testi[0]!.slice(0, 5)).toEqual(["Sede Beta (SB)", "20/12/2026, 08:00", "27/12/2026, 18:00", "11/12/2026, 11:00", "In attesa"]);
  expect(within(righe[1]!).getByRole("rowheader").textContent).toBe("Una figura: Infermiere");
  expect(testi[1]![0]).toBe("Sede Gamma (SC)");
  expect(testi[2]![4]).toBe("Accettata");
  expect(testi[3]![4]).toBe("Scaduta");
  expect(within(righe[0]!).queryAllByRole("button")).toHaveLength(2);
  expect(within(righe[2]!).queryAllByRole("button")).toHaveLength(0);
  expect(within(righe[3]!).queryAllByRole("button")).toHaveLength(0); // scaduta: nessuna azione
  expect(s.chiamate.some((c) => c.percorso.endsWith("/transfer-requests") && c.query.includes("direction=in"))).toBe(true);
});

test("accetta una richiesta per persona: conferma, nessun corpo, If-Match della versione letta, esito solo dopo la risposta", async () => {
  const s = monta({ richieste: TUTTE });
  await vaiRichieste();
  fireEvent.click(await screen.findByRole("button", { name: /^Accetta la richiesta dal 20\/12\/2026, 08:00/ }));
  const pannello = screen.getByRole("group", { name: "Accettare la richiesta" });
  expect(within(pannello).getByText(/Persona: Bianchi Giulia \(OP-001\), verso Sede Beta \(SB\), dal 20\/12\/2026, 08:00 al 27\/12\/2026, 18:00/)).toBeTruthy();
  expect(screen.queryByLabelText("Persona da trasferire")).toBeNull(); // la persona e gia scelta dalla richiesta
  expect(s.conteggio("POST", `${radice}/transfer-requests/${R_IN_PERSONA.id}/accept`)).toBe(0);
  fireEvent.click(within(pannello).getByRole("button", { name: "Conferma l'accettazione" }));
  expect(await screen.findByText(/Fatto: richiesta accettata\. Il trasferimento verso Sede Beta \(SB\) è registrato\./)).toBeTruthy();
  const c = ultima(s, "POST");
  expect(c.ifMatch).toBe('"1"');
  expect(c.corpo).toBeUndefined();
  expect(s.assegnazioni).toHaveLength(1);
  expect(screen.getByRole("cell", { name: "Accettata" })).toBeTruthy();
  expect(screen.queryByRole("group", { name: "Accettare la richiesta" })).toBeNull();
});

test("accetta una richiesta per figura: si sceglie la persona fra gli operatori attivi con la qualifica; il server ricontrolla", async () => {
  const s = monta({ richieste: TUTTE });
  await vaiRichieste();
  fireEvent.click(await screen.findByRole("button", { name: /^Accetta la richiesta dal 21\/12\/2026, 08:00/ }));
  const pannello = screen.getByRole("group", { name: "Accettare la richiesta" });
  expect(within(pannello).getByText(/Una figura: Infermiere, verso Sede Gamma \(SC\)/)).toBeTruthy();
  const scelta = within(pannello).getByLabelText("Persona da trasferire") as HTMLSelectElement;
  // Bianchi Giulia (attiva, INF); non Neri Marco (non attivo) e non l'ospite della sede B
  expect(Array.from(scelta.options).map((o) => o.textContent)).toEqual(["Scegli una persona", "Bianchi Giulia (OP-001)"]);
  const conferma = within(pannello).getByRole("button", { name: "Conferma l'accettazione" }) as HTMLButtonElement;
  expect(conferma.disabled).toBe(true);
  fireEvent.change(scelta, { target: { value: OP1 } });
  fireEvent.click(conferma);
  expect(await screen.findByText(/Fatto: richiesta accettata/)).toBeTruthy();
  expect(ultima(s, "POST").corpo).toEqual({ operator_id: OP1 });
  expect(ultima(s, "POST").ifMatch).toBe('"4"');
});

test("accettazione: 422 operatore non idoneo, 403, 409 scaduta, 409 gia decisa e 412 con ricaricamento, senza esito falso", async () => {
  const s = monta({ richieste: [R_IN_FIGURA, R_IN_PERSONA] });
  await vaiRichieste();
  const accetta = async (nome: RegExp) => { fireEvent.click(await screen.findByRole("button", { name: nome })); };
  // 422: persona non idonea (il server decide)
  s.base.operatori[1]!.status = "attivo";
  s.base.operatori[1]!.qualifications = s.base.operatori[0]!.qualifications; // Neri attivo con INF: per il finto, OP2 e sempre non idoneo
  cleanup();
  const t = monta({ richieste: [R_IN_FIGURA] });
  t.base.operatori[1]!.status = "attivo";
  t.base.operatori[1]!.qualifications = t.base.operatori[0]!.qualifications;
  await vaiRichieste();
  await accetta(/^Accetta la richiesta/);
  fireEvent.change(screen.getByLabelText("Persona da trasferire"), { target: { value: OP2 } });
  fireEvent.click(screen.getByRole("button", { name: "Conferma l'accettazione" }));
  expect((await screen.findByText(/non può essere trasferita/)).textContent).toContain("Errore");
  expect(t.assegnazioni).toHaveLength(0);
  expect(screen.queryByText(/Fatto:/)).toBeNull();
  cleanup();

  // 403
  monta({ richieste: [R_IN_PERSONA], forzaAsync: { [`POST ${radice}/transfer-requests/${R_IN_PERSONA.id}/accept`]: () => problema(403, "permesso_negato") } });
  await vaiRichieste();
  await accetta(/^Accetta la richiesta/);
  fireEvent.click(screen.getByRole("button", { name: "Conferma l'accettazione" }));
  expect((await screen.findByText(/il tuo accesso non consente questa operazione/)).textContent).toContain("Errore");
  expect(screen.queryByRole("group", { name: "Accettare la richiesta" })).toBeNull();
  cleanup();

  // 409 scaduta: ricarica; il server la mostra scaduta
  const u = monta({ richieste: [R_IN_PERSONA] });
  await vaiRichieste();
  await accetta(/^Accetta la richiesta/);
  u.scadute.add(R_IN_PERSONA.id);
  fireEvent.click(screen.getByRole("button", { name: "Conferma l'accettazione" }));
  expect((await screen.findByText(/la richiesta è scaduta perché il periodo è già finito/)).textContent).toContain("Errore");
  await waitFor(() => expect(screen.queryByRole("button", { name: /^Accetta la richiesta/ })).toBeNull());
  cleanup();

  // 409 gia decisa
  const v = monta({ richieste: [R_IN_PERSONA] });
  await vaiRichieste();
  await accetta(/^Accetta la richiesta/);
  v.richieste[0]!.state = "rifiutata";
  fireEvent.click(screen.getByRole("button", { name: "Conferma l'accettazione" }));
  expect((await screen.findByText(/già stato deciso, ritirato, chiuso o annullato/)).textContent).toContain("Errore");
  cleanup();

  // 412: versione cambiata; si rilegge e la nuova versione serve al tentativo seguente
  const w = monta({ richieste: [R_IN_PERSONA] });
  await vaiRichieste();
  await accetta(/^Accetta la richiesta/);
  w.richieste[0]!.version = 7;
  fireEvent.click(screen.getByRole("button", { name: "Conferma l'accettazione" }));
  expect((await screen.findByText(/modificato da un'altra persona/)).textContent).toContain("Errore");
  await accetta(/^Accetta la richiesta/);
  fireEvent.click(screen.getByRole("button", { name: "Conferma l'accettazione" }));
  await screen.findByText(/Fatto: richiesta accettata/);
  expect(ultima(w, "POST").ifMatch).toBe('"7"');
});

test("rifiuto: nessun motivo e nessun corpo; If-Match; conferma prima", async () => {
  const s = monta({ richieste: [R_IN_PERSONA] });
  await vaiRichieste();
  fireEvent.click(await screen.findByRole("button", { name: /^Rifiuta la richiesta/ }));
  const pannello = screen.getByRole("group", { name: "Rifiutare la richiesta" });
  expect(within(pannello).getByText("Il rifiuto non richiede alcun motivo.")).toBeTruthy();
  expect(within(pannello).queryAllByRole("textbox")).toHaveLength(0);
  expect(within(pannello).queryAllByRole("combobox")).toHaveLength(0);
  expect(s.conteggio("POST", `${radice}/transfer-requests/${R_IN_PERSONA.id}/reject`)).toBe(0);
  fireEvent.click(within(pannello).getByRole("button", { name: "Conferma il rifiuto" }));
  expect(await screen.findByText("Fatto: richiesta rifiutata.")).toBeTruthy();
  expect(ultima(s, "POST")).toMatchObject({ ifMatch: '"1"' });
  expect(ultima(s, "POST").corpo).toBeUndefined();
  expect(screen.getByRole("cell", { name: "Rifiutata" })).toBeTruthy();
});

test("richieste in uscita: nomi dai candidati (solo codice e nome), ritiro con If-Match; il 404 uniforme ricarica", async () => {
  const s = monta({ richieste: TUTTE });
  await vaiRichieste();
  scrivi("Quali richieste", "out");
  const t = await screen.findByRole("table", { name: /Richieste in uscita/ });
  await within(t).findByText("Persona: Rossi Sara (B-001)");
  expect(within(t).getByText("Una figura: Operatore socio-sanitario")).toBeTruthy();
  expect(screen.queryByRole("button", { name: /^Accetta/ })).toBeNull(); // in uscita non si accetta
  expect(s.chiamate.some((c) => c.percorso.endsWith("/transfer-candidates") && c.query.includes(`origin_site_id=${sedeB.id}`))).toBe(true);
  fireEvent.click(within(t).getAllByRole("button", { name: /^Ritira la richiesta/ })[0]!);
  const pannello = screen.getByRole("group", { name: "Ritirare la richiesta" });
  fireEvent.click(within(pannello).getByRole("button", { name: "Conferma il ritiro" }));
  expect(await screen.findByText("Fatto: richiesta ritirata.")).toBeTruthy();
  expect(ultima(s, "POST").ifMatch).toBe('"2"');
  // 404 uniforme: la richiesta non c'e piu
  fireEvent.click(await screen.findByRole("button", { name: /^Ritira la richiesta/ }));
  s.richieste.splice(0, s.richieste.length);
  fireEvent.click(screen.getByRole("button", { name: "Conferma il ritiro" }));
  expect((await screen.findByText(/la persona, la richiesta o la sede non sono più disponibili/)).textContent).toContain("Errore");
  expect(await screen.findByText(/Nessuna richiesta in uscita con stato/)).toBeTruthy();
});

test("nuova richiesta per persona: candidati con solo codice, nome e qualifiche; periodo nell'ora della sede con offset; poi si vede fra le uscite", async () => {
  const s = monta({ richieste: [R_OUT_PERSONA] });
  await vaiRichieste();
  clic("Chiedi un operatore a un'altra sede");
  expect(await screen.findByRole("heading", { name: "Chiedi un operatore a un'altra sede" })).toBeTruthy();
  expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Chiedi un operatore a un'altra sede" }));
  expect(screen.getByText(/Scegli prima la sede/)).toBeTruthy();
  scrivi("Sede a cui chiedere", sedeB.id);
  const persona = (await screen.findByLabelText("Persona")) as HTMLSelectElement;
  expect(Array.from(persona.options).map((o) => o.textContent)).toEqual([
    "Scegli una persona", "Rossi Sara (B-001) – Infermiere", "Gialli Piero (B-002) – nessuna qualifica",
  ]);
  expect(s.chiamate.filter((c) => c.percorso.endsWith("/transfer-candidates")).every((c) => c.query.includes(`origin_site_id=${sedeB.id}`))).toBe(true);
  scrivi(/^Inizio/, "2026-12-20T08:00");
  scrivi(/^Fine/, "2026-12-27T18:00");
  clic("Controlla la richiesta");
  expect((await screen.findByRole("alert")).textContent).toContain("scegli la persona");
  fireEvent.change(persona, { target: { value: CAND1 } });
  clic("Controlla la richiesta");
  expect(screen.getByText(/chiedere a Sede Beta \(SB\) Rossi Sara \(B-001\), dal 20\/12\/2026, 08:00 al 27\/12\/2026, 18:00 \(ora di Sede Alfa \(SA\)\)/)).toBeTruthy();
  expect(s.conteggio("POST", `${radice}/transfer-requests`)).toBe(0);
  clic("Invia la richiesta");
  expect(await screen.findByText(/Fatto: richiesta inviata a Sede Beta \(SB\)\. Resta in attesa/)).toBeTruthy();
  expect(ultima(s, "POST").corpo).toEqual({ origin_site_id: sedeB.id, operator_id: CAND1, starts_at: "2026-12-20T08:00:00+01:00", ends_at: "2026-12-27T18:00:00+01:00" });
  expect((screen.getByLabelText("Quali richieste") as HTMLSelectElement).value).toBe("out");
  expect(await screen.findAllByRole("button", { name: /^Ritira la richiesta/ })).toHaveLength(2);
});

test("nuova richiesta per figura: qualifiche attive, corpo con qualification_id; 409, 404 e 422 spiegati senza esito falso", async () => {
  const s = monta();
  await vaiRichieste();
  clic("Chiedi un operatore a un'altra sede");
  await screen.findByRole("heading", { name: "Chiedi un operatore a un'altra sede" });
  scrivi("Sede a cui chiedere", sedeB.id);
  fireEvent.click(screen.getByLabelText(/Una figura/));
  const q = screen.getByLabelText("Qualifica") as HTMLSelectElement;
  expect(Array.from(q.options).map((o) => o.textContent)).toEqual(["Scegli una qualifica", "Infermiere (INF)", "Operatore socio-sanitario (OSS)"]); // Assistente domiciliare e disattivata
  expect(screen.queryByLabelText("Persona")).toBeNull();
  fireEvent.change(q, { target: { value: Q.oss } });
  scrivi(/^Inizio/, "2026-12-20T08:00");
  scrivi(/^Fine/, "2026-12-20T08:00");
  clic("Controlla la richiesta");
  expect((await screen.findByRole("alert")).textContent).toContain("la fine deve essere dopo l'inizio");
  scrivi(/^Fine/, "2026-12-27T18:00");
  clic("Controlla la richiesta");
  expect(screen.getByText(/chiedere a Sede Beta \(SB\) una figura con la qualifica Operatore socio-sanitario/)).toBeTruthy();
  clic("Invia la richiesta");
  await screen.findByText(/Fatto: richiesta inviata/);
  expect(ultima(s, "POST").corpo).toEqual({ origin_site_id: sedeB.id, qualification_id: Q.oss, starts_at: "2026-12-20T08:00:00+01:00", ends_at: "2026-12-27T18:00:00+01:00" });
});

test("nuova richiesta: gli errori del server si spiegano e non si da nulla per riuscito", async () => {
  const compila = async (opz: OpzioniTrasferimenti, persona = CAND1) => {
    const s = monta(opz);
    await vaiRichieste();
    clic("Chiedi un operatore a un'altra sede");
    await screen.findByRole("heading", { name: "Chiedi un operatore a un'altra sede" });
    scrivi("Sede a cui chiedere", sedeB.id);
    await screen.findByRole("option", { name: /Rossi Sara/ });
    scrivi("Persona", persona);
    scrivi(/^Inizio/, "2026-12-20T08:00");
    scrivi(/^Fine/, "2026-12-27T18:00");
    clic("Controlla la richiesta");
    clic("Invia la richiesta");
    return s;
  };
  const s = await compila({}, CAND2);
  expect((await screen.findByText(/ha già un altro trasferimento/)).textContent).toContain("Errore");
  expect(screen.queryByText(/Fatto:/)).toBeNull();
  expect(s.richieste).toHaveLength(0);
  cleanup();
  await compila({ forzaAsync: { [`POST ${radice}/transfer-requests`]: () => problema(404, "risorsa_non_disponibile") } });
  expect((await screen.findByText(/la persona, la richiesta o la sede non sono più disponibili/)).textContent).toContain("Errore");
  cleanup();
  await compila({ forzaAsync: { [`POST ${radice}/transfer-requests`]: () => problema(403, "permesso_negato") } });
  expect((await screen.findByText(/il tuo accesso non consente questa operazione/)).textContent).toContain("Errore");
  cleanup();
  await compila({ forzaAsync: { [`POST ${radice}/transfer-requests`]: () => json(422, { type: "x", title: "x", status: 422, code: "validazione", correlation_id: "c", field_errors: [{ field: "operator_id", code: "operatore_non_idoneo" }] }) } });
  expect((await screen.findByText(/non può essere trasferita/)).textContent).toContain("Errore");
});

test("nuova richiesta: candidati vuoti, in errore e senza altre sedi dicono cosa fare", async () => {
  monta({ forzaAsync: { [`GET ${radice}/transfer-candidates`]: () => json(200, { items: [], next_cursor: null, as_of: "2026-12-12T09:30:00Z" }) } });
  await vaiRichieste();
  clic("Chiedi un operatore a un'altra sede");
  await screen.findByRole("heading", { name: "Chiedi un operatore a un'altra sede" });
  scrivi("Sede a cui chiedere", sedeB.id);
  expect(await screen.findByText(/L'altra sede non ha operatori attivi da chiedere\. Prova a chiedere una figura\./)).toBeTruthy();
  cleanup();
  monta({ forzaAsync: { [`GET ${radice}/transfer-candidates`]: () => problema(403, "permesso_negato") } });
  await vaiRichieste();
  clic("Chiedi un operatore a un'altra sede");
  await screen.findByRole("heading", { name: "Chiedi un operatore a un'altra sede" });
  scrivi("Sede a cui chiedere", sedeB.id);
  expect((await screen.findByText(/il tuo accesso non consente questa operazione/)).textContent).toContain("Errore");
  expect(screen.queryByLabelText("Persona")).toBeNull();
});

// --- Risposte superate e storage ---

test("risposte superate: l'elenco di una direzione lenta non compare dopo il cambio di filtro", async () => {
  let rilascia: (r: Response) => void = () => undefined;
  const lenta = new Promise<Response>((ok) => { rilascia = ok; });
  let prima = true;
  const s = monta({
    richieste: TUTTE,
    forzaAsync: { [`GET ${radice}/transfer-requests`]: () => { if (prima) { prima = false; return lenta; } return json(200, { items: [R_OUT_FIGURA], next_cursor: null, as_of: "2026-12-12T09:30:00Z" }); } },
  });
  await vaiRichieste(); // la prima richiesta (in arrivo) resta in sospeso
  expect(screen.getByText("Caricamento delle richieste…")).toBeTruthy();
  scrivi("Quali richieste", "out");
  expect(await screen.findByText("Una figura: Operatore socio-sanitario")).toBeTruthy();
  rilascia(json(200, { items: [R_IN_PERSONA], next_cursor: null, as_of: "2026-12-12T09:30:00Z" }));
  await new Promise((r) => setTimeout(r, 20));
  expect(screen.queryByText(/Persona: Bianchi Giulia/)).toBeNull();
  expect(screen.getByText("Una figura: Operatore socio-sanitario")).toBeTruthy();
  expect(s.chiamate.length).toBeGreaterThan(0);
});

test("risposte superate: una seconda pagina lenta di un filtro abbandonato non blocca «Mostra altre richieste»", async () => {
  let rilascia: (r: Response) => void = () => undefined;
  const lenta = new Promise<Response>((ok) => { rilascia = ok; });
  monta({
    richieste: TUTTE,
    forzaAsync: { [`GET ${radice}/transfer-requests`]: (u: URL) => {
      const q = u.searchParams;
      if (q.get("cursor")) return q.get("direction") === "in" ? lenta : json(200, { items: [], next_cursor: null, as_of: "2026-12-12T09:30:00Z" });
      return json(200, { items: q.get("direction") === "out" ? [R_OUT_FIGURA] : [R_IN_PERSONA], next_cursor: "pagina-2", as_of: "2026-12-12T09:30:00Z" });
    } },
  });
  await vaiRichieste();
  fireEvent.click(await screen.findByRole("button", { name: /Mostra altre richieste/ }));
  scrivi("Quali richieste", "out");
  expect(await screen.findByText("Una figura: Operatore socio-sanitario")).toBeTruthy();
  rilascia(json(200, { items: [], next_cursor: null, as_of: "2026-12-12T09:30:00Z" }));
  await new Promise((r) => setTimeout(r, 20));
  const piu = await screen.findByRole("button", { name: /Mostra altre richieste/ });
  expect((piu as HTMLButtonElement).disabled).toBe(false);
});

test("risposte superate: i candidati di una sede abbandonata non si applicano alla nuova scelta", async () => {
  let rilascia: (r: Response) => void = () => undefined;
  const lenta = new Promise<Response>((ok) => { rilascia = ok; });
  const chiave = `GET ${radice}/transfer-candidates`;
  const s = creaServitoreTrasferimenti({});
  const originale = s.fetchFinto.getMockImplementation()!;
  s.fetchFinto.mockImplementation(async (input, init) => {
    const r = input instanceof Request ? input : new Request(input, init);
    const url = new URL(r.url);
    if (`${r.method} ${url.pathname}` === chiave && url.searchParams.get("origin_site_id") === sedeB.id) return lenta;
    if (`${r.method} ${url.pathname}` === chiave && url.searchParams.get("origin_site_id") === sedeC.id) {
      return json(200, { items: [{ id: "c0c00000-0000-4000-8000-000000000001", code: "C-001", first_name: "Anna", last_name: "Verdi", qualifications: [] }], next_cursor: null, as_of: "2026-12-12T09:30:00Z" });
    }
    return originale(input, init);
  });
  const contesto: ContestoSede = { tenantId: TENANT, accountId: "22222222-2222-4222-8222-222222222222", sede: sedeA, leggiBozza: () => "", scriviBozza: () => undefined, sessioneScaduta: vi.fn(), sedeNonValida: vi.fn() };
  render(<ProviderSede value={contesto}><Operatori client={creaClient("http://api.prova", s.fetchFinto)} suNegato={vi.fn()} /></ProviderSede>);
  await vaiRichieste();
  clic("Chiedi un operatore a un'altra sede");
  await screen.findByRole("heading", { name: "Chiedi un operatore a un'altra sede" });
  await screen.findByRole("option", { name: "Sede Gamma (SC)" });
  scrivi("Sede a cui chiedere", sedeB.id);
  expect(screen.getByText("Caricamento delle persone…")).toBeTruthy();
  scrivi("Sede a cui chiedere", sedeC.id);
  expect(await screen.findByRole("option", { name: "Verdi Anna (C-001) – nessuna qualifica" })).toBeTruthy();
  rilascia(json(200, { items: [{ id: CAND1, code: "B-001", first_name: "Sara", last_name: "Rossi", qualifications: [] }], next_cursor: null, as_of: "2026-12-12T09:30:00Z" }));
  await new Promise((r) => setTimeout(r, 20));
  expect(screen.queryByRole("option", { name: /Rossi Sara/ })).toBeNull();
});

test("nessun dato dei trasferimenti in localStorage o sessionStorage", async () => {
  const s = monta({ richieste: [R_IN_PERSONA], assegnazioni: [PROGRAMMATO] });
  await vaiRichieste();
  fireEvent.click(await screen.findByRole("button", { name: /^Rifiuta la richiesta/ }));
  fireEvent.click(screen.getByRole("button", { name: "Conferma il rifiuto" }));
  await screen.findByText("Fatto: richiesta rifiutata.");
  expect(Object.keys(localStorage)).toEqual([]);
  expect(Object.keys(sessionStorage)).toEqual([]);
  expect(s.chiamate.length).toBeGreaterThan(0);
});

test("un operatore non attivo non offre il trasferimento diretto", async () => {
  monta();
  await apri(/^Apri Neri Marco/);
  await (await sezione()).findByText("Nessun trasferimento registrato per questo operatore.");
  expect(screen.queryByRole("heading", { name: "Trasferimento diretto" })).toBeNull();
});

test("accettazione per figura con l'elenco degli operatori non disponibile: lo dice e non lascia scegliere", async () => {
  monta({ richieste: [R_IN_FIGURA], forzaAsync: { [`GET ${radice}/operators`]: () => problema(503, "servizio_non_disponibile") } });
  await vaiRichieste();
  fireEvent.click(await screen.findByRole("button", { name: /^Accetta la richiesta/ }));
  expect((await screen.findByText(/l'elenco degli operatori non è disponibile/)).textContent).toContain("Attenzione");
  expect(screen.queryByLabelText("Persona da trasferire")).toBeNull();
});
