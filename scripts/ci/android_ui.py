#!/usr/bin/env python3
"""Aiuto minimo per la prova su emulatore: legge la UI con uiautomator, attende testi, tocca pulsanti.

Uso: android_ui.py <adb> attendi "<testo>" <secondi> | android_ui.py <adb> tocca "<testo>"
     android_ui.py <adb> tocca_esatto "<testo>"   (tutto il testo, non una parte: «Confermare» e non «Confermare l'arrivo»)
     android_ui.py <adb> attendi_id "<testID>" <secondi>   (elemento senza testo, es. il logo: resource-id)
     android_ui.py <adb> scorri "<testo>"   (scorre in giù finché il testo è bene in vista)
     android_ui.py <adb> scrivi "<etichetta del campo>" "<valore>"   (campo cercato per accessibilityLabel)
Il valore da scrivere non viene mai stampato (può essere una password di prova).
"""
from __future__ import annotations

import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET


def nodi(adb: str) -> list[ET.Element]:
    subprocess.run([adb, "shell", "uiautomator", "dump", "/sdcard/ui.xml"], capture_output=True, timeout=30)
    xml = subprocess.run([adb, "exec-out", "cat", "/sdcard/ui.xml"], capture_output=True, timeout=30).stdout
    try:
        return list(ET.fromstring(xml).iter("node"))
    except ET.ParseError:
        return []


def testi(elenco: list[ET.Element]) -> list[str]:
    return [n.get("text", "") for n in elenco if n.get("text")]


def attendi(adb: str, testo: str, secondi: float, esatto: bool = False) -> ET.Element:
    fine = time.monotonic() + secondi
    visti: list[str] = []
    while time.monotonic() < fine:
        elenco = nodi(adb)
        visti = testi(elenco)
        for n in elenco:
            # Android mostra i pulsanti in maiuscolo: confronto senza distinguere maiuscole e minuscole.
            letto = n.get("text", "").casefold()
            if letto == testo.casefold() if esatto else testo.casefold() in letto:
                print(f"OK: {testo!r}")
                return n
        time.sleep(1)
    print(f"ERRORE: {testo!r} non comparso in {secondi:.0f} s. Testi a schermo: {visti}")
    sys.exit(1)


def attendi_id(adb: str, ident: str, secondi: float) -> None:
    fine = time.monotonic() + secondi
    while time.monotonic() < fine:
        if any(n.get("resource-id", "").endswith(ident) for n in nodi(adb)):
            print(f"OK: elemento {ident!r}")
            return
        time.sleep(1)
    print(f"ERRORE: elemento {ident!r} non comparso in {secondi:.0f} s")
    sys.exit(1)


def centro(nodo: ET.Element, nome: str) -> tuple[int, int]:
    m = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", nodo.get("bounds", ""))
    if not m:
        print(f"ERRORE: posizione di {nome!r} sconosciuta")
        sys.exit(1)
    x1, y1, x2, y2 = map(int, m.groups())
    return (x1 + x2) // 2, (y1 + y2) // 2


def scorri(adb: str, testo: str) -> None:
    """Scorre in giù finché il testo è nella parte alta dello schermo, oppure la pagina è finita con il testo in vista."""
    prima: str | None = None
    for _ in range(12):
        nodo = next((n for n in nodi(adb) if testo.casefold() in n.get("text", "").casefold()), None)
        dove = None if nodo is None else nodo.get("bounds", "")
        if nodo is not None and (dove == prima or centro(nodo, testo)[1] < 1700):
            print(f"in vista: {testo!r}")
            return
        prima = dove
        subprocess.run([adb, "shell", "input", "swipe", "540", "1500", "540", "1000", "400"], check=True, timeout=30)
        time.sleep(1)
    print(f"ERRORE: {testo!r} non trovato scorrendo")
    sys.exit(1)


def scrivi(adb: str, etichetta: str, valore: str) -> None:
    if not re.fullmatch(r"[A-Za-z0-9.,_-]{1,128}", valore):
        sys.exit("ERRORE: valore non ammesso per `input text` (solo lettere, cifre, . , _ -)")
    fine = time.monotonic() + 10
    while time.monotonic() < fine:
        for n in nodi(adb):
            if n.get("content-desc", "").casefold() == etichetta.casefold():
                x, y = centro(n, etichetta)
                subprocess.run([adb, "shell", "input", "tap", str(x), str(y)], check=True, timeout=30)
                time.sleep(1)
                subprocess.run([adb, "shell", "input", "text", valore], check=True, timeout=30, capture_output=True)
                print(f"scritto nel campo: {etichetta!r}")
                time.sleep(1)
                return
        time.sleep(1)
    print(f"ERRORE: campo {etichetta!r} non trovato")
    sys.exit(1)


def tocca(adb: str, testo: str, esatto: bool = False) -> None:
    nodo = attendi(adb, testo, 10, esatto)
    m = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", nodo.get("bounds", ""))
    if not m:
        print(f"ERRORE: posizione di {testo!r} sconosciuta")
        sys.exit(1)
    x1, y1, x2, y2 = map(int, m.groups())
    subprocess.run([adb, "shell", "input", "tap", str((x1 + x2) // 2), str((y1 + y2) // 2)], check=True, timeout=30)
    print(f"toccato: {testo!r}")
    time.sleep(1)


if __name__ == "__main__":
    adb, azione, testo = sys.argv[1], sys.argv[2], sys.argv[3]
    if azione == "attendi":
        attendi(adb, testo, float(sys.argv[4]))
    elif azione == "attendi_id":
        attendi_id(adb, testo, float(sys.argv[4]))
    elif azione == "tocca":
        tocca(adb, testo)
    elif azione == "tocca_esatto":
        tocca(adb, testo, esatto=True)
    elif azione == "scorri":
        scorri(adb, testo)
    elif azione == "scrivi":
        scrivi(adb, testo, sys.argv[4])
    else:
        sys.exit(f"azione sconosciuta: {azione}")
