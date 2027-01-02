import { DefaultTheme, NavigationContainer, type Theme } from "@react-navigation/native";
import { createNativeStackNavigator } from "@react-navigation/native-stack";
import { StatusBar } from "expo-status-bar";
import { SafeAreaProvider } from "react-native-safe-area-context";

import { titoloDi } from "./src/messaggi/messaggi-pura";
import type { Rotte, RotteAccesso } from "./src/rotte";
import { Accesso, Attesa } from "./src/schermate/Accesso";
import { Annunci, Annuncio } from "./src/schermate/Annunci";
import { Ricerca } from "./src/schermate/Ricerca";
import { Avvisi, Campanella } from "./src/schermate/Avvisi";
import { BloccoSchermo } from "./src/schermate/BloccoSchermo";
import { Coda } from "./src/schermate/Coda";
import { Conversazione } from "./src/schermate/Chat";
import { Indirizzo } from "./src/schermate/Indirizzo";
import { IntestazioneAzienda } from "./src/schermate/IntestazioneAzienda";
import { Messaggi, Principale } from "./src/schermate/Principale";
import { Segnala } from "./src/schermate/Segnala";
import { Visita } from "./src/schermate/Visita";
import { Wipe } from "./src/schermate/Wipe";
import { FornitoreStato, useStatoApp } from "./src/stato";
import { carattere, colori } from "./src/tema";

const Stack = createNativeStackNavigator<Rotte & RotteAccesso>();

const normale = { fontFamily: carattere, fontWeight: "400" } as const;
const forte = { fontFamily: carattere, fontWeight: "700" } as const;
/** Titoli e frecce in alto: stesso carattere e stessi colori delle schermate. */
const tema: Theme = {
  ...DefaultTheme,
  colors: { ...DefaultTheme.colors, primary: colori.accento, background: colori.sfondo, card: colori.sfondo, text: colori.testo, border: colori.bordo },
  fonts: { regular: normale, medium: normale, bold: forte, heavy: forte },
};

/** Le schermate di lavoro esistono solo con una sessione presente: senza, c'è solo l'Accesso. */
function Navigazione() {
  const stato = useStatoApp();
  return (
    <Stack.Navigator>
      {stato.fase === "pronta" ? (
        <>
          <Stack.Screen name="Principale" component={Principale} options={({ navigation }) => ({ title: "HCM", headerTitle: () => <IntestazioneAzienda />, headerRight: () => <Campanella apri={() => navigation.navigate("Avvisi")} /> })} />
          <Stack.Screen name="Coda" component={Coda} options={{ title: "Registrazioni", headerRight: () => <IntestazioneAzienda /> }} />
          <Stack.Screen name="Avvisi" component={Avvisi} options={{ title: "Avvisi" }} />
          <Stack.Screen name="Messaggi" component={Messaggi} options={{ title: "Chat" }} />
          <Stack.Screen name="Conversazione" component={Conversazione} options={({ route }) => ({ title: titoloDi(route.params.con) })} />
          <Stack.Screen name="Ricerca" component={Ricerca} options={{ title: "Cercare nei messaggi" }} />
          <Stack.Screen name="Annunci" component={Annunci} options={{ title: "Annunci della sede" }} />
          <Stack.Screen name="Annuncio" component={Annuncio} options={{ title: "Annuncio" }} />
          <Stack.Screen name="Segnala" component={Segnala} options={{ title: "Segnalare alla sede" }} />
          <Stack.Screen name="Indirizzo" component={Indirizzo} options={{ title: "Correggere l'indirizzo" }} />
          <Stack.Screen name="Visita" component={Visita} options={{ title: "Visita" }} />
        </>
      ) : stato.fase === "accesso" ? (
        <Stack.Screen name="Accesso" component={Accesso} options={{ title: "HCM" }} />
      ) : stato.fase === "wipe" ? (
        <Stack.Screen name="Accesso" component={Wipe} options={{ title: "HCM", headerBackVisible: false }} />
      ) : stato.fase === "blocco_schermo" ? (
        <Stack.Screen name="Accesso" component={BloccoSchermo} options={{ title: "HCM" }} />
      ) : (
        <Stack.Screen name="Accesso" component={Attesa} options={{ title: "HCM" }} />
      )}
    </Stack.Navigator>
  );
}

export default function App() {
  return (
    <SafeAreaProvider>
      <FornitoreStato>
        <NavigationContainer theme={tema}>
          <Navigazione />
        </NavigationContainer>
        <StatusBar style="auto" />
      </FornitoreStato>
    </SafeAreaProvider>
  );
}
