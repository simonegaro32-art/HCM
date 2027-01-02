import { Linking, ScrollView, StyleSheet } from "react-native";

import { Text } from "../componenti/Testo";
import { MSG_BLOCCO_SCHERMO, MSG_BLOCCO_SCHERMO_TITOLO } from "../auth/wipe-pura";
import { useAzioniSessione, useStatoApp } from "../stato";
import { colori, spazio, testoBase } from "../tema";
import { Pulsante } from "./Accesso";

/** DEC-45: senza blocco schermo l'app non apre l'area dati. Spiega come impostarlo. */
export function BloccoSchermo() {
  const stato = useStatoApp();
  const { gestore } = useAzioniSessione();
  if (stato.fase !== "blocco_schermo") return null;
  return (
    <ScrollView contentContainerStyle={stili.pagina}>
      <Text accessibilityRole="header" style={stili.titolo}>
        {MSG_BLOCCO_SCHERMO_TITOLO}
      </Text>
      <Text style={stili.testo}>{MSG_BLOCCO_SCHERMO}</Text>
      {stato.errore !== null && (
        <Text accessibilityLiveRegion="polite" style={stili.errore}>
          Errore: {stato.errore}
        </Text>
      )}
      <Pulsante titolo="Aprire le impostazioni" secondario onPress={() => void Linking.openSettings()} />
      <Pulsante titolo="Ho impostato il blocco schermo" onPress={() => void gestore.riprovaBloccoSchermo()} />
    </ScrollView>
  );
}

const stili = StyleSheet.create({
  pagina: { backgroundColor: colori.sfondo, flexGrow: 1, gap: spazio.m, padding: spazio.m },
  titolo: { color: colori.testo, fontSize: 24, fontWeight: "700" },
  testo: { color: colori.testo, fontSize: testoBase },
  errore: { color: colori.errore, fontSize: testoBase, fontWeight: "700" },
});
