"""Wecklogik (Menue, Alarm, Snooze) - uebernommen aus der frueheren Pi-Version, ohne Hardware.
Ton, Licht und Speichern kommen von aussen (code.py), damit sich alles am PC testen laesst.

Bedienung
  Uhr:          Knopf -> Menue | drehen -> Licht heller/dunkler | Touch -> Licht 10 s
  Menue:        drehen -> Auswahl | druecken -> waehlen | nach 30 s ohne Eingabe zurueck zur Uhr
  Alarm laeuft: Touch -> Snooze 9 min | Knopf -> Alarm aus"""
import bildschirm as b

SNOOZE_MIN = 9
ALARM_MAX_MIN = 15            # Alarm stoppt spaetestens nach so vielen Minuten
LIGHT_ON_S = 10
MENU_TIMEOUT_S = 30
WLAN_TIMEOUT_S = 600          # Einrichtungs-Hotspot schliesst nach 10 min von selbst
DEFAULTS = {"alarm_h": 6, "alarm_m": 30, "alarm_on": True, "volume": 70, "tone": "Glocken",
            "light": 40}


class Wecker:
    MENU = ["Weckzeit", "Alarm", "Lautstärke", "Weckton", "Einstellungen", "Zurück"]
    SETTINGS = ["Licht", "WLAN", "Update", "Zurück"]      # Untermenue "Einstellungen"
    EDIT_MODES = ("menu", "settings", "volume", "light", "time", "tone")

    def __init__(self, cfg, ton, licht, speichern):
        self.cfg = dict(DEFAULTS)
        self.cfg.update(cfg)
        self.ton, self.licht, self.speichern = ton, licht, speichern
        self.bild = b                 # Bildschirme: bildschirm (E-Paper) oder matrix (LED-Matrix der Wolke)
        self.mode = "clock"           # clock | menu | settings | volume | tone | light | time | alarm | wlan | update
        self.sel = self.tone_sel = 0
        self.edit = {}
        self.last_input = 0.0
        self.state = {"snooze_until": None}     # Ortszeit in Sekunden
        self.alarm_started = None
        self.last_alarm_key = None
        self.light_until = 0
        self.save_later = False
        self.epoch = 0                # letzte bekannte Ortszeit in Sekunden (fuer Snooze)
        self.minute = None
        self.dirty = True             # Bildschirm neu zeichnen
        self.update_text = "Neustart"

    def save(self):
        self.speichern(self.cfg)

    def light(self, on):
        self.licht(max(0.0, min(1.0, self.cfg["light"] / 100)) if on else 0.0)

    def tone_names(self):
        return self.ton.namen()

    def handle(self, ev, val, t):
        self.last_input = t
        self.dirty = True
        if self.mode == "alarm":
            if ev == "touch":
                self.snooze()
            elif ev == "press":
                self.alarm_off()
            return
        if self.mode == "update":                # code.py startet gleich neu
            return
        if self.mode == "wlan":
            if ev == "press":
                self.mode = "clock"
            return
        if self.mode == "clock":
            if ev == "press":
                self.mode, self.sel = "menu", 0
            elif ev == "rot":
                self.cfg["light"] = max(0, min(100, self.cfg["light"] + 5 * val))
                self.light_until = t + LIGHT_ON_S
                self.light(True)
                self.save_later = True
            elif ev == "touch":
                self.light_until = t + LIGHT_ON_S
                self.light(True)
        elif self.mode in ("menu", "settings"):
            items = self.MENU if self.mode == "menu" else self.SETTINGS
            if ev == "rot":
                self.sel = (self.sel + val) % len(items)
            elif ev == "press":
                item = items[self.sel]
                if item == "Lautstärke":
                    self.mode = "volume"
                elif item == "Weckton":
                    names = self.tone_names()
                    cur = self.cfg.get("tone", "Glocken")
                    self.tone_sel = names.index(cur) if cur in names else 0
                    self.mode = "tone"
                    if names:
                        self.ton.preview(names[self.tone_sel], self.cfg["volume"])
                elif item == "Weckzeit":
                    self.mode = "time"
                    self.edit = {"h": self.cfg["alarm_h"], "m": self.cfg["alarm_m"], "f": 0}
                elif item == "Alarm":
                    self.cfg["alarm_on"] = not self.cfg["alarm_on"]
                    self.state["snooze_until"] = None
                    self.save()
                elif item == "Licht":
                    self.mode = "light"
                    self.light(True)
                elif item == "WLAN":
                    self.mode = "wlan"
                elif item == "Update":
                    self.mode = "update"
                elif item == "Einstellungen":
                    self.mode, self.sel = "settings", 0
                elif self.mode == "settings":    # Zurück aus dem Untermenue
                    self.mode, self.sel = "menu", self.MENU.index("Einstellungen")
                else:
                    self.mode = "clock"
        elif self.mode == "volume":
            if ev == "rot":
                self.cfg["volume"] = max(0, min(100, self.cfg["volume"] + 5 * val))
                self.ton.set_volume(self.cfg["volume"])
            elif ev == "press":
                self.save()
                names = self.tone_names()
                if names:
                    self.ton.preview(self.cfg.get("tone", names[0]), self.cfg["volume"], seconds=2)
                self.mode = "menu"
        elif self.mode == "tone":
            names = self.tone_names()
            if not names:
                self.mode = "menu"
            elif ev == "rot":
                self.tone_sel = (self.tone_sel + val) % len(names)
                self.ton.preview(names[self.tone_sel], self.cfg["volume"])
            elif ev == "press":
                self.cfg["tone"] = names[self.tone_sel]
                self.save()
                self.ton.stop_preview()
                self.mode = "menu"
        elif self.mode == "light":
            if ev == "rot":
                self.cfg["light"] = max(0, min(100, self.cfg["light"] + 5 * val))
                self.light(True)
            elif ev == "press":
                self.save()
                self.light(False)
                self.mode = "settings"
        elif self.mode == "time":
            e = self.edit
            if ev == "rot":
                if e["f"] == 0:
                    e["h"] = (e["h"] + val) % 24
                else:
                    e["m"] = (e["m"] + val) % 60
            elif ev == "press":
                if e["f"] == 0:
                    e["f"] = 1
                else:
                    self.cfg["alarm_h"], self.cfg["alarm_m"] = e["h"], e["m"]
                    self.cfg["alarm_on"] = True
                    self.state["snooze_until"] = None
                    self.save()
                    self.mode = "menu"

    def start_alarm(self, t):
        self.mode = "alarm"
        self.alarm_started = t
        self.dirty = True
        self.light(True)
        self.ton.start(self.cfg.get("tone", "Glocken"), self.cfg["volume"])

    def snooze(self):
        self.ton.stop()
        self.light(False)
        self.state["snooze_until"] = self.epoch - self.epoch % 60 + SNOOZE_MIN * 60
        self.mode = "clock"

    def alarm_off(self):
        self.ton.stop()
        self.light(False)
        self.state["snooze_until"] = None
        self.mode = "clock"

    def tick(self, now, epoch, t):
        """Jede Runde aufrufen. now = Ortszeit (struct_time) oder None ohne gueltige Uhrzeit, epoch = Ortszeit in s."""
        self.epoch = epoch
        if now is not None and (now.tm_hour, now.tm_min) != self.minute:
            self.minute = (now.tm_hour, now.tm_min)
            self.dirty = True
        if self.mode == "alarm":
            if t - self.alarm_started > ALARM_MAX_MIN * 60:
                self.alarm_off()
                self.dirty = True
        elif now is not None:                    # ohne gueltige Uhrzeit nie wecken
            key = (now.tm_year, now.tm_mon, now.tm_mday, now.tm_hour, now.tm_min)
            if key != self.last_alarm_key:
                su = self.state["snooze_until"]
                due_snooze = su is not None and epoch >= su
                due_alarm = (self.cfg["alarm_on"] and su is None and now.tm_hour == self.cfg["alarm_h"]
                             and now.tm_min == self.cfg["alarm_m"])
                if due_snooze or due_alarm:
                    self.last_alarm_key = key
                    self.state["snooze_until"] = None
                    self.start_alarm(t)
        if self.mode in self.EDIT_MODES and t - self.last_input > MENU_TIMEOUT_S:
            self.mode = "clock"
            self.light(False)
            self.ton.stop_preview()
            self.save()                          # beim Drehen schon uebernommene Werte (Lautstaerke, Licht) behalten
            self.dirty = True
        if self.mode == "wlan" and t - self.last_input > WLAN_TIMEOUT_S:
            self.mode = "clock"
            self.dirty = True
        if self.light_until and t > self.light_until and self.mode == "clock":
            self.light_until = 0
            self.light(False)
            if self.save_later:
                self.save()
                self.save_later = False

    def render(self, now, wlan=None):
        """wlan = (netz, passwort, ip) fuer den Einrichtungs-Bildschirm."""
        if self.mode == "clock":
            return self.bild.screen_clock(now, self.cfg, self.state)
        if self.mode == "alarm":
            return self.bild.screen_alarm(now)
        if self.mode == "menu":
            items = list(self.MENU)
            items[self.MENU.index("Alarm")] = "Alarm %s" % ("AN" if self.cfg["alarm_on"] else "AUS")
            return self.bild.screen_menu(items, self.sel)
        if self.mode == "settings":
            return self.bild.screen_menu(self.SETTINGS, self.sel, title="EINSTELLUNGEN")
        if self.mode == "volume":
            return self.bild.screen_value("LAUTSTÄRKE", self.cfg["volume"])
        if self.mode == "light":
            return self.bild.screen_value("LICHT", self.cfg["light"])
        if self.mode == "tone":
            return self.bild.screen_menu(self.tone_names(), self.tone_sel, title="WECKTON")
        if self.mode == "time":
            return self.bild.screen_time(self.edit["h"], self.edit["m"], self.edit["f"])
        if self.mode == "wlan":
            return self.bild.screen_wlan(*(wlan or ("...", "...", "...")))
        if self.mode == "update":
            return self.bild.screen_menu([self.update_text], 0, title="UPDATE")
