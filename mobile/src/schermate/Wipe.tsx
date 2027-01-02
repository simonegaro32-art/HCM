import { ScrollView, StyleSheet } from "react-native";

import { Text } from "../componenti/Testo";
import { testoPendentiWipe, testoWipe, titoloWipe } from "../auth/wipe-pura";
import { useAzioniSessione, useStatoApp } from "../stato";
import { colori, spazio, testoBase } from "../tema";
import { Pulsante } from "./Accesso";

/** Cancellazione remota (DEC-43/44): nessun dato di lavoro, solo lo stato e l'unico passo utile. */
export function Wipe() {
  const stato = useStatoApp();
  const { gestore } = useAzioniSessione();
  if (stato.fase !== "wipe") return null;
  const v = stato.vista;
  const rischio = v.passo === "concluso" || v.passo === "conferma" ? testoPendentiWipe(v.pendenti) : null;
  return (
    <ScrollView contentContainerStyle={stili.pagina}>
      <Text accessibilityRole="header" style={stili.titolo}>
        {titoloWipe(v)}
      </Text>
      <Text accessibilityLiveRegion="polite" style={v.passo === "riprova" ? stili.errore : stili.testo}>
        {v.passo === "riprova" ? "Errore: " : ""}
        {testoWipe(v)}
      </Text>
      {rischio !== null && <Text style={stili.avviso}>Avviso: {rischio}</Text>}
      {v.passo === "concluso" && (
        <Text style={stili.testo}>I tuoi dati personali e i dati sul server non sono stati toccati.</Text>
      )}
      {v.passo === "riprova" && <Pulsante titolo="Riprovare" onPress={() => void gestore.riprovaWipe()} />}
      {v.passo === "concluso" && <Pulsante titolo="Andare all'accesso" onPress={() => gestore.chiudiWipe()} />}
    </ScrollView>
  );
}

const stili = StyleSheet.create({
  pagina: { backgroundColor: colori.sfondo, flexGrow: 1, gap: spazio.m, padding: spazio.m },
  titolo: { color: colori.testo, fontSize: 24, fontWeight: "700" },
  testo: { color: colori.testo, fontSize: testoBase },
  avviso: { color: colori.attenzione, fontSize: testoBase, fontWeight: "700" },
  errore: { color: colori.errore, fontSize: testoBase, fontWeight: "700" },
});
