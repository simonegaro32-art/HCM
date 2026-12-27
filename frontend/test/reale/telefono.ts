// L'app dell'operatore, vista dal server: stesso accesso, stesso controllo del telefono e stesso invio delle registrazioni che
// fa l'APK (mobile/src/auth, mobile/src/lavoro). L'app vera sull'emulatore la prova scripts/ci/android_emulatore.sh.
import { randomUUID } from "node:crypto";
import { expect, type APIRequestContext, type APIResponse } from "@playwright/test";
import { password } from "./aiuti";

export interface VisitaApp { id: string; patient_name: string; execution_state: string; assignment_execution_state: string }
interface GiroApp { departure: string; stops: { visit_id: string }[] }
interface Dettaglio { version: number; agreement_revision: number; actions: string[] }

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
