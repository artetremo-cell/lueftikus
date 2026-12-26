"""Rechnen, Einstellungen und Wetterabruf – alles ohne Oberfläche."""
import copy
import json
import math
import os
import tempfile
import urllib.parse
import urllib.request

VERSION = "0.1.0"
CONFIG = os.path.join(
    os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"),
    "lueftikus", "config.json")
WETTER = "https://api.open-meteo.com/v1/forecast"
ORTE = "https://geocoding-api.open-meteo.com/v1/search"

STANDARD = {
    "ort": None,               # {"name": ..., "lat": ..., "lon": ...}
    "zieltemperatur": 20.0,
    # aufsteigend: gilt bis einschließlich "bis" Prozent, danach "darueber"
    "stufen": [
        {"bis": 50, "farbe": "#2e9e4f", "text": "Lüften lohnt sich"},
        {"bis": 60, "farbe": "#e0a52b", "text": "Geht so"},
    ],
    "darueber": {"farbe": "#cf3a3a", "text": "Zu feucht draußen"},
    "groesse": 100,            # Prozent
    "deckkraft": 85,           # Prozent
    "vordergrund": False,
    "position": None,          # [x, y]
}


def saettigung(t):
    """Sättigungsdampfdruck über Wasser in hPa (Magnus-Formel)."""
    return 6.112 * math.exp(17.62 * t / (243.12 + t))


def rlf_bei(t_aussen, rlf_aussen, t_ziel):
    """Welche rLF hat die Außenluft, wenn sie auf t_ziel gebracht wird?

    Über 100 heißt: Beim Abkühlen auf t_ziel fällt Wasser aus.
    """
    return rlf_aussen * saettigung(t_aussen) / saettigung(t_ziel)


def absolute_feuchte(t, rlf):
    """Wassergehalt in g/m³."""
    return 216.7 * (rlf / 100 * saettigung(t)) / (273.15 + t)


def stufe_fuer(rlf, cfg):
    # so gerundet vergleichen, wie es im Widget steht
    wert = round(rlf)
    for s in sorted(cfg["stufen"], key=lambda s: s["bis"]):
        if wert <= s["bis"]:
            return s
    return cfg["darueber"]


def _zahl(x, von, bis):
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not von <= x <= bis:
        raise ValueError(x)
    return x


def _farbstufe(s):
    if not (isinstance(s["farbe"], str) and len(s["farbe"]) == 7
            and s["farbe"][0] == "#"):
        raise ValueError(s["farbe"])
    int(s["farbe"][1:], 16)
    return {"farbe": s["farbe"], "text": str(s["text"])[:40]}


PRUEFER = {
    "ort": lambda o: o and {"name": str(o["name"]),
                            "lat": _zahl(o["lat"], -90, 90),
                            "lon": _zahl(o["lon"], -180, 180)},
    "zieltemperatur": lambda x: _zahl(x, -10, 40),
    "stufen": lambda l: [{"bis": _zahl(s["bis"], 0, 100), **_farbstufe(s)} for s in l],
    "darueber": _farbstufe,
    "groesse": lambda x: _zahl(x, 50, 300),
    "deckkraft": lambda x: _zahl(x, 0, 100),
    "vordergrund": bool,
    "position": lambda p: p and [int(p[0]), int(p[1])],
}


def lade(pfad=CONFIG):
    """Einstellungen laden; was fehlt oder kaputt ist, wird Standard."""
    cfg = copy.deepcopy(STANDARD)
    try:
        with open(pfad, encoding="utf-8") as f:
            roh = json.load(f)
    except (OSError, ValueError):
        return cfg
    if isinstance(roh, dict):
        for k, pruefe in PRUEFER.items():
            if k in roh:
                try:
                    cfg[k] = pruefe(roh[k])
                except (ValueError, KeyError, TypeError, IndexError):
                    pass
    return cfg


def speichere(cfg, pfad=CONFIG):
    ordner = os.path.dirname(pfad)
    os.makedirs(ordner, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=ordner)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(tmp, pfad)


def _hole(url, **parameter):
    anfrage = urllib.request.Request(
        url + "?" + urllib.parse.urlencode(parameter),
        headers={"User-Agent": "lueftikus/" + VERSION})
    with urllib.request.urlopen(anfrage, timeout=15) as r:
        return json.load(r)


def suche_ort(name):
    treffer = _hole(ORTE, name=name, count=8, language="de").get("results") or []
    orte = []
    for t in treffer:
        teile = [t["name"]]
        for k in ("admin3", "admin1", "country"):
            if t.get(k) and t[k] not in teile:
                teile.append(t[k])
        # 2 Nachkommastellen (~1 km) reichen fürs Wetter
        orte.append({"name": t["name"], "lang": ", ".join(teile),
                     "lat": round(t["latitude"], 2), "lon": round(t["longitude"], 2)})
    return orte


def hole_wetter(ort):
    """Liefert (temperatur, rlf, messzeit als Unix-Zeit)."""
    j = _hole(WETTER, latitude=ort["lat"], longitude=ort["lon"],
              current="temperature_2m,relative_humidity_2m", timeformat="unixtime")
    a = j["current"]
    return float(a["temperature_2m"]), float(a["relative_humidity_2m"]), int(a["time"])
