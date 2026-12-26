import { useNetworkState } from "expo-network";
import { useCallback, useEffect, useState } from "react";
import { ScrollView, StyleSheet, Text } from "react-native";

import { useAzioniSessione, useStatoApp } from "../stato";
import { MSG_LAVORO_OFFLINE_NON_VALIDO, MSG_REVOCATO, statoOperazione, testoNegato, type StatoOperazione } from "../auth/porta-offline-pura";
import { testoTitolo } from "../auth/titolo-offline-pura";
import { AzioneNegata } from "../sync/coda";
import { trasportoNonDisponibile } from "../sync/trasporto";
import { colori, spazio, testoBase } from "../tema";
import { Pulsante } from "./Accesso";

/** Il telefono e l'account: stato della sessione e del lavoro offline, coda di invio, sblocco e uscita. */
export function Profilo({ apriCoda }: { apriCoda: () => void }) {
  const stato = useStatoApp();
  const { gestore, biometriaDisponibile } = useAzioniSessione();
  const rete = useNetworkState();
  const [pendenti, setPendenti] = useState(0);
  const [messaggio, setMessaggio] = useState("");
  const [daVerificare, setDaVerificare] = useState(0);
  const [operazione, setOperazione] = useState<StatoOperazione>("nessuna");

  const aggiorna = useCallback(async () => {
    if (stato.fase !== "pronta") return;
    setPendenti((await stato.coda.pendenti()).length);
    setDaVerificare((await stato.coda.daVerificare()).length);
    // Revoca (V3): un'operazione la cui apertura è "da verificare" non si termina più dal telefono.
    setOperazione(
      (await stato.coda.operazioneDaVerificare())
        ? "da_verificare"
        : statoOperazione(gestore.vistaPorta(), await stato.coda.operazioneAperta(), gestore.istantiCorrenti()),
    );
  }, [stato, gestore]);

  // Esegue un'azione della porta: se l'handshake dopo l'accesso è ancora in corso lo si attende (non si rifiuta
  // per sempre); un'azione negata si spiega in parole e non cambia nulla.
  const eseguiAzione = useCallback(
    async (azione: () => Promise<unknown>, riuscita: string) => {
      setMessaggio("");
      try {
        await gestore.attendiHandshakeInCorso();
        await azione();
        setMessaggio(riuscita);
      } catch (e) {
        setMessaggio(e instanceof AzioneNegata ? testoNegato(e.motivo) : "Operazione non riuscita. Riprova.");
      }
      await aggiorna();
    },
    [gestore, aggiorna],
  );

  useEffect(() => {
    void aggiorna();
  }, [aggiorna]);

  // La scadenza passa col tempo: si rilegge lo stato del titolo ogni 30 secondi.
  const [, setTic] = useState(0);
  useEffect(() => {
    const id = setInterval(() => {
      setTic((n) => n + 1);
      void aggiorna();
    }, 30_000);
    return () => clearInterval(id);
  }, [aggiorna]);

  if (stato.fase !== "pronta") return null; // Profilo esiste solo con la sessione pronta (App.tsx)
  const statoTitolo = gestore.titolo.stato;

  return (
    <ScrollView contentContainerStyle={stili.pagina}>
      {!stato.verificata && (
        <>
          <Text style={stili.avviso}>
            Avviso: sessione presente ma non verificata. Il server non è raggiungibile: le operazioni restano salvate sul telefono.
          </Text>
          <Pulsante secondario titolo="Riprovare la verifica" onPress={() => void gestore.verifica()} />
        </>
      )}
      <Text style={stili.testo}>Database locale cifrato (SQLCipher {stato.versioneCifratura})</Text>
      <Text style={stili.testo}>{testoTitolo(gestore.titolo)}</Text>
      <Text style={stili.testo}>Rete: {rete.isInternetReachable ? "disponibile" : "assente o sconosciuta"}</Text>
      <Text style={stili.testo}>Operazioni in attesa di invio: {pendenti}</Text>
      {(daVerificare > 0 || gestore.dispositivoRevocato) && (
        <Text style={stili.avviso}>
          {daVerificare > 0 ? `Operazioni da verificare: ${daVerificare}. ` : ""}
          {MSG_REVOCATO}
        </Text>
      )}
      {statoTitolo === "revocato" && daVerificare === 0 && !gestore.dispositivoRevocato && (
        <Text style={stili.avviso}>{MSG_LAVORO_OFFLINE_NON_VALIDO}</Text>
      )}
      {messaggio !== "" && (
        <Text style={stili.testo} accessibilityLiveRegion="polite">
          {messaggio}
        </Text>
      )}
      <Pulsante
        secondario
        titolo="Registra evento di prova"
        onPress={() => void eseguiAzione(() => stato.coda.accoda("prova", { nota: "evento sintetico di prova" }), "")}
      />
      {operazione === "nessuna" ? (
        <Pulsante secondario titolo="Avvia operazione di prova" onPress={() => void eseguiAzione(() => stato.coda.apriOperazione(), "")} />
      ) : (
        <>
          <Text style={stili.testo}>{testoOperazione(operazione)}</Text>
          <Pulsante secondario titolo="Termina operazione di prova" onPress={() => void eseguiAzione(() => stato.coda.chiudiOperazione(), "")} />
        </>
      )}
      <Pulsante
        secondario
        titolo="Sincronizza"
        onPress={async () => {
          try {
            await gestore.handshake(); // V4: prima di ogni invio serve un handshake riuscito
            const esito = await stato.coda.sincronizza(trasportoNonDisponibile);
            setMessaggio(
              esito.bloccato
                ? "Non riesco a verificare il lavoro offline con il server: le operazioni restano in coda."
                : esito.erroreRete
                  ? "Server non raggiungibile: le operazioni restano in coda."
                  : `Confermate: ${esito.confermate}`,
            );
          } catch {
            // Errore locale (non di rete): testo diverso da quello della rete, così non si confonde.
            setMessaggio("Sincronizzazione non riuscita per un errore del telefono. Riprova.");
          }
          await aggiorna();
        }}
      />
      <Pulsante secondario titolo="Vedi la coda" onPress={() => apriCoda()} />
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
          const esito = await gestore.esci();
          if (!esito.ok) setMessaggio(esito.messaggio);
        }}
      />
    </ScrollView>
  );
}

function testoOperazione(s: StatoOperazione): string {
  switch (s) {
    case "in_corso":
      return "Operazione di prova in corso";
    case "solo_chiusura":
      return "Lavoro offline scaduto: puoi solo terminare l'operazione in corso. Non se ne possono avviare altre.";
    default:
      return "Operazione di prova da verificare: non si può più terminare dal telefono.";
  }
}

const stili = StyleSheet.create({
  pagina: { gap: spazio.s + 4, padding: spazio.m },
  testo: { color: colori.testo, fontSize: testoBase },
  avviso: { color: colori.attenzione, fontSize: testoBase, fontWeight: "700" },
});
