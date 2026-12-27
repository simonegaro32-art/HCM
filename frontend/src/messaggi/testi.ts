// Testi dei messaggi con gli operatori: chi legge, che cosa manca e perché non si può scrivere.
import type { Problema } from "../operatori/api";
import type { Conversazione, Destinazione, MessaggioChat } from "./api";

export const TIPO: Record<Destinazione["kind"], string> = { sede: "Canale della sede", individuale: "Solo voi due" };

export const chiLegge = (d: Destinazione, nome: string, sede: string) =>
  d.kind === "sede"
    ? `Lo leggono ${nome} e tutto l'ufficio della sede ${sede}. Gli altri operatori no.`
    : `Lo leggete solo tu e ${nome}. I colleghi e la Direzione no.`;

export const statoConversazione = (c: Conversazione): string | undefined =>
  c.unread_count ? `${c.unread_count} da leggere` : c.last_message.author_side === "operatore" ? "Senza risposta" : undefined;

/** Ore dopo: il telefono era senza rete. */
export const scrittoPrima = (m: Pick<MessaggioChat, "written_at" | "sent_at">) => Date.parse(m.sent_at) - Date.parse(m.written_at) > 120_000;

export function testoMenu(n: number | "non_letti" | undefined, urgenti: number | "non_lette" = 0): string {
  if (n === "non_letti" || urgenti === "non_lette") return "Messaggi (non aggiornati)";
  const parti = [n ? `${n} da leggere` : "", urgenti ? `${urgenti} ${urgenti === 1 ? "urgente" : "urgenti"}` : ""].filter(Boolean);
  return parti.length ? `Messaggi (${parti.join(", ")})` : "Messaggi";
}

export function testoErroreMessaggi(p: Problema, azione: string): string {
  if (p.stato === 403) return "Errore: il tuo accesso non consente questa operazione.";
  if (p.code === "destinatario_non_attivo") return "Errore: questa persona non può più ricevere messaggi in questa sede. Il messaggio non è partito.";
  if (p.code === "evento_duplicato") return "Errore: questo messaggio risulta già inviato con un testo diverso. Controlla la conversazione prima di riscriverlo.";
  if (p.code === "contesto_sede_diverso") return "Errore: la sede di lavoro è cambiata in un'altra finestra.";
  if (p.stato === 404) return "Errore: la conversazione non è più disponibile.";
  if (p.stato === 422) return "Errore: il testo non è valido. Scrivi da 1 a 2000 caratteri, senza simboli di controllo.";
  if (p.stato === 503) return `Errore: il servizio non è disponibile. ${azione} non è riuscito: riprova tra poco.`;
  return `Errore: ${azione} non è riuscito. Riprova.`;
}
