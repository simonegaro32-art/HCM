// Campi del domicilio (UI-REQ-01), usati alla creazione e nel dettaglio. Il domicilio diverso dal corrente crea una
// versione nuova: la vecchia resta nello storico (sola lettura). Coordinate a mano (qualita «manuale») oppure da un
// candidato della geocodifica FINTA (DEC-88), che e una stima di prova e va dichiarata come tale.
import { useId, useState } from "react";
import { Messaggio } from "../componenti/moduli";
import { geocodifica, type Candidato, type Domicilio, type Indirizzo, type Qualita } from "./api";
import type { ContestoPazienti } from "./contesto";
import { AVVISO_NOTE, AVVISO_PROVA, campoDi, QUALITA, TESTO_RETE } from "./testi";

export interface BozzaDomicilio {
  street: string; civic: string; city: string; postal_code: string;
  east: string; north: string; quality: Qualita;
  contact_name: string; contact_phone: string; floor: string; lift: "" | "si" | "no"; parking: string; intercom: string; access_notes: string;
}

export const bozzaVuota = (): BozzaDomicilio => ({
  street: "", civic: "", city: "", postal_code: "", east: "", north: "", quality: "manuale",
  contact_name: "", contact_phone: "", floor: "", lift: "", parking: "", intercom: "", access_notes: "",
});

export const daIndirizzo = (i: Indirizzo | null): BozzaDomicilio =>
  i === null ? bozzaVuota() : {
    street: i.street, civic: i.civic, city: i.city, postal_code: i.postal_code ?? "",
    east: i.coordinates ? String(i.coordinates.east) : "", north: i.coordinates ? String(i.coordinates.north) : "", quality: i.geocode_quality ?? "manuale",
    contact_name: i.contact_name ?? "", contact_phone: i.contact_phone ?? "", floor: i.floor ?? "", lift: i.lift === null ? "" : i.lift ? "si" : "no",
    parking: i.parking ?? "", intercom: i.intercom ?? "", access_notes: i.access_notes ?? "",
  };

const num = (t: string) => (/^-?\d+([.,]\d+)?$/.test(t.trim()) ? Number(t.trim().replace(",", ".")) : Number.NaN);
const opz = (t: string) => t.trim() || null;

/** Corpo per il server oppure gli errori per campo (chiavi = nome del campo del contratto). */
export function aCorpo(b: BozzaDomicilio): { ok: true; corpo: Domicilio } | { ok: false; errori: Record<string, string> } {
  const errori: Record<string, string> = {};
  if (!b.street.trim()) errori["street"] = "Scrivi la via.";
  if (!b.civic.trim()) errori["civic"] = "Scrivi il civico.";
  if (!b.city.trim()) errori["city"] = "Scrivi la città.";
  if (b.contact_phone.trim() && b.contact_phone.trim().length < 3) errori["contact_phone"] = "Il telefono del referente è troppo corto.";
  const haE = b.east.trim() !== "";
  const haN = b.north.trim() !== "";
  let coordinates: Domicilio["coordinates"] = null;
  if (haE !== haN) errori[haE ? "north" : "east"] = "Servono entrambe le coordinate, est e nord, oppure nessuna.";
  else if (haE) {
    const est = num(b.east);
    const nord = num(b.north);
    if (!(est >= -180 && est <= 180)) errori["east"] = "La coordinata est va da -180 a 180.";
    if (!(nord >= -90 && nord <= 90)) errori["north"] = "La coordinata nord va da -90 a 90.";
    coordinates = { east: est, north: nord };
  }
  if (Object.keys(errori).length) return { ok: false, errori };
  return {
    ok: true,
    corpo: {
      street: b.street.trim(), civic: b.civic.trim(), city: b.city.trim(),
      postal_code: opz(b.postal_code), coordinates, geocode_quality: coordinates ? b.quality : null,
      contact_name: opz(b.contact_name), contact_phone: opz(b.contact_phone), floor: opz(b.floor),
      lift: b.lift === "" ? null : b.lift === "si", parking: opz(b.parking), intercom: opz(b.intercom), access_notes: opz(b.access_notes),
    },
  };
}

export function CampoP(props: { id: string; etichetta: string; valore: string; suCambio(v: string): void; errore?: string | undefined; aiuto?: string; obbligatorio?: boolean; max?: number; tipo?: "tel" | "text"; numerico?: boolean }) {
  const aiutoId = props.aiuto ? `${props.id}-aiuto` : undefined;
  const erroreId = props.errore ? `${props.id}-errore` : undefined;
  const descr = [aiutoId, erroreId].filter(Boolean).join(" ");
  return (
    <div className="campo">
      <label htmlFor={props.id}>{props.etichetta}{props.obbligatorio ? "" : " (facoltativo)"}</label>
      <input
        id={props.id} type={props.tipo ?? "text"} autoComplete="off" value={props.valore} maxLength={props.max}
        {...(props.numerico ? { inputMode: "decimal" as const } : {})}
        {...(props.obbligatorio ? { required: true } : {})}
        {...(descr ? { "aria-describedby": descr } : {})}
        {...(props.errore ? { "aria-invalid": true } : {})}
        onChange={(e) => props.suCambio(e.target.value)}
      />
      {props.aiuto && <p id={aiutoId} className="aiuto">{props.aiuto}</p>}
      {props.errore && <p id={erroreId} className="messaggio errore">Errore: {props.errore}</p>}
    </div>
  );
}

export const erroriDaCampi = (campi: { campo: string; codice: string }[], testo: (c: string) => string | undefined): Record<string, string> => {
  const r: Record<string, string> = {};
  for (const c of campi) { const k = campoDi(c.campo); const t = testo(k); if (k && t) r[k] = t.replace(/^Errore: /, ""); }
  return r;
};

export default function CampiDomicilio({ ctx, valore, suCambio, errori, disabilitato }: { ctx: ContestoPazienti; valore: BozzaDomicilio; suCambio(b: BozzaDomicilio): void; errori: Record<string, string>; disabilitato?: boolean }) {
  const uid = useId();
  const [candidati, setCandidati] = useState<Candidato[] | null>(null);
  const [cerco, setCerco] = useState(false);
  const [msg, setMsg] = useState<string | undefined>();
  const imposta = (k: keyof BozzaDomicilio) => (v: string) => suCambio({ ...valore, [k]: v } as BozzaDomicilio);
  // Coordinate scritte a mano: la qualita torna «manuale» (una stima di prova non e piu quella che si legge).
  const coord = (k: "east" | "north") => (v: string) => suCambio({ ...valore, [k]: v, quality: "manuale" });

  async function cerca() {
    if (cerco) return;
    if (!valore.street.trim() || !valore.civic.trim() || !valore.city.trim()) return setMsg("Errore: per cercare le coordinate scrivi prima via, civico e città.");
    setCerco(true);
    setMsg(undefined);
    setCandidati(null);
    const e = await geocodifica(ctx.client, ctx.tenantId, ctx.siteId, { street: valore.street.trim(), civic: valore.civic.trim(), city: valore.city.trim(), ...(valore.postal_code.trim() ? { postal_code: valore.postal_code.trim() } : {}) });
    setCerco(false);
    if (e.tipo !== "ok") return setMsg(e.tipo === "rete" ? TESTO_RETE("La ricerca delle coordinate") : ctx.fallimento(e, "La ricerca delle coordinate"));
    setCandidati(e.dati.candidates);
    if (e.dati.candidates.length === 0) setMsg("Attenzione: nessun candidato trovato. Scrivi le coordinate a mano o lasciale vuote.");
  }
  function scegli(c: Candidato) {
    suCambio({ ...valore, street: c.street, civic: c.civic, city: c.city, postal_code: c.postal_code ?? "", east: String(c.coordinates.east), north: String(c.coordinates.north), quality: c.geocode_quality });
    setCandidati(null);
    setMsg(`Fatto: coordinate di prova scelte (${QUALITA.find((q) => q.valore === c.geocode_quality)?.testo ?? c.geocode_quality}). Ricorda: è una stima di prova.`);
  }

  return (
    <fieldset className="sezione" disabled={disabilitato}>
      <legend>Domicilio</legend>
      <CampoP id={`${uid}-via`} etichetta="Via" obbligatorio valore={valore.street} suCambio={imposta("street")} errore={errori["street"]} max={120} />
      <CampoP id={`${uid}-civico`} etichetta="Civico" obbligatorio valore={valore.civic} suCambio={imposta("civic")} errore={errori["civic"]} max={20} />
      <CampoP id={`${uid}-citta`} etichetta="Città" obbligatorio valore={valore.city} suCambio={imposta("city")} errore={errori["city"]} max={80} />
      <CampoP id={`${uid}-cap`} etichetta="CAP" valore={valore.postal_code} suCambio={imposta("postal_code")} errore={errori["postal_code"]} max={10} />
      <div className="sezione">
        <h4>Coordinate</h4>
        <p className="aiuto">Gradi decimali. Le coordinate scritte a mano hanno qualità «Inserita a mano».</p>
        <CampoP id={`${uid}-est`} etichetta="Coordinata est" numerico valore={valore.east} suCambio={coord("east")} errore={errori["east"]} />
        <CampoP id={`${uid}-nord`} etichetta="Coordinata nord" numerico valore={valore.north} suCambio={coord("north")} errore={errori["north"]} />
        <div className="campo">
          <label htmlFor={`${uid}-qualita`}>Qualità delle coordinate</label>
          <select id={`${uid}-qualita`} value={valore.quality} {...(errori["geocode_quality"] ? { "aria-invalid": true, "aria-describedby": `${uid}-qualita-errore` } : {})} onChange={(e) => suCambio({ ...valore, quality: e.target.value as Qualita })} disabled={!valore.east.trim() && !valore.north.trim()}>
            {QUALITA.map((q) => <option key={q.valore} value={q.valore}>{q.testo}</option>)}
          </select>
          {errori["geocode_quality"] && <p id={`${uid}-qualita-errore`} className="messaggio errore">Errore: {errori["geocode_quality"]}</p>}
        </div>
        <div className="azioni">
          <button type="button" disabled={cerco} onClick={() => void cerca()}>{cerco ? "Ricerca in corso…" : "Cerca le coordinate (prova)"}</button>
        </div>
        <Messaggio testo={msg} {...(msg?.startsWith("Fatto") ? { tipo: "ok" as const } : {})} />
        {candidati && candidati.length > 0 && (
          <div role="group" aria-label="Candidati della geocodifica di prova">
            <p><strong>Attenzione:</strong> {AVVISO_PROVA}</p>
            <ul>
              {candidati.map((c, i) => (
                <li key={`${c.street}-${c.civic}-${i}`}>
                  {c.street} {c.civic}, {c.city}{c.postal_code ? ` ${c.postal_code}` : ""}: est {c.coordinates.east}, nord {c.coordinates.north}, {QUALITA.find((q) => q.valore === c.geocode_quality)?.testo ?? c.geocode_quality} (stima di prova){" "}
                  <button type="button" onClick={() => scegli(c)}>Usa il candidato {i + 1}</button>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
      <CampoP id={`${uid}-ref`} etichetta="Referente" valore={valore.contact_name} suCambio={imposta("contact_name")} errore={errori["contact_name"]} max={100} />
      <CampoP id={`${uid}-reftel`} etichetta="Telefono del referente" tipo="tel" valore={valore.contact_phone} suCambio={imposta("contact_phone")} errore={errori["contact_phone"]} max={30} />
      <CampoP id={`${uid}-piano`} etichetta="Piano" valore={valore.floor} suCambio={imposta("floor")} errore={errori["floor"]} max={20} />
      <div className="campo">
        <label htmlFor={`${uid}-ascensore`}>Ascensore</label>
        <select id={`${uid}-ascensore`} value={valore.lift} onChange={(e) => suCambio({ ...valore, lift: e.target.value as BozzaDomicilio["lift"] })}>
          <option value="">Non indicato</option>
          <option value="si">Sì</option>
          <option value="no">No</option>
        </select>
      </div>
      <CampoP id={`${uid}-parcheggio`} etichetta="Parcheggio" valore={valore.parking} suCambio={imposta("parking")} errore={errori["parking"]} max={100} />
      <CampoP id={`${uid}-citofono`} etichetta="Citofono" valore={valore.intercom} suCambio={imposta("intercom")} errore={errori["intercom"]} max={50} />
      <div className="campo">
        <label htmlFor={`${uid}-note`}>Note d'accesso (facoltative)</label>
        <textarea id={`${uid}-note`} rows={3} maxLength={500} value={valore.access_notes} aria-describedby={errori["access_notes"] ? `${uid}-note-aiuto ${uid}-note-errore` : `${uid}-note-aiuto`} {...(errori["access_notes"] ? { "aria-invalid": true } : {})} onChange={(e) => imposta("access_notes")(e.target.value)} />
        <p id={`${uid}-note-aiuto`} className="aiuto"><strong>Attenzione:</strong> {AVVISO_NOTE} ({valore.access_notes.length}/500)</p>
        {errori["access_notes"] && <p id={`${uid}-note-errore`} className="messaggio errore">Errore: {errori["access_notes"]}</p>}
      </div>
    </fieldset>
  );
}
