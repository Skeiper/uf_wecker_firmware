"""Uhr DS3231 (I2C 0x68): haelt die Zeit mit Knopfzelle, wenn der Strom weg ist. Gespeichert wird UTC."""
import zeit

ADR = 0x68


def _bcd(b):
    return (b >> 4) * 10 + (b & 15)


def _zu_bcd(n):
    return (n // 10) << 4 | n % 10


def _lesen(i2c, reg, n):
    while not i2c.try_lock():
        pass
    try:
        buf = bytearray(n)
        i2c.writeto_then_readfrom(ADR, bytes([reg]), buf)
        return buf
    finally:
        i2c.unlock()


def _schreiben(i2c, daten):
    while not i2c.try_lock():
        pass
    try:
        i2c.writeto(ADR, bytes(daten))
    finally:
        i2c.unlock()


def lesen(i2c):
    """UTC-Sekunden oder None (Uhr war ohne Strom und Batterie, oder nie gestellt)."""
    if _lesen(i2c, 0x0F, 1)[0] & 0x80:          # OSF: Oszillator stand still
        return None
    r = _lesen(i2c, 0, 7)
    y = 2000 + _bcd(r[6])
    if y < 2025:
        return None
    return zeit.utc_sekunden(y, _bcd(r[5] & 0x1F), _bcd(r[4] & 0x3F), _bcd(r[2] & 0x3F), _bcd(r[1] & 0x7F), _bcd(r[0] & 0x7F))


def schreiben(i2c, utc):
    t = zeit.struct(utc)
    _schreiben(i2c, [0, _zu_bcd(t.tm_sec), _zu_bcd(t.tm_min), _zu_bcd(t.tm_hour), t.tm_wday + 1,
                     _zu_bcd(t.tm_mday), _zu_bcd(t.tm_mon), _zu_bcd(t.tm_year - 2000)])
    _schreiben(i2c, [0x0F, _lesen(i2c, 0x0F, 1)[0] & 0x7F])   # OSF loeschen: Zeit gilt jetzt
