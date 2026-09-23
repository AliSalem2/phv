"""
Anbieter-Adapter: GVO Versicherung, Privathaftpflicht.

Aufbau des Rechners (Stand der Erhebung):
  1. Umfang            Geburtsdatum, Haushalt, PLZ, oeffentlicher Dienst, Schadenfreiheit
  2. Angebot           Reiter: Produktvergleich | Risikoinformationen | Antragsdetails
  3. Ihre Daten        <- hier wird abgebrochen, ab hier persoenliche Daten
  4. Absenden

Wichtig:
  - Der Produktvergleich zeigt den Stand der bis dahin gegebenen Antworten,
    inklusive Schadenfreiheit aus Schritt 1 (-10 %). Erfasst wird trotzdem
    auf dem Reiter Antragsdetails, der letzten Seite vor 'Ihre Daten'; nur
    dort ist sicher, dass alle Antworten eingerechnet sind.
  - 'Premium' ist vorausgewaehlt ("Unsere Empfehlung"). Der Zieltarif muss
    aktiv gewaehlt werden.
  - Bei alten Geburtsdaten erscheint eine vierte Haushaltskategorie 'Aktiv 55+'.
    Die Optionen werden deshalb bei jedem Profil neu gelesen.
"""
from __future__ import annotations

from datetime import date

from core import Beweise, Ergebnis, Profile, banner_wegklicken, preis_aus_text

URL = "https://www.g-v-o.de/beitragsrechner/kundenrechner/tarifrechner-haftpflicht/"
ANBIETER = "GVO"
ZIEL_TARIF = "Premium Plus"
STOPP = "Reiter Antragsdetails, vor Schritt 3 'Ihre Daten'"

# Zuordnung Profil-Haushalt -> Beschriftung im Rechner.
# Mehrere Kandidaten, weil die Beschriftung sich je nach Profil aendert.
HAUSHALT = {
    "Single": ["Single"],
    "Paar ohne Kinder": ["Paare", "Paar"],
    "Familie": ["Familie"],
    "Single mit Kind(ern)": ["Familie"],          # GVO fasst Alleinerziehende unter Familie
}


def sammle(page, profil: Profile, beweise: Beweise, stichtag: date) -> list[Ergebnis]:
    eingaben: list[dict] = []

    def notiere(feld: str, wert: str) -> None:
        eingaben.append({"feld": feld, "wert": wert, "url": page.url})

    page.goto(URL, wait_until="domcontentloaded")
    beweise.screenshot(page, "start_mit_banner")

    gewaehlt = banner_wegklicken(page)
    notiere("Cookie-Banner", gewaehlt or "kein Banner gefunden")
    beweise.screenshot(page, "start")

    # ---------------------------------------------------------- Schritt 1
    # Echte Feld-IDs des Rechners: #geb (Geburtsdatum), #plz (Postleitzahl).
    # Der Text "Geburtsdatum" steht zweimal auf der Seite, deshalb keine
    # Textsuche, sondern die ID.
    page.fill("#geb", profil.geburtsdatum)
    notiere("Geburtsdatum", profil.geburtsdatum)

    # Der Kalender bleibt nach dem Befuellen offen und legt sich als Overlay
    # ueber die Folgefelder. Er schluckt jeden Klick auf 'weiter', deshalb muss
    # er zuerst geschlossen werden.
    kalender_schliessen(page)

    # Schritt 1 hat nur einen einzigen 'weiter'-Knopf, und der schickt das
    # ganze Formular ab. Ein Klick direkt nach dem Geburtsdatum loest daher nur
    # die Pflichtfeldpruefung der PLZ aus. Die Haushaltskategorien stehen
    # ohnehin schon auf derselben Seite; sie haengen am Geburtsdatum und werden
    # unten bei jedem Profil neu gelesen.
    page.wait_for_selector(
        "xpath=//*[contains(text(),'Wen möchten Sie versichern')]", timeout=10000)
    page.wait_for_timeout(600)
    beweise.screenshot(page, "schritt1_geburtsdatum")

    verfuegbar = verfuegbare_haushalte(page)
    kategorie = waehle_haushalt(page, profil, verfuegbar)
    notiere("Haushalt", kategorie)
    notiere("Haushalt_verfuegbare_optionen", ", ".join(verfuegbar))

    # Die Haushaltsauswahl rendert den Block neu und leert dabei die PLZ, wenn
    # zu frueh getippt wird. Der Wert wird deshalb zurueckgelesen.
    setze_plz(page, profil.plz)
    notiere("PLZ", profil.plz)

    klicke_ja_nein(page, "öffentlichen Dienst", profil.oeffentlicher_dienst)
    notiere("Oeffentlicher Dienst", profil.oeffentlicher_dienst)

    klicke_ja_nein(page, "schadenfrei", profil.schadenfrei_3j)
    notiere("Schadenfrei 3 Jahre (Schritt 1)", profil.schadenfrei_3j)

    beweise.screenshot(page, "schritt1_umfang")
    # Eindeutiger Locator statt Textsuche: 'weiter' steht auch im
    # Cookie-Hinweis und in Infotexten.
    page.locator("button.btn-next:visible").first.click()
    page.wait_for_load_state("networkidle")

    # ---------------------------------------------------------- Schritt 2a
    page.wait_for_timeout(1200)
    setze_dropdown(page, "Selbstbeteiligung", "Keine Selbstbeteiligung")
    setze_dropdown(page, "Zahlweise", "Jährlich")
    notiere("Selbstbeteiligung", "keine")
    notiere("Zahlweise", "jaehrlich")

    # Die Dropdowns rechnen die Tabelle serverseitig neu. Wird direkt danach
    # ein Tarif geklickt, ueberschreibt die nachlaufende Antwort die Auswahl
    # wieder mit der Empfehlung 'Premium'. Aus demselben Grund kann eine
    # spaete Antwort die Versicherungssumme auf 20 Mio. zuruecksetzen; sie
    # wird deshalb nach dem Rendern geprueft und notfalls erneut gesetzt.
    setze_deckungssumme(page, DECKUNG_ZIEL)
    notiere("Versicherungssumme (Dropdown)", DECKUNG_ZIEL)

    beweise.screenshot(page, "schritt2_produktvergleich")
    vergleichspreise = lies_vergleichstabelle(page)
    # Je Spalte gelesen statt fest hinterlegt: der Dropdown aendert nur eine
    # Spalte, und eine feste Zuordnung wuerde das nicht bemerken.
    deckungen = lies_deckungssummen(page)

    waehle_tarif(page, ZIEL_TARIF)
    notiere("Tarif", ZIEL_TARIF)
    # Der Screenshot des Produktvergleichs entsteht vor der Tarifwahl und zeigt
    # deshalb noch die Empfehlung 'Premium' als gewaehlt. Ohne diesen zweiten
    # Screenshot sieht die Beweiskette so aus, als waere der falsche Tarif
    # erhoben worden.
    beweise.screenshot(page, "schritt2_tarif_gewaehlt")

    # ---------------------------------------------------------- Schritt 2b
    page.click("text=Risikoinformationen")
    page.wait_for_load_state("networkidle")

    # Die Schadenfreiheit wird hier ein zweites Mal abgefragt und traegt den
    # Rabatt. Sie wird deshalb explizit erneut gesetzt und nicht als
    # uebernommen angenommen.
    klicke_ja_nein(page, "schadenfrei", profil.schadenfrei_3j)
    notiere("Schadenfrei 3 Jahre (Risikoinformationen)", profil.schadenfrei_3j)

    # Vorversicherung immer 'nein': 'ja' verlangt eine echte
    # Versicherungsscheinnummer, die in einem Testlauf nicht existiert.
    klicke_ja_nein(page, "letzten 5 Jahren", "nein")
    notiere("Vorversicherung 5 Jahre", "nein")

    beweise.screenshot(page, "schritt2_risikoinformationen")

    # 'schadenfrei: nein' oeffnet zwei Pflichtfelder, Anzahl und Schadenhoehe
    # der Vorschaeden. Der Katalog fuehrt dafuer keine Werte, und erfundene
    # Schadendaten wuerden den Preis womoeglich weiter veraendern. Der Lauf
    # endet deshalb hier; erfasst wird der Stand der Seitenleiste auf diesem
    # Reiter, und die Zeile wird als 'kein Endpreis' markiert.
    # Entschieden am 23.09.2026 (Kontrollprofil P6).
    vor_schadenfragen = profil.schadenfrei_3j == "nein"
    if vor_schadenfragen:
        endpreis = lies_seitenleiste(page)
    else:
        # Nicht 'text=weiter': der ausgeblendete Reiter Produktvergleich bleibt
        # im DOM und enthaelt 'weitere Leistungen vergleichen'.
        page.locator("button.btn-next:visible").first.click()
        # Nicht 'networkidle': 'weiter' wechselt den Reiter per Ajax, ohne die
        # Seite zu wechseln. networkidle war zu diesem Zeitpunkt laengst
        # erreicht und kehrt sofort zurueck, waehrend der Knopf noch 'lade...'
        # anzeigt. Der Screenshot zeigte dann den vorigen Reiter unter dem
        # Dateinamen des naechsten.
        # Der Reiter heisst "Antragsdetails", seine Ueberschrift aber
        # "Vertragsdaten". Gewartet wird auf die Ueberschrift, weil nur sie
        # belegt, dass der Inhalt wirklich ausgetauscht wurde.
        warte_auf_reiter(page, "Vertragsdaten")

        # ------------------------------------------------------ Schritt 2c
        beweise.screenshot(page, "schritt2_antragsdetails_endpreis")
        endpreis = lies_seitenleiste(page)

    lade_dokumente(page, beweise)
    beweise.eingabe_protokoll(eingaben)
    beweise.abschliessen()

    # ---------------------------------------------------------- Ergebnisse
    # Ob GVO ueberhaupt eine Seniorenkategorie angeboten hat, ist eine andere
    # Frage als die, ob sie gewaehlt wurde. Wird nur das Gewaehlte vermerkt,
    # sieht eine Zeile mit 'nein' so aus, als habe es die Kategorie nicht
    # gegeben - und die offene Methodikfrage waere aus den Daten nicht mehr
    # erkennbar. Die Wahl selbst trifft der Katalog, nicht dieses Modul.
    senior_angeboten = [x for x in verfuegbar if "Aktiv" in x]
    senior_gewaehlt = "Aktiv" in kategorie
    if senior_gewaehlt:
        senior = "ja"
    elif senior_angeboten:
        senior = f"angeboten, nicht gewaehlt ({', '.join(senior_angeboten)})"
    else:
        senior = "nein"

    ergebnisse: list[Ergebnis] = []
    for tarif, vergleichspreis in vergleichspreise.items():
        ist_ziel = tarif == ZIEL_TARIF
        # Beim Zieltarif beide Preise gegenueberstellen: der Tabellenpreis ist
        # je nach Weg durch das Formular schon rabattiert oder noch nicht.
        # Die Spanne gehoert in die Zeile, nicht in eine Fussnote.
        bezeichnung = ("Seitenleiste Risikoinformationen" if vor_schadenfragen
                       else "Endpreis")
        rabatt = (rabatt_nachweis(vergleichspreis, endpreis, bezeichnung)
                  if ist_ziel else "")

        hinweise: list[str] = []
        if not ist_ziel:
            # Die Tabelle rechnet die Antworten aus Schritt 1 schon ein,
            # einschliesslich Schadenfreiheit (Lauf 20260923_0217). Der fruehere
            # Satz 'ohne Schadenfreiheitsrabatt' war deshalb falsch.
            hinweise.append("Vergleichstabellenpreis, nicht Zieltarif; enthaelt "
                            "die Antworten aus Schritt 1 inkl. Schadenfreiheit.")
        if senior_angeboten and not senior_gewaehlt:
            hinweise.append(
                f"GVO bietet fuer dieses Profil zusaetzlich die Kategorie "
                f"{', '.join(senior_angeboten)} an (laut Voruntersuchung rund "
                f"-12 %). Erhoben wurde die Kategorie des Katalogs "
                f"'{kategorie}'. Offene Regel, siehe Testbedingungen.")
        if ist_ziel and vor_schadenfragen:
            hinweise.append(
                "Kein Endpreis: 'schadenfrei: nein' verlangt bei GVO Anzahl und "
                "Hoehe der Vorschaeden. Der Katalog fuehrt dafuer keine Werte; "
                "erhoben wurde die Seitenleiste auf Reiter Risikoinformationen, "
                "vor diesen Pflichtfeldern.")
        ergebnisse.append(Ergebnis(
            profile_id=profil.profile_id,
            anbieter=ANBIETER,
            tarif=tarif,
            ziel_tarif=ist_ziel,
            preis_brutto_jahr=endpreis if ist_ziel else vergleichspreis,
            deckungssumme=deckungen.get(tarif, ""),
            haushalt_kategorie=kategorie,
            geburtsdatum_verwendet=profil.geburtsdatum,
            alter_verwendet=profil.alter_am(stichtag),
            plz_verwendet=profil.plz,
            schadenfrei_antwort=profil.schadenfrei_3j,
            vorversicherung_antwort="nein",
            seniorentarif_erkannt=senior,
            quell_url=page.url,
            screenshots="|".join(beweise.screenshots),
            dokumente="|".join(beweise.dokumente),
            pruef_rabatt=rabatt,
            # Die Zahl ist als Tabellen- und Seitenleistenwert belegt, aber
            # nicht als Endpreis. Damit ist sie im Sinne von Regel 7a nicht
            # belastbar, und das gehoert in den Status, nicht nur in den Hinweis.
            pruef_status="markiert" if ist_ziel and vor_schadenfragen else "offen",
            pruef_hinweis=" ".join(hinweise),
        ))
    return ergebnisse


DECKUNG_ZIEL = "50 Mio."

# Die Vergleichstabelle ist keine <table>, sondern ein Raster aus <div>. Jede
# Tarifspalte traegt eine eigene Klasse, die gewaehlte zusaetzlich 'selected'.
# Ueber den Spaltentext zu gehen ist hier falsch: im DOM steht die Auswahlzeile
# komplett hinter allen Spaltenkoepfen, ein 'following::auswaehlen' nach dem
# Kopf 'Premium Plus' landet deshalb in der Spalte Smart.
TARIF_SPALTE = {
    "Smart": "pt-col-smart",
    "Premium": "pt-col-premium",          # trifft nicht 'pt-col-premiumplusn'
    "Premium Plus": "pt-col-premiumplusn",
}


# --------------------------------------------------------------------------
# Hilfsfunktionen
# --------------------------------------------------------------------------


# Der Block mit den Haushaltskacheln. Die Kacheln sind <label>-Elemente im
# selben .well-Container wie die Frage. Nicht ueber den Text suchen: derselbe
# Container enthaelt ein Info-Popup, in dem 'Single', 'Paar' und 'Familie'
# als Fliesstext vorkommen.
HAUSHALT_BLOCK = ("xpath=//label[contains(text(),'Wen möchten Sie versichern')]"
                  "/ancestor::div[contains(@class,'well')][1]")


def haushalt_kacheln(page) -> list[tuple[str, object]]:
    """Beschriftung und Locator jeder Haushaltskachel.

    Das erste <label> im Block ist die Frage selbst und wird uebersprungen.
    """
    block = page.locator(HAUSHALT_BLOCK).first
    labels = block.locator("label")
    kacheln = []
    for i in range(labels.count()):
        kachel = labels.nth(i)
        text = " ".join(kachel.inner_text().split())
        if not text or "Wen möchten Sie versichern" in text:
            continue
        kacheln.append((text, kachel))
    return kacheln


def verfuegbare_haushalte(page) -> list[str]:
    """Optionen bei jedem Profil neu lesen: ab einem bestimmten Alter
    erscheint zusaetzlich die Kategorie 'Aktiv 55+'."""
    return [name for name, _ in haushalt_kacheln(page)]


def waehle_haushalt(page, profil: Profile, verfuegbar: list[str]) -> str:
    kacheln = haushalt_kacheln(page)
    for kandidat in HAUSHALT.get(profil.haushalt, []):
        for name, kachel in kacheln:
            if kandidat in name:
                # Aktiv anklicken, auch wenn die Kachel bereits hervorgehoben
                # ist: GVO waehlt eine Kategorie vor.
                kachel.click()
                page.wait_for_timeout(500)
                return name
    raise LookupError(
        f"Haushalt '{profil.haushalt}' bei {ANBIETER} nicht abbildbar. "
        f"Verfuegbar: {verfuegbar}. Zeile wird markiert statt ersetzt."
    )


def kalender_schliessen(page) -> None:
    """Kalender-Overlay des Geburtsdatumsfelds schliessen.

    Solange '.bootstrap-datetimepicker-widget' offen ist, faengt dessen
    Kopfzeile ('picker-switch') die Klicks auf die darunter liegenden Felder ab.
    Escape entfernt das Widget vollstaendig aus dem DOM.
    """
    for _ in range(10):
        if page.locator(".bootstrap-datetimepicker-widget").count() == 0:
            return
        page.keyboard.press("Escape")
        page.wait_for_timeout(200)


def setze_plz(page, plz: str) -> None:
    for versuch in range(3):
        page.fill("#plz", plz)
        page.wait_for_timeout(500)
        if page.input_value("#plz") == plz:
            return
    raise LookupError(f"PLZ {plz} liess sich bei {ANBIETER} nicht setzen.")


def klicke_ja_nein(page, frage_teil: str, antwort: str) -> None:
    """Erste Ja/Nein-Schaltflaeche nach dem Fragetext anklicken.

    Die Schaltflaechen sind keine Radiobuttons, sondern gestaltete Elemente,
    deshalb wird ueber den exakten Beschriftungstext gesucht.
    """
    ziel = "Ja" if antwort.strip().lower() == "ja" else "Nein"
    page.locator(
        f"xpath=//*[contains(text(),'{frage_teil}')]"
        f"/following::*[normalize-space(text())='{ziel}'][1]"
    ).first.click()
    page.wait_for_timeout(400)


def setze_dropdown(page, label: str, wert: str) -> None:
    page.locator(
        f"xpath=//*[contains(text(),'{label}')]/following::select[1]"
    ).first.select_option(label=wert)


def waehle_tarif(page, tarif: str) -> None:
    """Zieltarif aktiv waehlen und die Auswahl bestaetigen.

    'Premium' ist als "Unsere Empfehlung" vorausgewaehlt. Ohne Kontrolle der
    Klasse 'selected' wuerde ein ins Leere gegangener Klick unbemerkt bleiben
    und der Lauf den Preis des falschen Tarifs protokollieren.
    """
    spalte = TARIF_SPALTE[tarif]
    klassen = ""
    # Mehrere Versuche, weil eine nachlaufende Neuberechnung der Tabelle die
    # Auswahl zurueck auf die Empfehlung setzen kann.
    for _ in range(3):
        page.locator(f".pt-footer .{spalte} .pt-footer-select").first.click()
        page.wait_for_timeout(1500)
        klassen = page.locator(f".pt-footer .{spalte}").first.get_attribute("class") or ""
        if "selected" in klassen:
            return
    raise LookupError(
        f"Tarif '{tarif}' bei {ANBIETER} nicht aktiv gewaehlt "
        f"(Spaltenklassen: {klassen!r})."
    )


def lies_vergleichstabelle(page) -> dict[str, float | None]:
    """Preise der Vergleichstabelle je Tarifspalte.

    Nicht ueber den Tarifnamen suchen: 'Premium' ist ein Teilstring von
    'Premium Plus'. Die Spaltenklassen sind eindeutig.
    """
    preise: dict[str, float | None] = {}
    for tarif, spalte in TARIF_SPALTE.items():
        zelle = page.locator(f".pt-footer .{spalte} .pt-footer-rate")
        preise[tarif] = preis_aus_text(zelle.first.inner_text()) if zelle.count() else None
    return preise


def setze_deckungssumme(page, wert: str) -> None:
    """Versicherungssumme waehlen und nach dem Neurendern kontrollieren.

    Ueber die ID, nicht ueber den Text: 'Versicherungssumme' steht auch im
    Info-Popup der Zeile. Der Dropdown wirkt nur auf die Spalte Premium.
    """
    gewaehlt = ""
    for _ in range(3):
        page.select_option("#Deckungssumme", label=wert)
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(1200)
        gewaehlt = page.eval_on_selector(
            "#Deckungssumme", "s => s.options[s.selectedIndex].text.trim()")
        if gewaehlt == wert:
            return
    raise LookupError(
        f"Versicherungssumme '{wert}' bei {ANBIETER} nicht gesetzt "
        f"(Dropdown zeigt {gewaehlt!r}).")


def lies_deckungssummen(page) -> dict[str, str]:
    """Versicherungssumme je Tarifspalte, so wie die Tabelle sie zeigt.

    Die Zeile wird ueber den Dropdown #Deckungssumme gefunden, der in ihrer
    ersten Spalte steht. Weiter unten gibt es Zeilen mit aehnlichem Text
    ('50 Mio. EUR ohne Mindestschadenhoehe'), deshalb nicht ueber 'Mio.'.
    """
    deckungen: dict[str, str] = {}
    zeile = page.locator(".pt-row:has(#Deckungssumme)").first
    for tarif, spalte in TARIF_SPALTE.items():
        zelle = zeile.locator(f".{spalte}")
        text = " ".join(zelle.first.inner_text().split()) if zelle.count() else ""
        deckungen[tarif] = text.removesuffix("€").strip()
    return deckungen


def lies_seitenleiste(page) -> float | None:
    """Endpreis aus der gelben Box: 'Ihr Beitrag: 66,00 €'."""
    box = page.locator("text=Ihr Beitrag")
    return preis_aus_text(box.first.inner_text()) if box.count() else None


def lade_dokumente(page, beweise: Beweise) -> None:
    """Tarifspezifische Verbraucherinformation und allgemeine Unterlagen."""
    for name in ["Verbraucherinformationen", "Produktdetails", "Kundeninformation"]:
        link = page.locator(f"text={name}").first
        if link.count() == 0:
            continue
        try:
            with page.expect_download(timeout=8000) as dl:
                link.click()
            beweise.dokument(dl.value)
        except Exception:
            continue     # Dokument fehlt -> Vollstaendigkeitspruefung markiert die Zeile


def warte_auf_reiter(page, ueberschrift: str, timeout: int = 20000) -> None:
    """Warten, bis die Ueberschrift des neuen Reiters wirklich sichtbar ist.

    Die Reiter in Schritt 2 werden per Ajax nachgeladen. Solange der Knopf
    'lade...' anzeigt, steht noch der vorige Inhalt auf der Seite. Geprueft
    wird deshalb beides: Spinner verschwunden und Ueberschrift sichtbar.
    """
    try:
        page.wait_for_function(
            """(name) => {
                const laedt = [...document.querySelectorAll('button')]
                    .some(b => /lade/i.test(b.textContent));
                if (laedt) return false;
                return [...document.querySelectorAll('h1,h2,h3')].some(
                    x => x.offsetParent !== null
                      && x.textContent.trim().startsWith(name));
            }""",
            arg=ueberschrift, timeout=timeout)
    except Exception:
        # Mit der Liste der tatsaechlich sichtbaren Ueberschriften, sonst ist
        # aus dem Protokoll nicht erkennbar, wo der Lauf stehen geblieben ist.
        sichtbar = page.evaluate(
            """() => [...document.querySelectorAll('h1,h2,h3')]
                 .filter(x => x.offsetParent !== null)
                 .map(x => x.textContent.trim())""")
        raise LookupError(
            f"Reiter mit Ueberschrift '{ueberschrift}' bei {ANBIETER} "
            f"nicht erreicht. "
            f"Sichtbare Ueberschriften: {sichtbar}") from None


def rabatt_nachweis(tabellenpreis: float | None, endpreis: float | None,
                    bezeichnung: str = "Endpreis") -> str:
    """Tabellenpreis und Endpreis gegenueberstellen.

    Die Schadenfreiheit ist 10 % wert. Ob die Vergleichstabelle sie schon
    enthaelt, haengt davon ab, wo die Frage beantwortet wurde. Beide Werte
    stehen deshalb in der Zeile, damit die Spanne nachvollziehbar bleibt.
    """
    if tabellenpreis is None or not endpreis:
        return ""
    delta = (endpreis - tabellenpreis) / tabellenpreis
    return (f"Vergleichstabelle {tabellenpreis:.2f} EUR, "
            f"{bezeichnung} {endpreis:.2f} EUR ({delta:+.1%})")
