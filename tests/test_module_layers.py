"""
Architecture guard for the split of the former 6000-line src/app.py (2026-12).

The UI is now a stack of small modules. This file keeps that stack honest:
  - every module of src/ has a declared layer (a new file must be classified),
  - a module only imports modules of a LOWER layer (so no import cycles can
    creep in and every module can be imported and tested on its own),
  - nobody but the entry point imports `app`,
  - the Streamlit-free backend never imports streamlit or a UI module,
  - app.py stays a thin entry point.

The imports are read from the syntax tree, so nothing is executed.
"""

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "src"

# Lower number = lower layer. A module may import modules of a strictly lower
# layer only. Modules in the same layer must not import each other.
LAYERS: dict[str, int] = {
    # 0 - no dependencies on other project modules
    "app_settings": 0,
    "course_logic": 0,
    "logging_setup": 0,
    "models": 0,
    "pdf_writer": 0,
    "ui_theme": 0,
    # 1 - backend and text lookup
    "app_state": 1,
    "data_loader": 1,
    "export": 1,
    "group_logic": 1,
    "i18n": 1,
    "scheduler": 1,
    # 2
    "language_state": 2,
    "plan_document": 2,
    "ui_text": 2,
    # 3 - small UI building blocks
    "filters": 3,
    "table_styles": 3,
    "ui_components": 3,
    "ui_labels": 3,
    # 4 - display logic and sections that only need the blocks above
    "absence": 4,
    "conflict_summary": 4,
    "export_tab": 4,
    "selection_widgets": 4,
    "tab_raw_data": 4,
    "upload_section": 4,
    # 5
    "charts": 5,
    "tab_conflicts": 5,
    # 6
    "guided_review": 6,
    "tab_dashboard": 6,
    "tab_timetable": 6,
    # 7
    "guided_planning": 7,
    # 8 - the entry point
    "app": 8,
}

# These never touch Streamlit and must stay importable without it.
STREAMLIT_FREE = {
    "course_logic",
    "data_loader",
    "export",
    "logging_setup",
    "models",
    "pdf_writer",
    "plan_document",
    "scheduler",
}

APP_MAX_LINES = 700


def _source_modules() -> set[str]:
    return {p.stem for p in SRC.glob("*.py") if p.stem != "__init__"}


def _imports_of(module: str) -> tuple[set[str], set[str]]:
    """(project modules imported, third-party top-level packages imported) - anywhere in the file."""
    project = _source_modules()
    tree = ast.parse((SRC / f"{module}.py").read_text(encoding="utf-8"))
    ours: set[str] = set()
    others: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [alias.name.split(".")[0] for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names = [node.module.split(".")[0]]
        else:
            continue
        for name in names:
            (ours if name in project else others).add(name)
    ours.discard(module)
    return ours, others


def test_every_module_has_a_declared_layer():
    missing = sorted(_source_modules() - set(LAYERS))
    stale = sorted(set(LAYERS) - _source_modules())
    assert not missing, f"new module(s) without a layer in tests/test_module_layers.py: {missing}"
    assert not stale, f"layer entries for modules that no longer exist: {stale}"


@pytest.mark.parametrize("module", sorted(LAYERS))
def test_a_module_only_imports_lower_layers(module):
    ours, _ = _imports_of(module)
    offenders = sorted(name for name in ours if LAYERS[name] >= LAYERS[module])
    assert not offenders, (
        f"{module} (layer {LAYERS[module]}) imports {offenders} from the same or a higher layer; "
        "move the shared code down, or pass it in as an argument"
    )


def test_nothing_imports_the_entry_point():
    for module in sorted(_source_modules() - {"app"}):
        ours, _ = _imports_of(module)
        assert "app" not in ours, f"{module} imports app"


@pytest.mark.parametrize("module", sorted(STREAMLIT_FREE))
def test_backend_modules_do_not_import_streamlit_or_the_ui(module):
    ours, others = _imports_of(module)
    assert "streamlit" not in others, f"{module} must stay usable without Streamlit"
    ui_modules = {name for name, layer in LAYERS.items() if layer >= 3}
    assert not (ours & ui_modules), f"{module} imports UI module(s) {sorted(ours & ui_modules)}"


def test_import_graph_is_acyclic():
    graph = {m: _imports_of(m)[0] for m in _source_modules()}
    state: dict[str, int] = {}

    def visit(node: str, path: list[str]) -> None:
        state[node] = 1
        for dep in graph[node]:
            assert state.get(dep) != 1, "import cycle: " + " -> ".join([*path, node, dep])
            if dep not in state:
                visit(dep, [*path, node])
        state[node] = 2

    for module in sorted(graph):
        if module not in state:
            visit(module, [])


def test_app_py_stays_a_thin_entry_point():
    lines = (SRC / "app.py").read_text(encoding="utf-8").count("\n") + 1
    assert lines <= APP_MAX_LINES, (
        f"app.py has {lines} lines (limit {APP_MAX_LINES}); put new display logic into the module that owns it"
    )


def test_app_py_defines_only_page_level_functions():
    tree = ast.parse((SRC / "app.py").read_text(encoding="utf-8"))
    defined = {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}
    assert defined == {
        "_follow_language_switch",
        "_render_header_language_switcher",
        "_sidebar_has_content",
        "render_sidebar",
        "_guided_flow_step_statuses",
        "_render_step_progress_indicator",
        "_keep_main_tab",
        "_main_tab_specs",
        "main",
        "_run_with_crash_hint",  # entry point: crash hint around main() (2026-12-17)
    }
