import type { NativeStackScreenProps } from "@react-navigation/native-stack";
import { useEffect, useRef, useState } from "react";
import { Keyboard, ScrollView, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { Text, TextInput } from "../componenti/Testo";
import { useAdesso } from "../agenda/usoAgenda";
import { quantiAllegati } from "../file/file-pura";
import { useLavoro } from "../lavoro/uso";
import { quandoRiga } from "../messaggi/messaggi-pura";
import { accoda, conversazioneDi, nonGuardati, PAROLE_MASSIME, perche, PERCHE_NO, titoloTrovato, trovatoDentro, type Risultati, type Trovato } from "../messaggi/ricerca-pura";
import type { Rotte } from "../rotte";
import { bersaglioMinimo, colori, raggio, spazio, testoBase } from "../tema";
import { Pulsante } from "./Accesso";
import { ElencoFile } from "./File";

/** Ritrovare un messaggio, un annuncio o un file per le parole che contiene (W-CHT-020). Solo con la rete; niente resta sul telefono. */
export function Ricerca({ navigation }: NativeStackScreenProps<Rotte, "Ricerca">) {
  const { lavoro, s } = useLavoro();
  useAdesso();
  const bordi = useSafeAreaInsets();
  const [parole, setParole] = useState("");
  const [fatta, setFatta] = useState<{ parole: string; sede: string | undefined; r: Risultati } | null>(null);
  const [stato, setStato] = useState<"cerca" | "altri" | keyof typeof PERCHE_NO | null>(null);
  const ultima = useRef(0);
  useEffect(() => () => { ultima.current = -1; }, []);
  const visibile = lavoro.visibilita() === "tutto";
  const sede = s.chat?.dati.site ?? s.annunci?.dati.site ?? null;
  const fuso = sede?.timezone ?? lavoro.fuso();
  // se intanto si cambia sede, i risultati di prima non restano davanti
  const altrove = fatta !== null && fatta.sede !== undefined && fatta.sede !== sede?.site_id;
  const r = visibile && fatta !== null && !altrove ? fatta.r : null;
  const occupato = stato === "cerca" || stato === "altri";

  async function vai(quali: string, dopo?: Risultati) {
    if (quali.trim() === "") return;
    if (dopo === undefined) Keyboard.dismiss();
    const questa = ++ultima.current;
    const qui = sede?.site_id;
    setStato(dopo === undefined ? "cerca" : "altri");
    const e = await lavoro.cercaMessaggi(quali, dopo?.next_cursor ?? undefined);
    if (questa !== ultima.current) return;
    if (e.tipo !== "ok") {
      if (dopo === undefined) setFatta(null); // sotto un errore i risultati di prima sembrerebbero di questa ricerca
      return setStato(perche(e));
    }
    setFatta({ parole: quali, sede: qui, r: dopo === undefined ? e.dati : accoda(dopo, e.dati) });
    setStato(null);
  }
  const avviso = r === null ? null : nonGuardati(r);
  return (
    <ScrollView style={stili.cornice} contentContainerStyle={[stili.pagina, { paddingBottom: spazio.m + bordi.bottom }]} keyboardShouldPersistTaps="handled">
      {!visibile && <Text style={stili.avviso}>Il lavoro senza rete non è più valido: collegati a internet per cercare nei messaggi.</Text>}
      {visibile && (
        <>
          <Text style={stili.nome} nativeID="parole">Parole da cercare</Text>
          <TextInput accessibilityLabel="Parole da cercare" accessibilityLabelledBy="parole" style={stili.campo} value={parole} onChangeText={setParole} maxLength={PAROLE_MASSIME} autoCorrect={false} returnKeyType="search" onSubmitEditing={() => void vai(parole)} />
          <Text style={stili.piccolo}>Nei tuoi messaggi, negli annunci e dentro i file. Basta l'inizio di una parola. Le foto si leggono in automatico: qualche parola può sfuggire. Le immagini dentro un documento non si leggono.</Text>
          <Pulsante titolo={stato === "cerca" ? "Ricerca in corso…" : "Cercare"} disabilitato={occupato || parole.trim() === ""} onPress={() => void vai(parole)} />
          {stato !== null && !occupato && <Text style={stili.avviso} accessibilityLiveRegion="polite">{PERCHE_NO[stato]}</Text>}
          {altrove && !occupato && <Text style={stili.avviso} accessibilityLiveRegion="polite">La sede in cui lavori è cambiata: cerca di nuovo.</Text>}
          {r !== null && stato !== "cerca" && (
            <>
              <Text style={stili.nome} accessibilityLiveRegion="polite">
                {r.items.length === 0 ? `Nessun risultato per «${fatta!.parole.trim()}». Prova con meno parole.` : `${r.next_cursor === null ? "" : "I più recenti: "}${r.items.length} ${r.items.length === 1 ? "risultato" : "risultati"} per «${fatta!.parole.trim()}»`}
              </Text>
              {avviso !== null && <Text style={stili.avviso}>{avviso}</Text>}
              {r.items.map((x) => <Voce key={x.id} x={x} fuso={fuso} adesso={lavoro.adesso()} navigation={navigation} />)}
              {r.next_cursor !== null && <Pulsante secondario titolo={stato === "altri" ? "Caricamento…" : "Risultati più vecchi"} disabilitato={occupato} onPress={() => void vai(fatta!.parole, r)} />}
            </>
          )}
        </>
      )}
    </ScrollView>
  );
}

function Voce({ x, fuso, adesso, navigation }: { x: Trovato; fuso: string; adesso: number; navigation: NativeStackScreenProps<Rotte, "Ricerca">["navigation"] }) {
  const con = conversazioneDi(x);
  const dentro = trovatoDentro(x);
  return (
    <View style={stili.voce}>
      <View accessible style={stili.dentro}>
        <Text style={stili.nome}>{titoloTrovato(x)}</Text>
        <Text style={stili.piccolo}>{x.mine ? "Tu" : x.author_name} · {quandoRiga(x.sent_at, fuso, adesso)}</Text>
        {x.archived_at !== null && <Text style={stili.testo}>In archivio: non vale più.</Text>}
        {x.body !== "" && <Text style={stili.testo} selectable>{x.body}{x.preview ? "…" : ""}</Text>}
        {x.urgent !== null && <Text style={stili.testo}>Messaggio urgente</Text>}
        {dentro !== null && <Text style={stili.testo}>{dentro}</Text>}
        {con === null && x.attachments.length > 0 && <Text style={stili.testo}>{quantiAllegati(x.attachments.length)}</Text>}
      </View>
      {con === null ? (
        // i file di un annuncio si aprono da lì: aprirlo dice alla sede che lo si è letto
        <Pulsante secondario titolo="Leggere l'annuncio" onPress={() => navigation.navigate("Annuncio", { id: x.id })} />
      ) : (
        <>
          <ElencoFile file={x.attachments.map((f) => ({ da: "sede", f }))} />
          <Pulsante secondario titolo="Aprire la conversazione" onPress={() => navigation.navigate("Conversazione", { con })} />
        </>
      )}
    </View>
  );
}

const stili = StyleSheet.create({
  cornice: { flex: 1, backgroundColor: colori.sfondo },
  pagina: { flexGrow: 1, gap: spazio.m, padding: spazio.m, backgroundColor: colori.sfondo },
  nome: { color: colori.testo, fontSize: testoBase, fontWeight: "700" },
  testo: { color: colori.testo, fontSize: testoBase },
  piccolo: { color: colori.testo, fontSize: 14 },
  avviso: { color: colori.attenzione, fontSize: testoBase, fontWeight: "700" },
  voce: { gap: spazio.s, padding: spazio.m, borderWidth: 1, borderColor: colori.bordo, borderRadius: raggio },
  dentro: { gap: 4 },
  campo: { borderWidth: 1, borderColor: colori.bordo, borderRadius: raggio, color: colori.testo, fontSize: testoBase, minHeight: bersaglioMinimo, paddingHorizontal: spazio.m, paddingVertical: spazio.s },
});
