# Konzept: Überarbeitung nach Pilot-Feedback (2 Testpersonen)

**Branch:** `feature/pilot-feedback-ueberarbeitung` (von `main` @ `cdaf9342`)
**Stand:** 2026-12-01 · **Status:** umgesetzt auf dem Branch (F1, F2, F4, F5, F7, F8, F9, F10), Re-Test mit den Testpersonen offen
**Ziel:** Die 10 Rückmeldungen systematisch beheben, **ohne** `main` zu berühren, und vor dem Merge mit
denselben zwei Testpersonen gegenprüfen.

---

## 1. Ausgangslage und Branch-Hygiene

| Prüfung | Ergebnis |
|---|---|
| Andere Branches lokal/remote | Keine. Nur `main` (= `origin/main`). |
| Stashes / Worktrees | Keine. |
| Repo-Integrität | `git fsck` sauber. (Ein `git fetch` meldete einmalig Pack-Warnungen, `fsck` findet aber keine Beschädigung.) |
| Working Tree | Nur `.vscode/` untracked (gehört nicht in die Änderungen). |

**Branch-Regeln, damit kein Durcheinander entsteht**

1. Alles Feedback läuft auf **einem** Branch: `feature/pilot-feedback-ueberarbeitung`. Kein Direkt-Push auf `main`.
2. Kleine, thematische Commits (ein Rückmeldepunkt = 1–3 Commits), deutsch, mit Co-Authored-By, wie bisher.
3. Streamlit Community Cloud deployt vermutlich `main`. Für den Re-Test mit den Testpersonen den Branch
   als **zweite App-Instanz** deployen (oder lokal mit `streamlit run src/app.py` zeigen), damit die Pilot-App
   unverändert weiterläuft.
4. Merge nach `main` erst nach Abnahme (Abschnitt 6), als Pull Request oder `--no-ff`-Merge, damit sich der
   Block als Ganzes zurückrollen lässt.
5. Vor jedem Commit: `git status` prüfen, **nie** `data/real/*` stagen.

---

## 2. Die Rückmeldungen im Überblick

| # | Rückmeldung | Von | Kategorie | Aufwand | Priorität |
|---|---|---|---|---|---|
| F1 | Upload-Button schwer zu finden (Sidebar), mehr Farbe; Drag & Drop in „Geführte Planung“ | P1 + P2 | Navigation | M | **Hoch** |
| F2 | Nach Schritt 2 fehlt eine Bestätigung („wurde das übernommen?“) | P1 | Feedback/Status | M | **Hoch** |
| F3 | Legende neben der Vorschau ist gut | P1 | Lob | – | Erhalten |
| F4 | Hilfe-Text „erschlagend“, braucht Struktur | P1 | Text/Layout | S–M | Mittel |
| F5 | Konfliktanalyse-Tab versteckt sich oben; besser direkt unter dem Stundenplan | P1 | Navigation | M | **Hoch** |
| F6 | %-Angaben Anwesenheit/Erreichbarkeit sind gut | P1 | Lob | – | Erhalten |
| F7 | Excel sollte nach Datum statt nach Modul sortiert sein | P1 | Export | S | **Hoch** (schnell + wirksam) |
| F8 | Upload per Drag & Drop in Schritt 1 statt nur Seitenleiste | P2 | Navigation | (in F1) | **Hoch** |
| F9 | A11-3/A11-4 wirken anders als A11-1/-2, verwirrt | P2 | Konsistenz | M | **Hoch** |
| F10 | Tage in der Stundenplan-Vorschau anklicken ist unübersichtlich („messy“) | P2 | Darstellung | M–L | Mittel |

**Zwei Querschnittsthemen, die mehrere Punkte erklären:**

- **„Wo bin ich, was ist erledigt?“** (F1, F2, F5, F8): Die Studierenden verlieren die Orientierung, weil Upload
  (Sidebar), Auswahl (Tab), Konflikte (anderer Tab) und Export (unter den Tabs) räumlich verstreut sind und
  es nach Aktionen kein sichtbares „erledigt“ gibt.
- **Informationsdichte** (F4, F9, F10): An drei Stellen wird zu viel auf einmal gezeigt (Hilfetext, Komponentenliste,
  Tagestabelle).

---

## 3. Konzept je Rückmeldung

### F1 + F8: Upload dort, wo man ihn erwartet

**Ist-Zustand.** `st.file_uploader` liegt in der Sidebar (`render_sidebar()`, `app.py:5502`, Key
`sidebar_upload_main`). Der Quickstart in der Hauptfläche beschreibt Schritt ① „Datei hochladen“, hat aber keinen
Upload. `render_guided_planning()` zeigt ohne Daten nur `st.info(guided.no_data)`. Die Sidebar ist standardmässig offen,
wird aber offenbar nicht als Hauptbedienelement wahrgenommen. Drag & Drop funktioniert technisch schon, nur
am falschen Ort.

**Soll.** Eine prominente **Upload-Karte „Schritt 1: Kursliste hochladen“** im Hauptbereich, direkt unter dem
Titel und über den Tabs.

- Zustand *ohne Datei*: grosse Dropzone, deutlich akzentuiert (ZHAW-Blau, gestrichelter Rahmen, grosser Text
  „Datei hierher ziehen oder klicken“), Hinweis auf erlaubte Formate, kurzer Link „Wo bekomme ich die Datei?“
  (nimmt `app.quickstart_requirements` aus dem heutigen Hilfe-Popover auf).
- Zustand *mit Datei*: Karte klappt zu einer **Erfolgszeile** zusammen: „✓ Kursliste geladen: *Dateiname* · 312 Termine ·
  18 Module“, plus „Andere Datei wählen“. Das ersetzt das unauffällige Toast und beantwortet nebenbei „hat es
  funktioniert?“ (verwandt mit F2).
- **Zusatzmodule (Passerelle)**: als Expander „Nur für Passerelle-Studierende“ in dieselbe Karte, nicht mehr in der Sidebar.
- **Sidebar**: leert sich damit (Theme-/Sprachumschalter sind per Setting ohnehin aus). Dann
  `initial_sidebar_state="collapsed"` setzen oder die Sidebar ganz weglassen, solange keine Umschalter aktiv sind.
- **Leerzustand im Tab „Geführte Planung“** verweist per Pfeil nach oben auf die Upload-Karte (statt auf die Sidebar).

**Technische Punkte und Risiken**

- Der Uploader behält einen **expliziten, stabilen Key** (Projektwissen: ohne Key ging der Upload verloren, sobald ein
  anderes Widget einen dynamischen Key hatte). Key wird beim Verschieben nicht verändert oder bewusst einmalig
  umbenannt, dann aber überall.
- Die „Datei entfernt → Voll-Reset“-Logik (`app.py:5526–5562`) bleibt unverändert, wandert nur mit in eine neue
  Funktion `_render_upload_section()`.
- **Kein neues `st.rerun()`** (dokumentierte Falle: zerstört andere Widgets).
- Der Uploader steht ausserhalb der `st.tabs`, also keine Tab-Einfrier-Gefahr, aber trotzdem live prüfen.
- Neues Widget-Styling braucht eigene CSS-Regeln in `_inject_design_system_css()` für **hell und dunkel**
  (Dropzone ist heute nicht explizit gestylt).
- Schritt-Indikator (`_render_step_progress_indicator`) bleibt, bekommt aber den Upload als echten ersten Schritt.
- Neue i18n-Keys in **de/en/fr** (`tests/test_i18n.py` erzwingt identische Key-Sets).

**Alternative verworfen:** Upload zusätzlich in der Sidebar belassen. Zwei Uploader für dieselbe Datei erzeugen
Zustandskonflikte und verwässern die Botschaft „hier ist der Einstieg“.

**Akzeptanz:** Eine unbeteiligte Person findet den Upload ohne Hinweis in < 5 s; nach dem Upload sieht sie sofort
Dateiname + Anzahl; Drag & Drop funktioniert direkt auf der Hauptseite.

---

### F2: Bestätigung nach „Schritt 2: Kurse auswählen“

**Ist-Zustand.** Die Auswahl wird live übernommen (`selected_modules` wird bei jedem Rerun gesetzt). Sichtbar ist
nur `st.info("Aktuell ausgewählt: X Termine aus Y gefilterten Terminzeilen")` (`app.py:5373`). Das ist technisch
(„Terminzeilen“, „gefiltert“) und nicht als Bestätigung formuliert. Dazu kommt der bekannte Klick-Hinweis, der
Unsicherheit eher verstärkt.

**Soll: kein künstliches „OK“, sondern eine sichtbare Übernahme-Bestätigung.** Ein echter „OK“-Button würde
vortäuschen, dass bis dahin nichts gespeichert ist, und eine zweite Wahrheit neben dem Live-State erzeugen.
Stattdessen:

1. **Auswahl-Zusammenfassung** am Ende von Schritt 2 (Karte mit Erfolgsfarbe), in Studierendensprache:
   „✓ **5 Module übernommen** · 38 Termine · 24 ECTS · 2 Prüfungen · ⚠️ 1 Konflikt“. Bei 0 Auswahl:
   „Noch kein Modul gewählt“.
2. **Primärer Weiter-Button „Weiter zur Vorschau ↓“**, der per Anker zu Schritt 3 scrollt (rein navigierend,
   verändert keinen State). Das liefert das „Fertig-Gefühl“ und führt zum nächsten Schritt.
3. Kurze Bestätigung beim Hinzufügen/Entfernen eines Moduls via `st.toast("Modul X übernommen")`. **Nur** bei
   Änderungen, nicht bei jedem Rerun (sonst Rauschen).
4. Begriffe vereinfachen: „Terminzeilen“ → „Termine“; „gefilterte“ nur im Filter-Kontext erwähnen.
5. Abgrenzung zur bestehenden Checkbox „Planung abgeschlossen (Export freischalten)“ sprachlich klären, damit
   nicht zwei „Fertig“-Konzepte kollidieren (siehe offene Entscheidung D2).

**Technisch.** Die Summe wird aus `selected_modules` berechnet (kein neuer State). Anker: `st.markdown` mit
`<a href="#schritt-3">` plus ein `id`-Ziel. Programmatisches Wechseln von `st.tabs` ist in der Streamlit-Mindestversion
(>=1.32) nicht möglich, daher bleibt „Weiter“ innerhalb desselben Tabs. Toast nur auslösen, wenn sich die Menge
der Auswahl-Keys gegenüber dem letzten Rerun geändert hat (Vergleichswert in `session_state`).

**Akzeptanz:** Nach dem Anklicken eines Moduls sieht man ohne Scrollen, dass es übernommen wurde und wie gross die
Auswahl jetzt ist.

---

### F3 + F6: Das Gelobte nicht kaputt machen

Legende der Vorschau (`_semester_grid_figure`, Legende nach Kurs, Grau für „Nicht ausgewählt“) und die
%-Angaben in Dashboard/Anwesenheit (`_attendance_status_dataframe`) bleiben **inhaltlich unverändert**. Bei
F10 (Tooltips/Tageskarten) und F5 (Layout) werden sie nur verschoben, nie verändert. Beide sind in den
Regressionstest und in das Re-Test-Skript aufzunehmen („Legende zeigt weiterhin alle gewählten Module, auch bei
Vollauswahl“).

---

### F4: Hilfe-Texte strukturieren

**Ist-Zustand.** `_help_popover()` (`app.py:1041`) rendert **einen einzigen Markdown-Block**. Der längste Text
(`guided.step3_preview_caption`, i18n.py:211) ist ein ~110-Wörter-Absatz mit sieben Aussagen (Farbe, Kürzel,
Hover, roter Rand, grauer Rand, schwarzer Rand, Kollisionsinfo). Betroffen sind insgesamt 7 Popover
(`conflicts.groups_caption`, `guided.step3_preview_caption`, `guided.module_status_caption`,
`sidebar.data_description`, `sidebar.zusatzmodule.description`, `dashboard.attendance.caption`, Quickstart).
Welcher genau „erschlagend“ war, ist offen; der Vorschau-Text ist der wahrscheinlichste Kandidat (D4).

**Soll: einheitliche Hilfe-Struktur** statt einzelner Textkosmetik:

- **Vorlage:** 1 Satz „Worum geht’s“ (≤ 20 Wörter) → Abschnitte mit **fetten Zwischentiteln** → **Stichpunkte**,
  je maximal eine Aussage → optional „Gut zu wissen“ am Ende. Gesamtlänge ≤ ~80 Wörter pro Popover.
- **Legenden als Liste/Tabelle statt Fliesstext.** Beispiel Vorschau:

  > Deine Auswahl ist **farbig**, alles andere hellgrau.
  > **Ränder**
  > - 🔴 roter Rand: Prüfung aus deiner Auswahl
  > - ⚪ grauer Rand: Prüfung, die du nicht gewählt hast
  > - ⚫ schwarzer Rand: Terminkonflikt (Maus darüber zeigt den Konfliktpartner)
  > **Tipp:** Maus über ein Feld zeigt den vollen Kursnamen.

- Technisch: `_help_popover(body)` bleibt abwärtskompatibel; die Struktur steckt in den i18n-Texten (Zeilenumbrüche,
  Listen). Optional kleine Hilfsfunktion `_help_sections(lead, {titel: [punkte]})`, die Markdown erzeugt, damit
  Struktur nicht pro Text neu erfunden wird.
- Popover-Breite und Zeilenhöhe im Dark-/Light-Mode prüfen.
- Alle drei Sprachen anpassen (Key-Parität).
- **Guard-Test:** `tests/test_i18n.py` um einen Test ergänzen, der für alle `*_caption`/`*description`-Hilfetexte eine
  Maximallänge und das Vorhandensein von Absätzen/Listen prüft (verhindert, dass wieder Textwände entstehen).

**Akzeptanz:** Kein Hilfetext > 80 Wörter; jede Legende ist als Liste lesbar; P1 empfindet „nicht mehr erschlagend“.

---

### F5: Konfliktanalyse auffindbar machen

**Ist-Zustand.** Tab-Reihenfolge: Geführte Planung · Dashboard · Wochenplan · Konfliktanalyse. Die Tableiste liegt oben;
wer in „Geführte Planung“ bis zur Vorschau gescrollt hat, sieht sie nicht mehr. Im Vorschau-Abschnitt gibt es nur einen
Satz-Hinweis auf den Tab (`guided.step3_preview_conflict_caption`). Das entspricht dem offenen Punkt 1 im
UX-Plan („Konflikte am Ort der Auswahl sichtbar machen“, Status ⬜ Offen, `docs/UX-OPTIMIERUNGEN-README.md`).

**Soll (zwei ergänzende Massnahmen):**

1. **Konflikt-Karte direkt unter der Stundenplan-Vorschau** (Schritt 3), im selben Tab:
   - Status in einer Zeile: „✅ Keine Terminkonflikte“ bzw. „⚠️ 2 Konflikte in deiner Auswahl“.
   - Bei Konflikten die ersten 3 Paare als Klartext (Wiederverwendung `_conflict_pair_sentences`, `app.py:2638`)
     und „Alle Details im Tab *Konfliktanalyse*“.
   - So ist die Information **dort, wo man sie braucht** (P1: „direkt unter dem Stundenplan“), ohne die komplette
     Analyse zu duplizieren.
2. **Tableiste beim Scrollen sichtbar halten** (CSS `position: sticky` für `[data-baseweb="tab-list"]`, mit
   Hintergrundfarbe aus den `--zp-*`-Tokens, damit der Dunkelmodus stimmt). Löst „versteckt sich ganz oben“
   generell, auch für Dashboard/Wochenplan.

**Verworfen:**
- *Tab nach vorne sortieren:* Die Reihenfolge ist schon logisch (Plan → Konflikte); das Problem ist die Sichtbarkeit.
- *Anzahl im Tab-Titel („⚠️ Konfliktanalyse (2)“):* Die Auswahl ist beim Zeichnen der Tableiste noch nicht bekannt
  (wird erst im ersten Tab berechnet) und wäre einen Rerun veraltet. Genau dieser Fehlertyp ist im Projekt schon
  mehrfach aufgetreten.
- *Konflikttab komplett in „Geführte Planung“ einbetten:* macht den Tab überlang.

**Akzeptanz:** Direkt unter der Vorschau ist der Konfliktstatus sichtbar; die Tableiste bleibt beim Scrollen im Bild.

---

### F7: Excel nach Datum sortiert (und Excel-tauglicher)

**Ist-Zustand.** `prepare_timetable_for_export()` (`export.py:210`) übernimmt die **Reihenfolge der Auswahl**, also nach
Modul gruppiert. Die ICS-Datei ist dagegen schon chronologisch sortiert. Zusätzlich: „Datum“ wird als **Text**
`"%Y-%m-%d"` geschrieben (Excel kann dann nicht richtig filtern/sortieren), „Von/Bis“ ebenfalls als Text, Spaltentitel
`Pruefung` ohne Umlaut, Modul-Nr steht ganz links statt Datum.

**Soll.**

- **Sortierung:** nach (Datum, Startzeit, Modulname); Termine ohne Datum ans Ende.
- **Blatt 1 „Stundenplan“ (chronologisch)** als Hauptansicht; **Blatt 2 „Nach Modul“** mit der bisherigen Gruppierung
  (wer gern nach Modul schaut, verliert nichts).
- **Spaltenreihenfolge für Einsteiger:** Datum · Tag · Von · Bis · Modul · Raum · Dozent:in · Prüfung · ECTS · Typ ·
  Modul-Nr · Kurs-Nr · Quelle. Neu dazu: **KW** (Kalenderwoche).
- **Echte Excel-Datentypen:** Datum als Datum (Format `TT.MM.JJJJ`), Zeiten als Zeit (`HH:MM`). Damit funktionieren
  Sortieren/Filtern in Excel.
- **Komfort:** Kopfzeile fett + fixiert (Freeze Panes), Autofilter, Prüfungszeilen dezent hervorgehoben,
  Spaltenbreiten wie bisher. Header „Prüfung“ mit Umlaut.
- Die bisherige Spaltenbreiten-Logik nutzt `astype(str)`; mit echten Datumstypen anpassen (Breite fix/formatbasiert).
- `generate_excel_download()` bekommt optional mehrere Blätter (oder eine zweite Funktion), die Schnittstelle zum
  Aufrufer in `render_export_section()` bleibt ein einzelner Download-Button.

**Tests** (`tests/test_export.py`): Sortierreihenfolge (inkl. undatiert zuletzt, gleiche Zeit), Datentypen der Zellen
nach dem Excel-Roundtrip, zweites Blatt vorhanden, Zusatzmodul-Kennzeichnung bleibt.
Bestehende Roundtrip-Tests, die Text-Datumswerte erwarten, anpassen.

**Akzeptanz:** Excel öffnet sich chronologisch, Datum lässt sich in Excel sortieren/filtern, ohne dass jemand eine Formel
oder Sortierung anwenden muss.

---

### F9: A11-1/-2 vs. A11-3/-4 – ein einheitliches Komponenten-Muster

**Ursache (aus dem Code, `app.py:4965–5065`).** Innerhalb eines gewählten Moduls entscheidet die **Datenstruktur**
darüber, welches Widget erscheint:

| Fall | Heutiges Widget | Konsequenz |
|---|---|---|
| Bestandteil hat **1 Variante** (z. B. A11-3, A11-4: keine Gruppen) | Checkbox „*A11-3* in Auswahl übernehmen“ | Man kann den Bestandteil abwählen. |
| Bestandteil hat **≥ 2 Gruppen** (z. B. A11-1/-2 mit Gruppe A/B) | Multiselect „*A11-1* – Gruppen/Varianten“ | Es gibt **keine** Möglichkeit, den ganzen Bestandteil abzuwählen; leere Auswahl ergibt „Unvollständig“. |

Das sind zwei verschiedene Bedienmuster für dasselbe Konzept („Bestandteil eines Moduls“), und die Beschriftung zeigt
zudem den rohen Kurs-Key (`A11-3`) statt einer verständlichen Bezeichnung. Genau das beschreibt P2.
(Hinweis: Die lokale Real-Datei *HS26* enthält kein A11; es stammt vermutlich aus der FS-Liste. Vor dem Umbau ein
Fixture mit „2 Bestandteile mit Gruppen + 2 ohne“ ergänzen, damit der Fall testbar ist.)

**Soll: ein einziges, einheitliches Muster pro Bestandteil.**

```
Modul A11 – Beratung                    (4 Bestandteile · alle vorgewählt)
  ☑ A11-1 · Sucht                         ← immer dieselbe Checkbox
        Deine Gruppe:  [Gruppe A] [Gruppe B]   ← nur wenn es Gruppen gibt, eingerückt, nur wenn angehakt
  ☑ A11-2 · Familie
        Deine Gruppe:  [Gruppe A] [Gruppe B]
  ☑ A11-3 · Onlineberatung
  ☑ A11-4 · …
  Hinweis: Hake ab, was du nicht besuchst. Wenn du deine Gruppe schon kennst, wähle sie aus.
```

- Jeder Bestandteil hat **dieselbe Checkbox**; Gruppenwahl ist eine **Verfeinerung darunter**, kein Ersatz.
- Beschriftung: „**Kurs-Nr · Bezeichnung**“ (Anlassbezeichnung aus den Daten), nicht der interne Key.
- Kurzer, erklärender Satz oben im Expander („Alle Bestandteile sind vorgewählt …“), damit klar ist, warum
  manche Gruppen haben und manche nicht.
- Wording vereinheitlichen: „Gruppen/Varianten“ → „Deine Gruppe“.
- Ausgeschlossene Bestandteile nutzen weiter denselben Mechanismus (`excluded_module_components`, Key
  `"<modulkey>::<familienkey>"`), gelten jetzt aber auch für Gruppen-Bestandteile. Beim Abhaken eines Gruppen-Bestandteils
  zählt er **nicht** als „offene Wahl“ (heute: Unvollständig).
- Die Komponenten-Tabelle („Pflicht/Wahl/Abgewählt“) bekommt dieselbe Begrifflichkeit.

**Risiken:** Die Funktion ist die komplexeste im Projekt (Doku `app.py:4240–4271`). Änderungen nur im Block
`app.py:4965–5065`; die Persistenz-Keys (`variant_multi::…`, `include_component_…`) bleiben **namensgleich**, damit
bestehende Session-States nicht brechen. Die Logik „STANDARD-Zeilen neben Gruppen sind gemeinsame Sitzungen“
(`_selectable_group_names`) und die Parallel-Angebote-Warnung bleiben unverändert. Neuer, **reiner Hilfsfunktions-Test**
für die Auswahlberechnung (Eingabe: Familien/Varianten/Exclusions → ausgewählte Zeilen), damit nicht nur im Browser
geprüft wird.

**Akzeptanz:** Alle Bestandteile eines Moduls sehen gleich aus; jeder lässt sich abwählen; Gruppen sind klar als
Zusatzwahl erkennbar.

---

### F10: Tage in der Stundenplan-Vorschau übersichtlicher

**Interpretation (bitte bestätigen, siehe D3).** „Anklicken von bestimmten Tagen“ passt am besten auf den Tab
**Wochenplan → „Tagesdetails“**: pro Wochentag ein Expander (`app.py:5852–5902`), darin eine Tabelle mit bis zu
**10 Spalten** (Datum, Von, Bis, Modul, Prüfung, Typ, Raum, Dozent:in, Grund, Quelle). Mit aktivierter Abwesenheit
kommen rote Warnboxen dazu, geblockte Tage sind automatisch aufgeklappt. Das wirkt „messy“. Als zweite mögliche Stelle
kommt der **Hover-Tooltip der Semester-Vorschau** in Frage (`app.py:3169–3180`: Name, Datum, Zeit, Raum, plus ein
**leeres** Feld „Kollidiert mit“ bei Nicht-Konflikten).

**Soll – Wochenplan-Tagesdetails:**

- **Ein Tag auf einmal statt fünf Expander:** Tag-Auswahl als Pills/Segment-Leiste „Mo (3) · Di (2) · Mi · Do (1) · Fr“
  (Anzahl der Termine im Label), Standard = erster Tag mit Terminen oder der meistbelegte. Darunter nur die
  Einträge dieses Tages. (Streamlit ≥ 1.40 hat `st.segmented_control`/`st.pills`; sonst `st.radio(horizontal=True)`.
  Mindestversion in `requirements.txt` ist 1.32, daher Fallback oder Versions-Anhebung, siehe D5.)
- **Tageskarten statt Breittabelle:** pro Termin eine kompakte Zeile
  `08:15–12:00 · Kursname · Raum` mit Badges (🔴 Prüfung, ⚠️ Konflikt, 🚫 Abwesenheit) und eingeklappten Details
  (Dozent:in, Typ, Quelle). Die Spalte „Datum“ entfällt, wenn nur eine Woche gewählt ist (konstant).
- **Reihenfolge der Information:** Zeit → Was → Wo → Besonderheit. Rare Felder (Typ, Dozent:in, Quelle) nur auf Klick.
- Geblockte Tage bekommen **eine** ruhige Hinweiszeile statt einer grossen roten Box.

**Soll – Vorschau-Tooltip (kleiner Zusatz):** eigenes `hovertemplate` mit 2–3 Zeilen
(**Kursname**, `Di 15.09. · 08:15–12:00 · Raum`, nur bei Konflikt „⚠️ Kollidiert mit …“). Das behebt zugleich den im
Code bereits als „kosmetisch akzeptiert“ vermerkten leeren Konflikt-Eintrag.

**Optional (Stufe 2, nur wenn der Aufwand gewollt ist):** Klick auf eine Zelle der Semester-Vorschau öffnet unter dem
Diagramm ein Detailpanel „Di 15.09.: 2 Termine …“ (`st.plotly_chart(..., on_select="rerun")`). Erst nach Bestätigung
von D3, da neu und mit Versionsabhängigkeit.

**Akzeptanz:** Man sieht pro Tag auf einen Blick, *wann/was/wo*; Details sind nur auf Klick da; weniger als 5 sichtbare
Informationen pro Termin.

---

## 4. Umsetzungsreihenfolge (Phasen)

Reihenfolge nach Wirkung/Risiko, jede Phase einzeln committen und testbar:

| Phase | Inhalt | Warum zuerst/zuletzt |
|---|---|---|
| **P1 – Quick Wins** | F7 Excel-Sortierung + Datentypen · F4 Hilfetext-Struktur (+ Guard-Test) | Klein, risikoarm, sofort spürbar, rein Text/Export. |
| **P2 – Einstieg** | F1/F8 Upload-Karte im Hauptbereich · Sidebar leeren · Erfolgszeile | Grösster Navigations-Hebel; berührt Session-Reset-Logik, deshalb früh, damit der Rest darauf aufbaut. |
| **P3 – Orientierung** | F2 Auswahl-Zusammenfassung + „Weiter“ · F5 Konflikt-Karte + sticky Tableiste | Beide nutzen `selected_modules`/Konfliktberechnung; gemeinsam sinnvoll. |
| **P4 – Konsistenz** | F9 einheitliches Komponentenmuster (inkl. Fixture) | Komplexeste Logik, bewusst isoliert mit eigenen Tests. |
| **P5 – Darstellung** | F10 Tageskarten/Tag-Auswahl · Tooltip-Template | Am grössten im Umfang; am meisten Designentscheid (D3). |
| **P6 – Abschluss** | Doku (README, `docs/UX-OPTIMIERUNGEN-README.md`, `docs/TESTING-README.md`), i18n-Prüfung, Re-Test | Gemäss Projektgewohnheit als eigener Schritt. |

Faustwert Aufwand: P1 ≈ ½ Tag, P2 ≈ ½–1 Tag, P3 ≈ 1 Tag, P4 ≈ 1 Tag, P5 ≈ 1–1½ Tage, P6 ≈ ½ Tag.

---

## 5. Test- und Qualitätsplan

**Automatisiert** (nach jeder Phase): `python -m py_compile src/*.py` und `pytest -q`.

| Bereich | Neue/angepasste Tests |
|---|---|
| Export (F7) | Sortierung, undatiert zuletzt, Zellentypen nach Roundtrip, 2. Blatt, Zusatz-Kennzeichnung |
| i18n (F1, F2, F4, F9) | Key-Parität de/en/fr (besteht bereits), neue Längen-/Struktur-Prüfung für Hilfetexte |
| Komponentenlogik (F9) | Reine Funktion: Familien/Varianten/Ausschlüsse → Zeilen; Fall „Gruppen + keine Gruppen gemischt“; Abhaken eines Gruppen-Bestandteils |
| Zusammenfassung (F2) | Zähllogik (Module/Termine/ECTS/Prüfungen/Konflikte) als Hilfsfunktion |
| Fixtures | Neues fiktives Fixture mit Modul „2 Bestandteile mit Gruppen + 2 ohne“ in `generate_fictional_fixtures.py` (keine echten Namen) |

**Manuell im Browser (Pflicht, Playwright oder von Hand)** – `py_compile`/pytest fangen Layout- und Kontrastfehler nicht ab:

1. Hell **und** Dunkel für Upload-Karte, Zusammenfassung, Konflikt-Karte, sticky Tableiste, Tageskarten, Popover.
2. Mit der **echten** MSc-Datei (lokal, `data/real/`) und der grossen fiktiven BSc-Datei (1182 Zeilen).
3. Szenarien: Upload → Auswahl → Konflikt → Export → Datei entfernen → erneut hochladen; Passerelle mit zwei Dateien;
   „Alle auswählen“ (bekannte Fehlerklasse, Tabs dürfen nicht einfrieren).
4. Bekannte, nicht behebbare Klick-Race in `st.dataframe` ist **kein** neuer Fehler (siehe `docs/TESTING-README.md`).
5. Handy-Breite grob prüfen (Upload-Karte, Tageskarten).

**Re-Test mit den beiden Testpersonen** (auf dem Branch-Deployment): dieselbe Aufgabe wie zuvor, ohne Hilfestellung.

---

## 6. Abnahmekriterien vor dem Merge

- [ ] Alle 8 Verbesserungspunkte (F1, F2, F4, F5, F7, F8, F9, F10) umgesetzt; F3/F6 unverändert intakt.
- [ ] `pytest -q` grün, `py_compile` sauber, i18n de/en/fr vollständig.
- [ ] Browser-Check hell/dunkel mit echten Daten durchgeführt.
- [ ] Beide Testpersonen bestätigen im Re-Test: Upload gefunden, Auswahl „fühlt sich fertig an“, Konflikte gefunden,
      Hilfe lesbar, Excel chronologisch, A11 verständlich, Tagesansicht übersichtlich.
- [ ] Doku nachgeführt; `git status` zeigt keine `data/real/*`-Dateien.
- [ ] Merge nach `main` per PR; Pilot-App erst danach aktualisiert.

---

## 7. Offene Entscheidungen (mit Empfehlung)

| # | Frage | Empfehlung |
|---|---|---|
| D1 | Upload **nur** im Hauptbereich (Sidebar leer/zu) oder zusätzlich in der Sidebar? | Nur Hauptbereich. Ein Ort, eine Wahrheit. |
| D2 | F2: Reicht Zusammenfassung + „Weiter ↓“, oder wird wirklich ein bestätigender „OK“-Button mit eigenem Zustand gewünscht? | Zusammenfassung + „Weiter“. Und die Export-Checkbox sprachlich klar davon trennen. |
| D3 | F10: Ist mit „Vorschau“ der **Wochenplan-Tab (Tagesdetails)** gemeint oder die **Semester-Vorschau** in Schritt 3? Soll es Klick-Details im Diagramm geben (Stufe 2)? | Bei P2 kurz nachfragen. Bis dahin Wochenplan-Tagesdetails + Tooltip-Aufräumen, Klick-Panel zurückstellen. |
| D4 | F4: Welcher Hilfe-Button war konkret „erschlagend“? | Bei P1 nachfragen; Struktur-Vorlage gilt trotzdem für alle 7. |
| D5 | Streamlit-Mindestversion anheben (für `st.segmented_control`/`st.pills`) oder Fallback auf `st.radio`? | Fallback, solange nicht ohnehin aktualisiert wird. `requirements.txt` erlaubt `>=1.32.0`; die in der Shell gefundene Python-Installation hat Streamlit 1.39, also ohne diese Widgets. Vorher prüfen, welche Version Conda-Env und Cloud tatsächlich nutzen. |
| D6 | Excel: Soll das zweite Blatt „Nach Modul“ bleiben oder reicht nur chronologisch? | Beides, kostet kaum Aufwand und nimmt niemandem die gewohnte Sicht. |

---

## 8. Risiken (Kurzfassung)

| Risiko | Gegenmassnahme |
|---|---|
| Uploader-Umbau löst Session-Reset oder Tab-Einfrieren aus (historische Fehlerklasse) | Stabiler Key, kein neues `st.rerun()`, Browser-Test mit „Alle auswählen“ und zwei Dateien |
| F9 berührt die komplexeste Funktion | Persistenz-Keys unverändert, Logik in testbare Hilfsfunktion, isolierte Phase |
| Veraltete Anzeige (Tab-Titel, Zähler) wegen Rerun-Reihenfolge | Zusammenfassung/Konflikt-Karte nur **nach** `render_guided_planning` bzw. innerhalb desselben Blocks berechnen |
| Neue Widgets ohne Theme-CSS (Kontrast im Dunkelmodus) | CSS-Regeln in `_inject_design_system_css()`, Hell/Dunkel-Check |
| Textwände kehren zurück | Guard-Test für Hilfetext-Länge |
| Excel-Datentypen brechen bestehende Tests | Tests gleichzeitig anpassen, Roundtrip prüfen |

---

## 9. Nachtrag: Analyse der FS27-Daten (`Vorlesungsdaten MSc FS27.xlsx`)

Die echte FS27-Liste (382 Termine, 20 Module + 2 Spezialtermine, enthält die Modulgruppe **A11** aus dem Pilot-Feedback) wurde
vollständig durch Loader, Auswahl, Vorschau, Dashboard, Wochenplan, Konfliktanalyse und Export gezogen. Die Datei lädt ohne
Fehler, enthält aber mehrere Sonderfälle, die zu falschen Auswahlen führten. Alle unten genannten sind behoben und getestet.

| # | Befund in den Daten | Auswirkung vorher | Lösung |
|---|---|---|---|
| S1 | „Supervision **Gr.** A–H“, „**Teilklasse** 1–3“, „GR. A“, „Gruppe C **(AAI)**“, „Halbklasse 1 **(Präsentation Nachweise)**“, „Gruppen C“; Trenner `:` / `_` | Keine Gruppe erkannt, alle Parallelangebote in „STANDARD“ gebündelt: bei A11-3 wurden **alle 7 Supervisionsgruppen gleichzeitig** gewählt (21 Termine statt 3) | `_split_course_variant` erweitert (Schlüsselwörter, Trenner, nachgestellte Klammer wird durchgeschaut, „Gr.“ → „Gruppe“) |
| S2 | **Ganzklasse** neben Halb-/Teilklassen (EF11-2, A11-6, HS26 F9-1/KP12-2) | „Ganzklasse“ war eine *wählbare* Gruppe; wer nur „Gruppe A“ wählte, verlor die Ganzklasse-Termine | Ganzklasse gilt wie „STANDARD“ als gemeinsam (`_COMMON_VARIANTS`) |
| S3 | Zwei **unabhängige Wahlarten in einem Kurs**: A11-4 (Halbklasse × Supervisionsgruppe), HS26 EF12-1 (Durchführung × Gruppe darin) | Eine gemeinsame Liste, bei EF12-1 14 „Gruppen“-Termine für alle gebündelt | Pro Wahlart ein eigenes Auswahlfeld („Deine Halbklasse“, „Deine Gruppe“ …); Zeilen werden nach allen Wahlarten gefiltert (`_component_group_dimensions`, `_component_selected_rows`) |
| S4 | Parallelangebote nur im **Titel**: ZRM-Grundkurs „(Maike Vogel)“ …, „Qualitativ (Mugier)“ / „Quantitativ (Ulrich)“, AFK-Kolloquium je Institut | Alles gebündelt, Student bekommt sämtliche Durchführungen | `_family_variant_overrides`: gemeinsames Titelpräfix je Kurs, Rest wird zur Gruppe; nur bei ≥ 2 verschiedenen Resten (ein einzelner Zusatztitel wie „Fragestunde freiwillig“ bleibt ein normaler Termin) |
| S5 | Prüfung mit Gruppenbezug: „EF11-1 … Durchführung 1 / Prüfung“ | Beide Prüfungen immer dabei | Prüfungen folgen der gewählten Gruppe und dem Bestandteil (abgewählter Bestandteil → keine Prüfung) |
| S6 | Spalte „Prüfung“ = **„Nachweis“** (F13-1) | Nicht als Prüfung erkannt | `Nachweis`/`Leistungsnachweis` (Spalte und Titelsuffix) zählt als Prüfung; „(ohne Nachweis)“ bleibt normaler Termin |
| S7 | Kein ECTS-, kein Raum-Spalte | „… · **0 ECTS** …“, Spalte aus Nullen, „N/A“ in 382 Excel-Zellen, „ECTS: 0“ in jedem ICS-Termin | ECTS-Angabe/-Spalte nur wenn bekannt; Raum „N/A“ im Excel leer |
| S8 | **Doppelte Zeile** (EF11-2 Ganzklasse 14.04.) | Termin zählt doppelt, doppelt im Export | Loader entfernt exakt identische Zeilen (mit Hinweis) |
| S9 | Titel beginnen mit der Kurs-Nr („A11-1 Beratung …“), Modul „A11“ hiess wie sein erster Kurs | „A11-1 - A11-1 Beratung …“ in Legende/Konflikten, „A11 - A11-1 Beratung bei …“ als Modultitel | Code wird nicht doppelt gezeigt; Modul zeigt die Titel seiner Kurse; Titel mit falschem Code (EF11-2 heisst „EF11-1 …“) wird bereinigt |
| S10 | **Spezialtermine** ohne Modul-Nr (Diplomfeier 22.09.) | „22 Module“ (2 sind Veranstaltungen), Semester „bis 22.09.2027“ | Zählen nicht als Modul und bestimmen nicht das Semesterende |
| S11 | Mehrere **Prüfungstermine mit gleichem Titel** (OEB11-1: 6 Halbtage, A11-5: vormittags/nachmittags) | Alle zählen als Prüfung, ohne Hinweis | Quelle nennt kein Zuteilungsmerkmal → alle bleiben, aber Hinweis „oft Zeitfenster, myZHAW prüfen“ |
| S12 | Dozent:in-Zellen mit mehreren Personen („A & B“, „A; B; C“) | Filter bot nur Kombi-Strings an | Filter pro Person (`_lecturer_names`) |
| S13 | CSS: leeres Eingabefeld des Multiselects lag **opak über dem ersten Chip** | Erster Chip links abgeschnitten („ruppe A“) in *jedem* Multiselect | `[data-baseweb="select"] input {background: transparent}` (Fehler bestand schon vorher, nur bei vielen Gruppen auffällig) |

**Bewusst nicht geändert:** der Semesterraster zeigt nur Wochen mit Terminen (KW 26 → KW 38 liegt direkt nebeneinander, wenn die
Diplomfeier gewählt ist); „Fragestunde freiwillig“ bleibt ein normaler Termin (die Quelle markiert Freiwilligkeit nur im Titel).

### 9.1 Unsichere Angaben ehrlich kennzeichnen (Folgerunde)

Der Planer ist ein Studierendenprojekt ohne Gewähr. Wo die Daten etwas nicht sicher hergeben, steht deshalb eine vorsichtige
Formulierung („sollte“, „könnte“, „vermutlich“) mit Verweis auf die offiziellen Stellen (Ankündigung in der Vorlesung, myZHAW):

| # | Unklarheit | Umsetzung |
|---|---|---|
| U1 | Mehrere Prüfungstermine gleichen Titels (Vermutung: **Einzelprüfungen mit Zeitslots**, die erst später zugeteilt werden – nicht bestätigt) | Hinweis in der Geführten Planung; im Kalender „⚠️ Pruefung (Slot offen)“ + Beschreibung; Spalte „Hinweis“ im Excel; Hinweis im Export-Bereich. Alle Termine bleiben in der Auswahl (nichts wird geraten oder zusammengelegt) |
| U2 | Konflikt mit einem solchen Prüfungstermin | Konfliktsatz bekommt den Zusatz „Könnte sich erübrigen …“ (`tentative`), nur bei mehreren Terminen gleichen Titels |
| U3 | Gruppe noch nicht gewählt | Bestehender Hinweis ergänzt: Kalender- und Exceltermine tragen „Gruppe noch nicht gewählt … bitte neu exportieren“ |
| U4 | Fachbegriffe Halbklasse / Teilklasse / Durchführung | Eigener Hilfetext pro Auswahlfeld, mit Hinweis wo die Einteilung zu finden sein sollte |
| U5 | Gewähr | ICS-Kalenderbeschreibung: „Angaben ohne Gewähr … massgebend sind myZHAW und die Ankündigungen in der Vorlesung“ |

Nicht umgesetzt (bewusst): Prüfungstermine automatisch zu einem Fenster zusammenfassen – ohne Bestätigung durch den Studiengang
wäre das geraten; „Pflichtmodul“ ohne Studienjahr bleibt unkommentiert.

### 9.2 Rückmeldung einer dritten Person: „A11 hat nur den Kurs A11-1“

Getestet wurde der alte `main`-Stand. Dort hiess die Modulzeile „A11 - A11-1 Beratung bei problematischem Medienumgang“ (Titel des ersten Kurses),
die übrigen Kurse (A11-2 … A11-7) waren zwar da (Spalte „Kurse“ = 7, Auswahl darunter), aber nicht erkennbar. Auf diesem Branch teils schon
durch S9 behoben (Modul zeigt die Titel seiner Kurse). Zusätzlich: Spalte **„Enthaltene Kurse“** (alle Kurs-Nummern), Erklärsatz über der Tabelle
(„Ein Modul kann mehrere Kurse enthalten … darunter siehst du alle seine Kurse und kannst einzelne abwählen“), Modultitel auf 80 Zeichen gekürzt.
Kurse lassen sich weiterhin über die Filter „Suche Kurs-Nr“ / „Kursname“ finden.

### 9.3 Darstellung Module mit mehreren Kursen/Gruppen (Etappe A)

Gruppenwahl als **Pills** statt Mehrfachauswahl-Chips (alles auf einen Blick, bei 8 Gruppen kompakt). Nichts angetippt = Gruppe noch offen, alle Termine dabei (gleicher Zustand wie früher "alle vorgewählt"); ein Tipp auf die eigene Gruppe genügt. Pro Kurs ein **Status-Abzeichen** (Symbol + Text, nie nur Farbe): grau = nicht dabei, orange = Gruppe offen, grün = gewählt. Abschnitte "Hier musst du wählen (n)" zuerst, "Pflichtteile (n)" danach. Die Zusammenfassungstabelle am Ende entfällt (Abzeichen zeigen dasselbe). Auswahllogik unverändert (`_component_selected_rows`).

### 9.4 Weniger Symbole

Rückmeldung: zu viele bunte Emojis. Jetzt nur noch schlichte Textzeichen (✓ ⚠ ✕) und das 🎓-Kennzeichen für Zusatzmodule; Tabs, Kartenköpfe, Überschriften, Toasts (Material-Icon) und Expander ohne Bild-Emoji.

### 9.5 Grosse Module, Export-Reiter, PDF-Planübersicht (Dezember 2026)

- **Grosse Module (A11):** Wer A11 wählte, hatte automatisch alle 7 Kurse in Vorschau und Konfliktanalyse (die Abwahl steckte im
  eingeklappten Aufklapp-Menü) - dadurch Dutzende Scheinkonflikte zwischen Kursen, die niemand besucht. Ab 5 Kursen
  (`BIG_MODULE_MIN_COMPONENTS`) starten die Kurse jetzt **abgewählt**, das Menü ist offen, ein Hinweis erklärt es; erst angehakte
  Kurse erscheinen in Vorschau/Konflikten/Export. Der Prüfungs-Slot-Hinweis berücksichtigt nur gewählte Kurse.
- **Export-Reiter:** Der Export hing unterhalb der Tab-Inhalte und wurde nicht gefunden. Jetzt eigener Reiter "Export" (nach
  "Konfliktanalyse"), mit Rückblick auf Module/Kurse, ICS (Outlook) zuerst, Excel danach. Die Bestätigungs-Checkbox
  "Planung abgeschlossen" ist entfallen (Export sofort ab der ersten Auswahl).
- **PDF-Planübersicht:** `src/plan_document.py` (+ eigener Mini-PDF-Writer `src/pdf_writer.py`, da keine PDF-Bibliothek im Projekt ist
  und keine neue Abhängigkeit hinzukommen sollte). Fertig und getestet, per `SHOW_PLAN_DOCUMENT_EXPORT` seit Dezember 2026 sichtbar (als "Zusammenfassung" im Export-Reiter).
- **Nebenbefund:** `find_time_conflicts` konnte bei datierten + undatierten Zeilen am selben Wochentag abstürzen (behoben).

