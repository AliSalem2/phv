"""
Anbieter-Adapter: Ammerlaender Versicherung VVaG, Privathaftpflicht.

Aufbau des Rechners (Stand der Erhebung):
  1. Grunddaten       Lebenssituation, Vorversicherung, Ansprueche
  2. Produktauswahl   Tarife Exclusiv / Excellent mit Preis
  3. Vertragsdaten    <- hier wird abgebrochen, danach 'Personendaten'
  4. Personendaten
  5. Zusammenfassung

Wichtig:
  - Der Rechner ist eine JavaScript-Anwendung und holt den Preis von einer
    eigenen Domain. Im kopflosen Betrieb beantwortet dieser Dienst die
    Vorabfrage des Browsers nicht, die Anwendung zeigt dann nur
    "Ihr Anfrage konnte leider nicht korrekt verarbeitet werden" und bleibt
    ohne Preis. Deshalb BRAUCHT_SICHTBAR.
  - Alter und Postleitzahl werden erst nach dem Preis abgefragt und liegen
    damit hinter dem Abbruchpunkt. Alter, Geburtsdatum und PLZ bleiben in der
    Ergebniszeile leer: dort steht nur, was tatsaechlich eingegeben wurde.
  - Schritt 3 'Vertragsdaten' enthaelt nur Vertragsbeginn und Neu-/
    Aenderungsantrag, keine persoenlichen Daten (Sonde 23.09.2026). Er ist
    damit die letzte Seite vor 'Personendaten'; der Endpreis wird dort
    gelesen, ohne etwas einzugeben.
  - Nicht waehlbare Deckungssummen stehen weiter im Dokument, tragen aber die
    Klasse 'blur'; die gewaehlte traegt 'clicked'. Exclusiv: 30 Mio.
    vorbelegt, 50 Mio. nicht waehlbar. Excellent: 30 Mio. nicht waehlbar.
  - 'Ansprueche erhoben' ist die Umkehrung von 'schadenfrei' im Katalog.
  - Vorversicherung wird immer mit 'nein' beantwortet, weil 'ja' eine echte
    Versicherungsscheinnummer verlangt. Preisfolge laut Voruntersuchung:
    +10 %. Alle Preise dieses Anbieters sind damit Neukundenpreise.
  - Der Preis auf der Tarifkachel ist nicht der Endpreis: nach der Wahl von
    Tarif und Deckungssumme wird er in der Seitenleiste neu gelesen.
"""
from __future__ import annotations

from datetime import date

from core import Beweise, Ergebnis, Profile, banner_wegklicken, preis_aus_text

URL = "https://tarifrechner.ammerlaender-versicherung.de/HP/"
ANBIETER = "Ammerlaender"
ZIEL_TARIF = "Excellent"
STOPP = "Schritt 'Vertragsdaten', vor 'Personendaten'"

# Der Preisdienst liegt auf einer anderen Domain und antwortet dem kopflosen
# Browser nicht. run.py startet diesen Anbieter deshalb sichtbar.
BRAUCHT_SICHTBAR = True

TARIFE = ["Exclusiv", "Excellent"]

# Der Rechner fragt nach Anspruechen in den letzten 5 Jahren, nicht 3.
# run.py gibt das an die Pruefregel weiter, damit sie die Antwort mit dem
# richtigen Katalogfeld vergleicht.
SCHADENFREI_FELD = "schadenfrei_5j"

# Zuordnung Profil-Haushalt -> Kachel im Rechner. Dieser Anbieter hat als
# einziger eine eigene Kategorie fuer Alleinerziehende.
HAUSHALT = {
    "Single": "Single",
    "Single mit Kind(ern)": "Single mit Kind(ern)",
    "Paar ohne Kinder": "Paar",
    "Familie": "Familie",
}

# OFFENE REGEL, bewusst als Festwert gesetzt und nicht aus "hoechste im
# Zieltarif" abgeleitet:
# Die Testbedingungen nennen die hoechste Deckungssumme des Zieltarifs. Der
# Rechner bietet inzwischen auch 100 Mio. an; damit ergaeben sich 82,69 €
# statt der manuell erhobenen 70,79 €. 50 Mio. ist der Wert, der zu GVO
# Premium Plus und Haftpflichtkasse Einfach Besser passt und damit den
# Anbietervergleich ueberhaupt erst vergleichbar macht. Welche Summe gilt,
# entscheidet die Redaktion; die tatsaechlich verfuegbaren Stufen werden
# mitgeschrieben.
DECKUNG_ZIEL = "50 Mio."
ZAHLWEISE = "jährlich"


def sammle(page, profil: Profile, beweise: Beweise, stichtag: date) -> list[Ergebnis]:
    eingaben: list[dict] = []

    def notiere(feld: str, wert: str) -> None:
        eingaben.append({"feld": feld, "wert": wert, "url": page.url})

    # Nicht auf 'networkidle' warten: die Seite haelt durch Zaehlpixel
    # dauerhaft Verbindungen offen und wird nie ruhig.
    page.goto(URL, wait_until="domcontentloaded")
    # Auf die erste Kachel warten, nicht auf <misc-question>: die Anwendung
    # haelt bereits Fragenbloecke spaeterer Schritte ausgeblendet im Dokument.
    page.get_by_text("Single", exact=True).first.wait_for(
        state="visible", timeout=30000)
    page.wait_for_timeout(2500)
    beweise.screenshot(page, "start_mit_banner")

    gewaehlt = banner_wegklicken(page)
    notiere("Cookie-Banner", gewaehlt or "kein Banner gefunden")
    page.wait_for_timeout(1500)

    # Nach dem Schliessen des Banners bleibt der Abschnitt 'Grunddaten'
    # gelegentlich leer: die Anwendung zeichnet sich neu und verliert dabei
    # ihren Inhalt. Ein einmaliges Neuladen stellt ihn wieder her. Das ist
    # ein bekanntes Verhalten dieses Rechners, kein Locator-Fehler.
    grunddaten_sicherstellen(page, beweise, notiere)
    beweise.screenshot(page, "start")

    # -------------------------------------------------- Schritt 1 Grunddaten
    lebenssituation = HAUSHALT.get(profil.haushalt)
    verfuegbar = verfuegbare_lebenssituationen(page)
    if lebenssituation is None or lebenssituation not in verfuegbar:
        raise LookupError(
            f"Haushalt '{profil.haushalt}' bei {ANBIETER} nicht abbildbar. "
            f"Verfuegbar: {verfuegbar}. Zeile wird markiert statt ersetzt."
        )
    page.get_by_text(lebenssituation, exact=True).first.click()
    page.wait_for_timeout(1500)
    notiere("Lebenssituation", lebenssituation)
    notiere("Lebenssituation_verfuegbare_optionen", ", ".join(verfuegbar))

    # Immer 'nein': 'ja' verlangt Vorversicherer und
    # Versicherungsscheinnummer, die in einem Testlauf nicht existieren.
    frage_beantworten(page, "Besteht oder bestand", "nein")
    notiere("Vorversicherung 5 Jahre", "nein (erzwungen, Preisfolge +10 %)")

    # Umkehrung: schadenfrei 'ja' bedeutet, es wurden keine Ansprueche erhoben.
    anspruch = "nein" if profil.schadenfrei_5j.strip().lower() == "ja" else "ja"
    frage_beantworten(page, "erhoben worden", anspruch)
    notiere("Ansprueche 5 Jahre (= Umkehrung schadenfrei)", anspruch)

    beweise.screenshot(page, "schritt1_grunddaten")
    page.get_by_role("button", name="Weiter", exact=True).first.click()

    # ----------------------------------------------- Schritt 2 Produktauswahl
    warte_auf_preise(page)
    beweise.screenshot(page, "schritt2_produktauswahl")

    # Zahlweise zuerst: sie wirkt als Zuschlag auf alle Tarife
    # (halbjaehrlich +3 %, vierteljaehrlich +5 %, monatlich +6 %).
    setze_schaltflaeche(page, ZAHLWEISE)
    notiere("Zahlweise", ZAHLWEISE)

    # Kachelpreise vor der Auswahl festhalten, als Quervergleich.
    kachelpreise = kachelpreise_lesen(page)

    # Exclusiv ist nicht Zieltarif, bekommt aber eine eigene Zeile. Der
    # Kachelpreis allein sagt nicht, zu welcher Deckungssumme er gilt; der
    # Tarif wird deshalb kurz gewaehlt und Preis und Deckung aus der
    # Seitenleiste gelesen. Die vorbelegte Summe wird nicht veraendert:
    # die Deckungswahl ist nur fuer den Zieltarif festgelegt.
    nebentarif = {}
    for tarif in TARIFE:
        if tarif == ZIEL_TARIF:
            continue
        tarif_waehlen(page, tarif)
        nebentarif[tarif] = {
            "preis": seitenleiste_preis(page),
            "deckung": gewaehlte_deckung(page),
            "stufen": verfuegbare_deckungen(page),
        }
        notiere(f"{tarif}: Deckungssumme vorbelegt", nebentarif[tarif]["deckung"])
        notiere(f"{tarif}: verfuegbare Stufen", ", ".join(nebentarif[tarif]["stufen"]))
        beweise.screenshot(page, f"schritt2_{tarif.lower()}")
        lade_dokumente(page, beweise)

    # Zieltarif aktiv waehlen. Ohne Auswahl bleibt die Seitenleiste leer.
    tarif_waehlen(page, ZIEL_TARIF)
    notiere("Tarif", ZIEL_TARIF)

    deckungen = verfuegbare_deckungen(page)
    notiere("Deckungssumme_verfuegbare_stufen", ", ".join(deckungen))
    if DECKUNG_ZIEL not in deckungen:
        raise LookupError(
            f"Deckungssumme '{DECKUNG_ZIEL}' bei {ANBIETER} im Tarif "
            f"'{ZIEL_TARIF}' nicht waehlbar. Verfuegbar: {deckungen}."
        )
    setze_schaltflaeche(page, DECKUNG_ZIEL)
    if gewaehlte_deckung(page) != DECKUNG_ZIEL:
        raise LookupError(
            f"Deckungssumme '{DECKUNG_ZIEL}' bei {ANBIETER} nicht uebernommen "
            f"(gewaehlt: {gewaehlte_deckung(page)!r}).")
    notiere("Deckungssumme", DECKUNG_ZIEL)

    # Der Kachelwert wird nicht uebernommen: Tarif- und Deckungswahl
    # veraendern ihn. Massgeblich ist die Seitenleiste.
    page.wait_for_timeout(2000)
    beweise.screenshot(page, "schritt2_nach_tarifwahl")
    preis_produktauswahl = seitenleiste_preis(page)
    tarif_bestaetigen(page, ZIEL_TARIF)
    lade_dokumente(page, beweise)

    # --------------------------------------------- Schritt 3 Vertragsdaten
    # Letzte Seite vor 'Personendaten'. Es wird nichts eingegeben; der
    # Pflichtfeld Vertragsbeginn bleibt leer, der Preis steht trotzdem in
    # der Seitenleiste und auf dem Weiter-Knopf.
    page.get_by_role("button", name="Weiter für").first.click()
    page.get_by_text("Datum des Vertragsbeginns").first.wait_for(
        state="visible", timeout=20000)
    page.wait_for_timeout(1500)
    beweise.screenshot(page, "schritt3_vertragsdaten_endpreis")
    endpreis = seitenleiste_preis(page)
    tarif_bestaetigen(page, ZIEL_TARIF)

    quell_url = page.url
    beweise.eingabe_protokoll(eingaben)
    beweise.abschliessen()

    # ------------------------------------------------------------ Ergebnisse
    ergebnisse: list[Ergebnis] = []
    for tarif in TARIFE:
        ist_ziel = tarif == ZIEL_TARIF
        hinweise = [
            "Vorversicherung erzwungen 'nein', Preis ist ein Neukundenpreis "
            "(Voruntersuchung: +10 % gegenueber 'ja')."
        ]
        if ist_ziel:
            preis, deckung = endpreis, DECKUNG_ZIEL
            rabatt = preis_vergleich(preis_produktauswahl, endpreis)
            if DECKUNG_ZIEL != deckungen[-1]:
                hinweise.append(
                    f"Deckungssumme {DECKUNG_ZIEL} gewaehlt, hoechste "
                    f"verfuegbare waere {deckungen[-1]}. Offene Regel, siehe "
                    f"Testbedingungen.")
        else:
            info = nebentarif[tarif]
            preis, deckung, rabatt = info["preis"], info["deckung"], ""
            hinweise.append(
                f"Nicht Zieltarif; Preis der Seitenleiste auf Schritt 2 mit der "
                f"vorbelegten Deckungssumme {info['deckung']} (waehlbar: "
                f"{', '.join(info['stufen'])}).")
            kachel = kachelpreise.get(tarif)
            if kachel is not None and preis is not None and abs(kachel - preis) > 0.01:
                hinweise.append(f"Kachelpreis {kachel:.2f} EUR weicht ab.")

        ergebnisse.append(Ergebnis(
            profile_id=profil.profile_id,
            anbieter=ANBIETER,
            tarif=tarif,
            ziel_tarif=ist_ziel,
            preis_brutto_jahr=preis,
            deckungssumme=deckung,
            haushalt_kategorie=lebenssituation,
            # Alter, Geburtsdatum und PLZ fragt der Rechner erst hinter dem
            # Abbruchpunkt. Die Audit-Spur fuehrt nur, was eingegeben wurde.
            geburtsdatum_verwendet="",
            alter_verwendet=None,
            plz_verwendet="",
            schadenfrei_antwort=profil.schadenfrei_5j,
            vorversicherung_antwort="nein",
            zahlweise="jaehrlich",
            quell_url=quell_url,
            screenshots="|".join(beweise.screenshots),
            dokumente="|".join(beweise.dokumente),
            pruef_rabatt=rabatt,
            pruef_hinweis=" ".join(hinweise),
        ))
    return ergebnisse


# --------------------------------------------------------------------------
# Hilfsfunktionen
# --------------------------------------------------------------------------


def grunddaten_sicherstellen(page, beweise: Beweise, notiere) -> None:
    """Sicherstellen, dass die Lebenssituation-Kacheln sichtbar sind."""
    for versuch in range(3):
        try:
            page.get_by_text("Single", exact=True).first.wait_for(
                state="visible", timeout=15000)
            if versuch:
                notiere("Hinweis", f"Grunddaten erst nach {versuch}x Neuladen sichtbar")
            return
        except Exception:
            beweise.screenshot(page, f"grunddaten_leer_{versuch + 1}")
            page.reload(wait_until="domcontentloaded")
            page.wait_for_timeout(4000)
    raise RuntimeError(
        f"{ANBIETER}: Abschnitt 'Grunddaten' bleibt leer, auch nach Neuladen.")


def verfuegbare_lebenssituationen(page) -> list[str]:
    """Kacheln bei jedem Profil neu lesen, statt sie vorauszusetzen."""
    gefunden = []
    for name in HAUSHALT.values():
        loc = page.get_by_text(name, exact=True)
        if loc.count() > 0 and loc.first.is_visible():
            gefunden.append(name)
    return gefunden


def frage_beantworten(page, fragetext: str, antwort: str) -> None:
    """Ja/Nein einer bestimmten Frage anklicken.

    Anker ist der Fragenblock <misc-question>, nicht die Reihenfolge der
    Schaltflaechen: auf der Seite stehen mehrere gleich beschriftete
    Ja/Nein-Paare, und ihre Reihenfolge ist kein verlaessliches Merkmal.
    """
    blok = page.locator("misc-question").filter(has_text=fragetext)
    if blok.count() == 0:
        raise LookupError(f"Frage '{fragetext}' bei {ANBIETER} nicht gefunden.")
    blok.first.get_by_role("button", name=antwort, exact=True).click()
    page.wait_for_timeout(1200)


def warte_auf_preise(page, sekunden: int = 40) -> None:
    """Warten, bis die Tarifkacheln einen Preis zeigen.

    Meldet der Preisdienst einen Fehler, erscheint statt der Preise ein
    allgemeiner Hinweis. Der wird hier ausdruecklich abgefangen, damit im
    Register nicht 'kein Preis' steht, wo in Wahrheit der Dienst nicht
    geantwortet hat.
    """
    for _ in range(sekunden):
        page.wait_for_timeout(1000)
        if page.get_by_text("nicht korrekt verarbeitet").count() > 0:
            raise RuntimeError(
                f"{ANBIETER}: Preisdienst meldet einen Fehler "
                "('Ihr Anfrage konnte leider nicht korrekt verarbeitet "
                "werden'). Kein Preis erhoben.")
        text = page.evaluate("() => document.body.innerText")
        if "€" in text and any(t in text for t in TARIFE):
            return
    raise RuntimeError(f"{ANBIETER}: Produktauswahl zeigt keine Preise.")


def setze_schaltflaeche(page, beschriftung: str) -> None:
    """Auswahlschaltflaeche anklicken (Zahlweise, Deckungssumme).

    Die Beschriftung wird als Anfang verglichen, weil der Rechner Zusaetze
    anhaengt, etwa 'EMPFEHLUNG 100 Mio.' oder 'halbjährlich +3%'.
    """
    knopf = page.get_by_role("button", name=beschriftung)
    if knopf.count() == 0:
        raise LookupError(
            f"Schaltflaeche '{beschriftung}' bei {ANBIETER} nicht gefunden.")
    knopf.first.click()
    page.wait_for_timeout(3000)          # der Rechner holt den Preis neu


def _deckungsknoepfe(page) -> list[dict]:
    """Deckungssummen-Knoepfe mit Zustand.

    Nicht waehlbare Stufen bleiben sichtbar, sind aber verwischt (Klasse
    'blur', keine Klicks). Eine reine Sichtbarkeitspruefung zaehlte sie
    deshalb faelschlich mit: bis 23.09.2026 stand bei Excellent '30 Mio.'
    in der Liste, obwohl die Stufe dort nicht waehlbar ist.
    """
    return page.evaluate(
        """() => [...document.querySelectorAll('button.av-deckungssumme-btn')]
             .filter(b => b.getClientRects().length > 0)
             .map(b => ({
               stufe: (b.innerText.match(/\\d+ Mio\\./) || [''])[0],
               waehlbar: !b.classList.contains('blur'),
               gewaehlt: b.classList.contains('clicked')}))""")


def verfuegbare_deckungen(page) -> list[str]:
    """Waehlbare Deckungssummen im aktuell gewaehlten Tarif.

    Je Tarif unterscheiden sich die Stufen, deshalb wird erst nach der
    Tarifwahl gelesen.
    """
    return [k["stufe"] for k in _deckungsknoepfe(page) if k["waehlbar"]]


def gewaehlte_deckung(page) -> str:
    gewaehlt = [k["stufe"] for k in _deckungsknoepfe(page) if k["gewaehlt"]]
    return gewaehlt[0] if gewaehlt else ""


def tarif_waehlen(page, tarif: str) -> None:
    page.get_by_text(tarif, exact=True).first.click()
    page.wait_for_timeout(3500)
    tarif_bestaetigen(page, tarif)


def tarif_bestaetigen(page, tarif: str) -> None:
    bestaetigt = seitenleiste_tarif(page)
    if bestaetigt != tarif:
        raise LookupError(
            f"Seitenleiste zeigt '{bestaetigt}', erwartet war '{tarif}'.")


def preis_vergleich(produktauswahl: float | None, endpreis: float | None) -> str:
    """Preis auf Schritt 2 und auf der Abbruchseite gegenueberstellen."""
    if produktauswahl is None or not endpreis:
        return ""
    delta = (endpreis - produktauswahl) / produktauswahl
    return (f"Produktauswahl {produktauswahl:.2f} EUR, "
            f"Vertragsdaten {endpreis:.2f} EUR ({delta:+.1%})")


def _seitenleiste(page):
    """Die sichtbare Seitenleiste 'Ihr gewaehlter Schutz'.

    Es gibt zwei produkt-cart-Elemente; eines ist die ausgeblendete
    Fassung fuer schmale Fenster.
    """
    karten = page.locator("produkt-cart")
    for i in range(karten.count()):
        if karten.nth(i).is_visible():
            return karten.nth(i)
    return karten.last


def seitenleiste_preis(page) -> float | None:
    text = _seitenleiste(page).inner_text()
    teil = text.split("Gesamtbeitrag", 1)[-1]
    return preis_aus_text(teil)


def seitenleiste_tarif(page) -> str:
    text = " ".join(_seitenleiste(page).inner_text().split())
    for tarif in TARIFE:
        if tarif in text:
            return tarif
    return ""


def kachelpreise_lesen(page) -> dict[str, float | None]:
    """Preise der Tarifkacheln vor der Auswahl.

    Nur als Quervergleich. Der Endpreis des Zieltarifs kommt aus der
    Seitenleiste, weil die Kachel die Deckungssummenwahl nicht abbildet.
    """
    preise: dict[str, float | None] = {}
    for tarif in TARIFE:
        ueberschrift = page.get_by_text(tarif, exact=True)
        if ueberschrift.count() == 0:
            preise[tarif] = None
            continue
        # Von der Ueberschrift aufwaerts, bis ein Element den Preis enthaelt.
        # Eine feste Ebene reicht nicht: die Ueberschrift steht in
        # av-card-text, der Preis erst weiter oben in der Kachel.
        text = ueberschrift.first.evaluate(
            """e => {
                 let n = e;
                 for (let i = 0; i < 6 && n; i++) {
                   if ((n.innerText || '').includes('\u20ac')) return n.innerText;
                   n = n.parentElement;
                 }
                 return '';
               }"""
        )
        preise[tarif] = preis_aus_text(text)
    return preise


def lade_dokumente(page, beweise: Beweise) -> None:
    """Produktunterlagen aus der Seitenleiste sichern."""
    links = page.evaluate(
        """() => [...document.querySelectorAll('a[href]')]
             .map(a => ({txt: (a.innerText || '').replace(/\\s+/g, ' ').trim(),
                         href: a.href}))
             .filter(l => /\\.pdf/i.test(l.href))"""
    )
    gesehen: set[str] = set()
    for link in links:
        if link["href"] in gesehen:
            continue
        gesehen.add(link["href"])
        try:
            antwort = page.context.request.get(link["href"], timeout=20000)
            if not antwort.ok:
                continue
            name = (link["txt"] or link["href"].rsplit("/", 1)[-1])
            name = name.split("(")[0].strip().replace(" ", "_")
            if not name.lower().endswith(".pdf"):
                name += ".pdf"
            beweise.datei(name, antwort.body())
        except Exception:
            continue     # Dokument fehlt -> Vollstaendigkeitspruefung markiert
