"""Tests am PC fuer die ESP32-Software (ohne Hardware). Ausfuehren: python3 pc/test_esp32.py (im Ordner esp32).
Prueft Zeitzone, Wecklogik, NVM-Speicher, Einrichtungsseite und einen Durchlauf von code.py mit Attrappen."""
import os, sys, time, types
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

HIER = os.path.dirname(os.path.abspath(__file__))
os.chdir(os.path.join(HIER, ".."))
sys.path.insert(0, os.getcwd())
import zeit, logik, speicher, webseite, funkzeit, ds3231  # noqa: E402


# ---------------- Zeitzone ----------------
def test_sommerzeit_wie_zoneinfo():
    zh = ZoneInfo("Europe/Zurich")
    t = int(datetime(2026, 1, 1, tzinfo=timezone.utc).timestamp())
    ende = int(datetime(2033, 1, 1, tzinfo=timezone.utc).timestamp())
    while t < ende:
        soll = int(datetime.fromtimestamp(t, zh).utcoffset().total_seconds())
        assert zeit.offset(zeit.struct(t)) == soll, datetime.fromtimestamp(t, timezone.utc)
        t += 1800


# ---------------- Wecklogik ----------------
class FakeTon:
    def __init__(self): self.laeuft = None; self.log = []
    def namen(self): return ["Glocken", "Melodie", "Piepser"]
    def start(self, name, vol): self.laeuft = name; self.log.append(("start", name, vol))
    def stop(self): self.laeuft = None
    def preview(self, name, vol, seconds=4): self.log.append(("preview", name))
    def stop_preview(self): pass
    def set_volume(self, v): pass


def neuer_wecker(**cfg):
    ton, gespeichert, licht = FakeTon(), [], []
    wk = logik.Wecker(cfg, ton, licht.append, lambda c: gespeichert.append(dict(c)))
    return wk, ton, gespeichert, licht


def lokal(h, m, s=0, tag=25):
    epoch = int(datetime(2026, 11, tag, h, m, s, tzinfo=timezone.utc).timestamp())   # "Ortszeit"-Sekunden
    return zeit.struct(epoch), epoch


def test_alarm_snooze_und_aus():
    wk, ton, _, licht = neuer_wecker(alarm_h=6, alarm_m=30)
    wk.tick(*lokal(6, 29, 50), t=100)
    assert wk.mode == "clock"
    wk.tick(*lokal(6, 30, 5), t=115)
    assert wk.mode == "alarm" and ton.laeuft == "Glocken" and licht[-1] > 0
    wk.handle("touch", None, 120)                                  # Snooze
    assert wk.mode == "clock" and ton.laeuft is None
    assert zeit.struct(wk.state["snooze_until"])[3:5] == (6, 39)
    wk.tick(*lokal(6, 30, 40), t=150)
    assert wk.mode == "clock", "gleiche Minute darf nicht erneut wecken"
    wk.tick(*lokal(6, 39, 0), t=660)
    assert wk.mode == "alarm"
    wk.handle("press", None, 670)                                  # Alarm aus
    assert wk.mode == "clock" and wk.state["snooze_until"] is None and licht[-1] == 0
    wk.tick(*lokal(6, 39, 30), t=700)
    assert wk.mode == "clock"


def test_ohne_uhrzeit_kein_alarm():
    wk, ton, _, _ = neuer_wecker(alarm_h=0, alarm_m=0)
    wk.tick(None, 0, t=10)
    assert wk.mode == "clock" and ton.laeuft is None


def test_alarm_stoppt_nach_15_min():
    wk, ton, _, _ = neuer_wecker(alarm_h=7, alarm_m=0)
    wk.tick(*lokal(7, 0), t=0)
    assert wk.mode == "alarm"
    wk.tick(*lokal(7, 15, 30), t=15 * 60 + 30)
    assert wk.mode == "clock" and ton.laeuft is None


def test_menue_zeitablauf_speichert_lautstaerke():
    wk, _, gespeichert, _ = neuer_wecker(volume=70)
    wk.handle("press", None, 0)                                    # Menue
    wk.handle("rot", logik.Wecker.MENU.index("Lautstärke"), 1)
    wk.handle("press", None, 1)                                    # Lautstaerke
    wk.handle("rot", -1, 2); wk.handle("rot", -1, 3)
    wk.tick(*lokal(12, 0), t=40)                                   # 30 s ohne Eingabe
    assert wk.mode == "clock" and gespeichert[-1]["volume"] == 60


def test_weckzeit_einstellen():
    wk, _, gespeichert, _ = neuer_wecker(alarm_h=6, alarm_m=30, alarm_on=False)
    wk.handle("press", None, 0)
    wk.handle("press", None, 2)                                    # Weckzeit (erster Punkt)
    wk.handle("rot", 1, 3); wk.handle("press", None, 4)            # Stunde 7
    wk.handle("rot", -5, 5); wk.handle("press", None, 6)           # Minute 25
    assert gespeichert[-1]["alarm_h"] == 7 and gespeichert[-1]["alarm_m"] == 25 and gespeichert[-1]["alarm_on"]


def test_menue_wlan_und_abbrechen():
    wk, _, _, _ = neuer_wecker()
    wk.handle("press", None, 0)
    wk.handle("rot", logik.Wecker.MENU.index("Einstellungen"), 1)
    wk.handle("press", None, 1)
    wk.handle("rot", logik.Wecker.SETTINGS.index("WLAN"), 1)
    wk.handle("press", None, 2)
    assert wk.mode == "wlan"
    wk.tick(*lokal(12, 0), t=100)
    assert wk.mode == "wlan", "Einrichtung laeuft nicht nach 30 s ab"
    wk.handle("press", None, 101)
    assert wk.mode == "clock"


def test_untermenue_einstellungen():
    wk, _, _, licht = neuer_wecker(light=40)
    wk.handle("press", None, 0)
    wk.handle("rot", logik.Wecker.MENU.index("Einstellungen"), 1)
    wk.handle("press", None, 2)
    assert wk.mode == "settings" and wk.sel == 0
    wk.handle("press", None, 3)                                    # Licht
    assert wk.mode == "light" and licht[-1] > 0
    wk.handle("rot", 2, 4); wk.handle("press", None, 5)
    assert wk.mode == "settings" and wk.cfg["light"] == 50, "zurueck ins Untermenue"
    wk.handle("rot", logik.Wecker.SETTINGS.index("Zurück"), 6); wk.handle("press", None, 7)
    assert wk.mode == "menu" and logik.Wecker.MENU[wk.sel] == "Einstellungen"
    wk.handle("rot", 1, 8); wk.handle("press", None, 9)            # Zurück im Hauptmenue
    assert wk.mode == "clock"
    wk.mode, wk.sel = "settings", 0
    wk.tick(*lokal(12, 0), t=100)
    assert wk.mode == "clock", "Untermenue laeuft nach 30 s ab"


def test_menue_update():
    wk, _, _, _ = neuer_wecker()
    wk.handle("press", None, 0)
    wk.handle("rot", logik.Wecker.MENU.index("Einstellungen"), 1)
    wk.handle("press", None, 1)
    wk.handle("rot", logik.Wecker.SETTINGS.index("Update"), 1)
    wk.handle("press", None, 2)
    assert wk.mode == "update"
    wk.handle("press", None, 3)
    assert wk.mode == "update", "waehrend des Updates keine Bedienung"


def test_alle_bildschirme_zeichnen():
    wk, _, _, _ = neuer_wecker()
    now, _ = lokal(6, 30)
    for mode in ("clock", "alarm", "menu", "settings", "volume", "light", "tone", "wlan", "update"):
        wk.mode = mode
        assert len(wk.render(now, ("uf-Wecker", "12345678", "192.168.4.1")).buf) == 4736
    wk.mode = "time"; wk.edit = {"h": 6, "m": 30, "f": 1}
    wk.render(now)
    wk.mode = "clock"
    wk.render(None)


# ---------------- Speicher ----------------
class ZaehlNVM(bytearray):
    schreibvorgaenge = 0
    def __setitem__(self, k, v):
        ZaehlNVM.schreibvorgaenge += 1
        super().__setitem__(k, v)


def test_speicher():
    nvm = ZaehlNVM(8192)
    assert speicher.lesen(nvm) == {}
    daten = {"cfg": {"volume": 55}, "wifi": {"Heim": "pa&ss\"wort"}}
    speicher.schreiben(nvm, daten)
    assert speicher.lesen(nvm) == daten
    vorher = ZaehlNVM.schreibvorgaenge
    speicher.schreiben(nvm, daten)
    assert ZaehlNVM.schreibvorgaenge == vorher, "unveraendert -> kein Schreiben"
    nvm[5] = ord("{"); nvm[6] = ord("x")                            # kaputt
    assert speicher.lesen(nvm) == {}
    try:
        speicher.schreiben(bytearray(20), daten)
        raise AssertionError("zu gross muss Fehler geben")
    except ValueError:
        pass


# ---------------- Einrichtungsseite ----------------
def test_webseite():
    seite = webseite.formular(['<script>alert(1)</script>', 'Heim "5G"'])
    assert "<script>" not in seite and "&lt;script&gt;" in seite and "&quot;5G&quot;" in seite
    assert webseite.pruefen("Heim", "", "geheim123") == ("Heim", "geheim123")
    assert webseite.pruefen("Heim", "  Versteckt ", "") == ("Versteckt", "")
    assert isinstance(webseite.pruefen("", "", "x"), str)
    assert isinstance(webseite.pruefen("Heim", "", "kurz"), str)
    assert isinstance(webseite.pruefen("x" * 33, "", ""), str)


# ---------------- Funkzeit DCF77 und Uhr DS3231 ----------------
def dcf_bits(utc):
    """Bits einer Minute, wie der Sender sie vor der Minute utc (Ortszeit Schweiz) schickt."""
    lok = zeit.struct(utc + zeit.offset(zeit.struct(utc)))
    sommer = zeit.offset(zeit.struct(utc)) == 7200
    def bcd(n, gew):
        out = []
        for g in reversed(gew):
            out.insert(0, 1 if n >= g else 0); n -= g if n >= g else 0
        return out
    b = [0] * 17 + [int(sommer), int(not sommer), 0, 1]
    mi = bcd(lok.tm_min, (1, 2, 4, 8, 10, 20, 40)); b += mi + [sum(mi) % 2]
    h = bcd(lok.tm_hour, (1, 2, 4, 8, 10, 20)); b += h + [sum(h) % 2]
    dat = (bcd(lok.tm_mday, (1, 2, 4, 8, 10, 20)) + bcd(lok.tm_wday + 1, (1, 2, 4))
           + bcd(lok.tm_mon, (1, 2, 4, 8, 10)) + bcd(lok.tm_year - 2000, (1, 2, 4, 8, 10, 20, 40, 80)))
    return b + dat + [sum(dat) % 2]


def senden(empfaenger, utc0, minuten, ms0=1000, puls_pegel=True, stoerung=None):
    """Flanken fuer mehrere Minuten an die Empfaenger; Minute k beginnt bei ms0 + k*60000."""
    for k in range(minuten):
        bits = dcf_bits(utc0 + 60 * (k + 1))
        for sek, bit in enumerate(bits):
            ms = ms0 + k * 60000 + sek * 1000
            if stoerung and (k, sek) == stoerung:
                ms += 400
            for e in empfaenger:
                e.flanke(puls_pegel, ms % funkzeit.WRAP)
                e.flanke(not puls_pegel, (ms + (200 if bit else 100)) % funkzeit.WRAP)
    for e in empfaenger:                                            # Puls der Sekunde 0 nach der letzten Marke
        e.flanke(puls_pegel, (ms0 + minuten * 60000) % funkzeit.WRAP)


def test_funkzeit():
    for jahr_monat in ((2026, 11), (2027, 7)):                      # Winter- und Sommerzeit
        utc0 = int(datetime(*jahr_monat, 28, 21, 13, tzinfo=timezone.utc).timestamp())
        assert funkzeit.dekodieren(dcf_bits(utc0)) == utc0
        richtig, falsch = funkzeit.Empfang(True), funkzeit.Empfang(False)
        senden([richtig, falsch], utc0 - 180, 3)
        assert richtig.ergebnis == (utc0, 1000 + 180000), richtig.ergebnis
        assert falsch.ergebnis is None, "falsche Polaritaet darf nichts liefern"
    e = funkzeit.Empfang(False)                                     # invertiertes Modul, ueber den ms-Ueberlauf
    senden([e], utc0 - 180, 3, ms0=funkzeit.WRAP - 70000, puls_pegel=False)
    assert e.ergebnis and e.ergebnis[0] == utc0
    e = funkzeit.Empfang(True)                                      # Stoerung in Minute 2: keine 2 guten Minuten
    senden([e], utc0 - 180, 3, stoerung=(1, 30))
    assert e.ergebnis is None
    b = dcf_bits(utc0); b[25] ^= 1
    assert funkzeit.dekodieren(b) is None, "Paritaet"


def test_ds3231():
    class Chip:                                                     # DS3231-Register als Attrappe
        def __init__(self): self.reg = bytearray(19); self.reg[0x0F] = 0x80     # neu: OSF gesetzt
        def try_lock(self): return True
        def unlock(self): pass
        def writeto(self, adr, d): assert adr == 0x68; self.reg[d[0]:d[0] + len(d) - 1] = d[1:]
        def writeto_then_readfrom(self, adr, w, buf): buf[:] = self.reg[w[0]:w[0] + len(buf)]
    c = Chip()
    assert ds3231.lesen(c) is None, "ohne gestellte Zeit ungueltig"
    utc = int(datetime(2026, 12, 31, 23, 59, 58, tzinfo=timezone.utc).timestamp())
    ds3231.schreiben(c, utc)
    assert ds3231.lesen(c) == utc and not c.reg[0x0F] & 0x80
    assert zeit.utc_sekunden(2028, 2, 29, 12, 0) == int(datetime(2028, 2, 29, 12, tzinfo=timezone.utc).timestamp())


# ---------------- code.py mit Attrappen ----------------
def attrappen():
    def mod(name, **kw):
        m = types.ModuleType(name); m.__dict__.update(kw); sys.modules[name] = m
        return m
    ns = types.SimpleNamespace
    mod("microcontroller", pin=ns(**{"GPIO%d" % i: "GPIO%d" % i for i in range(49)}), nvm=bytearray(8192))

    class SPI:
        geschrieben = 0
        def __init__(self, *a, **k): pass
        def try_lock(self): return True
        def configure(self, **k): pass
        def unlock(self): pass
        def write(self, d): SPI.geschrieben += len(d)
    def I2C(scl, sda): raise RuntimeError("No pull up found on SDA or SCL")   # ohne Uhrmodul
    mod("busio", SPI=SPI, I2C=I2C)
    mod("supervisor", ticks_ms=lambda: int(time.monotonic() * 1000) % (1 << 29))

    class DIO:
        def __init__(self, p): self.value = False; self.direction = None
        def switch_to_output(self, value=False): self.value = value
    mod("digitalio", DigitalInOut=DIO, Direction=ns(INPUT=0, OUTPUT=1))
    mod("rotaryio", IncrementalEncoder=lambda a, b: ns(position=0))
    mod("keypad", Keys=lambda *a, **k: ns(events=ns(get=lambda: None)))

    class NP:
        def __init__(self, pin, n, pixel_order=None, auto_write=True): self.n = n; self.brightness = 1
        def fill(self, c): assert len(c) == (4 if self.n == 8 else 3)
        def show(self): pass
    mod("neopixel", NeoPixel=NP, GRB="GRB", GRBW="GRBW")
    mod("rtc", RTC=lambda: ns())
    mod("storage", getmount=lambda p: ns(readonly=True))

    class I2S:
        playing = False
        def play(self, m): self.playing = True
        def stop(self): self.playing = False
    mod("audiobusio", I2SOut=lambda *a: I2S())
    mod("audiocore", WaveFile=lambda f: ns(sample_rate=16000, channel_count=1, bits_per_sample=16))

    class Mixer:
        def __init__(self, **k): self.voice = [ns(level=0, play=lambda s, loop=False: None)]
    mod("audiomixer", Mixer=Mixer)

    class Radio:
        connected = False
        ipv4_address_ap = "192.168.4.1"
        def start_scanning_networks(self): return [ns(ssid=s) for s in self.sichtbar]
        def stop_scanning_networks(self): pass
        richtig = ("Heim", "richtig&pw!")
        sichtbar = ("Heim", "Nachbar")
        def connect(self, ssid, pw, timeout=None):
            if (ssid, pw) != self.richtig:
                raise ConnectionError("falsches Passwort")
            self.connected = True
        ap_aktiv = False
        def start_ap(self, ssid, pw): assert len(pw) == 8; self.ap_aktiv = True
        def stop_ap(self): self.ap_aktiv = False
    radio = Radio()
    mod("wifi", radio=radio)
    mod("socketpool", SocketPool=lambda r: object())
    mod("adafruit_ntp", NTP=lambda pool, tz_offset=0: ns(datetime=time.gmtime()))

    class Form:                                      # verhaelt sich wie neuere adafruit_httpserver (safe=True maskiert)
        def __init__(self, d): self.d = d
        def get(self, name, default=None, safe=True):
            v = self.d.get(name, default)
            return webseite.esc(v) if (safe and v) else v

    class Server:
        POST_BEI = 2                                 # bei welcher Abfrage das Handy das Formular abschickt
        def __init__(self, pool, debug=False): self.polls = 0
        def route(self, path, methods):
            def dek(f): self.handler = f; return f
            return dek
        def start(self, host, port): pass
        def stop(self): pass
        def poll(self):
            self.polls += 1
            if self.polls == 1:
                self.antwort = self.handler(ns(method="GET"))
            elif self.polls == self.POST_BEI:
                self.antwort = self.handler(ns(method="POST", form_data=Form({"ssid": "Heim", "ssid_frei": "", "pw": "richtig&pw!"})))
    mod("adafruit_httpserver", Server=Server, Response=lambda req, body, content_type=None: body, GET="GET", POST="POST")
    return radio, SPI


def test_code_durchlauf_mit_einrichtung():
    radio, SPI = attrappen()
    for name in ("code",):
        sys.modules.pop(name, None)
    import code as wecker_code
    echt = time.monotonic
    time.monotonic = lambda: echt() + 100000        # Wecker laeuft schon lange (z.B. nach Neuladen per USB)
    try:
        wecker_code.main(max_runden=8)
    finally:
        time.monotonic = echt
    import microcontroller
    daten = speicher.lesen(microcontroller.nvm)
    assert daten["wifi"] == {"Heim": "richtig&pw!"}, daten      # Passwort roh gespeichert, nicht HTML-maskiert
    assert radio.connected, "nach der Einrichtung mit dem neuen WLAN verbunden"
    assert SPI.geschrieben > 4736 * 3, "Display wurde mehrfach beschrieben"


def test_hotspot_bleibt_offen_nach_langer_laufzeit():
    radio, _ = attrappen()                            # frisch: keine WLAN-Daten -> Einrichtung beim Start
    sys.modules.pop("code", None)
    import code as wecker_code, adafruit_httpserver
    adafruit_httpserver.Server.POST_BEI = 99         # niemand schickt das Formular ab
    echt = time.monotonic
    time.monotonic = lambda: echt() + 100000        # z.B. nach Neuladen per USB: monotonic zaehlt seit Einschalten
    try:
        wecker_code.main(max_runden=3)
    finally:
        time.monotonic = echt
    assert radio.ap_aktiv, "Hotspot darf beim ersten Start nicht sofort ablaufen"


def test_verstecktes_wlan_wird_versucht():
    import code as wecker_code, wifi
    wifi.radio.connected = False
    wifi.radio.sichtbar = ("Nachbar",)                # verstecktes Netz taucht in der Suche nicht auf
    wifi.radio.richtig = ("Versteckt", "geheimpw1")
    assert wecker_code.verbinden({"wifi": {"Versteckt": "geheimpw1"}})


def test_ohne_tonordner_kein_absturz():
    import code as wecker_code
    alt, wecker_code.TOENE = wecker_code.TOENE, "gibt_es_nicht"
    try:
        ton = wecker_code.Ton()
        ton.start("Glocken", 50)                      # darf nicht abstuerzen, bleibt still
        assert ton.mixer is None and ton.namen() == []
    finally:
        wecker_code.TOENE = alt


# ---------------- LED-Matrix (Wolke) ----------------
def test_matrix_bildschirme():
    import matrix
    wk, _, _, _ = neuer_wecker()
    wk.bild = matrix
    now, _ = lokal(6, 30)
    for mode in ("clock", "alarm", "menu", "settings", "volume", "light", "tone", "wlan", "update"):
        wk.mode = mode
        sp = wk.render(now, ("uf-Wecker", "12345678", "192.168.4.1"))
        assert len(sp) >= 32 and all(0 <= c <= 255 for c in sp), mode
    wk.mode = "alarm"
    assert wk.render(now)[:35] == matrix.text("STAHN UF!") and len(wk.render(now)) > 32, "Lauftext"
    wk.mode = "clock"
    uhr = wk.render(now)
    assert len(uhr) == 32 and uhr[8:14] == matrix.ziffer("6") and uhr[31] & 128, "06:30 mit Alarm-Punkt"
    assert wk.render(None)[1:7] == matrix.ziffer("-")
    wk.mode, wk.edit = "time", {"h": 6, "m": 30, "f": 1}
    assert wk.render(now)[20] & 128 and not wk.render(now)[5] & 128, "Minuten unterstrichen"
    assert len(matrix.text("WLAN")) == 15 and matrix.text("Ä") == matrix.text("AE")
    assert matrix.drehen(matrix.drehen(uhr)) == uhr and matrix.drehen([1] + [0] * 31)[31] == 128


def test_matrix_treiber():
    attrappen()                                       # digitalio-Attrappe
    sys.modules.pop("code", None)                    # neue Attrappen -> code.py frisch laden
    import matrix
    class SPI:
        def __init__(self): self.daten = []
        def try_lock(self): return True
        def configure(self, **k): pass
        def unlock(self): pass
        def write(self, d): self.daten.append(bytes(d))
    spi = SPI()
    m = matrix.Max7219(spi, "GPIO4")
    spi.daten.clear()
    m.zeigen([1] + [0] * 30 + [128])                  # oben links und unten rechts
    assert spi.daten[0] == bytes([1, 0x80, 1, 0, 1, 0, 1, 0]), spi.daten[0]
    assert spi.daten[7] == bytes([8, 0, 8, 0, 8, 0, 8, 0x01]), spi.daten[7]
    m.hell(6); spi.daten.clear(); m.auffrischen()       # Auffrischen behaelt die Helligkeit
    assert spi.daten[0] == bytes([0x0F, 0] * 4) and spi.daten[-1] == bytes([0x0A, 6] * 4)


def test_code_durchlauf_wolke():
    radio, SPI = attrappen()
    sys.modules.pop("code", None)
    os.environ["WECKER_VARIANTE"] = "wolke"
    try:
        import code as wecker_code
        echt = time.monotonic
        time.monotonic = lambda: echt() + 100000
        try:
            wecker_code.main(max_runden=8)
        finally:
            time.monotonic = echt
    finally:
        del os.environ["WECKER_VARIANTE"]
        sys.modules.pop("code", None)
    assert radio.connected and SPI.geschrieben > 0


def test_update_tauscht_erst_wenn_alles_geladen():
    import tempfile
    attrappen()
    sys.modules.pop("code", None)
    import code as wecker_code
    ns = types.SimpleNamespace
    dateien = {"code.py": b"neu code", "logik.py": b"neu logik", "schrift.bin": b"\x01\x02"}

    class Antwort:
        def __init__(self, status, daten): self.status_code, self.daten = status, daten
        def json(self): return self.daten
        def iter_content(self, n): return [self.daten[i:i + n] for i in range(0, len(self.daten), n)]
        def close(self): pass

    def session(kaputt=None):
        liste = [{"type": "file", "name": n, "size": len(d), "download_url": "u/" + n} for n, d in dateien.items()]
        liste += [{"type": "dir", "name": "pc", "size": 0, "download_url": None},
                  {"type": "file", "name": "LIESMICH.md", "size": 3, "download_url": "u/LIESMICH.md"}]
        def get(url, headers=None):
            if url == wecker_code.UPDATE_QUELLE:
                return Antwort(200, liste)
            n = url[2:]
            return Antwort(200, dateien[n][:-1] if n == kaputt else dateien[n])
        return lambda pool, ctx: ns(get=get)

    sys.modules["ssl"] = ns(create_default_context=lambda: None)
    wecker_code.verbinden = lambda d: True
    alt = os.getcwd()
    with tempfile.TemporaryDirectory() as tmp:
        os.chdir(tmp)
        try:
            for n in dateien:
                open(n, "wb").write(b"alt")
            sys.modules["adafruit_requests"] = ns(Session=session(kaputt="logik.py"))
            assert not wecker_code.update({})
            assert sorted(os.listdir()) == sorted(dateien), "keine .neu-Reste"
            assert all(open(n, "rb").read() == b"alt" for n in dateien), "bei Fehler nichts getauscht"
            sys.modules["adafruit_requests"] = ns(Session=session())
            assert wecker_code.update({})
            assert sorted(os.listdir()) == sorted(dateien), "nur .py und schrift.bin"
            assert all(open(n, "rb").read() == d for n, d in dateien.items())
        finally:
            os.chdir(alt)
            sys.modules.pop("code", None)


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_")]
    for n, f in tests:
        f()
        print("ok ", n)
    print(len(tests), "Tests bestanden")
