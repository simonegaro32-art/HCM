/**
 * Il lavoro dell'operatore, con o senza rete (W-OPS-007, W-ARC-009, W-APP-010, W-APP-005, W-APP-009; DEC-148…152). Logica pura:
 * coda, copia locale, rete e orologio sono iniettati.
 *
 * - Si lavora sempre sul telefono: ogni registrazione si salva cifrata nella coda e poi si invia da sola, appena si può.
 * - Ciò che si vede = ultimi dati letti + registrazioni non ancora comprese in quei dati. Una registrazione respinta dalla sede
 *   non cambia lo stato mostrato: resta fra quelle da controllare finché l'operatore non la legge.
 * - L'ora di una registrazione è l'ora del server stimata nel momento in cui la si fa.
 * - Una lettura cominciata prima di una conferma non riporta indietro lo stato: ogni dato ricorda quando è cominciata la lettura.
 * - Nessun dato si scrive se nel frattempo la sessione è cambiata.
 */
import {
  aperta, azioniAmmesse, chiusa, leggiAgenda, leggiVisita, notaPulita, segnaAperta, statoDopo, validaAgenda, validaVisita,
  type Agenda, type Azione, type Evento, type Motivo, type Registrazione, type Visita, type VoceAgenda,
} from "../agenda/agenda-pura";
import { FUSO_PREDEFINITO, oggiIn, piuGiorni } from "../agenda/date-pura";
import { puoInviare, puoOperare, type VistaPorta } from "../auth/porta-offline-pura";
import { orologiDiscordi, passato, type Istanti } from "../auth/titolo-offline-pura";
import { leggiChecklist, leggiRisposta, type ChecklistDelGiorno, type Spunta, type VoceMia } from "../checklist/checklist-pura";
import { conLetti, leggiAvvisi, segnaLetto, validaAvvisi, type Avvisi, type Avviso } from "../avvisi/avvisi-pura";
import { finestraTurni, leggiProfilo, leggiTurni, validaProfilo, validaTurni, type Profilo, type Turni } from "../profilo/profilo-pura";
import { contenutoCorrezione, correzioneDa, TIPO_CORREZIONE, type PropostaIndirizzo } from "../domicilio/domicilio-pura";
import {
  contenutoMessaggio, conversazioneCon, daConservare, daLeggere, fileDi, leggiChat, leggiPagina, mancano, righe, segnaLetti, testoPulito, TIPO_MESSAGGIO, ultimoNumero, unisci, validaChat, validaPagina,
  type Chat, type Destinatario, type Letto, type Locale, type Pagina, type Riga, type StatoRiga,
} from "../messaggi/messaggi-pura";
import { cerca, type Risultati } from "../messaggi/ricerca-pura";
import { leggiAnnuncio, leggiAnnunci, leggiArchivio, scaduto, segnaAperto, validaAnnunci, type Annunci, type Annuncio, type AnnuncioIntero } from "../annunci/annunci-pura";
import {
  chiediFile, mandaFile, scaricaFile, SPAZIO_RICEVUTI, type Allegato, type ArchivioFile, type EsitoFile, type FileInUscita, type FileLetto, type FileRicevuto, type FileScelto, type ProblemaFile, type StatoFile,
} from "../file/file-pura";
import { ATTESA_FILE_MS, type Fetch } from "../rete-pura";
import { contenuto, eSegnalazione, TIPO_FINE_TURNO, tipoDi, type Segnalazione } from "../segnala/segnala-pura";
import { AzioneNegata, bersaglio, type Ambito, type Coda, type Trasporto, type Voce } from "../sync/coda";
import { HandshakeRichiesto, ReteAssente, type DatiComando } from "../sync/trasporto";
import type { ArchivioCopie, TipoCopia } from "./copia-pura";

/** Quanto restano validi sullo schermo i dati appena letti dal server, anche senza titolo offline. */
const FRESCHI_MS = 2 * 60_000;
/** Dopo quanto un dettaglio si rilegge anche se dall'agenda non risulta cambiato. */
const RILETTURA_DETTAGLIO_MS = 6 * 3_600_000;
const INVIATE_MS = 24 * 3_600_000;
/** Profilo e turni cambiano di rado: il giro automatico li rilegge ogni tanto, la schermata Profilo sempre. */
const RILETTURA_PROFILO_MS = 15 * 60_000;
const RESPINTE_MS = 48 * 3_600_000;
const LETTURE_INSIEME = 4;
/** Senza il permesso dei messaggi si richiede così di rado (VALORE PROVVISORIO). */
const PAUSA_CHAT_NEGATA_MS = 10 * 60_000;

const TIPO_AZIONE: Record<Azione, string> = {
  arrivo: "visit.arrival_confirmed", inizio: "visit.started", fine: "visit.completed", interruzione: "visit.interrupted", non_eseguita: "visit.not_performed",
};
const TIPO_SPUNTA = "checklist.item_checked";
const AZIONE_DI = new Map(Object.entries(TIPO_AZIONE).map(([a, t]) => [t, a as Azione]));

export interface Letta<T> {
  readonly dati: T;
  /** Quando è cominciata la lettura (orologio del telefono). */
  readonly alle: number;
}
export interface Finestra { readonly da: string; readonly a: string }
export interface Inviata { readonly voce: Voce; readonly quando: number }

export type Problema = "rete" | "errore" | "negato" | null;

/** Ciò che le schermate leggono. Ogni cambiamento è un oggetto nuovo. */
export interface Istantanea {
  readonly pronta: boolean;
  readonly agenda: (Letta<Agenda> & { readonly finestra: Finestra }) | null;
  readonly visite: ReadonlyMap<string, Letta<Visita>>;
  readonly checklist: Letta<ChecklistDelGiorno> | null;
  readonly inAttesa: readonly Voce[];
  readonly daControllare: readonly Voce[];
  readonly daVerificare: readonly Voce[];
  readonly inviate: readonly Inviata[];
  /** Registrazioni respinte che l'operatore ha già letto. */
  readonly respinte: readonly Inviata[];
  /** Visite modificate già aperte dall'operatore: id -> impronta vista. */
  readonly aperte: ReadonlyMap<string, string>;
  /** Avvisi della sede. I segni di lettura fatti qui stanno in `letti` finché il server non li conosce: id -> `last_at` visto. */
  readonly avvisi: Letta<Avvisi> | null;
  readonly letti: ReadonlyMap<string, string>;
  readonly problemaAvvisi: Problema;
  readonly profilo: Letta<Profilo> | null;
  readonly turni: (Letta<Turni> & { readonly finestra: Finestra }) | null;
  readonly problemaProfilo: Problema;
  /** Conversazioni della sede di adesso, i loro messaggi e fin dove si è letto qui, per id della conversazione. */
  readonly chat: Letta<Chat> | null;
  readonly messaggi: ReadonlyMap<string, Pagina>;
  readonly chatLette: ReadonlyMap<string, number>;
  readonly problemaChat: Problema;
  /** Annunci attivi della sede di adesso, i loro testi e quando si sono aperti qui, finché la sede non lo sa. Per id dell'annuncio. */
  readonly annunci: Letta<Annunci> | null;
  readonly testiAnnunci: ReadonlyMap<string, string>;
  readonly annunciAperti: ReadonlyMap<string, string>;
  readonly problemaAnnunci: Problema;
  /** File da mandare con i propri messaggi, per id. `null`: non ancora letti dal telefono. */
  readonly inUscita: ReadonlyMap<string, FileInUscita> | null;
  /** Quello che sta partendo adesso. */
  readonly inInvio: string | null;
  /** Un file non parte anche se c'è rete. */
  readonly problemaFile: ProblemaFile | null;
  /** File ricevuti che si aprono anche senza rete, per id. */
  readonly ricevuti: ReadonlyMap<string, FileRicevuto>;
  /** Perché l'ultima lettura dell'agenda non è riuscita. La checklist è un altro permesso e un'altra lettura. */
  readonly problema: Problema;
  readonly problemaChecklist: Problema;
  /** L'ultimo invio non è riuscito, e non per la rete: il server ha risposto con un errore o il telefono non ha potuto scrivere. */
  readonly invioFallito: boolean;
}

const VUOTA: Istantanea = {
  pronta: false, agenda: null, visite: new Map(), checklist: null, inAttesa: [], daControllare: [], daVerificare: [], inviate: [], respinte: [], aperte: new Map(), problema: null, problemaChecklist: null, invioFallito: false,
  avvisi: null, letti: new Map(), problemaAvvisi: null, profilo: null, turni: null, problemaProfilo: null, chat: null, messaggi: new Map(), chatLette: new Map(), problemaChat: null,
  annunci: null, testiAnnunci: new Map(), annunciAperti: new Map(), problemaAnnunci: null, inUscita: null, inInvio: null, problemaFile: null, ricevuti: new Map(),
};

// --- Lettura delle voci ------------------------------------------------------------------------------------------------

export function comando(v: Voce): DatiComando | null {
  try {
    const d = JSON.parse(v.dati) as Partial<DatiComando> | null;
    return d !== null && typeof d.target_id === "string" && typeof d.occurred_at === "string" && typeof d.payload === "object" && d.payload !== null ? (d as DatiComando) : null;
  } catch {
    return null;
  }
}
/** L'azione sulla visita, `undefined` se la voce è una spunta o non si riconosce. */
export const azioneDi = (v: Voce): Azione | undefined => AZIONE_DI.get(v.tipo);
/** Il codice del server dentro il motivo della voce («conflitto: visita_cambiata»). */
export const codiceDi = (v: Voce): string => v.motivo?.split(": ")[1] ?? "";

// --- Proiezione --------------------------------------------------------------------------------------------------------

/** Le voci che i dati letti alle `alle` non comprendono ancora: confermate dopo, poi quelle in attesa. */
function daAggiungere(s: Istantanea, id: string, alle: number): { voce: Voce; attesa: boolean; /** Quando la sede l'ha confermata. */ quando: number }[] {
  return [
    ...s.inviate.filter((i) => i.quando >= alle && bersaglio(i.voce) === id).map((i) => ({ voce: i.voce, attesa: false, quando: i.quando })),
    ...s.inAttesa.filter((v) => bersaglio(v) === id).map((voce) => ({ voce, attesa: true, quando: Infinity })),
  ];
}

export interface Segni {
  /** Registrazioni di questa visita ancora sul telefono. */
  readonly inAttesa: number;
  readonly daControllare: readonly Voce[];
}

/** La visita come sta adesso secondo il telefono, con le registrazioni che la sede non ha ancora (o non ancora mostrato). */
export function proietta(s: Istantanea, letta: Letta<Visita>): Visita & Segni;
export function proietta(s: Istantanea, letta: Letta<VoceAgenda>): VoceAgenda & Segni;
export function proietta(s: Istantanea, letta: Letta<VoceAgenda | Visita>): (VoceAgenda | Visita) & Segni {
  let v: VoceAgenda | Visita = letta.dati;
  // il blocco della sede vale appena arriva con l'agenda, anche se la scheda è ancora quella di prima (DEC-159)
  const nellAgenda = s.agenda?.dati.items.find((x) => x.id === v.id);
  const voce = s.agenda !== null && s.agenda.alle > letta.alle ? nellAgenda : undefined;
  if (voce?.assignment_execution_state !== undefined) v = { ...v, assignment_execution_state: voce.assignment_execution_state };
  // punto e indirizzo segnalato arrivano solo con l'agenda: la scheda della visita non li ha
  if (nellAgenda !== undefined) v = { ...v, coordinates: nellAgenda.coordinates ?? null, address_proposal: nellAgenda.address_proposal ?? null };
  const saputo = nellAgenda === undefined ? letta.alle : s.agenda!.alle;
  let inAttesa = 0;
  for (const { voce, attesa, quando: arrivata } of daAggiungere(s, v.id, Math.min(letta.alle, saputo))) {
    if (attesa) inAttesa += 1;
    const azione = azioneDi(voce);
    const c = comando(voce);
    if (voce.tipo === TIPO_CORREZIONE && c !== null && arrivata >= saputo) v = { ...v, address_proposal: correzioneDa(c.payload) }; // ci si va subito, anche senza rete
    if (arrivata < letta.alle) continue;
    const stato = azione === undefined ? undefined : statoDopo(v.execution_state, azione);
    if (azione === undefined || c === null || stato === undefined) continue; // già compresa nei dati letti
    const quando = c.occurred_at;
    // registrata prima che la sede riaprisse la visita: non la chiude (stessa regola del server)
    if (v.execution?.reopened_at && Date.parse(quando) < Date.parse(v.execution.reopened_at)) continue;
    const motivo = (c.payload["reason"] as Motivo | undefined) ?? null;
    const prima = v.execution ?? { arrived_at: null, started_at: null, ended_at: null, closed_at: null, reason_code: null };
    v = {
      ...v,
      execution_state: stato,
      execution: {
        ...prima,
        ...(azione === "arrivo" ? { arrived_at: quando } : {}),
        ...(azione === "inizio" ? { started_at: quando } : {}),
        ...(azione === "fine" || azione === "interruzione" ? { ended_at: quando } : {}),
        ...(chiusa(stato) ? { closed_at: quando, reason_code: motivo } : {}),
      },
    };
    if ("execution_events" in v) {
      const evento: Evento = { id: voce.id, event_type: azione, occurred_at: quando, operator_name: "te", reason_code: motivo, note: c.payload["note"] ?? null, received_at: null };
      v = { ...v, execution_events: [...v.execution_events, evento] };
    }
  }
  const modified = v.modified && s.aperte.get(v.id) !== v.revision;
  return { ...v, modified, inAttesa, daControllare: s.daControllare.filter((x) => bersaglio(x) === v.id) };
}

export type ChecklistVista = ChecklistDelGiorno & { readonly inAttesa: ReadonlySet<string> };

/** La checklist con le spunte non ancora comprese; `inAttesa`: le voci la cui spunta è ancora sul telefono. */
export function proiettaChecklist(s: Istantanea, letta: Letta<ChecklistDelGiorno>): ChecklistVista {
  const inAttesa = new Set<string>();
  const checklists = letta.dati.checklists.map((k) => {
    const spunte = new Map<string, Spunta>();
    for (const { voce, attesa } of daAggiungere(s, k.checklist_id, letta.alle)) {
      const p = comando(voce)?.payload;
      if (voce.tipo !== TIPO_SPUNTA || p?.["item_id"] === undefined) continue;
      spunte.set(p["item_id"], p["status"] as Spunta);
      if (attesa) inAttesa.add(p["item_id"]);
    }
    return { ...k, items: k.items.map((v) => (spunte.has(v.item_id) ? { ...v, status: spunte.get(v.item_id)! } : v)) };
  });
  return { ...letta.dati, checklists, inAttesa };
}

/** Gli orari previsti cambiano anche da soli, senza una versione nuova della visita. */
function altriOrari(a: Pick<Visita, "expected_start" | "delay">, b: Pick<Visita, "expected_start" | "delay">): boolean {
  const chiave = (v: typeof a) => [v.expected_start, v.delay?.expected_start, v.delay?.expected_end, v.delay?.state, v.delay?.return_to_site_possible === true].join("|");
  return chiave(a) !== chiave(b);
}

/** L'ora dei dati della scheda, se la sede l'ha cambiata e il telefono non ha ancora letto la versione nuova. */
export function schedaVecchia(s: Istantanea, id: string): number | null {
  const letta = s.visite.get(id);
  const voce = s.agenda?.dati.items.find((v) => v.id === id);
  if (letta === undefined || voce === undefined || s.agenda!.alle <= letta.alle) return null;
  const cambiata = voce.revision !== letta.dati.revision || voce.execution?.revision !== letta.dati.execution?.revision;
  return cambiata || altriOrari(voce, letta.dati) ? letta.alle : null;
}

/** Un'altra visita aperta che impedisce di arrivare a questa. Non conta quella chiusa dal telefono con una registrazione respinta:
 * la controlla l'ufficio (stessa regola del server). */
export function altraAperta(s: Istantanea, id: string, adesso: number): boolean {
  const chiuse = new Set([...s.daControllare, ...s.respinte.map((r) => r.voce)].filter((v) => ["fine", "interruzione", "non_eseguita"].includes(azioneDi(v) ?? "")).map(bersaglio));
  return [...s.visite.values()].some(
    (l) => l.dati.id !== id && l.dati.actions_until !== null && Date.parse(l.dati.actions_until) > adesso && !chiuse.has(l.dati.id) && aperta(proietta(s, l).execution_state),
  );
}

export type EsitoVoce = { tipo: "inviata" } | { tipo: "in_attesa" } | { tipo: "respinta"; codice: string };
export function esitoVoce(s: Istantanea, id: string): EsitoVoce {
  const k = s.daControllare.find((v) => v.id === id) ?? s.respinte.find((r) => r.voce.id === id)?.voce; // anche dopo «Ho capito»
  if (k !== undefined) return { tipo: "respinta", codice: codiceDi(k) };
  return s.inAttesa.some((v) => v.id === id) || s.daVerificare.some((v) => v.id === id) ? { tipo: "in_attesa" } : { tipo: "inviata" };
}

/** Non si può registrare adesso, per lo stato delle cose e non per il permesso: nulla è stato salvato. */
export class NonPossibile extends Error {
  constructor(readonly codice: "urgente_senza_testo" | "stato_cambiato" | "altra_visita_aperta" | "visita_da_chiudere" | "gia_segnalata" | "sede_cambiata") {
    super(codice);
  }
}
export const testoNonPossibile = (e: NonPossibile) =>
  ({
    altra_visita_aperta: "La squadra ha un'altra visita aperta: chiudi prima quella.", stato_cambiato: "Lo stato della visita è cambiato: controllalo qui sotto.",
    visita_da_chiudere: "Hai una visita aperta: aprila dall'agenda e chiudila, poi segnala la fine del turno.", gia_segnalata: "Hai già segnalato la fine del turno: parte da sola appena c'è rete.",
    sede_cambiata: "Adesso lavori in un'altra sede: torna indietro e scegli di nuovo a chi scrivere.",
    urgente_senza_testo: "Un messaggio urgente deve avere un testo: scrivi che cosa succede.",
  })[e.codice];
/** Avvisi come li vede l'operatore adesso; niente se il lavoro senza rete non è valido. */
export const avvisiVisti = (s: Istantanea): Avviso[] => (s.avvisi === null ? [] : conLetti(s.avvisi.dati, s.letti));

/** I messaggi con qualcuno: quelli della sede e i propri ancora sul telefono, confermati da poco o non accettati. */
export function messaggiCon(s: Istantanea, d: Destinatario): Riga[] {
  const sede = s.chat?.dati.site?.site_id;
  if (s.chat === null || sede === undefined) return [];
  const locale = (stato: StatoRiga) => (v: Voce): Locale[] => {
    const c = v.tipo === TIPO_MESSAGGIO ? comando(v) : null;
    return c === null ? [] : [{ id: v.id, target_id: c.target_id, occurred_at: c.occurred_at, payload: c.payload, stato, ...(v.stato === "conflitto" ? { codice: codiceDi(v) } : {}) }];
  };
  const locali = [
    ...s.inviate.map((i) => i.voce).flatMap(locale("sede")), ...s.inAttesa.flatMap(locale("attesa")),
    ...[...s.respinte.map((r) => r.voce), ...s.daControllare, ...s.daVerificare].flatMap(locale("respinto")),
  ];
  // confermata e tolta dalla coda sono due scritture: per un attimo la stessa voce è in entrambe
  const unici = [...new Map([...locali].reverse().map((l) => [l.id, l])).values()].sort((a, b) => Date.parse(a.occurred_at) - Date.parse(b.occurred_at));
  const c = conversazioneCon(s.chat.dati, d);
  return righe(d, sede, c === undefined ? undefined : s.messaggi.get(c.id), unici, c, s.inUscita ?? new Map());
}
/** Un messaggio con dei file parte solo quando la sede li ha ricevuti e controllati tutti. */
export const conFilePronti = (s: Istantanea, v: Voce): boolean => fileDi(comando(v)?.payload).every((id) => s.inUscita?.get(id)?.stato === "pronto");
export function daLeggereCon(s: Istantanea, d: Destinatario): number {
  const c = s.chat === null ? undefined : conversazioneCon(s.chat.dati, d);
  return c === undefined ? 0 : daLeggere(c, s.chatLette.get(c.id), s.messaggi.get(c.id));
}
/** Dopo un file non passato (VALORE PROVVISORIO). */
const PAUSA_FILE_MS = 5 * 60_000;
/** L'ufficio gli ha tolto gli allegati: non si aprono più nemmeno quelli già sul telefono, e `potaFile` li toglie. */
export const fileVietati = (s: Istantanea): boolean => [s.chat?.dati, s.annunci?.dati].some((d) => d?.site != null && d.can_attach === false);
export const chatDaLeggere = (s: Istantanea): number => (s.chat?.dati.items ?? []).reduce((n, c) => n + daLeggere(c, s.chatLette.get(c.id), s.messaggi.get(c.id)), 0);

export type AnnuncioVisto = Annuncio & { readonly nuovo: boolean };
/** Gli annunci sul telefono come stanno adesso: quelli scaduti intanto sono già in archivio, anche senza rete. */
export function annunciVisti(s: Istantanea, adesso: number): { attivi: AnnuncioVisto[]; scaduti: AnnuncioVisto[] } {
  const tutti = (s.annunci?.dati.items ?? []).map((a) => ({ ...a, nuovo: a.opened_at === null && !s.annunciAperti.has(a.id) }));
  return { attivi: tutti.filter((a) => !scaduto(a, adesso)), scaduti: tutti.filter((a) => scaduto(a, adesso)) };
}
export const annunciNuovi = (s: Istantanea, adesso: number): number => annunciVisti(s, adesso).attivi.filter((a) => a.nuovo).length;

/** Ciò che c'è da leggere è arrivato tutto prima di quell'istante. Nel dubbio no: il riepilogo del rientro non deve nascondere una novità. */
export function arrivatePrima(s: Istantanea, inizio: string | null | undefined, adesso: number): boolean {
  if (inizio === null || inizio === undefined) return false;
  const prima = (iso: string) => Date.parse(iso) < Date.parse(inizio);
  const conversazioni = (s.chat?.dati.items ?? []).filter((c) => daLeggere(c, s.chatLette.get(c.id), s.messaggi.get(c.id)) > 0);
  return conversazioni.every((c) => prima(c.last_message.sent_at)) && annunciVisti(s, adesso).attivi.filter((a) => a.nuovo).every((a) => prima(a.published_at));
}

export interface OpzioniLavoro {
  readonly ambito: Ambito;
  readonly coda: Coda;
  readonly copie: ArchivioCopie;
  readonly file: ArchivioFile;
  readonly nuovoId: () => string;
  readonly trasporto: Trasporto;
  readonly fetch: Fetch;
  readonly base: string;
  readonly vista: () => VistaPorta;
  readonly istanti: () => Istanti;
  readonly oraServerStimata: () => number | null;
  readonly handshakeRiuscito: () => boolean;
  /** Rinnova la sessione se serve e rifà l'handshake. */
  readonly ricontrolla: () => Promise<void>;
  /** Il server non ha risposto: prima di inviare ancora serve un handshake nuovo (V4). */
  readonly suReteAssente: () => void;
  /** `false` appena la sessione di questo account non è più quella aperta. */
  readonly attiva: () => boolean;
  /** Errore del telefono (archivio che non risponde): mai con dati di pazienti. */
  readonly suErrore?: (dove: string, errore: unknown) => void;
}

export class Lavoro {
  private s: Istantanea = VUOTA;
  private readonly ascoltatori = new Set<() => void>();
  private aggiornamento: Promise<void> | null = null;
  private invio: Promise<boolean> | null = null;
  private ancora = false;
  private subito = false;
  private serie: Promise<unknown> = Promise.resolve();
  private lettaAlle: Istanti | null = null; // l'ultima lettura riuscita
  private ultimoIstante = 0; // l'ora del telefono più avanti vista finora
  /** `as_of` dell'ultima agenda salvata per intero, con le schede cambiate: si dice alla sede alla lettura dopo (DEC-160). */
  private noto: string | null = null;
  /** Schede lette che l'archivio non ha preso: si rileggono al giro dopo. */
  private readonly nonSalvate = new Set<string>();
  private sediChieste = ""; // sedi per cui si è già chiesto un titolo nuovo
  private caricamento: Promise<void> | null = null;
  private letturaChat: Promise<void> | null = null;
  private chatNegataAlle: number | null = null;
  private letturaAnnunci: Promise<void> | null = null;
  private annunciNegatiAlle: number | null = null;
  private partenza: Promise<void> | null = null;
  private altriFile = false;
  private arrivo: Promise<void> | null = null;
  /** File di annunci che la sede non dà: non si richiedono a ogni giro, ogni rifiuto è registrato. */
  /** File degli annunci da non richiedere a ogni giro: negati, o che sul telefono non ci stanno. */
  private readonly fileNegati = new Set<string>();
  /** Fino a quando non rimandare un file che non è passato: ogni tentativo lo rispedisce tutto. */
  private readonly filePausa = new Map<string, { readonly fino: number; readonly perche: ProblemaFile }>();
  /** Testi cominciati e non inviati, per destinatario. Solo in memoria: con l'app si chiudono anche loro. */
  readonly bozze = new Map<string, string>();
  readonly bozzeFile = new Map<string, readonly FileScelto[]>();

  constructor(private readonly o: OpzioniLavoro) {}

  /** La coda di questo account: la revoca deve usare la stessa istanza che invia. */
  get coda(): Coda {
    return this.o.coda;
  }

  readonly istantanea = (): Istantanea => this.s;
  readonly iscrivi = (f: () => void): (() => void) => {
    this.ascoltatori.add(f);
    return () => this.ascoltatori.delete(f);
  };
  private imposta(p: Partial<Istantanea>): void {
    this.s = { ...this.s, ...p };
    for (const f of [...this.ascoltatori]) f();
  }

  private errore(dove: string, e: unknown): void {
    this.o.suErrore?.(dove, e);
  }

  /** L'ora con cui si decide e si registra: quella del server, o quella del telefono finché non si conosce. */
  adesso(): number {
    return this.o.oraServerStimata() ?? this.o.istanti().sistema;
  }

  /**
   * Che cosa si può mostrare (V5): tutto con il titolo offline valido o con dati appena letti dal server; a titolo scaduto da poco
   * solo la visita aperta, per poterla chiudere; altrimenti nulla.
   */
  visibilita(): "tutto" | "solo_aperta" | "nulla" {
    const vista = this.o.vista();
    if (vista.stato !== "revocato" && this.lettaAlle !== null && passato(this.lettaAlle, this.o.istanti()) <= FRESCHI_MS) return "tutto";
    const d = puoOperare(vista, "aperta", this.o.istanti());
    return d.esito === "consenti" ? "tutto" : d.esito === "solo_chiusura" ? "solo_aperta" : "nulla";
  }

  /**
   * L'ora del telefono, con cui si mettono in ordine letture e conferme. Se qualcuno la riporta indietro, ciò che risulterebbe
   * «del futuro» si riporta ad adesso: altrimenti ogni lettura nuova sembrerebbe vecchia.
   */
  private telefono(): number {
    const t = this.o.istanti().sistema;
    if (t < this.ultimoIstante) {
      const l = <T extends { readonly alle: number }>(x: T): T => (x.alle > t ? { ...x, alle: t } : x);
      const q = (i: Inviata): Inviata => (i.quando > t ? { ...i, quando: t } : i);
      const { agenda, checklist, visite, inviate, respinte, avvisi, profilo, turni, chat, annunci } = this.s;
      this.imposta({
        agenda: agenda && l(agenda), checklist: checklist && l(checklist), visite: new Map([...visite].map(([k, v]) => [k, l(v)])),
        inviate: inviate.map(q), respinte: respinte.map(q), avvisi: avvisi && l(avvisi), profilo: profilo && l(profilo), turni: turni && l(turni), chat: chat && l(chat), annunci: annunci && l(annunci),
      });
    }
    this.ultimoIstante = t;
    return t;
  }

  // --- Copia locale ----------------------------------------------------------------------------------------------------

  /** Carica la copia locale e la coda: dopo un riavvio si ritrova tutto, anche senza rete. */
  avvia(): Promise<void> {
    this.caricamento ??= this.carica().catch((e: unknown) => {
      this.caricamento = null; // un errore passeggero non deve fermare l'app fino al riavvio
      this.errore("coda_lettura", e);
      throw e;
    });
    return this.caricamento;
  }

  private async carica(): Promise<void> {
    try {
      await this.o.copie.tieniSolo(this.o.ambito);
      const visite = new Map<string, Letta<Visita>>();
      const aperte = new Map<string, string>();
      const letti = new Map<string, string>();
      let [avvisi, profilo, turni]: [Istantanea["avvisi"], Istantanea["profilo"], Istantanea["turni"]] = [null, null, null];
      let chat: Istantanea["chat"] = null;
      const messaggi = new Map<string, Pagina>();
      const chatLette = new Map<string, number>();
      let annunci: Istantanea["annunci"] = null;
      const testiAnnunci = new Map<string, string>();
      const annunciAperti = new Map<string, string>();
      const inviate: Inviata[] = [];
      const respinte: Inviata[] = [];
      let agenda: Istantanea["agenda"] = null;
      let checklist: Istantanea["checklist"] = null;
      const adesso = this.telefono();
      for (const { letta, ...c } of await this.o.copie.leggi(this.o.ambito)) {
        const alle = Math.min(letta, adesso); // salvata con l'ora del telefono più avanti di adesso
        let d: unknown;
        try {
          d = JSON.parse(c.dati);
        } catch {
          continue; // riga illeggibile: la prossima lettura la riscrive
        }
        if (c.tipo === "visita") {
          const v = validaVisita(d);
          if (v !== null) visite.set(c.chiave, { dati: v, alle });
        } else if (c.tipo === "agenda") {
          const x = d as { finestra?: Finestra; agenda?: unknown };
          const a = validaAgenda(x.agenda);
          if (a !== null && x.finestra !== undefined) agenda = { dati: a, alle, finestra: x.finestra };
        } else if (c.tipo === "checklist") {
          const k = leggiRisposta(d);
          if (k !== null) checklist = { dati: k, alle };
        } else if (c.tipo === "avvisi") {
          const a = validaAvvisi(d);
          if (a !== null) avvisi = { dati: a, alle };
        } else if (c.tipo === "profilo") {
          const x = validaProfilo(d);
          if (x !== null) profilo = { dati: x, alle };
        } else if (c.tipo === "turni") {
          const x = d as { finestra?: Finestra; turni?: unknown };
          const t = validaTurni(x.turni);
          if (t !== null && x.finestra !== undefined) turni = { dati: t, alle, finestra: x.finestra };
        } else if (c.tipo === "chat") {
          const x = validaChat(d);
          if (x !== null) chat = { dati: x, alle };
        } else if (c.tipo === "chat_messaggi") {
          const x = validaPagina(d);
          if (x !== null) messaggi.set(c.chiave, x);
        } else if (c.tipo === "chat_letto") {
          if (Number.isInteger(d)) chatLette.set(c.chiave, d as number);
        } else if (c.tipo === "annunci") {
          const x = validaAnnunci(d);
          if (x !== null) annunci = { dati: x, alle };
        } else if (c.tipo === "annuncio_testo") {
          if (typeof d === "string") testiAnnunci.set(c.chiave, d);
        } else if (c.tipo === "annuncio_aperto") {
          if (typeof d === "string") annunciAperti.set(c.chiave, d);
        } else if (c.tipo === "aperta") aperte.set(c.chiave, String(d));
        else if (c.tipo === "letto") letti.set(c.chiave, String(d));
        else (c.tipo === "inviata" ? inviate : respinte).push({ voce: d as Voce, quando: alle });
      }
      inviate.sort((a, b) => a.quando - b.quando);
      if (!this.o.attiva()) return;
      this.imposta({ agenda, visite, checklist, aperte, inviate, respinte, avvisi, letti, profilo, turni, chat, messaggi, chatLette, annunci, testiAnnunci, annunciAperti });
    } catch (e) {
      this.errore("copia_lettura", e); // senza copia si lavora con la rete: la coda è un'altra tabella
    }
    await this.leggiFile();
    await this.rileggiCoda();
    this.imposta({ pronta: true });
  }

  /** Scrive solo se la sessione è ancora questa; se cambia durante la scrittura, la riga si toglie. */
  private async salva(tipo: TipoCopia, chiave: string, dati: unknown, letta: number): Promise<void> {
    if (!this.o.attiva()) return;
    await this.o.copie.salva(this.o.ambito, { tipo, chiave, dati: JSON.stringify(dati), letta });
    if (!this.o.attiva()) await this.o.copie.rimuovi(this.o.ambito, tipo, chiave);
  }
  private async provaSalva(tipo: TipoCopia, chiave: string, dati: unknown, letta: number): Promise<boolean> {
    try {
      await this.salva(tipo, chiave, dati, letta);
      return true;
    } catch (e) {
      this.errore("copia_scrittura", e);
      return false;
    }
  }
  private async provaRimuovi(tipo: TipoCopia, chiave: string): Promise<void> {
    try {
      await this.o.copie.rimuovi(this.o.ambito, tipo, chiave);
    } catch (e) {
      this.errore("copia_scrittura", e);
    }
  }

  async rileggiCoda(): Promise<void> {
    const { coda } = this.o;
    const [inAttesa, daControllare, daVerificare] = await Promise.all([coda.pendenti(), coda.conflitti(), coda.daVerificare()]);
    this.imposta({ inAttesa, daControllare, daVerificare });
  }

  /** Da dare alla coda come `suConferma`: la registrazione resta nota al telefono finché i dati letti non la comprendono. */
  async confermata(voce: Voce): Promise<void> {
    const quando = this.telefono();
    await this.salva("inviata", voce.id, voce, quando);
    if (!this.o.attiva()) throw new Error("sessione cambiata"); // la voce resta in coda: ripartirà e il server la riconosce
    this.imposta({ inviate: [...this.s.inviate.filter((i) => i.voce.id !== voce.id), { voce, quando }] });
  }

  /** La registrazione è già salvata: se rileggere la coda non riesce non si dice «riprova», o se ne farebbero due. */
  private async accodata(id: string): Promise<void> {
    try {
      await this.rileggiCoda();
    } catch (e) {
      this.errore("coda_lettura", e);
      const voce = await this.o.coda.trova(id).catch(() => undefined);
      if (voce !== undefined) this.imposta({ inAttesa: [...this.s.inAttesa, voce] });
    }
  }

  // --- Registrare --------------------------------------------------------------------------------------------------------

  private inFila<T>(lavoro: () => Promise<T>): Promise<T> {
    const r = this.serie.then(lavoro, lavoro);
    this.serie = r.catch(() => undefined);
    return r;
  }

  private istante(tipo: "nuova" | "aperta", dopo: readonly Voce[]): string {
    const d = puoOperare(this.o.vista(), tipo, this.o.istanti());
    if (d.esito === "nega") throw new AzioneNegata(d.motivo);
    const ora = this.o.oraServerStimata();
    if (ora === null) throw new AzioneNegata("grant_mancante");
    // la stima può tornare indietro di poco dopo un handshake: l'ordine delle registrazioni resta
    return new Date(Math.max(ora, ...dopo.map((v) => Date.parse(comando(v)?.occurred_at ?? "") || 0))).toISOString();
  }

  /** Salva sul telefono la registrazione su una visita e restituisce il suo id. Non aspetta la rete. */
  registra(id: string, r: Registrazione): Promise<string> {
    return this.inFila(async () => {
      await this.avvia();
      const letta = this.s.visite.get(id);
      if (letta === undefined) throw new NonPossibile("stato_cambiato");
      const v = proietta(this.s, letta);
      const giaAperta = aperta(v.execution_state);
      const quando = this.istante(giaAperta ? "aperta" : "nuova", this.s.inAttesa);
      if (!azioniAmmesse(v, Date.parse(quando)).includes(r.azione)) throw new NonPossibile("stato_cambiato");
      if (r.azione === "arrivo" && altraAperta(this.s, id, Date.parse(quando))) throw new NonPossibile("altra_visita_aperta");
      const nota = notaPulita(r.nota);
      const dati: DatiComando = {
        target_id: id, observed_version: v.version, agreement_revision: v.agreement_revision, occurred_at: quando,
        payload: { ...(r.motivo ? { reason: r.motivo } : {}), ...(nota ? { note: nota } : {}) },
      };
      const voce = await this.o.coda.accoda(TIPO_AZIONE[r.azione], dati, { id, aperta: giaAperta });
      await this.accodata(voce);
      return voce;
    });
  }

  /** Salva sul telefono la spunta di una voce della checklist. */
  spunta(checklist: string, voce: Pick<VoceMia, "item_id">, stato: Spunta): Promise<string> {
    return this.inFila(async () => {
      const dati: DatiComando = { target_id: checklist, occurred_at: this.istante("nuova", this.s.inAttesa), payload: { item_id: voce.item_id, status: stato } };
      const id = await this.o.coda.accoda(TIPO_SPUNTA, dati);
      await this.accodata(id);
      return id;
    });
  }

  /**
   * Salva sul telefono un imprevisto o la fine del turno. Nessuna visita cambia: lo decide la sede. Prima di finire il turno si chiude
   * la visita aperta, altrimenti resterebbe a metà.
   */
  segnala(r: Segnalazione): Promise<string> {
    return this.inFila(async () => {
      await this.avvia();
      const quando = this.istante("nuova", this.s.inAttesa);
      if (r.tipo === "fine_turno") {
        if (altraAperta(this.s, "", Date.parse(quando))) throw new NonPossibile("visita_da_chiudere");
        if (this.s.inAttesa.some((v) => v.tipo === TIPO_FINE_TURNO)) throw new NonPossibile("gia_segnalata");
      }
      const id = await this.o.coda.accoda(tipoDi(r), (io: string) => ({ target_id: io, occurred_at: quando, payload: contenuto(r, notaPulita(r.nota)) }) satisfies DatiComando);
      await this.accodata(id);
      return id;
    });
  }

  /** Salva sul telefono la correzione dell'indirizzo. La sede decide: l'anagrafica del paziente non cambia da qui (REQ-OPS-012). */
  proponiIndirizzo(id: string, r: PropostaIndirizzo): Promise<string> {
    return this.inFila(async () => {
      await this.avvia();
      if (!this.s.visite.has(id)) throw new NonPossibile("stato_cambiato");
      const dati: DatiComando = { target_id: id, occurred_at: this.istante("nuova", this.s.inAttesa), payload: contenutoCorrezione(r) };
      const voce = await this.o.coda.accoda(TIPO_CORREZIONE, dati, { id, aperta: false });
      await this.accodata(voce);
      return voce;
    });
  }

  /**
   * Salva sul telefono un messaggio per l'ufficio. Parte da solo, anche ore dopo; da allora non si cambia più. Con la sede cambiata
   * mentre si scriveva non si salva niente: finirebbe a persone diverse da quelle scelte.
   */
  scrivi(d: Destinatario, sede: string, testo: string, urgente = false, file: readonly FileScelto[] = []): Promise<string | null> {
    return this.inFila(async () => {
      await this.avvia();
      const pulito = testoPulito(testo) ?? "";
      if (pulito === "" && file.length === 0) return null;
      if (pulito === "" && urgente) throw new NonPossibile("urgente_senza_testo");
      if (this.s.chat?.dati.site?.site_id !== sede) throw new NonPossibile("sede_cambiata");
      const occurred_at = this.istante("nuova", this.s.inAttesa);
      if (file.length > 0 && this.s.inUscita === null && !(await this.leggiFile())) throw new Error("file sul telefono non leggibili");
      const nuovi = file.map((f): FileInUscita => ({ id: this.o.nuovoId(), nome: f.nome, tipo: f.tipo, byte: f.dati.length, stato: "nuovo", codice: null }));
      try {
        // prima i file e poi il messaggio: un messaggio salvato ha sempre i suoi file
        for (const [i, f] of nuovi.entries()) await this.o.file.aggiungi(this.o.ambito, f, file[i]!.dati);
        if (nuovi.length > 0) this.imposta({ inUscita: new Map([...(this.s.inUscita ?? []), ...nuovi.map((f) => [f.id, f] as const)]) });
        const { target_id, payload } = contenutoMessaggio(d, sede, pulito, urgente, nuovi.map((f) => f.id));
        const id = await this.o.coda.accoda(TIPO_MESSAGGIO, { target_id, occurred_at, payload } satisfies DatiComando);
        await this.accodata(id);
        return id;
      } catch (e) {
        for (const f of nuovi) await this.togliInUscita(f.id);
        throw e;
      }
    });
  }

  /** L'operatore ha letto che la registrazione è stata respinta: si toglie dall'elenco. La sede conserva la sua copia. */
  async hoCapito(id: string): Promise<void> {
    const voce = this.s.daControllare.find((v) => v.id === id);
    if (voce === undefined) return;
    const quando = this.telefono();
    await this.salva("respinta", id, voce, quando);
    await this.o.coda.scarta(id);
    this.imposta({ respinte: [...this.s.respinte, { voce, quando }] });
    await this.rileggiCoda();
  }

  // --- Inviare -----------------------------------------------------------------------------------------------------------

  /**
   * Invia ciò che è in attesa. Una chiamata mentre un invio è in corso fa ripartire il giro: nessuna voce resta indietro.
   * `subito`: lo chiede l'operatore, quindi non si aspetta il prossimo tentativo.
   */
  async invia(subito = false): Promise<void> {
    this.ancora = true;
    this.subito ||= subito;
    this.invio ??= this.eseguiInvio().finally(() => {
      this.invio = null;
    });
    // La rilettura viene dopo, fuori dall'invio: ciò che si registra intanto parte subito.
    const mosse = await this.invio;
    void this.mandaFile();
    if (mosse) await this.aggiorna();
  }

  /** `true` se la sede ha risposto su qualcosa: conviene rileggere. */
  private async eseguiInvio(): Promise<boolean> {
    let mosse = false;
    while (this.ancora) {
      mosse = (await this.svuota()) || mosse;
      try {
        await this.rileggiCoda();
      } catch (e) {
        this.errore("coda_lettura", e);
      }
    }
    return mosse;
  }

  private async svuota(): Promise<boolean> {
    let mosse = false;
    let serveHandshake = false;
    let handshakeRifatto = false;
    const trasporto: Trasporto = {
      invia: async (voci) => {
        try {
          const esiti = await this.o.trasporto.invia(voci);
          // la sede non ha più un file che risultava pronto (tolto dopo un giorno): si richiede e, se manca, si rimanda
          for (const e of esiti) if (e.esito === "attesa" && e.motivo === "allegato_non_pronto") for (const id of fileDi((voci.find((v) => v.id === e.id)?.dati as DatiComando | undefined)?.payload)) await this.segnaFile(id, "mandato");
          return esiti;
        } catch (e) {
          if (e instanceof ReteAssente || e instanceof HandshakeRichiesto) this.o.suReteAssente();
          if (e instanceof HandshakeRichiesto) serveHandshake = true;
          throw e;
        }
      },
    };
    try {
      while (this.ancora && this.o.attiva()) {
        this.ancora = false;
        let subito = this.subito;
        this.subito = false;
        if ((await this.o.coda.pendenti()).length + (await this.o.coda.daVerificare()).length === 0) break;
        if (!this.o.handshakeRiuscito()) {
          await this.o.ricontrolla(); // V4: nessun invio senza un handshake riuscito in questa connessione
          subito ||= this.o.handshakeRiuscito(); // il server ha appena risposto: non serve aspettare ancora
        }
        const esito = await this.o.coda.sincronizza(trasporto, { subito });
        const guasto = esito.errore !== undefined && !(esito.errore instanceof ReteAssente) && !(esito.errore instanceof HandshakeRichiesto);
        if (guasto) this.errore("invio", esito.errore);
        if (guasto !== this.s.invioFallito && (guasto || esito.inviate > 0)) this.imposta({ invioFallito: guasto });
        if (esito.confermate + esito.conflitti > 0) {
          mosse = true;
          this.ancora = true; // più voci di quante ne stiano in un invio
        }
        if (serveHandshake && !handshakeRifatto) {
          handshakeRifatto = true;
          this.ancora = true;
        }
        serveHandshake = false;
        if (esito.bloccato) {
          this.ancora = false;
          break;
        }
      }
    } catch (e) {
      this.ancora = false; // si riprova al prossimo giro
      this.errore("invio", e);
    }
    if (!this.o.attiva()) this.ancora = false;
    return mosse;
  }

  // --- Leggere -----------------------------------------------------------------------------------------------------------

  /** Il giro automatico: prima si invia, poi si rilegge. */
  async giro(subito = false): Promise<void> {
    if (subito) this.filePausa.clear();
    try {
      await this.avvia();
      await this.rileggiCoda();
    } catch {
      return; // già segnalato da `avvia`, o si ritenta al prossimo giro
    }
    if (!this.o.attiva()) return;
    const { stato, titolo } = this.o.vista();
    // titolo scaduto o sostituito, oppure ora del telefono corretta: con la rete se ne prende uno nuovo
    if (stato !== "valido" || (titolo !== null && orologiDiscordi(titolo, this.o.istanti()))) await this.o.ricontrolla();
    if (this.s.inAttesa.length + this.s.daVerificare.length > 0) await this.invia(subito);
    await this.aggiorna();
  }

  /** Rilegge agenda, visite cambiate e checklist, e aggiorna la copia. Una sola alla volta. */
  aggiorna(): Promise<void> {
    this.aggiornamento ??= this.eseguiAggiornamento()
      .catch((e: unknown) => this.errore("aggiornamento", e))
      .finally(() => {
        this.aggiornamento = null;
      });
    return this.aggiornamento;
  }

  fuso(): string {
    return this.s.agenda?.dati.items[0]?.timezone ?? this.s.profilo?.dati.operator?.current_site.timezone ?? FUSO_PREDEFINITO;
  }
  finestra(): Finestra {
    const oggi = oggiIn(this.fuso(), this.adesso());
    return { da: piuGiorni(oggi, -1), a: piuGiorni(oggi, 7) };
  }

  private letto(): void {
    this.lettaAlle = this.o.istanti();
  }

  private async eseguiAggiornamento(): Promise<void> {
    await this.avvia();
    if (!this.o.attiva()) return;
    const items = await this.leggiGiorni();
    // Due permessi diversi: la checklist si legge anche se l'agenda è negata o non risponde.
    if (!this.o.attiva()) return;
    if (items === null && this.s.problema === "rete") return this.imposta({ problemaChecklist: "rete", problemaAvvisi: "rete", problemaProfilo: "rete", ...(this.chatNegataAlle === null ? { problemaChat: "rete" as const } : {}), ...(this.annunciNegatiAlle === null ? { problemaAnnunci: "rete" as const } : {}) });
    await this.leggiChecklist();
    if (!this.o.attiva()) return;
    await this.leggiAvvisi();
    if (!this.o.attiva()) return;
    await this.aggiornaChat();
    if (!this.o.attiva()) return;
    await this.aggiornaAnnunci();
    if (!this.o.attiva()) return;
    await this.potaFile();
    void this.scaricaAnnunci();
    await this.aggiornaProfilo(false);
    if (items === null || !this.o.attiva()) return;
    await this.titoloPerSedi(items);
    for (const [id, revision] of this.s.aperte) await this.diciAperta(id, revision);
    await this.pota();
  }

  /** Agenda e visite cambiate. `null`: la lettura non è arrivata in fondo. */
  private async leggiGiorni(): Promise<readonly VoceAgenda[] | null> {
    const finestra = this.finestra();
    const prima = this.telefono();
    // con registrazioni ancora da mandare non si conferma: la sede le deve ricevere prima di far cominciare altri
    const vuota = this.s.inAttesa.length + this.s.daVerificare.length === 0;
    const e = await leggiAgenda(this.o.fetch, this.o.base, finestra.da, finestra.a, { noto: vuota ? this.noto : null });
    if (!this.o.attiva()) return null;
    if (e.tipo === "rete") {
      this.o.suReteAssente();
      this.imposta({ problema: "rete" });
      return null;
    }
    if (e.tipo === "errore") {
      if (e.stato === 403) await this.dimentica();
      else this.imposta({ problema: "errore" });
      return null;
    }
    this.letto();
    const alle = Math.min(prima, this.telefono());
    const salvata = await this.provaSalva("agenda", "corrente", { finestra, agenda: e.dati }, alle);
    let schede = true;
    this.imposta({ agenda: { dati: e.dati, alle, finestra }, problema: null });
    await this.togliVisite(finestra, new Set(e.dati.items.map((v) => v.id)), e.dati.truncated);
    const daLeggere = e.dati.items.filter((v) => this.nonSalvate.has(v.id) || this.cambiata(v, alle)).map((v) => v.id);
    for (let i = 0; i < daLeggere.length; i += LETTURE_INSIEME) {
      const esiti = await Promise.all(daLeggere.slice(i, i + LETTURE_INSIEME).map((id) => this.leggi(id)));
      if (!this.o.attiva()) return null;
      // l'agenda è nuova ma una scheda no: si dice, altrimenti quella vecchia sembrerebbe aggiornata
      if (esiti.includes("rete")) {
        this.o.suReteAssente();
        this.imposta({ problema: "rete" });
        return null;
      }
      if (esiti.includes("errore")) {
        this.errore("dettaglio", new Error("scheda non letta"));
        this.imposta({ problema: "errore" });
        schede = false;
      }
      if (esiti.includes("non_salvata")) schede = false;
    }
    if (salvata && schede && !e.dati.truncated) this.noto = e.dati.as_of;
    return e.dati.items;
  }

  /** Una sede arrivata dopo l'ultimo controllo (un trasferimento): serve un titolo anche per lei, finché c'è rete. Si chiede una volta. */
  private async titoloPerSedi(items: readonly VoceAgenda[]): Promise<void> {
    const titolo = this.o.vista().titolo;
    if (titolo === null) return;
    const nuove = [...new Set(items.map((v) => v.site_id))].filter((s) => !titolo.grants.some((g) => g.siteId === s)).sort().join();
    if (nuove === "" || nuove === this.sediChieste) return;
    await this.o.ricontrolla();
    if (this.o.handshakeRiuscito()) this.sediChieste = nuove;
  }

  /** Il permesso di vedere l'agenda non c'è più: i dati letti si tolgono, note comprese; la coda resta. */
  private async dimentica(): Promise<void> {
    const { visite: lette, inviate, respinte } = this.s;
    const visite = [...lette.keys()];
    this.lettaAlle = null;
    this.noto = null;
    this.imposta({ agenda: null, visite: new Map(), inviate: [], respinte: [], problema: "negato" });
    for (const i of inviate) await this.provaRimuovi("inviata", i.voce.id);
    for (const r of respinte) await this.provaRimuovi("respinta", r.voce.id);
    await this.provaRimuovi("agenda", "corrente");
    for (const id of visite) await this.provaRimuovi("visita", id);
  }

  private cambiata(v: VoceAgenda, alle: number): boolean {
    const d = this.s.visite.get(v.id);
    return (
      d === undefined || d.dati.revision !== v.revision || d.dati.version !== v.version || d.dati.execution_state !== v.execution_state ||
      d.dati.execution?.revision !== v.execution?.revision || d.dati.assignment_execution_state !== v.assignment_execution_state || d.dati.modified !== v.modified || altriOrari(v, d.dati) || alle - d.alle > RILETTURA_DETTAGLIO_MS
    );
  }

  /**
   * Una visita dei giorni letti che non è più nell'agenda non è più sua; quelle con registrazioni in attesa restano fino all'esito.
   * Quelle dei giorni passati escono solo dalla copia sul telefono: una può essere aperta sullo schermo.
   */
  private async togliVisite(f: Finestra, mie: ReadonlySet<string>, troncata: boolean): Promise<void> {
    const ferme = [...this.s.visite.values()].map((l) => l.dati).filter((v) => !mie.has(v.id) && !this.s.inAttesa.some((x) => bersaglio(x) === v.id));
    const via = ferme.filter((v) => v.service_date >= f.da && v.service_date <= f.a && !troncata);
    if (via.length > 0) {
      const visite = new Map(this.s.visite);
      for (const v of via) visite.delete(v.id);
      this.imposta({ visite });
    }
    for (const v of [...via, ...ferme.filter((x) => x.service_date < f.da)]) await this.provaRimuovi("visita", v.id);
  }

  /** Legge una visita. Fuori dai giorni della copia resta solo in memoria. `non_salvata`: letta, ma dopo un riavvio non c'è. */
  async leggi(id: string): Promise<"ok" | "rete" | "errore" | "tolta" | "non_salvata"> {
    await this.avvia();
    const prima = this.telefono();
    const e = await leggiVisita(this.o.fetch, this.o.base, id);
    if (!this.o.attiva()) return "errore";
    if (e.tipo === "rete") return "rete";
    const alle = Math.min(prima, this.telefono());
    const visite = new Map(this.s.visite);
    if (e.tipo === "errore") {
      if (e.stato !== 403 && e.stato !== 404) return "errore";
      visite.delete(id); // non è più sua: i dati del paziente si tolgono anche dal telefono
      this.imposta({ visite });
      await this.provaRimuovi("visita", id);
      return "tolta";
    }
    this.letto();
    if ((visite.get(id)?.alle ?? 0) > alle) return "ok"; // intanto è arrivata una lettura più nuova
    visite.set(id, { dati: e.dati, alle });
    this.imposta({ visite });
    const f = this.finestra();
    if (e.dati.service_date >= f.da && e.dati.service_date <= f.a && !(await this.provaSalva("visita", id, e.dati, alle))) {
      this.nonSalvate.add(id);
      return "non_salvata";
    }
    this.nonSalvate.delete(id);
    return "ok";
  }

  private async leggiChecklist(): Promise<void> {
    const prima = this.telefono();
    const e = await leggiChecklist(this.o.fetch, this.o.base);
    if (!this.o.attiva()) return;
    if (e.tipo === "ok") {
      this.letto();
      const alle = Math.min(prima, this.telefono());
      this.imposta({ checklist: { dati: e.dati, alle }, problemaChecklist: null });
      await this.provaSalva("checklist", "oggi", e.dati, alle);
    } else if (e.tipo === "rete") this.imposta({ problemaChecklist: "rete" });
    else if (e.stato !== 403) this.imposta({ problemaChecklist: "errore" });
    else {
      this.imposta({ checklist: null, problemaChecklist: "negato" });
      await this.provaRimuovi("checklist", "oggi");
    }
  }

  // --- Avvisi, profilo e turni -------------------------------------------------------------------------------------------

  /** Avvisi della sede (W-APP-008). Un permesso a sé: se non c'è più, la copia si toglie. */
  private async leggiAvvisi(): Promise<void> {
    const prima = this.telefono();
    const e = await leggiAvvisi(this.o.fetch, this.o.base);
    if (!this.o.attiva()) return;
    if (e.tipo !== "ok") {
      if (e.tipo === "rete" || e.stato !== 403) return this.imposta({ problemaAvvisi: e.tipo === "rete" ? "rete" : "errore" });
      this.imposta({ avvisi: null, problemaAvvisi: "negato" });
      return this.provaRimuovi("avvisi", "correnti");
    }
    const alle = Math.min(prima, this.telefono());
    this.imposta({ avvisi: { dati: e.dati, alle }, problemaAvvisi: null });
    await this.provaSalva("avvisi", "correnti", e.dati, alle);
    for (const [id, last_at] of [...this.s.letti]) {
      const a = e.dati.items.find((x) => x.id === id);
      if (a !== undefined && !a.read && a.last_at === last_at) await segnaLetto(this.o.fetch, this.o.base, id, last_at);
      else await this.togliLetto(id, last_at); // la sede lo sa, l'avviso non c'è più, oppure c'è una novità da leggere
    }
  }
  private async togliLetto(id: string, last_at: string): Promise<void> {
    if (this.s.letti.get(id) !== last_at) return; // intanto si è letta una novità
    const letti = new Map(this.s.letti);
    letti.delete(id);
    this.imposta({ letti });
    await this.provaRimuovi("letto", id);
  }

  /** Letto sul telefono subito, anche senza rete; la sede lo sa appena si può. */
  async avvisoLetto(a: Pick<Avviso, "id" | "last_at">): Promise<void> {
    if (this.s.letti.get(a.id) === a.last_at) return;
    this.imposta({ letti: new Map(this.s.letti).set(a.id, a.last_at) });
    await this.provaSalva("letto", a.id, a.last_at, this.telefono());
    if (this.o.attiva()) await segnaLetto(this.o.fetch, this.o.base, a.id, a.last_at);
  }
  /** La scheda appena riletta dalla sede contiene già le novità di quella visita: i suoi avvisi risultano letti. */
  async avvisiDellaVisita(id: string): Promise<void> {
    for (const a of avvisiVisti(this.s)) if (!a.read && a.visit_id === id) await this.avvisoLetto(a);
  }

  // --- Messaggi ----------------------------------------------------------------------------------------------------------

  /** Rilegge le conversazioni della sede di adesso. Una lettura alla volta: la chiede anche la schermata aperta. Senza
   * permesso si riprova di rado, o se lo chiede la persona (`subito`): ogni rifiuto è registrato e molti di fila fanno un avviso. */
  aggiornaChat(subito = false): Promise<void> {
    const dopo = this.chatNegataAlle === null ? Infinity : this.o.istanti().monotono - this.chatNegataAlle;
    if (!subito && dopo >= 0 && dopo < PAUSA_CHAT_NEGATA_MS) return Promise.resolve();
    this.letturaChat ??= this.eseguiChat()
      .catch((e: unknown) => {
        this.errore("chat", e);
        this.imposta({ problemaChat: "errore" });
      })
      .finally(() => {
        this.letturaChat = null;
      });
    return this.letturaChat;
  }
  private async eseguiChat(): Promise<void> {
    await this.avvia();
    const prima = this.telefono();
    const e = await leggiChat(this.o.fetch, this.o.base);
    if (!this.o.attiva()) return;
    if (e.tipo !== "ok") {
      this.chatNegataAlle = null;
      if (e.tipo === "rete" || e.stato !== 403) return this.imposta({ problemaChat: e.tipo === "rete" ? "rete" : "errore" });
      this.chatNegataAlle = this.o.istanti().monotono;
      this.imposta({ chat: null, problemaChat: "negato" });
      await this.provaRimuovi("chat", "elenco");
      return this.tieniConversazioni(new Set());
    }
    const alle = Math.min(prima, this.telefono());
    this.chatNegataAlle = null;
    this.imposta({ chat: { dati: e.dati, alle } });
    await this.provaSalva("chat", "elenco", e.dati, alle);
    await this.tieniConversazioni(new Set(e.dati.items.map((c) => c.id))); // con un trasferimento la sede di prima si toglie dal telefono
    const nuove = e.dati.items.filter((c) => ultimoNumero(this.s.messaggi.get(c.id)) < c.last_sequence);
    let problema: Problema = null;
    for (let i = 0; i < nuove.length; i += LETTURE_INSIEME) {
      const esiti = await Promise.all(nuove.slice(i, i + LETTURE_INSIEME).map((c) => this.leggiMessaggi(c.id)));
      if (!this.o.attiva()) return;
      problema = esiti.find((x) => x !== null) ?? problema;
      if (problema === "rete") break;
    }
    this.imposta({ problemaChat: problema }); // l'elenco è nuovo, ma se i messaggi non lo sono va detto
    for (const c of e.dati.items) {
      const letto = this.s.chatLette.get(c.id);
      if (letto === undefined) continue;
      if (letto > c.read_sequence) await segnaLetti(this.o.fetch, this.o.base, c.id, letto);
      else await this.togliLettura(c.id, letto);
    }
  }
  private async leggiMessaggi(id: string, prima?: number): Promise<"rete" | "errore" | null> {
    const e = await leggiPagina(this.o.fetch, this.o.base, id, prima);
    if (!this.o.attiva()) return null;
    if (e.tipo === "rete") return "rete";
    if (e.tipo === "errore") return "errore";
    if (this.s.chat?.dati.items.some((c) => c.id === id) !== true) return null; // tolta mentre si leggeva
    const tutti = unisci(this.s.messaggi.get(id), e.dati);
    this.imposta({ messaggi: new Map(this.s.messaggi).set(id, tutti) });
    if (prima === undefined) await this.provaSalva("chat_messaggi", id, daConservare(tutti), this.telefono());
    return null;
  }
  /** I messaggi prima di quelli che si vedono: solo con la rete, e non restano sul telefono. `false`: non riuscito. */
  async precedenti(d: Destinatario): Promise<boolean> {
    const c = this.s.chat === null ? undefined : conversazioneCon(this.s.chat.dati, d);
    const primo = c === undefined ? undefined : this.s.messaggi.get(c.id)?.items[0]?.sequence;
    return c === undefined || primo === undefined || (await this.leggiMessaggi(c.id, primo)) === null;
  }
  /** Solo con la rete; parole e risultati non restano sul telefono. */
  cercaMessaggi(parole: string, cursore?: string): Promise<Letto<Risultati>> {
    return cerca(this.o.fetch, this.o.base, parole, cursore);
  }
  private async tieniConversazioni(ids: ReadonlySet<string>): Promise<void> {
    const via = [...this.s.messaggi.keys()].filter((id) => !ids.has(id));
    const lette = [...this.s.chatLette.keys()].filter((id) => !ids.has(id));
    if (via.length + lette.length === 0) return;
    this.imposta({ messaggi: new Map([...this.s.messaggi].filter(([id]) => ids.has(id))), chatLette: new Map([...this.s.chatLette].filter(([id]) => ids.has(id))) });
    for (const id of via) await this.provaRimuovi("chat_messaggi", id);
    for (const id of lette) await this.provaRimuovi("chat_letto", id);
  }
  /** Sta guardando la conversazione: letta fin dove si vede, anche senza rete; la sede lo sa appena si può. */
  async chatLetta(d: Destinatario): Promise<void> {
    const c = this.s.chat === null ? undefined : conversazioneCon(this.s.chat.dati, d);
    if (c === undefined) return;
    const fino = ultimoNumero(this.s.messaggi.get(c.id));
    if (mancano(c, this.s.messaggi.get(c.id))) return; // i più vecchi non si sono ancora visti
    if (fino <= Math.max(c.read_sequence, this.s.chatLette.get(c.id) ?? 0) || daLeggere(c, this.s.chatLette.get(c.id), this.s.messaggi.get(c.id)) === 0) return;
    this.imposta({ chatLette: new Map(this.s.chatLette).set(c.id, fino) });
    await this.provaSalva("chat_letto", c.id, fino, this.telefono());
    if (this.o.attiva()) await segnaLetti(this.o.fetch, this.o.base, c.id, fino);
  }
  private async togliLettura(id: string, fino: number): Promise<void> {
    if (this.s.chatLette.get(id) !== fino) return; // intanto si è letto altro
    const chatLette = new Map(this.s.chatLette);
    chatLette.delete(id);
    this.imposta({ chatLette });
    await this.provaRimuovi("chat_letto", id);
  }

  // --- Annunci -----------------------------------------------------------------------------------------------------------

  /** Rilegge gli annunci attivi della sede di adesso, con i testi che mancano. Senza permesso si riprova di rado, come per i messaggi. */
  aggiornaAnnunci(subito = false): Promise<void> {
    const dopo = this.annunciNegatiAlle === null ? Infinity : this.o.istanti().monotono - this.annunciNegatiAlle;
    if (!subito && dopo >= 0 && dopo < PAUSA_CHAT_NEGATA_MS) return Promise.resolve();
    this.letturaAnnunci ??= this.eseguiAnnunci()
      .catch((e: unknown) => {
        this.errore("annunci", e);
        this.imposta({ problemaAnnunci: "errore" });
      })
      .finally(() => {
        this.letturaAnnunci = null;
      });
    return this.letturaAnnunci;
  }
  private async eseguiAnnunci(): Promise<void> {
    await this.avvia();
    const prima = this.telefono();
    const e = await leggiAnnunci(this.o.fetch, this.o.base);
    if (!this.o.attiva()) return;
    this.annunciNegatiAlle = null;
    if (e.tipo !== "ok") {
      if (e.tipo === "rete" || e.stato !== 403) return this.imposta({ problemaAnnunci: e.tipo === "rete" ? "rete" : "errore" });
      this.annunciNegatiAlle = this.o.istanti().monotono;
      this.imposta({ annunci: null, problemaAnnunci: "negato" });
      await this.provaRimuovi("annunci", "attivi");
      return this.tieniTesti(new Set()); // le aperture da dire restano: si diranno se il permesso torna
    }
    const alle = Math.min(prima, this.telefono());
    this.imposta({ annunci: { dati: e.dati, alle } });
    await this.provaSalva("annunci", "attivi", e.dati, alle);
    await this.tieniTesti(new Set(e.dati.items.map((a) => a.id))); // archiviati, o della sede di prima
    const mancano = e.dati.items.filter((a) => !this.s.testiAnnunci.has(a.id));
    let problema: Problema = null;
    for (let i = 0; i < mancano.length && problema !== "rete"; i += LETTURE_INSIEME) {
      const esiti = await Promise.all(mancano.slice(i, i + LETTURE_INSIEME).map((a) => this.leggiTesto(a.id)));
      if (!this.o.attiva()) return;
      problema = esiti.find((x) => x !== null) ?? problema;
    }
    this.imposta({ problemaAnnunci: problema }); // un annuncio nell'elenco senza il testo va detto
    if (problema === "rete") return;
    for (const [id, quando] of [...this.s.annunciAperti]) {
      const a = e.dati.items.find((x) => x.id === id);
      if (a?.opened_at != null && Date.parse(a.opened_at) <= Date.parse(quando)) await this.togliAperto(id, quando);
      else if (!(await this.diAperto(id, quando, a !== undefined && a.opened_at === null))) return; // senza rete non si aspetta per ognuna
    }
  }
  private async leggiTesto(id: string): Promise<"rete" | "errore" | null> {
    const e = await leggiAnnuncio(this.o.fetch, this.o.base, id);
    if (!this.o.attiva()) return null;
    if (e.tipo === "rete") return "rete";
    if (e.tipo === "errore") return e.stato === 404 ? null : "errore"; // archiviato o cambio di sede proprio adesso: lo dirà l'elenco
    if (this.s.annunci?.dati.items.some((a) => a.id === id) !== true) return null;
    this.imposta({ testiAnnunci: new Map(this.s.testiAnnunci).set(id, e.dati.body) });
    await this.provaSalva("annuncio_testo", id, e.dati.body, this.telefono());
    return null;
  }
  private async tieniTesti(ids: ReadonlySet<string>): Promise<void> {
    const via = [...this.s.testiAnnunci.keys()].filter((id) => !ids.has(id));
    if (via.length === 0) return;
    this.imposta({ testiAnnunci: new Map([...this.s.testiAnnunci].filter(([id]) => ids.has(id))) });
    for (const id of via) await this.provaRimuovi("annuncio_testo", id);
  }
  private async togliAperto(id: string, quando: string): Promise<void> {
    if (this.s.annunciAperti.get(id) !== quando) return;
    const annunciAperti = new Map(this.s.annunciAperti);
    annunciAperti.delete(id);
    this.imposta({ annunciAperti });
    await this.provaRimuovi("annuncio_aperto", id);
  }

  /**
   * L'operatore ha il testo davanti. Si segna la prima volta soltanto, subito sul telefono; la sede lo sa appena si può, anche se
   * intanto l'annuncio è finito in archivio o l'operatore ha cambiato sede.
   */
  async annuncioAperto(a: Pick<Annuncio, "id" | "published_at" | "opened_at">): Promise<void> {
    if (a.opened_at !== null || this.s.annunciAperti.has(a.id)) return;
    const quando = new Date(Math.max(this.adesso(), Date.parse(a.published_at))).toISOString();
    this.imposta({ annunciAperti: new Map(this.s.annunciAperti).set(a.id, quando) });
    await this.provaSalva("annuncio_aperto", a.id, quando, this.telefono());
    if (this.o.attiva()) await this.diAperto(a.id, quando, this.s.annunci?.dati.items.some((x) => x.id === a.id) === true);
  }
  /** `false`: la rete non c'è. `nuovo`: l'elenco sul telefono lo dà ancora mai aperto; il segno resta finché una lettura non lo conferma. Un rifiuto lo toglie: riaprirlo conta. */
  private async diAperto(id: string, quando: string, nuovo: boolean): Promise<boolean> {
    const e = await segnaAperto(this.o.fetch, this.o.base, id, quando);
    if (this.o.attiva() && (e === "rifiutato" || (e === "si" && !nuovo))) await this.togliAperto(id, quando);
    return e !== "rete" && this.o.attiva();
  }
  /** L'archivio, a pagine: solo con la rete, e non resta sul telefono. */
  archivioAnnunci(prima?: string) {
    return leggiArchivio(this.o.fetch, this.o.base, prima);
  }
  /** Un annuncio che non è fra quelli sul telefono: solo con la rete. */
  annuncioIntero(id: string): Promise<Letto<AnnuncioIntero>> {
    return leggiAnnuncio(this.o.fetch, this.o.base, id);
  }

  // --- Foto e file -------------------------------------------------------------------------------------------------------

  private async leggiFile(): Promise<boolean> {
    try {
      await this.o.file.tieniSolo(this.o.ambito);
      const [uscita, ricevuti] = await Promise.all([this.o.file.inUscita(this.o.ambito), this.o.file.ricevuti(this.o.ambito)]);
      if (this.o.attiva()) this.imposta({ inUscita: new Map(uscita.map((f) => [f.id, f])), ricevuti: new Map(ricevuti.map((f) => [f.id, f])) });
      return true;
    } catch (e) {
      this.errore("file_lettura", e); // i messaggi con file aspettano; si riprova al prossimo giro
      return false;
    }
  }
  private async segnaFile(id: string, stato: StatoFile, codice: string | null = null): Promise<void> {
    const f = this.s.inUscita?.get(id);
    if (f === undefined || (f.stato === stato && f.codice === codice)) return;
    await this.o.file.segna(this.o.ambito, id, stato, codice);
    this.imposta({ inUscita: new Map(this.s.inUscita).set(id, { ...f, stato, codice }) });
  }
  private async togliInUscita(id: string): Promise<void> {
    try {
      await this.o.file.togliInUscita(this.o.ambito, id);
      const inUscita = new Map(this.s.inUscita);
      if (inUscita.delete(id)) this.imposta({ inUscita });
    } catch (e) {
      this.errore("file_scrittura", e); // ci riprova `potaFile`
    }
  }

  /** Manda i file dei messaggi in attesa, uno alla volta e a parte: un file lento non deve fermare le altre registrazioni. */
  mandaFile(): Promise<void> {
    this.altriFile = true;
    this.partenza ??= this.eseguiPartenza()
      .catch((e: unknown) => this.errore("file_invio", e))
      .finally(() => {
        this.partenza = null;
      });
    return this.partenza;
  }
  private async eseguiPartenza(): Promise<void> {
    while (this.altriFile && this.o.attiva()) {
      this.altriFile = false;
      if (this.s.inUscita === null && !(await this.leggiFile())) return this.segnalaFile("telefono");
      let problema: ProblemaFile | null = null;
      for (const v of this.s.inAttesa.filter((x) => !conFilePronti(this.s, x))) {
        if (!puoInviare(this.o.handshakeRiuscito(), this.o.vista())) await this.o.ricontrolla(); // V4, come per le registrazioni
        if (!puoInviare(this.o.handshakeRiuscito(), this.o.vista()) || !this.o.attiva()) return;
        const e = await this.mandaFileDi(v);
        if (!this.o.attiva()) return;
        if (e === "rete") return this.segnalaFile(problema); // si riprova al prossimo giro
        if (typeof e === "object" && "problema" in e) problema ??= e.problema; // questo aspetta, gli altri partono
        else if (typeof e === "object") {
          await this.o.coda.respingi(v.id, e.rifiutato);
          await this.rileggiCoda();
        } else if (e === "pronti") void this.invia();
      }
      this.segnalaFile(problema);
    }
  }
  private segnalaFile(problemaFile: ProblemaFile | null): void {
    if (this.o.attiva() && this.s.problemaFile !== problemaFile) this.imposta({ problemaFile });
  }
  /** `controllo`: la sede li ha, ma non ha finito di controllarli. */
  private async mandaFileDi(v: Voce): Promise<"pronti" | "controllo" | "rete" | { readonly rifiutato: string } | { readonly problema: ProblemaFile }> {
    let pronti = true;
    for (const id of fileDi(comando(v)?.payload)) {
      const f = this.s.inUscita?.get(id);
      if (f === undefined) return { rifiutato: "file_mancante" };
      if (f.stato === "pronto") continue;
      let e: EsitoFile = f.stato === "nuovo" ? { tipo: "assente" } : f.stato === "rifiutato" ? { tipo: "rifiutato", codice: f.codice ?? "file_non_valido" } : await chiediFile(this.o.fetch, this.o.base, id);
      let durata = 0;
      if (e.tipo === "assente" && this.o.attiva()) {
        const pausa = this.filePausa.get(id);
        if (pausa !== undefined && this.telefono() < pausa.fino) return { problema: pausa.perche };
        let dati: Uint8Array | null;
        try {
          dati = await this.o.file.contenutoInUscita(this.o.ambito, id);
        } catch (x) {
          this.errore("file_lettura", x);
          return { problema: "telefono" };
        }
        if (dati === null) return { rifiutato: "file_mancante" };
        await this.segnaFile(id, "mandato"); // prima di mandarlo: se la risposta si perde si chiede, non si rimanda tutto
        this.imposta({ inInvio: id });
        const da = this.telefono();
        try {
          e = await mandaFile(this.o.fetch, this.o.base, f, dati);
        } finally {
          durata = this.telefono() - da;
          this.imposta({ inInvio: null });
        }
      }
      if (!this.o.attiva()) return "rete";
      if (e.tipo === "rete") {
        if (durata >= ATTESA_FILE_MS - 1000) return this.sospendi(id, "lento"); // tempo scaduto: la rete c'è
        this.o.suReteAssente();
        return "rete";
      }
      if (e.tipo === "assente" || e.tipo === "attesa") {
        const troppi = e.tipo === "attesa" && e.codice === "troppi_file_in_attesa";
        if (!troppi && this.s.problemaFile === null) this.errore("file_invio", new Error(`file non ricevuto: ${e.tipo === "attesa" ? e.http : 404}`));
        return this.sospendi(id, troppi ? "troppi" : "sede");
      }
      this.filePausa.delete(id);
      if (e.tipo === "rifiutato") {
        await this.segnaFile(id, "rifiutato", e.codice);
        return { rifiutato: e.codice };
      }
      await this.segnaFile(id, e.stato);
      pronti &&= e.stato === "pronto";
    }
    return pronti ? "pronti" : "controllo";
  }

  private sospendi(id: string, perche: ProblemaFile): { readonly problema: ProblemaFile } {
    this.filePausa.set(id, { fino: this.telefono() + PAUSA_FILE_MS, perche });
    return { problema: perche };
  }

  private fileDegliAnnunci(): Allegato[] {
    return (this.s.annunci?.dati.items ?? []).flatMap((a) => a.attachments ?? []);
  }
  /** I file degli annunci che valgono si leggono anche senza rete: arrivano da soli, dal più nuovo, finché c'è spazio. */
  scaricaAnnunci(): Promise<void> {
    this.arrivo ??= this.eseguiArrivo()
      .catch((e: unknown) => this.errore("file_arrivo", e))
      .finally(() => {
        this.arrivo = null;
      });
    return this.arrivo;
  }
  private async eseguiArrivo(): Promise<void> {
    await this.partenza; // prima ciò che la sede aspetta
    if (fileVietati(this.s)) return this.fileNegati.clear(); // se il permesso torna, si richiedono
    for (const f of this.annunciTenuti()) {
      if (this.s.ricevuti.has(f.id) || this.fileNegati.has(f.id)) continue;
      const e = await this.apriFile(f);
      if (e.tipo === "rete" || !this.o.attiva()) return;
      if (e.tipo === "tolto" || (e.tipo === "ok" && !this.s.ricevuti.has(f.id))) this.fileNegati.add(f.id);
    }
  }
  /** I file degli annunci che hanno il posto assicurato: dal più nuovo, finché ci stanno. */
  private annunciTenuti(): Allegato[] {
    let byte = 0;
    return this.fileDegliAnnunci().filter((f) => {
      if (byte + f.size_bytes > SPAZIO_RICEVUTI) return false;
      byte += f.size_bytes;
      return true;
    });
  }

  /** Il contenuto di un file ricevuto: dal telefono se c'è già, altrimenti dalla sede. */
  async apriFile(f: Allegato): Promise<FileLetto> {
    if (fileVietati(this.s)) return { tipo: "tolto" };
    if (this.s.ricevuti.has(f.id)) {
      try {
        const dati = await this.o.file.contenutoRicevuto(this.o.ambito, f.id);
        if (dati !== null) return { tipo: "ok", dati };
      } catch (e) {
        this.errore("file_lettura", e);
      }
    }
    const e = await scaricaFile(this.o.fetch, this.o.base, f);
    if (!this.o.attiva()) return { tipo: "errore" };
    if (e.tipo === "ok") await this.conserva(f, e.dati);
    return e;
  }
  /** Un file scelto qui e non ancora ricevuto dalla sede. */
  async apriInUscita(id: string): Promise<FileLetto> {
    try {
      const dati = await this.o.file.contenutoInUscita(this.o.ambito, id);
      return dati === null ? { tipo: "tolto" } : { tipo: "ok", dati };
    } catch (e) {
      this.errore("file_lettura", e);
      return { tipo: "errore" };
    }
  }
  private fileCitati(): Set<string> {
    if (fileVietati(this.s)) return new Set();
    return new Set([...this.fileDegliAnnunci(), ...[...this.s.messaggi.values()].flatMap((p) => p.items.flatMap((m) => m.attachments ?? []))].map((f) => f.id));
  }
  /** Se non c'è posto si toglie il più vecchio arrivato; gli annunci più nuovi restano. */
  private async conserva(f: Allegato, dati: Uint8Array): Promise<void> {
    if (!this.fileCitati().has(f.id)) return; // dall'archivio: si guarda e basta
    try {
      const tenuti = new Set(this.annunciTenuti().map((x) => x.id));
      const altri = [...this.s.ricevuti.values()].filter((x) => x.id !== f.id);
      let occupati = altri.reduce((n, x) => n + x.byte, 0);
      const via = altri.filter((x) => !tenuti.has(x.id));
      if (occupati - via.reduce((n, x) => n + x.byte, 0) + dati.length > SPAZIO_RICEVUTI) return; // non ci starebbe comunque: non si toglie niente
      for (const x of via.sort((a, b) => a.arrivato - b.arrivato)) {
        if (occupati + dati.length <= SPAZIO_RICEVUTI) break;
        await this.togliRicevuto(x.id);
        occupati -= x.byte;
      }
      if (!this.o.attiva()) return;
      const nuovo: FileRicevuto = { id: f.id, byte: dati.length, arrivato: this.telefono() };
      await this.o.file.ricevi(this.o.ambito, nuovo, dati);
      if (!this.o.attiva()) return await this.o.file.togliRicevuto(this.o.ambito, f.id);
      this.imposta({ ricevuti: new Map(this.s.ricevuti).set(f.id, nuovo) });
    } catch (e) {
      this.errore("file_scrittura", e); // si è visto lo stesso: la prossima volta serve la rete
    }
  }
  private async togliRicevuto(id: string): Promise<void> {
    await this.o.file.togliRicevuto(this.o.ambito, id);
    const ricevuti = new Map(this.s.ricevuti);
    ricevuti.delete(id);
    this.imposta({ ricevuti });
  }

  /** Toglie i file di messaggi e annunci che sul telefono non ci sono più. In fila con `scrivi`: lì il file viene prima del messaggio. */
  private potaFile(): Promise<void> {
    return this.inFila(async () => {
      if (this.s.inUscita === null) return;
      await this.rileggiCoda();
      const { inAttesa, daControllare, daVerificare, inviate, respinte } = this.s;
      const miei = new Set([...inAttesa, ...daControllare, ...daVerificare, ...[...inviate, ...respinte].map((i) => i.voce)].flatMap((v) => fileDi(comando(v)?.payload)));
      for (const id of [...this.s.inUscita.keys()]) if (!miei.has(id)) await this.togliInUscita(id);
      const citati = this.fileCitati();
      for (const id of [...this.s.ricevuti.keys()]) if (!citati.has(id)) await this.togliRicevuto(id);
    }).catch((e: unknown) => this.errore("file_scrittura", e));
  }

  /** Profilo e turni del mese (W-APP-006). `subito`: li sta guardando. */
  async aggiornaProfilo(subito = true): Promise<void> {
    await this.avvia();
    const prima = this.telefono();
    const finestra = finestraTurni(oggiIn(this.fuso(), this.adesso()));
    const { profilo, turni } = this.s;
    if (!subito && profilo !== null && turni?.finestra.da === finestra.da && prima - Math.min(profilo.alle, turni.alle) < RILETTURA_PROFILO_MS) return;
    const [p, t] = await Promise.all([leggiProfilo(this.o.fetch, this.o.base), leggiTurni(this.o.fetch, this.o.base, finestra.da, finestra.a)]);
    if (!this.o.attiva()) return;
    const alle = Math.min(prima, this.telefono());
    if (p.tipo === "ok") {
      this.imposta({ profilo: { dati: p.dati, alle } });
      await this.provaSalva("profilo", "mio", p.dati, alle);
    }
    if (t.tipo === "ok") {
      this.imposta({ turni: { dati: t.dati, alle, finestra } });
      await this.provaSalva("turni", "miei", { finestra, turni: t.dati }, alle);
    }
    const peggio = [p, t].find((e) => e.tipo === "errore") ?? [p, t].find((e) => e.tipo === "rete");
    if (peggio?.tipo === "errore" && peggio.stato === 403) {
      this.imposta({ profilo: null, turni: null, problemaProfilo: "negato" });
      await this.provaRimuovi("profilo", "mio");
      await this.provaRimuovi("turni", "miei");
    } else this.imposta({ problemaProfilo: peggio === undefined ? null : peggio.tipo === "rete" ? "rete" : "errore" });
  }

  /** L'operatore sta guardando la visita modificata: il segno sparisce subito e la sede lo sa appena c'è rete (W-APP-009). */
  async vista(id: string, revision: string): Promise<void> {
    if (this.s.aperte.get(id) === revision) return;
    this.imposta({ aperte: new Map(this.s.aperte).set(id, revision) });
    await this.provaSalva("aperta", id, revision, this.telefono());
    await this.diciAperta(id, revision);
  }
  private async diciAperta(id: string, revision: string): Promise<void> {
    const v = this.s.visite.get(id)?.dati ?? this.s.agenda?.dati.items.find((x) => x.id === id);
    if (v?.modified === true && v.revision === revision) {
      // il segno locale resta finché una rilettura non dice che la sede lo sa
      await segnaAperta(this.o.fetch, this.o.base, id, revision);
      return;
    }
    const aperte = new Map(this.s.aperte);
    if (aperte.get(id) !== revision) return;
    aperte.delete(id);
    this.imposta({ aperte });
    await this.provaRimuovi("aperta", id);
  }

  /** Toglie le registrazioni confermate ormai comprese in ciò che è stato letto, e quelle troppo vecchie. */
  private async pota(): Promise<void> {
    const adesso = this.telefono();
    const sede = this.s.chat?.dati.site?.site_id;
    const messaggi = new Set([...this.s.messaggi.values()].flatMap((p) => p.items.map((m) => m.client_message_id)));
    const compresa = (i: Inviata) => {
      if (i.voce.tipo === TIPO_MESSAGGIO && (this.s.problemaChat === "negato" || (sede !== undefined && comando(i.voce)?.payload["site_id"] !== sede))) return true; // di un'altra sede, o senza più il permesso
      if (i.voce.tipo === TIPO_MESSAGGIO) return messaggi.has(i.voce.id) || adesso - i.quando > INVIATE_MS;
      if (eSegnalazione(i.voce.tipo)) return adesso - i.quando > INVIATE_MS; // non sta in nessun dato letto
      const id = bersaglio(i.voce) ?? "";
      const letture = i.voce.tipo === TIPO_SPUNTA ? [this.s.checklist?.alle ?? 0] : i.voce.tipo === TIPO_CORREZIONE ? [this.s.agenda?.alle ?? 0] : [this.s.agenda?.alle ?? 0, this.s.visite.get(id)?.alle ?? Infinity];
      return Math.min(...letture) > i.quando || adesso - i.quando > INVIATE_MS;
    };
    const via = this.s.inviate.filter(compresa);
    const vecchie = this.s.respinte.filter((r) => adesso - r.quando > RESPINTE_MS);
    if (via.length + vecchie.length === 0) return;
    this.imposta({ inviate: this.s.inviate.filter((i) => !via.includes(i)), respinte: this.s.respinte.filter((r) => !vecchie.includes(r)) });
    for (const i of via) await this.provaRimuovi("inviata", i.voce.id);
    for (const r of vecchie) await this.provaRimuovi("respinta", r.voce.id);
  }
}
