import type { NativeStackScreenProps } from "@react-navigation/native-stack";
import { useIsFocused } from "@react-navigation/native";
import { randomUUID } from "expo-crypto";
import { useCallback, useRef, useState, type ReactNode } from "react";
import { Linking, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import {
  chiaveInvio, chiusa, dividiAzioni, FATTO, giaRegistrata, leggiVisita, linkNavigazione, linkTelefono, mancanza, MOTIVI, NOTA_MASSIMA, orario, previsto, registra,
  testoEsito, testoEvento, testoMotivo, testoStato, TITOLO_AZIONE, type Azione, type Motivo, type Visita as Dati,
} from "../agenda/agenda-pura";
import { giornoLungo, ora } from "../agenda/date-pura";
import { useAdesso, useRilettura } from "../agenda/usoAgenda";
import { URL_API } from "../config";
import type { Rotte } from "../rotte";
import { useAzioniSessione } from "../stato";
import { bersaglioMinimo, colori, raggio, spazio, testoBase } from "../tema";
import { Pulsante } from "./Accesso";

/**
 * Scheda della visita assegnata (W-APP-002) con la registrazione di arrivo, inizio e fine, oppure del perché non si è fatta
 * (W-OPS-005, W-OPS-006, W-HUB-023). L'azione principale sta sempre in basso, da sola. Ogni azione si conferma, perché vale per
 * tutta la squadra e non si può annullare dal telefono. Le azioni possibili le dice il server.
 */
export function Visita({ route }: NativeStackScreenProps<Rotte, "Visita">) {
  const { id } = route.params;
  const { gestore } = useAzioniSessione();
  const davanti = useIsFocused();
  const bordi = useSafeAreaInsets();
  const adesso = useAdesso();
  const [visita, setVisita] = useState<Dati | null>(null);
  const [alle, setAlle] = useState(0);
  const [problema, setProblema] = useState<"rete" | "errore" | "tolta" | null>(null);
  const [messaggio, setMessaggio] = useState<{ testo: string; errore: boolean } | null>(null);
  const [azione, setAzione] = useState<Azione | null>(null);
  const [motivo, setMotivo] = useState<Motivo | undefined>(undefined);
  const [nota, setNota] = useState("");
  const [invio, setInvio] = useState(false);
  const inCorso = useRef(false);
  const tentativi = useRef(new Map<string, string>()); // stesso contenuto -> stesso id, anche dopo un errore di rete
  const sospesa = useRef<{ visita: Dati; azione: Azione } | null>(null); // inviata senza sapere com'è finita
  const turno = useRef(0); // una lettura partita prima di una registrazione non deve riportare indietro lo stato
  const fetch = useCallback((u: string, i?: RequestInit) => gestore.sessione.fetch(u, i), [gestore]);

  const mostra = useCallback((v: Dati) => {
    setVisita(v);
    setAlle(Date.now());
    setProblema(null);
  }, []);
  const carica = useCallback(async () => {
    const mio = ++turno.current;
    const e = await leggiVisita(fetch, URL_API, id);
    if (mio !== turno.current) return;
    if (e.tipo === "ok") {
      const s = sospesa.current;
      if (s !== null && giaRegistrata(s.visita, e.dati, s.azione)) {
        // la risposta si era persa, ma la registrazione era arrivata
        sospesa.current = null;
        setAzione(null);
        setMessaggio({ testo: FATTO[s.azione], errore: false });
      }
      mostra(e.dati);
    }
    else if (e.tipo === "rete") setProblema("rete");
    else if (e.stato === 403 || e.stato === 404) {
      setVisita(null); // non è più sua: i dati del paziente si tolgono dallo schermo
      setAzione(null);
      setProblema("tolta");
    } else setProblema("errore");
  }, [fetch, id, mostra]);
  useRilettura(davanti && !invio, carica);

  function apriAzione(a: Azione | null) {
    setAzione(a);
    setMotivo(undefined);
    setNota("");
    setMessaggio(null);
  }

  async function conferma(v: Dati, a: Azione) {
    const r = { azione: a, ...(motivo ? { motivo } : {}), nota };
    const manca = mancanza(r);
    if (manca !== null) {
      setMessaggio({ testo: manca, errore: true });
      return;
    }
    if (inCorso.current) return;
    inCorso.current = true;
    setInvio(true);
    setMessaggio(null);
    turno.current += 1;
    const chiave = chiaveInvio(v, r);
    const evento = tentativi.current.get(chiave) ?? randomUUID();
    tentativi.current.set(chiave, evento);
    sospesa.current = null;
    const e = await registra(fetch, URL_API, v, r, evento);
    if (e.tipo === "ok") {
      apriAzione(null);
      mostra(e.visita);
      setMessaggio({ testo: FATTO[a], errore: false });
    } else {
      if (e.tipo === "rete") sospesa.current = { visita: v, azione: a };
      if (e.tipo === "rifiutata") {
        tentativi.current.delete(chiave);
        apriAzione(null);
        await carica();
      }
      setMessaggio({ testo: testoEsito(e), errore: true });
    }
    inCorso.current = false;
    setInvio(false);
  }

  if (visita === null) {
    return (
      <View style={stili.pagina}>
        {problema === null ? (
          <Text style={stili.testo}>Caricamento della visita…</Text>
        ) : (
          <>
            <Text style={stili.avviso}>
              {problema === "tolta" ? "Questa visita non è più tra le tue: torna all'agenda." : problema === "rete" ? "Senza rete la visita non si carica: riprova quando c'è connessione." : "Visita non disponibile. Riprova più tardi."}
            </Text>
            {problema !== "tolta" && <Pulsante titolo="Riprovare" onPress={() => void carica()} />}
          </>
        )}
      </View>
    );
  }

  const v = visita;
  const esito = messaggio !== null && (
    <Text style={messaggio.errore ? stili.errore : stili.fatto} accessibilityLiveRegion="polite">
      {messaggio.testo}
    </Text>
  );
  const chi = v.patient_name ?? "Paziente non visibile";

  if (azione !== null && v.actions.includes(azione)) {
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
        <Pulsante titolo={invio ? "Registrazione in corso…" : "Confermare"} disabilitato={invio} onPress={() => void conferma(v, azione)} />
        <Pulsante titolo="Tornare alla visita" secondario disabilitato={invio} onPress={() => apriAzione(null)} />
      </ScrollView>
    );
  }

  const { principale, altre } = dividiAzioni(v.actions);
  const nuovoOrario = previsto(v);
  const telefono = linkTelefono(v.address.contact_phone);
  const presto = v.actions.length === 0 && v.execution_state === "da_eseguire" && adesso < Date.parse(v.actions_from);
  const apri = (url: string, nonRiuscito: string) => void Linking.openURL(url).catch(() => setMessaggio({ testo: nonRiuscito, errore: true }));

  return (
    <View style={stili.schermo}>
      <ScrollView contentContainerStyle={stili.pagina}>
        {esito}
        {problema !== null && (
          <Text style={stili.avviso}>
            {problema === "rete" ? "Senza rete" : "Aggiornamento non riuscito"}: questi dati sono delle {ora(alle, v.timezone)}.
          </Text>
        )}
        <View style={stili.gruppo}>
          <Text style={stili.titolo} accessibilityRole="header">
            {chi}
          </Text>
          <Text style={stili.testo}>
            {v.priority === "urgente" ? "Urgente · " : ""}
            {v.service_name}
          </Text>
          <Text style={chiusa(v.execution_state) && v.execution_state !== "completata" ? stili.avviso : stili.nome}>Stato: {testoStato(v.execution_state)}</Text>
          {v.execution?.reason_code && <Text style={stili.testo}>Motivo: {testoMotivo(v.execution.reason_code)}</Text>}
          {v.confirmation_state === "annullata" && <Text style={stili.avviso}>La sede ha annullato questa visita: non andare.</Text>}
        </View>
        <Sezione titolo="Quando">
          <Text style={stili.testo}>{giornoLungo(v.service_date)}</Text>
          <Text style={stili.testo}>
            Concordata: {orario(v)} ({Math.round(v.duration_s / 60)} minuti)
          </Text>
          {nuovoOrario !== undefined && !chiusa(v.execution_state) && <Text style={stili.avviso}>Inizio previsto alle {ora(nuovoOrario, v.timezone)}</Text>}
        </Sezione>
        <Sezione titolo="Dove">
          <Text style={stili.testo}>
            {v.address.street} {v.address.civic}, {v.address.postal_code ? `${v.address.postal_code} ` : ""}
            {v.address.city}
          </Text>
          <Dato nome="Citofono" valore={v.address.intercom} />
          <Dato nome="Piano" valore={v.address.floor} />
          <Dato nome="Ascensore" valore={v.address.lift === null ? null : v.address.lift ? "sì" : "no"} />
          <Dato nome="Parcheggio" valore={v.address.parking} />
          <Dato nome="Come entrare" valore={v.address.access_notes} />
          <Pulsante titolo="Aprire in Google Maps" secondario onPress={() => apri(linkNavigazione(v.address), "Non riesco ad aprire Google Maps.")} />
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
      </ScrollView>
      {(principale !== undefined || presto) && (
        <View style={[stili.barra, { paddingBottom: spazio.m + bordi.bottom }]}>
          {principale !== undefined ? (
            <Pulsante titolo={TITOLO_AZIONE[principale]} onPress={() => apriAzione(principale)} />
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
  barra: { borderTopWidth: 1, borderColor: colori.bordo, backgroundColor: colori.sfondo, padding: spazio.m },
});
