"""What a run without node says, and what it still checks (Group 68.10).

Two of the canaries' known limits, from Group 53:
  - the load-order canary skipped whole without node, its pure-Python checks
    (the template reader's, every static/js file loaded exactly once) with it;
  - the one warning a run without node carries (test_core1_return_ejectall_js's
    NODE_MISSING_MSG) named only the CORE1 checks, while every node-vm file
    went unrun.

The first test reads the list the warning names; the second is a real pytest
run of the load-order canary with node taken off PATH. This file runs no node
itself and imports the CORE1 module by name (importlib), so it is no node-vm
file by node_vm_files' own rule.
"""
from __future__ import annotations

import ast
import importlib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HUB = Path(__file__).resolve().parent.parent
TESTS = HUB / "tests"
HARNESSES = {"test_core1_return_ejectall_js", "roundtrip_harness", "test_spoolman_read_load_52_js"}
CANARY = "test_load_order_canary_js.py"
# The load-order canary's checks that need no node.
PURE_CHECKS = (
    "test_every_file_under_static_js_is_on_the_page_exactly_once",
    "test_every_script_the_page_loads_is_on_disk",
    "test_every_assertion_message_here_is_a_string",
    "test_the_reader_follows_includes_and_skips_what_never_runs",
    "test_the_reader_reads_a_tag_as_the_browser_does_once_jinja_has_rendered",
    "test_the_reader_refuses_what_it_cannot_model",
)


def _imports_a_harness(path: Path) -> bool:
    """Whether the file imports from a node harness anywhere (its AST)."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module in HARNESSES:
            return True
        if isinstance(node, ast.Import) and any(a.name in HARNESSES for a in node.names):
            return True
    return False


def test_the_warning_names_every_node_vm_file():
    core1 = importlib.import_module("test_core1_return_ejectall_js")
    names = getattr(core1, "node_vm_files", None)
    words = getattr(core1, "node_missing_message", None)
    assert names and words, (
        "test_core1_return_ejectall_js has no node_vm_files / node_missing_message: its NODE_MISSING_MSG "
        "names only the CORE1 checks, while every node-vm file goes unrun without node.")
    files = names()
    expected = sorted(f.name for f in TESTS.glob("test_*.py")
                      if f.name == "test_core1_return_ejectall_js.py" or _imports_a_harness(f))
    assert files == expected, (
        f"node_vm_files() and the files that import a node harness (read from their code) differ.\n"
        f"Listed, but importing none: {sorted(set(files) - set(expected))}\n"
        f"Importing one, but not listed: {sorted(set(expected) - set(files))}")
    # Today's kinds: run_js and pytestmark users, the round-trip harness, Group
    # 52's driver, the canaries; and none of the files that only name one.
    for name in ("test_core1_return_ejectall_js.py", CANARY, "test_toolhead_types_one_list.py",
                 "test_weigh_archive_unassign_js.py", "test_move_question_round_trip.py",
                 "test_wizard_profile_suggestion_48_4_js.py", "test_density_table_66_10.py"):
        assert name in files, f"node_vm_files() doesn't list {name}"
    for name in ("test_core1_return_ejectall_e2e.py", "test_audit_panel_58_js.py", Path(__file__).name):
        assert name not in files, f"node_vm_files() lists {name}, which runs no node"
    said = words(files)
    missing = [f for f in files if f not in said]
    assert not missing and f"{len(files)} test files" in said, (
        f"The warning doesn't name {missing}, or doesn't count {len(files)} test files:\n{said}")
    assert "FCC_REQUIRE_NODE=1" in said and "did NOT run" in said, (
        f"The warning doesn't say FCC_REQUIRE_NODE=1 and that the files did NOT run:\n{said}")


def _path_without_node() -> str:
    kept = [p for p in os.environ.get("PATH", "").split(os.pathsep)
            if p and shutil.which("node", path=p) is None]
    return os.pathsep.join(kept)


def test_without_node_the_canarys_pure_checks_run_and_the_warning_names_every_file():
    """A real pytest of the load-order canary, with every PATH entry that holds
    node taken out: its pure-Python checks pass, its node checks skip with the
    canary's own reason, and the run's warning names every node-vm file."""
    path = _path_without_node()
    assert shutil.which("node", path=path) is None
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("FCC_", "RESET_DEV", "PYTEST_", "RUN_INTEGRATION"))}
    env["PATH"] = path
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-v", "-rs", "-p", "no:cacheprovider", "--offline",
         os.path.join("tests", CANARY)],
        cwd=HUB, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 0, f"The run without node ended with status {proc.returncode}:\n{out[-4000:]}"
    for name in PURE_CHECKS:
        assert re.search(rf"{CANARY}::{name}(\[[^\]]*\])? PASSED", out), (
            f"{name} didn't pass in a run without node:\n{out[-4000:]}")
    assert re.search(rf"{CANARY}::test_the_instrument_sees_each_kind_of_definition SKIPPED", out), (
        f"A node check didn't skip in a run without node:\n{out[-4000:]}")
    assert "the load-order canary's node checks" in out and "still ran" in out, (
        f"The skip reason doesn't say the node checks skipped and the pure ones still ran:\n{out[-4000:]}")
    warning = out[out.find("warnings summary"):]
    for name in (CANARY, "test_weigh_archive_unassign_js.py", "test_move_question_round_trip.py",
                 "test_core1_return_ejectall_js.py"):
        assert name in warning, f"the run's warning doesn't name {name}:\n{warning[:4000]}"
