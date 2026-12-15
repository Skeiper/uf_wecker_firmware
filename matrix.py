"""Bildschirme und Treiber fuer die LED-Matrix der Wolke (MAX7219 4-in-1, 32 x 8 Punkte).
Ein Bild ist eine Liste von Spalten (int, Bit 0 = oberste Zeile). Breiter als 32 -> die Anzeige laeuft durch.
Gleiche Funktionsnamen wie bildschirm.py, damit logik.py beide Anzeigen bedienen kann."""

W = 32
# 3 x 5 Schrift: je Zeichen 5 Zeilen zu 3 Bit (links = 4)
_K = {
    "A": "75755", "B": "65656", "C": "74447", "D": "65556", "E": "74647", "F": "74644", "G": "74557",
    "H": "55755", "I": "72227", "J": "11157", "K": "55655", "L": "44447", "M": "57755", "N": "65555",
    "O": "75557", "P": "75744", "Q": "75573", "R": "75765", "S": "74717", "T": "72222", "U": "55557",
    "V": "55552", "W": "55775", "X": "55255", "Y": "55222", "Z": "71247",
    "0": "75557", "1": "26227", "2": "71747", "3": "71717", "4": "55711", "5": "74717", "6": "74757",
    "7": "71111", "8": "75757", "9": "75717", " ": "00000", "-": "00700", ":": "02020", ".": "00002",
    "!": "22202", "%": "51245", ">": "42124", "/": "11244", "?": "71202",
}
_UMLAUT = {"Ä": "AE", "Ö": "OE", "Ü": "UE", "ß": "SS"}


def text(s):
    """Text in 3x5-Schrift (Zeilen 1-5), 1 Spalte Abstand."""
    s = s.upper()
    for a, b in _UMLAUT.items():
        s = s.replace(a, b)
    sp = []
    for ch in s:
        z = _K.get(ch, _K["?"])
        for bit in (4, 2, 1):
            sp.append(sum(1 << (r + 1) for r in range(5) if int(z[r]) & bit))
        sp.append(0)
    return sp[:-1]


# Ziffern 6 x 7 als Sieben-Segment (wie die grosse Uhr auf dem E-Paper)
SEG = {"0": "abcdef", "1": "bc", "2": "abdeg", "3": "abcdg", "4": "bcfg", "5": "acdfg", "6": "acdefg",
       "7": "abc", "8": "abcdefg", "9": "abcdfg", "-": "g", " ": ""}


def ziffer(ch):
    seg = SEG.get(ch, "")
    links = (("f" in seg) * 0b1111 | ("e" in seg) * 0b1111000)
    rechts = (("b" in seg) * 0b1111 | ("c" in seg) * 0b1111000)
    mitte = ("a" in seg) * 1 | ("g" in seg) * 8 | ("d" in seg) * 64
    return [links | mitte, mitte, mitte, mitte, mitte, rechts | mitte]


def uhr(hhmm):
    """'HH:MM' -> 32 Spalten (Ziffern 1-6, 8-13, 17-22, 24-29), Zeilen 0-6."""
    h, m = hhmm[:2], hhmm[3:]
    return [0] + ziffer(h[0]) + [0] + ziffer(h[1]) + [0, 0b0100010, 0] + ziffer(m[0]) + [0] + ziffer(m[1]) + [0, 0]


def mitte(sp):
    if len(sp) >= W:
        return sp
    links = (W - len(sp)) // 2
    return [0] * links + sp + [0] * (W - len(sp) - links)


# ---------------- Bildschirme ----------------
def screen_clock(now, cfg, state):
    sp = uhr("--:--" if now is None else "%02d:%02d" % (now.tm_hour, now.tm_min))
    if state.get("snooze_until"):
        for x in range(28, 32):
            sp[x] |= 128                                                  # Strich unten rechts = Snooze
    elif cfg["alarm_on"]:
        sp[31] |= 128                                                     # Punkt unten rechts = Alarm an
    return sp


def screen_alarm(now):
    return text("STAHN UF!") + [0] * 4 + uhr("%02d:%02d" % (now.tm_hour, now.tm_min))   # laeuft durch (breiter als 32)


def screen_menu(items, sel, title=None):
    return mitte(text(items[sel]) if items else text("LEER"))


def screen_value(title, value, unit="%"):
    sp = mitte(text("%d%s" % (value, unit)))
    for x in range(W * value // 100):
        sp[x] |= 128                                                      # Balken in der untersten Zeile
    return sp


def screen_time(h, m, field):
    sp = uhr("%02d:%02d" % (h, m))
    for x in (range(1, 14) if field == 0 else range(17, 30)):
        sp[x] |= 128
    return sp


def screen_wlan(netz, passwort, ip):
    return text("WLAN %s PW %s IP %s" % (netz, passwort, ip))


def screen_logo():
    return mitte(text("UF!"))


def drehen(sp):
    """Um 180 Grad drehen (Modul steht auf dem Kopf)."""
    return [sum(((c >> k) & 1) << (7 - k) for k in range(8)) for c in reversed(sp)]


# ---------------- Treiber ----------------
class Max7219:
    """4 Module in Kette, Register 1-8 = Zeilen, MSB = linke Spalte (wie die gaengigen 'FC-16'-Module)."""
    N = W // 8

    def __init__(self, spi, cs):
        import digitalio
        self.spi, self.cs = spi, digitalio.DigitalInOut(cs)
        self.cs.switch_to_output(True)
        self.stufe = 0
        self.auffrischen()

    def auffrischen(self):
        """Einstellungen neu senden. Mit 3,3-V-Signalen an 5 V verschluckt sich der MAX7219 ab und zu
        (Testmodus, falsche Zeilenzahl, volle Helligkeit) -> regelmaessig aufrufen."""
        for reg, val in ((0x0F, 0), (0x09, 0), (0x0B, 7), (0x0C, 1), (0x0A, self.stufe)):   # Test aus, kein BCD, 8 Zeilen, an
            self._alle(reg, val)

    def _senden(self, daten):
        while not self.spi.try_lock():
            pass
        try:
            self.spi.configure(baudrate=100_000)       # langsam: sauberere Flanken bei knappem Pegel
            self.cs.value = False
            self.spi.write(daten)
            self.cs.value = True
        finally:
            self.spi.unlock()

    def _alle(self, reg, val):
        self._senden(bytes([reg, val] * self.N))

    def hell(self, stufe):
        self.stufe = max(0, min(15, stufe))
        self._alle(0x0A, self.stufe)

    def zeigen(self, sp):
        """32 Spalten anzeigen."""
        for r in range(8):
            daten = bytearray()
            for m in range(self.N):                       # zuerst gesendet landet im letzten Modul
                b = 0
                for k in range(8):
                    if sp[m * 8 + k] >> r & 1:
                        b |= 0x80 >> k
                daten += bytes((r + 1, b))
            self._senden(daten)
