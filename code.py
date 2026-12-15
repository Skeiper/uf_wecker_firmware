"""uf! - Wecker auf ESP32-S3-Zero mit CircuitPython (Box- und Wolken-Variante).
Hardware: Box = Waveshare 2,9" E-Paper V2 + Universal Driver HAT, Wolke = LED-Matrix MAX7219 32 x 8;
beide: MAX98357A, EN2424-Drehgeber, TTP223, NeoPixel, DCF77-Funkmodul, Uhr DS3231.
Zeit: Funk (DCF77) stellt die Uhr, DS3231 haelt sie, WLAN nur als Ersatz (WLAN stoert den Funkempfang).
WLAN einrichten: Menue "WLAN" (Hotspot + Handy) oder am PC settings.toml auf dem Laufwerk CIRCUITPY bearbeiten.
Update: Menue "Update" holt das Programm aus dem oeffentlichen Repo UPDATE_QUELLE."""
import os
import time
import gc
import microcontroller
import busio
import rotaryio
import keypad
import neopixel
import rtc
import storage
import supervisor
import audiobusio
import audiocore
import audiomixer
import wifi
import socketpool
import adafruit_ntp
from adafruit_httpserver import Server, Response, GET, POST

import bildschirm
import ds3231
import funkzeit
import logik
import matrix
import speicher
import webseite
import zeit
from epd2in9_v2 import EPD

try:
    import audiomp3                      # eigene MP3-Toene, falls die Firmware es kann
except ImportError:
    audiomp3 = None

# ---------------- Pins (ESP32-S3-Zero; GPIO21 = Board-LED) ----
P = microcontroller.pin
PIN_EPD_BUSY, PIN_EPD_RST, PIN_EPD_DC = P.GPIO1, P.GPIO2, P.GPIO3
PIN_EPD_CS, PIN_EPD_CLK, PIN_EPD_DIN = P.GPIO4, P.GPIO5, P.GPIO6     # Wolke: LED-Matrix CS, CLK, DIN
PIN_I2S_BCLK, PIN_I2S_LRC, PIN_I2S_DIN = P.GPIO7, P.GPIO8, P.GPIO9
PIN_ENC_A, PIN_ENC_B, PIN_ENC_SW = P.GPIO10, P.GPIO11, P.GPIO12
PIN_LED = P.GPIO13
PIN_TOUCH = P.GPIO44                     # Pin "RX"
PIN_DCF = P.GPIO43                       # Pin "TX" (Boot-Ausgaben, darum 1 kOhm im Draht zum Funkmodul)
PIN_SDA, PIN_SCL = P.GPIO17, P.GPIO18    # Pads an der Modul-Unterseite

VARIANTE = os.getenv("WECKER_VARIANTE", "box")
DREHEN = os.getenv("WECKER_DREHEN", 0) in (1, "1", True)
TOENE = "toene"
FULL_REFRESH_EVERY = 60                  # nach so vielen Teil-Aktualisierungen eine volle (gegen Geisterbilder)
WLAN_RETRY_S = 600
UPDATE_QUELLE = "https://api.github.com/repos/Skeiper/uf_wecker_firmware/contents?ref=main"
FUNK_WARTEN_S = 25 * 3600               # so lange ohne Funk, dann WLAN als Ersatz
FUNK_WARTEN_START_S = 600               # ohne gueltige Zeit nur 10 min auf den Funk warten


# ---------------- Ton ----------------
class Ton:
    # shortcut: Pegel-Obergrenze schuetzt die 1-W-Lautsprecher am 3-W-Verstaerker; mit staerkeren Lautsprechern erhoehen
    MAX_PEGEL = 0.6
    RAMPE_S = 60                         # so lange wird der Weckton lauter

    def __init__(self):
        self.i2s = audiobusio.I2SOut(PIN_I2S_BCLK, PIN_I2S_LRC, PIN_I2S_DIN)
        self.mixer = self.datei = self.ende = self.rampe = None
        self.ziel = 70

    def namen(self):
        try:
            dateien = sorted(os.listdir(TOENE))
        except OSError:
            return []
        return [f.rsplit(".", 1)[0] for f in dateien
                if not f.startswith(".") and (f.lower().endswith(".wav") or (audiomp3 and f.lower().endswith(".mp3")))]

    def _pfad(self, name):
        for f in os.listdir(TOENE):
            if f.rsplit(".", 1)[0] == name:
                return TOENE + "/" + f
        return TOENE + "/Glocken.wav"

    def _spielen(self, name):
        self._aus()
        for wahl in (name, "Glocken"):           # kaputte eigene Datei -> trotzdem wecken
            try:
                pfad = self._pfad(wahl)              # im try: fehlender Ordner toene darf nicht abstuerzen
                self.datei = open(pfad, "rb")
                if pfad.lower().endswith(".mp3"):
                    s = audiomp3.MP3Decoder(self.datei)
                else:
                    s = audiocore.WaveFile(self.datei)
                self.mixer = audiomixer.Mixer(voice_count=1, sample_rate=s.sample_rate, channel_count=s.channel_count,
                                              bits_per_sample=s.bits_per_sample, samples_signed=True, buffer_size=4096)
                self.i2s.play(self.mixer)
                self.mixer.voice[0].level = 0        # Stimme startet sonst mit voller Stufe
                self.mixer.voice[0].play(s, loop=True)
                return
            except (OSError, ValueError, AttributeError) as e:
                print("Ton", wahl, "geht nicht:", e)
                self._aus()

    def _pegel(self, prozent):
        if self.mixer:
            self.mixer.voice[0].level = max(0, min(100, prozent)) / 100 * self.MAX_PEGEL

    def start(self, name, volume):
        self._spielen(name)
        self.ziel, self.rampe = volume, time.monotonic()
        self._pegel(0)

    def preview(self, name, volume, seconds=4):
        self._spielen(name)
        self._pegel(volume)
        self.ende = time.monotonic() + seconds

    def set_volume(self, v):
        if self.rampe is None:
            self._pegel(v)

    def stop(self):
        self._aus()

    def stop_preview(self):
        if self.ende is not None:
            self._aus()

    def _aus(self):
        if self.i2s.playing:
            self.i2s.stop()
        if self.datei:
            self.datei.close()
        self.mixer = self.datei = self.ende = self.rampe = None

    def update(self, t):
        if self.ende is not None and t > self.ende:
            self._aus()
        if self.rampe is not None:
            k = min(1.0, (t - self.rampe) / self.RAMPE_S)
            self._pegel(self.ziel * k * k)       # quadratisch: das Ohr hoert logarithmisch, linear klaenge sofort laut


# ---------------- Licht ----------------
if VARIANTE == "wolke":                  # 3 Sticks RGB in Kette, Wolke gluehen lassen
    pixels = neopixel.NeoPixel(PIN_LED, 24, pixel_order=neopixel.GRB, auto_write=False)
    FARBE, MAX_HELL = (255, 120, 40), 0.7
else:                                    # 1 Stick RGBW kaltweiss ueber dem Display, mit Rot/Gruen waermer gemischt
    pixels = neopixel.NeoPixel(PIN_LED, 8, pixel_order=neopixel.GRBW, auto_write=False)
    FARBE, MAX_HELL = (90, 30, 0, 255), 0.6
# MAX_HELL begrenzt den Strom, damit ein 2-A-Netzteil auch beim Wecken mit vollem Ton reicht


def licht(stufe):
    pixels.brightness = stufe * MAX_HELL
    pixels.fill(FARBE)
    pixels.show()


# ---------------- Display ----------------
class Anzeige:
    def __init__(self):
        spi = busio.SPI(PIN_EPD_CLK, MOSI=PIN_EPD_DIN)
        self.epd = EPD(spi, PIN_EPD_CS, PIN_EPD_DC, PIN_EPD_RST, PIN_EPD_BUSY)
        self.last = None
        self.partials = 0

    def show(self, canvas, full=False):
        buf = bildschirm.drehen(canvas.buf) if DREHEN else bytes(canvas.buf)
        if not full and buf == self.last:
            return
        if full or self.last is None or self.partials >= FULL_REFRESH_EVERY:
            self.epd.display_base(buf)
            self.partials = 0
        else:
            self.epd.display_partial(buf)
            self.partials += 1
        self.epd.sleep()                 # Panel nicht dauernd unter Spannung lassen
        self.last = buf

    def tick(self, t, now, alarm):
        pass


class MatrixAnzeige:
    """LED-Matrix der Wolke: zu breite Bilder laufen durch, nachts gedimmt."""
    SCHRITT_S = 0.08
    # shortcut: feste Nachtzeit 22-7 Uhr; wenn gewuenscht, ins Menue nehmen
    NACHT, TAG, ALARM = 0, 6, 15                 # Helligkeitsstufen 0-15
    AUFFRISCHEN_S = 2                            # Einstellungen und Bild neu senden (gegen Flackern ohne Pegelwandler)

    def __init__(self):
        self.m = matrix.Max7219(busio.SPI(PIN_EPD_CLK, MOSI=PIN_EPD_DIN), PIN_EPD_CS)
        self.bild, self.pos, self.naechst, self.stufe = [0] * matrix.W, 0, 0, None
        self.frisch = 0

    def show(self, bild, full=False):
        self.bild = bild + [0] * 8 if len(bild) > matrix.W else (bild + [0] * matrix.W)[:matrix.W]   # Luecke im Lauftext
        self.pos, self.naechst = 0, time.monotonic() + 1.0
        self._zeigen()

    def _zeigen(self):
        n = len(self.bild)
        sp = [self.bild[(self.pos + i) % n] for i in range(matrix.W)]
        self.m.zeigen(matrix.drehen(sp) if DREHEN else sp)

    def tick(self, t, now, alarm):
        nacht = now is not None and (now.tm_hour >= 22 or now.tm_hour < 7)
        stufe = self.ALARM if alarm else (self.NACHT if nacht else self.TAG)
        if stufe != self.stufe:
            self.m.hell(stufe)
            self.stufe = stufe
        if len(self.bild) > matrix.W and t >= self.naechst:
            self.pos, self.naechst = (self.pos + 1) % len(self.bild), t + self.SCHRITT_S
            self._zeigen()
        if t >= self.frisch:
            self.frisch = t + self.AUFFRISCHEN_S
            self.m.auffrischen()
            self._zeigen()


# ---------------- WLAN und Uhrzeit ----------------
def zugaenge(daten):
    """Bekannte WLANs: vom Handy eingerichtet (NVM), settings.toml vom PC gewinnt bei gleichem Namen."""
    z = dict(daten.get("wifi", {}))
    ssid = os.getenv("WIFI_SSID")
    if ssid:
        z[ssid] = os.getenv("WIFI_PASSWORD", "")
    return z


def verbinden(daten):
    wifi.radio.enabled = True
    if wifi.radio.connected:
        return True
    bekannt = zugaenge(daten)
    if not bekannt:
        return False
    try:
        sichtbar = {n.ssid for n in wifi.radio.start_scanning_networks()}
    finally:
        wifi.radio.stop_scanning_networks()
    for ssid in sorted(bekannt, key=lambda s: s not in sichtbar):   # sichtbare zuerst, versteckte danach
        try:
            wifi.radio.connect(ssid, bekannt[ssid], timeout=10)
            return True
        except (ConnectionError, OSError) as e:
            print("WLAN", ssid, "geht nicht:", e)
    return False


def zeit_holen():
    try:
        ntp = adafruit_ntp.NTP(socketpool.SocketPool(wifi.radio), tz_offset=0)
        return int(time.mktime(ntp.datetime))       # CircuitPython: mktime ohne Zeitzone = UTC
    except (OSError, RuntimeError, ValueError) as e:
        print("Zeit holen geht nicht:", e)
        return None


def stellen(utc, i2c):
    """Interne Uhr (UTC, zeit.py rechnet Ortszeit) und DS3231 stellen."""
    rtc.RTC().datetime = zeit.struct(utc)
    if i2c:
        try:
            ds3231.schreiben(i2c, utc)
        except (OSError, RuntimeError) as e:
            print("DS3231 schreiben geht nicht:", e)


def uhr_starten():
    """DS3231 oeffnen und die Zeit daraus uebernehmen. -> (i2c oder None, Zeit gueltig)"""
    try:
        i2c = busio.I2C(PIN_SCL, PIN_SDA)
        utc = ds3231.lesen(i2c)
    except (OSError, RuntimeError, ValueError) as e:     # nicht angeschlossen / keine Pull-ups
        print("Keine Uhr DS3231:", e)
        return None, False
    if utc is not None:
        rtc.RTC().datetime = zeit.struct(utc)
    return i2c, utc is not None


def _feld(form, name):
    """Formularfeld roh lesen: neuere adafruit_httpserver maskieren sonst HTML (aus & im Passwort wird &amp;)."""
    try:
        return form.get(name, safe=False)
    except TypeError:                    # aeltere Version kennt 'safe' nicht und maskiert auch nicht
        return form.get(name)


class Einrichtung:
    """Hotspot 'uf-Wecker' mit Zufallspasswort (steht auf dem Display) und Einrichtungsseite."""
    NETZ = "uf-Wecker"

    def __init__(self, daten, speichern):
        self.daten, self.speichern, self.fertig = daten, speichern, False
        wifi.radio.enabled = True
        try:
            self.netze = sorted({n.ssid for n in wifi.radio.start_scanning_networks() if n.ssid})
        finally:
            wifi.radio.stop_scanning_networks()
        self.passwort = "%08d" % (int.from_bytes(os.urandom(4), "little") % 100_000_000)
        wifi.radio.start_ap(self.NETZ, self.passwort)
        self.ip = str(wifi.radio.ipv4_address_ap)
        self.server = Server(socketpool.SocketPool(wifi.radio), debug=False)
        self.server.route("/", [GET, POST])(self.seite)
        self.server.start(self.ip, 80)
        # shortcut: kein DNS-Umleiten, Handy oeffnet die Seite nicht von selbst; Adresse steht auf dem Display

    def seite(self, request):
        if request.method == POST:
            f = request.form_data
            ergebnis = webseite.pruefen(_feld(f, "ssid"), _feld(f, "ssid_frei"), _feld(f, "pw"))
            if isinstance(ergebnis, str):
                return Response(request, webseite.formular(self.netze, ergebnis), content_type="text/html")
            ssid, pw = ergebnis
            self.daten.setdefault("wifi", {})[ssid] = pw
            self.speichern()
            self.fertig = True
            return Response(request, webseite.antwort(ssid), content_type="text/html")
        return Response(request, webseite.formular(self.netze), content_type="text/html")

    def poll(self):
        try:
            self.server.poll()
        except OSError as e:
            print("Webseite:", e)

    def stop(self):
        self.server.stop()
        wifi.radio.stop_ap()


# ---------------- Update ----------------
def update(daten):
    """Programmdateien aus UPDATE_QUELLE holen. Erst alles als .neu laden, dann tauschen:
    bricht unterwegs etwas ab, bleibt das alte Programm unveraendert."""
    if not verbinden(daten):
        return False
    import ssl
    import adafruit_requests
    http = adafruit_requests.Session(socketpool.SocketPool(wifi.radio), ssl.create_default_context())
    kopf = {"User-Agent": "uf-wecker"}           # GitHub verlangt einen
    neu = []
    try:
        r = http.get(UPDATE_QUELLE, headers=kopf)
        if r.status_code != 200:
            raise ValueError("Liste: HTTP %d" % r.status_code)
        liste = [f for f in r.json() if f["type"] == "file" and (f["name"].endswith(".py") or f["name"] == "schrift.bin")]
        r.close()
        if "code.py" not in [f["name"] for f in liste]:
            raise ValueError("kein code.py in der Quelle")
        for f in liste:
            r = http.get(f["download_url"], headers=kopf)
            if r.status_code != 200:
                raise ValueError("%s: HTTP %d" % (f["name"], r.status_code))
            n = 0
            neu.append(f["name"])
            with open(f["name"] + ".neu", "wb") as d:
                for stueck in r.iter_content(1024):
                    d.write(stueck)
                    n += len(stueck)
            r.close()
            if n != f["size"]:
                raise ValueError("%s unvollstaendig (%d von %d Bytes)" % (f["name"], n, f["size"]))
    except (OSError, RuntimeError, ValueError, KeyError) as e:
        print("Update geht nicht:", e)
        for name in neu:
            try:
                os.remove(name + ".neu")
            except OSError:
                pass
        return False
    for name in neu:
        try:
            os.remove(name)                       # FAT: rename ueberschreibt nicht
        except OSError:
            pass
        os.rename(name + ".neu", name)
    return True


# ---------------- Hauptprogramm ----------------
def main(max_runden=None):
    nvm = microcontroller.nvm
    daten = speicher.lesen(nvm)

    def speichern(cfg=None):
        if cfg is not None:
            daten["cfg"] = cfg
        speicher.schreiben(nvm, daten)

    ton, anzeige = Ton(), (MatrixAnzeige() if VARIANTE == "wolke" else Anzeige())
    wk = logik.Wecker(daten.get("cfg", {}), ton, licht, speichern)
    if VARIANTE == "wolke":
        wk.bild = matrix
    enc = rotaryio.IncrementalEncoder(PIN_ENC_A, PIN_ENC_B)       # EN2424: 1 Schritt pro Rastung
    pos = enc.position
    knopf = keypad.Keys((PIN_ENC_SW,), value_when_pressed=False, pull=True)
    touch = keypad.Keys((PIN_TOUCH,), value_when_pressed=True, pull=False)

    if not storage.getmount("/").readonly:       # boot.py hat das Laufwerk fuer ein Update freigegeben
        wk.mode, wk.update_text = "update", "Lade..."
        anzeige.show(wk.render(None), full=True)
        wk.update_text = "Fertig" if update(daten) else "Fehler"
        anzeige.show(wk.render(None), full=True)
        time.sleep(3)
        microcontroller.reset()                   # normaler Start, Laufwerk wieder fuer den PC

    anzeige.show(wk.bild.screen_logo(), full=True)
    licht(1.0); time.sleep(0.5); licht(0)                         # kurzer Lichttest beim Start
    if not zugaenge(daten):
        wk.mode, wk.last_input = "wlan", time.monotonic()         # erstes Einschalten: gleich einrichten

    i2c, zeit_ok = uhr_starten()
    dcf = keypad.Keys((PIN_DCF,), value_when_pressed=False, pull=True)   # pull: viele Module haben Open-Collector
    funk = (funkzeit.Empfang(True), funkzeit.Empfang(False))
    gestellt, naechster_versuch = time.monotonic(), 0
    einrichtung, last_hour, prev_mode = None, None, None
    runde = 0
    while max_runden is None or runde < max_runden:
        runde += 1
        t = time.monotonic()
        p = enc.position
        while p != pos:
            schritt = 1 if p > pos else -1
            pos += schritt
            wk.handle("rot", schritt, t)
        for keys, name in ((knopf, "press"), (touch, "touch")):
            ev = keys.events.get()
            while ev:
                if ev.pressed:
                    wk.handle(name, None, t)
                ev = keys.events.get()

        ev = dcf.events.get()                    # Flanken mit Zeitstempel, auch waehrend das Display zeichnet
        while ev:
            for f in funk:
                f.flanke(not ev.pressed, ev.timestamp)
                if f.ergebnis:
                    utc, ms = f.ergebnis
                    f.ergebnis = None
                    stellen(utc + round(((supervisor.ticks_ms() - ms) % funkzeit.WRAP) / 1000), i2c)
                    zeit_ok, gestellt, wk.dirty = True, t, True
                    print("Zeit per Funk gestellt")
            ev = dcf.events.get()

        # WLAN nur als Ersatz, wenn der Funk zu lange nichts liefert; nur in der Uhr-Anzeige (blockiert bis ~10 s)
        warten = FUNK_WARTEN_S if zeit_ok else FUNK_WARTEN_START_S
        if wk.mode == "clock" and t >= naechster_versuch and t - gestellt >= warten:
            utc = zeit_holen() if verbinden(daten) else None
            if utc is not None:
                stellen(utc, i2c)
                zeit_ok, gestellt = True, t
            else:
                naechster_versuch = t + WLAN_RETRY_S
            wifi.radio.enabled = False           # WLAN aus, sonst stoert es den Funk
            wk.dirty = True

        if wk.mode == "wlan" and einrichtung is None:
            einrichtung = Einrichtung(daten, speichern)
            wk.dirty = True
        if einrichtung:
            einrichtung.poll()
            if einrichtung.fertig:
                wk.mode, wk.dirty, naechster_versuch, gestellt = "clock", True, 0, -FUNK_WARTEN_S
            if wk.mode != "wlan":
                einrichtung.stop()
                einrichtung = None

        now, epoch = zeit.ortszeit() if zeit_ok else (None, 0)
        wk.tick(now, epoch, t)
        ton.update(t)
        anzeige.tick(t, now, wk.mode == "alarm")

        if wk.dirty:
            wk.dirty = False
            hour = now.tm_hour if now else None
            full = wk.mode == "clock" and (hour != last_hour or prev_mode != "clock")
            wlan = (Einrichtung.NETZ, einrichtung.passwort, einrichtung.ip) if einrichtung else None
            anzeige.show(wk.render(now, wlan), full=full)
            if wk.mode == "clock":
                last_hour = hour
            prev_mode = wk.mode
            gc.collect()
        if wk.mode == "update":                  # Neustart, boot.py gibt dann das Laufwerk zum Schreiben frei
            nvm[-1] = speicher.UPDATE
            microcontroller.reset()
        time.sleep(0.02)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        if supervisor.runtime.usb_connected:  # am PC: stehen bleiben, damit man den Fehler lesen kann
            raise
        print("Absturz, Neustart in 5 s:", repr(e))   # sonst bleibt der Wecker bis zum Ausstecken stehen
        time.sleep(5)
        microcontroller.reset()
