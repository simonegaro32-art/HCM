import type { NativeStackScreenProps } from "@react-navigation/native-stack";
import { useNetworkState } from "expo-network";
import { useCallback, useEffect, useState } from "react";
import { Button, StyleSheet, Text, View } from "react-native";

import type { Rotte } from "../rotte";
import { useStatoApp } from "../stato";
import { trasportoNonDisponibile } from "../sync/trasporto";

export function Home({ navigation }: NativeStackScreenProps<Rotte, "Home">) {
  const stato = useStatoApp();
  const rete = useNetworkState();
  const [pendenti, setPendenti] = useState(0);
  const [messaggio, setMessaggio] = useState("");

  const aggiorna = useCallback(async () => {
    if (stato.fase === "pronta") setPendenti((await stato.coda.pendenti()).length);
  }, [stato]);

  useEffect(() => {
    void aggiorna();
  }, [aggiorna]);

  if (stato.fase === "avvio") return <Text style={stili.testo}>Apertura del database cifrato…</Text>;
  if (stato.fase === "errore") return <Text style={stili.errore}>Database non disponibile: {stato.messaggio}</Text>;

  return (
    <View style={stili.pagina}>
      <Text style={stili.testo}>Database locale cifrato (SQLCipher {stato.versioneCifratura})</Text>
      <Text style={stili.testo}>Rete: {rete.isInternetReachable ? "disponibile" : "assente o sconosciuta"}</Text>
      <Text style={stili.testo}>Operazioni in attesa di invio: {pendenti}</Text>
      <Button
        title="Registra evento di prova"
        onPress={async () => {
          await stato.coda.accoda("prova", { nota: "evento sintetico di prova" });
          await aggiorna();
        }}
      />
      <Button
        title="Sincronizza"
        onPress={async () => {
          const esito = await stato.coda.sincronizza(trasportoNonDisponibile);
          setMessaggio(esito.erroreRete ? "Server non raggiungibile: le operazioni restano in coda." : `Confermate: ${esito.confermate}`);
          await aggiorna();
        }}
      />
      <Button title="Vedi la coda" onPress={() => navigation.navigate("Coda")} />
      {messaggio !== "" && <Text style={stili.testo}>{messaggio}</Text>}
    </View>
  );
}

const stili = StyleSheet.create({
  pagina: { flex: 1, gap: 12, padding: 16 },
  testo: { fontSize: 16 },
  errore: { color: "#b00020", fontSize: 16, padding: 16 },
});
