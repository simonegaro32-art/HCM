#!/usr/bin/env python3
"""Aiuto minimo per la prova su emulatore: legge la UI con uiautomator, attende testi, tocca pulsanti.

Uso: android_ui.py <adb> attendi "<testo>" <secondi> | android_ui.py <adb> tocca "<testo>"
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


def attendi(adb: str, testo: str, secondi: float) -> ET.Element:
    fine = time.monotonic() + secondi
    visti: list[str] = []
    while time.monotonic() < fine:
        elenco = nodi(adb)
        visti = testi(elenco)
        for n in elenco:
            # Android mostra i pulsanti in maiuscolo: confronto senza distinguere maiuscole e minuscole.
            if testo.casefold() in n.get("text", "").casefold():
                print(f"OK: {testo!r}")
                return n
        time.sleep(1)
    print(f"ERRORE: {testo!r} non comparso in {secondi:.0f} s. Testi a schermo: {visti}")
    sys.exit(1)


def tocca(adb: str, testo: str) -> None:
    nodo = attendi(adb, testo, 10)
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
    elif azione == "tocca":
        tocca(adb, testo)
    else:
        sys.exit(f"azione sconosciuta: {azione}")
