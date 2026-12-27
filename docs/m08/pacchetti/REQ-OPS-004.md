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
| CA-OPS-004-01: la stessa fine da due strade è una sola transizione | `backend/tests/test_sincronizzazione_api.py` (`test_ca_ops_004_…`) |
| UA-06 e UA-07: giro registrato dal telefono, mappa, orari ricalcolati, avvisi | `frontend/test/reale/operatore.spec.ts` contro server, database e lavori veri |
| UA-08: visita passata mentre chi l'aveva è senza rete | stesso file |
| Demo: dati, giro, passaggio | `scripts/ci/hub_reale.sh` parte da `scripts/demo.sh` |
| App vera sull'emulatore | `scripts/ci/android_emulatore.sh`, invariato |

NOT_RUN: prova guidata con il titolare (L13); `demo.sh app`, `stacca` e `riattacca` su un Mac con un emulatore vero, provati solo con un
comando `adb` finto. Lo script si legge con la bash 3.2 del Mac.

## Residui

- `operatore.spec.ts` usa un telefono simulato: manda le stesse richieste dell'app, ma non è l'app;
- le prove con le visite di oggi si saltano dopo le 22, quella del passaggio dopo le 19 (ora di Roma);
- una demo creata prima di M08 resta senza mappa: va cancellata e ricreata;
- le stime del tragitto e le posizioni restano inventate.
