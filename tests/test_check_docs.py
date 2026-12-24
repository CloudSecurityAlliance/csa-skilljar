"""The documentation checker has to be able to fail (#66, #72).

It guards every number in the documents and had no tests of its own, unlike its two sister
scripts, which got theirs after misfiring untested.
"""
import importlib.util
import pathlib
import re
import shutil

import pytest

from csa_skilljar.mcp._config import Settings, policy_from_settings
from csa_skilljar.mcp._gates import served_by_v1
from csa_skilljar.mcp.server import create_server
from csa_skilljar.policy import PROFILES

ROOT = pathlib.Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("check_docs", ROOT / "scripts" / "check_docs.py")
assert _spec and _spec.loader
cd = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cd)


@pytest.fixture
def copy(tmp_path, monkeypatch):
    """The documents and what they are checked against, safe to break."""
    for name in ("specs", "analysis", "docs"):
        shutil.copytree(ROOT / name, tmp_path / name)
    for path in [*ROOT.glob("*.md"), ROOT / "pyproject.toml"]:
        shutil.copy(path, tmp_path / path.name)
    monkeypatch.setattr(cd, "ROOT", tmp_path)

    def change(name, old, new):
        path = tmp_path / name
        text = path.read_text(encoding="utf-8")
        assert re.search(old, text), f"{old!r} is not in {name}, so this breaks nothing"
        path.write_text(re.sub(old, new, text, count=1), encoding="utf-8")
    return change


def test_the_documents_are_right_today(copy):
    assert cd.main() == 0


@pytest.mark.parametrize("name,old,new,says", [
    ("README.md", r"v2 API in 73", "v2 API in 74", "says 74, artifacts say 73"),
    ("README.md", r"All 73 official tools, then", "All the tools, then", "matched nothing"),
    ("ROADMAP.md", r"· (\d+) tools", "· 999 tools", "ROADMAP parity"),
    ("AGENTS.md", r"`mcp>=[0-9.]+`", "`mcp>=2.1`", "AGENTS.md says mcp>=2.1"),
    ("AGENTS.md", r"`mcp>=", "`mpc>=", "pyproject.toml says nothing"),
])
def test_a_wrong_document_fails(copy, capsys, name, old, new, says):
    copy(name, old, new)
    assert cd.main() == 1
    assert says in capsys.readouterr().err


def test_a_missing_document_fails(copy, capsys):
    (cd.ROOT / "specs" / "official-mcp" / "README.md").unlink()
    assert cd.main() == 1
    assert "does not exist" in capsys.readouterr().err


def test_the_tool_counts_in_the_documents():
    every = set(create_server(lambda: None, settings=Settings())._tool_manager._tools)
    v1 = {t for t in every if served_by_v1(t)}
    v2 = len(every) - len(v1) - 1                       # demonstration_plan is neither
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    todo = (ROOT / "TODO.md").read_text(encoding="utf-8")
    assert f"**{len(every)} tools** — {v2} over Skilljar's v2 API" in readme
    assert f"{len(every)} ({v2} on v2, {len(v1)} on v1" in todo


def test_the_setup_guide_names_real_settings():
    guide = (ROOT / "docs" / "setup.md").read_text(encoding="utf-8")
    known = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "src").rglob("*.py"))
    for name in set(re.findall(r"CSA_SKILLJAR_[A-Z0-9_]+", guide)):
        assert f'"{name}"' in known, f"the guide names {name}, which nothing reads"
    for profile in re.findall(r"CSA_SKILLJAR_PROFILE=(\w+)", guide):
        assert profile in PROFILES
    shown = create_server(lambda: None, settings=Settings(),
                          show=policy_from_settings(Settings()))._tool_manager._tools
    assert "create_courses" not in shown, "the guide says a new install only reads"


def test_every_line_left_out_of_coverage_is_counted():
    """Adding one is a decision: give its reason beside it, pin its premise, change this."""
    found = [p.name for p in sorted((ROOT / "src").rglob("*.py"))
             for line in p.read_text(encoding="utf-8").splitlines() if "pragma: no cover" in line]
    assert found == ["auth.py", "_base.py", "progress.py"]
