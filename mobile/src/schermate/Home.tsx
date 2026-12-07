import type { NativeStackScreenProps } from "@react-navigation/native-stack";
import { useNetworkState } from "expo-network";
import { useCallback, useEffect, useState } from "react";
import { Button, StyleSheet, Text, View } from "react-native";

import type { Rotte } from "../rotte";
import { useAzioniSessione, useStatoApp } from "../stato";
import { testoTitolo } from "../auth/titolo-offline-pura";
import { trasportoNonDisponibile } from "../sync/trasporto";

export function Home({ navigation }: NativeStackScreenProps<Rotte, "Home">) {
  const stato = useStatoApp();
  const { gestore, biometriaDisponibile } = useAzioniSessione();
  const rete = useNetworkState();
  const [pendenti, setPendenti] = useState(0);
  const [messaggio, setMessaggio] = useState("");

  const aggiorna = useCallback(async () => {
    if (stato.fase === "pronta") setPendenti((await stato.coda.pendenti()).length);
  }, [stato]);

  useEffect(() => {
    void aggiorna();
  }, [aggiorna]);

  // La scadenza passa col tempo: si rilegge lo stato del titolo ogni 30 secondi.
  const [, setTic] = useState(0);
  useEffect(() => {
    const id = setInterval(() => setTic((n) => n + 1), 30_000);
    return () => clearInterval(id);
  }, []);

  if (stato.fase !== "pronta") return null; // Home esiste solo con la sessione pronta (App.tsx)

  return (
    <View style={stili.pagina}>
      {!stato.verificata && (
        <>
          <Text style={stili.avviso}>
            Avviso: sessione presente ma non verificata. Il server non è raggiungibile: le operazioni restano salvate sul telefono.
          </Text>
          <Button title="Riprovare la verifica" onPress={() => void gestore.verifica()} />
        </>
      )}
      <Text style={stili.testo}>Database locale cifrato (SQLCipher {stato.versioneCifratura})</Text>
      <Text style={stili.testo}>{testoTitolo(gestore.titolo)}</Text>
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
      {biometriaDisponibile && (
        <Button
          title={stato.biometriaAttiva ? "Disattivare lo sblocco biometrico" : "Attivare lo sblocco biometrico"}
          onPress={async () => {
            if (stato.biometriaAttiva) await gestore.disattivaBiometria();
            else if (!(await gestore.attivaBiometria())) setMessaggio("Sblocco biometrico non attivato.");
          }}
        />
      )}
      <Button
        title="Uscire dall'account"
        onPress={async () => {
          const esito = await gestore.esci();
          if (!esito.ok) setMessaggio(esito.messaggio);
        }}
      />
      {messaggio !== "" && <Text style={stili.testo}>{messaggio}</Text>}
    </View>
  );
}

const stili = StyleSheet.create({
  pagina: { flex: 1, gap: 12, padding: 16 },
  testo: { fontSize: 16 },
  avviso: { color: "#7a4b00", fontSize: 16, fontWeight: "700" },
  errore: { color: "#b00020", fontSize: 16, padding: 16 },
});
