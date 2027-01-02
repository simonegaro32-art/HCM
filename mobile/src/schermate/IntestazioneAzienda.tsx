import { Image, StyleSheet, View } from "react-native";

import { Text } from "../componenti/Testo";
import { sorgenteLogo } from "../marchio/marchio-pura";
import { useStatoApp } from "../stato";
import { colori, spazio, testoBase } from "../tema";

/**
 * Logo e nome dell'azienda nell'intestazione (W-CFG-005). Dimensione fissa e contenuta, nessun colore per azienda.
 * Senza logo (o con un logo che non si legge) compare solo il nome; senza nulla da mostrare, il nome del prodotto.
 */
export function IntestazioneAzienda() {
  const stato = useStatoApp();
  const marchio = stato.fase === "pronta" ? stato.marchio : null;
  const logo = sorgenteLogo(marchio);
  const nome = marchio?.nome ?? "HCM";
  return (
    <View style={stili.riga} accessible accessibilityRole="header" accessibilityLabel={nome}>
      {logo !== null && <Image source={{ uri: logo }} style={stili.logo} resizeMode="contain" accessible={false} testID="logo-azienda" />}
      <Text style={stili.nome} numberOfLines={2}>
        {nome}
      </Text>
    </View>
  );
}

const stili = StyleSheet.create({
  riga: { flexDirection: "row", alignItems: "center", gap: spazio.s, flexShrink: 1 },
  // Fisso: 40 dp di altezza, larghezza massima 96 dp. Fondo bianco: un PNG trasparente resta leggibile.
  logo: { height: 40, width: 96, backgroundColor: "#ffffff" },
  nome: { color: colori.testo, fontSize: testoBase, fontWeight: "700", flexShrink: 1 },
});
