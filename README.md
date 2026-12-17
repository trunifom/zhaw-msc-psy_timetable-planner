# Stundenplan-Planer MSc Psychologie (ZHAW)

Interaktive Streamlit-Anwendung für die modulbasierte Semesterplanung im MSc Psychologie (ZHAW) mit Fokus auf:

- robuste Excel/CSV-Imports
- geführte Studienplanung
- konfliktsichere Terminwahl
- Visualisierung über Woche und Semester
- Export als Excel und ICS

## Ziel des Tools

Die App ist eine Hilfestellung für Studierende: Sie unterstützt dabei, aus den ZHAW-Exportdaten einen
realistisch belegbaren, konfliktfreien Stundenplan zusammenzustellen, und erlaubt am Ende den Export in ein
Online-Kalender-Format (ICS), damit die gewählten Kurse direkt als Termine in den persönlichen Kalender
(z. B. Outlook, Google oder Apple Kalender) importiert werden können.
Besonders unterstützt werden:

- Modul- und Kurslogik mit Varianten/Gruppen
- Konflikterkennung mit Datumskontext
- Prüfungsprüfung gegen gewählte Termine
- transparente Rohdatenansicht

## Feature-Überblick

- Geführte Planung mit dynamischen Fragen (Abwesenheit, Tage, Halbtage, Filter)
- Auswahlmodi:
	- modulbasiert (empfohlen)
	- nach Kursname (alle Gruppen/Durchführungen zusammen, früher "kursbasiert" genannt)
	- "Alle Termine darstellen" (jede einzelne Session unabhängig von Modul-/Kursgruppierung, früher "zeilenbasiert" genannt)
- Suche in Schritt 2 (Modul-Nr, Kurs-Nr, Kursname) als Autovervollständigung statt Freitext: zeigt nur tatsächlich im Datensatz vorhandene Werte zur Auswahl an, ein Tippfehler führt so sofort sichtbar zu "keine Treffer" im Dropdown statt stillschweigend zu einer leeren Ergebnistabelle. Das allgemeine Stichwort-Suchfeld (Modulname/Dozierende/Typ gleichzeitig) bleibt bewusst echte Freitextsuche.
- Die Kursauswahl in Schritt 2 bleibt beim Ändern eines Filters vollständig erhalten (auch wenn ein gefilterter Kurs dadurch kurzzeitig aus der Tabelle verschwindet). Einzelne Kurse lassen sich ohne Suchen in der grossen Tabelle wieder abwählen: im "Modulbasiert"-Modus (empfohlen) mit einem "✕"-Button direkt neben dem jeweiligen Modul-Expander im Abschnitt "Bestandteile je gewähltem Modul"; in "Nach Kursname"/"Alle Termine darstellen" über eine einklappbare Liste "Deine aktuelle Auswahl" direkt unter der Auswahltabelle. Im "Modulbasiert"-Modus lässt sich zusätzlich jeder einzelne, automatisch übernommene Pflicht-Kursbestandteil über eine eigene "In Auswahl übernehmen"-Checkbox direkt im Bestandteile-Aufklapp-Menü abwählen, ohne das ganze Modul zu entfernen - nützlich bei Modulen mit mehreren unterschiedlich benannten Kursbestandteilen, von denen nicht alle benötigt werden.
- Die acht Filter-Widgets in Schritt 2 sitzen in einem einklappbaren Abschnitt ("🔍 Filter"), der standardmässig zu ist, solange kein Filter aktiv ist, und die Anzahl aktiver Filter direkt im Titel zeigt (z. B. "🔍 Filter (3 aktiv)"); ein "🧹 Alle Filter zurücksetzen"-Button erscheint nur, wenn mindestens ein Filter aktiv ist. Ein Hinweis direkt über der Auswahltabelle zeigt zusätzlich an, wenn ein Teil der bereits getroffenen Auswahl durch die aktuellen Filter gerade nicht sichtbar ist (bleibt trotzdem ausgewählt).
- Aktive Filter erscheinen zusätzlich als einzeln entfernbare "Chips" (z. B. "Suche Modul-Nr: ZAS1 ✕") direkt unter der Auswahltabelle - ein Filter lässt sich damit entfernen, ohne den Filter-Abschnitt überhaupt erst aufzuklappen; bei "keine Treffer" erscheinen dieselben Chips direkt neben der Warnmeldung, um die vermutlich zu enge Einschränkung sofort sichtbar zu machen.
- Schritt-3-Vorschau ("Vorschau deines Stundenplans"): Wochen chronologisch aufsteigend sortiert (aktuellste/früheste Woche oben), Prüfungseinsicht-Termine ausgeblendet (für die Semesterplanung nicht relevant), Prüfungstermine aus der eigenen Auswahl mit dickem rotem Rand markiert (eine nicht ausgewählte Prüfung bekommt einen gedämpften grauen statt einen roten Rand - rot ist reserviert für "betrifft dich"), echte Terminkonflikte (zeitliche Überschneidung zweier ausgewählter Kurse) mit dickem schwarzem Rand statt stillem Überdecken, Kachel-Kürzel (Kurs-Nr statt nur Modul-Nr, unterscheidet z. B. AKP10-1 von AKP10-2 desselben Moduls) erscheint nur auf ausgewählten Kacheln - nicht ausgewählte Kacheln bleiben schlicht hellgrau ohne Text
- **Parallele Gruppen** (z. B. "Gruppe A/B/C", "Halbklasse 1/2"): Hat ein Kursbestandteil mehrere Gruppen, sind im Aufklapp-Menü "Bestandteile je gewähltem Modul" standardmässig **alle** Gruppen angewählt und lassen sich einzeln abwählen - freiwillig, denn bei manchen Kursen wählt man die Gruppe schon bei der Einschreibung, bei anderen erfährt man sie erst am ersten Termin. Das Suffix wird mit und ohne Trennzeichen erkannt ("…/Gruppe A" und "… Digitalisierung Gruppe A"). Termine ohne Gruppenangabe neben echten Gruppen gelten als gemeinsame Termine aller Gruppen: sie sind immer dabei und erscheinen nicht als eigene Gruppe. Solange alle Gruppen angewählt sind, weisen ein Hinweis bei den Wochen-/Dashboard-Kennzahlen und eine Warnung im Export darauf hin, dass die Zahlen bzw. der Export alle Gruppen enthalten; auf den Wochenplan-Balken steht ein Gruppenkürzel (z. B. "DIG1-2 A").
- **Konflikte innerhalb eines Kurses gibt es nicht** (Kurs-Nr + Modul-Nr + Herkunft gleich, siehe Abschnitt "Konfliktlogik"): parallele Gruppen desselben Kurses dürfen gleichzeitig stattfinden, ohne einen Konflikt zu erzeugen. Konflikte mit *anderen* Kursen bleiben bestehen, auch wenn mehrere Gruppen angewählt sind.
- Konfliktanalyse-Tab, Karte **"Gruppen im Detail"**: pro Gruppe eines gewählten Kurses, ob sie frei ist oder mit welchen anderen Kursen sie kollidiert (z. B. "AKP10-1 (3x)"), plus Hinweise wie "ohne Konflikt wärst du in Gruppe B". Auch bereits abgewählte Gruppen erscheinen dort, als "Was wäre wenn"-Information.
- Der Upload meldet Zeilen, die wegen ungültiger Werte (z. B. unvollständige Uhrzeit) nicht importiert werden konnten, mit der Anzahl in der Oberfläche - nicht mehr nur im Server-Log. Eine unbrauchbare Datei (fehlende Pflichtspalten) wird als solche gemeldet und nicht als "unerwarteter Fehler".
- **Upload-Schutz:** erlaubt sind nur `.xlsx` und `.csv` bis **10 MB** (`MAX_UPLOAD_MB` in `src/app_settings.py`, zusätzlich `maxUploadSize` in `.streamlit/config.toml`; ein Test stellt sicher, dass beide Werte übereinstimmen). Die App prüft das selbst, bevor die Datei geöffnet wird (`data_loader.validate_upload`): Grösse, Dateityp passend zum Inhalt, leere Dateien sowie Zip-Bomben (zu viele Einträge, extreme Kompression, riesige entpackte Grösse). Ältere `.xls`-Dateien werden mit einem Hinweis abgelehnt (in Excel als `.xlsx` speichern); die dafür nötige Bibliothek gehört nicht zum Projekt. Zusätzlich gelten höchstens `MAX_UPLOAD_ROWS` (5000) Datenzeilen. CSV-Dateien werden so gelesen, wie Excel sie in der Schweiz speichert (UTF-8, UTF-16 oder Windows-1252; Trennzeichen `;`, Tab oder `,`). Steuerzeichen im Dateiinhalt werden entfernt; Text, der mit `=` beginnt, landet im Excel-Export nie als Formel, und Zeilenumbrüche im Text können keine zusätzlichen Zeilen in die ICS-Datei einschleusen. Eine abgelehnte Datei bleibt nie halb geladen: die vorherige Datei wird verworfen und die Fehlermeldung bleibt sichtbar, ohne dass die Datei bei jedem Klick erneut gelesen wird. Fehlermeldungen erscheinen in der gewählten Sprache. (Die Meldungen des Browsers selbst bei zu grossen Dateien oder `.xls` sind von Streamlit und englisch.)
- **Export-Reiter** (neben "Konfliktanalyse"): Der Reiter beginnt mit einer Statuszeile - entweder "Alles bereit" oder konkrete Hinweise (Überschneidungen, noch offene Gruppen, Termine ohne Datum) - und gliedert die Downloads danach, **was man damit tun will** (das Format steht nur in Klammern): **In den Kalender (Outlook, Google, Apple)** mit der Kalenderdatei (ICS, mit Anzahl der Einträge) und der ausklappbaren Anleitung "So kommt der Plan in deinen Kalender" (am besten in einen neuen Kalender importieren, bei Änderungen zuerst den alten löschen); **Als Tabelle (Excel)**; **Zusammenfassung zum Lesen und Ausdrucken (PDF)**. Zuunterst, eingeklappt, die Übersicht aller gewählten Module und Kurse. Dateinamen tragen das Semester (z. B. `ZHAW_Stundenplan_FS27.pdf`). Am Ende der Geführten Planung führt der Knopf **"Weiter zum Export"** (sobald etwas gewählt ist) direkt in den Export-Reiter. Es gibt kein Bestätigungs-Häkchen; ohne ausgewählte Module erscheint nur ein Hinweis (nie der Export des gesamten Kurskatalogs). Ausserhalb von Deutsch weist ein Hinweis darauf hin, dass Kalendereinträge und PDF deutsch bleiben (wie die ZHAW-Kursliste). Die **PDF-Zusammenfassung** (Module/Kurse, Prüfungstermine, typische Woche, Überschneidungen, alle Termine nach Kalenderwoche; `src/plan_document.py`) ist sichtbar und lässt sich über `SHOW_PLAN_DOCUMENT_EXPORT` wieder ausblenden. Schlägt ein Format fehl (z. B. das PDF), zeigt die App nur für dieses Format eine Fehlermeldung; die anderen Downloads bleiben nutzbar.
- **Grosse Module (ab 5 Kursen, z. B. A11)** starten ohne vorgewählte Kurse: man hakt nur die Kurse an, die man besucht - Vorschau und Konfliktanalyse enthalten dadurch nur diese. Kleinere Module starten wie bisher mit allen Kursen.
- **Schnellstart-Karte** (oben): ein Einleitungssatz, die drei Schritte, Dauer/Voraussetzung in einer Zeile und der Hinweis "ersetzt keine Kursanmeldung"; Details zur Kursliste hinter einem "ℹ️ Hilfe"-Button. Die Karte klappt sich nach dem ersten Upload von selbst zu (ausklappbar bleibt sie).
- Die Auswahltabellen in Schritt 2 zeigen nur noch die für Studierende relevanten Spalten (Modulgruppe, Kurse, Termine, Prüfungen, Zeitraum); der interne "Modul-Key" ist ausgeblendet, die Spalte "Quelle" erscheint nur, wenn eine Zusatzliste hochgeladen wurde.
- "Quelle"-Spalte in allen Übersichtstabellen zeigt für jede Zeile eindeutig "BSc" oder "MSc" (nie eine leere Zelle)
- Konfliktanalyse mit:
	- Paar-Zusammenfassung
	- Detailansicht nach Datum und Uhrzeit
	- Überlappungsminuten und Prozentwerten
- **Anwesenheits-Ampel** (🚦, sichtbar im Dashboard und im Konfliktanalyse-Tab): zeigt pro Kurs, wie viel Prozent der Termine mit der aktuellen Auswahl und den Abwesenheits-Regeln realistisch besuchbar sind (rot/orange/grün). Ist die offizielle Mindestanforderung eines Kurses in den Quelldaten bekannt (Spalte "Anwesenheitspflicht"), wird exakt dagegen geprüft; fehlt sie - der heutige Regelfall - dient die ZHAW-übliche Orientierung (mind. 50 %, teils 80 % oder 100 %) als Näherung. Die Ampel berücksichtigt sowohl erkannte Terminkollisionen als auch aktive Abwesenheits-Regeln, keine offizielle Anwesenheitskontrolle.
- Design-System (durchgängig auf allen Tabs plus Sidebar; Light/Dark-Umschalter bei Bedarf in den Einstellungen aktivierbar):
	- einheitliche Karten-Sektionen (Icon + Titel + Trennlinie) statt reiner Whitespace-Trennung
	- **Pilot-Feedback-Runde 2026-12** (Upload im Hauptbereich, Auswahl-Zusammenfassung, Konflikt-Karte unter der Vorschau, einheitliche Modul-Bestandteile, Tagesansicht im Wochenplan, chronologischer Excel-Export, strukturierte Hilfetexte): siehe [docs/KONZEPT-pilot-feedback-ueberarbeitung.md](docs/KONZEPT-pilot-feedback-ueberarbeitung.md)
	- konsistente Semantikfarben (Erfolg/Warnung/Kritisch/Info) über die ganze App, sowohl als Badges/Zeilenfärbung in Tabellen als auch in Charts
	- Tabellen mit typisierten Spalten (`st.column_config`): formatierte Datum-/Zeit-/Zahlenspalten statt Rohstrings, Status-Spalten farbcodiert, Überlappungs-/Risikowerte als sequenzieller Rot-Verlauf (abhängigkeitsfrei implementiert, siehe Troubleshooting)
	- **ZHAW Corporate Design**: Titel/Akzentfarbe (aktiver Tab, Steuerelemente) und die Standard-Diagrammpalette nutzen offizielle ZHAW-CI-Farben statt generischer Plotly-/UI-Töne, Schriftfamilie orientiert sich an der ZHAW-Hausschrift (Helvetica-Neue-Fallback-Stack, lizenzbedingt keine echte Einbindung möglich). Details und die Gründe hinter der konkreten Farbauswahl siehe die Kommentare über `THEME_TOKENS`/`CHART_PALETTES_LIGHT`/`CHART_PALETTES_DARK` in `src/ui_theme.py`
	- Wochenplan-Tab als Tabelle statt Fliesstext (Datum/Zeit/Modul/Typ/Raum/Dozierende/Grund je Wochentag)
- Darstellung (bewusst auf wenige, aussagekräftige Ansichten reduziert):
	- **Wochenplan-Tab:** klassischer Stundenplan als Raster (Wochentage als Spalten, Uhrzeit von oben nach unten). Überlappende Termine stehen nebeneinander statt übereinander, Prüfungen sind schraffiert, gesperrte Halbtage aus den Abwesenheits-Regeln erscheinen als graue Flächen. Eine Wochenauswahl zeigt eine konkrete Kalenderwoche (Vorgabe: die dichteste) oder alle Wochen übereinander; das Kamera-Symbol des Plans speichert ihn als Bild zum Ausdrucken. Darüber eine "auf einen Blick"-Zeile (Termine, Stunden, dichtester Tag).
	- **Dashboard-Tab:** "Auf einen Blick" (Kurse, Termine, Prüfungen, Konflikte plus eine Aussage zu Konflikten und dem Wochenmittel), Anwesenheits-Ampel, Prüfungen als eigene Karte, Wochentagsverteilung in einer Farbe mit Hinweis auf den dichtesten Tag und die Semesterübersicht als Wochen-Heatmap oder Liste. Die Abwesenheits-Karte erscheint nur, wenn Regeln aktiv sind.
	- **Konfliktanalyse-Tab:** "Konflikte im Klartext" (ein Satz je Kurspaar mit Beispieldaten), danach die Karte "Gruppen im Detail"; die technische Tabelle aller Konflikt-Termine ist eingeklappt und enthält keine Prozentspalten mehr.
	- Entfernt gegenüber früheren Versionen: Überlappungs-Balken- und -Kreisdiagramme, Punktewolke und Tageslast-Diagramm, die pro-Diagramm-Einstellungen (Palette, Wochentagsfilter) und die Kennzahlen-Tabellen mit Überlappungsminuten. Grund: sie beantworteten keine Entscheidung, die Studierende treffen müssen.
	- einheitlicher, theme-abhängiger Chart-Hintergrund und -Schriftfamilie (folgt Light/Dark), Standardpalette mit 12 unterscheidbaren Farben
	- Legenden-/Farbgruppen-Beschriftungen in allen Diagrammen auf 28 Zeichen gekürzt (mit "…"); der volle Name bleibt per Hover-Tooltip sichtbar. Auf Diagrammen stehen kurze Modul-/Kurs-Nr-Kürzel (bei Gruppen mit Gruppenkürzel, z. B. "DIG1-2 A")
	- **Typografie und Hilfe:** eine Schriftfamilie und eine feste Grössenskala für die ganze App (siehe CSS-Block "Typography scale" in `_inject_design_system_css()`, `src/ui_theme.py`); lange Erklärtexte stehen hinter einem "ℹ️ Hilfe"-Button (`_help_popover()`), darüber steht nur eine kurze Zeile.
- Übersichtlichkeit für Einsteiger:innen: positiv formulierte Erfolgsmeldung bei konfliktfreier Auswahl ("Keine Zeitkonflikte in deiner Auswahl - alles passt zusammen!"), sichtbarer Hinweis wenn eine Grafik/Tabelle aus Platzgründen nur einen Ausschnitt zeigt (z. B. "Zeigt die 8 grössten von X Konflikten"), Dashboard zeigt bei Abwesenheitskonflikten nur den Status der aktuellen Auswahl und verweist für die volle Aufschlüsselung auf den Konfliktanalyse-Tab statt dieselbe Tabelle doppelt anzuzeigen
- Export:
	- XLSX
	- PDF-Zusammenfassung (`src/plan_document.py` auf dem eigenen Mini-PDF-Writer `src/pdf_writer.py`, ohne zusätzliche Abhängigkeit; abschaltbar über `SHOW_PLAN_DOCUMENT_EXPORT`)
	- ICS (alle aktuell ausgewählten Termine, chronologisch sortiert):
		- Titel bleibt schlank, nur Prüfungen (⚠), Termine ohne Datum (⚠) und noch nicht gewählte Gruppen (Gruppe offen) werden markiert
		- Beschreibung mit Dozent:in, Modul-/Kurs-Nr, Modulart, ECTS, Anwesenheitspflicht; Umlaute bleiben erhalten, Sonderzeichen und Zeilenumbrüche aus der Kursliste können die Datei nicht verfälschen
		- Ort (`LOCATION`) nur, wenn ein Raum bekannt ist
		- Prüfungen: 2 Erinnerungen (1 Tag + 2 Std. vorher), reguläre Termine ohne zusätzliche Erinnerung (nutzt den Kalender-Standard)
		- Kategorien "ZHAW Unterricht" / "ZHAW Prüfung" plus Kursnummer: Outlook übernimmt keine Farben aus einer ICS-Datei, lässt aber pro Kategorie eine Farbe wählen (Rechtsklick → Kategorisieren); die Export-Anleitung erklärt das
		- `COLOR` (RFC 7986) pro Kurs (Prüfungen rot) für Kalender-Apps, die es auswerten; andere ignorieren es folgenlos. Kalenderfarbe (ZHAW-Blau) und Kalendername tragen das Semester, z. B. "ZHAW Stundenplan FS27"
		- Status "Vorläufig" für Unsicheres (Gruppe noch offen, Prüfung mit mehreren Zeitfenstern, kein Datum), sonst "Bestätigt"
		- Hinweis: Outlook liest nur die erste Erinnerung eines Termins; bei Prüfungen steht deshalb "1 Tag vorher" zuerst
		- Termine ohne erkennbares Datum werden als ganztägiger, nicht-blockierender Platzhalter markiert statt stillschweigend zu fehlen
		- stabile UIDs (inkl. Gruppe): erneuter Export derselben Auswahl aktualisiert bestehende Kalendereinträge statt Duplikate zu erzeugen
		- Termine mit noch offener Gruppe sind "Frei" (nicht blockierend), damit der Kalender keine Phantom-Belegung zeigt
- Mehrsprachigkeit (de/en/fr) über zentrale i18n-Keys
- Umfrage-Tab am rechten Bildschirmrand mit Link und QR-Code; der bisherige E-Mail-/Bug-Tab kann in den Einstellungen wieder aktiviert werden.

## Architektur

`src/app.py` ist nur noch der schlanke Einstiegspunkt (Seiten-Setup, Theme-/Sprach-Bootstrap, Sidebar, Kopfzeile und das Tab-Layout in `main()`). Die Oberfläche steckt in kleinen Modulen, die in Schichten geordnet sind - ein Modul importiert nur Module einer tieferen Schicht (`tests/test_module_layers.py` prüft das):

| Schicht | Module |
|---|---|
| Backend ohne Streamlit | [models.py](src/models.py) (Domänenmodell), [data_loader.py](src/data_loader.py) (Import/Bereinigung), [scheduler.py](src/scheduler.py) (Konfliktlogik), [course_logic.py](src/course_logic.py) (Kursvarianten, Gruppen, Semestergrenzen, Prüfungsmarkierung, Wochentag-Spuren), [export.py](src/export.py) (Excel/ICS), [plan_document.py](src/plan_document.py) + [pdf_writer.py](src/pdf_writer.py) (PDF-Planübersicht) |
| Texte, Design, Zustand | [i18n.py](src/i18n.py) + [ui_text.py](src/ui_text.py) (`t()`/`c()`), [language_state.py](src/language_state.py) (Sprachwechsel übersetzt die gespeicherten Auswahlen), [ui_theme.py](src/ui_theme.py) (Design-Tokens, Diagrammpaletten, CSS), [app_settings.py](src/app_settings.py) (Schalter), [app_state.py](src/app_state.py) (Session-Initialisierung), [logging_setup.py](src/logging_setup.py) |
| UI-Bausteine | [ui_components.py](src/ui_components.py) (`card`, `badge`, Feedback-/Umfrage-Tab), [table_styles.py](src/table_styles.py), [ui_labels.py](src/ui_labels.py), [group_logic.py](src/group_logic.py), [filters.py](src/filters.py), [selection_widgets.py](src/selection_widgets.py), [absence.py](src/absence.py), [charts.py](src/charts.py), [conflict_summary.py](src/conflict_summary.py) |
| Abschnitte / Tabs | [upload_section.py](src/upload_section.py), [guided_planning.py](src/guided_planning.py) (+ [guided_review.py](src/guided_review.py)), [tab_dashboard.py](src/tab_dashboard.py), [tab_timetable.py](src/tab_timetable.py), [tab_conflicts.py](src/tab_conflicts.py), [export_tab.py](src/export_tab.py), [tab_raw_data.py](src/tab_raw_data.py) |
| Einstieg | [app.py](src/app.py) |

Wer eine Funktion sucht, die früher in `src/app.py` stand: die Namen sind unverändert geblieben (`grep -rn "def _semester_grid_figure" src/` findet sie in `charts.py`). Ältere Dokumente verweisen teils noch mit Zeilennummern auf `app.py`; das sind historische Angaben.

- i18n-Konventionen: [docs/i18n-README.md](docs/i18n-README.md)
- Test-Suite im Detail: [docs/TESTING-README.md](docs/TESTING-README.md)

## Schnellstart

Für die zeitlich begrenzte Unterstützung der veröffentlichten App siehe
[zeitgesteuerter Streamlit-Besuch](docs/STREAMLIT-WAKE-README.md).

### 1. Environment vorbereiten

Variante A: Conda mit environment.yaml

```bash
conda env create -f environment.yaml
conda activate zhaw_planner_env
```

Variante B: vorhandenes Python-Environment

```bash
pip install -r requirements.txt
```

### 2. App starten

Im Repository-Root ausführen:

```bash
streamlit run src/app.py
```

## Bedienung (empfohlener Ablauf)

1. Kursliste (XLSX oder CSV, höchstens 10 MB) in der Karte **"Schritt 1: Kursliste hochladen"** direkt unter dem Titel hineinziehen oder auswählen
2. Im Tab "Geführte Planung" Verfügbarkeit angeben (2a, optional) und Module/Kurse wählen (2b) - eine Zusammenfassung ("N Module übernommen · M Termine · X ECTS") bestätigt die Auswahl
3. Unter "Schritt 3" die Vorschau prüfen; direkt darunter steht der Konfliktstatus (Details im Tab "Konfliktanalyse", die Tableiste bleibt beim Scrollen sichtbar)
4. Im Tab "Dashboard" Semesterüberblick, im Tab "Wochenplan" die Verteilung pro Tag prüfen
5. Im Reiter "Export" die Übersicht prüfen und als ICS (Outlook-Kalender) oder XLSX herunterladen (die Excel-Datei ist chronologisch sortiert, mit echten Datums-/Zeitwerten; zweites Blatt "Nach Modul")

Die drei Auswahltabellen in Schritt 2 (Modulbasiert/Nach Kursname/"Alle Termine darstellen") nutzen eine native Zeilenauswahl (`st.dataframe` mit `on_select`/`selection_mode`, seit Streamlit 1.35) statt der früheren Checkbox-Spalte, deren Klick-Erkennung per Playwright als zuverlässig defekt bestätigt war (siehe docs/TESTING-README.md für die Vorgeschichte dieses Wechsels). Die neue Zeilenauswahl ist deutlich zuverlässiger, aber nicht hundertprozentig frei von demselben Grundproblem: ein Klick direkt nach dem Ändern eines Filters kann in seltenen Fällen (per Playwright reproduziert) für genau diesen einen Rerun eine veraltete Auswahl melden und dadurch verloren gehen - ein Hinweis unter der Tabelle ("Prüfe nach dem Anklicken kurz die Zahl ... Aktuell ausgewählt") macht das sichtbar, statt dass es unbemerkt bleibt.

Zusätzliche Einstellungen (die Sidebar erscheint nur noch, wenn Umschalter oder Export-Platzierung "sidebar" aktiviert sind) bzw. im Dashboard:

- **Design und Sprache:** Die Umschalter sind für die Testrunde ausgeblendet und lassen sich in [src/app_settings.py](src/app_settings.py) wieder aktivieren. Das Startdesign ist immer das helle Design (`DEFAULT_THEME = "light"`, unabhängig von der Browser-Einstellung).
- Im Dashboard-Tab hat jedes Diagramm ein einklappbares "🎨 Diagramm-Einstellungen"-Panel: Farbpalette bzw. Farbskala wählen, einzelne Wochentage aus-/einblenden, und je nach Chart zusätzlich Farbmodus oder Ansicht umschalten. Die native Plotly-Werkzeugleiste über jedem Diagramm erlaubt zusätzlich Zoomen, Verschieben und PNG-Export

## Zusatzmodule für Passerellen-Studierende

Für Studierende, die laut individuellem Studienplan zusätzliche Module aus einem anderen Studiengang/einer anderen Hochschule belegen müssen (z. B. Passerelle: zusätzliche Bachelor-Module), gibt es in der Upload-Karte (Hauptbereich) einen eingeklappten Bereich **"🌉 Zusatzmodule Passerelle (optional)"** mit einem zweiten Datei-Upload. Die dort hochgeladene Liste wird automatisch mit der Hauptplanung zu einer gemeinsamen, konfliktgeprüften Liste zusammengeführt:

- Module aus der Zusatzliste sind in allen Tabellen (geführte Planung, Rohdaten, Wochenplan, Konfliktanalyse) an der Spalte "Quelle" erkennbar - diese zeigt für jede Zeile eindeutig "BSc" (Zusatzliste) oder "MSc" (Hauptliste), nicht nur für Zusatzmodule eine Markierung und sonst eine leere Zelle.
- Kollisionen zwischen einem Hauptmodul und einem Zusatzmodul werden genau wie Kollisionen innerhalb der Hauptliste erkannt - es gibt keinen separaten Prüfpfad.
- Fehlt in der hochgeladenen Zusatzliste eine Wochentag-Spalte (nur Datum vorhanden, wie bei manchen Bachelor-Exporten), wird der Wochentag automatisch aus dem Datum abgeleitet.
- Bietet eine Zeitperiode mehrere parallele Angebote mit unterschiedlichen Dozierenden, ohne dass die Zuteilung (z. B. Halbklasse) im Export schon erkennbar ist, werden alle Angebote vorerst übernommen und mit einem Hinweis im Abschnitt "Bestandteile je gewähltem Modul" der geführten Planung sichtbar markiert, statt die Mehrdeutigkeit stillschweigend zu verstecken.
- Wird nur die Zusatzliste wieder entfernt, bleibt die Hauptplanung unverändert bestehen; wird die Hauptdatei entfernt, wird die gesamte Planung (inkl. Zusatzmodule) zurückgesetzt.
- In Schritt 2 der geführten Planung erscheint (nur wenn eine Zusatzliste hochgeladen wurde) ein zusätzlicher Bachelor-/Master-Filter "Alle Kurse"/"Nur Bachelorkurse (Zusatzmodule)"/"Nur Masterkurse".
- Das Dashboard zeigt (ebenfalls nur bei vorhandener Zusatzliste) eine zusätzliche Kennzahl "Zusatzmodule ausgewählt".
- Export: die ICS-Beschreibung bekommt eine Zeile "Zusatzmodul (Passerelle)"; die Excel-Datei eine Spalte "Quelle" ("Hauptliste"/"Zusatzmodul").
- **Kritische Ersttermin-Konflikte** (🎓, nur bei hochgeladener Zusatzliste): Bachelor- und Mastermodule überschneiden sich bei Passerelle-Studierenden besonders oft - ein Konflikt ausgerechnet im 1. oder 2. Termin eines Kurses ist aber deutlich riskanter als später, weil dort meist einmalige Informationen zu Leistungsnachweisen, Prüfungsmodalitäten, Gruppenbildung, Ablauf und Literatur vermittelt werden. Das Dashboard zeigt dazu einen kurzen Hinweis/Zähler, die volle Detailtabelle (Datum, beide Kurse, welche Seite betroffen ist) steht im Konfliktanalyse-Tab. Erkennt sowohl Bachelor↔Master- als auch Bachelor↔Bachelor-Konflikte; reine Master↔Master-Konflikte gehören zur normalen Konfliktanalyse und werden hier nicht separat aufgeführt. Die Erkennungslogik (`find_critical_first_session_conflicts()` in `src/scheduler.py`) ist - anders als das meiste in `src/app.py` - vollständig mit pytest automatisiert getestet, siehe [docs/TESTING-README.md](docs/TESTING-README.md).
  - An beiden Stellen (Dashboard und Konfliktanalyse-Tab) gibt es zusätzlich ein einklappbares **"ℹ️ Warum ist das wichtig - und was tun?"**-Feld mit ausführlichem Hintergrund (was typischerweise in der 1./2. Sitzung vermittelt wird: Leistungsnachweise, Prüfungsmodalitäten, Gruppenbildung, Ablauf, Literaturliste) und konkreten Handlungsempfehlungen bei einem gefundenen Konflikt (Dozierende beider Kurse frühzeitig kontaktieren, Kommiliton:innen um Unterlagen bitten, nach Aufzeichnung/Ausweichtermin fragen, die Liste schon bei der Kurswahl in Schritt 2 berücksichtigen). Derselbe Text an beiden Stellen (`passerelle_critical.*`-Keys in `src/i18n.py`, nicht unter `dashboard.*`/`conflicts.*` verschachtelt) - eine Quelle, keine Drift zwischen Dashboard und Konfliktanalyse-Tab. In allen drei Sprachen (de/en/fr) vorhanden.

**Vorbereitet, aktuell deaktiviert:** Von den insgesamt sehr vielen Bachelor-Kursen dürfen Passerelle-Studierende laut ZHAW künftig nur einen kleinen, offiziell festgelegten Teil wählen - diese Liste existiert heute noch nicht. Damit sie später nicht mehr komplett neu entworfen werden muss, gibt es bereits eine Vorfilter-Funktion in `src/data_loader.py` (`load_zusatzmodule_allowlist()`/`_filter_zusatzmodule_by_allowlist()`), die Zeilen der Zusatzliste anhand einer Modul-Nr/Kurs-Nr-Liste aus einer JSON-Settingdatei im Ordner `settings/` ein- bzw. ausblendet. Das Feature ist über die Konstante `ZUSATZMODULE_ALLOWLIST_ENABLED` (Default `False`) komplett abschaltbar und hat in diesem Zustand keinerlei Wirkung; `settings/zusatzmodule_allowlist.json` enthält aktuell nur eine fiktive Platzhalterliste als Struktur-Beispiel. Sobald die offizielle ZHAW-Liste vorliegt, genügt es, die echten Modul-/Kurs-Nummern in diese Datei einzutragen und das Flag umzuschalten.

## Feedback geben

Am rechten Bildschirmrand öffnet **📋 Umfrage** ein Panel mit einem Button
zum Feedback-Formular und einem QR-Code für das Handy. Beides verwendet
`SURVEY_URL` aus [src/app_settings.py](src/app_settings.py); der QR-Code
wird lokal erzeugt. Die Umfrage soll nach dem Ausprobieren des Tools
ausgefüllt werden.

Darunter sitzt der rote Tab „⚠ Fehler melden“ (E-Mail-Link und QR-Code,
Schalter `SHOW_FEEDBACK_WIDGET`). Stürzt die App ab, weist ein kurzer
Hinweis über der Fehlermeldung auf diesen Tab hin. Der
Umfrage-Tab lässt sich über `SHOW_SURVEY_WIDGET` ausblenden. Alle
Sichtbarkeitsschalter sind in [docs/SETTINGS-README.md](docs/SETTINGS-README.md)
beschrieben.

## Dateninput und Annahmen

Die Importlogik ist tolerant gegenüber Header-Varianten und Metadatenzeilen. Zentral sind u. a.:

- Wochentag
- Startzeit
- Endzeit
- Modulname
- optional Datum, Modul-Nr, Kurs-Nr, Prüfungsflag

Hinweis:

- Wenn Datum vorhanden ist, werden Konflikte datumsgenau berechnet.
- Ohne Datum erfolgt Konfliktprüfung auf Wochentag+Zeit.
- Fehlt die Wochentag-Spalte komplett, aber ein Datum ist vorhanden, wird der Wochentag automatisch daraus abgeleitet (nicht nur für Zusatzmodule relevant, siehe oben - hilft jedem Export ohne eigene Wochentag-Spalte).

## Konfliktlogik (wichtig)

In [src/scheduler.py](src/scheduler.py) gilt:

- Konflikte nur bei Zeitüberlappung
- bei vorhandenen Datumswerten nur innerhalb desselben Datums
- exakte Duplikatzeilen werden unterdrückt
- Zeilen **desselben Kurses** (gleiche Kurs-Nr, Modul-Nr und Herkunft Haupt-/Zusatzliste, `scheduler.is_same_course()`) konkurrieren nie miteinander - z. B. parallele Gruppen A/B. Ohne Kurs-Nr lässt sich das nicht beurteilen, dann entscheidet nur die Zeit. Eine Prüfung und ein normaler Termin desselben Kurses gelten nicht als "derselbe Kurs" (Überschneidung wäre eine Datenauffälligkeit). Dieselbe Regel gilt in den lokalen Überlappungsberechnungen der App (Tabellen/Diagramme).

Dadurch werden künstliche Mehrfachkonflikte über verschiedene Wochen minimiert.

## Internationalisierung (i18n)

Alle sichtbaren UI-Texte und Tabellenlabels laufen über Keys in [src/i18n.py](src/i18n.py).

- UI-Text: `t("...")`
- Spaltenlabels: `c("...")` -> `col.*`

Details und Regeln siehe [docs/i18n-README.md](docs/i18n-README.md).

## Fehlerbehandlung und Logging

Zwei getrennte Kanäle, mit Absicht unterschiedlich:

- **UI-Meldungen** (`st.error`/`st.warning`/`st.info`/`st.toast`): kurz, auf Deutsch/Englisch/Französisch übersetzt, für Studierende gedacht. Technische Pydantic-Fehler werden dabei automatisch zu lesbaren "Feld: Meldung"-Zeilen zusammengefasst statt als rohe mehrzeilige Fehlerdumps angezeigt zu werden.
- **Server-seitiges Logging** (Python `logging`, über `src/logging_setup.py`; genutzt in `src/app.py`, `src/data_loader.py`, `src/export.py`, `src/i18n.py`, `src/upload_section.py`, `src/export_tab.py`): ausführlicher, mit Zeitstempel, Modulname und bei unerwarteten Fehlern vollständigem Traceback. **Erscheint nicht in der Streamlit-Oberfläche**, sondern ausschliesslich im Terminal, in dem `streamlit run src/app.py` läuft (bzw. im Log der Deployment-Umgebung).

Wenn eine Nutzer:in eine Fehlermeldung meldet, steht die kurze Version in der UI – die Details für die Diagnose stehen im Terminal-Log. Log-Level: `INFO` (normaler Ablauf, z. B. welches Excel-Sheet erkannt wurde), `WARNING` (erwartete Datenprobleme, z. B. eine Zeile ohne gültiges Datum), `ERROR`/Traceback (unerwartete Fehler).

## Tests und Checks

Syntaxcheck:

```bash
python -m py_compile src/*.py
```

pytest:

```bash
pytest -q
```

3 847 Tests über 44 Dateien (Laufzeit je nach Rechner 5 bis 10 Minuten). Sie decken ab: Datenmodell, Scheduler, Export (ICS, Excel, PDF), Upload-Prüfung, Konsistenz der de/en/fr-Übersetzungen, Zusatzmodule (Passerelle) mit realistisch grossen Testdaten, den geführten Planungsablauf per Streamlit-AppTest sowie **jedes Oberflächen-Modul einzeln** (`absence`, `charts`, `conflict_summary`, `filters`, `group_logic`, `guided_planning`, `selection_widgets`, `tab_*`, `ui_*` u. a.). Dazu kommen Architekturtests (`tests/test_module_layers.py`: Schichten, keine Importzyklen, `app.py` unter 700 Zeilen) und ein statischer Check (`ruff --select F`). Für jeden real gefundenen Fehler gibt es einen Regressionstest. Details, was welche Datei abdeckt und was bewusst nicht getestet ist: [docs/TESTING-README.md](docs/TESTING-README.md).

## Testdaten

Es gibt zwei getrennte Ordner für Testdaten:

- [tests/fixtures/vorlesungsverzeichnis_fiktiv.xlsx](tests/fixtures/vorlesungsverzeichnis_fiktiv.xlsx): ein vollständig **fiktiver** Beispieldatensatz (erfundene Module, Kursnummern und Dozierendennamen) mit derselben Struktur wie ein echter ZHAW-Export (Titel-/Hinweiszeilen über der echten Kopfzeile, `N.N.`-Platzhalter, Mehrfachdozierende mit „&", wöchentlich wechselnde Zeiten, PRÜFUNG-Zeilen). Plus [tests/fixtures/edge_cases_fiktiv.csv](tests/fixtures/edge_cases_fiktiv.csv) für Grenzfälle (alternative Spaltennamen, gemischte Datumsformate, fehlendes Datum) und [tests/fixtures/vorlesungsverzeichnis_passerelle_fiktiv.xlsx](tests/fixtures/vorlesungsverzeichnis_passerelle_fiktiv.xlsx) für die Zusatzmodul-/Passerellen-Funktion (fiktiver Bachelor-Katalog ohne Wochentag-Spalte, inkl. zweier Parallelgruppen-Muster).
- Zusätzlich sechs **umfangreiche, realitätsnahe Testdaten** speziell für die Zusatzmodul-/Passerellen-Funktion, erzeugt durch [tests/fixtures/generate_fictional_fixtures.py](tests/fixtures/generate_fictional_fixtures.py):
	- [vorlesungsverzeichnis_bsc_vollstaendig_fiktiv.xlsx](tests/fixtures/vorlesungsverzeichnis_bsc_vollstaendig_fiktiv.xlsx) / [vorlesungsverzeichnis_msc_vollstaendig_fiktiv.xlsx](tests/fixtures/vorlesungsverzeichnis_msc_vollstaendig_fiktiv.xlsx): **vollständig fiktionalisierte** Nachbildungen der echten Bachelor- (1182 Zeilen) bzw. Master-Vorlesungsverzeichnisse (343 Zeilen) in Originalgrösse - jede Lehrperson, Modul-/Kurs-Nr. und jeder Kurstitel ist erfunden (deterministisches Mapping, siehe Skript-Docstring), Datum/Zeit/Modulart/Semester bleiben unverändert, da das keine personenbezogenen Daten sind und genau diese Vielfalt/Grösse der Zweck dieser Fixtures ist.
	- [vorlesungsverzeichnis_konflikt_hauptliste_fiktiv.xlsx](tests/fixtures/vorlesungsverzeichnis_konflikt_hauptliste_fiktiv.xlsx) + `..._zusatzliste_fiktiv.xlsx`: von Hand erstelltes Mini-Szenario mit einer garantierten Zeitüberschneidung zwischen einem Haupt- und einem Zusatzmodul (plus einem garantiert nicht überschneidenden Paar), um die Konflikterkennung end-to-end zu testen.
	- [vorlesungsverzeichnis_modulnr_kollision_hauptliste_fiktiv.xlsx](tests/fixtures/vorlesungsverzeichnis_modulnr_kollision_hauptliste_fiktiv.xlsx) + `..._zusatzliste_fiktiv.xlsx`: von Hand erstelltes Mini-Szenario, bei dem Haupt- und Zusatzliste zufällig dieselbe Modul-Nr. verwenden (siehe Konzeptdokument Abschnitt 8, Risiko 2).

  Alle Fixtures werden von den pytest-Tests verwendet und können auch manuell im Streamlit-Upload zum Ausprobieren genutzt werden. Dieser Ordner wird eingecheckt - die generierten Dateien enthalten keinerlei echte Personen- oder Curriculumsdaten (siehe das Generator-Skript für die Fiktionalisierungsregeln und wie das verifiziert wurde).
- `data/real/`: Ablageort für deine **echte** Excelliste zum lokalen Testen. Dieser Ordner ist per eigenem `.gitignore` vollständig von Git ausgeschlossen (nur `.gitkeep`/`.gitignore` selbst werden getrackt) und landet nie im Repository. `generate_fictional_fixtures.py` liest optional daraus, um die beiden "vollstaendig"-Fixtures bei Bedarf neu zu generieren.

Details zu Testdatenpolitik und wie man neue Testdaten ergänzt: [docs/TESTING-README.md](docs/TESTING-README.md#test-data).

## Projektstruktur

```text
zhaw-msc-psy_timetable-planner/
├── .streamlit/
│   └── config.toml        (primaryColor fuer native Streamlit-Widgets, siehe Troubleshooting)
├── data/
│   └── real/              (git-ignoriert, fuer deine echte Excelliste)
├── docs/
│   ├── i18n-README.md
│   └── TESTING-README.md
├── src/
│   ├── app.py             (Einstiegspunkt: Seiten-Setup, Sidebar, Tab-Layout)
│   ├── Backend:           models, data_loader, scheduler, course_logic, export, plan_document, pdf_writer
│   ├── Texte/Design:      i18n, ui_text, language_state, ui_theme (Tokens, Paletten, CSS), app_settings, app_state, logging_setup
│   ├── UI-Bausteine:      ui_components, table_styles, ui_labels, group_logic, filters, selection_widgets, absence, charts, conflict_summary
│   └── Abschnitte/Tabs:   upload_section, guided_planning, guided_review, tab_dashboard, tab_timetable, tab_conflicts, export_tab, tab_raw_data
├── tests/
│   ├── fixtures/
│   │   └── vorlesungsverzeichnis_fiktiv.xlsx  (fiktive Testdaten, eingecheckt)
│   ├── conftest.py
│   ├── test_data_loader.py
│   ├── test_export.py
│   ├── test_i18n.py
│   ├── test_models.py
│   └── test_scheduler.py
├── environment.yaml
├── requirements.txt
└── README.md
```

## Troubleshooting

- App startet nicht:
	- prüfen, ob das richtige Environment aktiv ist - der Terminal-Prompt sollte `(zhaw_planner_env)` zeigen, **nicht** `(base)` oder ein anderes Environment. Konkret real aufgetreten: `ImportError: numpy.core.multiarray failed to import` beim Start, mit einem Traceback-Pfad über `anaconda3\Lib\site-packages\...` (das globale `base`-Environment) statt `anaconda3\envs\zhaw_planner_env\Lib\site-packages\...` - Ursache war schlicht, dass `streamlit run` in einem Terminal mit aktivem `base`-Environment lief (dessen numpy/pandas-Installation unabhängig von diesem Projekt kaputt war), nicht ein Bug in diesem Repo. Fix: `conda activate zhaw_planner_env`, dann erst `streamlit run src/app.py` - bei jedem neuen Terminalfenster erneut nötig, `conda activate` merkt sich das nicht über Sitzungen hinweg
	- `streamlit`, `pandas`, `plotly`, `pydantic`, `openpyxl` installiert (im **aktiven** Environment, s.o. - nicht nur irgendwo auf dem System)?
	- Fehlermeldung direkt im Terminal (nicht im Browser) geprüft? Ein fehlgeschlagener Import der Backend-Module (`data_loader`/`scheduler`/`models`/`export`) wird dort mit vollständigem Traceback protokolliert - der Traceback-Pfad selbst verrät oft schon, welches Environment tatsächlich lief (s.o.)
- Excel wird nicht gelesen:
	- anderes Sheet im Export versuchen
	- Header-Zeilen im Input prüfen
	- im Terminal-Log nachsehen, welches Sheet warum abgelehnt wurde (`INFO`-Zeilen pro Sheet, siehe "Fehlerbehandlung und Logging")
- Konflikte wirken unplausibel:
	- sind Datumswerte vorhanden?
	- in der Konfliktansicht zuerst Paar-Zusammenfassung, dann Detailtabelle prüfen
- ICS wirkt unvollständig oder Termine fehlen im Kalender:
	- der ICS-Export enthält immer alle aktuell ausgewählten Termine
	- prüfen, ob nach dem Upload ein Hinweis "kein Datum gefunden" erschienen ist – solche Zeilen werden als ganztägiger Platzhalter mit Warnhinweis exportiert, da in der Quelldatei pro Zeile ein Datum erwartet wird
	- Zeiten wirken falsch: ICS-Zeiten werden als UTC exportiert (Europe/Zurich-Umrechnung inkl. Sommer-/Winterzeit); der Kalenderclient sollte sie automatisch in die lokale Zeitzone umrechnen
- Eine Fehlermeldung in der App ist zu knapp, um das Problem zu verstehen:
	- im Terminal-Log nachsehen (siehe "Fehlerbehandlung und Logging") – dort steht bei unerwarteten Fehlern der vollständige Python-Traceback, bei erwarteten Datenproblemen (z. B. eine fehlgeschlagene Zeilenvalidierung) eine genauere Meldung inkl. Zeilennummer
- Warum kein `matplotlib` als Abhängigkeit: die farbig hinterlegten Überlappungs-/Risikowerte in den Tabellen sehen aus wie pandas' `Styler.background_gradient()`, sind aber bewusst selbst gebaut (`_style_sequential_red` in `src/table_styles.py`) – `background_gradient()` bricht sonst beim ersten Zugriff mit `ImportError: background_gradient requires matplotlib.` ab, da `matplotlib` nirgends in `requirements.txt`/`environment.yaml` steht. Beim Ergänzen neuer farbcodierter Tabellen bitte diese Funktion wiederverwenden statt `background_gradient()` neu einzuführen
- `.streamlit/config.toml` (setzt `primaryColor` auf ZHAW Blau, damit native Streamlit-Steuerelemente wie Radio-Buttons/Checkboxen/Toggles/Buttons nicht mehr Streamlits Standard-Rot verwenden) wird nur erkannt, wenn es relativ zum **Arbeitsverzeichnis der Shell** beim Start liegt – also im Repo-Root, wenn wie dokumentiert per `streamlit run src/app.py` **aus dem Repo-Root** gestartet wird. Ein Start via `cd src && streamlit run app.py` (Arbeitsverzeichnis wäre dann `src/`) findet die Datei nicht und die Steuerelemente fallen zurück auf Streamlits Standardfarbe – falls Buttons/Radios plötzlich wieder rot statt ZHAW-blau erscheinen, zuerst das Arbeitsverzeichnis beim Start prüfen, nicht den Farbwert
- Farben/Kontraste stimmen für ein bestimmtes UI-Element (Button, Tabelle, Dropdown, Chart-Text) nach einem Theme-Wechsel nicht: `_inject_design_system_css()` in `src/ui_theme.py` deckt Streamlits native Widgets nur ab, wenn sie dort explizit per CSS-Selektor angesprochen werden (`.stButton`, `.stTextInput input`, `[data-baseweb="select"]` usw.) – ein neuer, noch nicht dort erfasster Widget-Typ fällt sonst auf Streamlits eigenes, vom App-Theme-Toggle unabhängiges natives Erscheinungsbild zurück. Bei einem neuen Widget-Typ in der UI immer in beiden Themes im Browser gegenprüfen, nicht nur im Code lesen (siehe auch "What isn't covered" in [docs/TESTING-README.md](docs/TESTING-README.md))
- Beide QR-Codes (E-Mail-/Bug-Tab und Umfrage) werden lokal erzeugt (`qrcode`); es wird kein externer QR-Dienst kontaktiert.

## Datenschutz

- Verarbeitung erfolgt in der laufenden Session (in-memory)
- keine persistente Datenbank notwendig
- hochgeladene persönliche Planungsdaten sollten nicht ins Repository eingecheckt werden
- die App ruft keine externen Dienste auf: beide QR-Codes (E-Mail-/Bug-Tab, Umfrage) werden lokal erzeugt; es werden keine Planungsdaten übertragen. Der Code der App bindet weder Schriften noch Skripte oder Bilder von fremden Servern ein.
