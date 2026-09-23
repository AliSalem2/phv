"""
Anbieter-Adapter: Die Haftpflichtkasse VVaG, Privathaftpflicht.

Aufbau des Rechners (Stand der Erhebung):
  1. Eine einzige Eingabeseite (execution=e1s1)
  2. Ergebnismatrix mit allen drei Tarifen nebeneinander (execution=e1s2)
     <- hier wird abgebrochen, danach kaemen 'Antrag stellen' / 'Angebot'

Wichtig:
  - Die Seite laeuft in einem eingebetteten Rahmen und fuehrt eine Sitzung
    ueber Tokens in der URL. Nach jeder Auswahl wird der Rahmen neu geladen,
    deshalb wird er vor jedem Zugriff neu gesucht.
  - 'Vorschaeden' ist die Umkehrung von 'schadenfrei' im Profilkatalog.
    Wer schadenfrei war, hatte keine Vorschaeden. Eine Zuordnung nach
    Feldbezeichnung waere hier genau falsch herum.
  - Der Papierlos-Nachlass ist 10 % wert und im Rechner vorausgewaehlt.
    Ob er in den Testpreis gehoert, ist eine Redaktionsentscheidung
    (offene Regel). Der Agent entscheidet das nicht, sondern erfasst beide
    Werte als je eigene Zeile.
  - Ab einem bestimmten Alter verschwinden Haushaltsvarianten. Die Optionen
    werden deshalb bei jedem Profil neu gelesen.
"""
from __future__ import annotations

from datetime import date

from core import Beweise, Ergebnis, Profile, banner_wegklicken, preis_aus_text

URL = ("https://www.haftpflichtkasse.de/service-kontakt/service/"
       "beitrag-berechnen/tarifrechner/PHV/")
ANBIETER = "Haftpflichtkasse"
ZIEL_TARIF = "Einfach Besser"
STOPP = "Ergebnismatrix, vor 'Antrag stellen' / 'Angebot'"

# Zuordnung Profil-Haushalt -> Beschriftung im Rechner. Die Haftpflichtkasse
# kennt keine eigene Kategorie fuer Alleinerziehende; sie fallen unter
# 'Familie'. Das ist eine Zuordnung, keine Ersetzung, und wird in der Zeile
# vermerkt.
FAMILIE = "Familie (auch Single mit Kindern)"
HAUSHALT = {
    "Single": ["Single ohne Kinder"],
    "Paar ohne Kinder": ["Paar ohne Kinder"],
    "Familie": [FAMILIE],
    "Single mit Kind(ern)": [FAMILIE],
}

# Die Ergebnismatrix ist keine <table>, sondern ein Raster aus <div>.
# Jede Tarifspalte hat eine eigene Klasse, die Beschriftung steht rechts in
# der Spalte hkd-col-d.
TARIF_SPALTEN = ["hkd-col-b1", "hkd-col-b2", "hkd-col-b3"]

# Festwerte aus dem Blatt 'Testbedingungen'.
BERATUNG = "Preis/Leistung"      # Pflichtfeld, steuert nur das Empfehlungsetikett
SELBSTBETEILIGUNG = "keine"
ZAHLUNGSWEISE = "jährlich"


def sammle(page, profil: Profile, beweise: Beweise, stichtag: date) -> list[Ergebnis]:
    eingaben: list[dict] = []

    def notiere(feld: str, wert: str) -> None:
        eingaben.append({"feld": feld, "wert": wert, "url": page.url})

    page.goto(URL, wait_until="domcontentloaded")
    page.wait_for_timeout(2500)
    beweise.screenshot(page, "start_mit_banner")

    # Das Einwilligungsbanner liegt hier im Shadow DOM (Usercentrics) und
    # ueberdeckt die Absendeschaltflaeche vollstaendig.
    gewaehlt = banner_wegklicken(page)
    notiere("Cookie-Banner", gewaehlt or "kein Banner gefunden")
    page.wait_for_timeout(1000)
    beweise.screenshot(page, "start")

    # ------------------------------------------------------- Eingabeseite
    f = rahmen_mit(page, 'input[name="phvAngebot.alter"]')

    # Pflichtfeld. Ohne Antwort wird das Formular kommentarlos nicht
    # abgeschickt, die Seite bleibt einfach stehen.
    waehle(f, "angebot.beratungAuswahl", BERATUNG)
    notiere("Was ist mir wichtig", BERATUNG)

    alter = profil.alter_am(stichtag)
    f.fill('input[name="phvAngebot.alter"]', str(alter))
    notiere("Alter bei Vertragsbeginn", str(alter))

    # Optionen je Profil neu lesen: ab einem bestimmten Alter bleibt nur noch
    # 'Familie' uebrig.
    verfuegbar = verfuegbare_haushalte(f)
    kategorie, ersatz = waehle_haushalt(f, profil, verfuegbar)
    notiere("Haushalt", kategorie + (" (ersatzweise)" if ersatz else ""))
    notiere("Haushalt_verfuegbare_optionen", ", ".join(verfuegbar))

    # Bei der Familienvariante ab 67 fragt der Rechner keine Selbstbeteiligung
    # ab. Im Dokument steht trotzdem ein ausgeblendeter SB-Block (sbLehrer-*),
    # auf den ein ungeprueftes Klicken 30 s wartet und dann abbricht.
    if sichtbare_optionen(f, "phvAngebot.sb"):
        waehle(f, "phvAngebot.sb", SELBSTBETEILIGUNG)
        sb = SELBSTBETEILIGUNG
    else:
        sb = "nicht gefragt"
    notiere("Selbstbeteiligung", sb)

    # Umkehrung: schadenfrei 'ja' bedeutet Vorschaeden 'nein'.
    vorschaeden = "nein" if profil.schadenfrei_3j.strip().lower() == "ja" else "ja"
    waehle(f, "phvAngebot.vorschaeden", vorschaeden)
    notiere("Vorschaeden 3 Jahre (= Umkehrung schadenfrei)", vorschaeden)

    # SEPA laut Testbedingungen 'nein'; geprueft ohne Preiswirkung.
    # Im Rechner ist 'ja' vorausgewaehlt, wird also aktiv geaendert.
    waehle(f, "phvAngebot.jaehrlichUndSepa", "nein")
    notiere("Zahlungsart SEPA", "nein")

    waehle(f, "phvAngebot.oeffentlicherDienst", profil.oeffentlicher_dienst)
    notiere("Oeffentlicher Dienst", profil.oeffentlicher_dienst)

    waehle(f, "angebot.kombinationsNachlass", "nein")
    notiere("Kombinationsnachlass", "nein")

    beweise.screenshot(page, "eingabeseite")

    f.locator("#_eventId_send").click()
    f = warte_auf_ergebnis(page)

    # ------------------------------------------------------ Ergebnismatrix
    # Zusatzbausteine sind nicht Teil der PHV und werden aktiv abgewaehlt,
    # auch wenn 'nein' bereits voreingestellt ist.
    f = setze_auswahl(page, f, "phvAngebot.rechtsschutz", "nein")
    notiere("Baustein StrafrechtPlus", "nein")
    f = setze_auswahl(page, f, "phvAngebot.cyber", "nein")
    notiere("Baustein JurCyber", "nein")
    f = setze_auswahl(page, f, "angebot.zahlungsweise", ZAHLUNGSWEISE)
    notiere("Zahlweise", ZAHLUNGSWEISE)

    tarife = tarifnamen(f)
    deckungen = zeile_lesen(f, "Versicherungssumme")

    # Beide Papierlos-Varianten erfassen. Welche in den Testpreis eingeht,
    # entscheidet die Redaktion, nicht dieser Lauf.
    messungen: dict[str, dict[str, tuple[float | None, float | None]]] = {}
    for papierlos in ("ja", "nein"):
        f = setze_auswahl(page, f, "angebot.papierlos", papierlos)
        notiere("Papierlos-Nachlass", papierlos)
        beweise.screenshot(page, f"ergebnis_papierlos_{papierlos}")

        netto = zeile_lesen(f, "Jahresbeitrag netto")
        brutto = zeile_lesen(f, "Bruttobeitrag")
        messungen[papierlos] = {
            tarif: (preis_aus_text(netto[i]), preis_aus_text(brutto[i]))
            for i, tarif in enumerate(tarife)
        }

    quell_url = page.url
    lade_dokumente(page, f, beweise)
    beweise.eingabe_protokoll(eingaben)
    beweise.abschliessen()

    # ----------------------------------------------------------- Ergebnisse
    ergebnisse: list[Ergebnis] = []
    for papierlos, werte in messungen.items():
        for i, tarif in enumerate(tarife):
            netto_wert, brutto_wert = werte[tarif]
            hinweise = []
            if profil.haushalt == "Single mit Kind(ern)":
                hinweise.append(
                    "Alleinerziehende haben bei diesem Anbieter keine eigene "
                    "Kategorie; erfasst unter 'Familie'.")
            if ersatz:
                hinweise.append(
                    f"Kategorie '{profil.haushalt}' wird fuer Alter {alter} nicht "
                    f"angeboten (sichtbar nur: {', '.join(verfuegbar)}). Gemessen "
                    f"wurde ersatzweise '{kategorie}'. Kein Preis fuer "
                    f"'{profil.haushalt}', nicht in die Rangfolge.")
            if papierlos == "ja":
                hinweise.append(
                    "Preis enthaelt den Papierlos-Nachlass (10 %). "
                    "Offene Regel, siehe Testbedingungen.")

            ergebnisse.append(Ergebnis(
                profile_id=profil.profile_id,
                anbieter=ANBIETER,
                tarif=tarif,
                # Zieltarif ist nur eine Variante; sonst entstuenden zwei
                # konkurrierende Zieltarifzeilen je Lauf.
                # Ein Ersatzmass ist nie der Zieltarif des Profils.
                ziel_tarif=(tarif == ZIEL_TARIF and papierlos == "nein"
                            and not ersatz),
                preis_netto_jahr=netto_wert,
                preis_brutto_jahr=brutto_wert,
                deckungssumme=deckungen[i] if i < len(deckungen) else "",
                haushalt_kategorie=kategorie,
                geburtsdatum_verwendet=profil.geburtsdatum,
                alter_verwendet=alter,
                plz_verwendet="",          # PLZ wird hier nicht abgefragt
                schadenfrei_antwort=profil.schadenfrei_3j,
                vorversicherung_antwort="nicht gefragt",
                papierlos=papierlos,
                selbstbeteiligung=sb,
                seniorentarif_erkannt="zu pruefen" if alter >= 60 else "nein",
                quell_url=quell_url,
                screenshots="|".join(beweise.screenshots),
                dokumente="|".join(beweise.dokumente),
                pruef_status="markiert" if ersatz else "offen",
                pruef_hinweis=" ".join(hinweise),
            ))
    return ergebnisse


# --------------------------------------------------------------------------
# Hilfsfunktionen
# --------------------------------------------------------------------------


def rahmen_mit(page, selektor: str, versuche: int = 15):
    """Den Rahmen suchen, in dem ein Feld tatsaechlich steht.

    Der Rechner laedt sich nach jeder Auswahl neu. Ein einmal gemerkter
    Rahmen ist danach veraltet, deshalb wird er jedes Mal neu bestimmt.
    """
    for _ in range(versuche):
        for rahmen in page.frames:
            try:
                if rahmen.locator(selektor).count() > 0:
                    return rahmen
            except Exception:
                continue
        page.wait_for_timeout(1000)
    raise LookupError(f"Kein Rahmen mit {selektor} bei {ANBIETER} gefunden.")


def warte_auf_ergebnis(page):
    """Auf die Ergebnismatrix warten.

    Kein Warten auf eine Navigation des aeusseren Fensters: der Rechner
    laeuft im eingebetteten Rahmen, und ein Neuladen der aeusseren Seite
    setzt die Sitzung auf ein leeres Formular zurueck.
    """
    return rahmen_mit(page, 'select[name="angebot.papierlos"]')


def waehle(f, name: str, beschriftung: str) -> None:
    """Auswahlschaltflaeche ueber ihr <label> anklicken.

    Die Eingabefelder selbst sind gestaltet und liegen unter dem Label. Ein
    per JavaScript ausgeloester Klick wird vom Rechner nicht zuverlaessig
    verarbeitet, deshalb ein echter Klick auf das Label.
    """
    # Nur sichtbare Labels: der Rechner blendet ganze Fragebloecke je nach
    # Alter und Haushalt aus, laesst sie aber im Dokument stehen. Dieselbe
    # Beschriftung ('keine', 'nein') kommt dann mehrfach vor.
    feld_id = f.evaluate(
        """([n, lab]) => {
             for (const e of document.querySelectorAll('input[name="' + n + '"]')) {
               const l = e.id ? document.querySelector('label[for="' + e.id + '"]') : null;
               if (l && l.getClientRects().length > 0
                     && l.innerText.trim().startsWith(lab)) return e.id;
             }
             return null;
           }""",
        [name, beschriftung],
    )
    if not feld_id:
        raise LookupError(
            f"Option '{beschriftung}' zu '{name}' bei {ANBIETER} nicht gefunden.")
    f.locator(f'label[for="{feld_id}"]').click()
    f.page.wait_for_timeout(400)


def sichtbare_optionen(f, name: str) -> list[str]:
    """Beschriftungen der sichtbaren Auswahlmoeglichkeiten einer Frage."""
    return f.evaluate(
        """(n) => [...document.querySelectorAll('input[name="' + n + '"]')]
             .map(e => e.id ? document.querySelector('label[for="' + e.id + '"]') : null)
             .filter(l => l && l.getClientRects().length > 0)
             .map(l => l.innerText.trim())""",
        name,
    )


def setze_auswahl(page, f, name: str, wert: str):
    """Auswahlliste setzen und den danach neu geladenen Rahmen zurueckgeben."""
    f.select_option(f'select[name="{name}"]', label=wert)
    page.wait_for_timeout(3000)          # der Rechner rechnet neu
    return rahmen_mit(page, f'select[name="{name}"]')


def verfuegbare_haushalte(f) -> list[str]:
    """Nur die tatsaechlich waehlbaren Haushaltsvarianten.

    Ab einem bestimmten Alter blendet der Rechner Varianten aus, entfernt sie
    aber nicht aus dem Dokument. Wer nur die Beschriftungen einsammelt, haelt
    eine ausgeblendete Variante faelschlich fuer waehlbar und klickt ins Leere.
    """
    return f.evaluate(
        """() => [...document.querySelectorAll('input[name="phvAngebot.tarifVariante"]')]
             .map(e => e.id ? document.querySelector('label[for="' + e.id + '"]') : null)
             .filter(l => l && l.getClientRects().length > 0)
             .map(l => l.innerText.trim())
             .filter(Boolean)"""
    )


def waehle_haushalt(f, profil: Profile, verfuegbar: list[str]) -> tuple[str, bool]:
    """Haushalt waehlen. Zweiter Wert: True, wenn ersatzweise gemessen wurde."""
    for kandidat in HAUSHALT.get(profil.haushalt, []):
        for vorhanden in verfuegbar:
            if vorhanden.startswith(kandidat):
                waehle(f, "phvAngebot.tarifVariante", kandidat)
                return vorhanden, False
    # Ab 67 blendet der Rechner alles ausser 'Familie' aus. Familie deckt ein
    # Paar mit ab, ist aber nicht dieselbe Kategorie. Gemessen wird sie
    # trotzdem, weil sonst der Seniorentarif ab 60 fuer das Profil gar nicht
    # belegt waere; die Zeilen werden markiert und nie als Zieltarif gefuehrt
    # (Regel 4: markieren, nicht stillschweigend ersetzen). Entschieden am
    # 23.09.2026.
    for vorhanden in verfuegbar:
        if vorhanden.startswith(FAMILIE):
            waehle(f, "phvAngebot.tarifVariante", FAMILIE)
            return vorhanden, True
    raise LookupError(
        f"Haushalt '{profil.haushalt}' bei {ANBIETER} nicht abbildbar. "
        f"Verfuegbar: {verfuegbar}. Zeile wird markiert statt ersetzt."
    )


def tarifnamen(f) -> list[str]:
    """Tarifnamen aus der Kopfzeile, in Spaltenreihenfolge.

    'Empfehlung' ist ein Etikett des Anbieters und gehoert nicht zum
    Tarifnamen; das Praefix 'PHV ' wird entfernt, damit der Name zum
    Zieltarif aus dem Katalog passt.
    """
    namen = f.evaluate(
        """(spalten) => {
             const kopf = document.querySelector('.hkd-tarif-tarif');
             if (!kopf) return [];
             return spalten.map(s => {
               const z = kopf.querySelector('.' + s);
               return z ? z.innerText.replace(/\\s+/g, ' ').trim() : '';
             });
           }""",
        TARIF_SPALTEN,
    )
    sauber = []
    for name in namen:
        name = name.replace("Empfehlung", "").strip()
        sauber.append(name[4:].strip() if name.startswith("PHV ") else name)
    return [n for n in sauber if n]


def zeile_lesen(f, beschriftung: str) -> list[str]:
    """Die drei Spaltenwerte der Zeile mit dieser Beschriftung.

    Die Beschriftung steht rechts in hkd-col-d, die Werte links in
    hkd-col-b1..b3.
    """
    return f.evaluate(
        """([lab, spalten]) => {
             for (const r of document.querySelectorAll('.hkd-form-row')) {
               const d = r.querySelector('.hkd-col-d');
               if (!d) continue;
               const txt = (d.innerText || '').replace(/\\s+/g, ' ').trim();
               if (!txt.startsWith(lab)) continue;
               return spalten.map(s => {
                 const z = r.querySelector('.' + s);
                 return z ? (z.innerText || '').replace(/\\s+/g, ' ').trim() : '';
               });
             }
             return [];
           }""",
        [beschriftung, TARIF_SPALTEN],
    )


def lade_dokumente(page, f, beweise: Beweise) -> None:
    """Produktunterlagen von der Ergebnisseite sichern.

    Die Links tragen Sitzungstoken und oeffnen einen neuen Tab. Sie werden
    deshalb ueber den Anfragekontext des Browsers geholt, der dieselben
    Cookies mitschickt, statt sie anzuklicken.
    """
    gesucht = ["Verbraucherinformation", "Leistungsübersicht",
               "Alle Dokumente", "Kurzübersicht"]

    links = f.evaluate(
        """(gesucht) => [...document.querySelectorAll('a[href]')]
             .map(a => ({txt: (a.innerText || '').replace(/\\s+/g, ' ').trim(),
                         href: a.href}))
             .filter(l => gesucht.some(g => l.txt.startsWith(g)))""",
        gesucht,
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
            endung = ".zip" if "downloadZip" in link["href"] else ".pdf"
            name = link["txt"].split("(")[0].strip().replace(" ", "_") + endung
            beweise.datei(name, antwort.body())
        except Exception:
            continue     # Dokument fehlt -> Vollstaendigkeitspruefung markiert die Zeile
