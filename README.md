# PHV-Beitragserhebung

Ein Agent füllt die Tarifrechner von **GVO**, **Ammerländer** und
**Haftpflichtkasse** für festgelegte Musterkunden aus, liest den Jahresbeitrag
ab und legt Screenshots und Produktdokumente als Nachweis ab.

Er sammelt und belegt, er bewertet nicht. Jeder Lauf endet **vor** der ersten
Seite mit persönlichen Daten.

<table>
<tr>
<td width="33%"><img src="docs/img/gvo_tarif_gewaehlt.png" alt="GVO: Premium Plus aktiv gewählt, 66,00 €"></td>
<td width="33%"><img src="docs/img/hk_ergebnismatrix.png" alt="Haftpflichtkasse: Ergebnismatrix mit netto und brutto"></td>
<td width="33%"><img src="docs/img/ammerlaender_endpreis.png" alt="Ammerländer: Endpreis auf Schritt 3, vor den Personendaten"></td>
</tr>
<tr>
<td><sub><b>GVO</b>: Zieltarif aktiv gewählt, nicht die Empfehlung</sub></td>
<td><sub><b>Haftpflichtkasse</b>: netto, brutto, Papierlos-Nachlass</sub></td>
<td><sub><b>Ammerländer</b>: Abbruchpunkt vor „Personendaten“</sub></td>
</tr>
</table>

<sub>Profil P1 (Single, Berlin, schadenfrei), Läufe vom 23.09.2026.</sub>

## Einrichtung

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
```

## Loslegen

```bash
python src/run.py --profile P1 --anbieter GVO --sichtbar   # ein Profil, zum Zuschauen
python src/run.py --profile P1 P5                          # mehrere Profile, alle Anbieter
python src/run.py                                          # alles
```

Anbieternamen: `GVO`, `Ammerlaender`, `Haftpflichtkasse`.
Ammerländer öffnet immer ein sichtbares Browserfenster, weil der Rechner
headless keinen Preis liefert.

## Eigene Profile testen

Dafür muss kein Code geändert werden.

1. `input/Finanztip_Profilkatalog.xlsx` öffnen, Blatt **Profile**.
2. Eine Zeile hinzufügen. Die `profile_id` beginnt mit `P`, z. B. `P7`.
3. Speichern und `python src/run.py --profile P7` starten.

> GVO lässt nur wenige Aufrufe in kurzer Zeit zu. Mehr als vier Erhebungen
> in 15 Minuten sollten es nicht sein. Wird die Verbindung abgewiesen, einfach
> warten.

## Ergebnisse

| Wo | Was |
|---|---|
| `output/ergebnisse.csv` | Register aller Läufe (`;`-getrennt). Es werden nur Zeilen angehängt, alte bleiben unverändert. Gültig ist der jeweils letzte Lauf je Profil und Anbieter. |
| `output/<lauf>/<profil>/<anbieter>/` | Screenshots jedes Schritts, Produktdokumente (PDF), `eingaben.json` (welcher Wert in welchem Feld) und `schritte.json` (URL, Zeit, Hash je Screenshot). |

**`pruef_status` lesen:**

- `ok`: Die Zahl ist belastbar.
- `markiert`: Die Zahl ist nicht belastbar, zum Beispiel weil kein Endpreis
  erreicht wurde oder eine Ersatzkategorie gemessen wurde. Der Grund steht in
  `pruef_hinweis`.
- `fehler`: Der Lauf ist abgebrochen. Den Fehlerscreenshot findet man im
  Laufordner.

## Grenzen

- Es werden niemals Name, Adresse, E-Mail oder Bankverbindung eingegeben.
- Überall gilt „Vorversicherung: nein“, weil sonst eine echte
  Versicherungsscheinnummer verlangt wird. Das heißt: Alle Preise sind
  Neukundenpreise, bei Ammerländer liegen sie deshalb 10 % höher.
- Cookie-Banner werden abgelehnt. Bot-Schutz und Rate Limits werden
  abgewartet, nicht umgangen.
