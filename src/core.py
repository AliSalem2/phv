"""
Kernmodule: Profile laden, Beweise sichern, Ergebnisse schreiben, Prüfregeln.

Enthaelt keine anbieterspezifische Logik. Die steht in providers/.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
from dataclasses import dataclass, field, asdict
from datetime import date, datetime
from pathlib import Path
from typing import Any

import openpyxl

# --------------------------------------------------------------------------
# Profile
# --------------------------------------------------------------------------


@dataclass
class Profile:
    profile_id: str
    bezeichnung: str
    haushalt: str
    geburtsdatum: str          # TT.MM.JJJJ
    alter: int
    plz: str
    ort: str
    kinder_anzahl: int
    partner: str               # ja | nein
    schadenfrei_3j: str
    schadenfrei_5j: str
    vorversicherung_5j: str
    oeffentlicher_dienst: str

    def alter_am(self, stichtag: date) -> int:
        """Alter zum Stichtag aus dem Geburtsdatum berechnen.

        Die Spalte 'alter' im Katalog ist nur eine Lesehilfe. Massgeblich ist
        immer dieser berechnete Wert, damit ein Lauf reproduzierbar bleibt.
        """
        tag, monat, jahr = (int(x) for x in self.geburtsdatum.split("."))
        jahre = stichtag.year - jahr
        if (stichtag.month, stichtag.day) < (monat, tag):
            jahre -= 1
        return jahre


def lade_profile(pfad: Path) -> list[Profile]:
    """Profile aus dem Excel-Katalog lesen (Blatt 'Profile')."""
    wb = openpyxl.load_workbook(pfad, data_only=True)
    ws = wb["Profile"]

    kopf = [c.value for c in ws[1]]
    felder = {f.name for f in Profile.__dataclass_fields__.values()}

    profile: list[Profile] = []
    for zeile in ws.iter_rows(min_row=2, values_only=True):
        if not zeile or not zeile[0]:
            continue                      # Leerzeile oder Fussnote
        daten = dict(zip(kopf, zeile))
        if not str(daten.get("profile_id", "")).strip().startswith("P"):
            continue
        daten = {k: v for k, v in daten.items() if k in felder}
        daten["plz"] = str(daten["plz"]).zfill(5)
        daten["alter"] = int(daten["alter"])
        daten["kinder_anzahl"] = int(daten["kinder_anzahl"] or 0)
        profile.append(Profile(**daten))
    return profile


# --------------------------------------------------------------------------
# Ergebnis
# --------------------------------------------------------------------------


@dataclass
class Ergebnis:
    """Eine Zeile der Ergebnistabelle: ein Profil bei einem Anbieter in einem Tarif."""

    # Identitaet
    run_id: str = ""
    zeitstempel: str = ""
    profile_id: str = ""
    anbieter: str = ""
    tarif: str = ""
    ziel_tarif: bool = False

    # Ergebnis
    deckungssumme: str = ""
    preis_brutto_jahr: float | None = None
    preis_netto_jahr: float | None = None
    zahlweise: str = "jaehrlich"
    waehrung: str = "EUR"

    # Was tatsaechlich eingegeben wurde (Audit-Spur)
    haushalt_kategorie: str = ""
    alter_verwendet: int | None = None
    geburtsdatum_verwendet: str = ""
    plz_verwendet: str = ""
    schadenfrei_antwort: str = ""
    vorversicherung_antwort: str = ""
    selbstbeteiligung: str = "keine"
    papierlos: str = "n/a"
    seniorentarif_erkannt: str = "n/a"

    # Beweise
    quell_url: str = ""
    screenshots: str = ""
    dokumente: str = ""

    # Pruefungen
    pruef_ust: str = ""
    pruef_rabatt: str = ""
    delta_vorlauf: str = ""
    pruef_status: str = "offen"     # ok | geprueft_mensch | markiert | fehler
    pruef_hinweis: str = ""

    # Laufmetriken
    modell: str = ""
    dauer_sekunden: float | None = None
    kosten_usd: float | None = None


FELDER = list(Ergebnis.__dataclass_fields__.keys())


class Ledger:
    """Append-only CSV. Bestehende Zeilen werden nie veraendert."""

    def __init__(self, pfad: Path):
        self.pfad = pfad
        self.pfad.parent.mkdir(parents=True, exist_ok=True)
        if not self.pfad.exists():
            with self.pfad.open("w", newline="", encoding="utf-8") as f:
                csv.DictWriter(f, fieldnames=FELDER, delimiter=";").writeheader()

    def schreibe(self, e: Ergebnis) -> None:
        with self.pfad.open("a", newline="", encoding="utf-8") as f:
            csv.DictWriter(f, fieldnames=FELDER, delimiter=";").writerow(asdict(e))

    def lies_alle(self) -> list[dict[str, Any]]:
        with self.pfad.open(newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f, delimiter=";"))

    def letzter_preis(self, profile_id: str, anbieter: str, tarif: str,
                      papierlos: str = "n/a",
                      deckungssumme: str = "") -> float | None:
        """Letzter Bruttopreis derselben Kombination, fuer den Delta-Vergleich.

        Die Papierlos-Variante gehoert in den Schluessel. Ohne sie wuerde bei
        der Haftpflichtkasse die Zeile ohne Nachlass mit der Zeile mit
        Nachlass verglichen und der Lauf meldete einen Preissprung von 10 %,
        obwohl sich nur die Messbedingung unterscheidet.

        Aus demselben Grund die Deckungssumme: GVO Premium kostet mit 50 Mio.
        rund 13 % mehr als mit 20 Mio. (Lauf 20260923_1339). Ohne sie waere
        jede Zeile nach dem Umstellen markiert, ohne dass etwas falsch lief.
        """
        treffer = [
            r for r in self.lies_alle()
            if r["profile_id"] == profile_id
            and r["anbieter"] == anbieter
            and r["tarif"] == tarif
            and r.get("papierlos", "n/a") == papierlos
            and r.get("deckungssumme", "") == deckungssumme
            and r["preis_brutto_jahr"]
        ]
        return float(treffer[-1]["preis_brutto_jahr"]) if treffer else None


# --------------------------------------------------------------------------
# Beweissicherung
# --------------------------------------------------------------------------


class Beweise:
    """Screenshots und Dokumente je Lauf ablegen, mit Hash fuer Unveraenderlichkeit."""

    def __init__(self, basis: Path, run_id: str, profile_id: str, anbieter: str):
        self.ordner = basis / run_id / profile_id / anbieter
        self.ordner.mkdir(parents=True, exist_ok=True)
        self.screenshots: list[str] = []
        self.dokumente: list[str] = []
        self._schritt = 0
        self.log: list[dict] = []

    def screenshot(self, page, name: str) -> Path:
        self._schritt += 1
        ziel = self.ordner / f"{self._schritt:02d}_{name}.png"

        # Bei sehr langen Seiten scheitert die Vollbildaufnahme im sichtbaren
        # Browser gelegentlich ("Unable to capture screenshot"). Der Beweis ist
        # dann der sichtbare Ausschnitt; das wird protokolliert und nicht
        # stillschweigend uebergangen.
        umfang = "vollbild"
        try:
            page.screenshot(path=str(ziel), full_page=True)
        except Exception:
            umfang = "nur sichtbarer Bereich"
            page.screenshot(path=str(ziel))

        self.screenshots.append(ziel.name)
        self.log.append({
            "schritt": self._schritt,
            "name": name,
            "url": page.url,
            "zeit": datetime.now().isoformat(timespec="seconds"),
            "umfang": umfang,
            "sha256": _hash(ziel),
        })
        return ziel

    def dokument(self, download) -> Path:
        ziel = self.ordner / download.suggested_filename
        download.save_as(str(ziel))
        self.dokumente.append(ziel.name)
        return ziel

    def datei(self, name: str, inhalt: bytes) -> Path:
        """Dokument sichern, das nicht per Download-Klick kommt.

        Manche Rechner verlinken ihre Unterlagen mit target="_blank" und mit
        Sitzungstoken in der URL. Ein Klick oeffnet dann nur einen Tab. Der
        Inhalt wird deshalb ueber den Anfragekontext des Browsers geholt, der
        dieselben Cookies traegt.
        """
        ziel = self.ordner / name
        ziel.write_bytes(inhalt)
        self.dokumente.append(ziel.name)
        return ziel

    def eingabe_protokoll(self, eintraege: list[dict]) -> None:
        """Jede Eingabe: welches Feld, welcher Wert, auf welcher Seite."""
        (self.ordner / "eingaben.json").write_text(
            json.dumps(eintraege, indent=2, ensure_ascii=False), encoding="utf-8"
        )

    def abschliessen(self) -> None:
        (self.ordner / "schritte.json").write_text(
            json.dumps(self.log, indent=2, ensure_ascii=False), encoding="utf-8"
        )


def _hash(pfad: Path) -> str:
    return hashlib.sha256(pfad.read_bytes()).hexdigest()[:16]


# --------------------------------------------------------------------------
# Pruefregeln (deterministisch, ohne Modell)
# --------------------------------------------------------------------------

UST_SATZ = 1.19
TOLERANZ = 0.02


def preis_aus_text(text: str) -> float | None:
    """'64,26 EUR' oder 'Ihr Beitrag: 66,00 €' -> 66.0"""
    if not text:
        return None
    m = re.search(r"(\d{1,3}(?:\.\d{3})*,\d{2})", text)
    if not m:
        return None
    return float(m.group(1).replace(".", "").replace(",", "."))


def pruefe(e: Ergebnis, vorheriger_preis: float | None, profil: Profile,
           schadenfrei_feld: str = "schadenfrei_3j") -> Ergebnis:
    # Was der Anbieter-Adapter vermerkt hat, bleibt stehen. Dort steht die
    # fachliche Einordnung der Zeile, etwa die erzwungene Antwort
    # 'Vorversicherung: nein' oder eine Kategorie, die der Anbieter nicht
    # kennt. Die Pruefregeln haengen ihre Hinweise nur an.
    hinweise: list[str] = [e.pruef_hinweis] if e.pruef_hinweis else []
    # Gleiches gilt fuer eine Markierung des Adapters: er allein weiss, ob der
    # erfasste Preis wirklich von der vorgesehenen Abbruchseite stammt.
    status = "markiert" if e.pruef_status == "markiert" else "ok"

    # 1. Preis ueberhaupt vorhanden
    if e.preis_brutto_jahr is None:
        e.pruef_status = "fehler"
        # Einen bereits gesetzten Hinweis nicht ueberschreiben: bei einem
        # abgebrochenen Lauf steht dort die Ausnahme, also die eigentliche
        # Ursache. Ohne sie waere im Register jeder Fehler gleich formuliert.
        e.pruef_hinweis = " ".join(
            x for x in ("Kein Bruttopreis erfasst.", e.pruef_hinweis) if x)
        return e

    # 2. Umsatzsteuer-Quercheck, wo netto und brutto ausgewiesen sind
    if e.preis_netto_jahr:
        erwartet = round(e.preis_netto_jahr * UST_SATZ, 2)
        if abs(erwartet - e.preis_brutto_jahr) <= TOLERANZ:
            e.pruef_ust = "ok"
        else:
            e.pruef_ust = f"abweichung: erwartet {erwartet:.2f}"
            hinweise.append("Brutto entspricht nicht netto x 1,19.")
            status = "markiert"
    else:
        e.pruef_ust = "n/a"

    # 3. Eingabetreue: stimmen die verwendeten Werte mit dem Profil ueberein
    if e.plz_verwendet and e.plz_verwendet != profil.plz:
        hinweise.append(f"PLZ abweichend: {e.plz_verwendet} statt {profil.plz}.")
        status = "markiert"
    # Die Anbieter fragen unterschiedliche Zeitraeume ab (GVO und HK 3 Jahre,
    # Ammerlaender 5 Jahre). Verglichen wird mit dem Katalogfeld, das der
    # Adapter tatsaechlich benutzt hat.
    if e.schadenfrei_antwort and e.schadenfrei_antwort != getattr(profil, schadenfrei_feld):
        hinweise.append("Schadenfreiheit weicht vom Profil ab.")
        status = "markiert"

    # 4. Vollstaendigkeit der Beweise
    if not e.screenshots:
        hinweise.append("Kein Screenshot gesichert.")
        status = "markiert"

    # 5. Delta zum Vorlauf, im Kontext interpretiert
    if vorheriger_preis:
        delta = (e.preis_brutto_jahr - vorheriger_preis) / vorheriger_preis
        e.delta_vorlauf = f"{delta:+.1%}"
        if abs(delta) > 0.10:
            hinweise.append(
                "Preis weicht um mehr als 10 % vom Vorlauf ab. "
                "Pruefen, ob eine Profilaenderung (z. B. Altersschwelle) die Ursache ist."
            )
            status = "markiert"
    else:
        e.delta_vorlauf = "erstlauf"

    e.pruef_status = status
    e.pruef_hinweis = " ".join(hinweise)
    return e


# --------------------------------------------------------------------------
# Einwilligungsbanner
# --------------------------------------------------------------------------

# Es wird immer die datensparsamste Option gewaehlt. Nicht notwendige Cookies
# werden abgelehnt. Fuer einen Erhebungslauf ist keine Zustimmung zu
# Statistik- oder Marketing-Cookies noetig.
ABLEHNEN = [
    "Alle ablehnen",
    "Alles ablehnen",
    "Nur notwendige",
    "Nur erforderliche",
    "Ablehnen",
    "Verweigern",
    "Reject all",
]

# Einwilligungsdienste, deren Ablehnen-Schaltflaeche ein stabiles Testattribut
# hat. Sie werden zuerst versucht, weil ihr Banner im Shadow DOM liegt und der
# Beschriftungstext dort per Textsuche nicht gefunden wird. Playwright
# durchdringt offene Shadow Roots mit CSS-Selektoren.
ABLEHNEN_SELEKTOREN = [
    '[data-testid="uc-deny-all-button"]',          # Usercentrics
    '#CybotCookiebotDialogBodyButtonDecline',      # Cookiebot
]


def banner_wegklicken(page, timeout: int = 6000) -> str | None:
    """Einwilligungsbanner datensparsam schliessen.

    Gibt die benutzte Beschriftung zurueck, damit im Eingabeprotokoll steht,
    wie eingewilligt wurde. Es wird nie zugestimmt, immer abgelehnt.
    """
    page.wait_for_timeout(1200)          # Banner wird oft nachgeladen

    for selektor in ABLEHNEN_SELEKTOREN:
        try:
            knopf = page.locator(selektor)
            if knopf.count() > 0 and knopf.first.is_visible():
                beschriftung = (knopf.first.inner_text() or "").strip()
                knopf.first.click(timeout=timeout)
                page.wait_for_timeout(1000)
                return beschriftung or selektor
        except Exception:
            continue

    for rahmen in [page, *page.frames]:
        for text in ABLEHNEN:
            try:
                knopf = rahmen.get_by_role("button", name=text, exact=False)
                if knopf.count() == 0:
                    knopf = rahmen.locator(f"text={text}")
                if knopf.count() > 0 and knopf.first.is_visible():
                    knopf.first.click(timeout=timeout)
                    page.wait_for_timeout(800)
                    return text
            except Exception:
                continue
    return None
