"""Am PC ausfuehren (braucht numpy): erzeugt die eingebauten Wecktoene als WAV-Schleifen in ../toene/.
Gleiche Klaenge wie make_sounds() in programm/wecker.py, aber je nur eine Periode (der Wecker spielt sie in Schleife)
und mit 16 kHz, damit sie wenig Platz auf dem ESP32 brauchen."""
import os, wave
import numpy as np

SR = 16000
ZIEL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "toene")


def t_all(s):
    return np.arange(int(SR * s)) / SR


def tone(f, dur, decay=0.0, harm=0.35):
    t = t_all(dur)
    w = np.sin(2 * np.pi * f * t) + harm * np.sin(4 * np.pi * f * t) + harm * 0.5 * np.sin(6 * np.pi * f * t)
    env = np.exp(-t * decay) if decay else np.ones_like(t)
    return w * env * np.minimum(1, t / 0.005) * np.minimum(1, (dur - t) / 0.01)


def place(out, sig, start):
    i = int(start * SR)
    out[i:i + len(sig)] += sig[:max(0, len(out) - i)]


def baue():
    os.makedirs(ZIEL, exist_ok=True)
    g = np.zeros(int(SR * 2.0))                       # Glocken: zwei helle Glockentoene, alle 2 s
    place(g, tone(1318.5, 1.3, 3.0), 0)
    place(g, tone(1760.0, 1.3, 3.0), 0.3)
    p = np.zeros(int(SR * 1.4))                       # Piepser: 4 x kurz, Pause
    for k in range(4):
        place(p, np.sign(np.sin(2 * np.pi * 2400 * t_all(0.09))) * 0.8, k * 0.17)
    m = np.zeros(int(SR * 2.5))                       # Melodie: aufsteigender Dreiklang
    for k, f in enumerate([1046.5, 1318.5, 1568.0, 2093.0]):
        place(m, tone(f, 0.45, 4.0), k * 0.22)
    for name, data in (("Glocken", g), ("Piepser", p), ("Melodie", m)):
        d16 = (data / (np.max(np.abs(data)) + 1e-9) * 0.97 * 32767).astype("<i2")
        with wave.open(os.path.join(ZIEL, name + ".wav"), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
            w.writeframes(d16.tobytes())
        print(name, len(d16) * 2 // 1024, "KB")


if __name__ == "__main__":
    baue()
