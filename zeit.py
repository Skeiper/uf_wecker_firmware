"""Schweizer Ortszeit (MEZ/MESZ) aus UTC. CircuitPython hat keine Zeitzonen, die interne Uhr laeuft in UTC.
Sommerzeit (EU-Regel): letzter Sonntag im Maerz 01:00 UTC bis letzter Sonntag im Oktober 01:00 UTC."""
import time

# CircuitPython: localtime(sekunden) rechnet ohne Zeitzone um; am PC (Tests) entspricht das gmtime
struct = getattr(time, "gmtime", time.localtime)


def _wochentag_so0(y, m, d):
    """0 = Sonntag (Sakamoto)."""
    t = (0, 3, 2, 5, 0, 3, 5, 1, 4, 6, 2, 4)
    if m < 3:
        y -= 1
    return (y + y // 4 - y // 100 + y // 400 + t[m - 1] + d) % 7


def _letzter_sonntag(y, m):
    return 31 - _wochentag_so0(y, m, 31)       # Maerz und Oktober haben 31 Tage


def offset(utc):
    """Sekunden, die zur UTC-Zeit addiert werden (3600 Winter, 7200 Sommer). utc = struct_time."""
    y, m, d, h = utc.tm_year, utc.tm_mon, utc.tm_mday, utc.tm_hour
    jetzt = (m, d, h)
    beginn = (3, _letzter_sonntag(y, 3), 1)
    ende = (10, _letzter_sonntag(y, 10), 1)
    return 7200 if beginn <= jetzt < ende else 3600


def ortszeit(utc_sekunden=None):
    """(struct_time der Ortszeit, Sekunden der Ortszeit) - die Sekunden dienen zum Vergleichen (Snooze)."""
    if utc_sekunden is None:
        utc_sekunden = int(time.time())
    lokal = utc_sekunden + offset(struct(utc_sekunden))
    return struct(lokal), lokal


def utc_sekunden(y, mo, d, h, mi, s=0):
    """Datum/Zeit -> Sekunden seit 1970 (ohne Zeitzone; time.mktime rechnet am PC mit der PC-Zeitzone)."""
    y -= mo <= 2
    era, yoe = y // 400, y % 400
    doy = (153 * (mo + (-3 if mo > 2 else 9)) + 2) // 5 + d - 1
    tage = era * 146097 + yoe * 365 + yoe // 4 - yoe // 100 + doy - 719468
    return tage * 86400 + h * 3600 + mi * 60 + s
