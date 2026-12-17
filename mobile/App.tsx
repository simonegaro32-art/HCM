import { NavigationContainer } from "@react-navigation/native";
import { createNativeStackNavigator } from "@react-navigation/native-stack";
import { StatusBar } from "expo-status-bar";
import { SafeAreaProvider } from "react-native-safe-area-context";

import type { Rotte, RotteAccesso } from "./src/rotte";
import { Accesso, Attesa } from "./src/schermate/Accesso";
import { BloccoSchermo } from "./src/schermate/BloccoSchermo";
import { Checklist } from "./src/schermate/Checklist";
import { Coda } from "./src/schermate/Coda";
import { Home } from "./src/schermate/Home";
import { IntestazioneAzienda } from "./src/schermate/IntestazioneAzienda";
import { Wipe } from "./src/schermate/Wipe";
import { FornitoreStato, useStatoApp } from "./src/stato";

const Stack = createNativeStackNavigator<Rotte & RotteAccesso>();

/** Le schermate di lavoro esistono solo con una sessione presente: senza, c'è solo l'Accesso. */
function Navigazione() {
  const stato = useStatoApp();
  return (
    <Stack.Navigator>
      {stato.fase === "pronta" ? (
        <>
          <Stack.Screen name="Home" component={Home} options={{ title: "HCM", headerTitle: () => <IntestazioneAzienda /> }} />
          <Stack.Screen name="Coda" component={Coda} options={{ title: "Coda di invio", headerRight: () => <IntestazioneAzienda /> }} />
          <Stack.Screen name="Checklist" component={Checklist} options={{ title: "Checklist", headerRight: () => <IntestazioneAzienda /> }} />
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
        <NavigationContainer>
          <Navigazione />
        </NavigationContainer>
        <StatusBar style="auto" />
      </FornitoreStato>
    </SafeAreaProvider>
  );
}
