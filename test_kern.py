import json
import os
import tempfile
import unittest

import kern


class Rechnen(unittest.TestCase):
    def test_gleiche_temperatur(self):
        self.assertAlmostEqual(kern.rlf_bei(12, 80, 12), 80)

    def test_tabellenwerte(self):
        # Dampfdrucktabelle: 0 °C 6,11 / 10 °C 12,27 / 20 °C 23,39 hPa
        self.assertAlmostEqual(kern.rlf_bei(0, 100, 20), 6.11 / 23.39 * 100, delta=0.3)
        self.assertAlmostEqual(kern.rlf_bei(10, 90, 20), 0.9 * 12.27 / 23.39 * 100, delta=0.3)

    def test_warme_luft_abgekuehlt(self):
        self.assertGreater(kern.rlf_bei(30, 70, 20), 100)

    def test_absolute_feuchte(self):
        self.assertAlmostEqual(kern.absolute_feuchte(20, 100), 17.3, delta=0.1)

    def test_stufen(self):
        c = kern.STANDARD
        for rlf, bis in ((10, 50), (50.4, 50), (50.6, 60), (60, 60), (61, None), (130, None)):
            self.assertEqual(kern.stufe_fuer(rlf, c).get("bis"), bis, rlf)


class Einstellungen(unittest.TestCase):
    def lade(self, inhalt):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "c.json")
            with open(p, "w") as f:
                f.write(inhalt)
            return kern.lade(p)

    def test_kaputt_wird_standard(self):
        for s in ("", "{", "[]", '{"zieltemperatur": "x", "stufen": 3, "ort": {"name": "a"}}'):
            self.assertEqual(self.lade(s), kern.STANDARD, s)

    def test_nur_kaputtes_wird_ersetzt(self):
        c = self.lade(json.dumps({"zieltemperatur": 18.5, "groesse": 9999}))
        self.assertEqual((c["zieltemperatur"], c["groesse"]), (18.5, 100))

    def test_hin_und_zurueck(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "neu", "c.json")
            c = kern.lade(p)
            c.update(ort={"name": "Köln", "lat": 50.93, "lon": 6.95}, position=[5, 6])
            kern.speichere(c, p)
            self.assertEqual(kern.lade(p), c)


if __name__ == "__main__":
    unittest.main()
