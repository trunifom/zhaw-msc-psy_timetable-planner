"""
ZHAW MSc Psychology - Timetable Planner (upload)
Description: The upload card and everything that happens to an uploaded file:
validation, parsing via data_loader, the warnings about dropped/duplicate rows,
friendly error messages, and clearing/replacing a slot (main list or
Zusatzmodule).

Split out of app.py (2026-12). The parsing rules themselves are data_loader.py.
"""

import io
from typing import Any, List

import pandas as pd
import streamlit as st

import app_settings as settings
from course_logic import _count_modules, _family_variant_overrides
from data_loader import (
    DataLoaderError,
    UploadRejectedError,
    ensure_row_limit,
    load_schedule_from_dataframe,
    read_csv_bytes,
    validate_upload,
)
from logging_setup import get_logger
from scheduler import find_time_conflicts
from ui_components import card
from ui_text import t

logger = get_logger(__name__)


def _format_user_facing_error(exc: Exception) -> str:
    """
    Turn a caught exception into a short, non-technical string suitable for
    st.error(..., error=...) interpolation.

    Most exceptions this app catches already carry a clean, hand-written
    message (DataLoaderError/MissingColumnError from data_loader.py, or a
    plain pandas parser error) - `str(exc)` is fine for those as-is. The one
    exception (pun intended) is `pydantic.ValidationError`: its default
    `str()` is a multi-line technical dump per failed field, complete with a
    "For further information visit https://errors.pydantic.dev/..." link -
    informative for a developer, intimidating for a student who just wants
    to know their Excel file has a typo. When one of those reaches here
    (they generally shouldn't - data_loader.load_schedule_from_dataframe()
    catches per-row ValidationErrors internally - but pandas' own CSV/Excel
    parsers can also raise ValueError subclasses that land in the same
    `except ValueError` branch as a real ValidationError would), this
    condenses it to one "field: message" line per problem instead.

    DataLoaderError and its subclasses (MissingColumnError,
    DataSanitizationError) instead carry an `i18n_key`/`i18n_kwargs` pair
    (see data_loader.py) so their message can be shown in the current UI
    language rather than data_loader.py's hardcoded English wording - that
    mismatch (an otherwise-translated sentence wrapping a raw English
    fragment) was a reported bug, so this is checked before falling back to
    plain str(exc).
    """
    i18n_key = getattr(exc, "i18n_key", None)
    if i18n_key:
        return t(i18n_key, **getattr(exc, "i18n_kwargs", {}))

    errors_method = getattr(exc, "errors", None)
    if callable(errors_method):
        try:
            details = errors_method()
        except Exception:
            details = None
        if details:
            lines = [f"{'.'.join(str(p) for p in d.get('loc', ())) or '?'}: {d.get('msg', '')}" for d in details]
            return "; ".join(lines)
    return str(exc)


def _recompute_combined_modules() -> None:
    """
    Rebuild the derived st.session_state.processed_modules (main + Zusatz)
    and its cached conflicts, from the two source lists
    (processed_modules_main, processed_modules_zusatz). Call this any time
    either source list changes (new upload, or a file being removed) - see
    init_session_state()'s docstring for why the combined list is kept as
    its own key rather than recomputed ad hoc by every reader.
    """
    st.session_state.processed_modules = (
        list(st.session_state.get("processed_modules_main") or [])
        + list(st.session_state.get("processed_modules_zusatz") or [])
    )
    st.session_state.variant_overrides = _family_variant_overrides(st.session_state.processed_modules)
    st.session_state.conflicts = find_time_conflicts(
        st.session_state.processed_modules, max_pairs=settings.MAX_CONFLICT_PAIRS
    )


def handle_file_upload(uploaded_file: Any, ist_zusatzmodul: bool = False) -> None:
    """
    Handles the parsing of the uploaded file with comprehensive error handling.
    Supports CSV and Excel files.

    Args:
        uploaded_file: the file object from st.file_uploader.
        ist_zusatzmodul: False for the main schedule upload, True for the
            optional second "Zusatzmodule" upload (Passerelle students'
            supplementary Bachelor-level modules). Determines both which
            session-state slot (raw_data/processed_modules_main
            vs. raw_data_zusatz/processed_modules_zusatz) this upload
            populates, and the ist_zusatzmodul tag on every resulting
            ZHAWModule (see data_loader.load_schedule_from_dataframe).

    Side effects (all on success): populates the raw_data/processed_modules
    slot matching `ist_zusatzmodul`, recomputes the combined
    processed_modules + conflicts (see _recompute_combined_modules()),
    resets selected_modules/selected_module_keys/selected_course_bases (a
    new upload invalidates any prior selection made against the old
    combined dataset), and shows a success toast. On failure it renders an
    st.error()/st.info() and leaves session state untouched.

    CSV vs. Excel handling differs deliberately:
      - CSV: there is exactly one "sheet" and pandas' default header=0
        parsing is used directly - real ZHAW CSV exports are expected to
        have a clean header row as the first line.
      - Excel: real ZHAW Excel exports are inconsistent - the actual
        timetable can live on any sheet (not necessarily the first), and
        that sheet can have several metadata/banner rows above the real
        header row (e.g. a title, an export timestamp). To cope with this
        without hard-coding assumptions, every sheet is read with
        header=None (so nothing is assumed to be a header yet) and handed to
        load_schedule_from_dataframe(), which internally scans the first
        rows to locate and promote the real header
        (see data_loader._try_reheader_from_rows). We keep trying sheets
        until one of them parses successfully into the required schema, and
        use the first one that works. If none of them parse, we surface the
        last error we saw (or a generic "no matching sheet" error).
    """
    raw_data_key = "raw_data_zusatz" if ist_zusatzmodul else "raw_data"
    modules_key = "processed_modules_zusatz" if ist_zusatzmodul else "processed_modules_main"
    file_id_key = "raw_data_zusatz_file_id" if ist_zusatzmodul else "raw_data_file_id"
    failed_key = _upload_failure_key(ist_zusatzmodul)

    try:
        # Refuse oversized/suspicious/unsupported files BEFORE parsing them
        # (see data_loader.validate_upload): the size limit must hold even
        # when Streamlit's own server.maxUploadSize was not picked up.
        raw_bytes = uploaded_file.getvalue()
        extension = validate_upload(uploaded_file.name, raw_bytes, settings.MAX_UPLOAD_MB * 1024 * 1024)
        max_rows = settings.MAX_UPLOAD_ROWS

        # Everything is parsed into locals first and committed to the session
        # in ONE step below - so a file that fails half-way can never leave
        # a mix of the old and the new upload behind.
        load_stats: dict = {}
        sheet_name = None
        if extension == ".csv":
            raw_df = read_csv_bytes(raw_bytes, max_rows)
            processed_modules = load_schedule_from_dataframe(
                raw_df, ist_zusatzmodul=ist_zusatzmodul, stats=load_stats
            )
            if not processed_modules:
                raise DataLoaderError("The file contains no data rows.", i18n_key="upload.error_no_rows")
        else:  # ".xlsx" - validate_upload() lets nothing else through
            xls = pd.ExcelFile(io.BytesIO(raw_bytes))
            last_error: Exception | None = None
            raw_df = None
            processed_modules = []

            # Try every sheet in order, header=None so data_loader can locate
            # the real header row itself (see docstring above). We stop at
            # the first sheet that yields a valid schedule.
            for candidate_name in xls.sheet_names:
                candidate_df = pd.read_excel(xls, sheet_name=candidate_name, header=None, nrows=max_rows + 1)
                if candidate_df.empty:
                    continue
                ensure_row_limit(candidate_df, max_rows)

                try:
                    load_stats = {}
                    candidate_modules = load_schedule_from_dataframe(
                        candidate_df, ist_zusatzmodul=ist_zusatzmodul, stats=load_stats
                    )
                    if not candidate_modules:
                        raise DataLoaderError(
                            "The sheet contains no data rows.", i18n_key="upload.error_no_rows"
                        )
                except UploadRejectedError:
                    raise
                except Exception as err:
                    # This sheet didn't contain a valid schedule (e.g. it's a
                    # notes/legend sheet) - remember the error in case ALL
                    # sheets fail, but keep trying the remaining sheets. INFO
                    # (not WARNING/ERROR): a non-matching sheet in a
                    # multi-sheet workbook is expected, normal behavior, not
                    # a problem in itself - only worth escalating if *every*
                    # sheet fails (see the "raise last_error" below).
                    logger.info(f"Sheet '{candidate_name}' did not contain a valid schedule: {err}")
                    last_error = err
                    continue

                raw_df, processed_modules, sheet_name = candidate_df, candidate_modules, candidate_name
                break

            if raw_df is None:
                # No sheet could be parsed into the required schema.
                if last_error is not None:
                    raise last_error
                # `i18n_key=` (not a pre-translated `message=`): `message`
                # stays a stable English string for logging, while
                # `_format_user_facing_error()` shows the translation matching
                # the CURRENT UI language.
                raise DataLoaderError("No readable worksheet found in the uploaded file.", i18n_key="upload.no_sheet")

        # Success: commit raw data, modules, file id and a fresh selection.
        st.session_state[raw_data_key] = raw_df
        st.session_state[file_id_key] = uploaded_file.file_id
        st.session_state[modules_key] = processed_modules
        st.session_state.pop(failed_key, None)
        _recompute_combined_modules()
        _reset_selection_state()
        if sheet_name is not None:
            st.toast(t("upload.success_sheet", sheet_name=sheet_name), icon=":material/check_circle:")
        else:
            st.toast(t("upload.success"), icon=":material/check_circle:")
        _warn_if_rows_dropped(load_stats)
        _warn_if_dates_missing(processed_modules)

    except Exception as exc:
        # A rejected file must never be presented as loaded: drop whatever
        # this slot held before (it would otherwise sit under the new file's
        # name) and remember the failure by file id, so the message survives
        # the next rerun without re-parsing the file every time.
        _clear_upload_slot(ist_zusatzmodul)
        st.session_state[failed_key] = (uploaded_file.file_id, exc)
        _show_upload_error(exc)


def _upload_failure_key(ist_zusatzmodul: bool) -> str:
    return "upload_failure_zusatz" if ist_zusatzmodul else "upload_failure_main"


def _reset_selection_state() -> None:
    """Forget every selection made against the previous dataset (a new/removed upload invalidates it)."""
    st.session_state.selected_modules = []
    st.session_state.selected_module_keys = []
    st.session_state.excluded_module_components = []
    st.session_state.selected_course_bases = []
    st.session_state.selected_row_ids = []


def _clear_upload_slot(ist_zusatzmodul: bool) -> None:
    """Empty the main or Zusatz upload slot and recombine; the selection is reset with it."""
    suffix = "_zusatz" if ist_zusatzmodul else ""
    main_suffix = "_zusatz" if ist_zusatzmodul else "_main"
    st.session_state[f"raw_data{suffix}"] = None
    st.session_state[f"raw_data{suffix}_file_id"] = None
    st.session_state[f"processed_modules{main_suffix}"] = []
    _recompute_combined_modules()
    _reset_selection_state()


def _show_upload_error(exc: BaseException) -> None:
    """
    Render the message for a failed upload, matching the failure type:
    expected, user-caused problems (wrong/unsuitable file) are logged at
    WARNING without a traceback; anything else is an app bug (ERROR + traceback).
    """
    if isinstance(exc, UploadRejectedError):
        logger.warning(f"Upload rejected: {exc}")
        st.error(_format_user_facing_error(exc))
    elif isinstance(exc, DataLoaderError):
        logger.warning(f"Upload rejected: {exc}")
        st.error(t("upload.known_error", error=_format_user_facing_error(exc)))
    elif isinstance(exc, ValueError):
        # A raw pandas parser error (pandas.errors.ParserError subclasses
        # ValueError) or a pydantic.ValidationError that escaped data_loader:
        # a data-quality problem in the user's file, not an app bug.
        logger.warning(f"Upload rejected due to a data validation error: {exc}")
        st.error(t("upload.validation_error", error=_format_user_facing_error(exc)))
        st.info(t("upload.validation_hint"))
    else:
        logger.error("Unexpected error while processing an uploaded file.", exc_info=exc)
        st.error(t("upload.unexpected_error"))


def _warn_if_rows_dropped(stats: dict) -> None:
    """Tell the student when rows of their file failed validation and were not imported."""
    dropped = int(stats.get("dropped_rows", 0) or 0)
    if dropped:
        st.warning(t("upload.rows_dropped", count=dropped))
    duplicates = int(stats.get("duplicate_rows", 0) or 0)
    if duplicates:
        st.caption(t("upload.duplicates_removed", count=duplicates))
    corrected = int(stats.get("weekday_corrected", 0) or 0)
    if corrected:
        st.caption(t("upload.weekday_corrected", count=corrected))


def _warn_if_dates_missing(modules: List) -> None:
    """Surface a visible warning if rows lost their date during import (each row is expected to carry one)."""
    missing = sum(1 for m in modules if getattr(m, "datum", None) is None)
    if missing:
        st.warning(t("upload.dates_missing", count=missing))


def _render_upload_section() -> None:
    """
    Renders "Schritt 1: Kursliste hochladen" as a prominent card in the main
    area (directly under the title, above the tabs) - pilot feedback: the
    uploader used to sit in the sidebar and testers had to search for it
    ("ich erwartete ihn auf der Hauptseite"). Holds the required Master
    course-list uploader (drag & drop), a one-line success summary once a
    file is loaded, and - collapsed, since only a small group needs it - the
    optional Passerelle "Zusatzmodule" uploader.

    Must run BEFORE anything that reads st.session_state.processed_modules
    in the same script run (main() calls it first for that reason): the
    "file removed -> full reset" branches below write those keys.

    Both uploaders keep explicit, stable `key=`s and neither this function
    nor its callers use an extra st.rerun() - see the comments on the
    uploaders for the (historical) widget-state bugs that makes necessary.
    """
    with card("upload", t("upload.card_title")):
        st.caption(t("upload.card_hint"))
        with st.popover(t("upload.where_to_get")):
            st.markdown(t("app.quickstart_requirements"))

        # Explicit `key=` (not just relying on Streamlit's auto-generated
        # widget identity): without it, this uploader lost its already-
        # attached file - reverting to "no file", which then falsely
        # triggered the full-reset `else` branch below - the moment
        # ANOTHER widget elsewhere in the same rerun used a *dynamically
        # changing* key (e.g. the guided-planning "Alle auswählen" button
        # bumping its data_editor's key, see _select_all_controls()).
        # Reproduced live: with both a main and a Zusatzmodule file
        # loaded, clicking "Alle auswählen" called st.rerun(), and on
        # that very next run this uploader's auto-generated identity
        # shifted enough to come back empty, wiping the whole session
        # even though the user never touched either upload widget. A
        # stable, explicit key removes that dependency on the rest of
        # the script's widget layout entirely.
        uploaded_file = st.file_uploader(
            t("sidebar.upload_label"),
            type=["csv", "xlsx"],
            help=t("sidebar.upload_help", max_mb=settings.MAX_UPLOAD_MB),
            key="upload_main",
        )

        if uploaded_file is not None:
            # Only trigger processing if this is actually a new file.
            # Streamlit reruns this function on every interaction
            # (including ones unrelated to the uploader, e.g. toggling a
            # checkbox elsewhere), and st.file_uploader keeps returning
            # the same UploadedFile on every rerun as long as the widget
            # still shows it - so without this guard we'd re-parse the
            # file (and re-fire the success toast, and reset the
            # selection) on every single rerun. Compares Streamlit's own
            # UploadedFile.file_id (a stable per-upload identifier) - an
            # earlier version compared `uploaded_file.name` against
            # `str(st.session_state.raw_data)` (the stringified parsed
            # dataframe's cell *values*), which almost never contains the
            # filename and so never actually skipped reprocessing.
            failure = st.session_state.get(_upload_failure_key(False))
            if failure and failure[0] == uploaded_file.file_id:
                # Same rejected file as on the previous run: show the stored
                # message again instead of re-parsing it on every click.
                _show_upload_error(failure[1])
            elif st.session_state.raw_data_file_id != uploaded_file.file_id:
                with st.spinner(t("sidebar.parsing")):
                    handle_file_upload(uploaded_file)
        else:
            # Reset state if the main file is removed. This is a full
            # reset, including any Zusatzmodule upload below - a
            # Passerelle student's supplementary modules are only
            # meaningful in the context of their main MSc schedule, so
            # "remove the main file" is treated as "start over"
            # end-to-end, same as before this feature existed.
            st.session_state.raw_data = None
            st.session_state.raw_data_file_id = None
            st.session_state.processed_modules_main = []
            st.session_state.raw_data_zusatz = None
            st.session_state.raw_data_zusatz_file_id = None
            st.session_state.processed_modules_zusatz = []
            st.session_state.processed_modules = []
            st.session_state.conflicts = []
            st.session_state.pop(_upload_failure_key(False), None)
            st.session_state.pop(_upload_failure_key(True), None)
            _reset_selection_state()
            # Force the Zusatzmodule uploader widget below to remount
            # under a fresh key THIS SAME rerun (see
            # init_session_state()'s docstring for zusatz_uploader_
            # version) - otherwise it would still be holding its
            # previously attached file, immediately re-enter the "new
            # file" branch below (since raw_data_zusatz_file_id was just
            # cleared above), and repopulate processed_modules_zusatz
            # right back, silently undermining this "full reset".
            st.session_state.zusatz_uploader_version += 1

        if st.session_state.get("processed_modules_main"):
            main_rows = st.session_state.processed_modules_main
            st.success(
                t(
                    "upload.summary",
                    rows=len(main_rows),
                    modules=_count_modules(main_rows),
                )
            )

        with st.expander(t('sidebar.section.zusatzmodule'), expanded=bool(st.session_state.get("processed_modules_zusatz"))):
            st.caption(t("sidebar.zusatzmodule.short"))
            st.markdown(t("sidebar.zusatzmodule.description"))

            uploaded_file_zusatz = st.file_uploader(
                t("sidebar.zusatzmodule.upload_label"),
                type=["csv", "xlsx"],
                help=t("sidebar.zusatzmodule.upload_help", max_mb=settings.MAX_UPLOAD_MB),
                key=f"upload_zusatz_{st.session_state.zusatz_uploader_version}",
            )

            if uploaded_file_zusatz is not None:
                # Same file_id-based "only reprocess a genuinely new file"
                # guard as the main uploader above.
                failure_zusatz = st.session_state.get(_upload_failure_key(True))
                if failure_zusatz and failure_zusatz[0] == uploaded_file_zusatz.file_id:
                    _show_upload_error(failure_zusatz[1])
                elif st.session_state.raw_data_zusatz_file_id != uploaded_file_zusatz.file_id:
                    with st.spinner(t("sidebar.parsing")):
                        handle_file_upload(uploaded_file_zusatz, ist_zusatzmodul=True)
            else:
                # Removing only the Zusatzmodule upload must not touch the
                # main schedule (see docs/planung/KONZEPT-passerelle-
                # zusatzmodule.md section 8, risk 3) - just drop the Zusatz
                # source and recombine from whatever main data remains.
                st.session_state.pop(_upload_failure_key(True), None)
                if st.session_state.raw_data_zusatz is not None or st.session_state.processed_modules_zusatz:
                    _clear_upload_slot(True)

            # Rendered AFTER the Zusatz upload was processed above (not next to
            # the main summary): otherwise it would lag one rerun behind.
            if st.session_state.get("processed_modules_zusatz"):
                zusatz_rows = st.session_state.processed_modules_zusatz
                st.success(
                    t(
                        "upload.summary_zusatz",
                        rows=len(zusatz_rows),
                        modules=_count_modules(zusatz_rows),
                    )
                )
