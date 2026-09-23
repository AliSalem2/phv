# PHV-Beitragserhebung

Automatisierte Erhebung von Privathaftpflicht-Beitraegen aus den Tarifrechnern
der Anbieter, mit Screenshots und Dokumenten als Nachweis.

## Einrichtung (einmalig)

    pip install -r requirements.txt
    playwright install chromium
    cp .env.example .env        # API-Schluessel eintragen

## Eigene Profile testen

1. `input/Finanztip_Profilkatalog.xlsx` oeffnen, Blatt **Profile**
2. Neue Zeile anlegen, `profile_id` muss mit P beginnen (z. B. P6)
3. Speichern

Es ist keine Aenderung am Code noetig.

## Lauf starten

    python src/run.py                     # alles
    python src/run.py --profile P6        # nur das neue Profil
    python src/run.py --anbieter GVO      # nur ein Anbieter
    python src/run.py --sichtbar          # zum Zuschauen

## Ergebnisse

- `output/ergebnisse.csv` – fortgeschriebenes Register. Es werden nur Zeilen
  angehaengt, bestehende Zeilen werden nie veraendert.
- `output/<lauf>/<profil>/<anbieter>/` – Screenshots jedes Schritts,
  heruntergeladene Dokumente, `eingaben.json` (welcher Wert wurde wo eingetragen)
  und `schritte.json` (URL, Zeit, Hash je Screenshot).

    python src/report.py                  # Excel-Bericht aus dem Register

## Grenzen

- Der Lauf endet vor jeder Eingabe persoenlicher Daten. Es werden keine
  Namen, Adressen, E-Mail-Adressen oder Bankverbindungen eingegeben.
- "Vorversicherung: ja" ist nicht moeglich, weil GVO und Ammerlaender dafuer
  eine echte Versicherungsscheinnummer verlangen. Alle Preise sind
  Neukundenpreise. Bei Ammerlaender bedeutet das +10 %.
- Zeilen mit `pruef_status = markiert` oder `fehler` sind nicht freigegeben
  und muessen von einer Person geprueft werden.
