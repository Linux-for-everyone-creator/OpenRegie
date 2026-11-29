"""Autolive (Build 1.2.4): Klick auf eine Grafik = sofort live – nur wenn der Schalter an ist."""

import json
import tempfile
import unittest
from pathlib import Path

from PySide6.QtWidgets import QApplication

from openregie import einstellungen
from openregie.geheimspeicher import Arbeitsspeicher
from openregie.hintergrund import Hintergrund
from openregie.obs.motor import ObsMotor
from openregie.obs.verbindung import ObsVerbindung
from openregie.obs.vorschau import Vorschau
from openregie.oberflaeche.hauptfenster import Hauptfenster
from openregie.twitch.konto import TwitchKonto
from openregie.uno import autolive as amod
from openregie.uno.autolive import Autolive
from openregie.uno.verwaltung import UnoVerwaltung

from .falsches_internet import EINZEL_TOKEN, FalschesInternet
from .falsches_obs import FalschesObs
from .hilfen import app, groesste_pause_ms, internet_einstellungen, obs_einstellungen, warte, warte_bis, zugang
from .test_fenster import Grundlage, klick


class AutoliveFensterTest(Grundlage):
    """Normales Uno-Projekt: Bauchbinde (aus), News-Ticker (live), Countdown (aus)."""

    def setUp(self):
        super().setUp()
        self.bib = self.f.bibliothek
        self.b = self.f.overlay_bedienfeld
        self.assertTrue(warte_bis(lambda: all(o.bereit for o in self.uno.overlays.values()), 3000))

    def sichtbar(self, name):
        return next(o for o in self.netz.overlays if o["name"] == name)["visible"]

    def autolive_an(self):
        klick(self.bib.autolive)
        self.assertTrue(self.f.autolive.an)

    # --- Aussehen ---------------------------------------------------------
    def test_standard_aus_und_gut_erkennbar(self):
        t = self.E.texte
        self.assertFalse(self.f.autolive.an)
        self.assertFalse(self.bib.autolive.isChecked())
        self.assertEqual(self.bib.autolive.text(), t.knopf_autolive_aus)
        self.assertEqual(self.bib.autolive_hinweis.text(), t.autolive_hinweis_aus)
        self.autolive_an()
        self.assertTrue(self.bib.autolive.isChecked())
        self.assertEqual(self.bib.autolive.text(), t.knopf_autolive_an)
        self.assertIn("AUTOLIVE", self.bib.autolive.text())
        self.assertEqual(self.bib.autolive_hinweis.text(), t.autolive_hinweis_an)
        self.assertEqual(self.bib.autolive_hinweis.property("an"), True)
        # wirklich rot (nicht nur im Stylesheet): Farbe des gezeichneten Knopfs prüfen
        bild = self.bib.autolive.grab().toImage()
        farbe = bild.pixelColor(bild.width() // 6, bild.height() // 2)
        self.assertGreater(farbe.red(), 180, farbe.name())
        self.assertLess(farbe.green(), 120, farbe.name())
        self.assertIn(self.E.texte.autolive_name_an, self.bib.autolive.accessibleName())
        klick(self.bib.autolive)
        self.assertFalse(self.f.autolive.an)
        self.assertEqual(self.bib.autolive.text(), t.knopf_autolive_aus)

    def test_schalter_gross_und_sichtbar(self):
        k = self.bib.autolive
        self.assertTrue(k.isVisible())
        self.assertGreaterEqual(k.height(), self.E.groessen.knopf_hoehe)
        self.assertGreaterEqual(k.width(), 200)
        # Text passt in den Knopf (nicht abgeschnitten)
        for text in (self.E.texte.knopf_autolive_an, self.E.texte.knopf_autolive_aus):
            self.assertLess(k.fontMetrics().horizontalAdvance(text), k.width() - 20, text)

    # --- Aus: alles wie bisher ---------------------------------------------
    def test_aus_auswaehlen_schickt_nichts_live(self):
        vorher = self.netz.anzahl("ShowOverlay")
        klick(self.kachel("Countdown"))
        self.assertEqual(self.b.name.text(), "Countdown")
        warte(500)
        self.assertFalse(self.sichtbar("Countdown"))
        self.assertEqual(self.netz.anzahl("ShowOverlay"), vorher)
        klick(self.b.einblenden)  # erst der Live-Klick schaltet
        self.assertTrue(warte_bis(lambda: self.sichtbar("Countdown"), 3000))

    # --- An -----------------------------------------------------------------
    def test_an_klick_geht_sofort_live_andere_bleiben_live(self):
        self.autolive_an()
        klick(self.kachel("Countdown"))
        self.assertTrue(warte_bis(lambda: self.sichtbar("Countdown"), 3000))
        self.assertTrue(warte_bis(lambda: self.b.tally_text.text() == self.E.texte.overlay_im_stream, 3000))
        self.assertTrue(self.sichtbar("News-Ticker"))  # war schon live, bleibt live
        klick(self.kachel("Bauchbinde"))
        self.assertTrue(warte_bis(lambda: self.sichtbar("Bauchbinde"), 3000))
        warte(300)
        self.assertTrue(self.sichtbar("Countdown"))  # geht durch Autolive NICHT aus
        self.assertTrue(self.sichtbar("News-Ticker"))
        self.assertEqual(self.netz.anzahl("HideOverlay"), 0)

    def test_schon_live_schickt_nichts(self):
        self.autolive_an()
        vorher = self.netz.anzahl("ShowOverlay")
        klick(self.kachel("News-Ticker"))
        warte(400)
        self.assertEqual(self.netz.anzahl("ShowOverlay"), vorher)

    def test_schon_ausgewaehlte_kachel_nochmal_anklicken(self):
        self.assertTrue(self.kachel("Bauchbinde").isChecked())  # beim Start ausgewählt
        self.autolive_an()
        warte(300)
        self.assertFalse(self.sichtbar("Bauchbinde"))  # Einschalten allein schickt nichts live
        klick(self.kachel("Bauchbinde"))
        self.assertTrue(warte_bis(lambda: self.sichtbar("Bauchbinde"), 3000))

    def test_ausblenden_bleibt_aus(self):
        """Mit Autolive live – dann von Hand ausgeblendet: Autolive schaltet NICHT wieder ein."""
        self.autolive_an()
        klick(self.kachel("Countdown"))
        self.assertTrue(warte_bis(lambda: self.b.ausblenden.isEnabled(), 3000))
        klick(self.b.ausblenden)
        self.assertTrue(warte_bis(lambda: not self.sichtbar("Countdown"), 3000))
        warte(800)
        self.assertFalse(self.sichtbar("Countdown"))
        self.assertTrue(self.b.einblenden.isEnabled())

    def test_einblenden_ausblenden_knoepfe_gehen_weiter(self):
        self.autolive_an()
        klick(self.kachel("Bauchbinde"))
        self.assertTrue(warte_bis(lambda: self.b.ausblenden.isEnabled(), 3000))
        klick(self.b.ausblenden)
        self.assertTrue(warte_bis(lambda: self.b.einblenden.isEnabled(), 3000))
        klick(self.b.einblenden)
        self.assertTrue(warte_bis(lambda: self.sichtbar("Bauchbinde"), 3000))

    def test_wieder_aus(self):
        self.autolive_an()
        klick(self.bib.autolive)
        self.assertFalse(self.f.autolive.an)
        klick(self.kachel("Countdown"))
        warte(500)
        self.assertFalse(self.sichtbar("Countdown"))

    def test_selbst_gewaehlt_loest_nicht_aus(self):
        """OpenRegie wählt selbst (Liste neu laden, „Zurück zur Auswahl“): nichts geht live."""
        self.autolive_an()
        vorher = self.netz.anzahl("ShowOverlay")
        self.bib.waehlen(next(k for k, o in self.uno.overlays.items() if o.name == "Countdown"))
        self.f._zurueck_zur_auswahl()
        klick(self.bib.knopf_neu)  # ↻ Liste neu laden
        warte(1500)
        self.assertEqual(self.netz.anzahl("ShowOverlay"), vorher)
        self.assertFalse(self.sichtbar("Bauchbinde"))
        self.assertFalse(self.sichtbar("Countdown"))

    def test_fehler_wird_verstaendlich_gemeldet(self):
        self.autolive_an()
        self.netz.uno_kaputt = True
        klick(self.kachel("Countdown"))
        self.assertTrue(warte_bis(lambda: self.bib.meldung.isVisible() and self.bib.meldung.text(), 3000))
        self.assertNotIn("500", self.bib.meldung.text())
        self.assertFalse(self.sichtbar("Countdown"))

    def test_schnell_hintereinander(self):
        self.autolive_an()
        for _ in range(3):
            klick(self.kachel("Countdown"))
            klick(self.kachel("Bauchbinde"))
        self.assertTrue(warte_bis(lambda: self.sichtbar("Countdown") and self.sichtbar("Bauchbinde"), 3000))
        warte(500)
        self.assertLessEqual(self.netz.anzahl("ShowOverlay"), 6)
        self.assertEqual(self.netz.anzahl("HideOverlay"), 0)

    def test_oberflaeche_bleibt_fluessig(self):
        self.autolive_an()
        self.netz.verzoegerung = 1.5  # Uno antwortet langsam
        klick(self.kachel("Countdown"))
        pause = groesste_pause_ms(1000)
        self.assertLess(pause, 250, f"Oberfläche hing {pause:.0f} ms")
        self.assertTrue(warte_bis(lambda: self.sichtbar("Countdown"), 5000))


class AutoliveEinzelUnoTest(unittest.TestCase):
    """Einzel-Uno wie Kevins „Countdown | Circles“ – auch während es noch geladen wird."""

    def setUp(self):
        app()
        self.netz = FalschesInternet()
        self.E = internet_einstellungen(self.netz)
        self.speicher = Arbeitsspeicher()
        self.speicher.json_schreiben("uno", [{"name": "Countdown | Circles", "token": EINZEL_TOKEN, "einzeln": True}])
        self.obs = FalschesObs(passwort="geheim")
        oe, _ = obs_einstellungen(szenensammlung="")
        self.v = ObsVerbindung(oe, self.E.texte, zugang_finden=zugang(self.obs.port), obs_laeuft=lambda: True)
        self.m = ObsMotor(oe, self.E.texte, self.v, obs_laeuft=lambda: True)
        self.vs = Vorschau(self.v, self.E.vorschau)
        self.uno = UnoVerwaltung(self.E.uno, self.E.texte, self.speicher)
        self.twitch = TwitchKonto(self.E.twitch, self.E.texte, self.speicher)
        self.al = Autolive(self.E.texte, self.uno, merken=False)
        self.al.setzen(True)  # wie „beim letzten Mal an gewesen“
        self.f = Hauptfenster(self.E, self.v, self.vs, self.m, self.uno, self.twitch, autolive=self.al)
        self.f.twitch_bereich._browser_oeffnen = lambda *_: None
        self.f.resize(1600, 900)
        self.f.show()
        self.b = self.f.overlay_bedienfeld

    def tearDown(self):
        self.vs.anhalten()
        self.uno.beenden()
        self.twitch.beenden()
        self.v.beenden()
        self.obs.beenden()
        self.netz.beenden()
        self.f._schliessen_erlaubt = True
        self.f.close()
        self.f.deleteLater()
        warte(20)

    def kachel(self):
        return next(iter(self.f.bibliothek.kacheln.values()))

    def assertNoLiveBefehl(self):
        """Kein Schaltbefehl (PATCH) ging an Uno, und es ist nicht komplett sichtbar."""
        self.assertEqual([b for b in self.netz.einzel_befehle if "PATCH" in b], [])
        self.assertFalse(self.netz.einzel.komplett_sichtbar())

    def test_start_mit_autolive_an_schickt_nichts_live(self):
        self.assertTrue(self.f.bibliothek.autolive.isChecked())  # gemerkt: gleich rot zu sehen
        self.uno.laden()
        self.twitch.laden()
        self.assertTrue(warte_bis(lambda: self.b.overlay is not None and self.b.overlay.bereit, 5000))
        warte(800)
        self.assertNoLiveBefehl()  # beim Start automatisch ausgewählt – bleibt, wie es war

    def test_klick_waehrend_laden_geht_live_sobald_bereit(self):
        self.netz.verzoegerung = 0.6
        self.uno.laden()
        self.assertTrue(warte_bis(lambda: self.f.bibliothek.kacheln and not self.kachel().overlay.bereit, 3000))
        klick(self.kachel())
        self.assertFalse(self.netz.einzel.komplett_sichtbar())
        self.netz.verzoegerung = 0
        self.assertTrue(warte_bis(lambda: self.netz.einzel.komplett_sichtbar(), 6000))
        self.assertTrue(warte_bis(lambda: self.b.tally_text.text() == self.E.texte.overlay_im_stream, 3000))

    def test_klick_geht_live_und_countdown_bedienbar(self):
        self.uno.laden()
        self.assertTrue(warte_bis(lambda: self.b.overlay is not None and self.b.overlay.bereit, 5000))
        klick(self.kachel())
        self.assertTrue(warte_bis(lambda: self.netz.einzel.komplett_sichtbar(), 3000))
        # Countdown geht ganz normal weiter
        self.assertTrue(warte_bis(lambda: self.b.start.isEnabled(), 3000))
        klick(self.b.start)
        self.assertTrue(warte_bis(lambda: self.netz.einzel.werte and self.netz.einzel.restzeit_s() > 0
                                  and self._laeuft(), 3000))
        self.assertTrue(warte_bis(lambda: self.b.ausblenden.isEnabled(), 3000))
        klick(self.b.ausblenden)
        self.assertTrue(warte_bis(lambda: self.netz.einzel.ganz_aus(), 3000))

    def _laeuft(self):
        from .falsches_internet import CONTENT
        return bool(self.netz.einzel.werte[CONTENT]["Timer"]["isRunning"])

    def test_wartet_nicht_ewig(self):
        alt = amod.WARTEN_MS
        amod.WARTEN_MS = 400
        try:
            self.netz.verzoegerung = 3
            self.uno.laden()
            self.assertTrue(warte_bis(lambda: self.f.bibliothek.kacheln, 3000))
            klick(self.kachel())
            self.assertTrue(warte_bis(lambda: self.f.bibliothek.meldung.text()
                                      == self.E.texte.meldung_autolive_nicht_bereit, 3000))
            self.netz.verzoegerung = 0
            self.assertTrue(warte_bis(lambda: self.kachel().overlay.bereit, 8000))
            warte(500)
            self.assertNoLiveBefehl()  # später nicht doch noch live
        finally:
            amod.WARTEN_MS = alt

    def test_ausschalten_waehrend_warten(self):
        self.netz.verzoegerung = 0.6
        self.uno.laden()
        self.assertTrue(warte_bis(lambda: self.f.bibliothek.kacheln and not self.kachel().overlay.bereit, 3000))
        klick(self.kachel())
        klick(self.f.bibliothek.autolive)  # aus
        self.netz.verzoegerung = 0
        self.assertTrue(warte_bis(lambda: self.kachel().overlay.bereit, 6000))
        warte(500)
        self.assertNoLiveBefehl()


class AutoliveMerkenTest(unittest.TestCase):
    def setUp(self):
        app()
        self.E = einstellungen.lade()
        self.ordner = tempfile.TemporaryDirectory()
        self.datei = Path(self.ordner.name) / "openregie" / "merken.json"
        self.uno = UnoVerwaltung(self.E.uno, self.E.texte, Arbeitsspeicher())
        self.alle = []

    def tearDown(self):
        # erst fertig speichern lassen, dann den Testordner löschen
        warte_bis(lambda: all(a._hintergrund.offen == 0 for a in self.alle), 3000)
        self.uno.beenden()
        self.ordner.cleanup()

    def neu(self, datei=None):
        a = Autolive(self.E.texte, self.uno, datei=datei or self.datei)
        self.alle.append(a)
        a.laden()
        self.assertTrue(warte_bis(lambda: a.geladen, 3000))
        return a

    def test_erster_start_aus(self):
        self.assertFalse(self.neu().an)
        self.assertFalse(self.datei.exists())  # nur Lesen legt nichts an

    def test_merkt_sich_an_und_aus(self):
        a = self.neu()
        a.setzen(True)
        self.assertTrue(warte_bis(lambda: self.datei.exists(), 3000))
        self.assertEqual(json.loads(self.datei.read_text())["autolive"], True)
        self.assertTrue(self.neu().an)  # „Neustart“
        b = self.neu()
        b.setzen(False)
        self.assertTrue(warte_bis(lambda: json.loads(self.datei.read_text())["autolive"] is False, 3000))
        self.assertFalse(self.neu().an)

    def test_kaputte_datei_heisst_aus(self):
        self.datei.parent.mkdir(parents=True)
        for inhalt in ("{kaputt", "[]", '{"autolive": "ja"}', '{"autolive": 1}', ""):
            self.datei.write_text(inhalt)
            self.assertFalse(self.neu().an, inhalt)

    def test_andere_eintraege_bleiben_erhalten(self):
        self.datei.parent.mkdir(parents=True)
        self.datei.write_text('{"spaeter": 42}')
        self.neu().setzen(True)
        self.assertTrue(warte_bis(lambda: json.loads(self.datei.read_text()).get("autolive") is True, 3000))
        self.assertEqual(json.loads(self.datei.read_text())["spaeter"], 42)

    def test_schalten_vor_dem_laden_gewinnt(self):
        self.datei.parent.mkdir(parents=True)
        self.datei.write_text('{"autolive": true}')
        a = Autolive(self.E.texte, self.uno, datei=self.datei)
        self.alle.append(a)
        a.setzen(False)  # Kevin klickt, bevor die Datei gelesen ist
        a.laden()
        self.assertTrue(warte_bis(lambda: a.geladen, 3000))
        warte(100)
        self.assertFalse(a.an)

    def test_speichern_geht_nicht_meldung(self):
        sperre = Path(self.ordner.name) / "datei_statt_ordner"
        sperre.write_text("x")
        a = self.neu(sperre / "merken.json")
        meldungen = []
        a.meldung.connect(meldungen.append)
        a.setzen(True)
        self.assertTrue(warte_bis(lambda: meldungen, 3000))
        self.assertEqual(meldungen[0], self.E.texte.meldung_autolive_merken)
        self.assertTrue(a.an)  # gilt trotzdem für diese Sitzung

    def test_signal_nur_bei_aenderung(self):
        a = self.neu()
        signale = []
        a.geaendert.connect(signale.append)
        a.setzen(False)
        a.setzen(True)
        a.setzen(True)
        self.assertEqual(signale, [True])

    def test_echte_datei_wird_in_tests_nicht_angefasst(self):
        a = Autolive(self.E.texte, self.uno, merken=False)
        a.laden()
        a.setzen(True)
        warte(100)
        self.assertNotEqual(a._datei, self.datei)
        self.assertIsNone(a._hintergrund)


if __name__ == "__main__":
    unittest.main()
