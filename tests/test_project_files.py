"""Fichiers de projet open source : présents, cohérents entre eux, et la CI appelle bien ce qui existe."""
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def test_release_check_has_no_error():
    result = subprocess.run([sys.executable, str(ROOT / "scripts" / "check_release.py")], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


def test_workflow_is_valid_yaml_and_refers_to_existing_things():
    yaml = pytest.importorskip("yaml")
    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
    assert {"lint", "python-tests", "e2e-tests", "secrets", "release-check"} <= set(workflow["jobs"])
    text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    for script in re.findall(r"python (scripts/\S+)", text):
        assert (ROOT / script).is_file(), script
    assert (ROOT / "tests" / "js" / "package-lock.json").is_file()       # `npm ci` en a besoin


def test_issue_templates_have_front_matter():
    for name in ("bug_report.md", "feature_request.md"):
        text = (ROOT / ".github" / "ISSUE_TEMPLATE" / name).read_text(encoding="utf-8")
        assert text.startswith("---\nname:") and "\n---\n" in text[4:], name


def test_markdown_links_to_local_files_resolve():
    broken = []
    files = [*ROOT.glob("*.md"), *(ROOT / "docs").glob("*.md"), *(ROOT / ".github").rglob("*.md")]
    for path in files:
        for target in re.findall(r"\]\((?!https?:|mailto:|#)([^)\s#]+)", path.read_text(encoding="utf-8")):
            if not (path.parent / target).resolve().exists():
                broken.append(f"{path.relative_to(ROOT)} -> {target}")
    assert broken == []


def test_dev_requirements_cover_the_ci_tooling():
    text = (ROOT / "requirements-dev.txt").read_text(encoding="utf-8")
    assert "pytest" in text and "ruff" in text
