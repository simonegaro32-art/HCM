// L'app dell'operatore, vista dal server: stesso accesso, stesso controllo del telefono e stesso invio delle registrazioni che
// fa l'APK (mobile/src/auth, mobile/src/lavoro). L'app vera sull'emulatore la prova scripts/ci/android_emulatore.sh.
import { randomUUID } from "node:crypto";
import { expect, type APIRequestContext, type APIResponse } from "@playwright/test";
import { password } from "./aiuti";

export interface VisitaApp { id: string; patient_name: string; execution_state: string; assignment_execution_state: string }
interface GiroApp { departure: string; stops: { visit_id: string }[] }
interface Dettaglio { version: number; agreement_revision: number; actions: string[] }

interface ChatApp { site: { site_id: string }; unread_count: number; items: { kind: string; unread_count: number; last_message: { preview: string }; urgent_cases: { state: string; assigned_name: string | null; outcome: string | null }[] }[] }

export class Telefono {
  private conservata: string | undefined;
  private constructor(private readonly api: APIRequestContext, private readonly h: Record<string, string>) {}

  static async accendi(api: APIRequestContext, utente: string): Promise<Telefono> {
    const h = { "X-HCM-Client": "android" };
    const r = await corpo<{ status: string; ticket: string }>(await api.post("/api/v1/auth/login", { headers: h, data: { company_code: "demo", username: utente, password: password() } }));
    expect(r.status).toBe("authenticated");
    const t = new Telefono(api, { ...h, Authorization: `Bearer ${r.ticket}` });
    await corpo(await api.post("/api/v1/me/sync/handshake", { headers: t.h, data: { app_instance_id: randomUUID() } }));
    return t;
  }

  /** Le visite di oggi e i loro giri. La lettura dopo dice alla sede che questa è stata conservata. */
  async agenda(): Promise<{ items: VisitaApp[]; routes: GiroApp[] }> {
    const oggi = new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Rome" }).format(new Date());
    const noto = this.conservata ? `&known_as_of=${encodeURIComponent(this.conservata)}` : "";
    const a = await corpo<{ items: VisitaApp[]; routes: GiroApp[]; as_of: string }>(await this.api.get(`/api/v1/me/agenda?from=${oggi}&to=${oggi}&keep=true${noto}`, { headers: this.h }));
    this.conservata = a.as_of;
    return a;
  }
  async dettaglio(id: string): Promise<Dettaglio> {
    return corpo(await this.api.get(`/api/v1/me/visits/${id}`, { headers: this.h }));
  }
  /** Una registrazione della visita, come parte dalla coda dell'app. */
  async registra(tipo: string, visita: string, payload: Record<string, string> = {}): Promise<void> {
    const v = await this.dettaglio(visita);
    await this.invia({ type: tipo, target_id: visita, observed_version: v.version, agreement_revision: v.agreement_revision, payload });
  }
  async segnala(payload: Record<string, string>): Promise<void> {
    await this.invia({ type: "incident.reported", target_id: randomUUID(), payload });
  }
  /** Un messaggio a tutto l'ufficio con un file: prima il file, poi il messaggio, come fa l'app. */
  async messaggioConFile(testo: string, nome: string, tipo: string, dati: Buffer): Promise<void> {
    const id = randomUUID();
    let f = await corpo<{ state: string }>(await this.api.post(`/api/v1/me/files?client_file_id=${id}`, { headers: { ...this.h, "content-type": tipo, "X-HCM-File-Name": encodeURIComponent(nome) }, data: dati, timeout: 60_000 }));
    // l'antivirus appena acceso ci mette circa un minuto a leggere le sue firme: intanto il file non si può mandare
    for (let i = 0; f.state === "in_verifica" && i < 60; i++) {
      await new Promise((fatto) => setTimeout(fatto, 3_000));
      f = await corpo(await this.api.post(`/api/v1/me/files/${id}/check`, { headers: this.h, timeout: 60_000 }));
    }
    expect(f.state).toBe("pronto");
    const { site } = await corpo<{ site: { site_id: string } }>(await this.api.get("/api/v1/me/conversations", { headers: this.h }));
    await this.invia({ type: "chat.message_sent", target_id: site.site_id, payload: { kind: "sede", site_id: site.site_id, body: testo, attachments: id } });
  }
  /** Il contenuto del file con questo nome, da una delle conversazioni. */
  async fileRicevuto(nome: string): Promise<Buffer> {
    const { items } = await corpo<{ items: { id: string }[] }>(await this.api.get("/api/v1/me/conversations", { headers: this.h }));
    for (const c of items) {
      const p = await corpo<{ items: { attachments: { id: string; name: string }[] }[] }>(await this.api.get(`/api/v1/me/conversations/${c.id}/messages`, { headers: this.h }));
      const f = p.items.flatMap((m) => m.attachments).find((x) => x.name === nome);
      if (f === undefined) continue;
      const r = await this.api.get(`/api/v1/me/files/${f.id}/content`, { headers: this.h });
      expect(r.ok()).toBe(true);
      return r.body();
    }
    throw new Error(`${nome} non è arrivato al telefono`);
  }
  /** Un messaggio a tutto l'ufficio; urgente se serve che qualcuno se ne occupi. */
  async messaggio(testo: string, urgente = false): Promise<void> {
    const { site } = await this.conversazioni();
    await this.invia({ type: "chat.message_sent", target_id: site.site_id, payload: { kind: "sede", site_id: site.site_id, body: testo, ...(urgente ? { urgent: "true" } : {}) } });
  }
  async conversazioni(): Promise<ChatApp> {
    return corpo(await this.api.get("/api/v1/me/conversations", { headers: this.h }));
  }
  async annunci(): Promise<{ id: string; title: string }[]> {
    return (await corpo<{ items: { id: string; title: string }[] }>(await this.api.get("/api/v1/me/announcements", { headers: this.h }))).items;
  }
  async apriAnnuncio(id: string): Promise<void> {
    expect((await this.api.post(`/api/v1/me/announcements/${id}/view`, { headers: this.h, data: { opened_at: new Date().toISOString() } })).ok()).toBe(true);
  }
  /** Se adesso l'app può richiamare l'attenzione, e se è in un tratto del turno: i due devono dire la stessa cosa. */
  async turno(): Promise<{ avvisa: boolean; dentro: boolean }> {
    const oggi = new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Rome" }).format(new Date());
    const n = await corpo<{ on_shift: boolean; as_of: string }>(await this.api.get("/api/v1/me/notifications", { headers: this.h }));
    const t = await corpo<{ items: { segments: { starts_at: string; ends_at: string }[] }[]; absences: { starts_at: string; ends_at: string | null }[] }>(await this.api.get(`/api/v1/me/shifts?from=${oggi}&to=${oggi}`, { headers: this.h }));
    const ora = Date.parse(n.as_of);
    const vale = (g: { starts_at: string; ends_at: string | null }) => Date.parse(g.starts_at) <= ora && (g.ends_at === null || ora < Date.parse(g.ends_at));
    return { avvisa: n.on_shift, dentro: t.items.flatMap((x) => x.segments).some(vale) && !t.absences.some(vale) };
  }
  /** I nomi dei file nel cui contenuto si trovano queste parole. */
  async trovati(parole: string): Promise<string[]> {
    const { items } = await corpo<{ items: { attachments: { id: string; name: string }[]; found_in_files: string[] }[] }>(await this.api.get(`/api/v1/me/chat/search?q=${encodeURIComponent(parole)}`, { headers: this.h }));
    return items.flatMap((x) => x.attachments.filter((f) => x.found_in_files.includes(f.id)).map((f) => f.name));
  }
  private async invia(comando: Record<string, unknown>): Promise<void> {
    const id = comando["type"] === "incident.reported" ? comando["target_id"] : randomUUID();
    const tutto = { client_event_id: id, schema_version: 1, occurred_at: new Date().toISOString(), ...comando };
    const primo = await corpo<{ results: { outcome: string }[] }>(await this.api.post("/api/v1/me/sync/commands", { headers: this.h, data: { commands: [tutto] } }));
    expect(primo.results.map((x) => x.outcome)).toEqual(["applied"]);
    // risposta persa: l'app rimanda la stessa cosa e il server non la conta due volte
    const secondo = await corpo<{ results: { outcome: string }[] }>(await this.api.post("/api/v1/me/sync/commands", { headers: this.h, data: { commands: [tutto] } }));
    expect(secondo.results.map((x) => x.outcome)).toEqual(["duplicate"]);
  }
}

async function corpo<T>(r: APIResponse): Promise<T> {
  expect(r.ok(), `${r.url()} ha risposto ${r.status()}`).toBe(true);
  return (await r.json()) as T;
}
