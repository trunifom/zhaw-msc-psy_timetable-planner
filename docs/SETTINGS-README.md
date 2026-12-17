# Settings / Feature Flags (`src/app_settings.py`)

Dieses Dokument beschreibt jedes Flag in `src/app_settings.py` - der
zentralen Datei, mit der sich Pilot-/Test-Varianten der App einschalten
lassen, ohne in `app.py` nach der richtigen Stelle suchen zu müssen.

**Warum `app_settings.py` und nicht `settings.py`:** Ein Modul namens
`settings.py` würde mit dem bereits bestehenden Ordner `settings/` im
Repo-Root kollidieren (enthält `zusatzmodule_allowlist.json`, von
`data_loader.py` per Dateipfad gelesen, nicht als Python-Import). Das hat
auf Streamlit Community Cloud live einen `AttributeError` verursacht -
`import settings` löste dort auf den leeren Ordner als implizites
Namespace-Package auf statt auf unsere Datei, da Cloud und lokale
Entwicklungsumgebung den Python-Modulpfad unterschiedlich auflösen. In
`app.py` steht das Modul trotzdem überall als `settings` zur Verfügung
(`import app_settings as settings`), jeder `settings.FOO`-Aufruf im Code
bleibt also unverändert - nur der Dateiname ist anders.

**Hintergrund:** Die App wird mit mehreren Testgruppen erprobt. Einige
UI/UX-Entscheidungen sind noch nicht endgültig entschieden (siehe
`docs/UX-OPTIMIERUNGEN-README.md`) - z.B. ob der Rohdaten-Tab sichtbar sein
soll, oder ob Chart-Titel als neutrales Label oder als zugespitzte Aussage
("Dienstag ist dein vollster Tag") formuliert werden. Statt für jede
Testrunde Code zu ändern, wird so ein offenes Detail als Flag in
`src/app_settings.py` abgelegt.

**Anwendung:** Wert in `src/app_settings.py` ändern, speichern, App neu
starten (`streamlit run src/app.py`), damit das importierte Modul neu geladen
wird. Um zwei Varianten gleichzeitig mit zwei
Testgruppen zu vergleichen: zwei ausgecheckte Kopien des Repos mit
unterschiedlichem `app_settings.py`-Inhalt betreiben (z.B. über zwei
Git-Branches), nicht `app.py` duplizieren.

Sichtbarkeitsschalter bleiben auch nach einer Testrunde erhalten, damit
Funktionen später ohne Codeänderung wieder aktiviert werden können.

---

## Übersicht aller Flags

| Flag | Typ | Default | Wirkung |
|---|---|---|---|
| `FEEDBACK_EMAIL` | `str` | `"trug@zhaw.ch"` | Empfänger-Adresse des Tabs „⚠ Fehler melden“ und des Absturz-Hinweises. |
| `SHOW_SURVEY_WIDGET` | `bool` | `True` | Zeigt den Umfrage-Tab mit Link und QR-Code. |
| `SURVEY_URL` | `str` | Microsoft-Forms-Link | Adresse der Umfrage für Button und QR-Code. |
| `SHOW_FEEDBACK_WIDGET` | `bool` | `True` | Zeigt/versteckt den roten Tab „⚠ Fehler melden“ unter der Umfrage. |
| `SHOW_LANGUAGE_SWITCHER` | `bool` | `False` | Zeigt/versteckt die Sprachwahl im Kopfbereich. |
| `SHOW_THEME_SWITCHER` | `bool` | `False` | Zeigt/versteckt den Hell-/Dunkel-Umschalter in der Sidebar. |
| `SHOW_RAW_DATA_TAB` | `bool` | `False` | Zeigt/versteckt den "🗄️ Rohdaten"-Tab komplett. |
| `SHOW_EXTENDED_QUICKSTART` | `bool` | `True` | Zeigt Dauer/Voraussetzungen/Anmeldungs-Hinweis in der Schnellstart-Karte zusätzlich an. |
| `QUICKSTART_DEFAULT_EXPANDED` | `bool` | `True` | Start-Zustand (auf-/zugeklappt) der jetzt interaktiven Schnellstart-Karte. |
| `DEFAULT_THEME` | `"light" \| "dark" \| "auto"` | `"auto"` | Start-Theme für neue Besucher:innen, auch bei ausgeblendetem Umschalter. |
| `CHART_TITLE_STYLE` | `"label" \| "headline"` | `"headline"` | Dashboard-Chart-Überschriften als neutrales Label oder als datengetriebene Aussage. |
| `SHOW_STEP_PROGRESS_INDICATOR` | `bool` | `True` | Zeigt den benannten Schritt-Fortschritt ("1 Datei hochladen → …") unter der Schnellstart-Karte. |
| `EXPORT_SECTION_PLACEMENT` | `"main" \| "sidebar"` | `"main"` | Export als eigener Reiter "Export" oder wie bisher in der Sidebar. |
| `MAX_UPLOAD_ROWS` | `int` | `5000` | Höchstzahl Datenzeilen einer Kursliste (echte Listen: einige hundert). Schützt vor kleinen Dateien mit sehr vielen Zeilen. |
| `MAX_CONFLICT_PAIRS` | `int` | `20000` | Sicherheitsventil der Konfliktsuche über die ganze hochgeladene Liste: stoppt nach so vielen Paaren. |
| `MAX_UPLOAD_MB` | `int` | `10` | Grösste erlaubte Datei beim Upload (MB). Muss mit `maxUploadSize` in `.streamlit/config.toml` übereinstimmen (Test). |
| `SHOW_PLAN_DOCUMENT_EXPORT` | `bool` | `True` | Zeigt im Export-Reiter den Abschnitt "Zusammenfassung zum Lesen und Ausdrucken (PDF)". `False` blendet ihn wieder aus. |

*(Diese Tabelle wächst mit jedem weiteren Flag - siehe die einzelnen
Abschnitte unten für Details. Neue Einträge werden in dem Commit ergänzt,
der das jeweilige Flag einführt.)*

---

## Umfrage und Sichtbarkeit

Seit 2026-12-17 sind beide Tabs am rechten Rand sichtbar:
`SHOW_SURVEY_WIDGET = True` (blau, „Umfrage“) und
`SHOW_FEEDBACK_WIDGET = True` (rot, „⚠ Fehler melden“, E-Mail an
`FEEDBACK_EMAIL` plus QR-Code). Auf schmalen Bildschirmen bleibt beim
Fehler-Tab nur das ⚠. Beide Tabs lassen sich unabhängig voneinander
ausblenden. Stürzt die App ab, steht über der Streamlit-Fehlermeldung ein
kurzer Hinweis, den Fehler über diesen Tab zu melden (ohne Tab: an
`FEEDBACK_EMAIL`). Der Umfrage-Link wird nur in `SURVEY_URL`
geändert; der QR-Code wird lokal aus derselben Adresse erzeugt.

`SHOW_LANGUAGE_SWITCHER` und `SHOW_THEME_SWITCHER` schalten die jeweiligen
Bedienelemente ein oder aus. Bei neuen Sessions bleibt Deutsch die
Standardsprache; `DEFAULT_THEME` bestimmt weiterhin das Startdesign. Setze
den betreffenden Wert auf `True`, um den Umschalter wieder anzubieten.
Nach Änderungen an `src/app_settings.py` die App neu starten bzw. die
Cloud-App neu starten, damit das importierte Modul neu geladen wird.

---

## `FEEDBACK_EMAIL`

**Was:** Die einzige Adresse, an die das Feedback-Widget (mailto-Link + QR-Code,
siehe `_render_feedback_widget()` in `app.py`) Nachrichten schickt. Kein
Mailserver beteiligt.

**Warum ein Flag statt fest im Code:** Muss z.B. pro Semester oder bei
Zuständigkeitswechsel angepasst werden - soll dafür in Sekunden änderbar
sein, ohne die Rendering-Logik des Widgets zu verstehen/anzufassen.

**Nicht Teil der eigentlichen A/B-Test-Logik** (es gibt dafür nur einen
richtigen Wert), liegt aber trotzdem hier, damit "welche einzelne Konstante
ändere ich für die nächste Testrunde/das nächste Semester" an einem Ort
beantwortet wird.

---

## `SHOW_RAW_DATA_TAB`

**Was:** Ganzer "🗄️ Rohdaten"-Tab (Originaldaten + bereinigte/ausgewählte
Termine als reine Tabellen) ausgeblendet (`False`, Default seit 2026-10-13)
oder sichtbar (`True`).

**Warum:** Für den eigentlichen Planungsablauf überflüssiger
Debugging-/Transparenz-Inhalt, den keine Studentin/kein Student im Alltag
braucht - auf expliziten Wunsch standardmässig ausgeblendet. Bleibt als
Flag erhalten (statt gelöscht), weil er nützlich ist, um bei Rückfragen den
Datenimport einer bestimmten Person zu überprüfen - dafür einfach kurz auf
`True` setzen und die App neu starten.

**Code-Stelle:** `app._main_tab_specs()` baut die Liste der sichtbaren Tabs;
`app.main()` rendert nur die Tabs aus dieser Liste. Bei `False` existiert
der Tab in der laufenden Session gar nicht (kein verstecktes/leeres
Tab-Element) - `render_raw_data()` wird dann nicht aufgerufen.

**Tests:** `tests/test_app_helpers.py::test_main_tab_specs_includes_raw_tab_by_default`
und `::test_main_tab_specs_drops_raw_tab_when_disabled`.

---

## `SHOW_EXTENDED_QUICKSTART`

**Was:** Ob die "🚀 Schnellstart"-Karte ganz oben (das Allererste, was eine
Besucherin/ein Besucher sieht, noch vor jedem Upload) drei zusätzliche
Zeilen über den ursprünglichen kurzen Zweck-/3-Schritte-Text hinaus zeigt:
geschätzte Dauer, benötigte Datei + Bezugsquelle, und einen expliziten
"das ist keine Kursanmeldung"-Hinweis.

**Warum:** Folgt dem GOV.UK-"Start-Seite"-Muster (siehe
`docs/UX-OPTIMIERUNGEN-README.md`, Zusatzempfehlung A) - vor dem Start
grob die Dauer und die Voraussetzungen nennen, und unmissverständlich
klarstellen, was das Tool NICHT tut (keine echte Kursanmeldung).
Als Flag (statt fest ergänzt), damit sich im Pilotbetrieb vergleichen
lässt, ob der zusätzliche Text tatsächlich gelesen/hilfreich ist oder nur
zusätzliches Scrollen bedeutet.

**Code-Stelle:** `app.main()`, direkt nach dem bestehenden Quickstart-Text
in der `"app-quickstart"`-Karte. Bei `False` bleibt die Karte exakt im
bisherigen, kürzeren Zustand.

**Live verifiziert:** Playwright-Screenshot in Hell- und Dunkelmodus mit
`SHOW_EXTENDED_QUICKSTART=True` - alle drei neuen Zeilen lesbar, der
Disclaimer als eigener `st.info`-Hinweis hervorgehoben.

---

## `QUICKSTART_DEFAULT_EXPANDED`

**Was:** Ob die "🚀 Schnellstart"-Karte beim allerersten Laden einer neuen
Session **aufgeklappt** (`True`, Default) oder **eingeklappt** (`False`)
startet. Die Karte ist seit 2026-10-13 ein echtes `st.expander`-Element -
jede Besucherin/jeder Besucher kann sie jederzeit selbst auf-/zuklappen,
unabhängig von diesem Flag. Dieses Flag bestimmt nur den Startzustand.

**Warum:** Direkt gewünschtes "Ein- und Ausblenden" der Informationen im
Schnellstart-Block - vorher war das eine starre `card()`-Box ohne
Interaktionsmöglichkeit. `False` eignet sich z.B. für eine spätere Phase,
in der wiederkehrende Studierende nicht bei jedem Besuch erneut die
Einführung sehen sollen.

**Code-Stelle:** `app.main()` - `st.expander(..., expanded=settings.
QUICKSTART_DEFAULT_EXPANDED)` statt der bisherigen `card(...)`.

**Live verifiziert:** Playwright-Screenshot - die Karte lässt sich per
Klick auf die Kopfzeile auf-/zuklappen (Chevron-Symbol wechselt
entsprechend), funktioniert in Hell- und Dunkelmodus.

---

## `DEFAULT_THEME`

**Was:** Welches Theme eine neue Besucherin/ein neuer Besucher beim allerersten
Laden sieht, bevor sie/er den Hell/Dunkel-Umschalter in der Sidebar
überhaupt angefasst hat. Ob der manuelle Umschalter sichtbar ist, bestimmt
`SHOW_THEME_SWITCHER`; dieses Flag bestimmt nur den Startpunkt.

- `"light"`: immer hell starten (ursprüngliches, festes Verhalten).
- `"dark"`: immer dunkel starten.
- `"auto"` (Default): versucht, die Hell/Dunkel-Einstellung des
  Betriebssystems/Browsers über Streamlits `st.context.theme.type` zu
  übernehmen; fällt auf `"light"` zurück, falls dieses Signal (noch) nicht
  verfügbar ist (bekannte Streamlit-Einschränkung beim allerersten
  Skript-Durchlauf einer Session).

**Warum `"auto"` empfohlen wird:** UX-Recherche (siehe
`docs/UX-OPTIMIERUNGEN-README.md`, Zusatzempfehlung B, NN/g-Quelle) zeigt,
dass Nutzer:innen Dark Mode als systemweite Einstellung erwarten, nicht als
etwas, das sie pro App erneut einstellen müssen.

**Code-Stelle:** `app._resolve_default_theme()` liest dieses Flag und
`st.context.theme.type`; aufgerufen an beiden Bootstrap-Stellen für
`st.session_state.ui_theme` (dem frühen CSS-Bootstrap-Block am
Dateianfang und in `init_session_state()` - beide müssen bei einer
künftigen Änderung konsistent gehalten werden, siehe dortige Kommentare).

**Tests:** `tests/test_app_helpers.py::test_resolve_default_theme_*`
(deckt alle drei Flag-Werte sowie den Fallback ab, wenn `st.context.theme.type`
`None` ist).

**Live verifiziert:** Playwright mit `color_scheme="dark"`/`"light"`
Browser-Emulation bei `DEFAULT_THEME="auto"` - App startet jeweils im
passenden Theme. Zusätzlich mit `DEFAULT_THEME="dark"` bei einem
hell-präferierenden Browser - App startet trotzdem dunkel (fester Wert
gewinnt über die Browser-Präferenz).

---

## `CHART_TITLE_STYLE`

**Was:** Wie die vier Dashboard-Diagramm-/Abschnittsüberschriften
(Wochentagsverteilung, Top-Überlappungen, Semesterübersicht, Gesamte
Vorlesungsdauer) formuliert sind:

- `"label"`: die ursprüngliche, statische, beschreibende Überschrift
  (z.B. "Top-Überlappungen pro Modul") - was der Abschnitt IST.
- `"headline"` (Default): eine datengetriebene Aussage für die aktuelle
  Auswahl (z.B. "Grösste Überlappung: AS1 (45 Min.)") - was die Daten des
  Abschnitts tatsächlich AUSSAGEN. Fällt automatisch auf die statische
  Variante zurück, wenn (noch) keine Aussage berechnet werden kann (z.B.
  keine datierten Termine).

**Warum:** Folgt der "aktiver Titel statt beschreibendes Label"-Praxis
(Storytelling with Data/Evergreen) sowie der GOV.UK Analysis
Function-Empfehlung "Headline + Untertitel" für Diagramme (siehe
`docs/UX-OPTIMIERUNGEN-README.md`, Zusatzempfehlung C).

**Wortlaut einfach anpassbar:** Die genaue Formulierung jeder Headline
liegt NICHT in diesem Flag, sondern als normaler, übersetzbarer Text in
`src/i18n.py` unter den Keys `dashboard.chart.*_headline` (je einer pro
Sprache: `dashboard.chart.weekday_headline` und
`dashboard.chart.semester_headline`). Nur der WORTLAUT dort muss
angepasst werden, um den Text zu ändern - dieses Flag schaltet nur
zwischen Label- und Headline-Stil um.

**Code-Stelle:** `app._chart_section_title()` (die generische
Umschalt-Logik) plus zwei kleine, reine Helper-Funktionen, die je eine
Headline aus den aktuellen Daten berechnen:
`_weekday_distribution_headline()` und `_semester_timeline_headline()`.
Aufgerufen aus `render_dashboard()` an den beiden
`st.markdown(...)`-Überschriften-Stellen.

**Tests:** `tests/test_app_helpers.py` - `test_chart_section_title_*` (die
Umschalt-Logik selbst) sowie je 2 Tests pro Headline-Helper (korrekte
Aussage berechnet / `None` ohne Daten).

**Live verifiziert:** Playwright-Screenshot mit echtem
Haupt+Zusatzmodule-Konfliktszenario - alle vier Überschriften zeigen
korrekt die berechnete Aussage (z.B. "📌 Dienstag ist dein dichtester Tag
(2 Termine)", "📌 Grösste Überlappung: KFH1 (90 Min.)").

---

## `SHOW_STEP_PROGRESS_INDICATOR`

**Was:** Ob direkt unter der Schnellstart-Karte ein kompakter, benannter
Fortschrittsindikator für den gesamten Ablauf erscheint: "✓ 1 Datei
hochladen → ▶ 2 Module wählen → 3 Plan prüfen → 4 Exportieren". Jeder
Schritt wird anhand des bestehenden Session-Zustands (Datei hochgeladen?
Module ausgewählt?) als erledigt (✓, grün),
aktuell (▶, blau) oder noch offen (grau, kein Icon) markiert.

**Wichtig:** Rein ein Orientierungshinweis — es wird dadurch **nichts** an
der bestehenden Navigation gesperrt oder verändert. Ein Studierender kann
weiterhin jederzeit frei zwischen allen Tabs wechseln.

**Warum:** Folgt NN/g "Progress Indicators" (benannte Schritte statt nackter
Prozentzahl) und ist der erste, risikoarme Teil von Hauptpunkt 4 aus
`docs/UX-OPTIMIERUNGEN-README.md`. Der aufwändigere, riskantere Teil dieser
Empfehlung (abgeschlossene Schritte zu einem editierbaren Einzeiler mit
"Ändern"-Link einklappen, GOV.UK "Check answers"-Stil) ist **bewusst nicht**
Teil dieses Flags — siehe den Status-Hinweis beim entsprechenden Punkt in
`docs/UX-OPTIMIERUNGEN-README.md`.

**Technische Besonderheit (wichtig bei künftigen Änderungen):** Der
Indikator wird über ein `st.empty()`-Platzhalter-Element gerendert, das
früh (direkt nach der Schnellstart-Karte) reserviert, aber erst NACH
`render_guided_planning()` mit Inhalt gefüllt wird (`app.main()`). Ohne
diesen Umweg wäre der Status für "Module wählen" immer einen Rerun
veraltet, da `render_guided_planning()` erst weiter unten im Skript läuft
und `st.session_state.selected_modules` erst dort aktualisiert — ein
klassisches, in diesem Projekt bereits an anderer Stelle (Theme-/
Sprachumschalter) dokumentiertes Streamlit-Timing-Problem. Live mit
Playwright gefunden und mit `st.empty()` behoben, nicht nur dokumentiert.

**Code-Stelle:** `app._guided_flow_step_statuses()` (reine Logik, nimmt die
drei Status als einfache Booleans entgegen statt `st.session_state` selbst
zu lesen — dadurch sowohl Timing-sicher als auch ohne Mocking testbar) und
`app._render_step_progress_indicator()` (befüllt den `st.empty()`-Slot).

**Tests:** `tests/test_app_helpers.py::test_guided_flow_step_statuses_*`
(alle vier Stadien plus Label-Reihenfolge).

**Live verifiziert:** Playwright-Durchlauf durch alle vier Zustände (vor
Upload, nach Upload, nach Auswahl, nach Finalisieren) - Indikator aktualisiert
sich jedes Mal sofort korrekt, kein Rerun-Lag.

---

## `EXPORT_SECTION_PLACEMENT`

**Was:** Wo der Export-Bereich (Übersicht der gewählten Module/Kurse, ICS-
und Excel-Download) erscheint. Der Export ist **nicht** mehr hinter einer
"Planung abgeschlossen"-Checkbox gesperrt: sobald etwas ausgewählt ist,
kann es exportiert werden.

- `"main"` (Default): als eigener Reiter **"Export"** in der Tab-Leiste,
  direkt nach "Konfliktanalyse". (Die frühere Karte unterhalb der Tab-
  Inhalte wurde übersehen und ist entfallen.)
- `"sidebar"`: die ursprüngliche Platzierung unterhalb der Upload-Karten
  in der Sidebar (zeigt die Auswahl erst ab dem zweiten Rerun, weil die
  Sidebar vor der Geführten Planung gerendert wird).

**Code-Stelle:** `app._main_tab_specs()` fügt den Reiter `"export"` nur bei
`"main"` hinzu; `app.main()` rendert darin `render_export_section()`.
`render_sidebar()` rendert den Bereich nur bei `"sidebar"`.

## `SHOW_PLAN_DOCUMENT_EXPORT`

**Was:** Ob der Export-Reiter die **Zusammenfassung als PDF** anbietet
(gewählte Module und Kurse mit Gruppen/Dozierenden, Prüfungstermine,
typische Woche als Raster, Überschneidungen, alle Termine nach Kalenderwoche).

**Default `True`** (seit Dezember 2026 sichtbar). Das Dokument ist getestet
(`src/plan_document.py`, `src/pdf_writer.py`, `tests/test_plan_document.py`,
`tests/test_pdf_writer.py`, `tests/test_export_consistency.py`,
`tests/test_export_tab_ux.py`). `False` ist ein Notschalter: der Abschnitt
verschwindet, sonst ist nichts zu ändern. Ein fehlgeschlagener PDF-Bau
betrifft nie die anderen Downloads (eigene Fehlermeldung nur für das PDF).

## `MAX_UPLOAD_MB`

**Was:** Maximale Dateigrösse einer hochgeladenen Kursliste in Megabyte (Default `10`; Streamlit selbst würde 200 MB zulassen). Echte ZHAW-Listen sind deutlich kleiner als 1 MB.

**Zweifach durchgesetzt:** (1) von Streamlit über `[server] maxUploadSize` in `.streamlit/config.toml` - das Upload-Feld zeigt dann "Limit 10MB per file"; (2) von der App selbst in `data_loader.validate_upload()`, weil die Config-Datei nur beim Start aus dem Repo-Stammordner gelesen wird. `tests/test_upload_guard.py` prüft, dass beide Werte gleich sind. Beim Ändern immer beide anpassen.
