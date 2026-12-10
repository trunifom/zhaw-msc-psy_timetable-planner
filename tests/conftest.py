import logging
import sys
from pathlib import Path

import pytest

SRC_PATH = Path(__file__).resolve().parent.parent / "src"
if str(SRC_PATH) not in sys.path:
    sys.path.insert(0, str(SRC_PATH))

# tests/test_app_helpers.py imports src/app.py directly to reach a handful
# of pure, Streamlit-independent helper functions. Doing that outside a
# real `streamlit run` session makes Streamlit's own runtime log a
# "missing ScriptRunContext! This warning can be ignored when running in
# bare mode." line (harmless - confirmed by hand before adding that test
# file) for every such call during collection/import. Raised to ERROR here
# purely to keep `pytest -q` output readable; does not affect what the
# tests check.
logging.getLogger("streamlit.runtime.scriptrunner_utils.script_run_context").setLevel(logging.ERROR)


# Some AppTest scripts flip module-level switches in app_settings (e.g.
# SHOW_PLAN_DOCUMENT_EXPORT, EXPORT_SECTION_PLACEMENT) to test the other
# configuration. The settings module is shared by the whole test session, so
# every test starts from - and leaves behind - the shipped values.
_SETTINGS_SWITCHES = ("SHOW_PLAN_DOCUMENT_EXPORT", "EXPORT_SECTION_PLACEMENT")


@pytest.fixture(autouse=True)
def _restore_settings_switches():
    import app_settings

    saved = {name: getattr(app_settings, name) for name in _SETTINGS_SWITCHES}
    yield
    for name, value in saved.items():
        setattr(app_settings, name, value)
