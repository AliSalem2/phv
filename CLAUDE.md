# CLAUDE.md — Projektkontext

Automatisierte Erhebung von Privathaftpflicht-Beiträgen aus Tarifrechnern.
Hintergrund: Fallstudie für ein Bewerbungsgespräch bei Finanztip
((Senior) Product Data & AI Automation Manager, Team Test & Analyse).
**Abgabe: 24.09.2026, 17:00.** Gesprächspartner: Philipp Küppers
(Leiter Test & Analyse, verantwortet Methodik und Nachvollziehbarkeit).

Das Projekt wird am Ende mit dem Team geteilt. Jede Person soll eigene
Profile testen können, ohne Code zu ändern.

---

## Aufgabe

Aus den Tarifrechnern mehrerer Versicherer Beiträge für definierte
Musterkunden erheben, inklusive Screenshots und Produktdokumenten als
Nachweis. Der Agent sammelt und belegt. Er bewertet nicht und veröffentlicht
nicht.

**Abbruchpunkt bei jedem Anbieter: die letzte Seite vor der Eingabe
persönlicher Daten.** Es werden niemals Name, Adresse, E-Mail, IBAN oder
eine erfundene Versicherungsscheinnummer eingegeben.

---

## Struktur

```
input/Finanztip_Profilkatalog.xlsx   Profile, Testbedingungen, Feldzuordnung, Anbieter
src/core.py                          Profile laden, Beweise, Register, Prüfregeln
src/run.py                           CLI
src/providers/gvo.py                 fertig, P1-P6 erhoben (23.09.2026)
src/providers/ammerlaender.py        fertig, P1-P6 erhoben (23.09.2026)
src/providers/haftpflichtkasse.py    fertig, P1-P6 erhoben (23.09.2026)
src/sweep.py                         Sensitivitaetsmessung HK, ein Feld je Messung
output/ergebnisse.csv                Register, nur anhängen, nie überschreiben
output/<lauf>/<profil>/<anbieter>/   Screenshots, Dokumente, eingaben.json, schritte.json
```

Start: `python src/run.py --profile P1 --anbieter GVO --sichtbar`

---

## Befunde aus der manuellen Erhebung

Diese Befunde stammen aus einem manuellen Durchlauf aller drei Rechner und
sind die Grundlage des Konzepts. Sie sind verifiziert, nicht vermutet.

### Preistreiber je Anbieter

| Hebel | GVO | Ammerländer | Haftpflichtkasse |
|---|---|---|---|
| Schadenfrei 3 Jahre | **−10 %** | nicht gefragt (5 Jahre gefragt: keine Wirkung, ab 3 Schaeden Ablehnung) | **keine Wirkung** |
| Vorversicherung 5 Jahre | keine Wirkung; "ja" blockiert den Ablauf | **+10 % wenn nein** | nicht gefragt |
| Papierlos-Nachlass | nicht angeboten | nicht angeboten | **−10 %** |
| SEPA | nicht gefragt | nicht gefragt | **−10 % wenn ja** (vorbelegt: ja) |
| Alter | **−12 %, Kategorie "Aktiv 55+"** | vor dem Preis nicht gefragt | **−42 % ab 60** |
| PLZ | **+6 % München ggü. Berlin** | vor dem Preis nicht gefragt | nicht gefragt |
| Zahlweise | Dropdown | bis **+6 %** | Dropdown |
| Laufzeit 1 vs 3 Jahre | keine Wirkung | nicht geprüft | nicht gefragt |

Gleiche Frage, unterschiedliche wirtschaftliche Bedeutung. Eine Zuordnung
allein nach Feldbezeichnung wäre textlich korrekt und ökonomisch falsch.

### Das Formular ändert seine Gestalt

- **GVO:** Bei Geburtsdatum 1927 erscheint eine vierte Haushaltskategorie
  "Aktiv 55+", vorausgewählt. Premium Plus fällt von 66,00 € auf 58,00 €.
  Bei Geburtsdatum 1976 existiert die Kategorie nicht.
- **Haftpflichtkasse:** Ab Alter **60** bleibt bei "Wen möchten Sie
  versichern?" nur noch "Familie" übrig. Single und Paar verschwinden, die
  Frage nach der Selbstbeteiligung ebenfalls. KORRIGIERT (Sweep
  20260923_2047): vorher stand hier 65 bzw. 67; gemessen bei 59 noch alle
  drei Kategorien, bei 60 nur noch Familie.

→ Optionen müssen **je Profil** neu gelesen werden, nicht einmal je Anbieter.

### Der erste angezeigte Preis ist nicht der Endpreis

GVO Produktvergleich: Premium Plus 73,33 €. Nach dem Reiter
Risikoinformationen mit "schadenfrei: ja": 66,00 €. Exakt 10 % weniger.

PRAEZISIERT (Lauf 20260923_0217, P1): Wird "schadenfrei: ja" schon in
Schritt 1 beantwortet, steht der Rabatt **bereits in der Vergleichstabelle**:
dort 66,00 €, auf dem Reiter Antragsdetails ebenfalls 66,00 € (+0,0 %).
Die Tabelle unterschlaegt den Rabatt also nicht grundsaetzlich; sie zeigt
den Stand der bis dahin gegebenen Antworten. Der Unterschied 73,33/66,00 in
der manuellen Erhebung erklaert sich daraus, wann die Frage beantwortet
wurde. GEGENGEPRUEFT (Lauf 20260923_1301, P6, "schadenfrei: nein"):
Vergleichstabelle 73,33 €, Seitenleiste Risikoinformationen 73,33 €.
Der Rabatt haengt an der Antwort, nicht am Weg durch das Formular.

→ Preis trotzdem immer auf der letzten Seite vor den persönlichen Daten
  erfassen: nur dort ist sicher, dass alle Antworten eingerechnet sind.
→ Beide Werte stehen in der Ergebniszeile, Spalte `pruef_rabatt`:
  "Vergleichstabelle X EUR, Endpreis Y EUR (+d %)".

### Alterssprung bei der Haftpflichtkasse

Einfach Besser, Familie, schadenfrei, papierlos:

| Alter | netto | brutto |
|---|---|---|
| 59 | 74,70 € | 88,89 € |
| 60 | 43,20 € | 51,41 € |
| 65 | 43,20 € | 51,41 € |

42 % Sprung zwischen zwei benachbarten Altersjahren, durch einen
Seniorentarif, der im Formular nicht sichtbar ist. Beide Werte bestehen den
Umsatzsteuer-Quercheck (× 1,19).

→ Eine Plausibilitätsregel "mehr als X % markieren" genügt nicht. Die
Prüfung muss unterscheiden, ob eine Profiländerung oder der Markt die
Ursache ist.

### Referenzwerte (Single, 50 Jahre, 12099 Berlin, schadenfrei, keine Vorversicherung)

| Anbieter | Tarif | Preis |
|---|---|---|
| Haftpflichtkasse | Einfach Besser | 64,26 € (papierlos) / 71,40 € |
| GVO | Premium Plus | 66,00 € |
| Ammerländer | Excellent | 70,79 € |

Nützliche Quercheck-Werte für GVO Premium Plus: 73,33 € × 0,9 = 66,00 €.

---

## Technische Eigenheiten je Anbieter

**GVO** — serverseitiges HTML, am einfachsten.
- Cookiebot-Banner überdeckt alles. Immer "Alle ablehnen" klicken.
- Feld-IDs: `#geb` (Geburtsdatum), `#plz` (Postleitzahl).
- Der Text "Geburtsdatum" steht zweimal auf der Seite. Keine Textsuche.
- KORRIGIERT: Das Geburtsdatum braucht **kein** eigenes "weiter". Die
  Haushaltskacheln stehen sofort auf der Seite. Auf Schritt 1 gibt es nur
  einen "weiter" (`button.btn-next`, type=submit), der den ganzen Schritt
  abschickt.
- Der Datepicker bleibt nach dem Ausfuellen von `#geb` offen und faengt
  jeden Klick ab. Mit Escape schliessen, bis das Widget aus dem DOM ist.
- Die Kacheln sind `<label>`-Elemente im `.well`-Block. Der Block enthaelt
  zusaetzlich einen Infotext, in dem "Single", "Paar" und "Familie" als
  Fliesstext vorkommen. Reine Textsuche erzeugt dort Falschtreffer.
- Die Vergleichstabelle ist spaltenbasiert (`pt-col-smart`,
  `pt-col-premium`, `pt-col-premiumplusn`), das DOM aber zeilenbasiert.
  `following::auswählen` nach der Tarifueberschrift landet in der falschen
  Spalte. Immer ueber die Spaltenklasse waehlen und `selected` pruefen.
- Der Klick-Handler sitzt auf `.select-rate[data-rate=…]`. Die beiden
  Dropdowns loesen ein asynchrones Neurendern aus, das die Auswahl auf
  Premium zuruecksetzt. Nach dem Rendern warten und die Auswahl wiederholen.
- Die PLZ wird beim Klick auf eine Haushaltskachel geleert. Wert nach dem
  Schreiben zurueckleseng.
- `text=weiter` trifft auch "weitere Leistungen vergleichen" im inaktiven
  Reiter. `button.btn-next:visible` benutzen.
- Rate Limit: nach etwa zehn Aufrufen in fuenfzehn Minuten verweigert GVO
  die Verbindung (ERR_CONNECTION_REFUSED). Abwarten, nicht umgehen.
  Gemessen am 23.09.2026: sechs vollstaendige Erhebungen in acht Minuten
  (02:13-02:20) liefen durch, der siebte Aufruf um 02:21 wurde abgewiesen.
  Ein vollstaendiger Lauf besteht aus mehreren Aufrufen, nicht aus einem.
  Gemessen am 23.09.2026 tagsueber: acht Aufrufe zwischen 12:48 und 14:13
  mit mindestens 2,5 Minuten Abstand, keiner abgewiesen. Faustregel: hoechstens
  vier Aufrufe in einem Fenster von 15 Minuten, dazwischen 2,5 Minuten Pause.
  Fuer die Machbarkeitsstudie heisst das: GVO begrenzt den Durchsatz auf
  ungefaehr eine Erhebung je anderthalb Minuten, ueber laengere Strecken
  weniger. Fuenf Profile am Stueck gehen deshalb nicht ohne Wartezeit.
- Mehrere Schaltflächen heißen "weiter". Locator immer eindeutig machen.
- Ja/Nein sind gestaltete Elemente, keine Radiobuttons.
- "Premium" ist vorausgewählt ("Unsere Empfehlung"). Zieltarif aktiv wählen.
- Die tarifspezifische Verbraucherinformation erst **nach** der Tarifwahl
  herunterladen, sonst wird das falsche Dokument archiviert.
- Der "weiter" auf dem Reiter Risikoinformationen wechselt den Reiter **per
  Ajax**, ohne Seitenwechsel. `wait_for_load_state("networkidle")` kehrt
  deshalb sofort zurueck, waehrend der Knopf noch "lade..." anzeigt. Der
  Screenshot zeigte dann den vorigen Reiter unter dem Dateinamen des
  naechsten: ein stiller Beweisfehler, kein Programmabbruch. `warte_auf_reiter`
  wartet auf verschwundenen Spinner **und** sichtbare Ueberschrift.
- Der Reiter heisst "Antragsdetails", seine Ueberschrift lautet
  "Vertragsdaten". Auf den Reiternamen zu warten schlaegt fehl.
- Der Reiter Antragsdetails enthaelt nur Antragsart, Vertragsbeginn und
  Vertragslaufzeit, **keine persoenlichen Daten**. Er ist damit ein
  zulaessiger Abbruchpunkt. Vertragsbeginn ist ein Pflichtfeld und bleibt
  leer; der Preis steht auch ohne diese Eingabe in der Seitenleiste.
- NEU (23.09.2026): Der Dropdown Versicherungssumme (`#Deckungssumme`,
  20/50 Mio.) wirkt **nur auf die Spalte Premium**; Smart bleibt 10 Mio.,
  Premium Plus 50 Mio. Gesetzt wird `DECKUNG_ZIEL = "50 Mio."`, danach
  wird die Deckung je Spalte aus der Tabelle gelesen statt fest hinterlegt.
  Preiswirkung P1: Premium 53,00 € (20 Mio.) → 60,00 € (50 Mio.), +13 %.
  Der Delta-Vergleich zum Vorlauf schluesselt deshalb auch nach
  Deckungssumme (`Ledger.letzter_preis`).
- NEU (23.09.2026): "schadenfrei: nein" auf dem Reiter Risikoinformationen
  oeffnet zwei **Pflichtfelder, Anzahl und Schadenhoehe** der Vorschaeden.
  Der Katalog fuehrt dafuer keine Werte. Entschieden: Lauf endet dort, die
  Seitenleiste wird als Preis erfasst, Zeile `markiert` ("kein Endpreis").
  Ob die Schadenangaben den Preis weiter veraendern, ist nicht gemessen.
- Der Screenshot des Produktvergleichs entsteht vor der Tarifwahl und zeigt
  noch "Premium" als gewaehlt. Ohne einen zweiten Screenshot nach der Wahl
  sieht die Beweiskette so aus, als sei der falsche Tarif erhoben worden.

**Ammerländer** — Custom Elements (MISC-QUESTION, PRODUKT-GRUNDDATEN),
kein Shadow DOM. **Laeuft nur mit sichtbarem Browser.**
- Headless liefert keinen Preis: der Preisaufruf an
  `phv.ammerlaender-versicherung.de` scheitert am CORS-Preflight, waehrend
  derselbe Preflight per curl eine Freigabe erhaelt. Der Browser meldet
  sich als HeadlessChrome. Das Modul setzt deshalb `BRAUCHT_SICHTBAR = True`
  und run.py startet den Browser je Anbieter passend. Kein Faelschen der
  Kennung, kein Umgehen von Schutzmechanismen.
- Fragen ueber ihren `misc-question`-Block ansprechen, nicht ueber die
  Reihenfolge der Schaltflaechen. Die erste `misc-question` der Seite ist
  unsichtbar (`questionZahlweise`); auf "visible" zu warten blockiert dort.
- Abschnitt "Grunddaten" ist leer bzw. lässt sich nicht öffnen. Zusaetzlich
  blankt die App nach dem Einwilligungsklick gelegentlich komplett aus.
  Einmal neu laden und im Protokoll vermerken.
- Preis erscheint in Schritt 2 "Produktauswahl".
- GEPRUEFT (Sonde 23.09.2026): Schritt 3 "Vertragsdaten" enthaelt nur
  Vertragsbeginn (Pflichtfeld, bleibt leer) und Neu-/Aenderungsantrag,
  **keine persoenlichen Daten** und keine Laufzeitwahl. Er ist der
  Abbruchpunkt; der Endpreis wird dort aus der Seitenleiste gelesen,
  Schritt 2 steht als Quercheck in `pruef_rabatt`. P1: 70,79 € auf beiden.
- Nicht waehlbare Deckungssummen bleiben sichtbar, tragen aber die Klasse
  `blur`; die gewaehlte traegt `clicked`. Exclusiv: 30 Mio. vorbelegt,
  waehlbar 30/100 Mio. Excellent: waehlbar 50/100 Mio. Bis Lauf
  20260923_1358 stand "30, 50, 100 Mio." im Protokoll, weil nur auf
  Sichtbarkeit geprueft wurde.
- Exclusiv (nicht Zieltarif) wird kurz gewaehlt, damit Preis und Deckung
  aus der Seitenleiste kommen. Der Kachelpreis allein sagte nicht, zu
  welcher Deckung er gilt. P1: 60,62 € bei 30 Mio.
- Alter und PLZ werden erst hinter dem Abbruchpunkt gefragt. Die Zeile
  fuehrt dort leere Werte, nicht das Katalogalter.
- BEFUND (Lauf 20260923_1410, Kontrollprofil P6): "Ansprueche erhoben: ja"
  aendert den Preis **nicht** (Excellent 70,79 € wie P1) und oeffnet keine
  Zusatzfelder, nur den Hinweis "drei oder mehr Vorschaeden: kein
  Versicherungsschutz". Schadenfreiheit wirkt hier also nicht als Rabatt,
  sondern nur als Annahmegrenze. Gegenstueck: GVO -10 %, HK keine Wirkung.
- Alter wird vor dem Preis nicht gefragt: P5 (Paar, 67) kostet dasselbe wie
  P2 (Paar, 45), 85,66 €. Kein Seniorentarif sichtbar.
- Gefragt werden Ansprueche der letzten **5** Jahre. Das Modul setzt
  `SCHADENFREI_FELD = "schadenfrei_5j"`, damit die Pruefregel mit dem
  richtigen Katalogfeld vergleicht.
- Bei Exclusiv ist 50 Mio. nicht wählbar, bei Excellent schon. Nach der
  Tarifwahl Deckungssumme und Preis erneut lesen, den Kachelwert nicht
  übernehmen.
- Die Seitenleiste "Ihr gewählter Schutz / Ihre Angaben" fasst Eingaben und
  Preis zusammen. Ideales Screenshot-Ziel.
- "Vorversicherung: ja" verlangt Vorversicherer und Versicherungsscheinnummer.

**Haftpflichtkasse** — Session-Flow mit Tokens in der URL.
- Eine einzige Eingabeseite, danach eine Ergebnismatrix mit allen Tarifen.
- Netto und brutto werden getrennt ausgewiesen. Brutto = netto × 1,19.
- ERGAENZT: `angebot.beratungAuswahl` ("Was ist mir wichtig?") ist ein
  **Pflichtfeld**. Ohne Auswahl wird das Formular stillschweigend nicht
  abgeschickt. Es steuert nur das Empfehlungsetikett, nicht den Preis.
- BESTAETIGT (Lauf 20260923_1317, Kontrollprofil P6): "Vorschaeden: ja"
  kostet dasselbe wie P1, Einfach Besser 71,40 €. Schadenfreiheit hat bei
  der Haftpflichtkasse keine Preiswirkung.
- `phvAngebot.vorschaeden` ist die **Umkehrung** von `schadenfrei_3j`.
  Profil "schadenfrei: ja" bedeutet im Formular "Vorschaeden: nein".
- `angebot.papierlos` ist auf **"ja" vorbelegt**. Der Standardzustand der
  Seite enthaelt also bereits 10 % Rabatt.
- Ab Alter 60 (nicht 67) sind die anderen Haushaltsoptionen **ausgeblendet, nicht
  entfernt**. Immer auf Sichtbarkeit pruefen, sonst wird ein unsichtbares
  Element geklickt.
- Einwilligungsbanner ist Usercentrics im Shadow DOM
  (`uc-deny-all-button`), nicht Cookiebot wie bei GVO.
- NEU (23.09.2026): Ab 60 (nicht 67) fragt die Familienvariante **keine
  Selbstbeteiligung** ab. Im DOM steht trotzdem ein ausgeblendeter SB-Block
  (`sbLehrer-*`) mit denselben Beschriftungen. `waehle()` klickt deshalb nur
  sichtbare Labels; fehlt die Frage, steht "nicht gefragt" in der Zeile.
- ENTSCHIEDEN (23.09.2026): Fehlt die Katalogkategorie (P5 "Paar ohne
  Kinder" mit 67), wird ersatzweise "Familie" gemessen. Alle Zeilen
  `markiert`, keine ist Zieltarif, Hinweis nennt die Ersatzmessung. Ohne
  diese Messung waere der Seniorentarif fuer P5 nicht belegt. Ergebnis
  Lauf 20260923_1319: Einfach Besser papierlos 43,20 netto / 51,41 brutto,
  exakt der Wert der manuellen Erhebung (Alter 65).
- Papierlos-Nachlass ist ein Dropdown in der Ergebnistabelle.
- GEMESSEN (Sweep 20260923_2047, `src/sweep.py`): jedes Feld einzeln gegen
  eine Basis, Alter 25/30/45/55/59/60/65/70, jede dort angebotene
  Haushaltskategorie, 87 Aufrufe, alle Zeilen bestehen den USt-Quercheck.
  - Es gibt **zwei Altersbaender**, 25-59 und ab 60. Innerhalb eines Bandes
    sind alle Preise identisch. Seniorentarif, "nur Familie" und "keine
    Selbstbeteiligung" setzen **gemeinsam bei 60** ein. 61-64 und 66-69
    wurden nicht gemessen.
  - Einfach Besser, Basis ohne Nachlaesse: Single 71,40 €, Paar 84,49 €,
    Familie 98,77 €, ab 60 Familie 57,12 €.
  - **SEPA "ja": −10 %** in jedem Alter und Haushalt. KORRIGIERT: vorher
    stand hier und in der Hebeltabelle "keine Wirkung". SEPA ist wie
    Papierlos auf "ja" vorbelegt; der Standardzustand der Seite enthaelt
    also **zwei** Nachlaesse von je 10 %. Ob sie sich addieren, ist nicht
    gemessen (Sweep aendert immer nur ein Feld). Der Adapter setzt SEPA auf
    "nein", die Werte P1-P6 bleiben damit gueltig.
  - Papierlos "ja": −10 %. Kombinationsnachlass "ja" (Hausrat angekreuzt):
    −5 %. Vorschaeden "ja": 0 % in allen 18 Kombinationen.
  - Selbstbeteiligung 125 €: **58,31 € fuer Single, Paar und Familie
    gleich**. Die SB-Variante kennt offenbar keinen Haushaltsunterschied;
    die Ersparnis reicht deshalb von −18 % (Single) bis −41 % (Familie).
- Dokumente inklusive "Alle Dokumente (ZIP)" direkt auf der Ergebnisseite.

---

## Regeln, die nicht verhandelbar sind

1. Niemals persönliche Daten eingeben. Lauf endet vor diesen Feldern.
2. Niemals Vertragsdaten erfinden, insbesondere keine
   Versicherungsscheinnummer. Deshalb überall "Vorversicherung: nein".
   Preisfolge bei Ammerländer: +10 %. Das wird offen dokumentiert.
3. Voreingestellte Empfehlungen nie übernehmen. Zieltarif und
   Deckungssumme aktiv wählen.
4. Wenn die vorgesehene Haushaltskategorie fehlt: Zeile markieren, nicht
   ersetzen.
5. Cookie-Banner immer datensparsam beantworten ("Alle ablehnen").
6. Keine Umgehung von Bot-Schutz. Menschliches Tempo, keine parallelen
   Anfragen an denselben Anbieter.
7. `output/ergebnisse.csv` wird nur angehängt. Bestehende Zeilen bleiben
   unverändert.
7a. `pruef_status` beantwortet genau eine Frage: **Ist diese Zahl
   belastbar?** Nicht: "ist hier etwas erklärungsbedürftig?" Hat der Agent
   getan, was das Profil vorgab, und belegen die Screenshots das, ist die
   Zeile `ok` — auch wenn eine offene Methodikfrage daranhängt. Eine
   korrekte Zeile als `markiert` zu führen behauptet einen Fehler der
   Strecke, den es nicht gab, und entwertet die echten Markierungen.
   Offene Regeln gehören in `pruef_hinweis`, nicht in den Status.
7b. Umgekehrt darf ein Adapter eine Zeile selbst auf `markiert` setzen,
   wenn nur er weiss, dass die Zahl nicht belastbar ist (kein Endpreis,
   Ersatzkategorie). `pruefe()` behaelt diese Markierung und haengt seine
   Hinweise an. Beispiele: GVO P6 (Abbruch vor den Schadenfragen), HK P5
   (Familie ersatzweise gemessen).
8. Im Seitenquelltext gefundene Zugangsdaten werden weder benutzt noch
   gespeichert noch protokolliert.
9. Ein anbieterseitiges Rate Limit wird abgewartet, nicht umgangen.

---

## Offene Methodikfragen (nicht im Code entscheiden)

Diese Punkte sind Redaktionsentscheidungen und werden im Dokument als
offene Regeln ausgewiesen, nicht stillschweigend im Code festgelegt:

1. Soll der Papierlos-Nachlass in den Testpreis einfließen? Er ist 10 % wert
   und kehrt im Basisvergleich die Rangfolge um.
2. Wie wird ein Seniorenprofil behandelt? GVO hat eine eigene Kategorie,
   die Haftpflichtkasse einen Tarifsatz innerhalb desselben Tarifs.
   Die **Erfassung** ist geklaert, die **Wahl** bleibt offen: Wird bei GVO
   eine Seniorenkategorie angeboten und nicht gewaehlt, steht in der Zeile
   `seniorentarif_erkannt = "angeboten, nicht gewaehlt (Aktiv 55+)"` plus
   Hinweis mit der Groessenordnung (-12 %). Vorher stand dort "nein", was
   sich las, als habe es die Kategorie nicht gegeben, und die offene Frage
   war aus den Daten nicht mehr erkennbar. Der Agent waehlt weiterhin die
   Kategorie des Katalogs und entscheidet nicht selbst.
3. Altern die Musterkunden? Ein Profil mit festem Geburtsdatum überschreitet
   irgendwann die Altersschwelle 60 und ist dann nicht mehr mit seiner
   eigenen Historie vergleichbar.
4. **Welche Deckungssumme gilt als Vergleichsmassstab?** Die
   Testbedingungen sagen "höchste im Zieltarif". Bei Ammerländer Excellent
   sind das inzwischen 100 Mio. (82,69 €). Vergleichbar mit GVO Premium Plus
   und HK Einfach Besser ist dagegen die Stufe 50 Mio. (70,79 €).
   Umgesetzt ist derzeit `DECKUNG_ZIEL = "50 Mio."`; die verfuegbaren Stufen
   werden protokolliert und die Abweichung steht in jeder Zeile.
5. **Soll der SEPA-Nachlass der Haftpflichtkasse in den Testpreis?** Er ist
   10 % wert, auf der Seite vorbelegt und bisher nicht im Testpreis (Adapter
   setzt "nein"). Gleiche Frage wie beim Papierlos-Nachlass; zusammen waeren
   es bis zu 20 %, sofern sie sich addieren.

## Offene Ueberpruefung

**GVO 73,33 € vs. 66,00 €. Geklaert (23.09.2026).**
Lauf 20260923_0217, P1, "schadenfrei: ja": Vergleichstabelle 66,00 €,
Antragsdetails 66,00 €. Gegenprobe Lauf 20260923_1301, Kontrollprofil P6,
"schadenfrei: nein": Vergleichstabelle 73,33 €, Seitenleiste 73,33 €
(73,33 × 0,9 = 66,00). Befund: **der Rabatt haengt an der Antwort, nicht am
Weg.** Der urspruengliche Satz "die Vergleichstabelle zeigt den Rabatt nie"
ist damit widerlegt.

Einschraenkung, offen dokumentiert: P6 endet auf dem Reiter
Risikoinformationen, nicht auf Antragsdetails, weil "nein" Anzahl und Hoehe
der Vorschaeden verlangt (siehe GVO-Eigenheiten). Die P6-Zeile ist deshalb
`markiert`. Fuer die Gegenprobe genuegt das: verglichen werden Tabelle und
Seitenleiste bei identischen Antworten. P6 gehoert weiterhin nicht in die
Rangfolge.

Hinweis: P3 hat Geburtsdatum 10.11.1986 und im Katalog Alter 40, berechnet
zum Stichtag aber 39. Genau dieses Problem, im eigenen Datensatz.
Maßgeblich ist immer `Profile.alter_am(stichtag)`.

---

## Stand der Erhebung (23.09.2026, 14:15)

Alle drei Anbieter fuer P1-P6 erhoben. Gueltig ist jeweils der **letzte**
Lauf je Profil und Anbieter; aeltere Zeilen bleiben als Historie stehen.

| Profil | GVO Premium Plus | HK Einfach Besser | Ammerlaender Excellent |
|---|---|---|---|
| P1 | 66,00 € | 71,40 € | 70,79 € |
| P2 | 79,00 € | 84,49 € | 85,66 € |
| P3 | 100,00 € | 98,77 € | 93,21 € |
| P4 | 100,00 € | 98,77 € | 92,28 € |
| P5 | 73,99 € | 57,12 € markiert (Familie ersatzweise) | 85,66 € |
| P6 | 73,33 € markiert (kein Endpreis) | 71,40 € | 70,79 € |

HK ohne Papierlos-Nachlass; die Zeilen mit Nachlass stehen im Register.
GVO Premium seit Lauf 20260923_1339 bei 50 Mio. Ammerlaender-Endpreis seit
Lauf 20260923_1403 auf Schritt 3. Naechste Schritte: Machbarkeitszahlen
aus dem Register (`dauer_sekunden`, Laeufe ohne Eingriff, Fehlerursachen)
und das Dokument.

---

## Arbeitsweise

- Code und Kommentare auf Deutsch, das Dokument geht auf Deutsch raus.
- Kommentare erklären **warum**, nicht was. Besonders dort, wo ein Umweg
  auf einer Eigenheit des Rechners beruht.
- Bei einem Fehler: Traceback lesen, Locator korrigieren, erneut laufen
  lassen. Fehlerscreenshot liegt in `output/<lauf>/<profil>/<anbieter>/`.
- Fehlgeschlagene Läufe werden als Zeile mit `pruef_status = fehler`
  geschrieben, nicht verschluckt.
- Für die Machbarkeitsstudie messen: Laufzeit je Erhebung, Kosten je
  Erhebung, wie viele Läufe ohne Eingriff durchliefen, woran es scheiterte.
  Ehrliche Zahlen sind wichtiger als schöne Zahlen.
