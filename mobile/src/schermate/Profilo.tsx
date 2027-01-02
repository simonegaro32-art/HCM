import { useNetworkState } from "expo-network";
import { useCallback, useState } from "react";
import { ScrollView, StyleSheet, View } from "react-native";

import { Text } from "../componenti/Testo";
import { giornoLungo, oggiIn, ora } from "../agenda/date-pura";
import { useAdesso, useRilettura } from "../agenda/usoAgenda";
import { MSG_LAVORO_OFFLINE_NON_VALIDO, MSG_REVOCATO } from "../auth/porta-offline-pura";
import { testoTitolo } from "../auth/titolo-offline-pura";
import { useLavoro } from "../lavoro/uso";
import { assenzeDel, giorniPeriodo, orarioTurno, type Periodo, type Trasferimento, type Turni } from "../profilo/profilo-pura";
import { useAzioniSessione, useStatoApp } from "../stato";
import { colori, spazio, testoBase } from "../tema";
import { Pulsante } from "./Accesso";
import { Scelte } from "./Agenda";

const PERIODI: readonly (readonly [Periodo, string])[] = [["oggi", "Oggi"], ["settimana", "Settimana"], ["mese", "Mese"]];

/**
 * Chi è l'operatore, in quale sede lavora adesso e i suoi turni (W-APP-006), poi il telefono e l'account. Sola lettura: i dati li
 * cambia la sede. Nessun mezzo e nessun conteggio del lavoro svolto.
 */
export function Profilo({ attiva, apriCoda, segnala }: { attiva: boolean; apriCoda: () => void; segnala: (tipo: "imprevisto" | "fine_turno") => void }) {
  const stato = useStatoApp();
  const { gestore, biometriaDisponibile } = useAzioniSessione();
  const { lavoro, s } = useLavoro();
  const rete = useNetworkState();
  const [messaggio, setMessaggio] = useState("");
  const carica = useCallback(() => lavoro.aggiornaProfilo(), [lavoro]);
  useRilettura(attiva, carica);
  useAdesso(); // la scadenza passa col tempo: si rilegge lo stato del titolo ogni 30 secondi

  if (stato.fase !== "pronta") return null; // Profilo esiste solo con la sessione pronta (App.tsx)
  const statoTitolo = gestore.titolo.stato;
  const daVerificare = s.daVerificare.length;

  return (
    <ScrollView contentContainerStyle={stili.pagina}>
      <Persona />
      <Pulsante titolo="Segnalare un imprevisto" secondario onPress={() => segnala("imprevisto")} />
      <Pulsante titolo="Finire il turno prima" secondario onPress={() => segnala("fine_turno")} />
      <Text style={stili.sottotitolo} accessibilityRole="header">
        Telefono e account
      </Text>
      {!stato.verificata && (
        <>
          <Text style={stili.avviso}>
            Avviso: sessione presente ma non verificata. Il server non è raggiungibile: le registrazioni restano salvate sul telefono.
          </Text>
          <Pulsante secondario titolo="Riprovare la verifica" onPress={() => void gestore.verifica()} />
        </>
      )}
      <Text style={stili.testo}>Database locale cifrato (SQLCipher {stato.versioneCifratura})</Text>
      <Text style={stili.testo}>{testoTitolo(gestore.titolo)}</Text>
      <Text style={stili.testo}>Rete: {rete.isInternetReachable ? "disponibile" : "assente o sconosciuta"}</Text>
      <Text style={stili.testo}>Registrazioni in attesa di invio: {s.inAttesa.length}</Text>
      {(daVerificare > 0 || gestore.dispositivoRevocato) && (
        <Text style={stili.avviso}>
          {daVerificare > 0 ? `Registrazioni da verificare: ${daVerificare}. ` : ""}
          {MSG_REVOCATO}
        </Text>
      )}
      {statoTitolo === "revocato" && daVerificare === 0 && !gestore.dispositivoRevocato && (
        <Text style={stili.avviso}>{MSG_LAVORO_OFFLINE_NON_VALIDO}</Text>
      )}
      <Text style={stili.testo}>I dati dei pazienti sul telefono sono cifrati e si tolgono quando esci. L'app non segue la tua posizione.</Text>
      {messaggio !== "" && (
        <Text style={stili.testo} accessibilityLiveRegion="polite">
          {messaggio}
        </Text>
      )}
      <Pulsante secondario titolo="Vedere le registrazioni" onPress={() => apriCoda()} />
      {biometriaDisponibile && (
        <Pulsante
          secondario
          titolo={stato.biometriaAttiva ? "Disattivare lo sblocco biometrico" : "Attivare lo sblocco biometrico"}
          onPress={async () => {
            if (stato.biometriaAttiva) await gestore.disattivaBiometria();
            else if (!(await gestore.attivaBiometria())) setMessaggio("Sblocco biometrico non attivato.");
          }}
        />
      )}
      <Pulsante
        secondario
        titolo="Uscire dall'account"
        onPress={async () => {
          setMessaggio("");
          await lavoro.giro(); // prima di uscire si prova a inviare ciò che resta
          const esito = await gestore.esci();
          if (!esito.ok) setMessaggio(esito.messaggio);
        }}
      />
    </ScrollView>
  );
}

const giornoDi = (iso: string, fuso: string) => giornoLungo(oggiIn(fuso, Date.parse(iso)));
const trasferimento = (t: Trasferimento) => (t.current ? `Lavori nella sede ${t.site_name} fino a ${giornoDi(t.ends_at, t.timezone)}, ore ${ora(t.ends_at, t.timezone)}.` : `Da ${giornoDi(t.starts_at, t.timezone)} a ${giornoDi(t.ends_at, t.timezone)} lavori nella sede ${t.site_name}.`);

function Persona() {
  const { lavoro, s } = useLavoro();
  const [periodo, setPeriodo] = useState<Periodo>("oggi");
  if (lavoro.visibilita() !== "tutto") return <Text style={stili.avviso}>Il lavoro senza rete non è più valido: collegati a internet per rivedere profilo e turni.</Text>;
  const { profilo, turni, problemaProfilo } = s;
  if (profilo === null || turni === null) {
    return (
      <Text style={problemaProfilo === null ? stili.testo : stili.avviso}>
        {problemaProfilo === null ? "Caricamento del profilo…" : problemaProfilo === "rete" ? "Senza rete il profilo non si carica: riprova quando c'è connessione." : problemaProfilo === "negato" ? "Non hai accesso al profilo e ai turni. Chiama la sede." : "Profilo non disponibile. Riprova più tardi."}
      </Text>
    );
  }
  const o = profilo.dati.operator;
  const oggi = oggiIn(turni.dati.timezone, lavoro.adesso());
  return (
    <>
      {problemaProfilo !== null && <Text style={stili.avviso}>{problemaProfilo === "rete" ? "Senza rete" : "Aggiornamento non riuscito"}: questi dati sono di {giornoDi(new Date(Math.min(profilo.alle, turni.alle)).toISOString(), turni.dati.timezone)}, ore {ora(Math.min(profilo.alle, turni.alle), turni.dati.timezone)}.</Text>}
      {o === null ? (
        <Text style={stili.avviso}>Il tuo accesso ({profilo.dati.username}) non è ancora collegato a un operatore. Chiama la sede.</Text>
      ) : (
        <View style={stili.gruppo}>
          <Text style={stili.titolo} accessibilityRole="header">
            {o.first_name} {o.last_name}
          </Text>
          <Text style={stili.testo}>Codice: {o.code}</Text>
          <Text style={stili.testo}>Nome utente: {profilo.dati.username}</Text>
          <Text style={stili.testo}>Qualifiche: {o.qualifications.length > 0 ? o.qualifications.join(", ") : "nessuna"}</Text>
          <Text style={stili.testo}>Sede principale: {o.main_site.name}</Text>
          <Text style={o.current_site.id === o.main_site.id ? stili.testo : stili.nome}>Sede di adesso: {o.current_site.name}</Text>
          {o.transfers.map((t) => (
            <Text key={`${t.site_name}-${t.starts_at}`} style={stili.testo}>
              {trasferimento(t)}
            </Text>
          ))}
          <Text style={stili.testo}>Questi dati li cambia la sede: se qualcosa è sbagliato, chiamala.</Text>
        </View>
      )}
      <Text style={stili.sottotitolo} accessibilityRole="header">
        I tuoi turni
      </Text>
      <Scelte voci={PERIODI} valore={periodo} cambia={setPeriodo} />
      <ElencoTurni turni={turni.dati} giorni={giorniPeriodo(periodo, oggi)} oggi={oggi} />
    </>
  );
}

function ElencoTurni({ turni, giorni, oggi }: { turni: Turni; giorni: string[]; oggi: string }) {
  const pieni = giorni.map((g) => ({ g, turni: turni.items.filter((t) => t.service_date === g), assenze: assenzeDel(turni, g) })).filter((x) => x.turni.length + x.assenze.length > 0);
  if (pieni.length === 0) return <Text style={stili.testo}>{giorni.length === 1 ? "Oggi non hai un turno." : "Nessun turno in questo periodo."}</Text>;
  return (
    <View style={stili.gruppo}>
      {pieni.map((x) => (
        <View key={x.g} style={stili.giorno}>
          <Text style={stili.nome}>
            {x.g === oggi ? "Oggi, " : ""}
            {giornoLungo(x.g)}
          </Text>
          {x.turni.map((t) => (
            <Text key={t.segments[0]?.starts_at ?? t.site_name} style={stili.testo}>
              {orarioTurno(t)}. Sede: {t.site_name}
            </Text>
          ))}
          {x.assenze.map((a) => (
            <Text key={a} style={stili.testo}>
              {a}
            </Text>
          ))}
        </View>
      ))}
    </View>
  );
}

const stili = StyleSheet.create({
  pagina: { gap: spazio.s + 4, padding: spazio.m },
  gruppo: { gap: spazio.s },
  giorno: { gap: 4, borderTopWidth: 1, borderColor: colori.bordo, paddingTop: spazio.s },
  titolo: { color: colori.testo, fontSize: 22, fontWeight: "700" },
  sottotitolo: { color: colori.testo, fontSize: 18, fontWeight: "700", marginTop: spazio.s },
  nome: { color: colori.testo, fontSize: testoBase, fontWeight: "700" },
  testo: { color: colori.testo, fontSize: testoBase },
  avviso: { color: colori.attenzione, fontSize: testoBase, fontWeight: "700" },
});
