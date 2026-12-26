# Lüftikus

Desktop-Widget für Linux: Uhrzeit, Außentemperatur, Außenfeuchte – und auf einen
Blick, ob Lüften gerade etwas bringt.

![Lüftikus bei trockener, mittlerer und feuchter Außenluft](bilder/lueftikus.png)

*A small GTK desktop widget that converts outdoor humidity to your indoor
temperature and shows whether opening the window will dry your room. German UI.*

## Was rechnet es?

97 % Luftfeuchtigkeit draußen klingt nass. Bei 7,6 °C enthält diese Luft aber wenig
Wasser: Auf 20 °C erwärmt hat sie nur noch rund 43 %. Lüftikus rechnet die Außenluft
auf deine Zieltemperatur um (Magnus-Formel) und färbt das Ergebnis nach deinen
eigenen Stufen ein. Über 100 % heißt: Beim Abkühlen würde sich Wasser niederschlagen.

Lüften trocknet, solange der angezeigte Wert unter der Feuchte im Raum liegt (sofern
der Raum etwa die Zieltemperatur hat). Die Raumfeuchte selbst misst Lüftikus nicht.

## Installieren

Braucht Python 3, GTK 3 und PyGObject, bei Linux Mint (Cinnamon) alles schon dabei. Sonst:

    sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-3.0

Dann im Projektordner `./install.sh` ausführen (legt nur einen Menüeintrag an) oder
direkt `python3 lueftikus.py` starten. Getestet unter Linux Mint 22.3 mit Cinnamon (X11).
Unter Wayland kann das Widget sich nicht selbst platzieren.

## Bedienen

- **Ziehen** verschiebt das Widget
- **Doppelklick** öffnet die Einstellungen: Ort (Name oder PLZ), Zieltemperatur, Farbstufen mit Text,
  Größe, Deckkraft, Vordergrund, Autostart
- **Rechtsklick** öffnet das Menü
- **Maus darüber** zeigt Stand der Daten und Wassergehalt in g/m³

Sind die Wetterdaten älter als 90 Minuten, wird das Feld grau statt grün oder rot.

## Daten

Wetter und Ortssuche: [Open-Meteo.com](https://open-meteo.com/) (CC BY 4.0), ohne Konto
und Schlüssel, für nicht-kommerzielle Nutzung. Übertragen werden nur der Suchbegriff
und die auf etwa 1 km gerundeten Koordinaten.

Postleitzahlen aus Deutschland, Österreich und der Schweiz sucht Lüftikus offline in
`plz.tsv.gz`, aufbereitet aus [GeoNames](https://www.geonames.org/) (CC BY 4.0).
 Einstellungen liegen in
`~/.config/lueftikus/config.json`.

## Lizenz

MIT
