"""Autolive (ab Build 1.2.4): Eine Grafik, die man in der Bibliothek ANKLICKT, geht sofort live.

Regeln:
  - Nur ein Klick von Kevin löst aus. Wählt OpenRegie selbst eine Grafik aus (beim Start, nach
    „Liste neu laden“), passiert nichts. Sonst ginge beim Start etwas ungewollt live.
  - Andere Grafiken, die schon live sind, bleiben live.
  - Ist die Grafik noch nicht fertig geladen oder gerade beschäftigt, wird kurz gewartet
    (höchstens WARTEN_MS). Klickt man inzwischen etwas anderes an, entfällt das Warten.
  - An/Aus wird gemerkt (Datei im Hintergrund lesen/schreiben – das Regiepult friert nie ein).
    Beim ersten Start und wenn die Datei kaputt ist: AUS (die sichere Seite).
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from ..hintergrund import Hintergrund
from .verwaltung import EIN_AUS, Overlay, UnoVerwaltung

log = logging.getLogger("openregie.autolive")

WARTEN_MS = 15000


def standard_datei() -> Path:
    basis = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    return basis / "openregie" / "merken.json"


def _lesen(pfad: Path) -> dict:
    if not pfad.exists():
        return {}
    daten = json.loads(pfad.read_text(encoding="utf-8"))
    return daten if isinstance(daten, dict) else {}


def _schreiben(pfad: Path, daten: dict) -> None:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    neu = pfad.with_suffix(".neu")
    neu.write_text(json.dumps(daten, ensure_ascii=False, indent=2), encoding="utf-8")
    neu.chmod(0o600)
    neu.replace(pfad)  # erst ganz schreiben, dann tauschen: nie eine halbe Datei


class Autolive(QObject):
    geaendert = Signal(bool)  # an/aus hat sich geändert
    meldung = Signal(str)  # Fehler beim Live-Schalten (verständlicher Text)

    def __init__(self, texte, uno: UnoVerwaltung, parent=None, datei: Path | None = None,
                 merken: bool = True, hintergrund: Hintergrund | None = None):
        """merken=False: nichts lesen oder schreiben (für Tests)."""
        super().__init__(parent)
        self.t = texte
        self.uno = uno
        self.an = False
        self.geladen = not merken
        self._merken = merken
        self._datei = datei or standard_datei()
        self._daten: dict = {}
        self._vom_nutzer_geaendert = False
        self._hintergrund = (hintergrund or Hintergrund(self, name="openregie-merken")) if merken else None
        self._wartet_auf: str | None = None  # Schlüssel der Grafik, die live gehen soll, sobald sie bereit ist
        self._wartezeit = QTimer(self)
        self._wartezeit.setSingleShot(True)
        self._wartezeit.timeout.connect(self._warten_vorbei)
        uno.overlay_geaendert.connect(self._overlay_geaendert)

    # --- Merken ------------------------------------------------------------
    def laden(self) -> None:
        if not self._merken:
            return
        pfad = self._datei

        def fertig(daten, fehler):
            self.geladen = True
            if fehler is not None:
                log.warning("Gemerkte Einstellungen nicht lesbar (%s): %s – Autolive bleibt aus", pfad, fehler)
                daten = {}
            self._daten = dict(daten or {})
            if self._vom_nutzer_geaendert:
                return  # Kevin hat schon selbst geschaltet – das gilt
            an = self._daten.get("autolive") is True  # alles außer echtem „true“ = aus
            log.info("Autolive beim Start: %s", "an" if an else "aus")
            if an != self.an:
                self.an = an
                self.geaendert.emit(an)

        self._hintergrund.ausfuehren(lambda: _lesen(pfad), fertig)

    def setzen(self, an: bool) -> None:
        """Vom Schalter: an oder aus (wird gemerkt)."""
        an = bool(an)
        self._vom_nutzer_geaendert = True
        if not an:
            self._warten_beenden()
        if an == self.an:
            return
        self.an = an
        log.info("Autolive %s", "an" if an else "aus")
        self.geaendert.emit(an)
        if self._merken:
            self._daten["autolive"] = an
            daten, pfad = dict(self._daten), self._datei

            def fertig(_e, fehler):
                if fehler is not None:
                    log.error("Autolive nicht gemerkt: %s", fehler)
                    self.meldung.emit(self.t.meldung_autolive_merken)

            self._hintergrund.ausfuehren(lambda: _schreiben(pfad, daten), fertig)

    # --- Auswahl -----------------------------------------------------------
    def auswahl_geaendert(self, schluessel: str) -> None:
        """Jede Auswahl (auch von OpenRegie selbst): wartet etwas anderes, entfällt das."""
        if self._wartet_auf is not None and schluessel != self._wartet_auf:
            self._warten_beenden()

    def vom_nutzer_gewaehlt(self, schluessel: str) -> None:
        """Kevin hat eine Grafik angeklickt."""
        if not self.an:
            return
        overlay = self.uno.overlays.get(schluessel)
        if overlay is None:
            return
        if not overlay.bereit or overlay.beschaeftigt:
            log.info("Autolive: „%s“ ist noch nicht bereit – geht live, sobald sie bereit ist", overlay.name)
            self._wartet_auf = schluessel
            self._wartezeit.start(WARTEN_MS)
            return
        self._live(overlay)

    def _overlay_geaendert(self, overlay: Overlay) -> None:
        if self._wartet_auf != overlay.schluessel or self.uno.overlays.get(overlay.schluessel) is not overlay:
            return
        if overlay.bereit and not overlay.beschaeftigt:
            self._warten_beenden()
            if self.an:
                self._live(overlay)

    def _warten_vorbei(self) -> None:
        if self._wartet_auf is not None:
            overlay = self.uno.overlays.get(self._wartet_auf)
            log.warning("Autolive: „%s“ wurde nicht rechtzeitig bereit", overlay.name if overlay else "?")
            self._wartet_auf = None
            self.meldung.emit(self.t.meldung_autolive_nicht_bereit)

    def _warten_beenden(self) -> None:
        self._wartet_auf = None
        self._wartezeit.stop()

    def _live(self, overlay: Overlay) -> None:
        if EIN_AUS in overlay.nicht_unterstuetzt:
            self.meldung.emit(self.t.meldung_autolive_geht_nicht)
            return
        if overlay.sichtbar is True:
            return  # schon live – nichts zu tun
        log.info("Autolive: „%s“ geht live", overlay.name)

        def fertig(ok, fehler):
            if not ok and fehler:
                self.meldung.emit(fehler)

        self.uno.sichtbar_setzen(overlay, True, fertig)
