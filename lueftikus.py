#!/usr/bin/env python3
"""Lüftikus – Desktop-Widget: Lohnt sich Lüften gerade?"""
import datetime as dt
import math
import os
import shutil
import signal
import sys
import threading
import time

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango, PangoCairo  # noqa: E402

import kern  # noqa: E402

# Geprüft wird nur zum Minutenwechsel, daher etwas knapper als 10 bzw. 1 Minute
ABRUF_S = 590          # Open-Meteo hat alle 15 Minuten neue Werte
NOCHMAL_S = 50         # nach einem Fehler
VERALTET_S = 90 * 60   # ältere Werte nicht mehr bewerten
BREITE, HOEHE = 250, 236
GRAU = "#5b6168"
AUTOSTART = os.path.join(GLib.get_user_config_dir(), "autostart", "lueftikus.desktop")
TAGE = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")
MONATE = ("Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August",
          "September", "Oktober", "November", "Dezember")


def komma(x, stellen=1):
    t = f"{x:.{stellen}f}"
    if float(t) == 0:
        t = t.lstrip("-")
    return t.replace(".", ",").replace("-", "−")


def rgb(hexfarbe):
    return tuple(int(hexfarbe[i:i + 2], 16) / 255 for i in (1, 3, 5))


def schriftfarbe(hexfarbe):
    """Schwarz oder Weiß, je nachdem was besser lesbar ist (WCAG-Kontrast)."""
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
           for c in rgb(hexfarbe)]
    hell = 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    return (0.05, 0.05, 0.05) if hell > 0.18 else (1, 1, 1)


def im_hintergrund(arbeit, fertig):
    """arbeit() im Thread; fertig(ergebnis, fehler) danach in der Oberfläche."""
    def lauf():
        try:
            e, f = arbeit(), None
        except Exception as x:  # Netz, JSON, Serverfehler: alles heißt "keine Daten"
            e, f = None, x
        GLib.idle_add(lambda: fertig(e, f) and False)
    threading.Thread(target=lauf, daemon=True).start()


class Widget(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Lüftikus", decorated=False,
                         resizable=False, skip_taskbar_hint=True, skip_pager_hint=True,
                         accept_focus=False, app_paintable=True)
        self.cfg = kern.lade()
        self.wetter = None
        self.fehler = False
        self.laeuft = False
        self.naechster = 0
        self.griff = None
        self.einstellungen = None
        self.speicher_timer = 0

        # "Dock" ohne reservierten Platz: bleibt bei "Desktop anzeigen" sichtbar
        self.set_type_hint(Gdk.WindowTypeHint.DOCK)
        self.stick()
        visual = self.get_screen().get_rgba_visual()
        if visual:
            self.set_visual(visual)

        self.flaeche = Gtk.DrawingArea()
        self.flaeche.connect("draw", self.zeichne)
        self.add(self.flaeche)
        self.set_has_tooltip(True)
        self.connect("query-tooltip", self.tooltip)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK
                        | Gdk.EventMask.BUTTON1_MOTION_MASK)
        self.connect("button-press-event", self.maus_runter)
        self.connect("motion-notify-event", self.maus_zieht)
        self.connect("button-release-event", self.maus_hoch)
        # Fernseher kurz weg / andere Auflösung: danach zurück an den alten Platz
        self.get_screen().connect(
            "monitors-changed", lambda *_: GLib.timeout_add(2000, self.platziere))

        self.menue = Gtk.Menu()
        for text, tun in (("Einstellungen …", self.zeige_einstellungen),
                          ("Jetzt aktualisieren", self.aktualisiere),
                          ("Beenden", app.quit)):
            punkt = Gtk.MenuItem(label=text)
            punkt.connect("activate", lambda _p, t=tun: t())
            self.menue.append(punkt)
        self.menue.show_all()
        self.menue.attach_to_widget(self)

        self.uebernimm(speichern=False)
        self.show_all()
        self.platziere()
        self.minuten_timer = 0
        self.tick()
        # Timer stehen im Ruhezustand still: nach dem Aufwachen Uhr und Wetter nachholen
        try:
            self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
            self.bus.signal_subscribe(
                "org.freedesktop.login1", "org.freedesktop.login1.Manager", "PrepareForSleep",
                "/org/freedesktop/login1", None, Gio.DBusSignalFlags.NONE, self.schlafwechsel)
        except GLib.Error:
            pass            # ohne logind geht die Uhr nach spätestens einer Minute richtig

    # --- Fenster -----------------------------------------------------------
    def uebernimm(self, speichern=True):
        f = self.cfg["groesse"] / 100
        self.flaeche.set_size_request(round(BREITE * f), round(HOEHE * f))
        oben = self.cfg["vordergrund"]
        self.set_keep_below(not oben)
        self.set_keep_above(oben)
        self.flaeche.queue_draw()
        if speichern:
            self.merke()

    def merke(self):
        """Gesammelt speichern, nicht bei jedem Reglerschritt."""
        if self.speicher_timer:
            GLib.source_remove(self.speicher_timer)
        self.speicher_timer = GLib.timeout_add(500, self.speichere_jetzt)

    def speichere_jetzt(self):
        if self.speicher_timer:
            GLib.source_remove(self.speicher_timer)
            self.speicher_timer = 0
        try:
            kern.speichere(self.cfg)
        except OSError as e:
            print("Einstellungen nicht gespeichert:", e, file=sys.stderr)
        return False

    def platziere(self):
        """An den gemerkten Platz, aber immer ganz auf einen Bildschirm."""
        f = self.cfg["groesse"] / 100
        b, h = round(BREITE * f), round(HOEHE * f)
        anzeige = self.get_display()
        pos = self.cfg["position"]
        if pos:
            monitor = anzeige.get_monitor_at_point(pos[0] + b // 2, pos[1] + h // 2)
        else:
            monitor = anzeige.get_primary_monitor() or anzeige.get_monitor(0)
        if monitor is None:
            return False
        w = monitor.get_workarea()
        x, y = pos or (w.x + w.width - b - 40, w.y + 40)
        self.move(max(w.x, min(x, w.x + w.width - b)),
                  max(w.y, min(y, w.y + w.height - h)))
        return False

    def maus_runter(self, _w, ev):
        if ev.type == Gdk.EventType.DOUBLE_BUTTON_PRESS and ev.button == 1:
            self.griff = None
            self.zeige_einstellungen()
        elif ev.type == Gdk.EventType.BUTTON_PRESS and ev.button == 1:
            x, y = self.get_position()
            self.griff = (ev.x_root - x, ev.y_root - y, ev.x_root, ev.y_root, False)
        elif ev.type == Gdk.EventType.BUTTON_PRESS and ev.button == 3:
            self.menue.popup_at_pointer(ev)
        return True

    def maus_zieht(self, _w, ev):
        if not self.griff:
            return False
        dx, dy, sx, sy, bewegt = self.griff
        if not bewegt and math.hypot(ev.x_root - sx, ev.y_root - sy) < 6:
            return True
        self.griff = (dx, dy, sx, sy, True)
        self.cfg["position"] = [round(ev.x_root - dx), round(ev.y_root - dy)]
        self.move(*self.cfg["position"])
        return True

    def maus_hoch(self, _w, ev):
        if ev.button == 1 and self.griff:
            if self.griff[4]:
                self.platziere()
                self.merke()
            self.griff = None
        return True

    def zeige_einstellungen(self):
        if not self.einstellungen:
            self.einstellungen = Einstellungen(self)
            self.einstellungen.connect("destroy", self.einstellungen_zu)
        self.einstellungen.present_with_time(Gtk.get_current_event_time())

    def einstellungen_zu(self, *_):
        self.einstellungen = None

    # --- Daten -------------------------------------------------------------
    def schlafwechsel(self, _bus, _von, _pfad, _schnitt, _signal, daten):
        if not daten.unpack()[0]:       # False = gerade aufgewacht
            self.naechster = 0
            self.tick()

    def tick(self):
        """Läuft einmal pro Minute, kurz nach dem Minutenwechsel."""
        if self.minuten_timer:
            GLib.source_remove(self.minuten_timer)
        rest = 60 - time.time() % 60
        self.minuten_timer = GLib.timeout_add(int(rest * 1000) + 20, self.minute_um)
        if self.cfg["ort"] and not self.laeuft and time.monotonic() >= self.naechster:
            self.aktualisiere()
        self.flaeche.queue_draw()

    def minute_um(self):
        self.minuten_timer = 0          # dieser Timer endet mit der Rückgabe False
        self.tick()
        return False

    def ort_gewaehlt(self, ort):
        self.cfg["ort"] = ort
        self.wetter = None
        self.fehler = False
        self.uebernimm()
        self.aktualisiere()

    def aktualisiere(self):
        ort = self.cfg["ort"]
        if not ort:
            return
        self.laeuft = True

        def fertig(wetter, fehler):
            if self.cfg["ort"] is not ort:
                return      # Ort wurde inzwischen gewechselt
            self.laeuft = False
            self.fehler = fehler is not None
            if fehler:
                print("Wetterabruf:", fehler, file=sys.stderr)
            else:
                self.wetter = wetter
            self.naechster = time.monotonic() + (NOCHMAL_S if fehler else ABRUF_S)
            self.flaeche.queue_draw()
        im_hintergrund(lambda: kern.hole_wetter(ort), fertig)

    def veraltet(self):
        return self.wetter is not None and time.time() - self.wetter[2] > VERALTET_S

    def tooltip(self, _w, _x, _y, _tastatur, tip):
        if not self.wetter:
            return False
        t, rlf, zeit = self.wetter
        ziel = self.cfg["zieltemperatur"]
        text = (f"{self.cfg['ort']['name']}, Stand {time.strftime('%H:%M', time.localtime(zeit))} Uhr\n"
                f"Außenluft: {komma(kern.absolute_feuchte(t, rlf))} g Wasser pro m³\n"
                f"Auf {komma(ziel)} °C gebracht: {round(kern.rlf_bei(t, rlf, ziel))} % rLF")
        if self.fehler:
            text += "\nLetzter Abruf fehlgeschlagen, neuer Versuch läuft"
        tip.set_text(text + "\nWetterdaten: Open-Meteo.com")
        return True

    # --- Zeichnen ----------------------------------------------------------
    def ergebnis(self):
        """(Farbe, Überschrift, großer Wert, Text darunter)"""
        kopf = f"bei {komma(self.cfg['zieltemperatur'], 1).removesuffix(',0')} °C"
        if not self.cfg["ort"]:
            return GRAU, "", "?", "Doppelklick: Ort wählen"
        if not self.wetter:
            return GRAU, kopf, "–", "Keine Verbindung" if self.fehler else "Lade Wetter …"
        if self.veraltet():
            stand = time.strftime("%d.%m. %H:%M", time.localtime(self.wetter[2]))
            return GRAU, kopf, "–", f"Veraltet: {stand}"
        rlf = kern.rlf_bei(self.wetter[0], self.wetter[1], self.cfg["zieltemperatur"])
        stufe = kern.stufe_fuer(rlf, self.cfg)
        wert = f"{round(rlf)} %" if round(rlf) <= 100 else "> 100 %"
        return stufe["farbe"], kopf, wert, stufe["text"]

    def zeichne(self, _w, c):
        f = self.cfg["groesse"] / 100
        c.set_operator(0)   # CLEAR
        c.paint()
        c.set_operator(2)   # OVER
        c.scale(f, f)

        def kasten(x, y, b, h, r):
            c.new_sub_path()
            for mx, my, w in ((x + b - r, y + r, -90), (x + b - r, y + h - r, 0),
                              (x + r, y + h - r, 90), (x + r, y + r, 180)):
                c.arc(mx, my, r, math.radians(w), math.radians(w + 90))
            c.close_path()

        def text(s, mitte, y, px, farbe, fett=False, breite=BREITE - 32):
            lay = PangoCairo.create_layout(c)
            fd = Pango.FontDescription("Ubuntu, Noto Sans, Sans")
            if fett:
                fd.set_weight(Pango.Weight.BOLD)
            lay.set_text(s, -1)
            while True:     # zu lange Texte verkleinern statt abschneiden
                fd.set_absolute_size(px * Pango.SCALE)
                lay.set_font_description(fd)
                b, h = lay.get_pixel_size()
                if b <= breite or px <= 8:
                    break
                px -= 1
            c.set_source_rgba(*farbe)
            c.move_to(mitte - b / 2, y - h / 2)
            PangoCairo.show_layout(c, lay)

        kasten(0, 0, BREITE, HOEHE, 18)
        c.set_source_rgba(0.09, 0.10, 0.12, self.cfg["deckkraft"] / 100)
        c.fill()
        weiss, matt = (1, 1, 1, 1), (1, 1, 1, 0.72)
        jetzt = dt.datetime.now()
        text(jetzt.strftime("%H:%M"), BREITE / 2, 36, 50, weiss, True)
        text(f"{TAGE[jetzt.weekday()]}, {jetzt.day}. {MONATE[jetzt.month - 1]}",
             BREITE / 2, 72, 14, matt)
        temp = rlf = "–"
        if self.wetter:
            temp, rlf = komma(self.wetter[0]) + " °C", f"{round(self.wetter[1])} %"
        blass = matt if self.veraltet() else weiss
        text(temp, BREITE * 0.28, 101, 23, blass, True, 110)
        text(rlf, BREITE * 0.72, 101, 23, blass, True, 110)
        text("außen", BREITE * 0.28, 121, 12, matt)
        text("rLF außen", BREITE * 0.72, 121, 12, matt)

        farbe, kopf, wert, unten = self.ergebnis()
        kasten(10, 136, BREITE - 20, HOEHE - 146, 12)
        c.set_source_rgb(*rgb(farbe))
        c.fill()
        s = (*schriftfarbe(farbe), 1)
        text(kopf, BREITE / 2, 149, 13, s)
        text(wert, BREITE / 2, 179, 38, s, True)
        text(unten, BREITE / 2, 211, 15, s)
        return True


class Einstellungen(Gtk.Window):
    def __init__(self, widget):
        super().__init__(title="Lüftikus – Einstellungen", border_width=16,
                         window_position=Gtk.WindowPosition.CENTER, default_width=520)
        self.w = widget
        self.suche_nr = 0
        cfg = widget.cfg
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.add(box)

        self.titel(box, "Ort")
        self.ort = Gtk.Label(xalign=0)
        box.pack_start(self.ort, False, False, 0)
        self.suche = Gtk.SearchEntry(placeholder_text="Postleitzahl oder Ort eingeben, dann Enter")
        self.suche.connect("activate", self.suche_ort)
        box.pack_start(self.suche, False, False, 0)
        self.treffer = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.treffer.connect("row-activated", self.nimm_ort)
        # eine PLZ kann Dutzende Dörfer haben: Liste scrollt statt das Fenster zu sprengen
        self.rolle = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                        overlay_scrolling=False)
        self.rolle.add(self.treffer)
        box.pack_start(self.rolle, False, False, 0)
        self.zeige_ort()

        self.titel(box, "Zieltemperatur")
        self.regler(box, "Temperatur drinnen (°C)", "zieltemperatur", -10, 40, 0.5, 1)

        self.titel(box, "Farben nach umgerechneter Luftfeuchtigkeit")
        self.stufen = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.pack_start(self.stufen, False, False, 0)
        neu = Gtk.Button(label="+ Stufe hinzufügen", halign=Gtk.Align.START)
        neu.connect("clicked", self.neue_stufe)
        box.pack_start(neu, False, False, 0)
        self.baue_stufen()

        self.titel(box, "Aussehen")
        self.regler(box, "Größe (%)", "groesse", 50, 300, 10, 0)
        self.regler(box, "Deckkraft Hintergrund (%)", "deckkraft", 0, 100, 5, 0)
        self.schalter(box, "Immer im Vordergrund", cfg["vordergrund"], self.vordergrund)
        self.schalter(box, "Beim Anmelden starten", os.path.exists(AUTOSTART), self.autostart)

        zu = Gtk.Button(label="Schließen", halign=Gtk.Align.END)
        zu.connect("clicked", lambda *_: self.destroy())
        box.pack_start(zu, False, False, 6)
        quelle = Gtk.Label(xalign=0)
        quelle.set_markup('<small>Wetterdaten: <a href="https://open-meteo.com/">'
                          'Open-Meteo.com</a> · Postleitzahlen: '
                          '<a href="https://www.geonames.org/">GeoNames</a> (CC BY 4.0)</small>')
        box.pack_start(quelle, False, False, 0)
        self.show_all()
        if cfg["ort"]:
            zu.grab_focus()

    # --- Bausteine ---------------------------------------------------------
    def titel(self, box, text):
        l = Gtk.Label(xalign=0)
        l.set_markup(f"<b>{GLib.markup_escape_text(text)}</b>")
        box.pack_start(l, False, False, 2)

    def zeile(self, box, text, element):
        z = Gtk.Box(spacing=10)
        z.pack_start(Gtk.Label(label=text, xalign=0), True, True, 0)
        z.pack_start(element, False, False, 0)
        box.pack_start(z, False, False, 0)

    def regler(self, box, text, name, von, bis, schritt, stellen):
        s = Gtk.SpinButton.new_with_range(von, bis, schritt)
        s.set_digits(stellen)
        s.set_value(self.w.cfg[name])

        def geaendert(s):
            self.w.cfg[name] = s.get_value() if stellen else s.get_value_as_int()
            self.w.uebernimm()
            if name == "groesse":
                self.w.platziere()
        s.connect("value-changed", geaendert)
        self.zeile(box, text, s)

    def schalter(self, box, text, an, tun):
        s = Gtk.Switch(active=an)
        s.connect("notify::active", lambda s, _p: tun(s.get_active()))
        self.zeile(box, text, s)

    # --- Ort ---------------------------------------------------------------
    def zeige_ort(self):
        o = self.w.cfg["ort"]
        self.ort.set_text(f"Aktuell: {o['name']}" if o else "Noch kein Ort gewählt")

    def leere_treffer(self):
        for k in self.treffer.get_children():
            k.destroy()
        self.rolle.set_min_content_height(0)

    def zeige_treffer(self):
        self.treffer.show_all()
        hoehe = self.treffer.get_preferred_height()[1]
        self.rolle.set_min_content_height(min(230, hoehe))

    def meldung(self, text):
        self.leere_treffer()
        z = Gtk.ListBoxRow(activatable=False)
        z.add(Gtk.Label(label=text, xalign=0))
        self.treffer.add(z)
        self.zeige_treffer()

    def suche_ort(self, *_):
        name = self.suche.get_text().strip()
        if len(name) < 2:
            return
        self.suche_nr += 1
        nr = self.suche_nr
        self.meldung("Suche …")

        def fertig(orte, fehler):
            if nr != self.suche_nr or self.w.einstellungen is not self:
                return
            if fehler or not orte:
                self.meldung("Keine Verbindung zum Suchdienst" if fehler else "Nichts gefunden")
                return
            self.leere_treffer()
            for o in orte:
                z = Gtk.ListBoxRow()
                z.ort = {k: o[k] for k in ("name", "lat", "lon")}
                z.add(Gtk.Label(label=o["lang"], xalign=0, margin=5,
                                ellipsize=Pango.EllipsizeMode.END))
                self.treffer.add(z)
            self.zeige_treffer()
        im_hintergrund(lambda: kern.suche_ort(name), fertig)

    def nimm_ort(self, _liste, zeile):
        self.w.ort_gewaehlt(zeile.ort)
        self.leere_treffer()
        self.suche.set_text("")
        self.zeige_ort()
        self.resize(520, 1)

    # --- Farbstufen --------------------------------------------------------
    def baue_stufen(self):
        for k in self.stufen.get_children():
            k.destroy()
        cfg = self.w.cfg
        cfg["stufen"].sort(key=lambda s: s["bis"])
        for s in cfg["stufen"]:
            self.stufen.pack_start(self.stufenzeile(s), False, False, 0)
        self.stufen.pack_start(self.stufenzeile(cfg["darueber"]), False, False, 0)
        self.stufen.show_all()

    def stufenzeile(self, s):
        z = Gtk.Box(spacing=8)
        if "bis" in s:
            z.pack_start(Gtk.Label(label="bis"), False, False, 0)
            zahl = Gtk.SpinButton.new_with_range(0, 100, 1)
            zahl.set_value(s["bis"])
            zahl.connect("value-changed", lambda e: self.setze(s, "bis", e.get_value_as_int()))
            z.pack_start(zahl, False, False, 0)
            z.pack_start(Gtk.Label(label="%"), False, False, 0)
        else:
            z.pack_start(Gtk.Label(label="alles darüber"), False, False, 0)
        rgba = Gdk.RGBA()
        rgba.parse(s["farbe"])
        farbe = Gtk.ColorButton(rgba=rgba, title="Farbe wählen")

        def neue_farbe(knopf):
            r = knopf.get_rgba()
            self.setze(s, "farbe", "#%02x%02x%02x" % tuple(
                round(x * 255) for x in (r.red, r.green, r.blue)))
        farbe.connect("color-set", neue_farbe)
        z.pack_start(farbe, False, False, 0)
        text = Gtk.Entry(text=s["text"], max_length=40)
        text.connect("changed", lambda e: self.setze(s, "text", e.get_text()))
        z.pack_start(text, True, True, 0)
        if "bis" in s:
            weg = Gtk.Button.new_from_icon_name("list-remove-symbolic", Gtk.IconSize.BUTTON)
            weg.set_tooltip_text("Stufe entfernen")
            weg.connect("clicked", lambda *_: self.entferne(s))
            z.pack_start(weg, False, False, 0)
        return z

    def setze(self, s, k, v):
        s[k] = v
        self.w.uebernimm()

    def entferne(self, s):
        self.w.cfg["stufen"] = [x for x in self.w.cfg["stufen"] if x is not s]
        self.baue_stufen()
        self.w.uebernimm()
        self.resize(520, 1)

    def neue_stufe(self, *_):
        stufen = self.w.cfg["stufen"]
        hoechste = max((s["bis"] for s in stufen), default=40)
        stufen.append({"bis": min(100, hoechste + 10), "farbe": "#d9722e", "text": "Neue Stufe"})
        self.baue_stufen()
        self.w.uebernimm()

    # --- Schalter ----------------------------------------------------------
    def vordergrund(self, an):
        self.w.cfg["vordergrund"] = an
        self.w.uebernimm()

    def autostart(self, an):
        if an:
            os.makedirs(os.path.dirname(AUTOSTART), exist_ok=True)
            pfad = os.path.realpath(__file__).replace("\\", "\\\\").replace('"', '\\"')
            with open(AUTOSTART, "w", encoding="utf-8") as f:
                f.write("[Desktop Entry]\nType=Application\nName=Lüftikus\n"
                        "Comment=Lohnt sich Lüften gerade?\n"
                        f'Exec={shutil.which("python3") or "python3"} "{pfad}"\n'
                        "Icon=weather-few-clouds\nTerminal=false\n"
                        "X-GNOME-Autostart-enabled=true\nX-GNOME-Autostart-Delay=5\n")
        elif os.path.exists(AUTOSTART):
            os.remove(AUTOSTART)


class App(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="io.github.artetremocell.lueftikus",
                         flags=Gio.ApplicationFlags.FLAGS_NONE)
        self.widget = None

    def do_activate(self):
        if self.widget:     # zweiter Start: Einstellungen des laufenden Widgets
            self.widget.zeige_einstellungen()
            return
        self.widget = Widget(self)
        if not self.widget.cfg["ort"]:
            self.widget.zeige_einstellungen()

    def do_shutdown(self):
        if self.widget and self.widget.speicher_timer:
            self.widget.speichere_jetzt()
        Gtk.Application.do_shutdown(self)


if __name__ == "__main__":
    app = App()
    for s in (signal.SIGINT, signal.SIGTERM):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, s, app.quit)
    sys.exit(app.run())
