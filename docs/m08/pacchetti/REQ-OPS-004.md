# REQ-OPS-004 — record di M08 (ondata 7)

Record dell'ondata 7: verifica integrata di REQ-OPS-004 (voce assorbita, nessun pacchetto W), demo di ufficio e app, guida, report.
Piano: DoR §10 ([01_DoR_M08.md](../01_DoR_M08.md)); decisione DEC-170. Nessuna modifica al server, all'hub o all'app, nessuna migrazione.

## Che cosa cambia

La demo sul Mac ora ha anche l'app. Un comando la installa nell'emulatore Android, uno crea un giro che parte dopo pochi minuti, uno
toglie la rete e uno la ridà. La mappa dei mezzi, gli orari ricalcolati e gli avvisi funzionano, perché la demo accende anche i lavori
in sottofondo. Prima non lo faceva: nella demo gli orari previsti non si ricalcolavano.

## Evidenze

| Parte | Dove si prova |
|---|---|
| CA-OPS-004-01: la stessa fine da due strade è una sola transizione | `backend/tests/test_sincronizzazione_api.py` (`test_ca_ops_004_…`); ricalcoli e avvisi che nascono dagli eventi: anche `test_giro_in_corso_api.py` e `test_notifiche_api.py` |
| UA-07 «interrotta» registrata senza rete: motivo e un solo avviso | `test_sincronizzazione_api.py` (`test_visita_interrotta_senza_rete_…`) |
| UA-06 e UA-07: giro registrato dal telefono, mappa, orari ricalcolati, avvisi | `frontend/test/reale/operatore.spec.ts` contro server, database e lavori veri |
| UA-08: visita passata mentre chi l'aveva è senza rete | stesso file (stato e percorso in ufficio); il blocco vero è in `test_passaggi_api.py` |
| Demo: dati, giro, passaggio | `scripts/ci/hub_reale.sh` parte da `scripts/demo.sh` |
| App vera sull'emulatore | `scripts/ci/android_emulatore.sh`, invariato |

NOT_RUN: apertura vera del navigatore dal telefono (provato solo il collegamento, in Vitest); prova guidata con il titolare (L13); `demo.sh app`, `stacca` e `riattacca` su un Mac con un emulatore vero, provati solo con un
comando `adb` finto. Lo script si legge con la bash 3.2 del Mac.

## Revisioni

| Revisione | Rilievi | Esito |
|---|---|---|
| `/code-review medium` | 7, tutti nello script della demo | Corretti: visite solo a chi ha l'app, richieste annullate se non si trova l'orario, pause del turno conservate, più tentativi per la seconda visita, ora riletta, persone non attive saltate, accesso verificato |
| `silent-failure-hunter` | 8 | Corretti: demo spenta e emulatore muto si dicono, motivi delle proposte scartate, PIN, lavori in sottofondo controllati, avviso NOT_RUN di sera, DEC-146 provata sempre in UA-08 |
| `/security-review` | 0 | Fatta dall'agente principale: nessuna porta nuova, password mascherata nella CI, solo emulatori |
| `pr-test-analyzer` | 6 | Corretti: due prove server più forti, report e record dicono che cosa è provato e dove |

Trovati provando: un orario valido rifiutato perché quel giorno la persona guidava altro (ora lo script approva il cambio, come l'ufficio);
la demo delle prove non si cancellava alla fine.

## Residui

- UA-06 qui copre registrazione, mappa e orari in ufficio; checklist e mappa dell'app sono nella prova dell'emulatore;
- `operatore.spec.ts` usa un telefono simulato: manda le stesse richieste dell'app, ma non è l'app;
- le prove con le visite di oggi si saltano dopo le 22, quella del passaggio dopo le 19 (ora di Roma);
- una demo creata prima di M08 resta senza mappa: va cancellata e ricreata;
- le stime del tragitto e le posizioni restano inventate.
