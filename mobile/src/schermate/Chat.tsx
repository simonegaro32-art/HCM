import type { NativeStackScreenProps } from "@react-navigation/native-stack";
import { useIsFocused } from "@react-navigation/native";
import { useCallback, useEffect, useRef, useState, type ComponentRef } from "react";
import { KeyboardAvoidingView, Pressable, RefreshControl, ScrollView, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { Text, TextInput } from "../componenti/Testo";
import { FILE_MASSIMI, spiega, type FileScelto } from "../file/file-pura";
import { ora } from "../agenda/date-pura";
import { useAdesso, useRilettura } from "../agenda/usoAgenda";
import { testoNegato } from "../auth/porta-offline-pura";
import { annunciNuovi, daLeggereCon, messaggiCon, NonPossibile, testoNonPossibile, type Istantanea } from "../lavoro/lavoro-pura";
import { useLavoro } from "../lavoro/uso";
import { chiaveDi, chiLegge, comeParte, conversazioneCon, inBreve, mancano, quandoRiga, TESTO_MASSIMO, testoStato, testoUrgenza, titoloDi, ultimoNumero, urgenzeAperte, type Destinatario, type Riga } from "../messaggi/messaggi-pura";
import type { Rotte } from "../rotte";
import { AzioneNegata } from "../sync/coda";
import { bersaglioMinimo, colori, raggio, spazio, testoBase } from "../tema";
import { Pulsante } from "./Accesso";
import { ElencoFile, FileScelti, ScegliFile } from "./File";

/** Con una conversazione aperta si rilegge più spesso (VALORE PROVVISORIO). */
const RILETTURA_CHAT_MS = 10_000;
const TITOLO_SCADUTO = "Il lavoro senza rete non è più valido: collegati a internet per rivedere i messaggi.";

function Aggiornamento({ s, fuso }: { s: Istantanea; fuso: string }) {
  if (s.problemaChat === null || s.chat === null) return null;
  return <Text style={stili.avviso}>{s.problemaChat === "rete" ? "Senza rete" : "Aggiornamento non riuscito"}: messaggi delle {ora(s.chat.alle, fuso)}.</Text>;
}

/** A chi si può scrivere e che cosa c'è da leggere (UI-APP-08): prima tutto l'ufficio, poi le persone. Nessun numero di telefono. */
export function Chat({ attiva, apri, apriAnnunci, apriRicerca }: { attiva: boolean; apri: (con: Destinatario) => void; apriAnnunci: () => void; apriRicerca: () => void }) {
  const { lavoro, s } = useLavoro();
  useAdesso();
  const [tira, setTira] = useState(false);
  useRilettura(attiva, useCallback(async () => void (await Promise.all([lavoro.aggiornaChat(), lavoro.aggiornaAnnunci()])), [lavoro]));
  const visibile = lavoro.visibilita() === "tutto";
  const chat = visibile ? (s.chat?.dati ?? null) : null;
  const sede = chat?.site ?? null;
  const persone: Destinatario[] = [
    ...(chat?.items ?? []).flatMap((c) => (c.kind === "individuale" && c.office_account_id !== null ? [{ tipo: "individuale" as const, id: c.office_account_id, nome: c.office_name ?? "Ufficio" }] : [])),
    ...(chat?.people ?? []).filter((p) => !chat?.items.some((c) => c.office_account_id === p.account_id)).map((p) => ({ tipo: "individuale" as const, id: p.account_id, nome: p.name })),
  ];
  return (
    <ScrollView
      contentContainerStyle={stili.pagina}
      refreshControl={
        <RefreshControl
          refreshing={tira}
          onRefresh={() => {
            setTira(true);
            void Promise.all([lavoro.giro(), lavoro.aggiornaChat(true), lavoro.aggiornaAnnunci(true)]).finally(() => setTira(false));
          }}
        />
      }
    >
      {!visibile && <Text style={stili.avviso}>{TITOLO_SCADUTO}</Text>}
      {visibile && s.problemaAnnunci !== "negato" && <VoceAnnunci nuovi={annunciNuovi(s, lavoro.adesso())} vecchi={s.problemaAnnunci === "errore" || (s.problemaAnnunci === "rete" && s.problemaChat !== "rete")} apri={apriAnnunci} />}
      {visibile && !(s.problemaAnnunci === "negato" && s.problemaChat === "negato") && <Pulsante secondario titolo="Cercare nei messaggi" onPress={apriRicerca} />}
      {visibile && <Aggiornamento s={s} fuso={sede?.timezone ?? lavoro.fuso()} />}
      {visibile && chat === null && (
        <Text style={s.problemaChat === null ? stili.testo : stili.avviso}>
          {s.problemaChat === null ? "Caricamento dei messaggi…" : s.problemaChat === "rete" ? "Senza rete i messaggi non si caricano: riprova quando c'è connessione." : s.problemaChat === "negato" ? "Non hai accesso ai messaggi. Se ti serve qualcosa, chiama la sede." : "Messaggi non disponibili. Riprova più tardi."}
        </Text>
      )}
      {(s.problemaChat === "rete" || s.problemaChat === "errore") && <Pulsante titolo="Riprovare" secondario onPress={() => void Promise.all([lavoro.giro(), lavoro.aggiornaChat(true)])} />}
      {chat !== null && sede === null && <Text style={stili.testo}>Il tuo accesso non è collegato a un operatore. Chiama la sede.</Text>}
      {sede !== null && (
        <>
          <Text style={stili.titolo} accessibilityRole="header">
            Messaggi con la sede {sede.site_name}
          </Text>
          <Text style={stili.testo}>Se non puoi aspettare, telefona: anche un messaggio urgente può essere letto più tardi.</Text>
          {chat?.site_channel === true && <Voce con={{ tipo: "sede" }} sotto="Lo legge tutto l'ufficio" fuso={sede.timezone} apri={apri} />}
          {persone.length > 0 && (
            <>
              <Text style={stili.nome} accessibilityRole="header">
                Scrivere a una persona sola
              </Text>
              {persone.map((p) => (
                <Voce key={chiaveDi(p)} con={p} sotto="Lo leggete solo voi due" fuso={sede.timezone} apri={apri} />
              ))}
            </>
          )}
        </>
      )}
    </ScrollView>
  );
}

/** Un permesso a sé: gli annunci ci sono anche per chi non può scrivere messaggi. */
function VoceAnnunci({ nuovi, vecchi, apri }: { nuovi: number; /** L'ultima lettura non è riuscita: il numero può essere sbagliato. */ vecchi: boolean; apri: () => void }) {
  const stato = [nuovi > 0 ? `${nuovi} da leggere` : null, vecchi ? "Annunci non aggiornati" : null].filter((x) => x !== null).join(". ") || null;
  const sotto = "La sede li scrive per tutti gli operatori. Non si risponde.";
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={["Annunci della sede", stato, sotto].filter((x) => x !== null).join(". ")} onPress={apri} style={({ pressed }) => [stili.voce, pressed && stili.premuta]}>
      <Text style={stili.nome}>Annunci della sede</Text>
      {stato !== null && <Text style={stili.avviso}>{stato}</Text>}
      <Text style={stili.testo}>{sotto}</Text>
    </Pressable>
  );
}

function Voce({ con, sotto, fuso, apri }: { con: Destinatario; sotto: string; fuso: string; apri: (con: Destinatario) => void }) {
  const { lavoro, s } = useLavoro();
  const n = daLeggereCon(s, con);
  const tutti = messaggiCon(s, con);
  const ultima = tutti.at(-1);
  const stato = n > 0 ? `${n} da leggere` : ultima?.stato === "attesa" ? "In attesa di invio" : ultima?.stato === "respinto" ? "Non inviato" : null;
  const conversazione = s.chat === null ? undefined : conversazioneCon(s.chat.dati, con);
  const urgenti = urgenzeAperte(conversazione, tutti);
  const inSede = conversazione?.last_message; // i messaggi possono non essere ancora arrivati
  const testo = ultima === undefined ? (inSede === undefined ? "Nessun messaggio" : `${inSede.author_side === "operatore" ? "Tu" : inSede.author_name}, ${quandoRiga(inSede.sent_at, fuso, lavoro.adesso())}: ${inBreve(inSede.preview, inSede.attachment_count ?? 0)}`) : `${ultima.autore}, ${quandoRiga(ultima.quando, fuso, lavoro.adesso())}: ${inBreve(ultima.testo, ultima.file.length)}`;
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={[titoloDi(con), stato, urgenti, sotto, testo.slice(0, 200)].filter((x) => x !== null).join(". ")} onPress={() => apri(con)} style={({ pressed }) => [stili.voce, pressed && stili.premuta]}>
      <Text style={stili.nome}>{titoloDi(con)}</Text>
      {stato !== null && <Text style={stili.avviso}>{stato}</Text>}
      {urgenti !== null && <Text style={stili.avviso}>{urgenti}</Text>}
      <Text style={stili.testo}>{sotto}</Text>
      <Text style={stili.testo} numberOfLines={2}>
        {testo}
      </Text>
    </Pressable>
  );
}

/** Una conversazione: i messaggi, dal più vecchio, e sotto dove scrivere. Prima si legge chi lo riceverà. */
export function Conversazione({ route }: NativeStackScreenProps<Rotte, "Conversazione">) {
  const { con } = route.params;
  const { lavoro, s } = useLavoro();
  useAdesso();
  const davanti = useIsFocused();
  const bordi = useSafeAreaInsets();
  const visibile = lavoro.visibilita() === "tutto";
  const chat = visibile ? (s.chat?.dati ?? null) : null;
  const sede = chat?.site ?? null;
  // la sede con cui si è aperta la pagina: se nel frattempo cambia, non si scrive ad altri
  const [partenza, setPartenza] = useState(sede?.site_id);
  useEffect(() => setPartenza((x) => x ?? sede?.site_id), [sede?.site_id]);
  const cambiata = sede !== null && partenza !== undefined && sede.site_id !== partenza;
  const conversazione = chat === null ? undefined : conversazioneCon(chat, con);
  const puoScrivere = con.tipo === "sede" ? chat?.site_channel === true : (conversazione?.can_write ?? chat?.people.some((p) => p.account_id === con.id) === true);
  const righe = sede === null || cambiata ? [] : messaggiCon(s, con);
  const altri = conversazione !== undefined && s.messaggi.get(conversazione.id)?.has_more === true;

  const chiaveBozza = `${partenza ?? ""}:${chiaveDi(con)}`;
  const [testo, setTesto] = useState(() => lavoro.bozze.get(chiaveBozza) ?? "");
  const chiaveUrgente = `${chiaveBozza}:urgente`;
  const [urgente, setUrgente] = useState(() => lavoro.bozze.has(chiaveUrgente));
  // si sceglie solo con tutto l'ufficio: chiunque ci sia deve poterlo prendere
  const puoUrgente = con.tipo === "sede" && chat?.can_mark_urgent === true;
  const puoAllegare = chat?.can_attach === true;
  const [file, setFile] = useState(() => lavoro.bozzeFile.get(chiaveBozza) ?? []);
  const [sceglie, setSceglie] = useState(false);
  const [errore, setErrore] = useState<string | null>(null);
  const [salva, setSalva] = useState(false);
  const [prima, setPrima] = useState<"fermo" | "in_corso" | "non_riuscito">("fermo");
  const inCorso = useRef(false);
  const foglio = useRef<ComponentRef<typeof ScrollView>>(null);
  const inFondo = useRef(true);
  const cornice = useRef<ComponentRef<typeof View>>(null);
  const [sopra, setSopra] = useState(0); // quanto è alta l'intestazione: serve per non finire sotto la tastiera
  useRilettura(davanti, useCallback(() => lavoro.aggiornaChat(), [lavoro]), RILETTURA_CHAT_MS);

  // letto è ciò che si vede: solo in fondo alla conversazione
  const [giu, setGiu] = useState(true);
  const pagina = conversazione === undefined ? undefined : s.messaggi.get(conversazione.id);
  const ultimo = ultimoNumero(pagina);
  const indietro = conversazione !== undefined && mancano(conversazione, pagina);
  useEffect(() => {
    if (davanti && visibile && !cambiata && giu) void lavoro.chatLetta(con);
  }, [lavoro, con, davanti, visibile, cambiata, giu, ultimo, indietro, conversazione?.unread_count]);

  function cambia(t: string) {
    setTesto(t);
    setErrore(null);
    lavoro.bozze.set(chiaveBozza, t);
  }
  /** Nelle bozze prima che sullo schermo: dopo la fotocamera la pagina può essere stata chiusa dal blocco dell'app. */
  function allega(cambia: (prima: readonly FileScelto[]) => readonly FileScelto[]) {
    const dopo = cambia(lavoro.bozzeFile.get(chiaveBozza) ?? []);
    if (dopo.length === 0) lavoro.bozzeFile.delete(chiaveBozza);
    else lavoro.bozzeFile.set(chiaveBozza, dopo);
    setFile(dopo);
  }
  function segna(si: boolean) {
    setUrgente(si);
    if (si) lavoro.bozze.set(chiaveUrgente, "true");
    else lavoro.bozze.delete(chiaveUrgente);
  }
  async function invia() {
    if (inCorso.current || partenza === undefined || (testo.trim() === "" && file.length === 0)) return;
    const come = comeParte(urgente, puoUrgente);
    if (come === "negato") {
      // il permesso è cambiato mentre scriveva: non deve partire come normale credendolo urgente
      segna(false);
      setErrore("Adesso non puoi segnare messaggi urgenti, e il messaggio non è partito. Se è urgente telefona, oppure invialo come messaggio normale.");
      return;
    }
    inCorso.current = true;
    setSalva(true);
    setErrore(null);
    try {
      await lavoro.scrivi(con, partenza, testo, come === "urgente", file);
      segna(false); // il prossimo messaggio torna normale
      lavoro.bozze.delete(chiaveBozza);
      setTesto("");
      allega(() => []);
      inFondo.current = true;
      void lavoro.invia();
    } catch (e) {
      setErrore(e instanceof NonPossibile ? testoNonPossibile(e) : e instanceof AzioneNegata ? testoNegato(e.motivo) : "Non riesco a salvare il messaggio sul telefono. Riprova.");
    }
    inCorso.current = false;
    setSalva(false);
  }

  return (
    <View ref={cornice} style={stili.cornice} onLayout={() => cornice.current?.measureInWindow((_x, y) => setSopra(y))}>
      <KeyboardAvoidingView behavior="padding" keyboardVerticalOffset={sopra} style={stili.cornice}>
        <ScrollView
          ref={foglio}
          style={stili.cornice}
          contentContainerStyle={stili.pagina}
          keyboardShouldPersistTaps="handled"
          onContentSizeChange={() => inFondo.current && foglio.current?.scrollToEnd({ animated: false })}
          onLayout={() => inFondo.current && foglio.current?.scrollToEnd({ animated: false })}
          scrollEventThrottle={100}
          onScroll={({ nativeEvent: e }) => {
            inFondo.current = e.contentSize.height - e.contentOffset.y - e.layoutMeasurement.height < 40;
            setGiu(inFondo.current);
          }}
        >
          {!visibile && <Text style={stili.avviso}>{TITOLO_SCADUTO}</Text>}
          {visibile && <Aggiornamento s={s} fuso={sede?.timezone ?? lavoro.fuso()} />}
          {cambiata && <Text style={stili.avviso}>Adesso lavori nella sede {sede.site_name}: questa conversazione la ritrovi quando torni. Torna indietro per scrivere alla sede di adesso.</Text>}
          {sede !== null && !cambiata && <Text style={stili.testo}>{chiLegge(con, sede.site_name)}</Text>}
          {indietro && !cambiata && <Text style={stili.avviso}>Ci sono messaggi da leggere anche più indietro: tocca «Messaggi precedenti».</Text>}
          {altri && !cambiata && (
            <Pulsante
              secondario
              titolo={prima === "in_corso" ? "Caricamento…" : "Messaggi precedenti"}
              disabilitato={prima === "in_corso"}
              onPress={() => {
                inFondo.current = false;
                setPrima("in_corso");
                void lavoro.precedenti(con).then((ok) => setPrima(ok ? "fermo" : "non_riuscito"), () => setPrima("non_riuscito"));
              }}
            />
          )}
          {prima === "non_riuscito" && <Text style={stili.avviso} accessibilityLiveRegion="polite">I messaggi precedenti si leggono solo con la rete. Riprova.</Text>}
          {sede !== null && !cambiata && righe.length === 0 && <Text style={stili.testo}>{conversazione === undefined ? "Nessun messaggio: scrivi il primo." : s.problemaChat === null ? "Caricamento dei messaggi…" : "I messaggi non sono ancora sul telefono: si caricano con la rete."}</Text>}
          {righe.map((r) => (
            <Fumetto key={r.chiave} r={r} fuso={sede?.timezone ?? lavoro.fuso()} adesso={lavoro.adesso()} />
          ))}
        </ScrollView>
        {!giu && !cambiata && daLeggereCon(s, con) > 0 && <Pulsante secondario titolo="Messaggi nuovi: vai in fondo" onPress={() => foglio.current?.scrollToEnd({ animated: true })} />}
        {sede !== null && !cambiata && (
          <View style={[stili.sotto, { paddingBottom: spazio.s + bordi.bottom }]}>
            {errore !== null && (
              <Text style={stili.errore} accessibilityLiveRegion="polite">
                {errore}
              </Text>
            )}
            {puoScrivere && sceglie ? (
              <ScegliFile
                posti={FILE_MASSIMI - file.length}
                fuso={sede.timezone}
                chiudi={() => setSceglie(false)}
                presi={(nuovi, perche) => {
                  allega((prima) => [...prima, ...nuovi]);
                  setErrore(perche);
                  setSceglie(false);
                }}
              />
            ) : puoScrivere ? (
              <>
                <TextInput accessibilityLabel={`Messaggio per ${titoloDi(con)}`} placeholder="Scrivi un messaggio" placeholderTextColor={colori.bordo} style={stili.campo} value={testo} onChangeText={cambia} editable={!salva} multiline maxLength={TESTO_MASSIMO} />
                <Text style={stili.piccolo}>Non scrivere e non allegare informazioni sulla salute. Una volta inviato non si cancella.</Text>
                <FileScelti file={file} bloccato={salva} togli={(i) => allega((prima) => prima.filter((_, k) => k !== i))} />
                {puoAllegare && file.length < FILE_MASSIMI && <Pulsante secondario titolo={file.length === 0 ? "Allegare una foto o un file" : "Allegare un altro file"} disabilitato={salva} onPress={() => { setErrore(null); setSceglie(true); }} />}
                {puoUrgente && (
                  <Pressable accessibilityRole="checkbox" accessibilityState={{ checked: urgente, disabled: salva }} accessibilityLabel="Urgente: una persona dell'ufficio deve occuparsene" disabled={salva} onPress={() => segna(!urgente)} style={[stili.urgente, urgente && stili.urgenteScelto]}>
                    <Text style={[stili.testo, urgente && stili.sulAccento]}>{urgente ? "✓ Urgente: una persona dell'ufficio deve occuparsene" : "Segnare come urgente"}</Text>
                  </Pressable>
                )}
                <Pulsante titolo={urgente && puoUrgente ? "Inviare come urgente" : "Inviare"} disabilitato={salva || (testo.trim() === "" && file.length === 0)} onPress={() => void invia()} />
              </>
            ) : (
              <Text style={stili.avviso}>{con.tipo === "sede" ? "Non puoi scrivere in questa conversazione." : `${con.nome} non può più ricevere messaggi in questa sede. Scrivi all'ufficio.`}</Text>
            )}
          </View>
        )}
      </KeyboardAvoidingView>
    </View>
  );
}

function Fumetto({ r, fuso, adesso }: { r: Riga; fuso: string; adesso: number }) {
  const { s } = useLavoro();
  const stato = testoStato(r, fuso, s.problemaFile);
  const urgenza = testoUrgenza(r);
  return (
    <View style={[stili.fumetto, r.mio && stili.mio, r.stato === "respinto" && stili.fermo]}>
      <View accessible style={stili.dentro}>
        <Text style={stili.piccolo}>
          <Text style={stili.forte}>{r.autore}</Text> · {quandoRiga(r.quando, fuso, adesso)}
        </Text>
        {r.testo !== "" && (
          <Text style={stili.testo} selectable>
            {r.testo}
          </Text>
        )}
        {urgenza !== null && <Text style={stili.avviso}>{urgenza}</Text>}
        {stato !== null && <Text style={r.stato === "respinto" ? stili.errore : stili.piccolo}>{r.codice === undefined ? stato : `${stato} ${spiega(r.codice)}`}</Text>}
      </View>
      <ElencoFile file={r.file} />
    </View>
  );
}

const stili = StyleSheet.create({
  cornice: { flex: 1, backgroundColor: colori.sfondo },
  pagina: { flexGrow: 1, gap: spazio.m, padding: spazio.m, backgroundColor: colori.sfondo },
  titolo: { color: colori.testo, fontSize: 18, fontWeight: "700" },
  nome: { color: colori.testo, fontSize: testoBase, fontWeight: "700" },
  testo: { color: colori.testo, fontSize: testoBase },
  piccolo: { color: colori.testo, fontSize: 14 },
  forte: { fontWeight: "700" },
  avviso: { color: colori.attenzione, fontSize: testoBase, fontWeight: "700" },
  errore: { color: colori.errore, fontSize: testoBase, fontWeight: "700" },
  voce: { gap: 4, minHeight: bersaglioMinimo, padding: spazio.m, borderWidth: 1, borderColor: colori.bordo, borderRadius: raggio },
  premuta: { opacity: 0.7 },
  dentro: { gap: 4 },
  fumetto: { gap: spazio.s, maxWidth: "88%", alignSelf: "flex-start", padding: spazio.s + 4, borderWidth: 1, borderColor: colori.bordo, borderRadius: raggio },
  mio: { alignSelf: "flex-end", borderColor: colori.accento, borderWidth: 2 },
  fermo: { borderColor: colori.errore },
  urgente: { justifyContent: "center", minHeight: bersaglioMinimo, paddingHorizontal: spazio.m, paddingVertical: spazio.s, borderWidth: 1, borderColor: colori.bordo, borderRadius: raggio },
  urgenteScelto: { backgroundColor: colori.accento, borderColor: colori.accento },
  sulAccento: { color: colori.sulAccento, fontWeight: "700" },
  sotto: { gap: spazio.s, paddingHorizontal: spazio.m, paddingTop: spazio.s, borderTopWidth: 1, borderColor: colori.bordo, backgroundColor: colori.sfondo },
  campo: { borderWidth: 1, borderColor: colori.bordo, borderRadius: raggio, color: colori.testo, fontSize: testoBase, minHeight: bersaglioMinimo, maxHeight: 140, paddingHorizontal: spazio.m, paddingVertical: spazio.s, textAlignVertical: "top" },
});
