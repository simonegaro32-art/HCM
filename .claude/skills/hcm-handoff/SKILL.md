---
name: hcm-handoff
description: Aggiorna HANDOFF.md con lo stato effettivo del lavoro per permettere la ripresa in una nuova sessione. Usare a fine sessione, prima di un'interruzione o dopo una PR.
---

# hcm-handoff

Scrive lo stato reale, senza inventare commit, risultati o ticket (HCM-16 §16.9.1).

1. Raccogli: branch, ultimo commit, PR aperte (`gh api repos/{owner}/{repo}/pulls?state=open`), esito CI dell'ultimo commit.
2. Aggiorna il blocco YAML di `HANDOFF.md` (stessi campi, valori reali; `null` se sconosciuto):
   `work_key, baseline_commit, branch, requirements, acceptance, implementation_state, verification_state,
   changed_files, last_verified_commit, checks.executed/not_run/failed, blocking_tbd, open_decisions, next_action`.
   Aggiungi `uso` (DEC-23/25, HCM-16 §16.15): `modello` (dal servizio della sessione, non a memoria), `sessioni`,
   `run_ci`, `limite_raggiunto: si|no` e `token: non misurati` se la sessione non li espone. Mai stimare costi o token
   inventati: quello che non si misura si scrive come non misurato.
3. Aggiorna la sezione "Stato BOOT" solo con esiti dimostrati (link a run CI o PR). NOT_RUN finché non eseguito.
4. Non fare commit automatici su `main`: l'aggiornamento va nella PR del lavoro corrente.
5. Non cancellare lavoro: se ci sono modifiche non committate, elencale in `changed_files` e in `next_action`.
