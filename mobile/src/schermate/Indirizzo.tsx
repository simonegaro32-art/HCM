import type { NativeStackScreenProps } from "@react-navigation/native-stack";
import { useRef, useState } from "react";
import { ScrollView, StyleSheet, View } from "react-native";

import { Text, TextInput } from "../componenti/Testo";
import { NOTA_MASSIMA, testoRespinta } from "../agenda/agenda-pura";
import { useAdesso } from "../agenda/usoAgenda";
import { testoNegato } from "../auth/porta-offline-pura";
import { bozzaDa, leggiPunto, preparaProposta, scriviPunto, testoProposta, type Bozza } from "../domicilio/domicilio-pura";
import { esitoVoce, NonPossibile, proietta, testoNonPossibile } from "../lavoro/lavoro-pura";
import { useLavoro } from "../lavoro/uso";
import { distanzaM, testoDistanza } from "../mappa/mappa-pura";
import { usePosizione } from "../mappa/posizione";
import type { Rotte } from "../rotte";
import { AzioneNegata } from "../sync/coda";
import { bersaglioMinimo, colori, raggio, spazio, testoBase } from "../tema";
import { Pulsante } from "./Accesso";

const ATTESA_RISPOSTA_MS = 4_000;

/**
 * Segnalare alla sede l'indirizzo giusto (W-OPS-012), anche senza rete. La navigazione porta subito lì; l'indirizzo del paziente cambia
 * solo se la sede è d'accordo, e lo si dice prima della conferma.
 */
export function Indirizzo({ route, navigation }: NativeStackScreenProps<Rotte, "Indirizzo">) {
  const { id } = route.params;
  const { lavoro, s } = useLavoro();
  useAdesso();
  const letta = s.visite.get(id);
  const v = letta !== undefined && lavoro.visibilita() === "tutto" ? proietta(s, letta) : null;
  const [b, setB] = useState<Bozza | null>(() => (v === null ? null : bozzaDa(v.address, v.address_proposal)));
  const [invio, setInvio] = useState(false);
  const [errore, setErrore] = useState<string | null>(null);
  const [fatta, setFatta] = useState<{ voce: string; attesa: boolean } | null>(null);
  const inCorso = useRef(false);
  const io = usePosizione();

  if (fatta !== null) {
    const esito = esitoVoce(s, fatta.voce);
    const come = esito.tipo === "inviata" && !s.inviate.some((i) => i.voce.id === fatta.voce) ? ({ tipo: "in_attesa" } as const) : esito;
    return (
      <ScrollView contentContainerStyle={stili.pagina}>
        <Text style={come.tipo === "respinta" ? stili.errore : stili.fatto} accessibilityLiveRegion="polite">
          {come.tipo === "respinta" ? `La sede non ha accettato la correzione. ${testoRespinta(come.codice)} Se è importante, chiamala.` : testoProposta(come.tipo === "inviata" ? "inviata" : fatta.attesa ? "in_attesa" : "in_corso")}
        </Text>
        {come.tipo !== "respinta" && <Text style={stili.testo}>Per questa visita Google Maps vi porta già all'indirizzo nuovo.</Text>}
        <Pulsante titolo="Tornare alla visita" onPress={() => navigation.goBack()} />
      </ScrollView>
    );
  }
  if (v === null || b === null) {
    return (
      <ScrollView contentContainerStyle={stili.pagina}>
        <Text style={stili.avviso}>Questa visita adesso non si può leggere: collegati a internet e riaprila dall'agenda.</Text>
        <Pulsante titolo="Tornare indietro" onPress={() => navigation.goBack()} />
      </ScrollView>
    );
  }
  const { address, coordinates } = v;
  const cambia = (p: Partial<Bozza>) => { setB({ ...b, ...p }); setErrore(null); };
  const punto = leggiPunto(b.punto);

  async function conferma(bozza: Bozza) {
    const r = preparaProposta(bozza, address, coordinates);
    if ("manca" in r) return setErrore(r.manca);
    if (inCorso.current) return;
    inCorso.current = true;
    setInvio(true);
    setErrore(null);
    try {
      const voce = await lavoro.proponiIndirizzo(id, r.proposta);
      setFatta({ voce, attesa: false });
      void Promise.race([lavoro.invia(), new Promise((ok) => setTimeout(ok, ATTESA_RISPOSTA_MS))]).then(() => setFatta((f) => (f?.voce === voce ? { ...f, attesa: true } : f)));
    } catch (e) {
      setErrore(e instanceof NonPossibile ? testoNonPossibile(e) : e instanceof AzioneNegata ? testoNegato(e.motivo) : "Non riesco a salvare la correzione sul telefono. Riprova.");
    }
    inCorso.current = false;
    setInvio(false);
  }

  return (
    <ScrollView contentContainerStyle={stili.pagina} keyboardShouldPersistTaps="handled">
      <Text style={stili.titolo} accessibilityRole="header">
        Qual è l'indirizzo giusto?
      </Text>
      <Text style={stili.testo}>
        Adesso: {address.street} {address.civic}, {address.city}. La sede controlla la correzione prima di cambiare i dati del paziente.
      </Text>
      <Campo nome="Via" valore={b.street} cambia={(street) => cambia({ street })} max={120} />
      <Campo nome="Numero civico" valore={b.civic} cambia={(civic) => cambia({ civic })} max={20} />
      <Campo nome="Città" valore={b.city} cambia={(city) => cambia({ city })} max={80} />
      <Campo nome="CAP (facoltativo)" valore={b.postal_code} cambia={(postal_code) => cambia({ postal_code })} max={10} />
      <Campo nome="Punto sulla mappa (facoltativo)" valore={b.punto} cambia={(t) => cambia({ punto: t, origine: "segno" })} max={40} />
      <Text style={stili.testo}>Due numeri separati da una virgola, per esempio 45.4642, 9.1900. In Google Maps tieni premuto sul posto giusto e copiali.</Text>
      {punto !== null && coordinates != null && <Text style={stili.nome}>Il punto è a {testoDistanza(distanzaM(punto, coordinates))} da quello di adesso.</Text>}
      {io !== null && <Pulsante titolo="Usare la posizione di prova" secondario onPress={() => cambia({ punto: scriviPunto(io), origine: "telefono" })} />}
      <Campo nome="Nota per la sede (facoltativa)" valore={b.nota} cambia={(nota) => cambia({ nota })} max={NOTA_MASSIMA} lungo />
      <Text style={stili.testo}>Non scrivere informazioni sulla salute.</Text>
      {errore !== null && (
        <Text style={stili.errore} accessibilityLiveRegion="polite">
          {errore}
        </Text>
      )}
      <Pulsante titolo={invio ? "Salvataggio in corso…" : "Inviare la correzione"} disabilitato={invio} onPress={() => void conferma(b)} />
      <Pulsante titolo="Tornare indietro" secondario disabilitato={invio} onPress={() => navigation.goBack()} />
    </ScrollView>
  );
}

function Campo(p: { nome: string; valore: string; cambia: (t: string) => void; max: number; lungo?: boolean }) {
  return (
    <View style={stili.gruppo}>
      <Text style={stili.nome}>{p.nome}</Text>
      <TextInput accessibilityLabel={p.nome} style={[stili.campo, p.lungo === true && stili.lungo]} value={p.valore} onChangeText={p.cambia} maxLength={p.max} multiline={p.lungo === true} autoCorrect={false} />
    </View>
  );
}

const stili = StyleSheet.create({
  pagina: { flexGrow: 1, gap: spazio.m, padding: spazio.m, backgroundColor: colori.sfondo },
  gruppo: { gap: spazio.s },
  titolo: { color: colori.testo, fontSize: 24, fontWeight: "700" },
  nome: { color: colori.testo, fontSize: testoBase, fontWeight: "700" },
  testo: { color: colori.testo, fontSize: testoBase },
  fatto: { color: colori.accento, fontSize: testoBase, fontWeight: "700" },
  avviso: { color: colori.attenzione, fontSize: testoBase, fontWeight: "700" },
  errore: { color: colori.errore, fontSize: testoBase, fontWeight: "700" },
  campo: { minHeight: bersaglioMinimo, borderWidth: 1, borderColor: colori.bordo, borderRadius: raggio, color: colori.testo, fontSize: testoBase, paddingHorizontal: spazio.m },
  lungo: { minHeight: 96, paddingVertical: spazio.m, textAlignVertical: "top" },
});
