"""Elenco OFFLINE di password banali (W-SEC-003; REQ-SEC-003 "verifica debole/compromessa"; DEC-27).

Elenco MINIMO scritto a mano per questo progetto (stessa licenza del repository): sono parole e sequenze
banali notorie, in minuscolo e senza separatori, piu termini del dominio (azienda, ruoli, prodotto). Non
proviene da alcuna lista di terzi, quindi non porta obblighi di licenza. NON e un elenco di password
compromesse: nessun servizio online (DEC-27) e nessuna lista esterna con licenza verificata e stata adottata.
Residuo registrato (TBD-25 indicato dal titolare per la sola M03): scegliere un elenco piu ampio con licenza
chiara compatibile con DEC-09/DEC-16 e il modo di aggiornarlo, prima della produzione.

`password.valida_nuova` confronta la password normalizzata (NFKC, minuscola, solo lettere e cifre) e anche la
stessa senza le cifre finali ("password2026" -> "password"): per questo l'elenco contiene soprattutto basi.
"""

from __future__ import annotations

_BASI = """
password passwort passw0rd p4ssword pass word1 welcome welcome1 benvenuto benvenuta ciao ciaociao ciaobello
admin administrator administrador root toor superuser supervisor system sistema utente user username login
letmein letmein1 changeme change cambiami default prova test tester testing temporanea temporary temp
segreta segreto secret secrets sicura sicurezza security private privata iloveyou ilove tiamo tiamoamore
amore amoremio love lovely forever sempre ever mypassword mypass mypasswd pwd passwd
qwerty qwertyuiop qwertyuiopasdfghjkl qwertz qwertyui asdfgh asdfghjk asdfghjkl zxcvbn zxcvbnm azerty
azertyuiop qazwsx qazwsxedc zaq1zaq1 1qaz2wsx 1q2w3e4r 1q2w3e4r5t 1qazxsw2 q1w2e3r4 qweasdzxc
abc abcd abcde abcdef abcdefg abcdefgh abcdefghi abcdefghij abcdefghijkl abcabc abcabcabc
aaaaaa bbbbbb cccccc zzzzzz
football baseball basketball soccer calcio juventus milan inter napoli roma lazio torino fiorentina
forzaroma forzajuve forzainter forzamilan forzanapoli forzaitalia italia italy italiano italian
dragon master masterkey monkey sunshine princess shadow superman batman spiderman ironman starwars
trustno1 michael jordan charlie mustang hello hello123 freedom whatever cheese computer internet
google facebook instagram whatsapp telegram windows microsoft apple samsung android iphone
matteo marco andrea luca giuseppe giovanni francesco alessandro lorenzo davide simone
sara giulia chiara francesca martina valentina elena laura federica silvia
milano torino firenze bologna venezia genova palermo catania bari verona padova
gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre
primavera estate autunno inverno lunedi martedi mercoledi giovedi venerdi sabato domenica
homecare homecaremanagement homecaremanager hcm hcm2 hcm20 hcm2026 hcmhcm azienda aziendale
direzione direttore amministrativo amministrazione operatore operatori infermiere infermiera
assistenza assistente paziente pazienti visita visite sede sedi turno turni cooperativa
sanita salute medico dottore ospedale clinica farmacia cura cure
""".split()

PASSWORD_COMUNI: frozenset[str] = frozenset(_BASI)
