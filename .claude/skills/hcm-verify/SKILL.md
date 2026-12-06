---
name: hcm-verify
description: Verifica un diff HCM contro CA e prove HCM-14 ed emette un report con esiti eseguiti, non eseguiti e falliti separati. Usare prima di dichiarare completo un task o aprire una PR.
---

# hcm-verify

Non sostituisce i test reali e non produce PASS per prove non eseguite.

1. Identifica commit e diff (`git diff --stat <base>...HEAD`). Ogni modifica successiva ai test invalida le evidenze precedenti.
2. Esegui i controlli locali pertinenti e registra comando + esito reale:
   - `scripts/check_baseline.sh`
   - `python -m pytest -q tests/harness`
   - `python -m pytest -q tests/rls` (senza PostgreSQL = NOT_RUN, verrà eseguito dalla CI)
   - test specifici del task.
3. Review del diff: tenant/RLS, autorizzazioni, segreti, input non validato, migrazioni e rollback, perimetro rispettato,
   nessuna modifica a gate/test negativi/baseline.
   Per ogni diff con codice applicativo, CI o configurazione esegui anche le due revisioni integrate di Claude Code
   (DEC-21/DEC-39, nessuna installazione, nessun costo extra):
   - `/code-review` sul diff del branch (livello `medium`; `high` per RLS, autenticazione, migrazioni);
   - `/security-review` sulle modifiche del branch.
   Poi chiedi i revisori di sola lettura copiati da pr-review-toolkit (DEC-39), uno alla volta, sul diff del branch:
   - `silent-failure-hunter` se il diff ha gestione errori, `try/except`, valori di riserva o controlli di accesso;
   - `pr-test-analyzer` se il diff aggiunge o cambia comportamento (test mancanti o deboli);
   - `type-design-analyzer` se introduce nuovi tipi, modelli o schemi; `comment-analyzer` se aggiunge molti commenti;
   - `code-reviewer` solo se `/code-review` non è disponibile nella sessione.
   Ogni rilievo va corretto o motivato nel report. Le revisioni sono un aiuto: non sostituiscono test, CI né la review
   del titolare. Se non sono disponibili nella sessione, registrale in `non_eseguiti`. Per diff di sola documentazione
   sono NOT_APPLICABLE.
   Se il diff tocca `frontend/` o `mobile/`, applica la checklist §7 di `hcm-design`.
   Se il diff tocca RLS, permessi, autenticazione, sessioni, migrazioni, audit o dati personali, chiedi la revisione
   indipendente al subagent `domain-architect` (DEC-26) e riporta ogni rilievo come corretto o motivato.
4. Confronta con ogni CA: comportamento coperto da un test? Se no, è un residuo, non un PASS.
5. Dopo il push, leggi la CI (`gh api repos/{owner}/{repo}/commits/<sha>/check-runs`). Il check `ci-ok` deve essere verde;
   se è rosso la PR non si unisce.

Formato di uscita:

```yaml
commit: <sha>
eseguiti: [{controllo: ..., esito: PASS|FAIL, evidenza: ...}]
non_eseguiti: [{controllo: ..., motivo: ...}]
falliti: []
review: [osservazioni]
revisioni_integrate: {code_review: <n. rilievi, corretti/motivati | NOT_RUN | NOT_APPLICABLE>, security_review: <idem>, revisori_pr: <agenti usati e rilievi | NOT_APPLICABLE>, revisione_architect: <idem>}
ca_scoperti: []
verdetto: PASS | FAIL | BLOCKED   # PASS solo se nessun fallito e nessun controllo critico non eseguito
```
