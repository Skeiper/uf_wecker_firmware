"""Einrichtungsseite fuer das WLAN (Handy verbindet sich mit dem Wecker-Hotspot und oeffnet diese Seite)."""


def esc(s):
    """Text sicher in HTML einsetzen (WLAN-Namen aus der Nachbarschaft sind fremde Eingaben)."""
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
             .replace('"', "&quot;").replace("'", "&#39;"))


KOPF = ('<!doctype html><html><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1"><title>uf! Wecker</title>'
        '<style>body{font-family:sans-serif;max-width:28em;margin:1em auto;padding:0 1em}'
        'input,select,button{font-size:1.1em;width:100%;margin:.3em 0 1em;padding:.4em;box-sizing:border-box}'
        '</style></head><body><h2>uf! Wecker &ndash; WLAN</h2>')


def formular(netze, fehler=""):
    optionen = "".join('<option value="%s">%s</option>' % (esc(n), esc(n)) for n in netze)
    return (KOPF + ('<p style="color:#b00">%s</p>' % esc(fehler) if fehler else "") +
            '<form method="post"><label>WLAN aus der Liste</label>'
            '<select name="ssid"><option value="">&ndash; bitte w&auml;hlen &ndash;</option>' + optionen + '</select>'
            '<label>oder Name von Hand (verstecktes WLAN)</label><input name="ssid_frei" maxlength="32">'
            '<label>Passwort</label><input name="pw" type="password" maxlength="63">'
            '<button type="submit">Speichern</button></form></body></html>')


def antwort(ssid):
    return KOPF + "<p>Gespeichert. Der Wecker verbindet sich jetzt mit <b>%s</b>.</p></body></html>" % esc(ssid)


def pruefen(ssid, ssid_frei, pw):
    """-> (ssid, passwort) oder Fehlertext. Regeln wie bei WLAN: Name 1-32 Zeichen, Passwort leer oder 8-63."""
    ssid = (ssid_frei or "").strip() or (ssid or "")
    pw = pw or ""
    if not 1 <= len(ssid.encode()) <= 32:
        return "Bitte ein WLAN wählen oder den Namen eintippen."
    if pw and not 8 <= len(pw) <= 63:
        return "Das Passwort muss 8 bis 63 Zeichen lang sein (oder leer bei offenem WLAN)."
    return ssid, pw
