import type { NativeStackScreenProps } from "@react-navigation/native-stack";
import { useState } from "react";
import { Pressable, RefreshControl, ScrollView, StyleSheet, View } from "react-native";

import { Text } from "../componenti/Testo";
import { useAdesso } from "../agenda/usoAgenda";
import { ora } from "../agenda/date-pura";
import { arrivato, perQuando, testoArgomento, testoBanda, testoGravita, testoNovita, titoloAvviso, type Avviso } from "../avvisi/avvisi-pura";
import { annunciNuovi, arrivatePrima, avvisiVisti, chatDaLeggere } from "../lavoro/lavoro-pura";
import { useLavoro } from "../lavoro/uso";
import { turnoAdesso } from "../profilo/profilo-pura";
import type { Rotte } from "../rotte";
import { bersaglioMinimo, colori, raggio, spazio, testoBase } from "../tema";
import { Pulsante } from "./Accesso";

const daLeggere = (n: number) => (n === 1 ? "1 da leggere" : `${n} da leggere`);

/** Il pulsante in alto con il numero di avvisi da leggere (UI-APP-13). Con il lavoro senza rete non valido il numero non si mostra. */
export function Campanella({ apri }: { apri: () => void }) {
  const { lavoro, s } = useLavoro();
  useAdesso();
  const n = lavoro.visibilita() === "tutto" ? avvisiVisti(s).filter((a) => !a.read).length : 0;
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={n > 0 ? `Avvisi, ${daLeggere(n)}` : "Avvisi"} onPress={apri} style={({ pressed }) => [stili.campanella, pressed && stili.premuta]}>
      <Text style={stili.accento}>Avvisi{n > 0 ? ` (${n})` : ""}</Text>
    </Pressable>
  );
}

/** Una novità mentre si usa l'app, solo in turno (REQ-APP-008): che cosa è cambiato e dove leggerlo. Mai nomi di pazienti. */
export function BandaAvvisi({ apri }: { apri: () => void }) {
  const { lavoro, s } = useLavoro();
  useAdesso();
  if (s.avvisi === null || lavoro.visibilita() !== "tutto") return null;
  const testo = testoBanda(avvisiVisti(s), turnoAdesso(s.avvisi.dati, s.turni?.dati ?? null, lavoro.adesso()).turno);
  return testo === null ? null : <Banda testo={testo} azione="Leggere gli avvisi" apri={apri} />;
}

/** Messaggi e annunci da leggere, solo in turno (W-CHT-013, W-CHT-015). Resta ferma in alto e non chiede niente: si legge quando si può. */
export function BandaMessaggi({ apri }: { apri: () => void }) {
  const { lavoro, s } = useLavoro();
  useAdesso();
  if (s.avvisi === null || lavoro.visibilita() !== "tutto") return null;
  const { dati } = s.avvisi;
  const adesso = lavoro.adesso();
  const { turno, da } = turnoAdesso(dati, s.turni?.dati ?? null, adesso);
  const testo = testoNovita(chatDaLeggere(s), annunciNuovi(s, adesso), arrivatePrima(s, da, adesso), turno);
  return testo === null ? null : <Banda testo={testo} azione="Aprire la chat" apri={apri} />;
}

function Banda({ testo, azione, apri }: { testo: string; azione: string; apri: () => void }) {
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={`${testo} ${azione}`} onPress={apri} style={({ pressed }) => [stili.banda, pressed && stili.premuta]}>
      <Text style={stili.avviso} accessibilityLiveRegion="polite">
        {testo}
      </Text>
      <Text style={stili.accento}>Leggere</Text>
    </Pressable>
  );
}

/**
 * Il centro avvisi dell'operatore (W-APP-008): prima quelli urgenti da leggere. Senza rete si rivedono quelli già arrivati e il segno
 * di lettura si dice alla sede quando torna. Toccando un avviso si apre la visita, se è ancora sua.
 */
export function Avvisi({ navigation }: NativeStackScreenProps<Rotte, "Avvisi">) {
  const { lavoro, s } = useLavoro();
  useAdesso();
  const adesso = lavoro.adesso();
  const [tira, setTira] = useState(false);
  const letti = s.avvisi;
  const visibile = lavoro.visibilita() === "tutto";
  const avvisi = visibile ? avvisiVisti(s) : [];
  return (
    <ScrollView
      contentContainerStyle={stili.pagina}
      refreshControl={
        <RefreshControl
          refreshing={tira}
          onRefresh={() => {
            setTira(true);
            void lavoro.giro().finally(() => setTira(false));
          }}
        />
      }
    >
      {!visibile && <Text style={stili.avviso}>Il lavoro senza rete non è più valido: collegati a internet per rivedere gli avvisi.</Text>}
      {visibile && letti !== null && s.problemaAvvisi !== null && <Text style={stili.avviso}>{s.problemaAvvisi === "rete" ? "Senza rete" : "Aggiornamento non riuscito"}: questi avvisi sono delle {ora(letti.alle, lavoro.fuso())}.</Text>}
      {visibile && letti === null && (
        <Text style={s.problemaAvvisi === null ? stili.testo : stili.avviso}>
          {s.problemaAvvisi === null ? "Caricamento degli avvisi…" : s.problemaAvvisi === "rete" ? "Senza rete gli avvisi non si caricano: riprova quando c'è connessione." : s.problemaAvvisi === "negato" ? "Non hai accesso agli avvisi. Chiama la sede." : "Avvisi non disponibili. Riprova più tardi."}
        </Text>
      )}
      {(s.problemaAvvisi === "rete" || s.problemaAvvisi === "errore") && <Pulsante titolo="Riprovare" secondario onPress={() => void lavoro.giro()} />}
      {visibile && letti !== null && avvisi.length === 0 && <Text style={stili.testo}>Nessun avviso negli ultimi 14 giorni.</Text>}
      {visibile && letti?.dati.truncated === true && <Text style={stili.testo}>Sono tanti: qui ci sono i più importanti.</Text>}
      {avvisi.map((a) => (
        <Scheda
          key={a.id}
          a={a}
          adesso={adesso}
          leggi={() => {
            void lavoro.avvisoLetto(a);
            if (a.visit_id !== null) navigation.navigate("Visita", { id: a.visit_id });
          }}
        />
      ))}
    </ScrollView>
  );
}

function Scheda({ a, adesso, leggi }: { a: Avviso; adesso: number; leggi: () => void }) {
  const quando = perQuando(a, adesso);
  const gravita = a.read ? null : testoGravita(a.severity);
  const sopra = [a.read ? "Letto" : "Da leggere", gravita, testoArgomento(a.category)].filter((x) => x !== null).join(" · ");
  const testi = [titoloAvviso(a), quando, a.site_name, `Arrivato: ${arrivato(a, adesso)}`].filter((x): x is string => x !== null);
  const azione = a.visit_id !== null ? "Aprire la visita" : a.read ? null : "Segnare come letto";
  const urgente = !a.read && a.severity === "urgente";
  const dentro = (
    <>
      <Text style={urgente ? stili.avviso : stili.testo}>{sopra}</Text>
      <Text style={a.read ? stili.testo : stili.nome}>{testi[0]}</Text>
      {testi.slice(1).map((t) => (
        <Text key={t} style={stili.testo}>
          {t}
        </Text>
      ))}
      {azione !== null && <Text style={stili.accento}>{azione}</Text>}
    </>
  );
  if (azione === null) return <View style={stili.scheda}>{dentro}</View>;
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={`${sopra}. ${testi.join(". ")}. ${azione}`} onPress={leggi} style={({ pressed }) => [stili.scheda, urgente && stili.urgente, pressed && stili.premuta]}>
      {dentro}
    </Pressable>
  );
}

const stili = StyleSheet.create({
  pagina: { flexGrow: 1, gap: spazio.m, padding: spazio.m, backgroundColor: colori.sfondo },
  campanella: { minHeight: bersaglioMinimo, minWidth: bersaglioMinimo, justifyContent: "center", alignItems: "center", paddingHorizontal: spazio.s },
  banda: { flexDirection: "row", alignItems: "center", gap: spazio.s, minHeight: bersaglioMinimo, paddingHorizontal: spazio.m, paddingVertical: spazio.s, borderBottomWidth: 1, borderColor: colori.attenzione, backgroundColor: colori.sfondo },
  scheda: { gap: 4, minHeight: bersaglioMinimo, padding: spazio.m, borderWidth: 1, borderColor: colori.bordo, borderRadius: raggio },
  urgente: { borderColor: colori.attenzione, borderWidth: 3 },
  premuta: { opacity: 0.7 },
  testo: { color: colori.testo, fontSize: testoBase },
  nome: { color: colori.testo, fontSize: testoBase, fontWeight: "700" },
  avviso: { flexShrink: 1, flexGrow: 1, color: colori.attenzione, fontSize: testoBase, fontWeight: "700" },
  accento: { color: colori.accento, fontSize: testoBase, fontWeight: "700" },
});
