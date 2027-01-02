---
name: hcm-design
description: Regole visive e di interazione per l'hub web e l'app Android di HCM, perché l'interfaccia sia chiara, accessibile e riconoscibile e non abbia l'aspetto generico dei prodotti fatti con l'IA. Usare prima di creare o modificare schermate, componenti, stili o testi dell'interfaccia.
---

# hcm-design

HCM è uno strumento di lavoro per chi organizza e fa assistenza domiciliare: coordinatori alla scrivania (hub web) e
operatori in strada, spesso all'aperto e di fretta (app Android). L'interfaccia deve sembrare **un registro di lavoro
affidabile**, non una landing page di una startup. Ogni scelta si giustifica con l'uso reale, non con la moda.

Fonti vincolanti: HCM-09 §2 (UI-PR-01…06), UXT-053, UX-TBD-02/03/12. Cerca le sezioni con
`scripts/hcm_find_id.py UI-PR-03 --doc HCM-09`. Questa skill le rende operative e non le sostituisce.
Font, palette e densità sono **proposte** finché il titolare non le conferma (HCM-09 UI-PR-03): vanno in un solo file
di token e si cambiano lì.

## 1. Prima di disegnare

1. Chi usa la schermata (ruolo HCM-04), dove (scrivania, auto ferma, casa del paziente), con quale urgenza.
2. Qual è l'**unica azione primaria** del passo (UI-PR-03) e cosa succede dopo la conferma (UI-PR-02).
3. Quali dati servono davvero: meno dati = meno rischio privacy (UI-PR-05).
4. Scrivi queste tre risposte nel piano (`hcm-plan`) prima del codice.

## 2. Cosa evitare: i segni del "prodotto fatto con l'IA"

Non usare, salvo motivo scritto nel piano:

- sfumature viola/blu/rosa, sfondi con gradienti, "glassmorphism", bagliori e ombre morbide su tutto;
- emoji come icone o nei titoli; icone decorative senza significato;
- titoli da marketing ("Benvenuto nella tua dashboard!", "Gestisci tutto in un clic ✨"); testi in inglese o misti;
- griglie di card tutte uguali con un numero grande e una freccia di tendenza; statistiche decorative;
- angoli molto arrotondati ovunque (pillole, card a 24px) e bordi colorati a sinistra delle card;
- Inter/Roboto/system font scelti "di default" senza decisione; più di due pesi tipografici per schermata;
- spinner a tutta pagina, scheletri animati e animazioni d'ingresso; testo grigio chiaro su bianco;
- layout centrato a colonna stretta per uno strumento di lavoro che deve mostrare tabelle e calendari;
- placeholder al posto delle label; pulsanti che dicono solo "OK", "Invia", "Continua".

## 3. Direzione visiva (proposta, da confermare dal titolare)

- **Carattere**: sobrio, denso dove serve (hub), ampio e grande dove si lavora in movimento (app). Neutri caldi,
  un solo colore di accento, colori semantici (ok, attenzione, errore, offline) sempre con **testo e simbolo** (UI-PR-03).
- **Tipografia**: un solo font di testo leggibile, con licenza libera (SIL OFL) e **incluso nel pacchetto**, mai
  caricato da CDN esterni (privacy, offline). Candidati: Atkinson Hyperlegible Next (pensato per chi vede meno) o
  IBM Plex Sans; numeri tabellari per orari e durate. Ogni nuovo font è una dipendenza: passa da DEC-16.
- **Token**: colori, spaziature (scala 4/8), raggi (max 6px web, 8px app), tipografia e ombre stanno in un solo file per
  piattaforma (`packages/` se condiviso). Nessun valore "magico" nei componenti.
- **Superfici**: bordi sottili e separatori invece di ombre; profondità solo per pannelli e dialoghi sovrapposti.
- **Movimento**: solo per spiegare un cambiamento di stato (≤150 ms), rispettando "riduci movimento".

## 4. Regole per l'hub web

- Sempre visibili azienda e sede correnti (UI-PR-01); al cambio sede nessun dato vecchio, nemmeno per un attimo.
- Tabelle e calendario sono il cuore: allineamento a sinistra del testo, a destra dei numeri, intestazioni fisse,
  filtri persistenti e visibili, stato vuoto che dice cosa fare.
- Separare lettura, proposta, anteprima e conferma (UI-PR-02): la conferma mostra risorse e orari coinvolti; niente
  "salvato!" prima della risposta del server; pulsante disabilitato durante l'invio.
- Orari: fuso della sede, distinguere concordato/stimato/effettivo, mostrare "aggiornato alle…" (UI-PR-06).
- Tastiera completa, focus visibile, alternative tabellari a mappe e grafici, contrasto WCAG 2.2 AA (UI-PR-04).

## 5. Regole per l'app Android

- Una schermata = un compito. Azione primaria in basso, raggiungibile col pollice, alta almeno 48dp.
- Leggibile al sole: contrasto alto, testo base ≥ 16sp, niente informazioni affidate solo al colore.
- Testo ingrandito di sistema (UXT-053): nessun dato critico tagliato; prova sempre con scala font 1,3 e 2,0.
- Offline è normale, non un errore: indicatore di connessione e coda sempre visibile, con parole semplici
  ("In attesa di rete, 3 operazioni salvate").
- Poche digitazioni; niente interazioni che richiedono attenzione durante la guida; notifiche senza dati personali
  (UI-PR-05, API-028).
- Restare compatibili con iOS (DEC-19): componenti React Native di base o librerie già ammesse.

## 6. Testi dell'interfaccia

Italiano semplice, frasi brevi, verbo all'infinito sui pulsanti ("Conferma visita", "Annulla turno"). Errori che dicono
cosa è successo e cosa fare, senza codici tecnici né dati sensibili. Stessa parola per la stessa cosa in tutta l'app.

## 7. Verifica (da riportare in `hcm-verify`)

- [ ] Nessun elemento della lista §2, o motivo scritto.
- [ ] Solo valori dai token; nessun colore o misura inline nuovo.
- [ ] Contrasto AA verificato (strumento o calcolo) per testo e stati.
- [ ] Web: navigazione da tastiera e focus visibile provati.
- [ ] Android: scala font 1,3 e 2,0, stato offline e target ≥ 48dp provati (screenshot o test).
- [ ] Stati vuoto, caricamento, errore e offline progettati, non lasciati al caso.
- [ ] Nessun dato non autorizzato in anteprime, conteggi, errori o notifiche (UI-PR-05).

Esiti non provati = NOT_RUN, mai PASS. Questa checklist non attesta conformità WCAG: serve l'audit di UX-TBD-12.

## 8. Skill di consultazione `ui-ux-pro-max` (DEC-61)

Per dubbi puntuali (accessibilità, moduli, misure al tocco, grafici, regole React e React Native) si può cercare
nell'archivio `ui-ux-pro-max`, con le regole di `.claude/skills/ui-ux-pro-max/LEGGIMI-HCM.md`. In caso di
contrasto prevale sempre questa skill. Nella fase Design (DEC-219) il suo generatore si può usare per cercare idee, mai per
decidere: lo stile lo sceglie il titolare. Niente file da essa generati nel repository.
