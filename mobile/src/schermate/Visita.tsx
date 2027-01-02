import type { NativeStackScreenProps } from "@react-navigation/native-stack";
import { useIsFocused } from "@react-navigation/native";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Linking, Pressable, ScrollView, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { Text, TextInput } from "../componenti/Testo";
import {
  aperta, azioniAmmesse, cambiataDopo, chiusa, dividiAzioni, ferma, linkNavigazione, linkTelefono, mancanza, MOTIVI, NOTA_MASSIMA, orario, previsto, rientroPossibile, testoEvento, testoFatto, testoMotivo, testoRespinta,
  testoStato, TITOLO_AZIONE, type Azione, type Motivo,
} from "../agenda/agenda-pura";
import { giornoLungo, ora } from "../agenda/date-pura";
import { useAdesso, useRilettura } from "../agenda/usoAgenda";
import { testoNegato } from "../auth/porta-offline-pura";
import { testoCorrezione } from "../domicilio/domicilio-pura";
import { altraAperta, esitoVoce, schedaVecchia, NonPossibile, proietta, testoNonPossibile } from "../lavoro/lavoro-pura";
import { useLavoro } from "../lavoro/uso";
import { vicina } from "../mappa/mappa-pura";
import { usePosizione } from "../mappa/posizione";
import type { Rotte } from "../rotte";
import { AzioneNegata } from "../sync/coda";
import { bersaglioMinimo, colori, raggio, spazio, testoBase } from "../tema";
import { Pulsante } from "./Accesso";
import { BandaAvvisi, BandaMessaggi } from "./Avvisi";
import { BarraLavoro, Respinta, Segno } from "./Lavoro";

/** Quanto si aspetta la risposta della sede prima di dire che la registrazione è solo sul telefono. */
const ATTESA_RISPOSTA_MS = 4_000;

/**
 * Scheda della visita assegnata (W-APP-002) con la registrazione di arrivo, inizio e fine, oppure del perché non si è fatta
 * (W-OPS-005, W-OPS-006, W-HUB-023). L'azione principale sta sempre in basso, da sola. Ogni azione si conferma, perché vale per
 * tutta la squadra e non si può annullare dal telefono. Funziona anche senza rete: si salva sul telefono e parte da sola
 * (W-OPS-007). Una visita modificata dalla sede lo dice finché non la si apre (W-APP-009).
 */
export function Visita({ route, navigation }: NativeStackScreenProps<Rotte, "Visita">) {
  const { id } = route.params;
  const { lavoro, s } = useLavoro();
  const davanti = useIsFocused();
  const bordi = useSafeAreaInsets();
  useAdesso();
  const adesso = lavoro.adesso();
  const [problema, setProblema] = useState<"rete" | "errore" | "tolta" | null>(null);
  const [avviso, setAvviso] = useState<string | null>(null);
  const [fatta, setFatta] = useState<{ voce: string; azione: Azione; attesa: boolean } | null>(null);
  const [modificata, setModificata] = useState(false);
  const [azione, setAzione] = useState<Azione | null>(null);
  const [motivo, setMotivo] = useState<Motivo | undefined>(undefined);
  const [nota, setNota] = useState("");
  const [invio, setInvio] = useState(false);
  const inCorso = useRef(false);
  const dove = usePosizione();

  const carica = useCallback(async () => {
    const e = await lavoro.leggi(id);
    setProblema(e === "ok" || e === "non_salvata" ? null : e);
    if (e === "tolta") setAzione(null);
    if (e === "ok" || e === "non_salvata") void lavoro.avvisiDellaVisita(id);
  }, [lavoro, id]);
  useRilettura(davanti, carica);

  const letta = s.visite.get(id);
  const visibilita = lavoro.visibilita();
  const intera = letta === undefined || visibilita === "nulla" ? null : proietta(s, letta);
  const visita = intera !== null && (visibilita === "tutto" || aperta(intera.execution_state)) ? intera : null;

  // la si sta guardando: il segno «Modificata» si toglie dall'agenda, ma qui resta scritto finché non si esce
  const daSegnare = davanti && visita?.modified === true ? visita.revision : null;
  useEffect(() => {
    if (daSegnare === null) return;
    setModificata(true);
    void lavoro.vista(id, daSegnare);
  }, [lavoro, id, daSegnare]);

  function apriAzione(a: Azione | null) {
    setAzione(a);
    setMotivo(undefined);
    setNota("");
    setAvviso(null);
    setFatta(null);
  }

  async function conferma(a: Azione) {
    const r = { azione: a, ...(motivo ? { motivo } : {}), nota };
    const manca = mancanza(r);
    if (manca !== null) {
      setAvviso(manca);
      return;
    }
    if (inCorso.current) return;
    inCorso.current = true;
    setInvio(true);
    setAvviso(null);
    try {
      const voce = await lavoro.registra(id, r);
      apriAzione(null);
      setFatta({ voce, azione: a, attesa: false });
      // dopo qualche secondo senza risposta si dice che è salvata sul telefono; quando parte il testo cambia da solo
      void Promise.race([lavoro.invia(), new Promise((ok) => setTimeout(ok, ATTESA_RISPOSTA_MS))]).then(() => setFatta((f) => (f?.voce === voce ? { ...f, attesa: true } : f)));
    } catch (e) {
      if (e instanceof NonPossibile) {
        apriAzione(null);
        setAvviso(testoNonPossibile(e));
      } else setAvviso(e instanceof AzioneNegata ? testoNegato(e.motivo) : "Non riesco a salvare la registrazione sul telefono. Riprova.");
    }
    inCorso.current = false;
    setInvio(false);
  }

  if (visita === null) {
    return (
      <View style={stili.pagina}>
        {problema === "tolta" ? (
          <Text style={stili.avviso}>Questa visita non è più tra le tue: torna all'agenda.</Text>
        ) : letta !== undefined ? (
          <Text style={stili.avviso}>Il lavoro senza rete non è più valido: collegati a internet per rivedere la visita.</Text>
        ) : problema === null ? (
          <Text style={stili.testo}>Caricamento della visita…</Text>
        ) : (
          <Text style={stili.avviso}>{problema === "rete" ? "Senza rete questa visita non si carica: riprova quando c'è connessione." : "Visita non disponibile. Riprova più tardi."}</Text>
        )}
        {problema !== null && problema !== "tolta" && <Pulsante titolo="Riprovare" onPress={() => void lavoro.giro().then(carica)} />}
      </View>
    );
  }

  const v = visita;
  const azioni = azioniAmmesse(v, adesso);
  const vecchia = schedaVecchia(s, v.id);
  const come = fatta === null ? null : esitoVoce(s, fatta.voce);
  const errore = avviso ?? (come?.tipo === "respinta" ? `La sede non ha accettato la registrazione. ${testoRespinta(come.codice)}` : null);
  const fatto = fatta === null || come === null || come.tipo === "respinta" ? null : testoFatto(fatta.azione, come.tipo === "inviata" ? "inviata" : fatta.attesa ? "in_attesa" : "in_corso");
  const esito = (errore ?? fatto) !== null && (
    <Text style={errore !== null ? stili.errore : stili.fatto} accessibilityLiveRegion="polite">
      {errore ?? fatto}
    </Text>
  );
  const chi = v.patient_name ?? "Paziente non visibile";

  if (azione !== null && azioni.includes(azione)) {
    const conMotivo = azione === "non_eseguita" || azione === "interruzione";
    return (
      <ScrollView contentContainerStyle={stili.pagina} keyboardShouldPersistTaps="handled">
        <Text style={stili.titolo} accessibilityRole="header">
          {TITOLO_AZIONE[azione]}
        </Text>
        <Text style={stili.testo}>
          {chi}, {orario(v)}
        </Text>
        <Text style={stili.testo}>
          {v.operators.length > 1 ? "Vale per tutta la squadra. " : ""}Si registra l'ora di adesso e dal telefono non si può annullare.
        </Text>
        {conMotivo && (
          <>
            <Text style={stili.nome}>Perché?</Text>
            <View accessibilityRole="radiogroup" style={stili.gruppo}>
              {MOTIVI[azione].map((m) => (
                <Pressable key={m} accessibilityRole="radio" accessibilityState={{ checked: m === motivo }} onPress={() => setMotivo(m)} style={[stili.motivo, m === motivo && stili.motivoScelto]}>
                  <Text style={[stili.testo, m === motivo && stili.sulAccento]}>
                    {m === motivo ? "✓ " : ""}
                    {testoMotivo(m)}
                  </Text>
                </Pressable>
              ))}
            </View>
            <Text style={stili.nome}>Nota per la sede{azione === "interruzione" && motivo === "altro" ? "" : " (facoltativa)"}</Text>
            <TextInput accessibilityLabel="Nota per la sede" style={stili.nota} value={nota} onChangeText={setNota} multiline maxLength={NOTA_MASSIMA} />
            <Text style={stili.testo}>Non scrivere informazioni sulla salute.</Text>
          </>
        )}
        {esito}
        <Pulsante titolo={invio ? "Registrazione in corso…" : "Confermare"} disabilitato={invio} onPress={() => void conferma(azione)} />
        <Pulsante titolo="Tornare alla visita" secondario disabilitato={invio} onPress={() => apriAzione(null)} />
      </ScrollView>
    );
  }

  const { principale, altre } = dividiAzioni(azioni);
  const nuovoOrario = previsto(v);
  const arrivati = vicina([v], dove, adesso) !== undefined && !altraAperta(s, v.id, adesso);
  const telefono = linkTelefono(v.address.contact_phone);
  const blocco = v.confirmation_state === "confermata" ? ferma(v) : null;
  const dopo = cambiataDopo(v);
  const presto = blocco === null && azioni.length === 0 && v.confirmation_state === "confermata" && v.actions_until !== null && v.execution_state === "da_eseguire" && adesso < Date.parse(v.actions_from);
  const apri = (url: string, nonRiuscito: string) => void Linking.openURL(url).catch(() => setAvviso(nonRiuscito));

  return (
    <View style={stili.schermo}>
      <BarraLavoro apri={() => navigation.navigate("Coda")} />
      <BandaAvvisi apri={() => navigation.navigate("Avvisi")} />
      <BandaMessaggi apri={() => navigation.navigate("Messaggi")} />
      <ScrollView contentContainerStyle={stili.pagina}>
        {esito}
        {vecchia !== null && <Text style={stili.avviso}>La sede ha modificato questa visita. Questi dati sono delle {ora(vecchia, v.timezone)}: collegati per vedere quelli nuovi.</Text>}
        {vecchia === null && problema === "errore" && letta !== undefined && <Text style={stili.avviso}>Aggiornamento non riuscito: questi dati sono delle {ora(letta.alle, v.timezone)}.</Text>}
        {modificata && <Text style={stili.avviso}>La sede ha modificato questa visita: ricontrolla orario, luogo, squadra, materiale e istruzioni.</Text>}
        {v.daControllare.map((x) => (
          <Respinta key={x.id} voce={x} conNomi={false} />
        ))}
        <View style={stili.gruppo}>
          <Text style={stili.titolo} accessibilityRole="header">
            {chi}
          </Text>
          <Text style={stili.testo}>
            {v.priority === "urgente" ? "Urgente · " : ""}
            {v.service_name}
          </Text>
          <Text style={chiusa(v.execution_state) && v.execution_state !== "completata" ? stili.avviso : stili.nome}>Stato: {testoStato(v.execution_state)}</Text>
          <Segno v={{ inAttesa: v.inAttesa, modified: false, daControllare: [], execution_state: "non_applicabile" }} />
          {dopo !== null && <Text style={stili.avviso}>{dopo}</Text>}
          {v.execution?.reason_code && <Text style={stili.testo}>Motivo: {testoMotivo(v.execution.reason_code)}</Text>}
          {v.confirmation_state === "annullata" && <Text style={stili.avviso}>La sede ha annullato questa visita: non andare.</Text>}
        </View>
        {v.instructions != null && (
          <Sezione titolo="Istruzioni della sede">
            <Text style={stili.testo}>{v.instructions}</Text>
          </Sezione>
        )}
        <Sezione titolo="Quando">
          <Text style={stili.testo}>{giornoLungo(v.service_date)}</Text>
          <Text style={stili.testo}>
            Concordata: {orario(v)} ({Math.round(v.duration_s / 60)} minuti)
          </Text>
          {nuovoOrario !== undefined && (v.execution_state === "da_eseguire" || v.execution_state === "arrivata") && <Text style={stili.avviso}>Inizio previsto alle {ora(nuovoOrario, v.timezone)}</Text>}
          {rientroPossibile(v) && <Text style={stili.testo}>Prima di questa visita c'è il tempo di rientrare in sede.</Text>}
        </Sezione>
        <Sezione titolo="Dove">
          <Text style={stili.testo}>
            {v.address.street} {v.address.civic}, {v.address.postal_code ? `${v.address.postal_code} ` : ""}
            {v.address.city}
          </Text>
          {v.address_proposal != null && <Text style={stili.avviso}>{testoCorrezione(v.address_proposal)}</Text>}
          <Dato nome="Citofono" valore={v.address.intercom} />
          <Dato nome="Piano" valore={v.address.floor} />
          <Dato nome="Ascensore" valore={v.address.lift === null ? null : v.address.lift ? "sì" : "no"} />
          <Dato nome="Parcheggio" valore={v.address.parking} />
          <Dato nome="Come entrare" valore={v.address.access_notes} />
          <Pulsante titolo="Aprire in Google Maps" secondario onPress={() => apri(linkNavigazione(v.address, v.address_proposal), "Non riesco ad aprire Google Maps.")} />
          <Pulsante titolo="L'indirizzo è sbagliato" secondario onPress={() => navigation.navigate("Indirizzo", { id: v.id })} />
        </Sezione>
        {(v.address.contact_name !== null || v.address.contact_phone !== null) && (
          <Sezione titolo="Contatto">
            {v.address.contact_name !== null && <Text style={stili.testo}>{v.address.contact_name}</Text>}
            {v.address.contact_phone !== null && <Text style={stili.testo}>{v.address.contact_phone}</Text>}
            {telefono !== undefined && <Pulsante titolo="Telefonare" secondario onPress={() => apri(telefono, "Non riesco ad aprire il telefono.")} />}
          </Sezione>
        )}
        <Sezione titolo="Squadra e materiale">
          <Dato nome="Squadra" valore={v.operators.map((o) => o.name).join(", ")} />
          <Dato nome="Veicolo" valore={v.vehicle?.code ?? "nessuno"} />
          <Dato nome="Attrezzature" valore={v.equipment.length > 0 ? v.equipment.join(", ") : "nessuna"} />
          <Dato nome="Sede" valore={v.site_name} />
        </Sezione>
        {v.execution_events.length > 0 && (
          <Sezione titolo="Che cosa è successo">
            {v.execution_events.map((e) => (
              <Text key={e.id} style={stili.testo}>
                {testoEvento(e, v.timezone)}
              </Text>
            ))}
          </Sezione>
        )}
        {altre.map((a) => (
          <Pulsante key={a} titolo={TITOLO_AZIONE[a]} secondario onPress={() => apriAzione(a)} />
        ))}
        <Pulsante titolo="Segnalare un imprevisto" secondario onPress={() => navigation.navigate("Segnala", { tipo: "imprevisto", visita: v.id })} />
      </ScrollView>
      {(principale !== undefined || presto || blocco !== null) && (
        <View style={[stili.barra, { paddingBottom: spazio.m + bordi.bottom }]}>
          {arrivati && <Text style={stili.avviso}>Sembra che siate arrivati. Se è così, confermatelo voi.</Text>}
          {principale !== undefined ? (
            <Pulsante titolo={TITOLO_AZIONE[principale]} onPress={() => apriAzione(principale)} />
          ) : blocco !== null ? (
            <Text style={stili.avviso} accessibilityLiveRegion="polite">
              {blocco}
            </Text>
          ) : (
            <Text style={stili.testo}>
              Potrai registrare dalle {ora(v.actions_from, v.timezone)}, quando parte il giro.
            </Text>
          )}
        </View>
      )}
    </View>
  );
}

function Sezione(p: { titolo: string; children: ReactNode }) {
  return (
    <View style={stili.sezione}>
      <Text style={stili.sottotitolo} accessibilityRole="header">
        {p.titolo}
      </Text>
      {p.children}
    </View>
  );
}

function Dato(p: { nome: string; valore: string | null }) {
  if (p.valore === null || p.valore === "") return null;
  return (
    <Text style={stili.testo}>
      {p.nome}: {p.valore}
    </Text>
  );
}

const stili = StyleSheet.create({
  schermo: { flex: 1, backgroundColor: colori.sfondo },
  pagina: { backgroundColor: colori.sfondo, flexGrow: 1, gap: spazio.m, padding: spazio.m },
  gruppo: { gap: spazio.s },
  sezione: { gap: spazio.s, borderTopWidth: 1, borderColor: colori.bordo, paddingTop: spazio.m },
  titolo: { color: colori.testo, fontSize: 24, fontWeight: "700" },
  sottotitolo: { color: colori.testo, fontSize: 18, fontWeight: "700" },
  nome: { color: colori.testo, fontSize: testoBase, fontWeight: "700" },
  testo: { color: colori.testo, fontSize: testoBase },
  sulAccento: { color: colori.sulAccento, fontWeight: "700" },
  fatto: { color: colori.accento, fontSize: testoBase, fontWeight: "700" },
  avviso: { color: colori.attenzione, fontSize: testoBase, fontWeight: "700" },
  errore: { color: colori.errore, fontSize: testoBase, fontWeight: "700" },
  motivo: { minHeight: bersaglioMinimo, justifyContent: "center", paddingHorizontal: spazio.m, borderWidth: 1, borderColor: colori.bordo, borderRadius: raggio },
  motivoScelto: { backgroundColor: colori.accento, borderColor: colori.accento },
  nota: { borderWidth: 1, borderColor: colori.bordo, borderRadius: raggio, color: colori.testo, fontSize: testoBase, minHeight: 96, padding: spazio.m, textAlignVertical: "top" },
  barra: { gap: spazio.s, borderTopWidth: 1, borderColor: colori.bordo, backgroundColor: colori.sfondo, padding: spazio.m },
});
