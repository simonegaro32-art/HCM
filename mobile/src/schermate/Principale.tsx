import type { NativeStackScreenProps } from "@react-navigation/native-stack";
import { useIsFocused } from "@react-navigation/native";
import { useEffect, useState } from "react";
import { Pressable, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { Text } from "../componenti/Testo";
import { useAdesso } from "../agenda/usoAgenda";
import { annunciNuovi, chatDaLeggere } from "../lavoro/lavoro-pura";
import { useLavoro } from "../lavoro/uso";
import { mettiPosizioneDiProva } from "../mappa/posizione";
import type { Rotte } from "../rotte";
import { bersaglioMinimo, colori, spazio, testoBase } from "../tema";
import { Agenda } from "./Agenda";
import { BandaAvvisi, BandaMessaggi } from "./Avvisi";
import { Chat } from "./Chat";
import { Checklist } from "./Checklist";
import { BarraLavoro } from "./Lavoro";
import { BandaArrivo, Mappa } from "./Mappa";
import { Profilo } from "./Profilo";

const SEZIONI = ["Agenda", "Mappa", "Checklist", "Chat", "Profilo"] as const;
type Sezione = (typeof SEZIONI)[number];

/**
 * Le sezioni dell'app con il dock in basso (W-APP-001). L'app si apre sull'Agenda. Accanto alla Chat, quanti messaggi e annunci da leggere.
 * L'Agenda resta montata: tornando si ritrova lo stesso giorno, con la stessa ricerca.
 */
export function Principale({ navigation }: NativeStackScreenProps<Rotte, "Principale">) {
  const [sezione, setSezione] = useState<Sezione>("Agenda");
  const davanti = useIsFocused();
  const { lavoro, s: noto } = useLavoro();
  useAdesso();
  const nuovi = lavoro.visibilita() === "tutto" ? chatDaLeggere(noto) + annunciNuovi(noto, lavoro.adesso()) : 0;
  const bordi = useSafeAreaInsets();
  const [scartata, setScartata] = useState<string | null>(null);
  useEffect(() => () => mettiPosizioneDiProva(null), []); // uscendo si dimentica
  const apriVisita = (id: string) => navigation.navigate("Visita", { id });
  return (
    <View style={stili.pagina}>
      <BarraLavoro apri={() => navigation.navigate("Coda")} />
      <BandaAvvisi apri={() => navigation.navigate("Avvisi")} />
      {sezione !== "Chat" && <BandaMessaggi apri={() => setSezione("Chat")} />}
      <BandaArrivo apri={apriVisita} scartata={scartata} scarta={setScartata} />
      <View style={[stili.contenuto, sezione !== "Agenda" && stili.nascosta]}>
        <Agenda attiva={davanti && sezione === "Agenda"} apri={apriVisita} segnala={() => navigation.navigate("Segnala", { tipo: "imprevisto" })} />
      </View>
      {sezione === "Mappa" && (
        <View style={stili.contenuto}>
          <Mappa apri={apriVisita} />
        </View>
      )}
      {sezione === "Checklist" && (
        <View style={stili.contenuto}>
          <Checklist />
        </View>
      )}
      {sezione === "Chat" && (
        <View style={stili.contenuto}>
          <ChatCon navigation={navigation} />
        </View>
      )}
      {sezione === "Profilo" && (
        <View style={stili.contenuto}>
          <Profilo attiva={davanti} apriCoda={() => navigation.navigate("Coda")} segnala={(tipo) => navigation.navigate("Segnala", { tipo })} />
        </View>
      )}
      <View style={[stili.dock, { paddingBottom: bordi.bottom }]} accessibilityRole="tablist">
        {SEZIONI.map((s) => (
          <Pressable key={s} accessibilityRole="tab" accessibilityLabel={s === "Chat" && nuovi > 0 ? `Chat, ${nuovi} da leggere` : s} accessibilityState={{ selected: s === sezione }} onPress={() => setSezione(s)} style={[stili.voce, s === sezione && stili.scelta]}>
            <Text style={[stili.testo, s === sezione && stili.testoScelto]}>{s}{s === "Chat" && nuovi > 0 ? ` (${nuovi})` : ""}</Text>
          </Pressable>
        ))}
      </View>
    </View>
  );
}

/** La sezione Chat, qui o aperta da una visita. */
function ChatCon({ navigation }: { navigation: Pick<NativeStackScreenProps<Rotte>["navigation"], "navigate"> }) {
  const davanti = useIsFocused();
  return <Chat attiva={davanti} apri={(con) => navigation.navigate("Conversazione", { con })} apriAnnunci={() => navigation.navigate("Annunci")} apriRicerca={() => navigation.navigate("Ricerca")} />;
}
export function Messaggi({ navigation }: NativeStackScreenProps<Rotte, "Messaggi">) {
  return <ChatCon navigation={navigation} />;
}

const stili = StyleSheet.create({
  pagina: { flex: 1, backgroundColor: colori.sfondo },
  contenuto: { flex: 1 },
  nascosta: { display: "none" },
  dock: { flexDirection: "row", flexWrap: "wrap", /* con il testo molto grande le voci vanno a capo, intere */ borderTopWidth: 1, borderColor: colori.bordo, backgroundColor: colori.sfondo },
  voce: { flexGrow: 1, paddingHorizontal: spazio.s, minHeight: bersaglioMinimo + spazio.s, alignItems: "center", justifyContent: "center", borderTopWidth: 3, borderTopColor: "transparent" },
  scelta: { borderTopColor: colori.accento },
  testo: { color: colori.testo, fontSize: testoBase },
  testoScelto: { color: colori.accento, fontWeight: "700" },
});
