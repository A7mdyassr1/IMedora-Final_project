"""Static and runtime isolation checks for the harness package.

- Harness modules import only the standard library, pydantic and ai.evaluation.xling itself at module level.
  Optional heavy libraries are imported lazily (inside functions) and only by the module that owns them:
  sentence_transformers by encoders.py, psutil by resources.py.
- No harness module writes, deletes or renames files - except artifacts.py, which may only create new files
  exclusively (open mode "xb", exclusive mkdir, or an exclusive hard link that never replaces an existing name).
- Gate code never touches diagnostic labels.
- No production module imports the harness.
- Importing the harness loads no production AI module and no model/provider library.
"""
import ast
import subprocess
import sys
from pathlib import Path

import pytest

from ai.evaluation.xling.constants import AI_PACKAGE_DIR

PACKAGE_DIR = Path(__file__).resolve().parents[1]
HARNESS_MODULES = sorted(p for p in PACKAGE_DIR.glob("*.py"))
# Every module that selects, pools, judges, covers or scores - none may read diagnostic labels.
GATE_MODULES = [PACKAGE_DIR / n for n in ("eligibility.py", "pooling.py", "judging.py", "coverage.py",
                                          "metrics.py", "stats.py", "determinism.py", "artifacts.py",
                                          "encoders.py", "index.py", "retrieval.py", "resources.py", "layer_a.py",
                                          "planner.py", "bindings.py", "layer_b.py", "layer_c.py",
                                          "search_contract.py", "reviews.py", "gates.py", "orchestrator.py",
                                          "judge_io.py", "model_artifacts.py")]
LAZY_ALLOWED = {"encoders.py": {"sentence_transformers"}, "resources.py": {"psutil"}}
WRITER_MODULE = "artifacts.py"
ALLOWED_THIRD_PARTY = {"pydantic"}
WRITE_ATTRIBUTES = {"write_text", "write_bytes", "mkdir", "unlink", "rmdir", "rename", "replace", "touch",
                    "rmtree", "remove", "removedirs", "makedirs", "chmod", "symlink_to", "hardlink_to", "save", "link"}
FORBIDDEN_LIBRARIES = {"torch", "transformers", "sentence_transformers", "huggingface_hub", "openai", "anthropic",
                       "httpx", "requests", "urllib3", "psutil", "numpy"}


def _tree(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def test_harness_modules_found():
    names = {p.name for p in HARNESS_MODULES}
    assert {"constants.py", "corpus.py", "dataset.py", "schemas.py", "eligibility.py", "network.py"} <= names


def _imports(tree: ast.Module):
    """(module, inside_function) for every import statement."""
    out = []

    def visit(node, in_function):
        for child in ast.iter_child_nodes(node):
            nested = in_function or isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
            if isinstance(child, ast.Import):
                out.extend((a.name, in_function) for a in child.names)
            elif isinstance(child, ast.ImportFrom):
                assert child.level == 0, "use absolute imports"
                out.append((child.module or "", in_function))
            visit(child, nested)

    visit(tree, False)
    return out


@pytest.mark.parametrize("path", HARNESS_MODULES, ids=lambda p: p.name)
def test_imports_are_stdlib_pydantic_or_harness(path):
    for module, lazy in _imports(_tree(path)):
        top = module.split(".")[0]
        ok = (top in sys.stdlib_module_names or top in ALLOWED_THIRD_PARTY
              or module == "ai.evaluation.xling" or module.startswith("ai.evaluation.xling.")
              or (lazy and top in LAZY_ALLOWED.get(path.name, set())))
        assert ok, f"{path.name} imports {module!r}{' lazily' if lazy else ' at module level'}"


def test_heavy_libraries_are_only_lazy():
    for path in HARNESS_MODULES:
        for module, lazy in _imports(_tree(path)):
            if module.split(".")[0] in {"sentence_transformers", "torch", "transformers", "psutil", "numpy"}:
                assert lazy, f"{path.name} imports {module} at module level"


@pytest.mark.parametrize("path", HARNESS_MODULES, ids=lambda p: p.name)
def test_no_file_writes_outside_the_writer_module(path):
    allowed_modes = {"rb", "r", "xb"} if path.name == WRITER_MODULE else {"rb", "r"}
    for node in ast.walk(_tree(path)):
        if isinstance(node, ast.Attribute):
            if path.name == WRITER_MODULE and node.attr in {"mkdir", "link"}:
                continue  # exclusive directory creation (exist_ok=False) and exclusive hard links are the writer's
            assert node.attr not in WRITE_ATTRIBUTES, f"{path.name}: .{node.attr} (the harness never mutates files)"
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "open":
            mode = node.args[1] if len(node.args) > 1 else next((k.value for k in node.keywords if k.arg == "mode"), None)
            assert isinstance(mode, ast.Constant) and mode.value in allowed_modes, \
                f"{path.name}: open() mode {getattr(mode, 'value', mode)!r} not allowed"


def test_harness_modules_found_stage2():
    names = {p.name for p in HARNESS_MODULES}
    assert {"metrics.py", "stats.py", "pooling.py", "judging.py", "coverage.py", "artifacts.py"} <= names


@pytest.mark.parametrize("path", GATE_MODULES, ids=lambda p: p.name)
def test_gate_code_never_reads_diagnostic_labels(path):
    for node in ast.walk(_tree(path)):
        if isinstance(node, ast.Attribute):
            assert node.attr != "diagnostic_labels", f"{path.name} reads diagnostic_labels"
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "getattr":
            assert not any(isinstance(a, ast.Constant) and a.value == "diagnostic_labels" for a in node.args)
        if isinstance(node, ast.ImportFrom):
            assert node.module != "ai.evaluation.xling.diagnostics", f"{path.name} imports diagnostics"
            assert not any(a.name == "DiagnosticLabels" for a in node.names)


def test_no_production_module_imports_the_harness():
    offenders = []
    for path in AI_PACKAGE_DIR.rglob("*.py"):
        if PACKAGE_DIR in path.parents or "__pycache__" in path.parts:
            continue
        if "evaluation.xling" in path.read_text(encoding="utf-8", errors="ignore"):
            offenders.append(str(path))
    assert offenders == []


def test_import_loads_no_production_or_model_code():
    code = (
        "import sys\n"
        "import ai.evaluation.xling.dataset, ai.evaluation.xling.eligibility, ai.evaluation.xling.results\n"
        "import ai.evaluation.xling.preflight, ai.evaluation.xling.diagnostics, ai.evaluation.xling.__main__\n"
        "import ai.evaluation.xling.metrics, ai.evaluation.xling.stats, ai.evaluation.xling.pooling\n"
        "import ai.evaluation.xling.judging, ai.evaluation.xling.coverage, ai.evaluation.xling.artifacts\n"
        "import ai.evaluation.xling.encoders, ai.evaluation.xling.index, ai.evaluation.xling.retrieval\n"
        "import ai.evaluation.xling.resources, ai.evaluation.xling.layer_a\n"
        "import ai.evaluation.xling.planner, ai.evaluation.xling.bindings, ai.evaluation.xling.layer_b\n"
        "import ai.evaluation.xling.layer_c, ai.evaluation.xling.search_contract, ai.evaluation.xling.reviews\n"
        "mods = sorted(m for m in sys.modules if m == 'ai' or m.startswith('ai.'))\n"
        "print('\\n'.join(mods))\n"
        "print('---')\n"
        f"print('\\n'.join(sorted(m for m in {sorted(FORBIDDEN_LIBRARIES)!r} if m in sys.modules)))\n"
    )
    out = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True, check=True,
                         cwd=AI_PACKAGE_DIR.parent).stdout
    ai_modules, forbidden = out.split("---")
    loaded = [m for m in ai_modules.split() if m]
    assert all(m in ("ai", "ai.evaluation") or m.startswith("ai.evaluation.xling") for m in loaded), loaded
    assert forbidden.split() == []


def test_writer_creates_directories_exclusively():
    src = (PACKAGE_DIR / WRITER_MODULE).read_text(encoding="utf-8")
    assert "mkdir(exist_ok=False)" in src and "parents=True" not in src


def test_no_harness_module_references_production_index_files():
    for path in HARNESS_MODULES:
        text = path.read_text(encoding="utf-8")
        for name in ('"vectors.npy"', '"ingest_state.json"', "'vectors.npy'"):
            assert name not in text, f"{path.name} references {name}"


def test_harness_modules_found_stage4():
    names = {p.name for p in HARNESS_MODULES}
    assert {"planner.py", "bindings.py", "layer_b.py", "layer_c.py"} <= names


def test_planner_code_never_calls_production_agents_tools_or_services():
    for name in ("planner.py", "bindings.py", "layer_b.py", "layer_c.py", "search_contract.py", "reviews.py"):
        text = (PACKAGE_DIR / name).read_text(encoding="utf-8")
        for forbidden in ("ai.agents", "ai.tools", "ai.services", "get_rag_runtime", "ChatbotAgent"):
            assert forbidden not in text, f"{name} references {forbidden}"
