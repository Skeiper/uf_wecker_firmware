"""Einstellungen und WLAN-Zugaenge im NVM des ESP32 (eigener Speicher neben dem USB-Laufwerk).
Grund: CircuitPython-Programme duerfen nicht ins USB-Laufwerk schreiben, solange der PC es beschreiben kann."""
import json

MAGIC = b"UF1"
UPDATE = 0x55        # im letzten NVM-Byte: naechster Start ist ein Update (siehe boot.py)


def lesen(nvm):
    if bytes(nvm[0:3]) != MAGIC:
        return {}
    try:
        n = nvm[3] | nvm[4] << 8
        return json.loads(bytes(nvm[5:5 + n]).decode())
    except (ValueError, UnicodeError) as e:      # kaputt: melden statt still verlieren
        print("NVM-Daten unlesbar, Standardwerte aktiv:", e)
        return {}


def schreiben(nvm, daten):
    roh = json.dumps(daten).encode()
    neu = MAGIC + bytes((len(roh) & 0xFF, len(roh) >> 8)) + roh
    if len(neu) > len(nvm):
        raise ValueError("Einstellungen zu gross fuer NVM (%d > %d Bytes)" % (len(neu), len(nvm)))
    if bytes(nvm[0:len(neu)]) != neu:            # nur schreiben, wenn sich etwas geaendert hat (schont den Flash)
        nvm[0:len(neu)] = neu
