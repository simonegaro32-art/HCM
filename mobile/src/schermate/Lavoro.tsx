import { useState } from "react";
import { Pressable, StyleSheet, View } from "react-native";

import { Text } from "../componenti/Testo";
import { EVENTO, ferma, type VoceAgenda } from "../agenda/agenda-pura";
import { ora } from "../agenda/date-pura";
import { useAdesso } from "../agenda/usoAgenda";
import { TIPO_CORREZIONE } from "../domicilio/domicilio-pura";
import { azioneDi, codiceDi, comando, type Istantanea, type Segni } from "../lavoro/lavoro-pura";
import { useLavoro } from "../lavoro/uso";
import { descriviSegnalazione, eSegnalazione } from "../segnala/segnala-pura";
import { quantiAllegati, spiega } from "../file/file-pura";
import { fileDi, TIPO_MESSAGGIO } from "../messaggi/messaggi-pura";
import { bersaglio, type Voce } from "../sync/coda";
import { bersaglioMinimo, colori, raggio, spazio, testoBase } from "../tema";
import { Pulsante } from "./Accesso";

const quante = (n: number, una: string, molte: string) => (n === 1 ? `1 ${una}` : `${n} ${molte}`);

/**
 * Lo stato del lavoro in una riga, in alto (W-APP-010): di quando sono i dati, quante registrazioni aspettano la rete, quante la sede
 * non ha accettato. Se è tutto a posto non c'è niente da leggere, quindi non compare.
 */
export function BarraLavoro({ apri }: { apri: () => void }) {
  const { lavoro, s } = useLavoro();
  useAdesso();
  const rete = s.problema === "rete" ? (s.agenda !== null && lavoro.visibilita() !== "nulla" ? `Senza rete: dati delle ${ora(s.agenda.alle, lavoro.fuso())}.` : "Senza rete.") : null;
  const attesa = s.inAttesa.length > 0 ? `${quante(s.inAttesa.length, "registrazione", "registrazioni")} in attesa di invio.` : null;
  const daControllare = s.daControllare.length + s.daVerificare.length;
  const respinte = daControllare > 0 ? `${quante(daControllare, "registrazione", "registrazioni")} da controllare.` : null;
  const testo = [rete, attesa, respinte].filter((x) => x !== null).join(" ");
  if (testo === "") return null;
  if (attesa === null && respinte === null) {
    return (
      <View style={stili.barra}>
        <Text style={stili.testo} accessibilityLiveRegion="polite">
          {testo}
        </Text>
      </View>
    );
  }
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={`${testo} Vedere le registrazioni`} onPress={apri} style={({ pressed }) => [stili.barra, pressed && stili.premuta]}>
      <Text style={respinte !== null ? stili.avviso : stili.testo} accessibilityLiveRegion="polite">
        {testo}
      </Text>
      <Text style={stili.accento}>Vedere</Text>
    </Pressable>
  );
}

/** I segni di una visita: da non cominciare, modificata dalla sede, in attesa di invio, registrazione non accettata. Sempre a parole. */
export function Segno({ v }: { v: Segni & Pick<VoceAgenda, "modified" | "execution_state" | "assignment_execution_state"> }) {
  const testi = [ferma(v) !== null && "Non cominciare: chiama la sede", v.modified && "Modificata dalla sede", v.inAttesa > 0 && "In attesa di invio", v.daControllare.length > 0 && "Registrazione non accettata"].filter((x): x is string => x !== false);
  if (testi.length === 0) return null;
  return (
    <View style={stili.segni}>
      {testi.map((t) => (
        <Text key={t} style={stili.segno}>
          {t}
        </Text>
      ))}
    </View>
  );
}

/** Che cosa era stato registrato, a parole. Il nome del paziente c'è solo se la visita è ancora fra quelle leggibili. */
export function descrivi(s: Istantanea, voce: Voce, fuso: string, conNomi: boolean): string {
  const c = comando(voce);
  const alle = c === null ? "" : ` alle ${ora(c.occurred_at, fuso)}`;
  const id = bersaglio(voce);
  const azione = azioneDi(voce);
  if (azione !== undefined) {
    const chi = conNomi && id !== null ? s.visite.get(id)?.dati.patient_name : null;
    return `${EVENTO[azione]}${alle}${chi ? `, ${chi}` : ""}`;
  }
  const file = fileDi(c?.payload).length;
  if (voce.tipo === TIPO_MESSAGGIO) return `Messaggio all'ufficio${alle}${conNomi && c?.payload["body"] ? `: «${c.payload["body"].slice(0, 80)}${c.payload["body"].length > 80 ? "…" : ""}»` : ""}${file > 0 ? `, ${quantiAllegati(file)}` : ""}`;
  if (eSegnalazione(voce.tipo)) return descriviSegnalazione(voce.tipo, c?.payload, alle);
  if (voce.tipo === TIPO_CORREZIONE) {
    const chi = conNomi && id !== null ? s.visite.get(id)?.dati.patient_name : null;
    return `Indirizzo corretto proposto${alle}${chi ? `, ${chi}` : ""}`;
  }
  const item = c?.payload["item_id"];
  const nome = conNomi ? s.checklist?.dati.checklists.flatMap((k) => k.items).find((i) => i.item_id === item)?.label : undefined;
  if (item !== undefined) return `Checklist${alle}: ${c?.payload["status"] === "disponibile" ? "ce l'ho" : "manca"}${nome ? `, ${nome}` : ""}`;
  return `Registrazione di prova${alle}`;
}

/** Una registrazione che la sede non ha accettato: perché, che cosa succede adesso, e il modo di toglierla dopo averla letta. */
export function Respinta({ voce, conNomi }: { voce: Voce; conNomi: boolean }) {
  const { lavoro, s } = useLavoro();
  // «conflitto»: la sede ne ha una copia da controllare. «rifiutato»: non ce l'ha.
  const [errore, setErrore] = useState(false);
  const inSede = voce.motivo?.startsWith("conflitto") === true;
  return (
    <View style={stili.respinta}>
      <Text style={stili.avviso}>Non accettata: {descrivi(s, voce, lavoro.fuso(), conNomi)}</Text>
      <Text style={stili.testo}>
        {spiega(codiceDi(voce))} {inSede ? "La sede l'ha ricevuta e la controlla." : "La sede non ce l'ha: se è importante, chiamala."}
      </Text>
      <Pulsante secondario titolo="Ho capito" onPress={() => void lavoro.hoCapito(voce.id).then(() => setErrore(false), () => setErrore(true))} />
      {errore && (
        <Text style={stili.avviso} accessibilityLiveRegion="polite">
          Non riesco a toglierla dal telefono. Riprova.
        </Text>
      )}
    </View>
  );
}

const stili = StyleSheet.create({
  barra: { flexDirection: "row", alignItems: "center", gap: spazio.s, minHeight: bersaglioMinimo, paddingHorizontal: spazio.m, paddingVertical: spazio.s, borderBottomWidth: 1, borderColor: colori.bordo, backgroundColor: colori.sfondo },
  premuta: { opacity: 0.7 },
  testo: { flexShrink: 1, flexGrow: 1, color: colori.testo, fontSize: testoBase },
  avviso: { flexShrink: 1, flexGrow: 1, color: colori.attenzione, fontSize: testoBase, fontWeight: "700" },
  accento: { color: colori.accento, fontSize: testoBase, fontWeight: "700" },
  segni: { flexDirection: "row", flexWrap: "wrap", gap: spazio.s, marginTop: 4 },
  segno: { color: colori.attenzione, borderColor: colori.attenzione, borderWidth: 1, borderRadius: raggio, paddingHorizontal: spazio.s, paddingVertical: 2, fontSize: testoBase, fontWeight: "700" },
  respinta: { gap: spazio.s, borderWidth: 1, borderColor: colori.attenzione, borderRadius: raggio, padding: spazio.m },
});
