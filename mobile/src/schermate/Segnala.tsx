import type { NativeStackScreenProps } from "@react-navigation/native-stack";
import { useRef, useState } from "react";
import { Pressable, ScrollView, StyleSheet, View } from "react-native";

import { Text, TextInput } from "../componenti/Testo";
import { NOTA_MASSIMA, orario, testoRespinta } from "../agenda/agenda-pura";
import { ora } from "../agenda/date-pura";
import { useAdesso } from "../agenda/usoAgenda";
import { testoNegato } from "../auth/porta-offline-pura";
import { esitoVoce, NonPossibile, testoNonPossibile } from "../lavoro/lavoro-pura";
import { useLavoro } from "../lavoro/uso";
import { turnoDiAdesso } from "../profilo/profilo-pura";
import type { Rotte } from "../rotte";
import { CATEGORIE, MOTIVI_FINE, testoSegnalata, type Categoria, type MotivoFine } from "../segnala/segnala-pura";
import { AzioneNegata } from "../sync/coda";
import { bersaglioMinimo, colori, raggio, spazio, testoBase } from "../tema";
import { Pulsante } from "./Accesso";

const ATTESA_RISPOSTA_MS = 4_000;

/**
 * Segnalare alla sede un imprevisto (W-APP-007) o la fine anticipata del turno (W-STA-012), anche senza rete. Non parte nessuna
 * telefonata e nessuna visita cambia: lo si dice prima della conferma.
 */
export function Segnala({ route, navigation }: NativeStackScreenProps<Rotte, "Segnala">) {
  const { tipo, visita } = route.params;
  const { lavoro, s } = useLavoro();
  useAdesso();
  const [scelta, setScelta] = useState<string | undefined>(undefined);
  const [nota, setNota] = useState("");
  const [invio, setInvio] = useState(false);
  const [errore, setErrore] = useState<string | null>(null);
  const [fatta, setFatta] = useState<{ voce: string; attesa: boolean } | null>(null);
  const inCorso = useRef(false);

  const fine = tipo === "fine_turno";
  const voci: [string, string][] = Object.entries(fine ? MOTIVI_FINE : CATEGORIE);
  const turno = fine && s.turni !== null ? turnoDiAdesso(s.turni.dati, lavoro.adesso()) : null;
  const v = visita !== undefined && lavoro.visibilita() === "tutto" ? s.visite.get(visita)?.dati : undefined;

  async function conferma() {
    if (scelta === undefined) return setErrore(fine ? "Scegli il motivo." : "Scegli che cosa succede.");
    if (inCorso.current) return;
    inCorso.current = true;
    setInvio(true);
    setErrore(null);
    try {
      const voce = await lavoro.segnala(fine ? { tipo: "fine_turno", motivo: scelta as MotivoFine, nota } : { tipo: "imprevisto", categoria: scelta as Categoria, nota, visita });
      setFatta({ voce, attesa: false });
      void Promise.race([lavoro.invia(), new Promise((ok) => setTimeout(ok, ATTESA_RISPOSTA_MS))]).then(() => setFatta((f) => (f?.voce === voce ? { ...f, attesa: true } : f)));
    } catch (e) {
      setErrore(e instanceof NonPossibile ? testoNonPossibile(e) : e instanceof AzioneNegata ? testoNegato(e.motivo) : "Non riesco a salvare la segnalazione sul telefono. Riprova.");
    }
    inCorso.current = false;
    setInvio(false);
  }

  if (fatta !== null) {
    const esito = esitoVoce(s, fatta.voce);
    // «ricevuta» solo se la sede l'ha detto: se il telefono non ritrova la voce non è una prova
    const come = esito.tipo === "inviata" && !s.inviate.some((i) => i.voce.id === fatta.voce) ? ({ tipo: "in_attesa" } as const) : esito;
    return (
      <ScrollView contentContainerStyle={stili.pagina}>
        <Text style={come.tipo === "respinta" ? stili.errore : stili.fatto} accessibilityLiveRegion="polite">
          {come.tipo === "respinta" ? `La sede non ha accettato la segnalazione. ${testoRespinta(come.codice)} Se è importante, chiamala.` : testoSegnalata(tipo, come.tipo === "inviata" ? "inviata" : fatta.attesa ? "in_attesa" : "in_corso")}
        </Text>
        {fine && come.tipo !== "respinta" && <Text style={stili.testo}>Le visite che restano sono ancora nella tua agenda finché la sede non le cambia. Se una è vicina, chiama la sede.</Text>}
        <Pulsante titolo="Tornare indietro" onPress={() => navigation.goBack()} />
      </ScrollView>
    );
  }

  return (
    <ScrollView contentContainerStyle={stili.pagina} keyboardShouldPersistTaps="handled">
      <Text style={stili.titolo} accessibilityRole="header">
        {fine ? "Finire il turno prima" : "Che cosa succede?"}
      </Text>
      {fine && <Text style={stili.testo}>{turno === null ? "Vale da adesso." : `Vale da adesso: il turno finiva alle ${ora(turno.fine, turno.timezone)}.`} La sede riceve un avviso e decide che cosa fare delle visite che restano. Dal telefono non si può annullare.</Text>}
      {v !== undefined && <Text style={stili.testo}>Per la visita delle {orario(v)}.</Text>}
      {fine && <Text style={stili.nome}>Perché?</Text>}
      <View accessibilityRole="radiogroup" style={stili.gruppo}>
        {voci.map(([valore, testo]) => (
          <Pressable key={valore} accessibilityRole="radio" accessibilityState={{ checked: valore === scelta }} onPress={() => { setScelta(valore); setErrore(null); }} style={[stili.voce, valore === scelta && stili.scelta]}>
            <Text style={[stili.testo, valore === scelta && stili.sulAccento]}>
              {valore === scelta ? "✓ " : ""}
              {testo}
            </Text>
          </Pressable>
        ))}
      </View>
      <Text style={stili.nome}>Nota per la sede (facoltativa)</Text>
      <TextInput accessibilityLabel="Nota per la sede" style={stili.nota} value={nota} onChangeText={setNota} multiline maxLength={NOTA_MASSIMA} />
      <Text style={stili.testo}>Non scrivere informazioni sulla salute.</Text>
      {!fine && <Text style={stili.testo}>La sede riceve un avviso. Le visite non cambiano da sole e non parte nessuna telefonata: se è urgente, chiama.</Text>}
      {errore !== null && (
        <Text style={stili.errore} accessibilityLiveRegion="polite">
          {errore}
        </Text>
      )}
      <Pulsante titolo={invio ? "Salvataggio in corso…" : fine ? "Confermare la fine del turno" : "Inviare la segnalazione"} disabilitato={invio} onPress={() => void conferma()} />
      <Pulsante titolo="Tornare indietro" secondario disabilitato={invio} onPress={() => navigation.goBack()} />
    </ScrollView>
  );
}

const stili = StyleSheet.create({
  pagina: { flexGrow: 1, gap: spazio.m, padding: spazio.m, backgroundColor: colori.sfondo },
  gruppo: { gap: spazio.s },
  titolo: { color: colori.testo, fontSize: 24, fontWeight: "700" },
  nome: { color: colori.testo, fontSize: testoBase, fontWeight: "700" },
  testo: { color: colori.testo, fontSize: testoBase },
  sulAccento: { color: colori.sulAccento, fontWeight: "700" },
  fatto: { color: colori.accento, fontSize: testoBase, fontWeight: "700" },
  errore: { color: colori.errore, fontSize: testoBase, fontWeight: "700" },
  voce: { minHeight: bersaglioMinimo, justifyContent: "center", paddingHorizontal: spazio.m, borderWidth: 1, borderColor: colori.bordo, borderRadius: raggio },
  scelta: { backgroundColor: colori.accento, borderColor: colori.accento },
  nota: { borderWidth: 1, borderColor: colori.bordo, borderRadius: raggio, color: colori.testo, fontSize: testoBase, minHeight: 96, padding: spazio.m, textAlignVertical: "top" },
});
