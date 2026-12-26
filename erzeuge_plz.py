#!/usr/bin/env python3
"""Baut plz.tsv.gz aus den GeoNames-Postleitzahlen (nur für Entwickler).

Aufruf: erzeuge_plz.py ORDNER – darin DE/DE.txt, AT/AT.txt und CH/CH.txt aus
https://download.geonames.org/export/zip/ (Lizenz CC BY 4.0)
"""
import gzip
import os
import sys

LAENDER = {"BW": "Baden-Württemberg", "BY": "Bayern", "BE": "Berlin", "BB": "Brandenburg",
           "HB": "Bremen", "HH": "Hamburg", "HE": "Hessen", "MV": "Mecklenburg-Vorpommern",
           "NI": "Niedersachsen", "NW": "Nordrhein-Westfalen", "RP": "Rheinland-Pfalz",
           "SL": "Saarland", "SN": "Sachsen", "ST": "Sachsen-Anhalt",
           "SH": "Schleswig-Holstein", "TH": "Thüringen"}

zeilen = {}
for land in ("DE", "AT", "CH"):
    with open(os.path.join(sys.argv[1], land, land + ".txt"), encoding="utf-8") as f:
        for z in f:
            t = z.rstrip("\n").split("\t")
            gebiet = LAENDER.get(t[4], t[3]) if land == "DE" else t[3]
            zeilen.setdefault((land, t[1], t[2]),
                              (gebiet, f"{float(t[9]):.2f}", f"{float(t[10]):.2f}"))
ziel = os.path.join(os.path.dirname(os.path.abspath(__file__)), "plz.tsv.gz")
inhalt = "".join("\t".join(k + v) + "\n" for k, v in sorted(zeilen.items()))
with open(ziel, "wb") as f:
    f.write(gzip.compress(inhalt.encode(), 9, mtime=0))
print(len(zeilen), "Orte,", os.path.getsize(ziel) // 1024, "KB")
