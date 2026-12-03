import { NavigationContainer } from "@react-navigation/native";
import { createNativeStackNavigator } from "@react-navigation/native-stack";
import { StatusBar } from "expo-status-bar";
import { SafeAreaProvider } from "react-native-safe-area-context";

import type { Rotte } from "./src/rotte";
import { Coda } from "./src/schermate/Coda";
import { Home } from "./src/schermate/Home";
import { FornitoreStato } from "./src/stato";

const Stack = createNativeStackNavigator<Rotte>();

export default function App() {
  return (
    <SafeAreaProvider>
      <FornitoreStato>
        <NavigationContainer>
          <Stack.Navigator>
            <Stack.Screen name="Home" component={Home} options={{ title: "HCM" }} />
            <Stack.Screen name="Coda" component={Coda} options={{ title: "Coda di invio" }} />
          </Stack.Navigator>
        </NavigationContainer>
        <StatusBar style="auto" />
      </FornitoreStato>
    </SafeAreaProvider>
  );
}
