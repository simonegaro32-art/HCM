# M03 — Sicurezza e multitenancy: record di milestone

Record datato (HCM-15 §9). Stato del lavoro corrente: [`HANDOFF.md`](../../HANDOFF.md). DoR e ordine dei 22 pacchetti: [01_DoR_M03.md](01_DoR_M03.md).

Questo file è l'**indice** di M03: piani, evidenze, prove, revisioni e residui di ogni pacchetto sono in `pacchetti/W-xxx.md` (spostati senza modifiche il 2026-12-07; "sezione dedicata" nella tabella sotto = quel file). Leggi solo il file del pacchetto su cui lavori; le decisioni restano in [`docs/DECISIONI.md`](../DECISIONI.md).

| Campo | Valore |
|---|---|
| Milestone | M03 — Sicurezza e multitenancy (HCM-15 §M03, r.121–133) |
| Prerequisiti | G-M02 firmato il 2026-12-03 |
| Avvio | 2026-12-03, ondata 1 (W-ARC-005) |
| Ambiente | Solo locale e CI, nessun provider (DEC-27) |
| Decisioni del titolare | DEC-27…54; valori provvisori confermati in blocco il 2026-12-08 (DEC-54, con DEC-52 e DEC-53) |
| Gate | [G-M03_Report_Gate.md](G-M03_Report_Gate.md): PASS con residui, firmato dal titolare il 2026-12-08 |
| Revisione baseline | 1.1, integrità OK sul commit `4632a77` |

## Pacchetti

| Ondata | W | Issue | Stato implementazione | Stato verifica |
|---|---|---|---|---|
| 1 | W-ARC-005 Isolamento multi-tenant | #53 | IMPLEMENTED (PR #54, unita dall'agente) | PASS nel perimetro M03-ondata 1 (CI PR #54; revisione indipendente: 11 rilievi corretti; prova difetto PR #55 rossa). API con sessioni vere da ripetere dopo W-SEC-004 |
| 1 | W-SEC-002 Account | #57 | IMPLEMENTED (PR #58, unita dall'agente) | Verifica parziale: NOT_RUN per la modifica dei permessi (TV-SEC-002, ora coperta da W-SEC-001 in IN_REVIEW) e per visite impattate e proposta di gestione (SV-12 completo, M06). Revisione indipendente: rilievi corretti (sotto) |
| 1 | W-SEC-001 RBAC e permessi individuali | #59 | IMPLEMENTED (PR #60, unita dall'agente) | Verifica parziale: TBD-22 aperto, al massimo PASS parziale di TV-SEC-001. Residui nella sezione dedicata |
| 1 | W-LIF-007 Ruoli e autorizzazioni | — | IMPLEMENTED (PR #61, unita) | PASS (sezione dedicata) |
| 2 | W-SEC-003 Accesso | — | IMPLEMENTED (PR #63, unita): login con codice azienda incluso (DEC-35) | Verifica parziale come nella sezione dedicata (residui elencati) |
| 2 | W-SEC-004 Sessioni | — | IMPLEMENTED (PR #65, unita) | Verifica parziale come nella sezione dedicata (residui elencati) |
| 2 | W-SEC-006 Sessioni di altri account | — | IMPLEMENTED (PR #67, unita) | Verifica parziale come nella sezione dedicata (residui elencati) |
| 2 | W-SEC-005 Recupero accesso | — | IMPLEMENTED (PR #73, unita) | Verifica parziale come nella sezione dedicata (valori TBD-22 provvisori) |
| 3 | W-SEC-009 Registro di sicurezza e alert | — | IMPLEMENTED (PR #68, unita) | Verifica parziale come nella sezione dedicata (valori D2-D8 provvisori) |
| 3 | W-LIF-008 Storici separati | — | IMPLEMENTED (PR #74, unita): storico operativo di sede separato dall'audit | Verifica parziale come nella sezione dedicata (cambio visita reale: M06) |
| 3 | W-HIS-001 Immutabilità operativa | — | IMPLEMENTED (PR #75, unita) | PASS parziale: visite reali M06, messaggi M09 |
| 4 | W-HUB-016 | #76, #77 | IMPLEMENTED (PR #76 server e #77 hub, unite) | Server e Vitest PASS; E2E su browser, contrasto AA e tastiera NOT_RUN (DEC-16) |
| 5 | W-APP-011, W-OFF-003, W-OFF-001, W-OFF-002, W-SEC-007, W-SEC-012 | — | IMPLEMENTED (PR #78-#87, unite) | PASS; telefono fisico NOT_RUN (TBD-23) |
| 6 | W-SEC-008, W-HIS-003, W-HIS-002, W-SEC-011 | — | IMPLEMENTED (PR #88, #89, #92, #93, unite) | PASS nel perimetro; validazione legale (TBD-12, TBD-13) al titolare |

## Record per pacchetto

| W | Requisito (dal DoR) | Valori provvisori da confermare |
|---|---|---|
| [W-ARC-005](pacchetti/W-ARC-005.md) | Isolamento multi-tenant | — |
| [W-SEC-002](pacchetti/W-SEC-002.md) | Gestione account e risorse umane operative | password temporanea, ultimo D (TBD-22) |
| [W-SEC-001](pacchetti/W-SEC-001.md) | RBAC e permessi individuali | — |
| [W-LIF-007](pacchetti/W-LIF-007.md) | Ruoli e autorizzazioni | — |
| [W-SEC-003](pacchetti/W-SEC-003.md) | Autenticazione | — |
| [W-SEC-004](pacchetti/W-SEC-004.md) | Sessioni persistenti | I6 |
| [W-SEC-006](pacchetti/W-SEC-006.md) | Sessioni simultanee | — |
| [W-SEC-009](pacchetti/W-SEC-009.md) | Audit di sicurezza | D2-D8 |
| [W-SEC-005](pacchetti/W-SEC-005.md) | Recupero accesso | valori TBD-22 |
| [W-LIF-008](pacchetti/W-LIF-008.md) | Storici separati | L1-L7 |
| [W-HIS-001](pacchetti/W-HIS-001.md) | Immutabilità operativa | H1-H8 |
| [W-HUB-016](pacchetti/W-HUB-016.md) | Una sede operativa alla volta | U1-U7 |
| [W-APP-011](pacchetti/W-APP-011.md) | Accesso persistente Android | P1-P5 |
| [W-OFF-003](pacchetti/W-OFF-003.md) | Scadenza e revoca distinte | Q1-Q7 |
| [W-OFF-001](pacchetti/W-OFF-001.md) | Validità offline limitata | V1-V5 |
| [W-OFF-002](pacchetti/W-OFF-002.md) | Revoca alla riconnessione | — |
| [W-SEC-007](pacchetti/W-SEC-007.md) | Protezione locale Android e cancellazione remota | A1-A2 |
| [W-SEC-012](pacchetti/W-SEC-012.md) | Risposta agli incidenti | V1 |
| [W-SEC-008](pacchetti/W-SEC-008.md) | Conservazione, cancellazione e anonimizzazione | P1-P7 |
| [W-HIS-003](pacchetti/W-HIS-003.md) | Conservazione lecita | L1-L6 |
| [W-HIS-002](pacchetti/W-HIS-002.md) | Cancellazione lecita | A1-A7 |
| [W-SEC-011](pacchetti/W-SEC-011.md) | Strumenti GDPR delegabili | S1-S10 |

Per trovare un valore o un residuo senza aprire tutti i file: `grep -n "PROVVISOR" docs/m03/pacchetti/*.md` oppure `grep -rn "<parola>" docs/m03/pacchetti/`.

## Come aggiungere un record

- Nuovo pacchetto: crea `pacchetti/W-xxx.md` (titolo `# W-xxx — record di M03`, poi le sezioni `## W-xxx — piano` / `## W-xxx — evidenze e residui` come finora) e aggiungi una riga alle due tabelle di questo indice.
- Pacchetto già presente: aggiorna il suo file. In questo indice cambia solo lo stato nella tabella dei pacchetti.
- Non riportare qui evidenze o residui: l'indice deve restare breve perché viene riletto a ogni ripresa.
