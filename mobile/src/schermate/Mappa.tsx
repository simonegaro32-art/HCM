import { useMemo, useState } from "react";
import { Linking, Pressable, ScrollView, StyleSheet, View } from "react-native";

import { Text } from "../componenti/Testo";
import { aperta, filtra, linkNavigazione, orario, previsto, sposta, testoStato, type Filtro } from "../agenda/agenda-pura";
import { giornoLungo, oggiIn, ora } from "../agenda/date-pura";
import { useAdesso } from "../agenda/usoAgenda";
import { POSIZIONE_PROVA } from "../config";
import { altraAperta, proietta } from "../lavoro/lavoro-pura";
import { useLavoro } from "../lavoro/uso";
import { giornata, puntoVisita, riepilogo, testoRiepilogo, testoTratto, vicina } from "../mappa/mappa-pura";
import { mettiPosizioneDiProva, usePosizione } from "../mappa/posizione";
import { Schema } from "../mappa/Schema";
import { bersaglioMinimo, colori, raggio, spazio, testoBase } from "../tema";
import { Pulsante } from "./Accesso";
import { Piccolo, Scelte } from "./Agenda";
import { Segno } from "./Lavoro";

const FILTRI: readonly (readonly [Filtro, string])[] = [["tutte", "Tutte"], ["da_fare", "Da fare"], ["concluse", "Concluse"]];

const TRONCATA = "Le visite sono troppe per tenerle tutte sul telefono: qui può mancarne qualcuna. Guarda l'agenda.";

/**
 * La mappa del giorno (W-APP-004): sede, visite e giro previsto, con strada e ritorno stimati. Si legge dalla copia sul telefono, quindi
 * funziona senza rete, da ieri ai prossimi 7 giorni. L'ordine è quello della sede: da qui non si cambia, e i colleghi non si vedono.
 */
export function Mappa({ apri }: { apri: (id: string) => void }) {
  const { lavoro, s } = useLavoro();
  useAdesso();
  const io = usePosizione();
  const [scelto, setScelto] = useState<string | null>(null); // null = oggi, anche dopo mezzanotte
  const [filtro, setFiltro] = useState<Filtro>("tutte");
  const [errore, setErrore] = useState(false);

  const fuso = lavoro.fuso();
  const oggi = oggiIn(fuso, lavoro.adesso());
  const giorno = scelto ?? oggi;
  const finestra = lavoro.finestra();
  const visibilita = lavoro.visibilita();
  const dentro = giorno >= finestra.da && giorno <= finestra.a;
  const { agenda } = s;
  const righe = useMemo(() => {
    if (agenda === null || visibilita === "nulla") return null;
    const voci = agenda.dati.items.filter((v) => v.service_date === giorno).map((v) => proietta(s, { dati: v, alle: agenda.alle }));
    // a titolo scaduto resta solo la visita aperta, senza il resto del giro
    return giornata(visibilita === "tutto" ? (agenda.dati.routes ?? []) : [], visibilita === "tutto" ? voci : voci.filter((v) => aperta(v.execution_state)));
  }, [agenda, visibilita, s, giorno]);
  const mostrate = new Set(filtra((righe ?? []).flatMap((g) => g.tappe.map((t) => t.visita)), "", filtro).map((v) => v.id));
  const strada = righe === null ? null : riepilogo(righe);
  const mancano = (righe ?? []).flatMap((g) => g.tappe).filter((t) => puntoVisita(t.visita) === null).length;
  const troncata = agenda?.dati.truncated === true;
  const spostate = (righe ?? []).some((g) => g.tappe.some((t) => t.visita.address_proposal != null));
  const cambia = (g: string | null) => { setScelto(g === oggi ? null : g); setErrore(false); };

  return (
    <ScrollView contentContainerStyle={stili.pagina}>
      <Text style={stili.titolo} accessibilityRole="header">
        {giorno === oggi ? "Oggi, " : ""}
        {giornoLungo(giorno)}
      </Text>
      <View style={stili.riga}>
        <Piccolo titolo="Prima" onPress={() => cambia(sposta("giorno", giorno, -1))} />
        <Piccolo titolo="Oggi" onPress={() => cambia(null)} />
        <Piccolo titolo="Dopo" onPress={() => cambia(sposta("giorno", giorno, 1))} />
      </View>
      {!dentro ? (
        <Text style={stili.testo}>La mappa mostra da ieri ai prossimi 7 giorni.</Text>
      ) : visibilita === "nulla" ? (
        <Text style={stili.avviso}>{s.problema === "negato" ? "Non hai più accesso all'agenda. Chiama la sede." : "Il lavoro senza rete non è più valido: collegati a internet per rivedere la mappa."}</Text>
      ) : righe === null ? (
        <>
          <Text style={s.problema === null ? stili.testo : stili.avviso}>{s.problema === null ? "Caricamento della mappa…" : s.problema === "negato" ? "Non hai più accesso all'agenda. Chiama la sede." : s.problema === "rete" ? "Senza rete la mappa non si carica: riprova quando c'è connessione." : "Mappa non disponibile. Riprova più tardi."}</Text>
          {s.problema !== null && <Pulsante titolo="Riprovare" secondario onPress={() => void lavoro.giro()} />}
        </>
      ) : righe.length === 0 ? (
        <Text style={troncata ? stili.avviso : stili.testo}>{troncata ? TRONCATA : "Nessuna visita in questo giorno."}</Text>
      ) : (
        <>
          {s.problema === "errore" && agenda !== null && <Text style={stili.avviso}>Aggiornamento non riuscito: questi dati sono delle {ora(agenda.alle, fuso)}.</Text>}
          {troncata && <Text style={stili.avviso}>{TRONCATA}</Text>}
          <Scelte voci={FILTRI} valore={filtro} cambia={setFiltro} />
          <Schema giorno={righe} visibile={(v) => mostrate.has(v.id)} conPercorso={filtro === "tutte"} io={io} />
          <Text style={stili.testo}>S: la sede. Cerchio pieno: visita da fare o in corso. Cerchio vuoto: conclusa. Le linee dicono l'ordine del giro, non le strade.{io !== null ? " Io: la posizione di prova." : ""}</Text>
          {mancano > 0 && <Text style={stili.avviso}>{mancano === 1 ? "Di una visita non si sa il punto: è solo nell'elenco." : `Di ${mancano} visite non si sa il punto: sono solo nell'elenco.`}</Text>}
          {strada !== null && <Text style={stili.nome}>{testoRiepilogo(strada)}</Text>}
          {strada !== null && spostate && <Text style={stili.avviso}>Strada, distanze e rientro sono calcolati sugli indirizzi di prima della correzione.</Text>}
          {errore && <Text style={stili.avviso} accessibilityLiveRegion="polite">Non riesco ad aprire Google Maps.</Text>}
          {mostrate.size === 0 && <Text style={stili.testo}>Nessuna visita con questo filtro.</Text>}
          {righe.map(({ giro, tappe }) => (
            <View key={giro?.id ?? "sole"} style={stili.gruppo}>
              {giro !== null && filtro === "tutte" && <Text style={stili.testo}>Partenza dalla sede: {ora(giro.departure, giro.timezone)}</Text>}
              {tappe.filter((t) => mostrate.has(t.visita.id)).map(({ n, visita: v, viaggio }) => {
                const alle = previsto(v);
                const chi = v.patient_name ?? "Paziente non visibile";
                return (
                  <View key={v.id} style={stili.scheda}>
                    <Pressable accessibilityRole="button" accessibilityLabel={`${n}. ${orario(v)}, ${chi}. ${testoStato(v.execution_state)}. ${v.address}, ${v.city}. Aprire la visita`} onPress={() => apri(v.id)} style={({ pressed }) => [stili.tocco, pressed && stili.premuta]}>
                      <Text style={stili.nome}>{n}. {orario(v)}, {chi}</Text>
                      {alle !== undefined && v.execution_state === "da_eseguire" && <Text style={stili.avviso}>Inizio previsto alle {ora(alle, v.timezone)}</Text>}
                      <Text style={stili.testo}>{v.address}, {v.city}</Text>
                      {v.address_proposal != null && <Text style={stili.avviso}>{v.address_proposal.state === "approvata" ? "Indirizzo corretto dalla sede" : "Altro indirizzo segnalato"}</Text>}
                      <Text style={stili.testo}>{testoStato(v.execution_state)}{viaggio === null ? "" : `. ${testoTratto(viaggio)}`}</Text>
                      <Segno v={v} />
                    </Pressable>
                    <Piccolo titolo={`Aprire la ${n} in Google Maps`} onPress={() => { setErrore(false); void Linking.openURL(linkNavigazione({ street: v.address, civic: "", city: v.city, postal_code: null }, v.address_proposal)).catch(() => setErrore(true)); }} />
                  </View>
                );
              })}
              {giro !== null && filtro === "tutte" && (
                <Text style={stili.testo}>
                  Rientro in sede: {ora(giro.expected_return, giro.timezone)}
                  {giro.expected_return !== giro.planned_return ? ` (era previsto alle ${ora(giro.planned_return, giro.timezone)})` : ""}. {testoTratto({ travel_s: giro.return_travel_s, distance_m: giro.return_distance_m })}
                </Text>
              )}
            </View>
          ))}
          {POSIZIONE_PROVA && (
            <View style={stili.prova}>
              <Text style={stili.nome}>Posizione di prova</Text>
              <Text style={stili.testo}>Solo in questa versione di prova: scegli dove «sei» per vedere che cosa suggerisce l'app. Il telefono non legge la posizione vera.</Text>
              {righe.flatMap((g) => g.tappe).flatMap(({ n, visita }) => {
                const p = puntoVisita(visita);
                return p === null ? [] : [<Piccolo key={visita.id} titolo={`Sono alla visita ${n}`} onPress={() => mettiPosizioneDiProva(p)} />];
              })}
              <Piccolo titolo="Togliere la posizione" onPress={() => mettiPosizioneDiProva(null)} />
            </View>
          )}
        </>
      )}
    </ScrollView>
  );
}

/** Vicino a una visita l'app chiede se si è arrivati. Porta solo alla scheda: l'arrivo lo conferma sempre una persona (REQ-OPS-011). */
export function BandaArrivo({ apri, scartata, scarta }: { apri: (id: string) => void; /** La visita a cui si è già risposto di no. */ scartata: string | null; scarta: (id: string) => void }) {
  const { lavoro, s } = useLavoro();
  useAdesso();
  const io = usePosizione();
  const adesso = lavoro.adesso();
  if (io === null || lavoro.visibilita() !== "tutto") return null;
  const v = vicina([...s.visite.values()].map((l) => proietta(s, l)), io, adesso);
  if (v === undefined || v.id === scartata || altraAperta(s, v.id, adesso)) return null;
  return (
    <View style={stili.banda} accessibilityLiveRegion="polite">
      <Text style={stili.nome}>Siete arrivati da {v.patient_name ?? "questo paziente"}? Visita delle {orario(v)}.</Text>
      <View style={stili.riga}>
        <Piccolo titolo="Non ancora" onPress={() => scarta(v.id)} />
        <Piccolo titolo="Aprire la visita" scelto onPress={() => apri(v.id)} />
      </View>
    </View>
  );
}

const stili = StyleSheet.create({
  pagina: { gap: spazio.m, padding: spazio.m },
  gruppo: { gap: spazio.s },
  riga: { flexDirection: "row", gap: spazio.s },
  titolo: { color: colori.testo, fontSize: 22, fontWeight: "700" },
  nome: { color: colori.testo, fontSize: testoBase, fontWeight: "700" },
  testo: { color: colori.testo, fontSize: testoBase },
  avviso: { color: colori.attenzione, fontSize: testoBase, fontWeight: "700" },
  scheda: { gap: spazio.s, borderWidth: 1, borderColor: colori.bordo, borderRadius: raggio, padding: spazio.m },
  tocco: { minHeight: bersaglioMinimo, gap: 4 },
  premuta: { opacity: 0.7 },
  prova: { gap: spazio.s, borderTopWidth: 1, borderColor: colori.bordo, paddingTop: spazio.m },
  banda: { gap: spazio.s, paddingHorizontal: spazio.m, paddingVertical: spazio.s, borderBottomWidth: 1, borderColor: colori.accento, backgroundColor: colori.sfondo },
});
