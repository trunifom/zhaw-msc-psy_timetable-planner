"""
Direct tests for src/guided_review.py (the review step of guided planning):
_selection_summary, _render_selection_summary, _render_inline_conflict_card,
_render_semester_preview_grid and _render_selected_items_removal.

The render functions are run against a recording stand-in for the ``st`` module
(FakeStreamlit) so every call a student would see (success box, warning, toast,
captions, the removal buttons ...) can be asserted exactly; the removal buttons
are additionally exercised inside a real streamlit AppTest, where the click and
the rerun happen for real.
"""

from datetime import date, time, timedelta
from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import course_logic
import guided_review
from models import ZHAWModule
from ui_text import t
from ui_theme import _chart_palettes

from .test_app_helpers import make_module

SRC = str(Path(guided_review.__file__).resolve().parent)

DAY0 = date(2027, 3, 1)  # a Monday
WEEKDAYS = ["montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag"]

STATE_KEYS = [
    "ui_language",
    "ui_theme",
    "_last_selection_sig",
    "selected_course_bases",
    "selected_row_ids",
    "selected_module_keys",
]


@pytest.fixture(autouse=True)
def clean_state():
    """Every test starts (and ends) with a clean, German session."""

    def clear():
        for key in STATE_KEYS:
            if key in st.session_state:
                del st.session_state[key]

    clear()
    st.session_state["ui_language"] = "de"
    yield
    clear()


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------


class RerunRequested(Exception):
    """Stands in for the exception st.rerun() raises."""


class FakeColumn:
    def __init__(self, fake):
        self.fake = fake

    def markdown(self, text, **kwargs):
        self.fake.calls.append(("col_markdown", (text,), kwargs))

    def button(self, label, **kwargs):
        self.fake.calls.append(("button", (label,), kwargs))
        return kwargs.get("key") in self.fake.pressed


class FakeContext:
    def __init__(self, fake, name, args, kwargs):
        self.fake, self.name, self.args, self.kwargs = fake, name, args, kwargs

    def __enter__(self):
        self.fake.calls.append((self.name, self.args, self.kwargs))
        return self

    def __exit__(self, *exc):
        self.fake.calls.append((self.name + "_exit", (), {}))
        return False


class FakeStreamlit:
    """Records the st.* calls of guided_review; session_state stays the real one."""

    session_state = st.session_state

    def __init__(self, pressed=()):
        self.calls = []
        self.pressed = set(pressed)

    def _record(self, name):
        def method(*args, **kwargs):
            self.calls.append((name, args, kwargs))

        return method

    def __getattr__(self, name):
        if name in {"info", "success", "warning", "error", "caption", "markdown", "toast", "plotly_chart"}:
            return self._record(name)
        raise AttributeError(name)

    def expander(self, label, **kwargs):
        return FakeContext(self, "expander", (label,), kwargs)

    def columns(self, spec):
        self.calls.append(("columns", (spec,), {}))
        return [FakeColumn(self) for _ in spec]

    def rerun(self):
        self.calls.append(("rerun", (), {}))
        raise RerunRequested()

    def of(self, name):
        return [call for call in self.calls if call[0] == name]

    def names(self):
        return [call[0] for call in self.calls]


@pytest.fixture
def fake(monkeypatch):
    recorder = FakeStreamlit()
    monkeypatch.setattr(guided_review, "st", recorder)
    popovers = []
    monkeypatch.setattr(guided_review, "_help_popover", popovers.append)
    recorder.popovers = popovers
    return recorder


def mk(name="Alpha", nr="A1", kurs="A1-1", day=0, start="08:15", end="10:00", **kw):
    """A dated session `day` days after 2027-03-01 (weekday kept consistent with the date)."""
    d = DAY0 + timedelta(days=day)
    kw.setdefault("ects", 3)
    return make_module(
        modulname=name, modul_nr=nr, kurs_nr=kurs, datum=d, wochentag=WEEKDAYS[d.weekday()], startzeit=start,
        endzeit=end, **kw,
    )


def clash_group(prefix, size, day):
    """`size` different courses at the very same date and time: size*(size-1)/2 colliding course pairs."""
    return [mk(name=f"{prefix}{i} Kurs", nr=f"{prefix}{i}", kurs=f"{prefix}{i}-1", day=day) for i in range(size)]


def conflict_modules(pairs):
    """A selection with exactly `pairs` colliding course pairs (groups of 4,3,2,2,... courses on separate days)."""
    sizes = {1: [2], 2: [2, 2], 3: [3], 4: [3, 2], 5: [3, 2, 2], 6: [4]}[pairs]
    modules = []
    for index, size in enumerate(sizes):
        modules += clash_group(f"G{index}C", size, day=index)
    return modules


# --------------------------------------------------------------------------
# _selection_summary
# --------------------------------------------------------------------------


def test_summary_keys_and_types():
    summary = guided_review._selection_summary([mk()])
    assert set(summary) == {"modules", "sessions", "ects", "exams", "conflicts"}
    assert summary["modules"] == 1
    assert summary["sessions"] == 1
    assert summary["ects"] == 3
    assert summary["exams"] == 0
    assert summary["conflicts"] == 0


def test_summary_empty_selection_is_all_zero_and_skips_conflict_search(monkeypatch):
    def boom(_modules):
        raise AssertionError("find_time_conflicts must not run for an empty selection")

    monkeypatch.setattr(guided_review, "find_time_conflicts", boom)
    assert guided_review._selection_summary([]) == {"modules": 0, "sessions": 0, "ects": 0, "exams": 0, "conflicts": 0}


def test_summary_ects_counted_once_per_module_not_per_session():
    sessions = [mk(day=7 * i, ects=5) for i in range(4)]
    summary = guided_review._selection_summary(sessions)
    assert summary["sessions"] == 4
    assert summary["modules"] == 1
    assert summary["ects"] == 5


def test_summary_ects_of_different_modules_add_up():
    modules = [
        mk("Alpha", "A1", "A1-1", ects=4),
        mk("Beta", "B1", "B1-1", day=1, ects=3),
        mk("Gamma", "C1", "C1-1", day=2, ects=2),
    ]
    assert guided_review._selection_summary(modules)["ects"] == 9


def test_summary_ects_taken_from_first_row_of_a_module():
    first = mk(day=0, ects=4)
    later = mk(day=7, ects=9)  # inconsistent source row: the first one wins
    assert guided_review._selection_summary([first, later])["ects"] == 4
    assert guided_review._selection_summary([later, first])["ects"] == 9


def test_summary_ects_skips_rows_without_ects_and_uses_the_next_row_of_the_module():
    no_ects = ZHAWModule.model_construct(
        modulname="Alpha", modul_nr="A1", kurs_nr="A1-1", ects=None, wochentag="montag",
        startzeit=time(8, 15), endzeit=time(10), datum=DAY0, ist_pruefung=False,
    )
    with_ects = mk(day=7, ects=6)
    assert guided_review._selection_summary([no_ects, with_ects])["ects"] == 6
    assert guided_review._selection_summary([no_ects])["ects"] == 0


def test_summary_zero_ects_everywhere_gives_zero():
    modules = [mk("Alpha", "A1", "A1-1", ects=0), mk("Beta", "B1", "B1-1", day=1, ects=0)]
    assert guided_review._selection_summary(modules)["ects"] == 0


def test_summary_fractional_ects_are_kept():
    half = ZHAWModule.model_construct(
        modulname="Alpha", modul_nr="A1", kurs_nr="A1-1", ects=2.5, wochentag="montag",
        startzeit=time(8, 15), endzeit=time(10), datum=DAY0, ist_pruefung=False,
    )
    assert guided_review._selection_summary([half, mk("Beta", "B1", "B1-1", day=1, ects=3)])["ects"] == 5.5


def test_summary_variants_without_modul_nr_form_one_module_and_count_ects_once():
    group_a = mk("Statistik II/Gruppe A", nr="", kurs="", ects=4)
    group_b = mk("Statistik II/Gruppe B", nr="", kurs="", day=7, ects=4)
    summary = guided_review._selection_summary([group_a, group_b])
    assert summary["modules"] == 1
    assert summary["ects"] == 4
    assert summary["sessions"] == 2


def test_summary_counts_only_exam_rows():
    modules = [
        mk("Alpha", "A1", "A1-1", ects=3),
        mk("Alpha", "A1", "A1-1", day=7, ects=3, ist_pruefung=True),
        mk("Beta", "B1", "B1-1", day=1, ects=3, ist_pruefung=True),
    ]
    summary = guided_review._selection_summary(modules)
    assert summary["exams"] == 2
    assert summary["sessions"] == 3


def test_summary_conflicts_are_course_pairs_not_session_pairs():
    # Two courses collide on three dates -> still ONE course pair.
    rows = []
    for week in range(3):
        rows.append(mk("Alpha", "A1", "A1-1", day=7 * week))
        rows.append(mk("Beta", "B1", "B1-1", day=7 * week))
    assert guided_review._selection_summary(rows)["conflicts"] == 1


@pytest.mark.parametrize("pairs", [1, 2, 3, 4, 5, 6])
def test_summary_counts_each_colliding_course_pair(pairs):
    assert guided_review._selection_summary(conflict_modules(pairs))["conflicts"] == pairs


def test_summary_same_course_in_parallel_groups_is_no_conflict():
    group_a = mk("Seminar/Gruppe A", "S1", "S1-1")
    group_b = mk("Seminar/Gruppe B", "S1", "S1-1")
    assert guided_review._selection_summary([group_a, group_b])["conflicts"] == 0


def test_summary_back_to_back_courses_do_not_collide():
    early = mk("Alpha", "A1", "A1-1", start="08:15", end="10:00")
    late = mk("Beta", "B1", "B1-1", start="10:00", end="11:45")
    assert guided_review._selection_summary([early, late])["conflicts"] == 0


def test_summary_standalone_event_is_a_session_but_not_a_module():
    event = mk("Studierendenkongress", nr="", kurs="", day=3, ects=0)
    summary = guided_review._selection_summary([mk(), event])
    assert summary["modules"] == 1
    assert summary["sessions"] == 2


def test_summary_only_standalone_events_still_counts_them_as_modules():
    event = mk("Studierendenkongress", nr="", kurs="", ects=0)
    assert guided_review._selection_summary([event])["modules"] == 1


def test_summary_does_not_mutate_the_input():
    modules = [mk(), mk("Beta", "B1", "B1-1", ects=2)]
    before = [m.model_dump() for m in modules]
    guided_review._selection_summary(modules)
    assert [m.model_dump() for m in modules] == before
    assert len(modules) == 2


def test_summary_undated_rows_on_the_same_weekday_collide():
    a = make_module(modulname="Alpha", modul_nr="A1", kurs_nr="A1-1", wochentag="montag")
    b = make_module(modulname="Beta", modul_nr="B1", kurs_nr="B1-1", wochentag="montag")
    c = make_module(modulname="Gamma", modul_nr="C1", kurs_nr="C1-1", wochentag="dienstag")
    summary = guided_review._selection_summary([a, b, c])
    assert summary["conflicts"] == 1
    assert summary["modules"] == 3


# --------------------------------------------------------------------------
# _render_selection_summary
# --------------------------------------------------------------------------


def test_selection_summary_render_empty_shows_hint_and_resets_signature(fake):
    st.session_state["_last_selection_sig"] = frozenset({"A1"})
    guided_review._render_selection_summary([])
    assert fake.names() == ["info"]
    assert fake.of("info")[0][1] == (t("guided.summary_none"),)
    assert st.session_state["_last_selection_sig"] == frozenset()


def test_selection_summary_render_empty_never_toasts_after_deselecting_everything(fake):
    guided_review._render_selection_summary([mk()])
    fake.calls.clear()
    guided_review._render_selection_summary([])
    assert fake.of("toast") == []


def test_selection_summary_render_success_box_numbers(fake):
    modules = [mk("Alpha", "A1", "A1-1", ects=4), mk("Alpha", "A1", "A1-1", day=7, ects=4, ist_pruefung=True),
               mk("Beta", "B1", "B1-1", day=1, ects=3)]
    guided_review._render_selection_summary(modules)
    (_, args, _), = fake.of("success")
    assert args == (t("guided.summary", modules=2, sessions=3, ects="7", exams=1),)
    assert fake.of("warning") == []


def test_selection_summary_render_ects_formatted_without_trailing_zero(fake):
    guided_review._render_selection_summary([mk(ects=6)])
    text = fake.of("success")[0][1][0]
    assert "6 ECTS" in text
    assert "6.0" not in text


def test_selection_summary_render_fractional_ects_formatted_with_decimals(fake):
    half = ZHAWModule.model_construct(
        modulname="Alpha", modul_nr="A1", kurs_nr="A1-1", ects=2.5, wochentag="montag",
        startzeit=time(8, 15), endzeit=time(10), datum=DAY0, ist_pruefung=False,
    )
    guided_review._render_selection_summary([half])
    assert "2.5 ECTS" in fake.of("success")[0][1][0]


def test_selection_summary_render_leaves_out_ects_when_none_are_known(fake):
    guided_review._render_selection_summary([mk(ects=0)])
    text = fake.of("success")[0][1][0]
    assert text == t("guided.summary_no_ects", modules=1, sessions=1, exams=0)
    assert "ECTS" not in text


def test_selection_summary_render_conflicts_use_warning_with_count_suffix(fake):
    guided_review._render_selection_summary(conflict_modules(3))
    assert fake.of("success") == []
    (_, args, _), = fake.of("warning")
    base = t("guided.summary", modules=3, sessions=3, ects="9", exams=0)
    assert args[0] == base + " · " + t("guided.summary_conflicts", count=3)


def test_selection_summary_render_first_run_does_not_toast(fake):
    assert "_last_selection_sig" not in st.session_state
    guided_review._render_selection_summary([mk()])
    assert fake.of("toast") == []
    assert st.session_state["_last_selection_sig"] == frozenset({"A1"})


def test_selection_summary_render_toast_when_selection_changes(fake):
    guided_review._render_selection_summary([mk()])
    guided_review._render_selection_summary([mk(), mk("Beta", "B1", "B1-1", day=1)])
    (_, args, kwargs), = fake.of("toast")
    assert args == (t("guided.toast_updated", modules=2),)
    assert kwargs == {"icon": ":material/check_circle:"}


def test_selection_summary_render_no_toast_when_selection_is_unchanged(fake):
    modules = [mk(), mk("Beta", "B1", "B1-1", day=1)]
    guided_review._render_selection_summary(modules)
    guided_review._render_selection_summary(modules)
    guided_review._render_selection_summary(list(reversed(modules)))
    assert fake.of("toast") == []


def test_selection_summary_render_no_toast_when_only_sessions_change(fake):
    guided_review._render_selection_summary([mk()])
    guided_review._render_selection_summary([mk(), mk(day=7)])  # same module, one more session
    assert fake.of("toast") == []


def test_selection_summary_render_toast_after_going_from_empty_to_something(fake):
    guided_review._render_selection_summary([])
    guided_review._render_selection_summary([mk()])
    assert len(fake.of("toast")) == 1


def test_selection_summary_render_toast_reports_current_module_count(fake):
    guided_review._render_selection_summary([mk(), mk("Beta", "B1", "B1-1", day=1)])
    guided_review._render_selection_summary([mk()])
    assert fake.of("toast")[0][1] == (t("guided.toast_updated", modules=1),)


def test_selection_summary_render_signature_uses_module_group_keys(fake):
    guided_review._render_selection_summary(
        [mk("Alpha", "A1", "A1-1"), mk("Alpha", "A1", "A1-1", day=7), mk("Stat/Gruppe A", nr="", kurs="", day=2)]
    )
    assert st.session_state["_last_selection_sig"] == frozenset({"A1", "BASIS::stat"})


def test_selection_summary_render_next_link_scrolls_to_preview(fake):
    guided_review._render_selection_summary([mk()])
    (_, args, kwargs), = fake.of("markdown")
    assert args == (f'<a class="zp-next-link" href="#zp-step3-preview">{t("guided.next_to_preview")}</a>',)
    assert kwargs == {"unsafe_allow_html": True}


def test_selection_summary_render_next_link_also_with_conflicts(fake):
    guided_review._render_selection_summary(conflict_modules(1))
    assert len(fake.of("markdown")) == 1


def test_selection_summary_render_order_of_calls(fake):
    guided_review._render_selection_summary([mk()])
    guided_review._render_selection_summary([mk(), mk("Beta", "B1", "B1-1", day=1)])
    assert fake.names() == ["success", "markdown", "success", "toast", "markdown"]


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_selection_summary_render_texts_follow_the_language(fake, lang):
    st.session_state["ui_language"] = lang
    guided_review._render_selection_summary([mk(ects=5)])
    assert fake.of("success")[0][1][0] == t("guided.summary", modules=1, sessions=1, ects="5", exams=0)
    assert fake.of("success")[0][1][0].startswith("✓")


def test_selection_summary_render_texts_differ_between_languages(fake):
    texts = set()
    for lang in ("de", "en", "fr"):
        st.session_state["ui_language"] = lang
        fake.calls.clear()
        guided_review._render_selection_summary([])
        texts.add(fake.of("info")[0][1][0])
    assert len(texts) == 3


def test_selection_summary_render_does_not_mutate_selection(fake):
    modules = conflict_modules(2)
    before = [m.model_dump() for m in modules]
    guided_review._render_selection_summary(modules)
    assert [m.model_dump() for m in modules] == before


SUMMARY_APP = f"""
import sys
sys.path.insert(0, r"{SRC}")
from datetime import date
import streamlit as st
import guided_review
from models import ZHAWModule

def row(name, nr, kurs, day):
    return ZHAWModule(modulname=name, modul_nr=nr, kurs_nr=kurs, wochentag="montag", startzeit="08:15",
                      endzeit="10:00", ects=3, datum=date(2027, 3, 1 + day * 7))

st.session_state.setdefault("ui_language", "de")
mods = [row("Alpha", "A1", "A1-1", 0)]
if st.session_state.get("two"):
    mods.append(row("Beta", "B1", "B1-1", 0))
guided_review._render_selection_summary(mods)
"""


def test_selection_summary_in_a_real_app_run_switches_from_success_to_warning():
    at = AppTest.from_string(SUMMARY_APP).run(timeout=20)
    assert not at.exception
    assert len(at.success) == 1 and len(at.warning) == 0
    assert "1 Module" in at.success[0].value
    at.session_state["two"] = True
    at.run(timeout=20)
    assert not at.exception
    assert len(at.warning) == 1 and len(at.success) == 0
    assert "2 Module" in at.warning[0].value
    assert t("guided.summary_conflicts", count=1) in at.warning[0].value


# --------------------------------------------------------------------------
# _render_inline_conflict_card
# --------------------------------------------------------------------------


def test_inline_conflict_card_empty_selection_renders_nothing(fake):
    guided_review._render_inline_conflict_card([])
    assert fake.calls == []


def test_inline_conflict_card_no_conflicts_shows_only_success(fake):
    modules = [mk("Alpha", "A1", "A1-1", day=0), mk("Beta", "B1", "B1-1", day=1)]
    guided_review._render_inline_conflict_card(modules)
    assert fake.names() == ["success"]
    assert fake.of("success")[0][1] == (t("guided.conflicts_inline.none"),)


def test_inline_conflict_card_single_pair(fake):
    guided_review._render_inline_conflict_card(conflict_modules(1))
    assert fake.of("error")[0][1] == (t("guided.conflicts_inline.found", count=1),)
    lines = [call[1][0] for call in fake.of("markdown")]
    assert len(lines) == 1
    assert lines[0].startswith("- ")
    assert "G0C0-1" in lines[0] and "G0C1-1" in lines[0]
    captions = [call[1][0] for call in fake.of("caption")]
    assert captions == [t("guided.conflicts_inline.more")]


def test_inline_conflict_card_pair_line_names_both_courses_and_date(fake):
    a = mk("Alpha Kurs", "A1", "A1-1", day=0)
    b = mk("Beta Kurs", "B1", "B1-1", day=0)
    guided_review._render_inline_conflict_card([a, b])
    line = fake.of("markdown")[0][1][0]
    assert "A1-1" in line and "B1-1" in line
    assert "Alpha" in line and "Beta" in line
    assert "2027-03-01" in line


@pytest.mark.parametrize("pairs,shown,rest", [(1, 1, 0), (2, 2, 0), (3, 3, 0), (4, 3, 1), (5, 3, 2), (6, 3, 3)])
def test_inline_conflict_card_shows_at_most_three_pairs(fake, pairs, shown, rest):
    guided_review._render_inline_conflict_card(conflict_modules(pairs))
    assert fake.of("error")[0][1] == (t("guided.conflicts_inline.found", count=pairs),)
    assert len(fake.of("markdown")) == shown
    captions = [call[1][0] for call in fake.of("caption")]
    expected = ([t("conflicts.plain_more", count=rest)] if rest else []) + [t("guided.conflicts_inline.more")]
    assert captions == expected


def test_inline_conflict_card_most_affected_pairs_come_first(fake):
    modules = []
    # one pair colliding on 1 date, one pair colliding on 3 dates
    modules += [mk("Few A", "F1", "F1-1", day=20), mk("Few B", "F2", "F2-1", day=20)]
    for week in range(3):
        modules += [mk("Many A", "M1", "M1-1", day=7 * week, start="13:00", end="15:00"),
                    mk("Many B", "M2", "M2-1", day=7 * week, start="13:00", end="15:00")]
    guided_review._render_inline_conflict_card(modules)
    first, second = [call[1][0] for call in fake.of("markdown")]
    assert "M1-1" in first and "M2-1" in first
    assert "F1-1" in second and "F2-1" in second


def test_inline_conflict_card_same_course_groups_are_not_reported(fake):
    modules = [mk("Seminar/Gruppe A", "S1", "S1-1"), mk("Seminar/Gruppe B", "S1", "S1-1")]
    guided_review._render_inline_conflict_card(modules)
    assert fake.names() == ["success"]


def test_inline_conflict_card_marks_zusatzmodule_with_graduation_cap(fake):
    a = mk("Alpha", "A1", "A1-1", ist_zusatzmodul=True)
    b = mk("Beta", "B1", "B1-1")
    guided_review._render_inline_conflict_card([a, b])
    assert "🎓 A1-1" in fake.of("markdown")[0][1][0]


def test_inline_conflict_card_flags_open_exam_slots_as_tentative(fake):
    # The same exam offered on two dates: the student will sit only one of them.
    exam_1 = mk("Statistik Prüfung", "S1", "S1-1", day=0, ist_pruefung=True)
    exam_2 = mk("Statistik Prüfung", "S1", "S1-1", day=7, ist_pruefung=True)
    other = mk("Beta", "B1", "B1-1", day=0)
    guided_review._render_inline_conflict_card([exam_1, exam_2, other])
    assert t("conflicts.maybe_note") in fake.of("markdown")[0][1][0]


def test_inline_conflict_card_certain_conflict_has_no_maybe_note(fake):
    guided_review._render_inline_conflict_card(conflict_modules(1))
    assert t("conflicts.maybe_note") not in fake.of("markdown")[0][1][0]


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_inline_conflict_card_follows_language(fake, lang):
    st.session_state["ui_language"] = lang
    guided_review._render_inline_conflict_card(conflict_modules(1))
    assert fake.of("error")[0][1][0] == t("guided.conflicts_inline.found", count=1)
    fake.calls.clear()
    guided_review._render_inline_conflict_card([mk()])
    assert fake.of("success")[0][1][0] == t("guided.conflicts_inline.none")


def test_inline_conflict_card_does_not_mutate_selection(fake):
    modules = conflict_modules(4)
    before = [m.model_dump() for m in modules]
    guided_review._render_inline_conflict_card(modules)
    assert [m.model_dump() for m in modules] == before


def test_inline_conflict_card_is_idempotent(fake):
    modules = conflict_modules(4)
    guided_review._render_inline_conflict_card(modules)
    first = list(fake.calls)
    fake.calls.clear()
    guided_review._render_inline_conflict_card(modules)
    assert fake.calls == first


# --------------------------------------------------------------------------
# _render_semester_preview_grid
# --------------------------------------------------------------------------


def test_preview_grid_with_dates_draws_chart_and_captions(fake):
    all_modules = [mk("Alpha", "A1", "A1-1", day=0), mk("Beta", "B1", "B1-1", day=1)]
    guided_review._render_semester_preview_grid(all_modules, all_modules[:1])
    assert fake.of("caption")[0][1] == (t("guided.step3_preview_short"),)
    assert fake.popovers == [t("guided.step3_preview_caption")]
    (_, args, kwargs), = fake.of("plotly_chart")
    figure = args[0]
    assert kwargs == {"use_container_width": True}
    assert len(figure.data) >= 1
    assert fake.of("info") == []
    assert len(fake.of("caption")) == 1  # no "excluded" notes


def test_preview_grid_without_any_dates_shows_info_and_no_chart(fake):
    undated = [make_module(modulname="Alpha", modul_nr="A1", kurs_nr="A1-1")]
    guided_review._render_semester_preview_grid(undated, undated)
    assert fake.of("plotly_chart") == []
    assert fake.of("info")[0][1] == (t("guided.step3_preview_no_dates"),)
    # the explanation above the grid is still shown
    assert fake.of("caption")[0][1] == (t("guided.step3_preview_short"),)
    assert fake.popovers == [t("guided.step3_preview_caption")]


def test_preview_grid_empty_module_list_shows_info(fake):
    guided_review._render_semester_preview_grid([], [])
    assert fake.of("info")[0][1] == (t("guided.step3_preview_no_dates"),)
    assert fake.of("plotly_chart") == []


def test_preview_grid_notes_how_many_undated_rows_are_missing(fake):
    dated = mk("Alpha", "A1", "A1-1")
    undated = [make_module(modulname=f"Undated {i}", modul_nr=f"U{i}", kurs_nr=f"U{i}-1") for i in range(3)]
    guided_review._render_semester_preview_grid([dated] + undated, [dated])
    captions = [call[1][0] for call in fake.of("caption")]
    assert t("guided.step3_preview_excluded_caption", count=3) in captions
    assert len(fake.of("plotly_chart")) == 1


def test_preview_grid_notes_hidden_pruefungseinsicht_sessions(fake):
    dated = mk("Alpha", "A1", "A1-1")
    review = [mk("Alpha Prüfungseinsicht", "A1", "A1-9", day=40 + i) for i in range(2)]
    guided_review._render_semester_preview_grid([dated] + review, [dated])
    captions = [call[1][0] for call in fake.of("caption")]
    assert t("guided.step3_preview_excluded_pruefungseinsicht_caption", count=2) in captions
    assert not any("ohne Datum" in c for c in captions)


def test_preview_grid_shows_both_exclusion_notes_together(fake):
    dated = mk("Alpha", "A1", "A1-1")
    undated = make_module(modulname="Undated", modul_nr="U1", kurs_nr="U1-1")
    review = mk("Alpha Prüfungseinsicht", "A1", "A1-9", day=40)
    guided_review._render_semester_preview_grid([dated, undated, review], [dated])
    captions = [call[1][0] for call in fake.of("caption")]
    assert captions[1:] == [
        t("guided.step3_preview_excluded_caption", count=1),
        t("guided.step3_preview_excluded_pruefungseinsicht_caption", count=1),
    ]


def test_preview_grid_only_pruefungseinsicht_rows_means_no_chart(fake):
    review = [mk("Alpha Prüfungseinsicht", "A1", "A1-9")]
    guided_review._render_semester_preview_grid(review, [])
    assert fake.of("plotly_chart") == []
    assert fake.of("info")[0][1] == (t("guided.step3_preview_no_dates"),)


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_preview_grid_uses_the_palette_of_the_current_theme(fake, monkeypatch, theme):
    st.session_state["ui_theme"] = theme
    seen = {}

    def spy(all_modules, selected_modules, color_sequence=None):
        seen["colors"] = color_sequence
        return None, 0, 0

    monkeypatch.setattr(guided_review, "_semester_grid_figure", spy)
    guided_review._render_semester_preview_grid([mk()], [mk()])
    assert seen["colors"] == _chart_palettes()["default"]
    assert len(seen["colors"]) > 1


def test_preview_grid_palettes_of_light_and_dark_theme_differ(fake, monkeypatch):
    seen = []

    def spy(all_modules, selected_modules, color_sequence=None):
        seen.append(color_sequence)
        return None, 0, 0

    monkeypatch.setattr(guided_review, "_semester_grid_figure", spy)
    for theme in ("light", "dark"):
        st.session_state["ui_theme"] = theme
        guided_review._render_semester_preview_grid([mk()], [mk()])
    assert seen[0] != seen[1]


def test_preview_grid_passes_selection_through_to_the_figure(fake, monkeypatch):
    seen = {}

    def spy(all_modules, selected_modules, color_sequence=None):
        seen["all"], seen["selected"] = all_modules, selected_modules
        return None, 0, 0

    monkeypatch.setattr(guided_review, "_semester_grid_figure", spy)
    everything = [mk("Alpha", "A1", "A1-1"), mk("Beta", "B1", "B1-1", day=1)]
    chosen = everything[1:]
    guided_review._render_semester_preview_grid(everything, chosen)
    assert seen["all"] is everything and seen["selected"] is chosen


def test_preview_grid_zero_counts_add_no_notes(fake, monkeypatch):
    monkeypatch.setattr(guided_review, "_semester_grid_figure", lambda *a, **k: (object(), 0, 0))
    guided_review._render_semester_preview_grid([mk()], [])
    assert fake.names() == ["caption", "plotly_chart"]


def test_preview_grid_figure_marks_selected_courses_in_color_and_rest_grey(fake):
    selected = mk("Alpha", "A1", "A1-1", day=0)
    other = mk("Beta", "B1", "B1-1", day=1)
    guided_review._render_semester_preview_grid([selected, other], [selected])
    figure = fake.of("plotly_chart")[0][1][0]
    names = [trace.name for trace in figure.data]
    assert t("guided.step3_preview_unselected_legend") in names
    assert any("A1-1" in str(name) for name in names)


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_preview_grid_texts_follow_language(fake, lang):
    st.session_state["ui_language"] = lang
    guided_review._render_semester_preview_grid([], [])
    assert fake.of("info")[0][1] == (t("guided.step3_preview_no_dates"),)
    assert fake.of("caption")[0][1] == (t("guided.step3_preview_short"),)


def test_preview_grid_does_not_mutate_inputs(fake):
    all_modules = [mk("Alpha", "A1", "A1-1"), mk("Beta", "B1", "B1-1")]
    chosen = all_modules[:1]
    before = [m.model_dump() for m in all_modules]
    guided_review._render_semester_preview_grid(all_modules, chosen)
    assert [m.model_dump() for m in all_modules] == before
    assert chosen == all_modules[:1]


# --------------------------------------------------------------------------
# _render_selected_items_removal
# --------------------------------------------------------------------------

MODE_MODULE = lambda: t("guided.mode.module")  # noqa: E731
MODE_COURSE = lambda: t("guided.mode.course")  # noqa: E731
MODE_ROW = lambda: t("guided.mode.row")  # noqa: E731


def test_removal_module_mode_renders_nothing_even_with_selection(fake):
    st.session_state["selected_course_bases"] = ["Alpha"]
    st.session_state["selected_row_ids"] = [0]
    guided_review._render_selected_items_removal([mk()], MODE_MODULE())
    assert fake.calls == []


def test_removal_module_mode_in_other_languages(fake):
    for lang in ("en", "fr"):
        st.session_state["ui_language"] = lang
        st.session_state["selected_row_ids"] = [0]
        guided_review._render_selected_items_removal([mk()], t("guided.mode.module"))
    assert fake.calls == []


def test_removal_course_mode_without_state_renders_nothing(fake):
    guided_review._render_selected_items_removal([mk()], MODE_COURSE())
    assert fake.calls == []


def test_removal_row_mode_without_state_renders_nothing(fake):
    guided_review._render_selected_items_removal([mk()], MODE_ROW())
    assert fake.calls == []


@pytest.mark.parametrize("stale", [["Gibt es nicht"], [], ["alpha"]])  # keys are case sensitive
def test_removal_course_mode_ignores_unknown_bases(fake, stale):
    st.session_state["selected_course_bases"] = stale
    guided_review._render_selected_items_removal([mk("Alpha")], MODE_COURSE())
    assert fake.calls == []


@pytest.mark.parametrize("stale", [[5], [-1], [99, 100], []])
def test_removal_row_mode_ignores_unknown_row_ids(fake, stale):
    st.session_state["selected_row_ids"] = stale
    guided_review._render_selected_items_removal([mk(), mk(day=1)], MODE_ROW())
    assert fake.calls == []


def test_removal_course_mode_lists_selected_bases_in_expander_with_count(fake):
    modules = [mk("Alpha", "A1", "A1-1"), mk("Beta", "B1", "B1-1", day=1), mk("Gamma", "C1", "C1-1", day=2)]
    st.session_state["selected_course_bases"] = ["Alpha", "Gamma"]
    guided_review._render_selected_items_removal(modules, MODE_COURSE())
    (_, args, kwargs), = fake.of("expander")
    assert args == (t("guided.selected_list_expander", count=2),)
    assert kwargs == {"expanded": False}
    assert [c[1][0] for c in fake.of("col_markdown")] == ["- Alpha", "- Gamma"]
    assert fake.names()[-1] == "expander_exit"


def test_removal_course_mode_stale_keys_do_not_count(fake):
    st.session_state["selected_course_bases"] = ["Alpha", "Verschwunden"]
    guided_review._render_selected_items_removal([mk("Alpha")], MODE_COURSE())
    assert fake.of("expander")[0][1] == (t("guided.selected_list_expander", count=1),)
    assert [c[1][0] for c in fake.of("col_markdown")] == ["- Alpha"]


def test_removal_course_mode_groups_group_variants_under_their_base_title(fake):
    modules = [mk("Statistik II/Gruppe A", "S1", "S1-1"), mk("Statistik II/Gruppe B", "S1", "S1-2", day=1)]
    st.session_state["selected_course_bases"] = ["Statistik II"]
    guided_review._render_selected_items_removal(modules, MODE_COURSE())
    assert fake.of("expander")[0][1] == (t("guided.selected_list_expander", count=1),)
    assert [c[1][0] for c in fake.of("col_markdown")] == ["- Statistik II"]


def test_removal_course_mode_sorts_case_insensitively(fake):
    modules = [mk("cherry", "C1", "C1-1"), mk("Banana", "B1", "B1-1", day=1), mk("apple", "A1", "A1-1", day=2)]
    st.session_state["selected_course_bases"] = ["cherry", "Banana", "apple"]
    guided_review._render_selected_items_removal(modules, MODE_COURSE())
    assert [c[1][0] for c in fake.of("col_markdown")] == ["- apple", "- Banana", "- cherry"]


def test_removal_course_mode_handles_unicode_titles(fake):
    modules = [mk("Übungen zur Psychologie", "U1", "U1-1"), mk("Ärztliche Gesprächsführung", "A1", "A1-1", day=1)]
    st.session_state["selected_course_bases"] = ["Übungen zur Psychologie", "Ärztliche Gesprächsführung"]
    guided_review._render_selected_items_removal(modules, MODE_COURSE())
    texts = [c[1][0] for c in fake.of("col_markdown")]
    assert sorted(texts) == sorted(["- Übungen zur Psychologie", "- Ärztliche Gesprächsführung"])
    assert len(fake.of("button")) == 2


def test_removal_course_mode_button_per_item_with_key_and_help(fake):
    modules = [mk("Alpha", "A1", "A1-1"), mk("Beta", "B1", "B1-1", day=1)]
    st.session_state["selected_course_bases"] = ["Alpha", "Beta"]
    guided_review._render_selected_items_removal(modules, MODE_COURSE())
    buttons = fake.of("button")
    assert [b[1] for b in buttons] == [("✕",), ("✕",)]
    assert [b[2]["key"] for b in buttons] == [
        "remove_selected_selected_course_bases_Alpha",
        "remove_selected_selected_course_bases_Beta",
    ]
    assert {b[2]["help"] for b in buttons} == {t("guided.remove_selection_help")}


def test_removal_course_mode_without_a_click_changes_nothing(fake):
    st.session_state["selected_course_bases"] = ["Alpha", "Beta"]
    modules = [mk("Alpha", "A1", "A1-1"), mk("Beta", "B1", "B1-1", day=1)]
    guided_review._render_selected_items_removal(modules, MODE_COURSE())
    assert st.session_state["selected_course_bases"] == ["Alpha", "Beta"]
    assert fake.of("rerun") == []


def test_removal_course_mode_click_removes_exactly_that_item_and_reruns(monkeypatch):
    recorder = FakeStreamlit(pressed=["remove_selected_selected_course_bases_Beta"])
    monkeypatch.setattr(guided_review, "st", recorder)
    st.session_state["selected_course_bases"] = ["Alpha", "Beta", "Gamma"]
    modules = [mk("Alpha", "A1", "A1-1"), mk("Beta", "B1", "B1-1", day=1), mk("Gamma", "C1", "C1-1", day=2)]
    with pytest.raises(RerunRequested):
        guided_review._render_selected_items_removal(modules, MODE_COURSE())
    assert st.session_state["selected_course_bases"] == ["Alpha", "Gamma"]
    assert recorder.names()[-1] == "expander_exit"  # the expander was left cleanly while the rerun propagated


def test_removal_course_mode_click_on_last_item_empties_the_selection(monkeypatch):
    recorder = FakeStreamlit(pressed=["remove_selected_selected_course_bases_Alpha"])
    monkeypatch.setattr(guided_review, "st", recorder)
    st.session_state["selected_course_bases"] = ["Alpha"]
    with pytest.raises(RerunRequested):
        guided_review._render_selected_items_removal([mk("Alpha")], MODE_COURSE())
    assert st.session_state["selected_course_bases"] == []


def test_removal_course_mode_click_does_not_touch_other_selection_keys(monkeypatch):
    recorder = FakeStreamlit(pressed=["remove_selected_selected_course_bases_Alpha"])
    monkeypatch.setattr(guided_review, "st", recorder)
    st.session_state["selected_course_bases"] = ["Alpha", "Beta"]
    st.session_state["selected_row_ids"] = [0, 1]
    st.session_state["selected_module_keys"] = ["A1"]
    modules = [mk("Alpha", "A1", "A1-1"), mk("Beta", "B1", "B1-1", day=1)]
    with pytest.raises(RerunRequested):
        guided_review._render_selected_items_removal(modules, MODE_COURSE())
    assert st.session_state["selected_row_ids"] == [0, 1]
    assert st.session_state["selected_module_keys"] == ["A1"]


def test_removal_row_mode_lists_sessions_with_module_labels(fake):
    modules = [mk("Alpha", "A1", "A1-1", day=0), mk("Beta", "B1", "B1-1", day=1), mk("Gamma", "C1", "C1-1", day=2)]
    st.session_state["selected_row_ids"] = [2, 0]
    guided_review._render_selected_items_removal(modules, MODE_ROW())
    assert fake.of("expander")[0][1] == (t("guided.selected_list_expander", count=2),)
    labels = [c[1][0] for c in fake.of("col_markdown")]
    assert labels == [f"- {course_logic._module_label(modules[0])}", f"- {course_logic._module_label(modules[2])}"]
    assert "- A1 / A1-1 - Alpha" == labels[0]


def test_removal_row_mode_button_keys_use_the_row_index(fake):
    modules = [mk("Alpha", "A1", "A1-1", day=0), mk("Beta", "B1", "B1-1", day=1)]
    st.session_state["selected_row_ids"] = [1]
    guided_review._render_selected_items_removal(modules, MODE_ROW())
    assert [b[2]["key"] for b in fake.of("button")] == ["remove_selected_selected_row_ids_1"]


def test_removal_row_mode_ignores_out_of_range_ids_in_the_list(fake):
    modules = [mk("Alpha", "A1", "A1-1")]
    st.session_state["selected_row_ids"] = [0, 7, -3]
    guided_review._render_selected_items_removal(modules, MODE_ROW())
    assert fake.of("expander")[0][1] == (t("guided.selected_list_expander", count=1),)
    assert len(fake.of("button")) == 1


def test_removal_row_mode_sorts_by_label_case_insensitively(fake):
    modules = [mk("cherry", "c1", "c1-1"), mk("Banana", "B1", "B1-1", day=1), mk("apple", "a1", "a1-1", day=2)]
    st.session_state["selected_row_ids"] = [0, 1, 2]
    guided_review._render_selected_items_removal(modules, MODE_ROW())
    assert [c[1][0] for c in fake.of("col_markdown")] == [
        "- a1 / a1-1 - apple",
        "- B1 / B1-1 - Banana",
        "- c1 / c1-1 - cherry",
    ]


def test_removal_row_mode_click_removes_only_that_row_and_keeps_ids_sorted(monkeypatch):
    recorder = FakeStreamlit(pressed=["remove_selected_selected_row_ids_1"])
    monkeypatch.setattr(guided_review, "st", recorder)
    modules = [mk(f"Kurs {i}", f"K{i}", f"K{i}-1", day=i) for i in range(4)]
    st.session_state["selected_row_ids"] = [3, 1, 0]
    with pytest.raises(RerunRequested):
        guided_review._render_selected_items_removal(modules, MODE_ROW())
    assert st.session_state["selected_row_ids"] == [0, 3]


def test_removal_any_unknown_mode_is_treated_like_row_mode(fake):
    st.session_state["selected_row_ids"] = [0]
    guided_review._render_selected_items_removal([mk()], "irgendein anderer Modus")
    assert fake.of("expander")[0][1] == (t("guided.selected_list_expander", count=1),)
    assert fake.of("button")[0][2]["key"] == "remove_selected_selected_row_ids_0"


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_removal_mode_names_and_texts_per_language(fake, lang):
    st.session_state["ui_language"] = lang
    st.session_state["selected_course_bases"] = ["Alpha"]
    guided_review._render_selected_items_removal([mk("Alpha")], t("guided.mode.course"))
    assert fake.of("expander")[0][1] == (t("guided.selected_list_expander", count=1),)
    assert fake.of("button")[0][2]["help"] == t("guided.remove_selection_help")
    # the "module" mode name of the same language skips everything
    fake.calls.clear()
    guided_review._render_selected_items_removal([mk("Alpha")], t("guided.mode.module"))
    assert fake.calls == []


def test_removal_does_not_mutate_modules_or_state_without_click(fake):
    modules = [mk("Alpha", "A1", "A1-1"), mk("Beta", "B1", "B1-1", day=1)]
    before = [m.model_dump() for m in modules]
    st.session_state["selected_course_bases"] = ["Beta", "Alpha"]
    guided_review._render_selected_items_removal(modules, MODE_COURSE())
    assert [m.model_dump() for m in modules] == before
    assert st.session_state["selected_course_bases"] == ["Beta", "Alpha"]


REMOVAL_APP = f"""
import sys
sys.path.insert(0, r"{SRC}")
from datetime import date
import streamlit as st
import guided_review
from models import ZHAWModule
from ui_text import t

def row(name, nr, day):
    return ZHAWModule(modulname=name, modul_nr=nr, kurs_nr=nr + "-1", wochentag="montag", startzeit="08:15",
                      endzeit="10:00", ects=3, datum=date(2027, 3, 1 + day * 7))

st.session_state.setdefault("ui_language", "de")
st.session_state.setdefault("selected_course_bases", ["Alpha", "Beta", "Gamma"])
st.session_state.setdefault("selected_row_ids", [0, 1, 2])
mods = [row("Alpha", "A1", 0), row("Beta", "B1", 1), row("Gamma", "C1", 2)]
mode = t("guided.mode.course") if st.session_state.get("mode", "course") == "course" else t("guided.mode.row")
guided_review._render_selected_items_removal(mods, mode)
st.write("current:", st.session_state["selected_course_bases"], st.session_state["selected_row_ids"])
"""


def test_removal_course_click_in_a_real_app_run_removes_item_and_redraws():
    at = AppTest.from_string(REMOVAL_APP).run(timeout=20)
    assert not at.exception
    assert [b.key for b in at.button] == [
        "remove_selected_selected_course_bases_Alpha",
        "remove_selected_selected_course_bases_Beta",
        "remove_selected_selected_course_bases_Gamma",
    ]
    assert at.expander[0].label == t("guided.selected_list_expander", count=3)
    at.button(key="remove_selected_selected_course_bases_Beta").click().run(timeout=20)
    assert not at.exception
    assert at.session_state["selected_course_bases"] == ["Alpha", "Gamma"]
    assert at.session_state["selected_row_ids"] == [0, 1, 2]
    assert [b.key for b in at.button] == [
        "remove_selected_selected_course_bases_Alpha",
        "remove_selected_selected_course_bases_Gamma",
    ]
    assert at.expander[0].label == t("guided.selected_list_expander", count=2)


def test_removal_row_click_in_a_real_app_run_removes_item_and_redraws():
    at = AppTest.from_string(REMOVAL_APP)
    at.session_state["mode"] = "row"
    at.run(timeout=20)
    assert not at.exception
    assert len(at.button) == 3
    at.button(key="remove_selected_selected_row_ids_0").click().run(timeout=20)
    assert not at.exception
    assert at.session_state["selected_row_ids"] == [1, 2]
    assert at.session_state["selected_course_bases"] == ["Alpha", "Beta", "Gamma"]
    assert len(at.button) == 2


def test_removal_removing_every_item_makes_the_list_disappear():
    at = AppTest.from_string(REMOVAL_APP)
    at.session_state["selected_course_bases"] = ["Alpha"]
    at.run(timeout=20)
    assert len(at.button) == 1
    at.button(key="remove_selected_selected_course_bases_Alpha").click().run(timeout=20)
    assert not at.exception
    assert at.session_state["selected_course_bases"] == []
    assert len(at.button) == 0
    assert len(at.expander) == 0
