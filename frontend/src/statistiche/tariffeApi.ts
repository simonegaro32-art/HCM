// Tariffe per costi e ricavi stimati (W-REP-005; HCM-08 `T/reporting/rates`; HCM-09 UI-REP-05). Tipi solo dal contratto OpenAPI: date,
// sostituzioni e permessi li decide il server. Gli importi viaggiano come testo decimale, mai come numero con la virgola mobile.
import type { components } from "@hcm/api-types";
import type { Client } from "../api/client";
import { prova, type Problema } from "../operatori/api";

type S = components["schemas"];
export type Elenco = S["TarElenco"];
export type Voce = S["TarVoce"];
export type Revisione = S["TarRevisione"];
export type Nuova = S["TarNuova"];
export type Tipo = Voce["kind"];
export type Motivo = NonNullable<Nuova["correction_reason"]>;

const RATES = "/api/v1/tenants/{tenant_id}/reporting/rates";
export const leggiTariffe = (client: Client, tenantId: string, segnale?: AbortSignal) =>
  prova<Elenco>(() => client.GET(RATES, { params: { path: { tenant_id: tenantId } }, ...(segnale ? { signal: segnale } : {}) }));
export const salvaTariffa = (client: Client, tenantId: string, corpo: Nuova) => prova<Voce>(() => client.POST(RATES, { params: { path: { tenant_id: tenantId } }, body: corpo }));

export const TIPI: { valore: Tipo; testo: string; quale: string; titolo: string; per: string }[] = [
  { valore: "orario_qualifica", testo: "Costo orario di una qualifica", quale: "Qualifica", titolo: "Costo orario per qualifica", per: "all'ora" },
  { valore: "chilometro", testo: "Costo al chilometro", quale: "", titolo: "Costo al chilometro", per: "al chilometro" },
  { valore: "ricavo_prestazione", testo: "Ricavo di una prestazione", quale: "Prestazione", titolo: "Ricavo per prestazione", per: "a visita" },
  { valore: "orario_operatore", testo: "Costo orario di una persona", quale: "Persona", titolo: "Costo orario per persona", per: "all'ora" },
];
export const MOTIVI: { valore: Motivo; testo: string }[] = [
  { valore: "tariffa_mancante", testo: "La tariffa c'era già, ma non era nel programma" }, { valore: "valore_sbagliato", testo: "L'importo era sbagliato" },
  { valore: "data_sbagliata", testo: "La data era sbagliata" }, { valore: "altro", testo: "Altro" },
];
export const testoMotivo = (m: Motivo) => MOTIVI.find((x) => x.valore === m)?.testo ?? "Altro";

/** «20,50» diventa «20.50». Il punto delle migliaia non si accetta: «1.000» si potrebbe leggere come un euro. */
export function leggiEuro(testo: string): string | undefined {
  const t = testo.trim().replace(/\s*€$/, "");
  return /^\d{1,6}(,\d{1,4}|\.\d{1,2})?$/.test(t) && Number(t.replace(",", ".")) <= 100_000 ? t.replace(",", ".") : undefined;
}
export const scriviEuro = (valore: string | null) => (valore === null ? "Nessuna" : `${Number(valore).toLocaleString("it-IT", { minimumFractionDigits: 2, maximumFractionDigits: 4, useGrouping: true })} €`);

export const inVigore = (v: Voce) => v.revisions.filter((r) => r.superseded_at === null);
/** La tariffa che vale in un giorno: l'ultima cominciata fra quelle in vigore. */
export const valeIl = (v: Voce, giorno: string) => inVigore(v).filter((r) => r.effective_from <= giorno).sort((a, b) => b.effective_from.localeCompare(a.effective_from))[0];
export const prossima = (v: Voce, giorno: string) => inVigore(v).filter((r) => r.effective_from > giorno).sort((a, b) => a.effective_from.localeCompare(b.effective_from))[0];

export function testoErroreTariffe(p: Problema): string {
  if (p.stato === 403) return "Errore: le tariffe le vede e le cambia solo la Direzione di tutte le sedi.";
  if (p.stato === 404) return "Errore: la voce scelta non è più disponibile. Ricarica la pagina.";
  if (p.stato === 409) return "Errore: qualcuno ha cambiato questa tariffa mentre la scrivevi. L'elenco è aggiornato: controlla e salva di nuovo.";
  if (p.stato === 422) return "Errore: controlla importo, data e motivo, poi salva di nuovo.";
  return "Errore: la tariffa non è stata salvata. Riprova tra poco.";
}
