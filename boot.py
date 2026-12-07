"""Laeuft vor code.py. Normal darf nur der PC aufs Laufwerk CIRCUITPY schreiben.
Nur beim Start nach Menue "Update" darf das Programm schreiben (dann ist das Laufwerk am PC schreibgeschuetzt)."""
import microcontroller
import storage
import speicher

if microcontroller.nvm[-1] == speicher.UPDATE:
    microcontroller.nvm[-1] = 0                  # gilt nur fuer diesen einen Start, auch wenn das Update abbricht
    storage.remount("/", readonly=False)
