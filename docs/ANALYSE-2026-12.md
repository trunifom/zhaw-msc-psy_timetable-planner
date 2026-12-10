# Code-Analyse Dezember 2026

Stand: 2026-12-09, Branch `feature/pilot-feedback-ueberarbeitung`. Ergänzt die früheren Prüfrunden
(Audit-Runde, Export-Konsistenz, i18n-Hygiene) um eine neue Gesamtsicht und den Fokus auf den Export.

## 1. Vorgehen

- **Messungen:** Funktionslänge und Komplexität aller 292 Funktionen (AST), `ruff` mit erweiterten Regeln
  (Bugs, Vereinfachungen, Performance), toter Code, breite `except`-Blöcke, externe Aufrufe.
- **Echte Daten statt nur Fixtures:** alle vier Kurslisten in `data/real/` (MSc/BSc, HS26/FS27) durch Loader,
  Konfliktsuche, ICS, Excel und PDF geschickt; Auffälligkeiten gezielt nachverfolgt.
- **Sichtprüfung:** PDF aus einer echten Auswahl als Bild gerendert und gelesen; Export-Reiter, Anleitung und
  alle drei Downloads im Browser (Playwright) durchgespielt.
- **Recherche:** was eine ICS-Datei in Outlook, Google Kalender und Apple Kalender tatsächlich bewirkt (Abschnitt 5).
- **Nicht gemacht:** Barrierefreiheit (bewusst nachrangig), Test in einem echten Outlook, Sichtprüfung des
  dunklen Designs (die App ist fest hell; Kontrast nur rechnerisch getestet).

## 2. Kennzahlen

| Bereich | Wert |
|---|---|
| Quellcode `src/` | 33 Dateien, ca. 13 800 Zeilen; `app.py` nach dem Umbau 593 Zeilen (zu Beginn der Runde 6 077; die grösste Datei ist jetzt `i18n.py` mit 1 470 Zeilen) |
| Tests | 3 847 in 44 Dateien, alle grün (vorher 694 in 20); `ruff --select F` und ein Schichtentest als Test; Laufzeit je nach Rechner 5 bis 10 Minuten |
| Laufzeit, grösste echte Liste (1 181 Zeilen), komplette Liste als Auswahl | Laden 0,4 s, Konfliktsuche 0,04 s, ICS 0,2 s, Excel 1,6 s, PDF 1,5 s |
| Längste Funktionen | `_render_module_selection` 486 Zeilen (Komplexität 80), `render_guided_planning` 390, `render_conflict_analysis` 253, `load_schedule_from_dataframe` 224, `generate_plan_pdf` 215, `build_plan_summary` 205 (Komplexität 81) |

## 3. Gefunden und behoben

| # | Befund | Auswirkung | Behebung (Commit) |
|---|---|---|---|
| 1 | Titel mit «Prüfung» irgendwo galten als Prüfung. In den echten Listen traf das «Prüfungseinsicht 1/2» und «Fragestunde Prüfungen und Noten». | Falsches Prüfungs-Symbol, zwei Erinnerungen im Kalender, falsche Prüfungszahlen und -listen (MSc HS26: 15 statt 13 Prüfungen, BSc HS26: 46 statt 33). | Ausschlussliste (Einsicht, Fragestunde, Vorbereitung, Besprechung); «Zwischenprüfung» u. ä. bleiben Prüfungen (`d5730444a`) |
| 2 | Wochentag und Datum konnten sich widersprechen (MSc HS26: Kolloquium an zwei Dienstagen als «Donnerstag»). | Kalender/Konfliktsuche nutzen das Datum, Filter und Abwesenheitsregeln den Wochentag: derselbe Termin an zwei Tagen. | Datum gewinnt, Hinweis in der Oberfläche (`9a58803f6`) |
| 3 | PDF: Zeilenumbrüche in Zellen wurden zu Leerzeichen (Folge meiner früheren Steuerzeichen-Absicherung). | Die Spalte «Wann (typische Woche)» lief zu einem Textblock zusammen. | Umbrüche bleiben in Zellen und Absätzen, nie in Überschriften; Regressionstest (`1cf31f2b8`) |
| 4 | Feedback-QR-Code kam bei jedem Seitenaufruf von `api.qrserver.com`. | Drittdienst erhält E-Mail-Adresse, Betreff und die IP der Besucher:innen; Ausfallrisiko. `qrcode` war ohnehin Abhängigkeit. | Lokal erzeugt, README/Test nachgeführt (`697b623d6`) |
| 5 | `card()` nahm ein Emoji-Argument entgegen, das nie dargestellt wurde (21 Aufrufe). | Irreführender Code, widerspricht der Regel «keine dekorativen Symbole». | Parameter entfernt (`f91725ab2`) |
| 6 | Design-System und CSS (622 Zeilen reine Darstellungsdaten) lagen in `app.py`. | Schwer zu überblicken. | Nach `src/ui_theme.py` ausgelagert, Namen werden re-exportiert (`089c78124`) |
| 7 | Kleinigkeiten: stilles `except Exception: pass`, zwei `raise` ohne Verkettung. | Fehlersuche, Lesbarkeit. | Präzisiert (Commit zur Doku/Feinschliff) |

Beim Umbau von `app.py` (Abschnitt 7) haben die neuen Einheitstests fünf weitere echte Fehler aufgedeckt. Jeder wurde
zuerst als erwarteter Fehlschlag (`xfail`, strikt) festgehalten und dann behoben:

| # | Befund | Auswirkung | Behebung (Commit) |
|---|---|---|---|
| 8 | Dunkles Design: Text auf der hellen Akzentfarbe war weiss (Kontrast 1,5 : 1). | Link «Weiter» und Upload-Knopf kaum lesbar. | Eigene Textfarbe `accent-text` (`6fdb5626c`) |
| 9 | Wochenplan: gestapelte Gruppen-Marker (z. B. Halbklasse und Gruppe) wurden abgeschnitten. | Balken verschiedener Gruppen sahen gleich aus. | Marker bleiben unterscheidbar (`078f7cd12`) |
| 10 | Leere Absenz-Gründe (`None`/`NaN`) färbten die Zeile als Verstoss. | Falscher roter Hinweis in Tabellen. | Leere Gründe zählen nicht (`46352820e`) |
| 11 | Konfliktliste: ein gekürzter Titel schnitt die Gruppe ab. | Zwei Konflikte unterschiedlicher Gruppen sahen identisch aus. | Gruppe wird nach dem «…» angehängt (`7e815278b`) |
| 12 | Upload: UTF-16-CSV (Excel «Unicode-Text») wurde als Binärdatei abgelehnt. | Gültige Datei liess sich nicht laden. | UTF-16-Marker wird erkannt (`b9fea08a3`) |

Zusätzlich neu im **Export** (Abschnitt 4): lesbare Kategorien, Farben, Status, Anleitung, Semester im Namen (`b2c8c35fa`, `0c92a5829`)
und ein überarbeitetes **PDF** (`1cf31f2b8`).

## 4. Was der Export jetzt kann

**Kalenderdatei (ICS)**
- Kategorien «ZHAW Unterricht» / «ZHAW Prüfung» plus Kursnummer (statt `LEHRVERANSTALTUNG` / `PRUEFUNG`).
- `COLOR` (RFC 7986) pro Kurs, Prüfungen rot; Kalenderfarbe ZHAW-Blau; Kalendername mit Semester.
- `STATUS:TENTATIVE` für Unsicheres (Gruppe offen, Prüfung mit mehreren Zeitfenstern, kein Datum), sonst `CONFIRMED`.
- Erinnerung «1 Tag vorher» steht zuerst, weil Outlook nur den ersten `VALARM` einliest.
- Anleitung im Export-Reiter erklärt Farben (Kategorien in Outlook) und «Vorläufig» ehrlich, inklusive der Grenzen.

**PDF**
- Mehrzeilige Zellen lesbar; Zeiten mit Gedankenstrich; Farbmarke vor jedem Kurs (gleiche Farbe wie die typische Woche);
  13 statt 10 Kursfarben (alle mit Kontrast ≥ 4,5 zu weisser Schrift); Inhaltszeile auf Seite 1;
  Farbleiste und Titel als Laufkopf ab Seite 2; Semester im Dokumenttitel.

## 5. Recherche: was ICS in den Kalender-Apps bewirkt

| Frage | Ergebnis |
|---|---|
| Farbe pro Termin über die Datei | **Kein Standardweg.** `COLOR` (RFC 7986) ist optional; Unterstützung gibt es in einzelnen Apps (GNOME Calendar, teils Thunderbird), für Outlook, Google und Apple habe ich keine Bestätigung gefunden. Die App sendet es trotzdem, weil unbekannte Eigenschaften folgenlos ignoriert werden. |
| Outlook und Kategorien | Outlook liest `CATEGORIES` (kommagetrennt, Parameter werden ignoriert) und legt sie als Kategorien an; die **Farbe wählt man danach selbst** (Rechtsklick → Kategorisieren), sie gilt dann für alle Termine der Kategorie. Das ist der verlässlichste Weg zu Farben. |
| Outlook und Erinnerungen | Nur der **erste** gültige `VALARM` eines Termins wird übernommen. |
| HTML-Beschreibung (`X-ALT-DESC`) | Outlook nutzt sie nur mit `FMTTYPE=text/html` und bevorzugt sie dann; Google kennt sie nicht. Bewusst **nicht** eingesetzt: Klartext sieht überall gleich aus. |
| Google Kalender | Keine Farbe pro Termin aus der Datei; man färbt den ganzen importierten Kalender. Erinnerungen werden laut Berichten uneinheitlich übernommen (Datei-Import eher als URL-Abo). |
| Apple Kalender | Farbe gilt für den ganzen Kalender; `X-APPLE-CALENDAR-COLOR` / `X-WR-CALCOLOR` sind die üblichen Hinweise, eine offizielle Bestätigung habe ich nicht gefunden. |
| Abonnement per URL (webcal) | Verworfen: bräuchte serverseitige Speicherung (Datenschutzprinzip «nichts persistieren») und Outlook aktualisiert Abos nur langsam. |

Quellen: [RFC 7986](https://datatracker.ietf.org/doc/rfc7986/), [MS-STANOICAL: CATEGORIES](https://msdn.microsoft.com/en-us/library/d1d5c6ac-eb41-4e34-a09e-81617e626767),
[MS-STANOICAL: VALARM](https://learn.microsoft.com/en-us/openspecs/exchange_standards/ms-stanoical/908dc008-2a3a-48c1-88d0-633cdc0aaeee),
[MS-STANOICAL: X-ALT-DESC](https://msdn.microsoft.com/en-us/library/ee237480(v=exchg.80).aspx),
[GNOME Calendar: COLOR](https://gitlab.gnome.org/GNOME/gnome-calendar/-/issues/296),
[Thunderbird: COLOR](https://bugzilla.mozilla.org/show_bug.cgi?id=1362121).

**Ehrliche Grenze:** Das Verhalten in Outlook (klassisch und neu), Google und Apple stützt sich auf diese Dokumente und
Berichte. Die erzeugte Datei wurde mit eigenen RFC-5545-Tests geprüft, aber weder mit einer fremden iCalendar-Bibliothek
(keine installiert, keine Installation erlaubt) noch in einem echten Outlook. **Empfohlen:** die Datei einmal in
Outlook (neu und klassisch), Google und Apple importieren und die Anleitung gegen die Wirklichkeit lesen.

## 6. Offen, nach Priorität

1. ~~`app.py` aufteilen~~ **Erledigt** (Abschnitt 7).
2. ~~Reine Logik aus `app.py` herauslösen~~ **Erledigt** (`absence.py`, `group_logic.py`, `conflict_summary.py`; ohne AppTest getestet).
3. **`build_plan_summary` (Komplexität 81)** in Teilschritte zerlegen (Kurse, Sitzungen, Konflikte); vorhandene Tests (100+) sichern das ab.
4. **Sprache:** Kalendereinträge, Excel und PDF sind nur deutsch (die Kursliste ist es auch). Die App weist ausserhalb von Deutsch darauf hin.
5. **13 `zip()` ohne `strict=`** (ruff B905): kein Fehler bekannt, nur Absicherung gegen ungleich lange Listen.
6. **Barrierefreiheit** nicht untersucht (bewusst nachrangig).

## 7. Umbau von `app.py` (2026-12)

`src/app.py` hatte 6 077 Zeilen. Es ist jetzt ein Einstieg mit 593 Zeilen (Seitenkonfiguration, Kopf, Seitenleiste, Reiter).
Der Rest wurde wortgetreu verschoben, also ohne Änderung der Funktionskörper. Nachgewiesen mit einem AST-Vergleich aller 129
ursprünglichen Definitionen und einer Prüfung auf Importzyklen. Jede der sechs Phasen wurde einzeln committet und getestet.

**Schichten** (jedes Modul importiert nur aus tieferen Schichten; erzwungen von `tests/test_module_layers.py`):

| Schicht | Module |
|---|---|
| 0 | `course_logic`, `models`, `ui_theme`, `app_settings`, `logging_setup`, `pdf_writer` |
| 1 | `app_state`, `data_loader`, `export`, `group_logic`, `i18n`, `scheduler` |
| 2 | `language_state`, `plan_document`, `ui_text` |
| 3 | `filters`, `table_styles`, `ui_components`, `ui_labels` |
| 4 | `absence`, `conflict_summary`, `export_tab`, `selection_widgets`, `tab_raw_data`, `upload_section` |
| 5 | `charts`, `tab_conflicts` |
| 6 | `guided_review`, `tab_dashboard`, `tab_timetable` |
| 7 | `guided_planning` |
| 8 | `app` |

**Tests:** jedes neue Modul hat eine eigene Testdatei. Zusätzlich wurde per selbstgebautem Mutationstest geprüft, ob die Tests
kleine Codeänderungen bemerken (Vergleiche, Grenzwerte, Standardwerte). Übrig geblieben sind fast nur Darstellungsdetails
(Spaltenbreiten, Ränder) und gleichwertige Änderungen. Vorgehen und Regeln: [TESTING-README.md](TESTING-README.md).

**Sichtprüfung nach dem Umbau:** Die App wurde im Browser (Playwright, fiktive MSc-Kursliste) durchgespielt: Upload, alle
Kurse auswählen, alle fünf Reiter, die drei Downloads (PDF, ICS, Excel). Es gab keine Fehlermeldung und keine Ausnahme im Browser.

**Ehrliche Grenze:** Die Tests prüfen Logik, Rückgabewerte und Streamlit-Elemente per AppTest, nicht das Aussehen.

**Bei der Sichtprüfung gefunden und behoben:** Im Wochenplan überlappte die Legende «Module» das Raster, sobald Termine bis
19:00 gingen und viele Module gewählt waren (der Fehler bestand schon vor dem Umbau). Ursache: Die Legende hing an der
Plotfläche (`y=-0.02`), ihre Höhe hängt aber von Eintragszahl und Breite ab. Im Test mit reinem Plotly trat die
Überlappung nicht auf, in Streamlit schon (vermutlich wegen dessen Plotly-Theme; nicht belegt). Jetzt reserviert `_weekly_legend_strip_height()` einen eigenen Streifen unter dem Raster
(Schätzung: fünf Einträge pro
Zeile), und die Legende ist am Container verankert (`yref="container"`). Das Raster behält damit immer dieselbe Höhe.
Grenze: unter etwa 850 px Breite passen weniger Einträge pro Zeile, dann wird das Ende der Legende abgeschnitten (vorher wurde
stattdessen das Raster gequetscht).
