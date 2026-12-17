"""
Central, single-file feature-flag/settings module for the ZHAW timetable
planner (src/app.py and the ui modules import this as `import app_settings as
settings` - every `settings.FOO` reference stays unchanged either
way; flat-import style, same convention as models.py/data_loader.py/
scheduler.py/export.py/i18n.py).

Named `app_settings.py`, NOT `settings.py`, even though it still reads as
"the settings module" everywhere else (including this docstring's own
prose below and docs/SETTINGS-README.md) - a plain `settings.py` here
collides with the pre-existing top-level `settings/` directory (holds
`zusatzmodule_allowlist.json`, read by data_loader.py by file path, not as
a Python import). `import settings` resolved to that directory as an
empty implicit namespace package on Streamlit Community Cloud (every
`settings.<FLAG>` access raised `AttributeError`), while happening to work
locally only because of this project's own sys.path ordering - see
app.py's import-site comment for the full story. Don't rename this file
back to `settings.py` without first resolving that name collision for
good (e.g. by moving the `settings/` directory itself to something like
`config/`).

Why this file exists: the app is being pilot-tested with several groups of
students, and some UI/UX decisions here are still genuinely open questions
(see docs/UX-OPTIMIERUNGEN-README.md) rather than settled product decisions -
e.g. "should the Rohdaten tab be visible at all", "should charts lead with a
stated takeaway or a plain label". Rather than hunting through the ~6000
lines of app.py for the right `if` to flip before each test round, every
such still-open toggle lives here, in one place, with its default and the
reasoning behind it documented right next to it.

How to use this for a test round: edit the value on the right of a flag
below, save, and restart `streamlit run src/app.py` so the imported settings
module is reloaded. To compare
two versions with two groups of testers, keep two checked-out copies of this
one file (e.g. via git stash/branch) rather than duplicating app.py.

Visibility switches remain here so features can be enabled again for future
test rounds. See docs/SETTINGS-README.md for the full list.
"""

from typing import Literal

# ==========================================
# Feedback
# ==========================================

SHOW_SURVEY_WIDGET: bool = True
"""Show the floating survey link and QR code."""

SURVEY_URL: str = "https://forms.cloud.microsoft/Pages/ResponsePage.aspx?id=nZ8aXR8gEEq5g0Uc9ly8HjVDynRD2QxBiVDpF1iRD2RURTYwM0hXUjRPTE5LQjgzS1VQVTZHTDFWUi4u"
"""Survey address; the QR code is generated from this same URL."""

SHOW_FEEDBACK_WIDGET: bool = True
"""Show the floating "⚠ Fehler melden" tab (email + QR code) below the survey tab."""

FEEDBACK_EMAIL: str = "trug@zhaw.ch"
"""
Recipient for the floating feedback widget (mailto: link + QR code, see
ui_components._render_feedback_widget()) - the only address feedback/bug reports
get sent to, no mail server involved. Not tied to the pilot-testing
A/B-toggle purpose of the rest of this file (there is only ever one correct
value), but kept here anyway so every piece of "which single constant do I
change for the next test round / next semester" config lives in one file.
"""

# ==========================================
# Navigation / tabs
# ==========================================

SHOW_RAW_DATA_TAB: bool = False
"""
Whether the "🗄️ Rohdaten" tab (original upload + cleaned/selected data as
plain tables - mainly a transparency/debugging aid, not a planning tool) is
shown at all. Hidden by default (2026-10-13 product decision) - it is
overflow/debugging content that every actual MSc Psychology student can do
without; kept behind this flag rather than deleted since it's still useful
to flip back on when troubleshooting a specific student's upload or during
a future pilot round. Read by app.py's `_main_tab_specs()`.
"""

# ==========================================
# Onboarding / first screen
# ==========================================

SHOW_EXTENDED_QUICKSTART: bool = True
"""
Whether the "🚀 Schnellstart"-Karte at the very top of the app (the first
thing a visitor sees, before any upload) includes three extra lines beyond
its original short purpose/3-step text: an estimated time-to-complete, what
file is needed and where to get it, and an explicit "this is not a course
registration" disclaimer.

`True` (new, extended) follows the GOV.UK Design System's "start page"
pattern (docs/UX-OPTIMIERUNGEN-README.md, Zusatzempfehlung A) - state
roughly how long the task takes and what the visitor needs before they
start, and make unmistakably clear what the tool does NOT do. `False`
reverts to the original, shorter card text only - kept as a flag (rather
than just adding the lines unconditionally) so pilot feedback can compare
"does the extra text actually get read/help, or is it just more to scroll
past" between test groups.
"""

SHOW_STEP_PROGRESS_INDICATOR: bool = True
"""
Whether a compact, named step-progress indicator ("1 Datei hochladen ->
2 Module wählen -> 3 Plan prüfen -> 4 Exportieren") is shown near the top of
the app, right under the Quickstart card. Each stage is marked done/current/
upcoming based on existing session state (file uploaded, modules selected,
planning finalized) - purely an always-visible orientation aid; nothing
about navigation itself is gated by it, a student can still freely jump
between tabs exactly as before.

Follows NN/g "Progress Indicators" guidance (name the steps, don't just
show a percentage) and is the first, additive part of docs/UX-
OPTIMIERUNGEN-README.md's Hauptpunkt 4 - the bigger, riskier part of that
recommendation (collapsing completed steps into an editable one-liner with
a "Change" link, GOV.UK "Check answers"-style) is intentionally NOT part of
this flag; see that doc entry's own status note for what's still open.
"""

# ==========================================
# Appearance
# ==========================================

SHOW_LANGUAGE_SWITCHER: bool = False
"""Show the language selector in the header."""

SHOW_THEME_SWITCHER: bool = False
"""Show the light/dark toggle in the sidebar."""

ThemeDefault = Literal["light", "dark", "auto"]

DEFAULT_THEME: ThemeDefault = "light"
"""
The theme ("light"/"dark") a first-time visitor sees before ever touching
the sidebar light/dark toggle, if SHOW_THEME_SWITCHER is enabled.
- "light" / "dark": always start every visitor in that theme (the app's
  original, fixed behavior was "light").
- "auto": try to match the browser/OS's own light/dark preference via
  Streamlit's `st.context.theme.type`, falling back to "light" if that
  signal isn't available yet - a known Streamlit limitation on the very
  first script run of a session (see app._resolve_default_theme()'s
  docstring for the exact fallback rule).

Default is "light" (pilot decision 2026-12: every visitor starts in the light design,
independent of the browser/OS setting). "auto" follows the browser instead - per the UX research behind docs/UX-OPTIMIERUNGEN-
README.md's "Zusatzempfehlung B" (NN/g: users treat dark mode as a
system-wide setting they expect apps to respect, not something to
re-toggle per app).
"""

ChartTitleStyle = Literal["label", "headline"]

CHART_TITLE_STYLE: ChartTitleStyle = "headline"
"""
How the Dashboard's four chart/section headings (Wochentagsverteilung,
Top-Überlappungen, Semesterübersicht, Gesamte Vorlesungsdauer) are worded:
- "label": the original, static, descriptive heading (e.g. "Top-
  Überlappungen pro Modul") - what the section IS.
- "headline" (default): a data-driven one-line takeaway computed for the
  student's CURRENT selection (e.g. "Grösste Überlappung: AS1 (45 Min.)")
  - what the section's data actually SAYS, following "Storytelling with
  Data"/Evergreen's "active title" practice and the GOV.UK Analysis
  Function's "headline + subtitle" chart guidance (docs/UX-OPTIMIERUNGEN-
  README.md, Zusatzempfehlung C). Falls back to the static "label" wording
  automatically whenever no takeaway can be computed yet (e.g. nothing
  dated in the current selection), so a heading never goes blank.

The exact wording for each chart's headline lives in `src/i18n.py` under
the `dashboard.chart.*_headline` keys (one per language) - edit the
TEMPLATE TEXT there; this flag only switches which wording style is used,
it does not need touching to tweak phrasing.
"""

# ==========================================
# Export
# ==========================================

ExportPlacement = Literal["main", "sidebar"]

EXPORT_SECTION_PLACEMENT: ExportPlacement = "main"
"""
Where the Export section (recap of the selection + calendar/Excel
downloads; there is no confirmation checkbox in front of them any more) is
shown:
- "main" (default): as its own "Export" tab in the tab strip, right after
  "Konfliktanalyse" - the payoff of the whole upload-to-export flow has to
  be visible in the tab strip, not hidden below the tab content (the former
  card below the tabs was overlooked).
- "sidebar": the app's original placement, tucked below the upload cards
  in the sidebar - functionally identical, but easy to overlook given it's
  the actual goal of the whole tool.
"""

SHOW_PLAN_DOCUMENT_EXPORT: bool = True
"""
Whether the Export tab offers the PDF summary ("Zusammenfassung": chosen
modules and courses, exam dates, typical week, clashes, all dates by
calendar week; see src/plan_document.py) as a third download next to the
calendar file and the Excel sheet.

Default `True` (switched on 2026-12). `False` hides the section again - a
kill switch should the PDF ever cause trouble in production; nothing else
has to change. A failing PDF build never affects the other downloads.
"""

# ==========================================
# Onboarding / first screen (continued)
# ==========================================

QUICKSTART_DEFAULT_EXPANDED: bool = True
"""
Whether the "🚀 Schnellstart"-card at the very top of the app starts
expanded (`True`, default) or collapsed (`False`). The card is an
`st.expander`, so every visitor can collapse/expand it themselves at any
time regardless of this setting - this flag only picks the state a brand-
new session starts in (e.g. "always start collapsed so returning students
aren't shown the same onboarding text every single visit" - set to
`False` for that). See also SHOW_EXTENDED_QUICKSTART above, which
controls how much text is INSIDE the card once it's open.
"""

# ==========================================
# Upload limits
# ==========================================

MAX_UPLOAD_MB: int = 10
"""
Largest accepted course-list file in megabytes (CSV or XLSX). Real ZHAW
exports are well below 1 MB, so 10 MB leaves ample room while refusing
anything absurd. Enforced twice: by Streamlit itself via `maxUploadSize` in
.streamlit/config.toml (the uploader then also shows "Limit 10MB per file")
and by data_loader.validate_upload() inside the app, which still holds when
the config file is not picked up. Keep the two numbers equal - a test
(tests/test_upload_guard.py) fails when they drift apart.
"""

MAX_CONFLICT_PAIRS: int = 20000
"""
Safety valve for the conflict search over the WHOLE uploaded list: it stops
after this many overlapping pairs (a real list has a few hundred), so a
degenerate file cannot fill the server's memory with millions of pairs.
"""

MAX_UPLOAD_ROWS: int = 5000
"""
Most data rows a course list may have. A real ZHAW list has a few hundred;
the limit exists because a tiny file can still hold tens of thousands of
rows and conflict detection is quadratic in the row count.
"""
