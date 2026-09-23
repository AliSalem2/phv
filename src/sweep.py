"""
Sensitivitaetsmessung Haftpflichtkasse: ein Feld je Messung aendern.

Warum: Bei diesem Anbieter wurden von Hand drei altersabhaengige Regeln
gefunden (Seniorentarif ab 60, nur 'Familie' ab 67, keine Selbstbeteiligung
ab 67). Jeder Handtest deckte ein Alter ab, die Schluesse kippten deshalb
mehrfach. Hier wird jedes Feld bei jedem Alter und jeder dort angebotenen
Haushaltskategorie gegen dieselbe Basis gemessen.

Beispiele:
    python src/sweep.py                                  # alles, ca. 110 Absendungen
    python src/sweep.py --alter 59 60 --felder SEPA      # Ausschnitt
    python src/sweep.py --alter 45 --haushalt Single --pause 5

Ergebnis:
    output/sweep_<lauf>/sweep.csv                        # eine Zeile je Kombination und Tarif
    output/sweep_<lauf>/A<alter>_<haushalt>/<feld>_<wert>/   Screenshots

Schreibt nicht in output/ergebnisse.csv: das Register fuehrt Profile aus dem
Katalog, diese Messung variiert Felder ausserhalb des Katalogs.
"""
from __future__ import annotations

import argparse
import csv
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from core import TOLERANZ, UST_SATZ, Beweise, banner_wegklicken, preis_aus_text  # noqa: E402
from providers import haftpflichtkasse as hk                                   # noqa: E402

WURZEL = Path(__file__).resolve().parent.parent
AUSGABE = WURZEL / "output"

ALTER = [25, 30, 45, 55, 59, 60, 65, 70]
FAMILIE = hk.FAMILIE

# Basis auf der Eingabeseite. 'Preis' ist eine eigene Option neben
# 'Preis/Leistung'; hk.waehle() vergleicht nur den Anfang der Beschriftung
# und wuerde je nach Reihenfolge im Dokument die falsche treffen. Deshalb
# waehlt dieses Skript mit exaktem Vergleich (waehle_genau).
BASIS = {
    "angebot.beratungAuswahl": "Preis",
    "phvAngebot.sb": "keine",
    "phvAngebot.vorschaeden": "nein",      # hat keine Vorbelegung, muss gesetzt werden
    "phvAngebot.jaehrlichUndSepa": "nein",  # vorbelegt ist 'ja'
    "phvAngebot.oeffentlicherDienst": "nein",
    "angebot.kombinationsNachlass": "nein",
}
PAPIERLOS_BASIS = "nein"                     # im Rechner auf 'ja' vorbelegt

# Feld -> (Formularname, Variante). Papierlos steht auf der Ergebnisseite und
# wird ohne neues Absenden an der Basismessung umgeschaltet: gleiche Sitzung,
# gleiche Eingaben, nur dieser eine Wert anders.
FELDER = {
    "Vorschaeden": ("phvAngebot.vorschaeden", "ja"),
    "SEPA": ("phvAngebot.jaehrlichUndSepa", "ja"),
    "Papierlos": ("angebot.papierlos", "ja"),
    "Selbstbeteiligung": ("phvAngebot.sb", "125"),
    "Kombinationsnachlass": ("angebot.kombinationsNachlass", "ja"),
}

# 'Kombinationsnachlass: ja' oeffnet die Frage, welche weiteren Vertraege
# bei der Haftpflichtkasse bestehen (Hausrat, Unfall), als Ankreuzfelder
# ohne Nummer. Gemessen wird mit einem Vertrag. Ob zwei Vertraege mehr
# Nachlass bringen, misst dieser Lauf nicht.
KOMBINATION_VERTRAEGE = ["Hausratversicherung"]

SPALTEN = ["zeitstempel", "alter", "haushalt", "feld", "wert", "tarif",
           "netto", "brutto", "diff_brutto_prozent", "ust_ok",
           "eingabe_bestaetigt", "status", "hinweis", "screenshot"]


def main() -> int:
    p = argparse.ArgumentParser(description="Sensitivitaetsmessung Haftpflichtkasse")
    p.add_argument("--alter", nargs="*", type=int, default=ALTER)
    p.add_argument("--haushalt", nargs="*",
                   help="Anfang der Beschriftung, z. B. Single Paar Familie")
    p.add_argument("--felder", nargs="*", choices=list(FELDER), default=list(FELDER))
    p.add_argument("--pause", type=float, default=20,
                   help="Sekunden zwischen zwei Aufrufen (Standard 20)")
    p.add_argument("--sichtbar", action="store_true")
    args = p.parse_args()

    run_id = "sweep_" + datetime.now().strftime("%Y%m%d_%H%M")
    ordner = AUSGABE / run_id
    ordner.mkdir(parents=True, exist_ok=True)
    csv_pfad = ordner / "sweep.csv"

    # Ohne Papierlos braucht jede Variante ein eigenes Absenden, Papierlos
    # haengt an der Basismessung.
    je_haushalt = 1 + sum(1 for x in args.felder if x != "Papierlos")
    print(f"Lauf {run_id} | Alter {args.alter} | Felder {args.felder}")
    print(f"Bis zu {je_haushalt} Absendungen je Alter und Haushalt, "
          f"{args.pause:.0f} s Pause dazwischen.\n")

    from playwright.sync_api import sync_playwright

    with csv_pfad.open("w", newline="", encoding="utf-8") as datei, \
            sync_playwright() as pw:
        schreiber = csv.DictWriter(datei, fieldnames=SPALTEN, delimiter=";")
        schreiber.writeheader()

        def schreibe(zeilen: list[dict]) -> None:
            # Sofort auf die Platte: ein Abbruch nach einer Stunde soll die
            # bis dahin gemessenen Zeilen nicht mitnehmen.
            for z in zeilen:
                z.setdefault("zeitstempel", datetime.now().isoformat(timespec="seconds"))
                schreiber.writerow(z)
            datei.flush()

        browser = pw.chromium.launch(
            headless=not args.sichtbar,
            args=["--disable-features=Translate,TranslateUI"],
        )
        aufrufe = 0
        fehler_in_folge = 0

        def pausiere() -> None:
            nonlocal aufrufe
            if aufrufe:
                time.sleep(args.pause)
            aufrufe += 1

        for alter in args.alter:
            # 'Familie' gibt es in jedem Alter. Ihre Basismessung liefert
            # zugleich die Liste der Kategorien, die bei diesem Alter
            # angeboten werden; eine eigene Erkundungsseite entfaellt.
            haushalte = [FAMILIE]
            i = 0
            while i < len(haushalte):
                haushalt = haushalte[i]
                i += 1
                gewuenscht = not args.haushalt or any(
                    haushalt.startswith(h) for h in args.haushalt)
                # Familie wird auch dann gemessen, wenn sie ausgefiltert ist:
                # nur ihre Basismessung liefert die Liste der Kategorien.
                if not gewuenscht and i > 1:
                    continue
                kurz = haushalt.split(" ")[0]

                # ----------------------------------------------- Basis
                pausiere()
                print(f"  {alter:3} {kurz:8} Basis                ", end="", flush=True)
                mit_papierlos = "Papierlos" in args.felder
                basis = messe(browser, ordner, run_id, alter, haushalt, None,
                              mit_papierlos, args.sichtbar)
                if i == 1:
                    haushalte += [h for h in basis.get("verfuegbar", []) if h != FAMILIE]
                fehler_in_folge = fehler_in_folge + 1 if basis["fehler"] else 0
                print(basis["kurzinfo"])
                if not gewuenscht:
                    continue

                basispreise = basis["preise"].get(PAPIERLOS_BASIS, {})
                schreibe(zeilen_fuer(alter, haushalt, "Basis", "-", basis,
                                     PAPIERLOS_BASIS, None))
                if mit_papierlos:
                    schreibe(zeilen_fuer(alter, haushalt, "Papierlos", "ja", basis,
                                         "ja", basispreise))

                # ------------------------------------------- Varianten
                for feld in args.felder:
                    if feld == "Papierlos":
                        continue
                    if fehler_in_folge >= 3:
                        break
                    name, wert = FELDER[feld]
                    # Ab 67 fragt die Familienvariante keine Selbstbeteiligung
                    # ab. Kein Absenden, sondern eine Zeile, die das sagt.
                    if name not in basis.get("gefragt", {name}):
                        schreibe([{"alter": alter, "haushalt": haushalt, "feld": feld,
                                   "wert": wert, "status": "nicht_gefragt",
                                   "hinweis": "Frage bei diesem Alter und Haushalt "
                                              "nicht angezeigt."}])
                        print(f"  {alter:3} {kurz:8} {feld:21}nicht gefragt")
                        continue
                    pausiere()
                    print(f"  {alter:3} {kurz:8} {feld:21}", end="", flush=True)
                    m = messe(browser, ordner, run_id, alter, haushalt, (name, wert),
                              False, args.sichtbar)
                    fehler_in_folge = fehler_in_folge + 1 if m["fehler"] else 0
                    print(m["kurzinfo"])
                    schreibe(zeilen_fuer(alter, haushalt, feld, wert, m,
                                         PAPIERLOS_BASIS, basispreise))

                if fehler_in_folge >= 3:
                    break
            if fehler_in_folge >= 3:
                # Drei Fehler hintereinander: Seite geaendert oder der Anbieter
                # weist ab. Abbrechen und abwarten, nicht schneller probieren.
                print("\nDrei Fehler in Folge. Lauf abgebrochen; spaeter mit "
                      "--alter fuer die fehlenden Alter fortsetzen.")
                break

        browser.close()

    print(f"\nFertig. {aufrufe} Aufrufe.")
    print(f"Tabelle: {csv_pfad}")
    return 0


# --------------------------------------------------------------------------
# Eine Messung: Seite laden, Formular ausfuellen, absenden, Preise lesen
# --------------------------------------------------------------------------


def messe(browser, ordner: Path, run_id: str, alter: int, haushalt: str,
          aenderung: tuple[str, str] | None, mit_papierlos: bool,
          sichtbar: bool) -> dict:
    """Ergebnis: Preise je Papierlos-Wert und Tarif, plus was bestaetigt wurde.

    Jede Messung in einem frischen Kontext: die Sitzung des Rechners haengt
    an Cookies und URL-Tokens, eine Vormessung darf nicht durchscheinen.
    """
    feld_ordner = "Basis" if not aenderung else \
        f"{aenderung[0].split('.')[-1]}_{aenderung[1]}"
    beweise = Beweise(ordner.parent, run_id,
                      f"A{alter}_{haushalt.split(' ')[0]}", feld_ordner)
    ergebnis: dict = {"preise": {}, "bestaetigt": {}, "fehler": "", "tarife": []}

    kontext = browser.new_context(locale="de-DE", timezone_id="Europe/Berlin",
                                  viewport={"width": 1440, "height": 1000})
    page = kontext.new_page()
    try:
        page.goto(hk.URL, wait_until="domcontentloaded")
        page.wait_for_timeout(2500)
        banner_wegklicken(page)
        page.wait_for_timeout(1000)

        f = hk.rahmen_mit(page, 'input[name="phvAngebot.alter"]')
        f.fill('input[name="phvAngebot.alter"]', str(alter))
        # Die Haushaltsoptionen richten sich nach dem Alter und werden erst
        # nach dem Verlassen des Feldes umgeschaltet.
        f.locator('input[name="phvAngebot.alter"]').press("Tab")
        page.wait_for_timeout(1000)

        ergebnis["verfuegbar"] = hk.verfuegbare_haushalte(f)
        if haushalt not in ergebnis["verfuegbar"]:
            raise LookupError(f"'{haushalt}' bei Alter {alter} nicht angeboten")
        waehle_genau(f, "phvAngebot.tarifVariante", haushalt)

        eingaben = dict(BASIS)
        if aenderung:
            eingaben[aenderung[0]] = aenderung[1]

        gefragt = {}
        for name, wert in eingaben.items():
            if not hk.sichtbare_optionen(f, name):
                continue        # z. B. Selbstbeteiligung ab 67
            gefragt[name] = wert
            waehle_genau(f, name, wert)
        ergebnis["gefragt"] = gefragt
        if aenderung and aenderung[0] not in gefragt:
            raise LookupError(f"{aenderung[0]} wird hier nicht gefragt")

        if eingaben["angebot.kombinationsNachlass"] == "ja":
            for vertrag in KOMBINATION_VERTRAEGE:
                waehle_genau(f, _kombi_feld(f, vertrag), vertrag)

        # Rueckgelesen, nicht angenommen: eine Zeile ohne Preisaenderung ist
        # nur dann ein Befund, wenn die Eingabe nachweislich gesetzt war.
        ergebnis["bestaetigt"] = {n: gewaehlt(f, n) for n in gefragt}
        if eingaben["angebot.kombinationsNachlass"] == "ja":
            ergebnis["bestaetigt"]["kombinationVertraege"] = ", ".join(
                b for fid, b in optionen(f, "angebot.kombinationVertrag1")
                + optionen(f, "angebot.kombinationVertrag2")
                if f.locator(f"#{fid}").is_checked()) or "keiner"
        beweise.screenshot(page, "eingabeseite")

        f.locator("#_eventId_send").click()
        try:
            f = hk.warte_auf_ergebnis(page)
        except LookupError:
            raise LookupError("Ergebnisseite nicht erreicht; Formular vermutlich "
                              "wegen eines Pflichtfelds nicht abgeschickt")

        f = hk.setze_auswahl(page, f, "phvAngebot.rechtsschutz", "nein")
        f = hk.setze_auswahl(page, f, "phvAngebot.cyber", "nein")
        f = hk.setze_auswahl(page, f, "angebot.zahlungsweise", hk.ZAHLUNGSWEISE)
        ergebnis["tarife"] = hk.tarifnamen(f)

        for papierlos in ([PAPIERLOS_BASIS, "ja"] if mit_papierlos else [PAPIERLOS_BASIS]):
            f = hk.setze_auswahl(page, f, "angebot.papierlos", papierlos)
            ist = f.evaluate(
                """() => { const s = document.querySelector('select[name="angebot.papierlos"]');
                           return s.options[s.selectedIndex].text.trim(); }""")
            ergebnis["bestaetigt"][f"papierlos_soll_{papierlos}"] = ist
            bild = beweise.screenshot(page, f"ergebnis_papierlos_{papierlos}")
            netto = hk.zeile_lesen(f, "Jahresbeitrag netto")
            brutto = hk.zeile_lesen(f, "Bruttobeitrag")
            ergebnis["preise"][papierlos] = {
                t: (preis_aus_text(netto[k]) if k < len(netto) else None,
                    preis_aus_text(brutto[k]) if k < len(brutto) else None,
                    str(bild.relative_to(ordner)))
                for k, t in enumerate(ergebnis["tarife"])
            }

        einfach = ergebnis["preise"].get(PAPIERLOS_BASIS, {}).get(hk.ZIEL_TARIF)
        ergebnis["kurzinfo"] = (f"{hk.ZIEL_TARIF} {einfach[1]:.2f}"
                                if einfach and einfach[1] is not None else "ok")
    except Exception as exc:
        ergebnis["fehler"] = f"{type(exc).__name__}: {exc}"[:300]
        ergebnis["kurzinfo"] = f"FEHLER {type(exc).__name__}"
        try:
            beweise.screenshot(page, "fehler")
        except Exception:
            pass
        (beweise.ordner / "fehler.txt").write_text(traceback.format_exc(),
                                                   encoding="utf-8")
    finally:
        beweise.abschliessen()
        kontext.close()
    return ergebnis


def zeilen_fuer(alter: int, haushalt: str, feld: str, wert: str, m: dict,
                papierlos: str, basis: dict | None) -> list[dict]:
    """CSV-Zeilen einer Messung, je Tarif eine."""
    kopf = {"alter": alter, "haushalt": haushalt, "feld": feld, "wert": wert}
    if m["fehler"]:
        return [{**kopf, "status": "fehler", "hinweis": m["fehler"]}]

    bestaetigt = " | ".join(f"{k.split('.')[-1]}={v}" for k, v in m["bestaetigt"].items())
    zeilen = []
    for tarif, (netto, brutto, bild) in m["preise"].get(papierlos, {}).items():
        status, hinweise = [], []

        ust_ok = (netto is not None and brutto is not None
                  and abs(round(netto * UST_SATZ, 2) - brutto) <= TOLERANZ)
        if not ust_ok:
            status.append("ust_abweichung")
            hinweise.append(f"netto {netto} x {UST_SATZ} != brutto {brutto}")

        diff = ""
        if basis is not None:
            vorher = basis.get(tarif, (None, None, ""))[1]
            if vorher is None or brutto is None:
                status.append("keine_basis")
            else:
                diff = round((brutto - vorher) / vorher * 100, 2)
                if brutto == vorher:
                    # Gleicher Preis kann heissen 'Feld wirkt nicht' oder 'Seite
                    # hat nicht neu gerechnet'. Markiert, damit ein Mensch den
                    # Screenshot ansieht; eingabe_bestaetigt zeigt, ob der Wert
                    # wenigstens gesetzt war.
                    status.append("unveraendert")
                    hinweise.append("Kein Preisunterschied zur Basis. Screenshot "
                                    "pruefen: Feld ohne Wirkung oder nicht neu "
                                    "gerechnet?")
        if feld == "Kombinationsnachlass":
            hinweise.append("Weitere Vertraege angekreuzt: "
                            + ", ".join(KOMBINATION_VERTRAEGE))

        zeilen.append({**kopf, "tarif": tarif, "netto": netto, "brutto": brutto,
                       "diff_brutto_prozent": diff, "ust_ok": "ja" if ust_ok else "nein",
                       "eingabe_bestaetigt": bestaetigt,
                       "status": "|".join(status) or "ok",
                       "hinweis": " ".join(hinweise), "screenshot": bild})
    return zeilen


# --------------------------------------------------------------------------
# Hilfsfunktionen
# --------------------------------------------------------------------------


def optionen(f, name: str) -> list[tuple[str, str]]:
    """Sichtbare Auswahlmoeglichkeiten als (id, Beschriftung)."""
    return [tuple(x) for x in f.evaluate(
        """(n) => [...document.querySelectorAll('input[name="' + n + '"]')]
             .map(e => [e.id, e.id ? document.querySelector('label[for="' + e.id + '"]') : null])
             .filter(([id, l]) => l && l.getClientRects().length > 0)
             .map(([id, l]) => [id, l.innerText.trim()])""",
        name)]


def _passt(beschriftung: str, wert: str) -> bool:
    # Die Selbstbeteiligung ist keine kurze Option, sondern ein ganzer Satz
    # ('... Selbstbeteiligung je Schaden beträgt 125,00 EUR').
    if wert.isdigit():
        return f"{wert},00 EUR" in beschriftung
    return beschriftung == wert


def waehle_genau(f, name: str, wert: str) -> None:
    for feld_id, beschriftung in optionen(f, name):
        if _passt(beschriftung, wert):
            f.locator(f'label[for="{feld_id}"]').click()
            f.page.wait_for_timeout(400)
            return
    raise LookupError(f"Option '{wert}' zu '{name}' nicht gefunden: "
                      f"{[b for _, b in optionen(f, name)]}")


def gewaehlt(f, name: str) -> str:
    """Beschriftung der tatsaechlich angekreuzten sichtbaren Option."""
    for feld_id, beschriftung in optionen(f, name):
        if f.locator(f"#{feld_id}").is_checked():
            return "125" if "125,00 EUR" in beschriftung else beschriftung
    return "nichts"


def _kombi_feld(f, vertrag: str) -> str:
    """Formularname des Ankreuzfelds fuer einen weiteren Vertrag."""
    for name in ("angebot.kombinationVertrag1", "angebot.kombinationVertrag2"):
        if any(b == vertrag for _, b in optionen(f, name)):
            return name
    raise LookupError(f"Kein Ankreuzfeld fuer '{vertrag}' gefunden")


if __name__ == "__main__":
    raise SystemExit(main())
