"""
Erhebungslauf starten.

Beispiele:
    python src/run.py                          # alle Profile, alle Anbieter
    python src/run.py --profile P1 P5          # nur bestimmte Profile
    python src/run.py --anbieter GVO           # nur ein Anbieter
    python src/run.py --sichtbar               # Browser sichtbar, zum Zuschauen

Ergebnisse:
    output/ergebnisse.csv                      # fortgeschriebenes Hauptregister
    output/<run_id>/<profil>/<anbieter>/       # Screenshots, Dokumente, Protokolle
"""
from __future__ import annotations

import argparse
import sys
import time
import traceback
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from core import Beweise, Ergebnis, Ledger, lade_profile, pruefe   # noqa: E402
from providers import ammerlaender, gvo, haftpflichtkasse         # noqa: E402

WURZEL = Path(__file__).resolve().parent.parent
KATALOG = WURZEL / "input" / "Finanztip_Profilkatalog.xlsx"
AUSGABE = WURZEL / "output"
REGISTER = AUSGABE / "ergebnisse.csv"

ANBIETER = {
    "GVO": gvo,
    "Ammerlaender": ammerlaender,
    "Haftpflichtkasse": haftpflichtkasse,
}


def main() -> int:
    p = argparse.ArgumentParser(description="PHV-Beitragserhebung")
    p.add_argument("--profile", nargs="*", help="Profil-IDs, z. B. P1 P5")
    p.add_argument("--anbieter", nargs="*", help="Anbieternamen")
    p.add_argument("--sichtbar", action="store_true", help="Browser sichtbar starten")
    p.add_argument("--katalog", type=Path, default=KATALOG)
    args = p.parse_args()

    if not args.katalog.exists():
        print(f"Profilkatalog nicht gefunden: {args.katalog}")
        return 1

    from playwright.sync_api import sync_playwright

    profile = lade_profile(args.katalog)
    if args.profile:
        profile = [x for x in profile if x.profile_id in args.profile]
    anbieter = {k: v for k, v in ANBIETER.items()
                if not args.anbieter or k in args.anbieter}

    if not profile or not anbieter:
        print("Nichts zu tun. Profile oder Anbieter leer.")
        return 1

    run_id = datetime.now().strftime("%Y%m%d_%H%M")
    stichtag = date.today()
    ledger = Ledger(REGISTER)

    print(f"Lauf {run_id} | {len(profile)} Profile x {len(anbieter)} Anbieter")
    print(f"Stichtag {stichtag.isoformat()}\n")

    gesamt = fehler = 0

    with sync_playwright() as pw:
        for profil in profile:
            for name, modul in anbieter.items():
                gesamt += 1

                # Manche Rechner liefern im Kopflos-Betrieb keinen Preis: ihr
                # Preisdienst antwortet dann ohne die Kopfzeilen, die der
                # Browser fuer eine fremde Domain verlangt, und die Seite
                # zeigt nur eine allgemeine Fehlermeldung. Diese Anbieter
                # markieren sich selbst und laufen im sichtbaren Browser.
                sichtbar = args.sichtbar or getattr(modul, "BRAUCHT_SICHTBAR", False)
                browser = pw.chromium.launch(
                    headless=not sichtbar,
                    args=["--disable-features=Translate,TranslateUI",
                          "--disable-blink-features=AutomationControlled"],
                )
                print(f"  {profil.profile_id:4} {name:18} ", end="", flush=True)
                start = time.time()

                kontext = browser.new_context(
                    locale="de-DE",
                    timezone_id="Europe/Berlin",
                    viewport={"width": 1440, "height": 1000},
                    accept_downloads=True,
                )
                page = kontext.new_page()
                beweise = Beweise(AUSGABE, run_id, profil.profile_id, name)

                # Vorbelegt, damit die Fehlerzeile auch dann geschrieben wird,
                # wenn im Fehlerzweig selbst noch etwas schiefgeht.
                zeilen: list[Ergebnis] = []
                abgestuerzt = False

                try:
                    zeilen = modul.sammle(page, profil, beweise, stichtag)
                except Exception as exc:
                    fehler += 1
                    abgestuerzt = True
                    try:
                        beweise.screenshot(page, "fehler")
                    except Exception:
                        pass          # ohne Screenshot, aber mit Zeile
                    beweise.abschliessen()
                    zeilen = [Ergebnis(
                        profile_id=profil.profile_id,
                        anbieter=name,
                        tarif=getattr(modul, "ZIEL_TARIF", ""),
                        ziel_tarif=True,
                        pruef_status="fehler",
                        pruef_hinweis=f"{type(exc).__name__}: {exc}"[:300],
                        screenshots="|".join(beweise.screenshots),
                    )]
                    (beweise.ordner / "fehler.txt").write_text(
                        traceback.format_exc(), encoding="utf-8")
                    print(f"FEHLER  {type(exc).__name__}")
                finally:
                    dauer = round(time.time() - start, 1)
                    for z in zeilen:
                        z.run_id = run_id
                        z.zeitstempel = datetime.now().isoformat(timespec="seconds")
                        z.dauer_sekunden = dauer
                        vorher = ledger.letzter_preis(
                            z.profile_id, z.anbieter, z.tarif, z.papierlos,
                            z.deckungssumme)
                        ledger.schreibe(pruefe(
                            z, vorher, profil,
                            getattr(modul, "SCHADENFREI_FELD", "schadenfrei_3j")))
                    # Erst nach den Pruefregeln ausgeben: 'ok' hiess vorher nur
                    # 'nicht abgestuerzt' und stand auch bei markierten Zeilen.
                    if not abgestuerzt:
                        ziel = [z for z in zeilen if z.ziel_tarif]
                        if ziel:
                            print("  ".join(f"{z.pruef_status:9}{z.tarif} "
                                            f"{z.preis_brutto_jahr}" for z in ziel))
                        else:
                            # z. B. Ersatzmessung bei fehlender Haushaltskategorie
                            status = sorted({z.pruef_status for z in zeilen})
                            print(f"{'/'.join(status):9}kein Zieltarif, "
                                  f"{len(zeilen)} Zeilen (siehe pruef_hinweis)")
                    kontext.close()
                    browser.close()

    print(f"\nFertig. {gesamt - fehler}/{gesamt} Laeufe erfolgreich.")
    print(f"Register: {REGISTER}")
    print(f"Beweise:  {AUSGABE / run_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
