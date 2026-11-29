"""DCF77-Funkzeit (Sender Frankfurt) aus den Flanken des Empfaengermoduls.
Jede Sekunde ein Puls: 100 ms = 0, 200 ms = 1. In Sekunde 59 fehlt der Puls = Minutenmarke.
Die 59 Bits davor sagen, welche Minute an der Marke beginnt (MEZ/MESZ)."""
import zeit

WRAP = 1 << 29                           # supervisor.ticks_ms / keypad-Zeitstempel laufen hier ueber


def _wert(bits, gewichte):
    return sum(g for b, g in zip(bits, gewichte) if b)


def _gerade(bits):
    return sum(bits) % 2 == 0


def dekodieren(b):
    """59 Bits -> UTC-Sekunden der Minute, die an der Minutenmarke beginnt; None wenn ungueltig."""
    if len(b) != 59 or None in b or b[0] or not b[20] or b[17] == b[18]:
        return None
    if not (_gerade(b[21:29]) and _gerade(b[29:36]) and _gerade(b[36:59])):
        return None
    mi = _wert(b[21:28], (1, 2, 4, 8, 10, 20, 40))
    h = _wert(b[29:35], (1, 2, 4, 8, 10, 20))
    d = _wert(b[36:42], (1, 2, 4, 8, 10, 20))
    mo = _wert(b[45:50], (1, 2, 4, 8, 10))
    y = 2000 + _wert(b[50:58], (1, 2, 4, 8, 10, 20, 40, 80))
    if mi > 59 or h > 23 or not 1 <= d <= 31 or not 1 <= mo <= 12:
        return None
    return zeit.utc_sekunden(y, mo, d, h, mi) - (7200 if b[17] else 3600)


class Empfang:
    """Wertet Flanken aus (pegel, ms). puls_pegel = Pegel waehrend des Pulses; da das je nach Modul
    verschieden ist, laufen zwei Empfaenger (True und False) nebeneinander.
    Gilt erst, wenn zwei Minuten hintereinander zusammenpassen (gegen Stoerungen).
    ergebnis = (UTC-Sekunden, ms der Minutenmarke)."""

    def __init__(self, puls_pegel):
        self.puls_pegel = puls_pegel
        self.start = self.bits = self.vorher = self.ergebnis = None

    def flanke(self, pegel, ms):
        if pegel == self.puls_pegel:                     # Puls beginnt
            if self.start is not None:
                abstand = (ms - self.start) % WRAP
                if 1500 < abstand < 2200:
                    self._minute(ms)
                elif not 850 <= abstand <= 1150:
                    self.bits = None                     # Stoerung: diese Minute verwerfen
            self.start = ms
        elif self.start is not None and self.bits is not None:   # Puls endet
            dauer = (ms - self.start) % WRAP
            self.bits.append(0 if 40 <= dauer < 150 else 1 if 150 <= dauer <= 280 else None)

    def _minute(self, ms):
        utc = dekodieren(self.bits) if self.bits else None
        if utc is not None and self.vorher is not None:
            if utc - self.vorher[0] == round(((ms - self.vorher[1]) % WRAP) / 1000):
                self.ergebnis = (utc, ms)
        self.vorher = (utc, ms) if utc is not None else None
        self.bits = []
