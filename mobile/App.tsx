import { NavigationContainer } from "@react-navigation/native";
import { createNativeStackNavigator } from "@react-navigation/native-stack";
import { StatusBar } from "expo-status-bar";
import { SafeAreaProvider } from "react-native-safe-area-context";

import type { Rotte, RotteAccesso } from "./src/rotte";
import { Accesso, Attesa } from "./src/schermate/Accesso";
import { Coda } from "./src/schermate/Coda";
import { Home } from "./src/schermate/Home";
import { FornitoreStato, useStatoApp } from "./src/stato";

const Stack = createNativeStackNavigator<Rotte & RotteAccesso>();

/** Le schermate di lavoro esistono solo con una sessione presente: senza, c'è solo l'Accesso. */
function Navigazione() {
  const stato = useStatoApp();
  return (
    <Stack.Navigator>
      {stato.fase === "pronta" ? (
        <>
          <Stack.Screen name="Home" component={Home} options={{ title: "HCM" }} />
          <Stack.Screen name="Coda" component={Coda} options={{ title: "Coda di invio" }} />
        </>
      ) : stato.fase === "accesso" ? (
        <Stack.Screen name="Accesso" component={Accesso} options={{ title: "HCM" }} />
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
