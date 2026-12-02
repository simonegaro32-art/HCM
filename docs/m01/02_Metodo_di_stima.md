# M01 / 1 — Metodo di stima per ticket

Richiesto da HCM-15 §7 (r.316). Non fissa date, budget o numero di persone: quelle sono decisioni del titolare (TBD-27).

## 1. Scomposizione

Ogni W (o issue figlia) si stima per voce, in **intervalli** (minimo–massimo), non in un numero solo:

| Voce | Chi | Unità |
|---|---|---|
| Analisi e piano (`hcm-plan`) | agente | sessioni |
| Implementazione | agente | sessioni |
| Test e verifica (`hcm-verify`, CI) | agente + CI | sessioni, minuti CI |
| Documentazione e handoff | agente | sessioni |
| **Review e decisioni del titolare** | titolare | ore persona |
| **Attesa di approvazione** | — | giorni di calendario, registrata a parte |

## 2. Regole

1. **Impegno e durata sono distinti.** L'impegno è in sessioni agente e ore del titolare; la durata è calendario e dipende soprattutto dalla disponibilità del titolare.
2. **Nessuna capacità fittizia agli agenti.** Il collo di bottiglia atteso è il tempo umano di review e decisione: si misura sempre.
3. **Parallelo non si somma.** Due W indipendenti in worktree separati non raddoppiano la durata; due W sullo stesso schema o contratto si serializzano (HCM-16 §16.10).
4. **Dipendenze esterne a parte.** Account, provider, acquisti e pareri legali hanno una riga separata e non entrano nella stima tecnica.
5. **Limite di spesa (DEC-09).** Il lavoro deve stare nell'abbonamento mensile. Una stima che richieda uso a consumo si segnala prima di iniziare.
6. **Ricalibrazione.** Dopo i primi 3 W di M02 si confrontano stima e consuntivo e si correggono gli intervalli.

## 3. Dove si registra

Nella scheda W (HCM-15 §6) i campi `estimate` e `actual_effort`, riportati nel corpo dell'issue:

```yaml
estimate: {agente_sessioni: [min, max], titolare_ore: [min, max], dipendenze_esterne: []}
actual_effort: {agente_sessioni: n, titolare_ore: n, attesa_giorni: n}
```

## 4. Taglie di riferimento iniziali (da ricalibrare)

| Taglia | Esempio | Agente | Titolare |
|---|---|---|---|
| S | Documento o configurazione senza codice | 1 sessione | 0,25–0,5 h |
| M | Un modulo con test, nessuna migrazione | 1–3 sessioni | 0,5–1 h |
| L | Schema/migrazione, RLS o contratto API | 3–6 sessioni | 1–2 h |

Sono ipotesi iniziali senza misure: non vanno usate come previsione finché non ci sono consuntivi.
