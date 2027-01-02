# M09 — Report di gate G-M09

Data 2027-01-01 (Roma). Milestone M09 "Comunicazioni". Baseline 1.1 integra. Riferimenti: HCM-15 §M09 (r.205-215, tabella r.565-590), indice [README.md](README.md), record in [pacchetti/](pacchetti/), DoR in [01_DoR_M09.md](01_DoR_M09.md). Decisioni prese in M09: DEC-171…190 (`docs/DECISIONI.md`), scelte dall'agente su delega del titolare.

**Firmato dal titolare il 2027-01-02: PASS con residui** (§8). La prova guidata L13 non risulta superata: provando la demo il titolare ha trovato diverse cose da sistemare, non ancora elencate, che restano un residuo.

## 1. Requisiti (20 di 20)

Ogni PR è unita solo con `ci-ok` verde tramite `scripts/hcm_merge_pr.py`; per l'ondata 6 e questo report vale la stessa condizione. Ogni ondata ha avuto revisioni, con esiti nei record.

| Ondata | W | Contenuto | PR | Implementazione | Verifica |
|---|---|---|---|---|---|
| 1 | W-CHT-001, 002, 008, 009, 014, 016…019 | Messaggi fra operatori e ufficio, con e senza rete | #168 | IMPLEMENTED | PASS |
| 2 | W-CHT-004, 005, 006, 007 (riepilogo) | Urgenti, presa in carico, passaggio a un collega, disponibilità | #169 | IMPLEMENTED | PASS |
| 3 | W-CHT-010, 011, 012, 014 (annunci) | Annunci, chi li ha aperti, scadenza e archivio | #170 | IMPLEMENTED | PASS |
| 4 | W-CHT-003, 010 (allegati) | Foto, PDF, Word ed Excel, con antivirus | #171 | IMPLEMENTED | PASS |
| 5 | W-CHT-020, 007 (archivio) | Archivio e ricerca, anche dentro i file | #172 | IMPLEMENTED | PASS |
| 6 | W-CHT-013, 015 | Avvisi solo in turno; UA-09, demo, guida | #173 | IMPLEMENTED dentro l'app | PASS **parziale** di CA-CHT-013-01 e CA-CHT-015-01, con `ci-ok` verde: manca la notifica ad app chiusa |

## 2. Criteri del gate (HCM-15, §M09)

| Criterio | Evidenza | Esito |
|---|---|---|
| Autorizzazioni anche su ricerca, scansioni e allegati | `test_ricerca_comunicazioni_api.py`, `test_allegati_messaggi_api.py`, `test_messaggi_api.py`: due aziende, due sedi, conversazioni a due | PASS |
| Conservazione anche su ricerca, scansioni e allegati | Il testo letto sparisce con il suo file (`test_lettura_file.py`). Messaggi, annunci e file non hanno ancora una durata | **Non realizzata**: M10, dopo la scelta delle durate (TBD-11, TBD-13) |
| Messaggi non modificabili | `test_migrazione_0065.py`, `test_migrazione_0067.py`: lo rifiuta il database | PASS |
| Nessuna telefonia integrata | `test_messaggi_senza_telefonia.py` | PASS |
| Notifiche che rispettano turni e assenze | `test_avvisi_in_turno_api.py`, `mobile/test/novita.test.ts`; sull'emulatore durante una visita | **PASS parziale**: vale dentro l'app; ad app chiusa il telefono non avvisa |
| Annunci: lettura e archivio | `test_annunci_api.py`; sull'emulatore senza rete | PASS |
| Ripetizioni senza doppioni | `test_messaggi_api.py`, `test_annunci_api.py`, `test_allegati_messaggi_api.py`; contro il server vero ogni invio del telefono parte due volte | PASS |

Strategia di prova chiesta da HCM-15:

| Prova | Evidenza | Esito |
|---|---|---|
| UA-09 | `comunicazioni.spec.ts`, ufficio vero e telefono simulato | PASS automatica; col titolare NOT_RUN |
| File ostili | `test_formati_file.py`, `test_testo_file.py`, `test_allegati_messaggi_api.py` | PASS |
| Ricerca fra aziende negata | `test_ricerca_comunicazioni_api.py` | PASS |
| Urgente senza nessuno in ufficio | `test_messaggi_urgenti_api.py`: torna in attesa e si segnala | PASS |
| Trasferimento | `test_messaggi_api.py`, `test_annunci_api.py`, `test_avvisi_in_turno_api.py` | PASS |
| L11 resilienza | Senza rete, risposta persa, riavvio, antivirus e archivio fermi | PASS nelle prove |
| L12 sicurezza | Revisioni DEC-26 a ogni ondata | PASS nel perimetro; pentest in M11/M12 |
| L13 | [Guida](L13_Guida_Prova_M09.md) | **NOT_RUN** |

## 3. Che cosa non dimostrano queste prove

- Il telefono di UA-09 è simulato; l'app vera è provata a parte, su un emulatore che non ha l'archivio dei file: lì gli allegati non si provano.
- Nessuna prova su un telefono vero, con molte persone o con anni di messaggi.
- Il riconoscimento delle scansioni è provato su file inventati, non su documenti veri.

## 4. Scelte da confermare con la firma

Le ha prese l'agente su delega. Le prime quattro riguardano le persone che lavorano: vanno guardate prima di usare dati veri.

| Scelta | In breve |
|---|---|
| DEC-172 | I messaggi a due li leggono solo i due interessati, nemmeno la Direzione. Chi rilegge quelli di chi lascia l'ufficio è da decidere (TBD-22) |
| DEC-180 | L'ufficio vede nome e ora di chi apre un annuncio |
| DEC-189 | L'ufficio vede se un operatore non è in turno adesso |
| DEC-177, DEC-176 | I colleghi vedono chi è disponibile adesso; un urgente passa da solo solo agli amministrativi |
| DEC-186, DEC-187 | Un file si ritrova anche per quello che c'è scritto dentro, scansioni comprese |
| DEC-178 | Un annuncio sbagliato si archivia e si ripubblica, non si corregge |
| DEC-181, DEC-182, DEC-183, DEC-184 | Formati, 5 file da 10 MB; file mai inviati cancellati dopo 24 ore; un documento aperto con un'altra app può lasciarne lì una copia |
| DEC-173, DEC-185, DEC-188 | Scelte tecniche: due rotte diverse da HCM-08 §9, archivio, lettore dei file separato |

## 5. Questioni aperte (TBD)

| TBD | Oggi | Chi decide |
|---|---|---|
| TBD-10 revoca e invio | DEC-150, DEC-174: ciò che è rimasto su un telefono revocato non parte da solo | titolare |
| TBD-11, TBD-13 conservazione | Niente si cancella | titolare, con un consulente, prima di dati reali |
| TBD-18 tempi della presenza | 3 e 10 minuti, provvisori | titolare |
| TBD-22 conversazioni di chi lascia l'ufficio | Non le rilegge nessun altro | titolare |
| TBD-23 notifiche ad app chiusa, limiti dei file | Non realizzate; limiti provvisori | titolare (fornitore) |

Nessuna blocca M10. Tutte vanno chiuse prima di dati reali.

## 6. Residui principali

| # | Residuo | Owner | Quando |
|---|---|---|---|
| 1 | Prove guidate L13 di M06, M07, M08 e M09; firme dei quattro gate | titolare | Appena può |
| 2 | Notifica ad app chiusa: senza, un messaggio si vede solo aprendo l'app | titolare, poi agente | Dopo la scelta del fornitore |
| 3 | Conservazione ed esportazione di messaggi, annunci, aperture e file | agente | M10, prima di dati reali |
| 4 | Ricerca e archivio con molti anni di messaggi: da misurare | agente | M11 |
| 5 | Caratteri molto grandi, contrasto e audit WCAG, telefoni veri | agente | M11 |
| 6 | Aggiornare tre strumenti di costruzione dell'app (DEC-190) | agente | Dal 10 al 22 gennaio 2027 |
| 7 | Residui di G-M06, G-M07 e G-M08 ancora aperti | come lì | come lì; il n.4 di G-M08 (Chat nell'app) è chiuso |

I residui minori stanno nei record delle ondate.

## 7. Esito proposto

**G-M09: PASS con residui**, condizionato alla prova guidata L13 senza difetti bloccanti e all'accettazione dei residui n.2 e n.3, che sono parti di criteri del gate non realizzate. Se il titolare firma prima della prova, L13 resta un residuo NOT_RUN dichiarato.

Il passaggio di M09 **non** autorizza acquisti, servizi a pagamento, pubblicazioni, staging, dati reali o modifiche sostanziali (HCM-15).

## 8. Firma del titolare

**G-M09 PASS con residui**, firmato dal titolare il 2027-01-02 alle 10:17 (Roma) con «intanto ti firmo tutto», insieme agli altri gate in attesa (G-M06, G-M07, G-M08, G-M09 e G-M10).

Prima ha provato la demo e ha trovato diverse cose da sistemare. Non le ha ancora elencate e ha scelto di vederle a sviluppo finito: «io direi di farli alla fine finisci tutto e poi ne parliamo». Sono quindi un **residuo dichiarato**, la cui gravità non si conosce ancora, e la prova guidata L13 **non risulta superata**.

La firma vale per questo gate con i residui scritti sopra. Non vale per G-M11 e G-M12, che non ci sono ancora, e non autorizza rilascio, spese, staging, dati reali o durate di conservazione.
