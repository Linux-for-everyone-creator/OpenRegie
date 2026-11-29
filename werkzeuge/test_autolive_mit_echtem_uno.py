"""Autolive (Build 1.2.4) im echten Regiepult-Fenster mit dem ECHTEN Overlays.uno prüfen.

Gebaut für „Countdown | Circles“. OBS wird nur nachgeahmt (es wird nichts gestreamt).
Bedient wird wie von Hand: Kacheln und Knöpfe werden angeklickt.

ACHTUNG: Das Overlay wird mehrmals für ein paar Sekunden EINGEBLENDET. Der Countdown wird
gestartet, angehalten und zurückgesetzt. Am Ende ist alles wieder ausgeblendet und zurückgesetzt.
Nicht während eines Streams laufen lassen!

Die Adresse steht NUR in daten/geheim.toml (wird nicht in Git gespeichert).
Aufruf:  python3 werkzeuge/test_autolive_mit_echtem_uno.py --ja-schalten
"""
import json, os, sys, tomllib, urllib.request
from pathlib import Path

ORDNER = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ORDNER))
if "--ja-schalten" not in sys.argv:
    print(__doc__)
    sys.exit(1)
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from tests.hilfen import app, obs_einstellungen, warte, warte_bis, zugang
from tests.falsches_obs import FalschesObs
from openregie import einstellungen
from openregie.geheimspeicher import Arbeitsspeicher
from openregie.obs.motor import ObsMotor
from openregie.obs.verbindung import ObsVerbindung
from openregie.obs.vorschau import Vorschau
from openregie.oberflaeche.hauptfenster import Hauptfenster
from openregie.twitch.konto import TwitchKonto
from openregie.uno import einzel
from openregie.uno.autolive import Autolive
from openregie.uno.verwaltung import UnoVerwaltung, token_aus_text

app()
adresse = tomllib.load(open(ORDNER / "daten" / "geheim.toml", "rb"))["uno"]["adresse"]
t = token_aus_text(adresse)
E = einstellungen.lade()
erg = []


def pruef(name, ok, info=""):
    erg.append(bool(ok))
    print(("OK    " if ok else "FEHLER"), name, info, flush=True)


def roh():
    d = json.loads(urllib.request.urlopen(f"https://app.overlays.uno/apiv2/controlapps/{t}/control", timeout=15).read())
    zeigen = next((s["payload"].get("ShowOverlay") for s in d if "ShowOverlay" in s["payload"]), None)
    teile = {s["subCompositionName"]: s["state"] for s in d}
    return zeigen, teile, d[0]["payload"].get("Active")


def live_bei_uno():
    zeigen, teile, aktiv = roh()
    return zeigen is True and aktiv is True and all(teile.get(n) == "In" for n in ("mainComposition", "Content", "Countdown"))


def aus_bei_uno():
    return roh()[0] is False


def klick(k):
    assert k.isVisible() and k.isEnabled(), k.text() if hasattr(k, "text") else k
    QTest.mouseClick(k, Qt.MouseButton.LeftButton)


# --- Vorher: sicher ausgeblendet (mit einer eigenen, schlichten Verbindung) -------------------
u0 = UnoVerwaltung(E.uno, E.texte, Arbeitsspeicher())
r = []
u0.projekt_hinzufuegen(adresse, lambda ok, m: r.append((ok, m)))
warte_bis(lambda: r, 20000)
o0 = next(iter(u0.overlays.values()))
DAUER = o0.dauer or 0
r = []
u0.sichtbar_setzen(o0, False, lambda ok, f: r.append(ok))
warte_bis(lambda: r, 15000)
u0.beenden()
warte(1000)
pruef("Vorher ausgeblendet", aus_bei_uno(), str(roh()))

# --- Regiepult wie beim echten Start – Autolive war „beim letzten Mal“ an ------------------
speicher = Arbeitsspeicher()
obs = FalschesObs(passwort="geheim")
oe, _ = obs_einstellungen(szenensammlung="")
v = ObsVerbindung(oe, E.texte, zugang_finden=zugang(obs.port), obs_laeuft=lambda: True)
m = ObsMotor(oe, E.texte, v, obs_laeuft=lambda: True)
vs = Vorschau(v, E.vorschau)
u = UnoVerwaltung(E.uno, E.texte, speicher)
tw = TwitchKonto(E.twitch, E.texte, speicher)
al = Autolive(E.texte, u, merken=False)  # Kevins echte Merk-Datei wird nicht angefasst
al.setzen(True)
f = Hauptfenster(E, v, vs, m, u, tw, autolive=al)
f.twitch_bereich._browser_oeffnen = lambda *_: None
f.resize(1600, 900)
f.show()
u.laden()
r = []
u.projekt_hinzufuegen(adresse, lambda ok, m_: r.append((ok, m_)))
warte_bis(lambda: r, 20000)
bib, b = f.bibliothek, f.overlay_bedienfeld
pruef("Uno im Fenster geladen", warte_bis(lambda: b.overlay is not None and b.overlay.bereit, 20000),
      b.overlay.name if b.overlay else "")
kachel = next(iter(bib.kacheln.values()))
pruef("Schalter beim Start rot: AUTOLIVE AN", bib.autolive.isChecked() and bib.autolive.text() == E.texte.knopf_autolive_an)
warte(3000)
pruef("Start-Auswahl schickt NICHTS live", aus_bei_uno(), str(roh()))

# --- Autolive AUS: wie bisher ------------------------------------------------------------
klick(bib.autolive)
pruef("Schalter aus", not al.an and bib.autolive.text() == E.texte.knopf_autolive_aus)
klick(kachel)
warte(3000)
pruef("AUS: Kachel anklicken → bleibt aus", aus_bei_uno(), str(roh()))

# --- Autolive AN -------------------------------------------------------------------------
klick(bib.autolive)
pruef("Schalter an", al.an and bib.autolive.isChecked())
klick(kachel)
pruef("AN: Kachel anklicken → geht live (komplett, mit Zahlen)", warte_bis(live_bei_uno, 15000), str(roh()))
pruef("  „Im Stream“ im Fenster", warte_bis(lambda: b.tally_text.text() == E.texte.overlay_im_stream, 10000),
      b.tally_text.text())
klick(kachel)
warte(2000)
pruef("Nochmal anklicken → bleibt live", live_bei_uno())
pruef("Keine rote Meldung", not bib.meldung.isVisible() and not b.meldung_schalter.isVisible(), bib.meldung.text())

# --- Ausblenden von Hand bleibt aus ------------------------------------------------------
pruef("Ausblenden-Knopf bereit", warte_bis(lambda: b.ausblenden.isEnabled(), 10000))
klick(b.ausblenden)
pruef("Ausblenden", warte_bis(aus_bei_uno, 15000), str(roh()))
warte(3000)
pruef("  Autolive schaltet NICHT wieder ein", aus_bei_uno(), str(roh()))

# --- Countdown läuft mit Autolive an ganz normal -----------------------------------------
o = b.overlay
pruef("Start-Knopf bereit", warte_bis(lambda: b.start.isEnabled(), 10000))
klick(b.start)
pruef("Countdown Start", warte_bis(lambda: bool(o.timer and o.timer.get("isRunning")), 15000))
warte(3000)
pruef("Pause-Knopf bereit", warte_bis(lambda: b.pause.isEnabled(), 10000))
klick(b.pause)
pruef("Countdown Pause", warte_bis(lambda: bool(o.timer) and not o.timer.get("isRunning"), 15000),
      einzel.zeit_text(o.restzeit_ms()))
pruef("  zählt richtig", (DAUER - 6) * 1000 <= o.restzeit_ms() <= (DAUER - 2) * 1000, einzel.zeit_text(o.restzeit_ms()))
pruef("Zurück-Knopf bereit", warte_bis(lambda: b.zurueck.isEnabled(), 10000))
klick(b.zurueck)
pruef("Countdown zurück", warte_bis(lambda: o.restzeit_ms() == DAUER * 1000, 15000), einzel.zeit_text(o.restzeit_ms()))
pruef("  Overlay blieb dabei aus", aus_bei_uno(), str(roh()))

# --- Aufräumen -----------------------------------------------------------------------------
klick(bib.autolive)  # aus
pruef("Am Ende: ausgeblendet, Dauer wie vorher", aus_bei_uno() and o.dauer == DAUER,
      f"{roh()} Dauer {einzel.zeit_text(DAUER * 1000)}")
vs.anhalten(); u.beenden(); tw.beenden(); v.beenden(); obs.beenden()
f._schliessen_erlaubt = True
f.close()
print()
print(f"{sum(erg)} von {len(erg)} Prüfungen bestanden")
sys.exit(0 if all(erg) else 1)
