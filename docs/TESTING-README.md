# Testing Guide

This project has an automated pytest suite (`tests/`) covering the data
pipeline, domain model, conflict logic, export logic, and translations -
everything that sits behind the Streamlit UI, plus (since the 2026-12 split of `src/app.py` into small modules) direct tests for each UI module - see the last section.

## Running the tests

```bash
# from the repo root, with the project environment active
pytest -q
```

Prerequisites: `pytest` must be installed (it is listed in
`requirements.txt` / `environment.yaml`; if your environment was created
before it was added, run `pip install pytest`).

`tests/conftest.py` adds `src/` to `sys.path` automatically, so tests can
do `from data_loader import load_schedule_from_dataframe` etc. directly,
matching how `src/app.py` itself imports its sibling modules (flat
imports, no package structure - see the "Architektur" section of the main
README).

## Test files and what they cover

| File | Covers | Style |
|---|---|---|
| `tests/test_models.py` | `src/models.py` - the `ZHAWModule` Pydantic model: weekday/time/date parsing and their many accepted formats, ECTS bounds, exam-flag inference, attendance-percentage parsing, `duration_minutes`, `to_ui_dict()`. | Narrow unit tests, one `ZHAWModule` built per test via a `make_module(**overrides)` helper. Exam detection by title: sessions ABOUT exams (Prüfungseinsicht, Fragestunde Prüfungen und Noten, Prüfungsvorbereitung, Besprechung) are not exams, real titles and compounds such as Zwischenprüfung stay exams, an explicit flag column wins. |
| `tests/test_scheduler.py` | `src/scheduler.py`'s `find_time_conflicts` - the active conflict-detection algorithm (the rest of that file is unused legacy code, see its module docstring). Overlap math, same-date vs. same-weekday matching, duplicate-row suppression, pair de-duplication, and that a conflict between a main-list and a Zusatzmodul (Passerelle supplementary module) is caught exactly like any other conflict. Also covers `find_critical_first_session_conflicts` - the Passerelle "don't miss a course's 1st/2nd session" narrowing used by the Konfliktanalyse/Dashboard "kritische Ersttermine" cards: session-position counting per course family (via an injected `family_key` callable, keeping this module decoupled from app.py's title-parsing rules), exam/undated-row exclusion from that counting, and the Zusatzmodul-involvement gate (pure Master↔Master conflicts are never flagged here). | Narrow unit tests with 2-3 hand-built modules per test. |
| `tests/test_export.py` | `src/export.py`'s building blocks in isolation: RFC5545 text escaping and line folding, the dependency-free Europe/Zurich -> UTC DST conversion (including the March/October transition boundaries), UID slugification, event-title marker logic (exam / missing-date), the Excel export round-trip, a few ICS structural edge cases (empty selection, `TRANSP` for real vs. placeholder events), and the Zusatzmodule export tagging (Excel "Quelle" column, ICS "Zusatzmodul (Passerelle)" description line). | Narrow unit tests against small hand-built `ZHAWModule` lists. Calendar appearance: readable categories ("ZHAW Unterricht"/"ZHAW Prüfung" + course code), one CSS3 COLOR per course (natural order of the codes, red for exams), STATUS:TENTATIVE for unsure events, calendar name/colour hints, the day-before reminder first (Outlook reads only the first VALARM). |
| `tests/test_i18n.py` | `src/i18n.py` - most importantly, that the `de`/`en`/`fr` translation blocks define **exactly the same set of keys** (catches translation drift), plus `get_text()`'s fallback chain and placeholder formatting. | Consistency checks + narrow unit tests. Also hygiene: no key defined twice in a language block (a duplicate silently overrides), and every key is used somewhere (dead texts are deleted from all three languages). |
| `tests/test_data_loader.py` | The **full import pipeline** end-to-end: `data_loader.load_schedule_from_dataframe` against all three original fictional fixture files (header-banner detection, column aliasing incl. alternate/English headers, mixed date formats, weekday/multi-lecturer/placeholder parsing), the `MissingColumnError`/`DataLoaderError` structural-failure paths, deriving `wochentag` from `datum` when no weekday column exists at all, the `ist_zusatzmodul` flag being set correctly per upload path, plus regression tests for two real bugs found and fixed in this codebase (see below) and an integration check that the ICS export never silently drops a selected module. | Integration-style, built on module-scoped fixtures loading `vorlesungsverzeichnis_fiktiv.xlsx`, `edge_cases_fiktiv.csv`, and `vorlesungsverzeichnis_passerelle_fiktiv.xlsx` once per test session. A weekday that contradicts the date is replaced by the date and reported (`stats["weekday_corrected"]`). |
| `tests/test_zusatzmodule_fixtures.py` | The same full import pipeline **at realistic real-world scale**, against the large-scale/scenario fixtures described in "Test data" below (full-size fictionalized Bachelor/Master catalogs, an engineered cross-catalog conflict pair, an engineered Modul-Nr collision pair): row counts surviving import, weekday derivation across the *entire* real date range, every real `Modulart` value, both real "parallel offerings" patterns (labeled `- Gruppe a..h` and unlabeled/ambiguous - see `app._has_undistinguished_parallel_offerings`), `ist_zusatzmodul` tagging, cross-catalog conflict detection end-to-end (not hand-built `ZHAWModule`s, plus that the same engineered conflict pair is also caught by `find_critical_first_session_conflicts` as a critical first-session conflict), the Modul-Nr-collision data-layer contract, Excel/ICS export at ~1500 combined rows, and (skipped unless `data/real/` is present locally) a direct diff against the real files proving no real name/module code/title leaked into the committed fixtures. | Integration-style, built on module-scoped fixtures loading the six fixtures generated by `tests/fixtures/generate_fictional_fixtures.py`. |
| `tests/test_zusatzmodule_allowlist.py` | The (currently disabled) Modul-Nr/Kurs-Nr allowlist pre-filter for the Zusatzmodule upload - see `src/data_loader.py`'s "ZUSATZMODULE-VORFILTER" section and `settings/zusatzmodule_allowlist.json`. Covers: loading/normalizing the JSON settings file (missing file, malformed JSON, non-object JSON, deduplication all degrade to an empty/`None` result rather than raising), the row-filtering logic in isolation, that the feature is a complete no-op with the shipped default (`ZUSATZMODULE_ALLOWLIST_ENABLED = False`), and - via `monkeypatch` - the future "flipped on" behaviour (filters the Zusatzmodule upload, never the main upload, falls back to unfiltered if the settings file is missing). | Narrow unit tests plus a few `monkeypatch`-based end-to-end calls through `load_schedule_from_dataframe`. |
| `tests/test_app_helpers.py` | A deliberate, narrow exception to the "`src/app.py` has no automated tests" policy described in "What isn't covered" below: the handful of helper functions added/changed in the 2026-10-12 UX-feedback round(s) that are plain Python needing no real Streamlit session - `_truncate_text`/`_module_legend_label` (chart legend/axis label shortening), `_module_short_code` (Kurs-Nr-aware Schritt-3 tile codes), `_is_pruefungseinsicht` (title-based exam-review detection), `_zusatzmodul_marker`/`_style_source_rows` (the "Quelle" column's BSc/MSc text and its row-tinting), `_semester_grid_figure`/`_mark_exam_sessions`/`_mark_conflicted_sessions` (the Schritt-3 preview grid's week-ordering, Pruefungseinsicht exclusion, and red/black marker-outline logic), `_hidden_selected_count` (the Schritt-2 "N of your selections are hidden by the active filters" hint's counting logic - the one function here that DOES read `st.session_state`, via `.get(...)` only, which works fine outside a real session), and `_weekly_timeline_slots`/`_calculate_module_overlap_summary` (short, chart-only labels for the Wochenplan Gantt chart's on-bar text and the Dashboard overlap chart's axis, added after a user reported full course names still appearing directly on chart bars/axes despite the earlier legend-truncation round). Imports `src/app.py` directly (every other file here imports a narrower backend module) - see that test file's module docstring for why that's safe. | Narrow unit tests, same `make_module(**overrides)` helper pattern as `test_models.py`/`test_scheduler.py`; a couple of tests build a minimal `plotly.graph_objects.Figure` directly instead of a `ZHAWModule` list, to test the marker-overlay functions without going through the full chart-building function; the `_hidden_selected_count` tests use an autouse fixture to set/clear the relevant `st.session_state` keys around each test so they can't leak into each other. The feedback QR code is generated locally (no third-party QR service in the page). |
| `tests/test_deployment_config.py` | Not application code at all - `requirements.txt`/`environment.yaml` themselves. Added after a real incident where `requirements.txt` was missing the `numpy<2.0` pin that `environment.yaml` carries (lost in an earlier cleanup commit, invisible locally since the hand-curated conda env never re-resolves dependencies) - Streamlit Community Cloud builds from a fresh `pip install -r requirements.txt`, not from `environment.yaml`, so a drift here can break or silently misbehave on Cloud while every local/CI run (inside the already-correct conda env) stays green. Parses both files and checks their version pins/constraints stay consistent with each other. Since 2026-12-17 the numpy pin is the other way round: no `<2` cap is allowed, because Cloud builds with Python 3.14 (no numpy 1.x wheels) and the cap broke the pyarrow import there. | Config-parsing assertions, no app code imported. |
| `tests/test_upload_guard.py` | Upload guard: `data_loader.validate_upload` (size, type vs. content, zip bombs), the `.streamlit/config.toml` `maxUploadSize` = `MAX_UPLOAD_MB` consistency check, and the guard's behaviour through `app.handle_file_upload`. |
| `tests/test_audit_hardening.py` | Findings of the 2026-12 quality audit: CSV encodings/delimiters (cp1252, UTF-16, BOM), row limit, control-character cleaning, ECTS text variants, a rejected upload leaving no half-loaded state (and the stored failure marker), no exception text shown to users, ICS line-break injection, Excel formula injection, per-format export errors, sweep-based conflict search checked against the former brute-force result (random data, order included) plus `max_pairs` and a speed bound, undecided-group detection with two kinds of choice, and an AppTest regression for the absence period after a new file from another semester. |

| `tests/test_language_state.py` | `src/language_state.py`: choices stored in widget state survive a de/en/fr switch (single values, lists such as the weekday filter, the per-half-day dictionary, editor keys that must be reset), unknown values and an unchanged language are left alone, plus an AppTest regression for the whole round trip. |
| `tests/test_export_tab_and_big_modules.py` | The Export tab with AppTest: no confirmation gate, nothing offered without a selection, the PDF offered by default and removable with `SHOW_PLAN_DOCUMENT_EXPORT`, the sidebar placement, plus the big-module rule (modules with 5+ courses start unticked) and the A11 phantom-conflict regression. |
| `tests/test_export_tab_ux.py` | What a student sees in the Export tab: "all set" line vs. warnings for clashes / undecided groups / undated sessions above the downloads, downloads before the collapsed details, the calendar how-to, the calendar entry count, semester-based file names (`course_logic.semester_label`), the language note outside German. |
| `tests/test_plan_document.py`, `tests/test_pdf_writer.py` | The PDF plan overview (`src/plan_document.py` on `src/pdf_writer.py`): structure and numbers of the plan summary (open groups are not counted as booked), wording of notes and exam/lecturer/room texts, page layout rules (keep-with-next, boxes), and the dependency-free PDF writer (valid file structure, text encoding, page breaks). Multi-line table cells stay one line per weekly window (regression: line breaks once collapsed into spaces), contents line on page 1, running title from page 2, every course colour readable with white text. |
| `tests/test_wake_streamlit.py` | The keep-alive helper for the hosted app (`docs/STREAMLIT-WAKE-README.md`). |

| `tests/test_export_consistency.py` | Excel, calendar (ICS) and PDF plan overview must agree for the same selection: every module of the fictional catalogues (and, if present, of the real lists in `data/real/`) is exported all three ways and compared (entry counts, undated rows, exam reminders, every course in the PDF text, same clashing course pairs as the conflict search). Also: the hand-written Europe/Zurich -> UTC rule against the IANA database for every quarter hour 06:00-23:00 of 2025-2030, RFC 5545 structure of the calendar file (required fields, unique UIDs, DTEND after DTSTART, all-day placeholders, alarms Outlook accepts), and hostile text (formulas, line breaks, control characters, bidi, emoji) staying data in all three formats. |
| `tests/test_guided_planning_flow.py` | The guided planning screen after `render_guided_planning` was split into step functions: all three selection modes, switching back and forth, no matches, the per-module remove button, blocked weekdays and the absence period. These tests pass unchanged on the code before and after the split. |
| `tests/test_static_checks.py` | Runs ruff's Pyflakes rules (undefined names, unused imports/variables) over `src` and `tests`. Skipped when ruff is not installed (developer tool, not in `requirements.txt`). Run it by hand with `python -m ruff check --select F src tests`. |

Rule of thumb used when writing these: if a test needs to construct a
`ZHAWModule` directly to isolate one behaviour, it belongs in the
`test_models.py` / `test_scheduler.py` / `test_export.py` style (narrow,
fast, no file I/O). If a test is really about "does a realistic uploaded
file survive the whole pipeline", it belongs in `test_data_loader.py`
against the shared fixture - unless it's specifically about the
Zusatzmodule/Passerelle feature at realistic scale or a cross-catalog
scenario, in which case it belongs in `test_zusatzmodule_fixtures.py`
instead, to keep that feature's now-large fixture set from crowding out
`test_data_loader.py`'s general-purpose pipeline coverage.

## Test data

Two separate locations, with two very different purposes and git policies
(see the main README's own "Testdaten" section for the short version):

- **`tests/fixtures/vorlesungsverzeichnis_fiktiv.xlsx`** - a fully
  **fictional** dataset (invented module names, course codes, and
  lecturer names) that mirrors the *structure* of a real ZHAW
  "Vorlesungsverzeichnis" export: a title banner row and a note row above
  the real header, the same column names (`SG`, `Lehrperson`, `Tag`,
  `Datum`, `von`, `bis`, `Modul-I`, `Kurs-Nr.`, `Anlassbezeichnung`,
  `Pruefung`, `Modulart`), `N.N.` placeholder lecturers, multi-lecturer
  `"A & B"` strings, sessions that genuinely change weekday/time from
  week to week within the same course (the real-world pattern that makes
  this app's guided planning necessary in the first place - a course is
  *not* simply "every Monday 8-10"), and a few exam rows whose module
  name already ends in `"/ PRUEFUNG"` (a real ZHAW export convention).
- **`tests/fixtures/edge_cases_fiktiv.csv`** - a small, purpose-built
  fictional fixture (3 rows) that deliberately uses a *different* set of
  column headers (`Weekday`/`Start`/`End`/`Course`/`Credits`/`Date`/
  `Room`/`Lecturer`/`Art`) than the primary fixture, to exercise the
  `COLUMN_ALIASES` mapping breadth that the primary (already-German)
  fixture never touches. Also covers mixed date formats in one file
  (`dd.mm.yyyy` and ISO side by side) and a genuinely blank date cell in a
  real multi-row CSV.
- **`tests/fixtures/vorlesungsverzeichnis_passerelle_fiktiv.xlsx`** - a
  fully **fictional** Bachelor-level course catalog (26 rows), fictionalized
  from the structure of a real ZHAW export handed to Passerelle students as
  a second, optional upload. Deliberately has **no weekday column at all** (only
  `Datum`) - by design, to exercise the "derive wochentag from datum" rule
  in `data_loader.load_schedule_from_dataframe`. Also models two different
  "parallel offerings at the same slot" patterns found in the real catalog:
  module `PF3` (six lecturers, no distinguishing suffix in the title at
  all) and module `ANW7` (three lecturers, likewise undistinguished) -
  neither is something `data_loader.py` resolves or deduplicates; the UI
  layer (`app._has_undistinguished_parallel_offerings`, not covered by
  this suite - see "What isn't covered" below) only surfaces a hint about
  the ambiguity instead of silently going on as if it weren't there.

All three fixture files **are committed to git** - they contain no real
personal data, so there's nothing to protect.

- **`tests/fixtures/generate_fictional_fixtures.py`** + the six files it
  writes - a large-scale/scenario expansion of the Zusatzmodule fixtures
  above, added when the feature's test coverage was deliberately broadened
  beyond hand-picked excerpts. Two categories:
  - **Full-scale, real-data-derived**: `vorlesungsverzeichnis_bsc_
    vollstaendig_fiktiv.xlsx` (1182 rows) and `vorlesungsverzeichnis_msc_
    vollstaendig_fiktiv.xlsx` (343 rows) are the *entire* real HS26
    Bachelor/Master catalogs, fictionalized end to end - every Lehrperson,
    Modul-Nr/Kurs-Nr, and Anlassbezeichnung is replaced via a deterministic
    mapping (same real value -> same fictional value every time the script
    is rerun), while scheduling metadata that isn't personally identifying
    (SG, Semester, Datum, von, bis, Modulart, the Pruefung flag/Tag column)
    is kept exactly as in the real export - preserving the real diversity
    (every real `Modulart` value, the real date range, both real
    "parallel offerings" patterns) is the whole point. The generator
    script itself is committed too (it contains no real data, only logic
    and a closed pool of fictional names/titles) so the fixtures' exact
    provenance stays transparent and reproducible; it reads from
    `data/real/` (only present locally, never in git/CI - see below) and
    is a no-op for this pair of fixtures if those files aren't there.
  - **Hand-engineered, NOT derived from real data**: `vorlesungsverzeichnis_
    konflikt_hauptliste_fiktiv.xlsx` + `..._zusatzliste_fiktiv.xlsx` (one
    guaranteed cross-catalog time conflict, one guaranteed non-conflict) and
    `vorlesungsverzeichnis_modulnr_kollision_hauptliste_fiktiv.xlsx` +
    `..._zusatzliste_fiktiv.xlsx` (the two catalogs coincidentally reusing
    the same Modul-Nr). A real catalog, even fictionalized,
    can't reliably guarantee a specific condition like "these two rows must
    overlap" - these four files always regenerate, independent of whether
    `data/real/` exists.

  Run `python tests/fixtures/generate_fictional_fixtures.py` to regenerate
  all six (e.g. after a newer real export replaces the files in
  `data/real/`) - see the script's own module docstring for the full
  fictionalization rules.

- **`data/real/`** - not a fixture at all: a place to drop *your own real*
  exported Excel file for manual local testing. This folder has its own
  `.gitignore` (`*` / `!.gitignore` / `!.gitkeep`) and the root
  `.gitignore` explicitly re-includes the folder itself so that nested
  `.gitignore` can take effect - net result: nothing you put in
  `data/real/` other than those two dotfiles can ever be committed. Use
  this to sanity-check the app against your actual timetable without any
  risk of that data ending up in the repository (see README.md
  "Datenschutz").

If you need a *new* fixture (e.g. to reproduce a bug against a specific
column layout), regenerate or add another fictional `.xlsx`/`.csv` under
`tests/fixtures/` the same way - fabricate the data, never anonymize a
real export by hand (too easy to miss something).

## Regression tests worth knowing about

Two real, previously-shipped bugs are specifically guarded against so
they can't silently come back:

1. **`tests/test_data_loader.py::test_row_without_any_date_is_kept_not_dropped`**
   and **`tests/test_models.py::test_pandas_nat_date_becomes_none`** -
   `pandas.NaT` (pandas' "missing datetime" value) satisfies
   `isinstance(v, datetime)` in Python, so an earlier version of
   `ZHAWModule`'s date validator called `NaT.date()`, which returns `NaT`
   again rather than raising - this made Pydantic's core validator throw
   an opaque `TypeError` instead of cleanly producing `datum=None`, which
   in turn made the data loader silently discard the **entire row** (not
   just the date) since a `TypeError` isn't a `ValidationError` and wasn't
   caught by the row-level retry logic.
2. **`tests/test_data_loader.py::test_ics_export_includes_every_module`** -
   the ICS calendar export used to skip any module without a `datum`
   entirely. Since every selected module is expected to represent one
   concrete session (see `src/models.py`'s module docstring), this made
   students' calendars silently miss courses. The export now always
   produces one event per selected module - dated sessions as normal
   timed events, anything still missing a date as a clearly-marked,
   non-blocking all-day placeholder instead of disappearing.

## What isn't covered

`src/app.py`'s actual Streamlit UI - session-state wiring, widget layout,
the guided-planning selection flow, and anything that reads/writes
`st.session_state` or calls `st.*` widgets - has no automated tests here.
Streamlit apps don't lend themselves to typical unit testing without a
browser/AppTest harness, and this suite deliberately focuses on the parts
that are pure, deterministic business logic (everything app.py delegates
to `data_loader`/`models`/`scheduler`/`export`, plus - as of
`tests/test_app_helpers.py`, see the table above - a handful of app.py's
own helper functions that happen to be pure Python themselves). In
particular, none of the following are covered by `pytest -q` and were
instead verified live with Playwright against the running app (see the
2026-10-12 entry further down for the specific repro steps used):
Schritt 2's filter-widgets-vs-selection-persistence interaction, the
individual-item selection-removal list, and the structured search fields'
autocomplete behavior.
Manually exercising the running app (`streamlit run src/app.py`) against
the fixture file - or your own file in `data/real/` - remains the way to
check the UI itself. This includes the Zusatzmodule upload/merge feature
(second sidebar upload, source badges in the four result tables, and the
"undistinguished parallel offerings" hint) - verified manually via
Playwright against the real Bachelor/Master catalogs and the fixture
files, not by an automated test. Also included: the floating feedback tab
(`_render_feedback_widget()` in `src/app.py`, see the README's "Feedback
geben" section) - pure HTML/CSS with no Streamlit widget behind it, so
there's nothing for `pytest`/Streamlit's own test tooling to exercise;
its hover/click/open behavior and light/dark rendering were checked with
Playwright screenshots instead. What automated coverage it *does* have:
the `test_i18n.py` exhaustive-coverage test (see the table above) fails
if a `feedback.*` key is ever added to only one of the three language
blocks.

This gap is real, not theoretical: a design-system pass on `src/app.py`
(card-based layout, `st.column_config` table formatting, status-color
Stylers) shipped three bugs that `pytest -q` was structurally unable to
catch, all only found by actually loading the fixture file in a browser:

- **`ImportError: background_gradient requires matplotlib.`** - pandas'
  `Styler.background_gradient(cmap=...)` silently requires matplotlib,
  which is not a dependency of this project, and only raises the first
  time a table using it actually renders with data (not at import time or
  in any syntax/compile check). Fixed by `_style_sequential_red()` in
  `src/app.py`, a small dependency-free replacement - reuse that function
  for any future "color a numeric column by severity" table instead of
  reaching for `background_gradient()` again.
- A card title rendered literal `**asterisks**` on screen - some i18n
  strings still carry markdown bold markers left over from an older
  `st.markdown()`-based section header, and the `card()` helper inserts
  its `title` argument as plain text (not markdown-parsed). See `card()`'s
  own docstring for the `.strip("*")` convention this requires.
- Low text contrast at the high-severity end of a red heatmap-style column
  (dark text on near-black-red). Fixed by flipping to white text past the
  ratio midpoint in `_style_sequential_red()`.

A later manual pass (switching UI language back and forth, then a ZHAW
corporate-design/contrast pass) found three more of the same kind:

- Switching the sidebar language selector left the labels positioned
  *before* the selectbox in the script (sidebar header, card titles, the
  theme-toggle label) stuck in the old language for one extra rerun, while
  everything rendered after that point already showed the new language -
  same root cause and same fix pattern as the dark/light toggle bug above
  (read the widget's own frontend-updated session_state key at the very
  top of the script, before any `t()` call depends on the derived value).
  See the `sidebar_language_selector` block near the top of `src/app.py`.
- Download buttons (Excel/ICS export) rendered with a dark background and
  dark, barely-readable text in light mode - they were relying on
  Streamlit's own native button styling, which (like the input widgets
  above) is decoupled from this app's light/dark toggle unless explicitly
  covered by `_inject_design_system_css()`. Fixed by giving `.stButton`/
  `.stDownloadButton` the same `--zp-*` tokens as inputs and cards.
- Combining Plotly's `color=` and `pattern_shape=` on the weekly timeline
  chart (used to give exam sessions a texture, not just a color) made
  Plotly Express auto-name each legend entry `"{type}, {examBool}"`,
  leaking a literal "False" into labels like "Wahlpflichtmodul, False".
  Fixed in `_weekly_timeline_figure()` by trimming trace names back down
  to just the color value via `fig.for_each_trace(...)` and hiding the
  resulting duplicate legend entries. Worth remembering if `pattern_shape`
  is ever combined with `color` on another chart in this file.

None of these can get an automated regression test under the current
"app.py is UI-only, untested" policy - they're recorded here instead so
the same mistakes aren't repeated. If `src/app.py` ever grows a browser-
based test harness (e.g. Streamlit's `AppTest`), these are the first
candidates to convert into real regression tests.

A 2026-09-10/11 round adding the "Anwesenheits-Ampel" (attendance
traffic light, `_attendance_status_dataframe()`/`_style_attendance_rows()`
in `src/app.py`) and fixing four bugs a real user hit with real ZHAW data
found the same pattern again - all caught only by actually driving the
running app (Playwright, purpose-built fixtures, real browser
interaction), not by `pytest -q`:

- The Konflikte-Tab's per-course attendance table was accidentally nested
  inside the absence-rule-only `if absence_all_df.empty:` branch, so it
  never rendered at all for a student with zero absence rules configured -
  a completely normal case. Fixed by giving it its own, independent
  emptiness check.
- An unknown `anwesenheitspflicht_prozent` value rendered as the literal
  string "None" in a table cell (a `float`/`None`-mixed pandas column
  reads as "None" text in `st.dataframe`, not blank) - the common case,
  since most real ZHAW exports don't carry that column yet. Fixed by
  formatting the column as a display string (`""` for unknown) instead of
  passing the raw value through.
- **The most impactful one:** every Dashboard and Wochenplan chart came up
  completely blank (title/caption/settings panel rendered, but no plot and
  no error message) for a user with real data. Root cause:
  `_render_chart_toolbar()`'s weekday-filter `st.multiselect` only honors
  `default=` the very first time its `key` is created; every later rerun
  restores `st.session_state[key]` intersected with the current `options`
  with **no error even if that intersection is empty** - and it silently
  was, because the widget's session-state entry from an earlier
  file/session shared zero weekdays with the newly uploaded data. Every
  chart built from the resulting empty `filtered_modules` then hit its own
  `if not modules: return None` guard, and (for the weekday/overlap charts
  specifically) there was no `st.info(...)` fallback for that case either,
  so the result was a silent gap. Reproduced with
  `streamlit.testing.v1.AppTest` first (proving the exact multiselect
  behavior), then end-to-end with two purpose-built fixtures with
  non-overlapping weekday sets uploaded one after another. Fixed by
  tracking an "options signature" companion session-state key in
  `_render_chart_toolbar()` and resetting the stored selection back to
  "everything selected" whenever the available weekdays actually change,
  plus adding the missing `st.info(t("dashboard.chart.no_data"))`
  fallbacks so a genuinely empty result explains itself instead of looking
  broken.
- The weekly timeline chart's legend (`_weekly_timeline_figure()`) sized
  itself to the single longest course name in Plotly's default
  right-of-plot vertical legend - with real (60+ character) ZHAW course
  titles, this squeezed the actual weekday timeline down to a narrow
  sliver next to a wall of legend text. Fixed by truncating long legend
  labels and switching to a horizontal, wrapping legend below the plot
  instead of beside it.

A fifth report from the same round - a course checkbox in the
guided-planning selection tables (`st.data_editor` + `CheckboxColumn`,
"module"/"course"/"row" mode) sometimes needing more than one click, and
occasionally losing an already-made selection - turned out **not** to be
fixable in `src/app.py` at all: two rounds of code review found no stray
`st.rerun()` or session-state bug, and the user confirmed (after testing
across multiple browsers) that it only happens when clicking a different
checkbox again before the previous click's full script rerun has finished
reloading the table - a timing/race condition inherent to committing a
`data_editor` edit via a rerun, not something this app's code controls.
Addressed with an in-UI hint (`guided.checkbox_click_hint`, shown directly
above all three selection tables) telling students to wait for the table
to finish reloading between clicks, rather than a structural rewrite at
the time.

**Update, 2026-10-12: the structural rewrite happened after all.** See the
dedicated section below ("Replacing `st.data_editor`/`CheckboxColumn` with
native row selection") - all three tables now use `st.dataframe`'s own
`on_select`/`selection_mode` instead of a `CheckboxColumn` grid, which does
not have this race condition at all (confirmed live: three rapid
sequential clicks across different rows all registered correctly). The
`guided.checkbox_click_hint` i18n key and its captions were removed.

A later addition in the same vein, but a rare case where the interesting
logic could actually live in `src/scheduler.py` instead of `src/app.py`:
the Passerelle "kritische Ersttermine" feature (`find_critical_first_
session_conflicts` - detects a conflict landing on a course's 1st/2nd
dated session, specifically for Passerelle students whose Bachelor
Zusatzmodule and Master modules collide far more than two Master modules
normally would). Because the detection algorithm is a pure function over a
`ZHAWModule` list with no `st.session_state` dependency, it got full
automated `pytest` coverage (see the `test_scheduler.py`/
`test_zusatzmodule_fixtures.py` rows above) - only the two new `src/app.py`
UI cards that call it (`dash-passerelle-critical`, `conflicts-passerelle-
critical`, both gated behind a Zusatzmodule upload existing at all) needed
manual Playwright verification: confirmed absent with only a main-list
upload, confirmed appearing with the engineered `vorlesungsverzeichnis_
konflikt_hauptliste_fiktiv.xlsx`/`..._zusatzliste_fiktiv.xlsx` fixture pair
(where the single engineered conflict is, by construction, each module's
1st session), and checked in dark mode.

Following a request to make this feature's explanation more thorough, both
cards also gained a collapsed `st.expander` ("ℹ️ Warum ist das wichtig - und
was tun?") with a fuller rationale (what a 1st/2nd session typically covers:
assessment requirements, exam format, group assignment, course structure,
reading list) and concrete action items for a flagged conflict (contact
both instructors early, ask classmates for materials, check for a
recording/alternative session, factor it into course choice in guided
planning Step 2) - shared verbatim between the Dashboard and Konfliktanalyse
cards via `passerelle_critical.*` i18n keys (see docs/i18n-README.md's note
on that namespace) rather than duplicated per tab, so the two can't drift
apart. Manually verified rendering (bullet lists, bold text) in German,
English, and French via Playwright.

A 2026-10-12 round responding to a batch of 14 real user-reported UX issues
in Schritt 2/3 of guided planning (long course names cluttering charts,
indistinguishable AKP10-1/-2 tiles, a filter wiping the whole selection, no
way to remove a single selected item, typo-prone search fields, the
Schritt-3 preview sorted backwards, no exam/conflict marking, an always-
blank "Quelle" column for Master rows) again found the most impactful bug
only by actually driving the app, not by code review or `pytest -q`:

- **The most impactful one, reported verbatim as "Stelle ich den Filter
  um... so löscht es mir meine gesamte Vorauswahl":** narrowing any Schritt
  2 filter (search text, a weekday/type/lecturer multiselect) silently
  dropped every previously selected module/course/row that the new filter
  no longer showed, in all three selection modes ("Modulbasiert"/
  "Kursbasiert"/"Alle Termine darstellen"). Root cause: `selected_course_
  bases`/the final `selected_modules` list were rebuilt from scratch every
  rerun using only the *currently filtered/visible* table rows - a
  selection outside that filtered view had nowhere to persist. Reproduced
  live with Playwright (select all 6 modules via "Alle auswählen", filter
  to "Montag" only, watch the selection count stay wrongly correct **in
  code review** but need the live run to catch what actually happened to
  `selected_modules` across the rerun) and fixed by tracking selection
  state against TWO groupings per mode: the filtered one (for the visible
  table) and one built from the full, unfiltered `all_modules` (for
  resolving which actual rows belong to an already-selected-but-currently-
  hidden key). Verified live afterwards: the same repro now keeps all 62
  originally selected sessions selected after the weekday filter, and the
  "Bestandteile je gewähltem Modul" expanders for the 3 now-filtered-out
  modules still render correctly.
- **A regression introduced by this round's own fix for the bug above,
  caught only by re-testing live, not by `pytest -q` (242 tests, including
  the new `test_app_helpers.py`, stayed green throughout):** the new
  "remove one selected item individually" list
  (`_render_selected_items_removal()`) initially called `st.rerun()` from
  its "✕" button handler while still positioned *inside* the manually
  entered-but-not-yet-exited `guided_step2_card` (a `card()` - see that
  function's own docstring for why its `.__enter__()`/`.__exit__()` are
  called manually here rather than via a `with` block). `st.rerun()` works
  by raising an exception to abort the script early; doing so before the
  manually-managed card's `.__exit__()` had run meant the `st.container()`
  it wraps was abandoned mid-`with`. This reproduced, almost exactly, a
  previously-documented-and-fixed bug class (see the two `_select_all_
  controls()` bugs further up this file): the main tab strip's own
  active/underline state kept updating correctly on every click, but the
  visible panel content silently stayed frozen on "Geführte Planung" no
  matter which tab was clicked afterwards. Confirmed live with Playwright
  (click "✕", then click the "Dashboard" tab, screenshot the result - the
  tab indicator moved but the Guided Planning content was still showing
  underneath it). Explicit `key=` on the tabs/file uploader - the fix
  applied the FIRST time this bug class appeared - did **not** prevent it
  this time, since the actual cause this time was the abandoned card
  container, not a keyless widget. Fixed by moving the call to
  `_render_selected_items_removal()` to right after `guided_step2_card.
  __exit__(None, None, None)` instead of before it, so `st.rerun()` now
  only ever fires from inside its own real `with st.expander(...)` block
  (whose `__exit__` Python guarantees runs even when an exception/rerun
  propagates through it). Re-verified live afterwards with the exact same
  repro: Dashboard tab now renders Dashboard content correctly after a
  removal. See `_render_selected_items_removal()`'s own docstring in
  `src/app.py` for the full account - worth reading in full before adding
  any FUTURE `st.rerun()` call anywhere in this file, given this is now
  the *second* time an extra rerun mid-interaction has caused this exact
  symptom.
- The Schritt-3 preview grid (`_semester_grid_figure()`) sorted weeks
  latest-first top-to-bottom instead of earliest-first (reported as "KW3
  shows above KW51" for an HS/autumn-semester upload) - traced to an
  `fig.update_yaxes(autorange="reversed")` call. Verified the fix
  empirically two different ways before shipping it: a standalone
  `kaleido`-rendered PNG comparison of a 3-category chart with/without
  `autorange="reversed"` (confirmed Plotly puts the FIRST `category_orders`
  entry at the top by default, and reversing flips that - the opposite of
  what was assumed when the original code was written), then live via
  Playwright against the real app with real semester dates. Also exercised
  non-interactively in `test_app_helpers.py` - see that test's own comment
  for a second surprise hit while writing it: `fig.layout.yaxis.
  categoryarray` itself is stored in the OPPOSITE order from the visual
  top-to-bottom reading order (Plotly's internal bottom-up numeric-axis
  convention), so a test asserting on that attribute has to check its LAST
  element for "renders at the top", not its first - a non-obvious enough
  quirk that it's called out explicitly in both places.
- Two courses overlapping in time landed on the exact same Schritt-3 grid
  cell and silently overplotted each other with no visual sign there were
  two different courses there at all ("Was passiert bei Konflikt?" in the
  original report). Fixed with a black marker outline for any session
  involved in a real `find_time_conflicts()` conflict (on top of, not
  instead of, the red exam outline added in the same round) - verified
  live with two intentionally overlapping test courses.

A 2026-10-12 follow-up round, implementing the first of several UX-research-
backed "quick wins" for Schritt 2's filters (a collapsible filter section
with an active-filter count in its own label, a "🧹 Alle Filter
zurücksetzen" button, and a transparency hint when some of the student's
already-made selection is hidden by the active filters), again found a real
bug only by driving the app live, not by code review:

- **The expander's own label/open-state got stuck one rerun behind after
  clicking "reset".** The first version put the "🧹 Alle Filter
  zurücksetzen" button INSIDE the filter expander, at the top, before the
  individual filter widgets. Clicking it correctly cleared every filter
  widget's session_state (confirmed: the widgets themselves came back
  empty immediately, no `st.rerun()` needed there - see
  `_reset_all_filters()`'s docstring for why that part doesn't need one).
  But the expander's own label text and `expanded=` default are computed
  from `_active_filter_count()` *before* `st.expander(...)` is even
  called - i.e. before the button inside it has had a chance to run. Live
  with Playwright: clicking reset correctly emptied every filter and
  showed "62 Treffer" again, but the expander's title stayed on
  "🔍 Filter (1 aktiv)" instead of reverting to the plain "🔍 Filter" -
  cosmetically wrong, and confusing since it implies a filter is still
  active when none is. Fixed by moving the reset button to run BEFORE
  `active_filter_count`/`expander_label` are computed (and resetting that
  local variable to `0` right in the button's own `if` block) - the same
  "finish touching what a later value depends on before that value is
  computed, same run" principle as the earlier filter-persistence and
  rerun/card-exit fixes in this file, just one step upstream this time.
  Re-verified live afterwards: label correctly reads plain "🔍 Filter"
  immediately after clicking reset, in the same script run.

The very next piece of that same round (filter chips - one small,
individually removable "chip" per active Schritt-2 filter field, e.g.
"Suche Modul-Nr: ZAS1 ✕") needed a second, DIFFERENT fix for a DIFFERENT
reason than the reset-button one above, which is worth spelling out since
it's easy to over-generalize the first fix's lesson incorrectly:

- A first version put `_render_active_filter_chips()` in the same early,
  pre-card-exit position as the "🧹 Alle Filter zurücksetzen" button,
  on the assumption that the same "runs before what it affects" reasoning
  would apply. It does NOT apply here, and the difference matters: the
  reset button affects a SEPARATE, later widget (the expander's label) -
  but a chip's own "✕" button needs to affect its OWN already-rendered
  label. Streamlit must draw a button (with SOME label) before it can
  report back whether that exact button was clicked - nothing can retro-
  actively "un-draw" it within the same script pass once that's known.
  Confirmed live with Playwright: clicking a chip's "✕" DID correctly
  clear that filter - the match count and table below it updated
  correctly in that exact same run - but the clicked chip's OWN button
  stayed on screen with its stale pre-click label (e.g. still "Suche
  Modul-Nr: ZAS1 ✕") until the next, unrelated interaction. Cosmetically
  wrong and confusing (looks like the removal silently failed), even
  though the actual filtering was already correct underneath.
- Fixed by moving `_render_active_filter_chips()`'s call site to run
  AFTER `guided_step2_card.__exit__()` (the same safe position
  `_render_selected_items_removal()` already uses) and adding an explicit
  `st.rerun()` to the chip's own button handler, which forces the clean
  second pass that actually drops the now-irrelevant chip. Also added at
  the equivalent spot in the "no matches" early-return branch, so the
  chips (and their "✕" buttons) are available right next to that warning
  too - exactly the state where a chip is most likely to be the thing a
  student wants to remove.
- The underlying principle connecting both fixes in this round: WHERE a
  piece of Schritt-2 filter UI needs to sit is determined by what it
  needs to affect and when - something that only affects LATER values
  computed in the same run can safely sit early and skip `st.rerun()`
  (the reset button, and the original filter-persistence fix); something
  that needs to affect its OWN rendering, or render AFTER values that are
  only known once the whole filtered table has been computed, needs to
  sit after the card has cleanly exited and use `st.rerun()` (chip removal,
  item removal). Getting this placement decision right needs an actual
  live Playwright repro each time, not just a plausible-sounding analogy
  to the last fix - demonstrated twice now within the same work session.

## Replacing `st.data_editor`/`CheckboxColumn` with native row selection

A later 2026-10-12 round (point 3 of the same research-backed filter/
selection improvement list) addressed the structural issue behind the
checkbox-reliability bug documented above: all three guided-planning
selection tables ("module"/"course"/"row" mode) were migrated from
`st.data_editor` with a `CheckboxColumn` to a natively row-selectable
`st.dataframe(..., on_select="rerun", selection_mode="multi-row")`
(available since Streamlit 1.35). The new shared helper
`_dataframe_row_selection()` in `src/app.py` replaces the per-mode
`c("select")` checkbox column entirely; `guided.checkbox_click_hint` and
its captions were removed as no longer applicable.

Live Playwright verification confirmed the actual goal: three rapid
sequential clicks across different rows (no waiting between them, the
exact scenario that used to lose a selection) all registered correctly
every time, in all three modes, and the existing filter-persistence
behavior (a selection surviving a filter that temporarily hides it)
continued to work unchanged. Getting there took two more real, live-
reproduced bugs - neither visible from code review alone, both only found
by actually clicking through the running app:

1. **An external change to the selection (not a click in the table
   itself) wasn't picked up.** `st.dataframe`'s row selection is tracked
   purely by POSITION in the dataframe passed to that exact call, with no
   automatic reconciliation against anything else - unlike `st.data_editor`,
   which (it turned out, in hindsight) was effectively diffing its
   displayed VALUES against user edits each rerun, which is why the old
   `c("select")`-column approach picked up e.g. a "✕" click from the
   selected-items removal list "for free" without any special handling.
   The first version of the native-selection helper only reseeded the
   widget's stored selection when the VISIBLE ROW SET changed (a filter
   changing); it did not notice when `selected_course_bases`/
   `selected_row_ids` changed for some OTHER reason while the row set
   stayed the same. Confirmed live: select all 6 modules, remove one via
   the "Deine aktuelle Auswahl" list - the match count correctly dropped
   from 62 to 52 Termine, but the table checkboxes and the "🔍 Filter
   (N aktiv)"-adjacent state were still showing all 6 as checked. Fixed
   by including the DESIRED selection itself (not just the visible row
   keys) in the signature that decides whether to reseed.
2. **That fix immediately broke consecutive clicks within the SAME
   table.** Confirmed live: clicking two different rows in quick
   succession only kept the second click; the first one's selection
   silently reverted. Root cause: the "desired selection" used for the
   reseed-decision is computed by the caller from `selected_course_bases`/
   `selected_row_ids` BEFORE calling the helper, and the caller only
   writes the updated value back AFTER the helper returns - so on every
   subsequent render that value is naturally "one click behind" whatever
   the table itself just achieved, even with nothing external involved.
   Comparing against that stale value kept finding a "mismatch" and
   reseeding the table back to the previous click's result, discarding
   the new one. Fixed by recording the comparison signature from what the
   call actually ACHIEVED (the selection it's about to return to the
   caller) rather than from the "desired" value it was given going in -
   see `_dataframe_row_selection()`'s own docstring for the full
   before/after reasoning, worth reading before touching this function
   again.

A separate, useful lesson from building the Playwright checks for this:
`page.wait_for_load_state("networkidle")` plus a short fixed `time.sleep()`
- the pattern used throughout this file's own verification scripts - is
not reliable for a heavier Streamlit rerun (e.g. switching
`selection_mode`, which rebuilds the whole grouped-modules structure).
Streamlit reruns run over an already-open WebSocket, which "networkidle"
doesn't track at all; a screenshot taken right after such a switch showed
the just-clicked radio button already visually updated but the table
below still showing the PREVIOUS mode's columns, because the script was
still running (Streamlit's own "Stop" button, shown in the top-right
toolbar during a run, was still visible at that exact moment). Waiting for
that "Stop" button to disappear before proceeding is the reliable way to
wait for a Streamlit rerun to actually finish in a Playwright check, not a
fixed sleep.

## Residual click-race in the native row-selection tables (2026-10-19)

Investigated a user report: "selected one module, searched/filtered for a
second one, clicked it, it never appeared in the selection - selecting the
same module from the full unfiltered table works fine." Reproduced live
with Playwright against the full 1182-row real-shaped fixture
(`tests/fixtures/vorlesungsverzeichnis_bsc_vollstaendig_fiktiv.xlsx`):
select one module unfiltered, narrow the Modul-Nr filter down to exactly
one different module, click its row. Ran the identical script 5 times:

- 1/5 times: worked correctly, the "Aktuell ausgewählt" count updated
  immediately to include both modules.
- 4/5 times: the checkbox visually ticked (confirmed in a screenshot - a
  blue checkmark genuinely appears), but the "Aktuell ausgewählt" count
  stayed frozen at the old value. Waiting up to 6 seconds afterward did
  not self-correct. Confirmed this is NOT just a display lag: clearing the
  filter afterward and returning to the full table showed the first module
  still checked and the second one still UNCHECKED - the click was
  genuinely, permanently lost, not merely slow to render.

Root cause, as best as can be determined without an upstream Streamlit
fix: `st.dataframe(..., on_select="rerun")`'s `event.selection.rows` is
occasionally stale (reflecting the state from BEFORE the click) on the
exact rerun that the click itself triggers - a timing/sync issue on
Streamlit's own frontend-to-backend event delivery, not something this
app's Python code controls directly (a Streamlit community forum thread
about the closely related `st.plotly_chart(..., on_select="rerun")`
describes the same one-rerun-lag symptom). `_dataframe_row_selection()`'s
own signature-tracking (see its docstring and the section above) then
records that stale, unchanged result as the new "achieved" baseline -
nothing in this file re-checks it later. If the row set then changes for
an unrelated reason (e.g. the student clears the filter), the reseed path
recomputes the widget's selection from `desired_keys`, which has already
locked in the lost click - permanently discarding it rather than merely
delaying it.

This is the same CLASS of problem as the original `CheckboxColumn` race
documented in the section above (a genuine frontend/widget-level timing
defect, confirmed live, not reproducible as a logic bug in this file's own
merge/reseed code), just far rarer with the native-selection replacement
than with the old grid component. Consistent with how that one was
handled: no code "fix" was attempted (there is no reliable way for
server-side Python to retroactively correct a frontend event it was never
told the true, current value of), and an explicit, actionable hint
(`guided.selection_click_hint`, a `st.caption()` right above the "Aktuell
ausgewählt" count, shared by all three selection modes) was added instead,
telling the student to verify the count after clicking and to click again
if it didn't change. If this needs a harder fix in the future, the
most promising avenue (not yet attempted, a bigger design change needing
sign-off per this project's "ask before a bigger, ambiguous decision"
convention) would be wrapping each selection table in an `st.form` so a
click only commits on an explicit submit action, removing the dependency
on `on_select="rerun"`'s immediate-event-delivery guarantee entirely -
or filing an upstream Streamlit GitHub issue with a minimal repro, per a
Streamlit forum moderator's suggestion for this exact symptom class.

## UI polish round: dark-mode contrast + relocating item removal

A 2026-10-12 round addressed four user-reported graphical issues, found
only by actually looking at the running app in both themes:

1. **Dark mode: the file uploader's "Browse files" button stayed
   unreadable** (white background, light-grey text) regardless of the
   theme toggle. Root cause: the existing button-theming CSS rule only
   targeted `.stButton button`/`.stDownloadButton button` (real
   `st.button()`/`st.download_button()` widgets) - the file uploader's own
   "Browse files" button uses the identical underlying base-button
   component (`data-testid="stBaseButton-secondary"`) but isn't wrapped in
   `.stButton`, so it fell through to Streamlit's native, theme-
   independent chrome. Fixed by adding `[data-testid="stBaseButton-
   secondary"]`/`-primary` directly to that rule - matches the actual
   rendered button regardless of which widget wraps it.
2. **Dark mode: the new Schritt-2 "🔍 Filter" expander was unreadable
   when opened** (light background, light-grey text). Root cause:
   `st.expander` had never been themed anywhere in this app at all - with
   only rarely-opened expanders before (chart settings, the old
   "selected items" list), this went unnoticed, but the new, prominent
   filter section made it obvious. Fixed with new CSS for
   `[data-testid="stExpander"]`/its `summary`/`[data-testid=
   "stExpanderDetails"]`, using the same `--zp-*` tokens as cards/inputs -
   verified via `getComputedStyle` that the expander's background now
   exactly matches its surrounding card in both themes, not just
   "looks close enough" in a screenshot.
3. **A literal, untranslated i18n key (`guided.filter.expander_label`)
   was reported showing on screen instead of "🔍 Filter".** Investigated
   thoroughly but could NOT be reproduced on a freshly started server -
   the key exists with a non-empty value in all three language blocks,
   `get_text()`'s fallback chain only ever returns the raw key if it's
   missing from BOTH the active language AND German, and a live check of
   the rendered DOM (`<p>🔍 Filter</p>`) confirmed correct rendering.
   Most likely explanation: a Streamlit dev server process that was still
   running from before this key was added, serving a stale cached import
   of `i18n.py` - restarting `streamlit run` (not just refreshing the
   browser) is the standard fix for that class of issue. No code change
   made for this one; flagged to the user to confirm after a restart
   rather than guessing at a fix for a non-reproducible symptom.
4. **The standalone "📋 Deine aktuelle Auswahl" removal list felt
   disconnected from the big selection table above it** - reported as
   "man versteht nicht, wieso man hier Termine entfernen kann". For
   "module" mode (the recommended default), removal moved to where it's
   actually contextual: a "✕" button right next to each module's own
   "{Modul} - Bestandteile" expander in the "Bestandteile je gewähltem
   Modul" section - `_render_selected_items_removal()` now returns
   immediately for "module" mode, since this inline button fully replaces
   it there. "Course" and "row" mode keep the standalone list, since
   neither has an equivalent per-selected-item breakdown to attach a
   button to (course mode's "Kursdetails" expander lists ALL currently
   filtered base courses as a reference, selected or not, not a "your
   selection" view - a removal button there would sit next to courses
   that might not even be selected).

   The new inline button needed the exact same "exit the card before
   `st.rerun()`" treatment as `_render_selected_items_removal()`'s own fix
   (see further up this file) - it's called from deep inside the
   per-module loop, still within the open `guided_step2_card`, so its
   handler explicitly calls `guided_step2_card.__exit__(None, None, None)`
   before `st.rerun()`. This is the THIRD `st.rerun()` call site added to
   this file during this work; each one has needed this exact treatment -
   worth remembering before adding a fourth.

Live Playwright verification for all four: dark-mode screenshots plus
`getComputedStyle` checks for 1-2; DOM inspection for 3; and for 4,
confirmed the standalone list no longer renders in "module" mode, all 6
per-module "✕" buttons are present and clickable, removing one drops the
selection count correctly (62 → 52 Termine), and the tab-switch-freeze
regression (now checked after every new `st.rerun()` site in this file)
did not reoccur.

## Short names in EVERY chart, not just legends

A 2026-10-12 follow-up round responded to a report that the Wochenplan
tab's weekly Gantt chart was still printing full, 60+ character ZHAW
course titles directly ON the bars, making them unreadable - despite an
earlier round having already truncated every chart's LEGEND to a short,
Modul-/Kurs-Nr-based label. The request was explicit: audit every chart
in the app for this, not just the one reported.

The audit found the on-bar text bug plus two further chart axes that had
never gone through the legend-truncation pass at all, grouped by root
cause:

- **`_weekly_timeline_slots()`'s `"short_label"` field was not actually
  short** - it was set to the raw `module.modulname`, despite the field's
  own name and a docstring/comment elsewhere in the same file already
  describing it as the chart's short on-bar text. Fixed to use
  `_module_short_code()` (the same Modul-/Kurs-Nr-based short code the
  Schritt-3 preview grid's tiles already use, e.g. "AKP10-1") instead -
  the full name remains available via the chart's `hover_name=`, which
  was already wired to the separate, still-full `"label"` field.
- **`_calculate_module_overlap_summary()`'s `c("base_course")` column**
  (the Dashboard's "Größte Überlappungen pro Kurs" bar chart's y-axis)
  groups by `_module_group_title()`, which prefers a module's Modul-Nr
  (already short, the common real-data case) but falls back to the full,
  untruncated base course title when a module has none at all - a real
  edge case this function's own grouping key was never designed to
  protect a CHART axis against. Fixed by adding a separate, always-
  truncated `"_chart_label"` column just for `_overlap_bar_figure()`,
  leaving `c("base_course")` itself untouched since the SAME dataframe
  also drives a plain table further down (full names still wanted there).
- **The Konfliktanalyse tab's "Top Konflikte" bar chart** plotted
  `c("module_1")`/`c("module_2")` (built from the full, untruncated
  `_module_label()`, optionally 🎓-prefixed) directly as its y-axis AND
  color/legend dimension - the same "chart column also feeds a table"
  situation as the overlap summary above (this dataframe also drives the
  conflict details table further down). Fixed the same way: two new
  internal `"_module_1_chart_label"`/`"_module_2_chart_label"` columns
  (via `_module_legend_label()`, with the same 🎓-prefix convention),
  explicitly dropped again before the table renders (`conflict_df.drop(
  columns=[...], errors="ignore")`) so they never leak into it as raw,
  untranslated column headers.

**A gotcha worth remembering for any future "add an internal,
chart-only column" fix of this shape:** an internal column name used
directly as `y=`/`color=` in `px.bar(...)` shows up VERBATIM as the
axis/legend title unless explicitly overridden - every `c(...)`-named
column gets this "for free" via this project's i18n convention (see
docs/i18n-README.md's note on Plotly auto-labelling from column names),
but a column deliberately named OUTSIDE that convention (precisely
because it's chart-only and must never appear in a table) does not.
Caught live: the overlap chart's y-axis literally read "_chart_label"
until `yaxis_title=""` was added; the conflict chart would have shown
"_module_2_chart_label" as its legend title without an explicit
`legend_title_text=`.

New unit tests in `tests/test_app_helpers.py`: `_weekly_timeline_slots()`
returns `_module_short_code()`-equal (not the full title) short labels,
including the AKP10-1/-2 distinguishable-components case already covered
for the Schritt-3 grid; `_calculate_module_overlap_summary()`'s
`"_chart_label"` stays short even for a title-only module with no
Modul-Nr, while `c("base_course")` keeps the full name. Also verified
live: the Wochenplan Gantt bars now show "AKP10-1"-style codes, and both
bar charts' axes/legends show short labels with no raw internal column
name leaking anywhere on screen.

## Stale free-text search filter silently resurrecting itself after reset

A 2026-10-13 user report described two symptoms that turned out to share
one root cause: (1) a specific course ("AF6 - Wissenschaftstheorien",
reproduced with a real MSc export, not a fixture) could be found via the
Schritt-2 search, clicked, but never actually showed up in the selection;
(2) clicking "🧹 Alle Filter zurücksetzen" visibly cleared the filters
(table briefly showed the full, unfiltered row count), but as soon as the
student clicked anything else at all - **any** other widget, nothing to do
with filtering - the "🔍 Filter" expander popped back open on its own,
showing "(1 aktiv)" with the old search text back in the box.

**Live reproduction (Playwright, against a real export file from
`data/real/`, never committed):** typed a search term, pressed Enter
(match count narrowed correctly), clicked "Alle Filter zurücksetzen" (match
count correctly jumped back to the full row count, confirming the reset DID
work for that one render), then clicked a totally unrelated checkbox
elsewhere on the page (`Prüfungstermine in die Auswahl einschliessen`) -
and the match count silently collapsed right back down to the old filtered
value, with the search box showing the old text again. This is a verified,
narrow Streamlit `st.text_input` behavior, not a one-off fluke: unlike
`st.multiselect`/`st.radio`/`st.checkbox` (which commit their value to the
backend immediately on every click and reset cleanly via a plain
`session_state.pop()`), `st.text_input` only commits on blur/Enter, so the
browser can be holding an "uncommitted" copy of the last-displayed text
independently of whatever session_state says server-side. Popping the
key and letting the SAME widget `key=` re-render with no value visibly
clears it for exactly one render, but the next **any** interaction's
round-trip to the backend re-submits that stale browser-held text, and it
sticks from then on.

**Why this silently broke course selection, not just the filter display:**
`_dataframe_row_selection()` (see its own docstring above) only re-seeds a
selection table's checked rows when the row SET changed between reruns.
The phantom search text reappearing mid-interaction is exactly that kind
of silent row-set change - if it happens on the very rerun that processes
a checkbox click, the table's row positions shift under it and the
just-made click's result is discarded by the reseed logic before it is
ever merged into `st.session_state.selected_course_bases`. Fixed
end-to-end and reproduced with the exact sequence a student would hit:
search → reset → immediately click a course row in the now-full table →
the course stays selected, including through a further unrelated
interaction afterwards (previously it would have silently dropped out).

**Fix:** `_text_filter_widget_key()` (`src/app.py`) gives the search box a
VERSIONED `key=` (`f"filter_search_{version}"`) instead of the bare,
stable key every other filter widget uses - the same "bump a version
counter to force a true widget remount" technique this file already uses
elsewhere (`_select_all_controls()`'s `module_version`, the sidebar
Zusatzmodule uploader's version counter). `_reset_all_filters()` and the
per-filter-chip "✕" handler (`_render_active_filter_chips()`) both bump
this counter instead of only popping session_state for this one widget,
forcing Streamlit/React to mount a brand-new component instance with
nothing stale left to resubmit. Every other filter widget (multiselects,
the Zusatzmodule radio) was left on its plain, unversioned key - they
never showed this symptom, and changing something that already works
would be pure risk for no benefit.

No new automated test for this - unlike `_semester_week_groups()`-style
pure helpers, this bug lives entirely in widget/frontend interaction
timing, squarely in the "`src/app.py`'s interactive UI has no automated
test coverage by policy" bucket this section opened with. Verified only
live with Playwright, as above.

## Parallel groups, conflict rules and dark-mode regressions (2026-11)

Tests added together with the "Gruppen" feature set and the UI bug round:

- `tests/test_scheduler.py`: groups of the same course never conflict with each
  other (`is_same_course`), but each group still conflicts with other courses;
  different courses of the same module still conflict; the same Kurs-Nr in a
  different module / origin (Haupt- vs. Zusatzliste) is *not* "the same course".
- `tests/test_app_helpers.py`:
  `_split_course_variant` recognises "... Gruppe A" without a slash and leaves
  titles that merely contain the word "Gruppe" alone; `_selectable_group_names`
  / `_group_conflict_overview` / `_undecided_group_courses` /
  `_short_code_with_group` (free-vs-conflicting group, unticked group still
  listed, common sessions counted in every group, no "Standard" row);
  `_apply_chart_theme` (title colour in both themes, **no title created for
  untitled figures** - that once rendered a literal "undefined" heading);
  semester-grid trace order (grey "not selected" must be drawn first or it hides
  the student's own selection); default palette size (>= 12 distinct colours, no
  grey); export section without a selection never exports; upload error
  classification (`upload.known_error` vs `upload.unexpected_error`).
- `tests/test_data_loader.py`: `stats["dropped_rows"]` out-parameter.

## Umfrage und Sichtbarkeit

`tests/test_app_helpers.py` prüft den konfigurierten Umfrage-Link und den
daraus erzeugten QR-Code sowie die ein- und ausgeblendeten Varianten von
Umfrage, E-Mail-Feedback, Sprachwahl und Design-Umschalter mit Streamlit
AppTest. Die QR-Erzeugung erfolgt lokal; ein neuer `SURVEY_URL`-Wert muss
keinen separat gepflegten QR-Code ersetzen.

What these tests **cannot** catch (found only by looking at the running app in
both themes): native `st.info/success/warning/error` boxes keeping Streamlit's
light background in the app's dark mode (light text on a light box), dark chart
titles on a dark background, and nearly invisible uploader hint texts. After any
styling change, look at both themes in a real browser. Note for Playwright
runs: stop old `streamlit run` processes on the same port first - a stale
server keeps old imported modules and reports misleading `ImportError`s.

## Adding new tests

- Match the file that already covers the module you're changing (see the
  table above) rather than creating a new file per feature.
- Prefer the narrow `make_module(**overrides)` style for anything that
  doesn't need a whole realistic file.
- If you're fixing a bug, add a regression test for it in the same
  commit/PR and reference the bug in the test name or a short comment
  (see "Regression tests worth knowing about" above for the expected
  style) - this list should stay accurate as the project evolves.


## Pilot-Feedback-Runde 2026-12: neue Tests

- `tests/test_export.py`: chronologische Sortierung (undatiert zuletzt), echte Datums-/Zeitzellen im Roundtrip,
  zweites Blatt "Nach Modul", fixierte Kopfzeile.
- `tests/test_i18n.py`: Hilfe-Popover-Texte dürfen höchstens 90 Tokens lang sein und müssen Absätze/Listen enthalten.
- `tests/test_app_helpers.py`: `_selection_summary` (Module/Termine/ECTS einmal pro Modul/Prüfungen/Kurspaar-Konflikte),
  `_component_selected_rows`/`_component_display_label` (A11-artige Mischfälle: Bestandteile mit und ohne Gruppen,
  Abwählen von Gruppen-Bestandteilen, gemeinsame STANDARD-Zeilen), `_timetable_day_entries`, `_semester_tile_hover`.
- Manuell per Playwright (hell/dunkel, echte MSc-Datei, mit Passerelle-Zusatzliste): Upload, "Alle auswählen", Tabwechsel,
  Datei entfernen und erneut hochladen, sticky Tableiste, Scroll-Link, Tagesauswahl.
  Hinweis: Playwrights `set_input_files` trifft nach dem Entfernen einer Datei ein veraltetes Eingabefeld; für den
  erneuten Upload den echten Dateidialog (`expect_file_chooser`) verwenden.
- Die Streamlit-Instanz lädt `src/i18n.py` nicht zuverlässig nach: nach Textänderungen den Server neu starten.

## FS27-Sonderfälle (data/real, nicht im Repo)

Neue Tests decken die Befunde aus der Analyse von `Vorlesungsdaten MSc FS27.xlsx` ab, ohne die echte Datei zu benötigen
(Konzept §9): `test_split_course_variant_fs27_special_cases` (parametrisiert), Wahlarten/Dimensionen
(`test_independent_kinds_of_choice_*`, `test_nested_durchfuehrung_*`), Familien-Titel-Erkennung, Nachweis-Prüfung,
Doppelzeilen/ECTS/Raum im Loader und Export, Modultitel/Legende ohne doppelten Code, Spezialtermine ausserhalb des Semesters.
Für einen Gesamtlauf mit echten Daten: App starten, `data/real/Vorlesungsdaten MSc FS27.xlsx` hochladen, "Alle auswählen",
alle Tabs prüfen (erwartet: keine `stException`, A11 mit Wahl je Gruppe/Halbklasse/Teilklasse).

## Export-Reiter, grosse Module und PDF-Planübersicht (2026-12)

- `tests/test_pdf_writer.py`: der eigene Mini-PDF-Writer. Ein kleiner Test-Parser prüft die Datei "hart": Header/Trailer,
  Xref-Offsets zeigen auf das richtige Objekt, Seitenbaum, Inhalts-Streams (komprimiert und unkomprimiert), UTF-16-Metadaten,
  Escaping von Klammern/Backslash/Umlauten, Ersatz nicht darstellbarer Zeichen, Textbreiten und Zeilenumbruch.
- `tests/test_plan_document.py`: Zusammenfassung (`build_plan_summary`: Module/Kurse/Gruppen, Zeitfenster, Prüfungen,
  Slot-Hinweis, Konflikte, undatierte Zeilen, Hooks) und PDF (Inhalt, Fusszeile "Seite i von n", wiederholte Tabellenkopfzeile,
  Leerauswahl, Wochenraster mit Wochenende/Randzeiten, extrem lange Titel, Sonderzeichen, Determinismus). Mit der echten
  FS27-Datei (falls vorhanden) zusätzlich ein Konsistenzlauf.
- `tests/test_export_tab_and_big_modules.py` (Streamlit-`AppTest`, synthetische Daten, Upload-Feld ersetzt):
  grosse Module starten ohne vorgewählte Kurse, Anhaken/Abhaken, Konflikt erst bei beiden kollidierenden Kursen,
  Zurücksetzen beim erneuten Wählen, Prüfungs-Slot-Hinweis nur für gewählte Kurse; Export-Reiter (Position, kein
  Bestätigungs-Häkchen, Übersicht, ICS/Excel immer, PDF nur mit Flag, Hinweise ohne Auswahl/Datei, Sidebar-Variante).
- `tests/test_export_tab_ux.py` (zusätzlich): Abschnitte nach Zweck in fester Reihenfolge (Kalender, Tabelle, Zusammenfassung), das angebotene PDF ist ein gültiges Dokument mit den gewählten Kursen, ein fehlschlagender PDF- bzw. Kalender-Bau lässt die übrigen Downloads bestehen (ohne technische Meldung für Studierende), Übergangsknopf "Weiter zum Export" (nur mit Auswahl und nur bei Export als eigenem Reiter).
- `tests/test_export_tab_ux.py` (AppTest): Statuszeile "Alles bereit" bzw. Warnungen (Überschneidungen, offene Gruppen) *über*
  den Downloads, Downloads vor den eingeklappten Details, Kalender-Anleitung (Outlook/Google/Apple, neuer Kalender,
  erneuter Import), Zeile mit Anzahl Kalendereinträge, Semester im Dateinamen, Sprachhinweis nur ausserhalb von Deutsch.
- `tests/conftest.py`: eine autouse-Fixture setzt die Settings-Schalter `SHOW_PLAN_DOCUMENT_EXPORT` und
  `EXPORT_SECTION_PLACEMENT` nach jedem Test auf den ausgelieferten Wert zurück. Grund: AppTest-Skripte stellen sie
  modulweit um; ohne Reset schlug `test_export_tab_ux.py` nur in der Gesamtsuite fehl (Reihenfolge-Abhängigkeit).
- `tests/test_scheduler.py`: Regression - `find_time_conflicts` stürzte mit `TypeError` ab, wenn eine datierte und eine
  undatierte Zeile am selben Wochentag überlappten (Sortierung von Signaturen mit `None`-Datum); jetzt `frozenset`.
- Manuell (Playwright, echte MSc-FS27-Datei): A11 wählen -> keine Kurse vorgewählt; A11-1/A11-2 anhaken -> 22 Termine,
  0 Konflikte; Export-Reiter zeigt genau diese zwei Kurse. PDF-Layout zusätzlich mit Ghostscript/pdftoppm gerendert und
  für alle realen und fiktiven Testdateien (bis 1181 Zeilen = 68 Seiten, ca. 1 s) ohne Ghostscript-Meldung geöffnet.

## Modul-Tests nach dem Umbau von `app.py` (2026-12)

`src/app.py` wurde von 6 077 auf unter 600 Zeilen verkleinert; die Oberfläche steckt jetzt in eigenen Modulen
(siehe "Architektur" im README). Jedes Modul hat eine eigene Testdatei mit direkten Tests (Normalfall, jeder Zweig,
Grenzwerte, leere/ungültige Eingaben, Sprachen de/en/fr, Eingaben bleiben unverändert):

| Testdatei | Modul(e) | Art |
|---|---|---|
| `test_module_layers.py` | alle | Architektur-Wächter: jedes Modul hat eine Schicht, importiert nur tiefere Schichten, kein Importzyklus, Backend ohne Streamlit, `app.py` bleibt klein und definiert nur Seiten-Funktionen |
| `test_course_logic.py` | `course_logic` | rein, inkl. zufallsgesteuerter Eigenschaftstests mit festem Seed |
| `test_group_logic.py`, `test_ui_labels.py`, `test_ui_text.py`, `test_logging_setup.py` | `group_logic`, `ui_labels`, `ui_text`, `logging_setup` | `st.session_state` direkt gesetzt, Sprache per Fixture |
| `test_absence.py`, `test_table_styles.py`, `test_charts.py`, `test_conflict_summary.py` | `absence`, `table_styles`, `charts`, `conflict_summary` | Figuren/Styler/DataFrames werden inhaltlich geprüft (Traces, Farben, CSS pro Zelle), Streamlit-Aufrufe durch Recorder ersetzt |
| `test_filters.py`, `test_selection_widgets.py`, `test_upload_section.py` | `filters`, `selection_widgets`, `upload_section` | Session-State, Upload-Fehlerpfade (Kodierungen, Kopfzeilen, Zeilenlimit, Dateityp) |
| `test_export_tab_unit.py`, `test_ui_components.py`, `test_ui_theme.py` | `export_tab`, `ui_components`, `ui_theme` | inkl. HTML-Escaping, lokalem QR-Code, Kontrast aller Textfarben im hellen und dunklen Design |
| `test_guided_review.py`, `test_app_state.py`, `test_guided_planning_units.py` | `guided_review`, `app_state`, `guided_planning` | `AppTest`-Szenarien mit kleinen, von Hand gebauten Modulen |
| `test_tab_dashboard.py`, `test_tab_timetable.py`, `test_tab_conflicts.py`, `test_tab_raw_data.py` | die vier Tabs | `AppTest`; geprüft wird, was Studierende sehen (Kennzahlen, Tabellen, Hinweise) |
| `test_app_entry.py` | `app` | `main()`, Sidebar, Sprach-/Theme-Wechsel im selben Rerun, Schrittanzeige, Ausfall eines Backend-Moduls |

Regeln, die sich dabei bewährt haben:

- **Modulweite Patches zurücksetzen.** Ein `AppTest`-Skript, das z. B. `tab_dashboard._weekday_bar_figure = ...` setzt,
  verändert das Modul für den ganzen pytest-Prozess. Jede Testdatei, die so etwas tut, hat eine autouse-Fixture, die die
  Attribute danach zurückstellt (ohne sie schlugen vier Tests nur in der Gesamtsuite fehl).
- **Texte über `t()`/`get_text()` vergleichen**, nicht als Literal, ausser das Literal ist der Zweck des Tests.
- **Gefundene Fehler**: Ein Test, der einen echten Fehler in `src/` zeigt, wird zuerst als `xfail(strict=True)` mit
  `BUG:`-Grund geschrieben und dann mit der Korrektur entfernt. So kamen fünf Korrekturen zustande (Dark-Mode-Kontrast der
  Akzentfarbe, gestapelte Gruppen-Marker im Wochenplan, `None`/`NaN` als leerer Absenz-Grund, abgeschnittene Gruppe in der
  Konfliktliste, UTF-16-CSV im Upload-Check).
- **Mutationstest als Gegenprobe.** Ein kleines Werkzeug (nicht im Repo) vertauschte Vergleiche, und/oder, Konstanten und
  Bedingungen in den Modulen und liess die zugehörigen Tests laufen. Überlebende Mutanten zeigten Lücken (z. B. fehlende
  Prüfung der Überlappungs-Prozente und des Dozierenden-Filters); sie wurden mit gezielten Tests geschlossen. Nicht
  geschlossen wurden rein kosmetische Fälle (Spaltenbreiten, `hide_index`, Ränder), die `AppTest` nicht sieht.
- Die Gesamtsuite (3 847 Tests) läuft je nach Rechner 5 bis 10 Minuten (viele `AppTest`-Szenarien). Einzelne Dateien: `pytest tests/test_charts.py -q`.

## Ende-zu-Ende mit echten Listen und Server-Umgebung (2026-12-17)

Anlass: Auf dem Server stürzte Schritt 2a (Halbtag-Tabelle) mit einem
pyarrow-`ImportError` ab. Lokal fiel das nicht auf, weil die Tests nur in
`zhaw_planner_env` liefen (numpy 1.26, pandas 2.3, Streamlit 1.59). Streamlit
Cloud installiert dagegen immer die neusten Pakete aus `requirements.txt`
(Python 3.14, numpy 2, pandas 3, Streamlit 1.68).

**`tests/test_real_data_end_to_end.py`**: Das Skript ersetzt nur das
Upload-Feld. Die Datei geht durch das echte `upload_section.handle_file_upload`,
danach läuft die App wie bei Studierenden: Upload, jedes Modul (in Paketen zu
8) mit allen Kursen und jeder Gruppen-/Halbklassen-Option, Module entfernen,
Kurs- und Zeilenmodus mit „Alle auswählen/abwählen“, Prüfungen ein/aus, jeder
Filter und jede Sortierung, Abwesenheiten (Wochentage mit Halbtagen, Zeitraum,
einzelne Tage; jeder Wochentag × Vormittag/Nachmittag/ganzer Tag einzeln),
Dashboard- und Wochenplan-Ansichten, Export, Englisch/Französisch,
MSc + BSc als Zusatzliste und der Wechsel auf das nächste Semester mit
bestehenden Abwesenheiten.

- Normaler `pytest`-Lauf: nur die kleine fiktive Liste (wenige Minuten).
- Vollständig (3 fiktive Kataloge + alle Listen in `data/real/`, etwa eine
  Stunde): `E2E_ALL=1 python -m pytest tests/test_real_data_end_to_end.py`
  (PowerShell: `$env:E2E_ALL = "1"`). Bei neuen Semesterlisten laufen lassen.
- Ein Klick dauert in AppTest mit allen 65 Modulen der BSc-Liste etwa 40 s.
  Deshalb nutzen die Abläufe ausser der Modultabelle einen realistischen Plan
  mit 10 Modulen.

**Server-Umgebung lokal nachbauen** (ohne `zhaw_planner_env` zu verändern):

```bash
py -3.12 -m venv <ordner>/cloudenv
<ordner>/cloudenv/Scripts/python -m pip install -r requirements.txt
<ordner>/cloudenv/Scripts/python -m pytest tests -q -p no:cacheprovider
```

Gefunden und behoben am 2026-12-17:

| Fehler | Nur auf dem Server? | Behebung |
|---|---|---|
| Excel-Export schlug fehl, sobald eine Zelle leer war (`len(NaN)`, pandas 3 lässt NaN in `astype(str)` stehen) | ja | `fillna("")` vor `astype(str)` in `export.py`; `map(str)` in `tab_raw_data.py` |
| `use_container_width` bei Diagrammen (in neuen Streamlit-Versionen entfernt) | drohend | `width="stretch"`; `test_static_checks.py` verbietet den Parameter |
| Zweite Halbtag-Änderung in Folge ging verloren (Tabelle wurde aus ihrem eigenen Ergebnis neu befüllt und dabei neu aufgebaut) | nein | feste Ausgangslage `blocked_day_halfday_seed`; Regressionstests in `test_guided_planning_units.py` |

Verglichen in beiden Umgebungen: Einlesen aller 13 Listen (Zeile für Zeile) und
alle Exporte (Kalender, Excel samt Spaltenbreiten, PDF) sind identisch.
