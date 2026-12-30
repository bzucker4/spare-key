import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "skills/spare-key/scripts/releasemap.py"
sys.path.insert(0, str(SCRIPT.parent))
import releasemap as rm  # noqa: E402

ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}

PUBLISH = """name: Publish
on:
  push:
    tags: ['v*']
  workflow_dispatch:
jobs:
  build:
    environment:
      name: pypi
    permissions:
      id-token: write
    steps:
      - run: gh release create --draft "$GITHUB_REF_NAME" dist/*
        env:
          GH_TOKEN: ${{ secrets.RELEASE_TOKEN }}
      - uses: pypa/gh-action-pypi-publish@v1
"""


def make(tmp_path, files, tag=None):
    repo = tmp_path / "proj"
    repo.mkdir()
    for f, text in files.items():
        (repo / f).parent.mkdir(parents=True, exist_ok=True)
        (repo / f).write_text(text)
    for cmd in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"]):
        subprocess.run(["git", *cmd], cwd=repo, env=ENV, check=True, capture_output=True)
    assert Path(subprocess.check_output(["git", "rev-parse", "--show-toplevel"], cwd=repo, env=ENV,
                                        text=True).strip()).resolve() == repo.resolve()
    if tag:
        subprocess.run(["git", "tag", tag], cwd=repo, env=ENV, check=True)
    return repo


BASE = {".github/workflows/publish.yml": PUBLISH, ".github/workflows/test.yml": "on: [push, pull_request]\njobs: {}\n",
        "pyproject.toml": '[project]\nname = "x"\nversion = "1.2.0"\n[tool.other]\nversion = "9.9.9"\n',
        "src/x/__init__.py": '__version__ = "1.2.0"\n', "examples/app/package.json": '{"version": "0.0.1"}',
        "CHANGELOG.md": "# Changelog\n\n## Unreleased\n\n## [1.2.0] - 2026-01-01\n"}


def test_scan_reads_workflows_versions_and_hidden_settings(tmp_path):
    f = rm.scan(make(tmp_path, BASE, tag="v1.2.0"))
    w = next(w for w in f["workflows"] if w["file"].endswith("publish.yml"))
    assert w["triggers"] == ["push (tags: v*)", "workflow_dispatch"]
    assert w["publishes"] == ["creates a GitHub release", "publishes to PyPI"]
    assert w["secrets"] == ["RELEASE_TOKEN"] and w["environments"] == ["pypi"]
    assert any(n.startswith("trusted publishing") for n in w["notes"])
    assert any(n.startswith("creates a draft") for n in w["notes"])
    assert f["release_workflows"] == [".github/workflows/publish.yml"]
    assert sorted(v["file"] for v in f["versions"]) == ["pyproject.toml", "src/x/__init__.py"]
    assert f["changelog_top"] == "1.2.0" and f["tags"]["latest"] == "v1.2.0" and f["warnings"] == []


@pytest.mark.parametrize("files, tag, expect", [
    ({"package.json": '{"version": "1.0.0"}', "plugin.json": '{"version": "1.1.0"}'}, None, "not the same everywhere"),
    ({"package.json": '{"version": "1.0.0"}'}, "v1.1.0", "ahead of the version"),
    ({"package.json": '{"version": "2.0.0"}', "CHANGELOG.md": "## 1.4.0\n"}, None, "starts at 1.4.0"),
    ({"README.md": "hi"}, None, "nothing in the repo publishes"),
])
def test_warnings(tmp_path, files, tag, expect):
    assert any(expect in w for w in rm.scan(make(tmp_path, files, tag))["warnings"])


def test_development_versions_after_a_release_are_normal(tmp_path):
    files = {"pyproject.toml": '[project]\nversion = "1.3.0.dev0"\n', "CHANGELOG.md": "Version 1.3.0\n-------\n"}
    assert rm.scan(make(tmp_path, files, "1.2.0"))["warnings"] == ["nothing in the repo publishes a release, so the whole process is manual or lives somewhere else"]


@pytest.mark.parametrize("text, expect", [
    ("on: push\n", ["push"]), ("'on':\n  release:\n    types: [published]\n", ["release (types: published)"]),
    ("on:\n  schedule:\n    - cron: '0 0 * * *'\n  push:\n    branches:\n      - main\n", ["schedule", "push (branches: main)"]),
])
def test_triggers(text, expect):
    assert rm.triggers(text) == expect


def test_loose_matches_are_not_publishing():
    w = rm.scan_workflow("a.yml", "on: push\njobs:\n  s:\n    steps:\n      - with:\n          score-push: true\n")
    assert w["publishes"] == []


DOC = """# Releasing
1. Bump `pyproject.toml` and `src/x/__init__.py`.
2. Tag and push. `publish.yml` runs in the `pypi` environment with `RELEASE_TOKEN`.
3. Publish the draft release. PyPI trusted publishing is tied to the workflow name.
"""


def test_check_passes_a_complete_doc(tmp_path):
    repo = make(tmp_path, {**BASE, "RELEASING.md": DOC})
    assert rm.check(repo, "RELEASING.md") == ([], [])


def test_check_finds_gaps_and_stale_names(tmp_path):
    doc = "# Releasing\nRun `npm run ship`, then `make release`. See `scripts/old.sh` and secrets.OLD_TOKEN.\n"
    repo = make(tmp_path, {**BASE, "RELEASING.md": doc, "package.json": '{"scripts": {"test": "x"}}',
                           "Makefile": "test:\n\techo\n"})
    gaps, stale = rm.check(repo, "RELEASING.md")
    text = " ".join(gaps + stale)
    for part in ("`RELEASE_TOKEN`", "`pypi`", "publish.yml", "pyproject.toml", "trusted publishing", "draft",
                 "npm run ship", "make release", "scripts/old.sh", "OLD_TOKEN"):
        assert part in text, (part, text)


def test_check_flags_a_pasted_token(tmp_path):
    repo = make(tmp_path, {"RELEASING.md": "token ghp_" + "a" * 36})
    assert any("real token" in s for s in rm.check(repo, "RELEASING.md")[1])


def test_cli(tmp_path):
    repo = make(tmp_path, {**BASE, "RELEASING.md": DOC})
    run = lambda *a: subprocess.run([sys.executable, str(SCRIPT), *a], env=ENV, capture_output=True, text=True)
    assert "trusted publishing to PyPI" in run("scan", str(repo)).stdout
    assert run("check", "RELEASING.md", "--repo", str(repo)).returncode == 0
    (repo / "RELEASING.md").write_text("# Releasing\nAsk Brian.\n")
    assert run("check", "RELEASING.md", "--repo", str(repo)).returncode == 1
    assert run("check", "NOPE.md", "--repo", str(repo)).returncode == 2
