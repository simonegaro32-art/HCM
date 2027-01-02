// Il menu dell'hub (DEC-220; docs/design/01_Piano_Fase_Design.md §4): quattro sezioni, Cerca e Impostazioni con sei voci.
// Ogni pagina sta in un posto solo. Nascondere una voce e solo una comodita: i permessi li decide il server.
import type { NomeIcona } from "../componenti/Icona";
import { NOMI } from "../testi/parole";

export type Pagina = keyof typeof NOMI;
export type Vista = Pagina | "impostazioni";

export interface Gruppo {
  nome: string;
  pagine: readonly Pagina[];
}
export type NomeSezione = "Agenda" | "Pazienti" | "Squadra" | "Messaggi";
export const SEZIONI: readonly (Gruppo & { nome: NomeSezione; icona: NomeIcona })[] = [
  { nome: "Agenda", icona: "agenda", pagine: ["inizio", "visite", "richieste", "bozze", "conflitti", "avvisi", "indirizzi"] },
  { nome: "Pazienti", icona: "persona", pagine: ["pazienti"] },
  { nome: "Squadra", icona: "squadra", pagine: ["operatori", "turni", "veicoli", "mappa", "checklist"] },
  { nome: "Messaggi", icona: "messaggi", pagine: ["messaggi", "annunci"] },
];
export const CERCA: Gruppo = { nome: "Cerca", pagine: ["cerca"] };
export const IMPOSTAZIONI: readonly (Gruppo & { spiega: string })[] = [
  { nome: "Azienda", spiega: "Sedi, logo e nome", pagine: ["onboarding", "sedi", "marchio"] },
  { nome: "Prestazioni e regole", spiega: "Prestazioni, qualifiche, margini di viaggio, file dei turni", pagine: ["cataloghi", "parametri", "formati"] },
  { nome: "Persone e accessi", spiega: "Chi entra e che cosa può fare", pagine: ["account", "permessi"] },
  { nome: "Statistiche", spiega: "Visite, tempi, costi e ricavi", pagine: ["statistiche"] },
  { nome: "Archivio", spiega: "Che cosa è cambiato, dati da scaricare", pagine: ["storico", "esporta", "eventi"] },
  { nome: "Il mio profilo", spiega: "Password, disponibilità per le urgenze, uscita", pagine: ["mio"] },
];

/** Pagine che mostrano i dati della sede attiva: senza sede non si aprono. */
const DI_SEDE: ReadonlySet<Vista> = new Set<Vista>([
  "inizio", "visite", "richieste", "bozze", "conflitti", "indirizzi", "pazienti", "operatori", "turni", "veicoli", "mappa", "checklist",
  "messaggi", "annunci", "cerca", "parametri", "storico", "esporta", "eventi",
]);
/** Pagine che l'hub mostra a chiunque entri; le altre solo a Direzione e Amministrativi. */
const DI_TUTTI: ReadonlySet<Pagina> = new Set<Pagina>(["inizio", "visite", "bozze", "cerca", "parametri", "storico", "esporta", "eventi", "mio"]);
const DI_DIREZIONE: ReadonlySet<Pagina> = new Set<Pagina>(["statistiche", "permessi"]);

export const vuoleSede = (v: Vista) => DI_SEDE.has(v);

export interface Chi {
  ruolo: string;
  conSede: boolean;
  /** Configurazione iniziale ancora da finire. */
  daConfigurare: boolean;
  /** Il server ha gia risposto di no per questa pagina. */
  negata(p: Pagina): boolean;
  /** La pagina aperta resta nel menu anche se negata: la pagina dice perche. */
  aperta: Vista;
}
export function siVede(p: Pagina, chi: Chi): boolean {
  if (vuoleSede(p) && !chi.conSede) return false;
  if (p === "onboarding") return chi.daConfigurare;
  if (DI_DIREZIONE.has(p)) return chi.ruolo === "direzione";
  if (!DI_TUTTI.has(p) && chi.ruolo !== "direzione" && chi.ruolo !== "amministrativo") return false;
  return p === chi.aperta || !chi.negata(p);
}
/** I gruppi con almeno una pagina da mostrare, ciascuno con le sole pagine da mostrare. */
export function gruppiVisibili<G extends Gruppo>(gruppi: readonly G[], chi: Chi): G[] {
  return gruppi.map((g) => ({ ...g, pagine: g.pagine.filter((p) => siVede(p, chi)) })).filter((g) => g.pagine.length > 0);
}
