"""Bildschirme fuer das 2,9" E-Paper (296 x 128 quer). Zeichnet direkt in den Display-Puffer:
128 x 296 Bit hochkant, 1 Bit = 1 Pixel, MSB zuerst, 1 = weiss (wie Waveshare getbuffer im Querformat).
Eine Spalte x im Querformat ist eine zusammenhaengende Bytefolge im Puffer -> alles wird spaltenweise gefuellt."""
from zeit import struct

W, H = 296, 128
ZEILE = 128 // 8                               # Bytes pro Pufferzeile (= eine Spalte im Querformat)
TAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]


def lade_schrift(pfad="schrift.bin"):
    data = open(pfad, "rb").read()
    fonts, i = {}, 0
    while i < len(data):
        n = data[i + 1]
        name = data[i + 2:i + 2 + n].decode()
        i += 2 + n
        hoehe, anzahl = data[i], data[i + 1] | data[i + 2] << 8
        i += 3
        glyphen = {}
        for _ in range(anzahl):                    # Vorschub in Viertelpixeln, Bitmap-Breite in Pixeln
            code, vorschub, breite = data[i] | data[i + 1] << 8, data[i + 2] / 4, data[i + 3]
            laenge = (breite + 7) // 8 * hoehe
            glyphen[chr(code)] = (vorschub, breite, data[i + 4:i + 4 + laenge])
            i += 4 + laenge
        fonts[name] = (hoehe, glyphen)
    return fonts


FONTS = None


def _font(name):
    global FONTS
    if FONTS is None:
        FONTS = lade_schrift()
    return FONTS[name]


class Canvas:
    def __init__(self):
        self.buf = bytearray(b"\xff" * (ZEILE * W))

    def span(self, x, y0, y1, schwarz=True):
        """Spalte x von y0 bis y1-1 einfaerben."""
        if not 0 <= x < W:
            return
        y0, y1 = max(0, int(y0)), min(H, int(y1))
        base = (W - 1 - x) * ZEILE
        b = self.buf
        while y0 < y1:
            bit = y0 & 7
            n = min(8 - bit, y1 - y0)
            maske = (0xFF >> bit) & (0xFF << (8 - bit - n)) & 0xFF
            i = base + (y0 >> 3)
            b[i] = b[i] & ~maske & 0xFF if schwarz else b[i] | maske
            y0 += n

    def rect(self, x0, y0, x1, y1, schwarz=True):
        """Gefuelltes Rechteck inkl. Rand (wie PIL rectangle)."""
        for x in range(int(x0), int(x1) + 1):
            self.span(x, y0, y1 + 1, schwarz)

    def rahmen(self, x0, y0, x1, y1, w=1):
        self.rect(x0, y0, x1, y0 + w - 1); self.rect(x0, y1 - w + 1, x1, y1)
        self.rect(x0, y0, x0 + w - 1, y1); self.rect(x1 - w + 1, y0, x1, y1)

    def rund_rect(self, x0, y0, x1, y1, r, schwarz=True):
        for x in range(int(x0), int(x1) + 1):
            dx = max(0, x0 + r - x, x - (x1 - r))
            dy = r - (r * r - dx * dx) ** 0.5 if dx else 0
            self.span(x, y0 + dy, y1 + 1 - dy, schwarz)

    def polygon(self, pts, schwarz=True, punkte=False):
        """Gefuelltes Polygon. punkte=True: nur jedes 3. Pixel (wie das 'ausgeschaltete' Segment im Logo)."""
        xs = [p[0] for p in pts]
        for x in range(int(min(xs)), int(max(xs)) + 1):
            if punkte and x % 3:
                continue
            xc, ys = x + 0.5, []
            for (xa, ya), (xb, yb) in zip(pts, pts[1:] + pts[:1]):
                if (xa <= xc < xb) or (xb <= xc < xa):
                    ys.append(ya + (xc - xa) * (yb - ya) / (xb - xa))
            ys.sort()
            for ya, yb in zip(ys[::2], ys[1::2]):
                if punkte:
                    for y in range(int(ya + 0.5), int(yb + 0.5)):
                        if y % 3 == 0:
                            self.span(x, y, y + 1, schwarz)
                else:
                    self.span(x, ya + 0.5, yb + 0.5, schwarz)

    def text(self, x, y, s, font, schwarz=True):
        hoehe, glyphen = _font(font)
        for ch in s:
            vorschub, breite, data = glyphen.get(ch) or glyphen["?"]
            zeile, x0 = (breite + 7) // 8, int(x + 0.5)
            for gy in range(hoehe):
                for gx in range(breite):
                    if data[gy * zeile + gx // 8] & (0x80 >> (gx % 8)):
                        self.span(x0 + gx, y + gy, y + gy + 1, schwarz)
            x += vorschub


def textlength(s, font):
    glyphen = _font(font)[1]
    return sum((glyphen.get(ch) or glyphen["?"])[0] for ch in s)        # Summe der Vorschuebe


def center(c, y, s, font):
    c.text((W - textlength(s, font)) / 2, y, s, font)


# ---------------- Sieben-Segment (Uhr und Logo) ----------------
SEGMENTE = {"0": "abcdef", "1": "bc", "2": "abdeg", "3": "abcdg", "4": "bcfg", "5": "acdfg",
            "6": "acdefg", "7": "abc", "8": "abcdefg", "9": "abcdfg", "-": "g", " ": ""}


def segmente(welche, w, h, t, dx=0, dy=0):
    """Polygone der Segmente einer Ziffernzelle (Breite w, Hoehe h, Balkendicke 2t)."""
    g = 1.5
    def hz(yc, x0, x1): return [(x0, yc), (x0 + t, yc - t), (x1 - t, yc - t), (x1, yc), (x1 - t, yc + t), (x0 + t, yc + t)]
    def vt(xc, y0, y1): return [(xc, y0), (xc + t, y0 + t), (xc + t, y1 - t), (xc, y1), (xc - t, y1 - t), (xc - t, y0 + t)]
    seg = {"a": hz(0, g, w - g), "b": vt(w, g, h / 2 - g), "c": vt(w, h / 2 + g, h - g), "d": hz(h, g, w - g),
           "e": vt(0, h / 2 + g, h - g), "f": vt(0, g, h / 2 - g), "g": hz(h / 2, g, w - g)}
    return [[(x + dx, y + dy) for x, y in seg[k]] for k in welche]


def uhrzeit(c, text, y, w=36, h=58, t=4):
    """Grosse Uhrzeit 'HH:MM' als Sieben-Segment-Anzeige, waagrecht zentriert."""
    abstand, doppelpunkt = 14, 14
    breite = sum(doppelpunkt if ch == ":" else w + abstand for ch in text) - abstand
    x = (W - breite) / 2
    for ch in text:
        if ch == ":":
            for yy in (y + h * 0.3, y + h * 0.7):
                c.rect(x + 2, yy - 3, x + 8, yy + 3)
            x += doppelpunkt
            continue
        for p in segmente(SEGMENTE.get(ch, ""), w, h, t, x, y):
            c.polygon(p)
        x += w + abstand


# ---------------- Bildschirme (wie wecker.py der Pi-Version) ----------------
def screen_clock(now, cfg, state):
    c = Canvas()
    if state.get("snooze_until"):
        su = struct(state["snooze_until"])
        top = "Snooze bis %02d:%02d" % (su.tm_hour, su.tm_min)
    else:
        top = "Alarm %s %02d:%02d" % ("AN" if cfg["alarm_on"] else "AUS", cfg["alarm_h"], cfg["alarm_m"])
    c.text(8, 4, top, "txt")
    if now is None:                             # noch nie mit dem Internet synchronisiert
        uhrzeit(c, "--:--", 32)
        center(c, 104, "Uhrzeit fehlt - WLAN prüfen", "txt")
    else:
        uhrzeit(c, "%02d:%02d" % (now.tm_hour, now.tm_min), 32)
        center(c, 104, "%s, %02d.%02d.%d" % (TAGE[now.tm_wday], now.tm_mday, now.tm_mon, now.tm_year), "txt")
    return c


def screen_alarm(now):
    c = Canvas()
    center(c, 6, "AUFSTEHEN", "big")
    center(c, 46, "%02d:%02d" % (now.tm_hour, now.tm_min), "big")
    center(c, 88, "Touch = Snooze 9 min", "txt")
    center(c, 106, "Knopf = Alarm aus", "txt")
    return c


def screen_menu(items, sel, title="MENÜ"):
    c = Canvas()
    center(c, 3, title, "txt_b")
    first = max(0, min(sel - 2, len(items) - 5))
    for row, i in enumerate(range(first, min(first + 5, len(items)))):
        y = 23 + row * 20
        if i == sel:
            c.text(30, y, ">", "txt_b")
        c.text(48, y, items[i], "txt_b" if i == sel else "txt")
    return c


def screen_value(title, value, unit="%"):
    c = Canvas()
    center(c, 3, title, "txt_b")
    c.text(20, 32, "Wert: %d%s" % (value, unit), "txt")
    c.rahmen(20, 62, W - 20, 86, 2)
    x1 = 20 + int((W - 40) * value / 100)
    if x1 > 22:
        c.rect(22, 64, x1, 84)
    center(c, 104, "drehen = ändern, drücken = OK", "txt")
    return c


def screen_time(h, m, field):
    c = Canvas()
    center(c, 3, "WECKZEIT", "txt_b")
    c.text(20, 28, "Stunde einstellen:" if field == 0 else "Minute einstellen:", "txt")
    hs, ms = "%02d" % h, "%02d" % m
    x0 = (W - textlength(hs + ":" + ms, "big")) / 2
    y = 56
    c.text(x0, y, hs + ":" + ms, "big")
    if field == 0:
        ux0, ux1 = x0, x0 + textlength(hs, "big")
    else:
        ux0 = x0 + textlength(hs + ":", "big")
        ux1 = ux0 + textlength(ms, "big")
    c.rect(ux0, y + 36, ux1, y + 39)
    return c


def screen_wlan(netz, passwort, ip):
    c = Canvas()
    center(c, 3, "WLAN EINRICHTEN", "txt_b")
    c.text(10, 26, "1. Handy mit WLAN verbinden:", "txt")
    c.text(26, 44, netz + "  /  " + passwort, "txt_b")
    c.text(10, 66, "2. Im Browser öffnen:", "txt")
    c.text(26, 84, "http://" + ip, "txt_b")
    center(c, 108, "Knopf = abbrechen", "txt")
    return c


def screen_logo():
    c = Canvas()
    c.rund_rect(70, 6, 226, 122, 20)
    s, ox, oy = 1.3, 148 - 44 * 1.3, 64 - 28 * 1.3
    def tf(poly): return [(ox + x * s, oy + y * s) for x, y in poly]
    aus = segmente("abfg", 30, 56, 4) + segmente("bcd", 30, 56, 4, 44)
    an = segmente("cde", 30, 56, 4) + segmente("aefg", 30, 56, 4, 44)
    an += [[(88, 1.5), (92, 5.5), (92, 36), (88, 40), (84, 36), (84, 5.5)], [(84, 48), (92, 48), (92, 56), (84, 56)]]
    for p in aus:
        c.polygon(tf(p), schwarz=False, punkte=True)
    for p in an:
        c.polygon(tf(p), schwarz=False)
    return c


_UMKEHR = bytes(sum(((i >> k) & 1) << (7 - k) for k in range(8)) for i in range(256))   # Bits eines Bytes umgekehrt


def drehen(buf):
    """Bild um 180 Grad drehen (Display steht auf dem Kopf): Bytefolge und Bits umkehren."""
    return bytes(_UMKEHR[x] for x in reversed(buf))
