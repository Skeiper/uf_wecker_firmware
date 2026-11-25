"""Am PC ausfuehren (braucht Pillow + DejaVu-Schriften): erzeugt ../schrift.bin fuer den Wecker.
Gleiche Schriften und Groessen wie die Pi-Version (wecker.py), ohne Kantenglaettung wie dort im 1-Bit-Bild."""
import os, struct
from PIL import Image, ImageDraw, ImageFont

DEJAVU = "/usr/share/fonts/truetype/dejavu/"
SCHRIFTEN = [("txt", "DejaVuSans.ttf", 15), ("txt_b", "DejaVuSans-Bold.ttf", 15), ("big", "DejaVuSans-Bold.ttf", 30)]
ZEICHEN = [chr(c) for c in range(32, 127)] + list("ÄÖÜäöüß°–")


def baue():
    out = bytearray()
    for name, datei, groesse in SCHRIFTEN:
        f = ImageFont.truetype(DEJAVU + datei, groesse)
        hoehe = sum(f.getmetrics())
        out += b"F" + bytes((len(name),)) + name.encode() + bytes((hoehe,)) + struct.pack("<H", len(ZEICHEN))
        for ch in ZEICHEN:
            vorschub = f.getlength(ch)                     # Bruchteile behalten -> gleichmaessige Abstaende
            breite = max(1, int(vorschub) + 2)              # Bild etwas breiter: manche Zeichen ragen ueber
            img = Image.new("1", (breite, hoehe), 0)
            ImageDraw.Draw(img).text((0, 0), ch, font=f, fill=1)
            px = img.load()
            zeile = (breite + 7) // 8
            data = bytearray(zeile * hoehe)
            for y in range(hoehe):
                for x in range(breite):
                    if px[x, y]:
                        data[y * zeile + x // 8] |= 0x80 >> (x % 8)
            out += struct.pack("<HBB", ord(ch), round(vorschub * 4), breite) + data
    ziel = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "schrift.bin")
    open(ziel, "wb").write(out)
    print(ziel, len(out), "Bytes")


if __name__ == "__main__":
    baue()
