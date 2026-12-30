#!/usr/bin/env python3
"""Spare Key: map how a repo gets released, so someone other than you could do it.

  scan   read the repo's workflows, version files, tags and release scripts, and print the facts
  check  check a release doc against those facts: anything missing, anything that no longer exists

Reads files only. Never reads secret values, .env files or GitHub settings. Python standard library only.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

PUBLISH = [  # (pattern, what it does)
    (r"\bnpm\s+(?:stage\s+)?publish\b|\bpnpm\s+publish\b|\byarn\s+(npm\s+)?publish\b|JS-DevTools/npm-publish", "publishes to npm"),
    (r"pypa/gh-action-pypi-publish|\btwine\s+upload\b|\b(uv|poetry|hatch|flit|pdm)\s+publish\b", "publishes to PyPI"),
    (r"\bcargo\s+publish\b|katyo/publish-crates|rust-lang/crates-io-auth-action", "publishes to crates.io"),
    (r"\bgem\s+push\b|rubygems/release-gem", "publishes to RubyGems"),
    (r"\bdocker\s+(buildx\s+)?push\b|docker/build-push-action|(?<![\w-])push:\s*true", "pushes a container image"),
    (r"goreleaser/goreleaser-action|\bgoreleaser\s+release\b", "runs GoReleaser"),
    (r"\bgh\s+release\s+(create|upload|edit)\b|softprops/action-gh-release|ncipollo/release-action|actions/create-release",
     "creates a GitHub release"),
    (r"\bvsce\s+publish\b|HaaLeo/publish-vscode-extension|\bovsx\s+publish\b", "publishes a VS Code extension"),
    (r"googleapis/release-please-action|google-github-actions/release-please-action", "runs release-please"),
    (r"changesets/action", "runs Changesets"),
    (r"\bsemantic-release\b|cycjimmy/semantic-release-action", "runs semantic-release"),
    (r"peaceiris/actions-gh-pages|actions/deploy-pages|\bmkdocs\s+gh-deploy\b", "publishes docs or a site"),
    (r"\bmvn\s+(\S+\s+)*deploy\b|gradle\S*\s+(\S+\s+)*publish", "publishes a Java package"),
    (r"\bdotnet\s+nuget\s+push\b", "publishes to NuGet"),
    (r"homebrew-releaser|mislav/bump-homebrew-formula-action|dawidd6/action-homebrew-bump-formula", "updates a Homebrew formula"),
    (r"\bclaude\s+plugin\s+tag\b", "tags a Claude plugin release"),
]
TOOL_FILES = {
    "release-please-config.json": "release-please", ".release-please-manifest.json": "release-please",
    ".changeset": "Changesets", ".goreleaser.yml": "GoReleaser", ".goreleaser.yaml": "GoReleaser",
    ".releaserc": "semantic-release", ".releaserc.json": "semantic-release", ".releaserc.yml": "semantic-release",
    "release.config.js": "semantic-release", "release.config.cjs": "semantic-release", "cliff.toml": "git-cliff",
    ".bumpversion.cfg": "bump2version", ".bumpversion.toml": "bump-my-version", "lerna.json": "Lerna",
    ".release-it.json": "release-it", "dist-workspace.toml": "cargo-dist", "release.toml": "cargo-release",
}
DOC_NAMES = re.compile(r"^(releas(e|ing)|maintain(ing|ers?)|publishing|deploy(ing|ment)?)\.(md|rst|txt)$", re.I)
NOT_RELEASED = {"examples", "example", "docs", "doc", "tests", "test", "fixtures", "samples", "sample", "demo",
                "demos", "benchmarks", "bench", "e2e", "playground", "templates", "testdata"}
SKIP_DIRS = {".git", "node_modules", "vendor", "dist", "build", "target", ".venv", "venv", "site-packages", "__pycache__"}


class SpareKeyError(Exception):
    pass


def git(repo, *args):
    p = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    return p.stdout.strip() if p.returncode == 0 else ""


def files(repo):
    out = git(repo, "ls-files", "--cached", "--others", "--exclude-standard")
    if out:
        return [f for f in out.splitlines() if not set(Path(f).parts) & SKIP_DIRS]
    return [str(p.relative_to(repo)) for p in repo.rglob("*")
            if p.is_file() and not set(p.relative_to(repo).parts) & SKIP_DIRS]


def read(path):
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


# ---------- workflows ----------

def top_key_block(text, key):
    """The lines under a top-level YAML key, or its inline value."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        m = re.match(rf"^[\"']?{key}[\"']?\s*:\s*(.*?)\s*(#.*)?$", line)
        if m:
            if m.group(1):
                return m.group(1), []
            block = []
            for nxt in lines[i + 1:]:
                if nxt.strip() and not nxt.startswith((" ", "\t", "#")):
                    break
                block.append(nxt)
            return "", block
    return None, []


def triggers(text):
    inline, block = top_key_block(text, "on")
    if inline is None:
        inline, block = top_key_block(text, "true")  # YAML 1.1 reads a bare `on` as true
    if inline:
        return [t.strip(" '\"") for t in inline.strip("[]").split(",") if t.strip()]
    found, indent = [], None
    for line in block:
        if not line.strip() or line.strip().startswith("#"):
            continue
        width = len(line) - len(line.lstrip())
        indent = width if indent is None else indent
        if width != indent:
            continue
        m = re.match(r"\s*-?\s*([\w-]+)\s*:?", line)
        if m:
            name, rest = m.group(1), line.split(":", 1)[1] if ":" in line else ""
            detail = ""
            if name in ("push", "release", "workflow_run"):
                sub = block[block.index(line) + 1:]
                inner = []
                for s in sub:
                    if s.strip() and len(s) - len(s.lstrip()) <= width:
                        break
                    inner.append(s.strip())
                joined = " ".join(inner)
                for k in ("tags", "branches", "types", "workflows"):
                    km = re.search(rf"\b{k}:\s*(\[[^\]]*\]|(?:-\s*\S+\s*)+|\S+)", joined)
                    if km:
                        vals = re.findall(r"[\w*./-]+", km.group(1).replace("- ", " "))
                        detail += f" {k}: {', '.join(vals)}"
            found.append(name + (f" ({detail.strip()})" if detail else "") + (f" {rest.strip()}" if rest.strip() and not rest.strip().startswith("#") else ""))
    return found


def scan_workflow(rel, text):
    secrets = sorted(set(re.findall(r"secrets\.([A-Za-z_][A-Za-z0-9_]*)", text)) - {"GITHUB_TOKEN"})
    envs = set(re.findall(r"^\s*environment:\s*['\"]?([\w.-]+)['\"]?\s*$", text, re.M))
    envs |= set(re.findall(r"^\s*environment:\s*\n\s+name:\s*['\"]?([\w.-]+)", text, re.M))
    publishes = sorted({what for pat, what in PUBLISH if re.search(pat, text)})
    oidc = bool(re.search(r"id-token:\s*write", text))
    notes = []
    if oidc and "publishes to PyPI" in publishes:
        notes.append("trusted publishing to PyPI: the trust is set on pypi.org for this workflow file name"
                     + (" and environment" if envs else "") + ", so renaming either breaks releases")
    elif oidc and "publishes to npm" in publishes:
        notes.append("npm trusted publishing or provenance: check the package settings on npmjs.com name this workflow")
    elif oidc:
        notes.append("requests an OIDC token (id-token: write): some outside service trusts this workflow")
    if re.search(r"gh\s+release\s+create\b[^\n]*--draft|draft:\s*true", text):
        notes.append("creates a draft release: someone has to publish it by hand")
    if re.search(r"workflow_dispatch", text):
        notes.append("can be started by hand from the Actions tab")
    if envs:
        notes.append("environments can require approval or limit branches; those rules live in GitHub settings, not here")
    return {"file": rel, "name": (re.search(r"^name:\s*['\"]?(.+?)['\"]?\s*$", text, re.M) or [None, rel])[1],
            "triggers": triggers(text), "secrets": secrets, "vars": sorted(set(re.findall(r"vars\.([A-Za-z_]\w*)", text))),
            "environments": sorted(envs), "publishes": publishes, "notes": notes}


# ---------- versions ----------

def versions(repo, tracked):
    found = []

    def add(path, value, how):
        if value:
            found.append({"file": path, "version": value.strip(), "field": how})

    for f in tracked:
        name, path = Path(f).name, repo / f
        if set(Path(f).parts[:-1]) & NOT_RELEASED:
            continue
        if name in ("package.json", "plugin.json", "marketplace.json", "composer.json", "manifest.json", "deno.json",
                    "jsr.json", "lerna.json"):
            try:
                data = json.loads(read(path))
            except ValueError:
                continue
            if isinstance(data, dict):
                if data.get("private") is True and name == "package.json" and not data.get("version"):
                    continue
                add(f, str(data["version"]) if isinstance(data.get("version"), (str, int, float)) else "", "version")
                for p in data.get("plugins") or [] if name == "marketplace.json" else []:
                    if isinstance(p, dict) and p.get("version"):
                        add(f, str(p["version"]), f"plugins[{p.get('name', '?')}].version")
        elif name in ("pyproject.toml", "Cargo.toml"):
            text, section = read(path), None
            for line in text.splitlines():
                s = re.match(r"^\s*\[([^\]]+)\]", line)
                if s:
                    section = s.group(1).strip()
                    continue
                m = re.match(r'^\s*version\s*=\s*["\']([^"\']+)["\']', line)
                if m and section in ("project", "tool.poetry", "package", "workspace.package"):
                    add(f, m.group(1), f"[{section}] version")
                if re.match(r"^\s*dynamic\s*=.*\bversion\b", line) and section == "project":
                    add(f, "dynamic", "[project] dynamic version (set by a build plugin or the git tag)")
        elif f.endswith((".py", ".rb")) and len(f.split("/")) <= 4:
            m = re.search(r'^\s*(__version__|VERSION)\s*=\s*["\']([^"\']+)["\']', read(path), re.M)
            if m:
                add(f, m.group(2), m.group(1))
        elif f.endswith(".gemspec"):
            m = re.search(r'\.version\s*=\s*["\']([^"\']+)["\']', read(path))
            if m:
                add(f, m.group(1), "spec.version")
    return found


def vkey(v):
    """(numbers, is_final) so that 1.2.0.dev < 1.2.0 < 1.2.1, or None."""
    m = re.match(r"^\D*?(\d+(?:\.\d+)*)(.*)$", v or "")
    if not m:
        return None
    nums = tuple(int(x) for x in m.group(1).split("."))
    nums += (0,) * (3 - len(nums))
    return nums, not re.search(r"[A-Za-z]", m.group(2))


# ---------- scan ----------

def scan(repo):
    repo = Path(repo).resolve()
    if not repo.is_dir():
        raise SpareKeyError(f"{repo} is not a folder")
    tracked = files(repo)
    wf = [scan_workflow(f, read(repo / f)) for f in sorted(tracked)
          if re.match(r"^\.github/workflows/[^/]+\.ya?ml$", f)]
    tags = git(repo, "tag", "--sort=-v:refname").splitlines()
    latest = git(repo, "describe", "--tags", "--abbrev=0") or None  # newest tag on this branch
    scripts = {}
    for f in tracked:
        if Path(f).name == "package.json" and "node_modules" not in f:
            try:
                for k, v in (json.loads(read(repo / f)).get("scripts") or {}).items():
                    if re.search(r"releas|publish|version|deploy|changeset|dist|pack", k, re.I):
                        scripts[f"npm run {k}" if f == "package.json" else f"{f}: npm run {k}"] = v
            except (ValueError, AttributeError):
                pass
        if Path(f).name in ("Makefile", "justfile", "Justfile") and f.count("/") == 0:
            for m in re.finditer(r"^([\w.-]+)\s*:(?!=)", read(repo / f), re.M):
                if re.search(r"releas|publish|deploy|dist|upload|tag|bump", m.group(1), re.I):
                    scripts[f"{'make' if f == 'Makefile' else 'just'} {m.group(1)}"] = f
    for f in tracked:
        if re.match(r"^(scripts?|tools?|bin)/[^/]*(releas|publish|bump|version|deploy)[^/]*$", f, re.I):
            scripts[f] = "script file"
    tools = sorted({t for name, t in TOOL_FILES.items() if (repo / name).exists()})
    try:
        pkg = json.loads(read(repo / "package.json")) if (repo / "package.json").exists() else {}
        if isinstance(pkg, dict) and "release" in pkg:
            tools.append("semantic-release")
    except ValueError:
        pass
    vs = versions(repo, tracked)
    distinct = {v["version"] for v in vs if v["version"] != "dynamic"}
    changelog = next((f for f in tracked if re.match(r"^(changelog|changes|history|news)(\.md|\.rst|\.txt)?$", f, re.I)), None)
    top = None
    if changelog:
        for line in read(repo / changelog).splitlines()[:60]:
            m = re.match(r"^(?:#+\s*)?\[?(?:version\s+|release\s+|v)?(\d+\.\d+(?:\.\d+)?(?:[-+.][0-9A-Za-z.]+)?)\]?",
                         line.strip(), re.I)
            if m:
                top = m.group(1).rstrip(".")
                break
    docs = [f for f in tracked if DOC_NAMES.match(Path(f).name) and f.count("/") <= 1]
    warnings = []
    if len(distinct) > 1:
        warnings.append("the version is not the same everywhere: "
                        + "; ".join(f"{v['file']} {v['field']} = {v['version']}" for v in vs if v["version"] != "dynamic"))
    keys = [vkey(v) for v in distinct if vkey(v)]
    newest_file = max(keys) if keys else None
    if latest and newest_file and vkey(latest) and vkey(latest) > newest_file:
        warnings.append(f"the newest tag on this branch, {latest}, is ahead of the version in the files "
                        f"({', '.join(sorted(distinct))}): was a version bump left out of the commit?")
    if changelog and top and newest_file and vkey(top) and vkey(top)[0] != newest_file[0]:
        warnings.append(f"{changelog} starts at {top}, but the files say {', '.join(sorted(distinct))}")
    if not any(w["publishes"] for w in wf) and not scripts:
        warnings.append("nothing in the repo publishes a release, so the whole process is manual or lives somewhere else")
    return {
        "repo": repo.name,
        "workflows": wf,
        "release_workflows": [w["file"] for w in wf if w["publishes"]],
        "secrets": sorted({s for w in wf for s in w["secrets"]}),
        "vars": sorted({s for w in wf for s in w["vars"]}),
        "environments": sorted({e for w in wf for e in w["environments"]}),
        "versions": vs,
        "tags": {"count": len(tags), "latest": latest,
                 "latest_date": git(repo, "log", "-1", "--format=%cs", latest) if latest else None,
                 "commits_since": git(repo, "rev-list", "--count", f"{latest}..HEAD") if latest else None,
                 "examples": tags[:5]},
        "scripts": scripts, "tools": tools, "changelog": changelog, "changelog_top": top,
        "existing_docs": docs, "warnings": warnings,
    }


def scan_text(f):
    out = [f"Repo: {f['repo']}", ""]
    rel = [w for w in f["workflows"] if w["publishes"]]
    out.append(f"Release workflows: {len(rel)} of {len(f['workflows'])}")
    for w in rel:
        out.append(f"  {w['file']} ({w['name']})")
        out.append(f"    runs on: {', '.join(w['triggers']) or 'unknown'}")
        out.append(f"    does: {', '.join(w['publishes'])}")
        for k in ("secrets", "vars", "environments"):
            if w[k]:
                out.append(f"    {k}: {', '.join(w[k])}")
        out += [f"    note: {n}" for n in w["notes"]]
    other = [w for w in f["workflows"] if not w["publishes"] and (w["secrets"] or w["environments"])]
    for w in other:
        out.append(f"  {w['file']} also uses: {', '.join(w['secrets'] + w['environments'])}")
    out += ["", "Version is stored in:"] + ([f"  {v['file']} {v['field']} = {v['version']}" for v in f["versions"]] or ["  nowhere found"])
    t = f["tags"]
    out += ["", f"Tags: {t['count']}" + (f", newest {t['latest']} on {t['latest_date']}, {t['commits_since']} commits since"
                                          f" (format like {', '.join(t['examples'][:3])})" if t["latest"] else "")]
    out += ["", "Release scripts:"] + ([f"  {k}: {v}" for k, v in f["scripts"].items()] or ["  none"])
    out += ["", f"Release tools: {', '.join(f['tools']) or 'none'}",
            f"Changelog: {f['changelog'] or 'none'}" + (f" (top entry {f['changelog_top']})" if f["changelog_top"] else ""),
            f"Existing release docs: {', '.join(f['existing_docs']) or 'none'}", "", "Warnings:"]
    out += [f"  - {w}" for w in f["warnings"]] or ["  none"]
    out += ["", "Not visible from the repo (ask the maintainer): who can publish on each registry, where each secret",
            "comes from and when it expires, environment approval rules, and any step done outside CI."]
    return "\n".join(out)


# ---------- check ----------

def check(repo, doc_path):
    repo = Path(repo).resolve()
    doc_file = Path(doc_path)
    if not doc_file.is_absolute():
        doc_file = repo / doc_file
    doc = read(doc_file)
    if not doc.strip():
        raise SpareKeyError(f"{doc_path} is empty or missing")
    f = scan(repo)
    gaps, stale = [], []
    for kind, items in (("secret", f["secrets"]), ("environment", f["environments"]), ("variable", f["vars"])):
        gaps += [f"the {kind} `{x}` is never mentioned" for x in items if not re.search(rf"\b{re.escape(x)}\b", doc)]
    for w in f["release_workflows"]:
        if Path(w).name not in doc:
            gaps.append(f"the release workflow `{w}` is never mentioned")
    for v in f["versions"]:
        if v["file"] not in doc and Path(v["file"]).name not in doc:
            gaps.append(f"the version in `{v['file']}` is never mentioned, so it may be forgotten when bumping")
    for w in f["workflows"]:
        for n in w["notes"]:
            if n.startswith("trusted publishing") and not re.search(r"trusted publish", doc, re.I):
                gaps.append(f"`{w['file']}` uses trusted publishing, and the doc does not say renaming it breaks releases")
            if n.startswith("creates a draft") and not re.search(r"\bdraft\b", doc, re.I):
                gaps.append(f"`{w['file']}` makes a draft release, and the doc never says to publish it")
    tracked = set(files(repo))
    body = re.sub(r"https?://\S+", " ", doc)
    for ref in sorted(set(re.findall(r"`([^`\s]+)`", body))):
        r = ref.strip("./")
        looks_like_path = "/" in r or re.search(r"\.(ya?ml|json|toml|md|rst|py|sh|js|cjs|mjs|ts|rb|cfg|txt|lock)$", r)
        if looks_like_path and not re.search(r"[<>{}*$]", r) and not r.startswith(("http", "~", "github.com")):
            bare = "/" not in r and any(Path(t).name == r for t in tracked)
            if not bare and r not in tracked and not (repo / r).exists() \
                    and not any(t.startswith(r.rstrip("/") + "/") for t in tracked):
                stale.append(f"`{ref}` does not exist in the repo")
    names = set(f["secrets"]) | set(f["vars"])
    for m in set(re.findall(r"secrets\.([A-Za-z_]\w*)", doc)) - names - {"GITHUB_TOKEN"}:
        stale.append(f"the secret `{m}` is not used by any workflow")
    pkg = repo / "package.json"
    if pkg.exists():
        try:
            have = set((json.loads(read(pkg)).get("scripts") or {}))
            stale += [f"`npm run {s}` is not a script in package.json" for s in set(re.findall(r"\bnpm run ([\w:.-]+)", doc)) - have]
        except (ValueError, AttributeError):
            pass
    mk = repo / "Makefile"
    if mk.exists():
        have = set(re.findall(r"^([\w.-]+)\s*:(?!=)", read(mk), re.M))
        stale += [f"`make {t}` is not a Makefile target" for t in set(re.findall(r"\bmake ([\w.-]+)", doc)) - have]
    if re.search(r"\b(ghp_|gho_|github_pat_|npm_[A-Za-z0-9]{20}|pypi-AgE)[A-Za-z0-9_]{10,}", doc):
        stale.append("the doc appears to contain a real token. Remove it and revoke it")
    return gaps, sorted(set(stale))


def main(argv=None):
    p = argparse.ArgumentParser(prog="releasemap.py", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan")
    s.add_argument("repo", nargs="?", default=".")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("check")
    s.add_argument("doc", help="the release doc, for example RELEASING.md")
    s.add_argument("--repo", default=".")
    a = p.parse_args(argv)
    try:
        if a.cmd == "scan":
            f = scan(a.repo)
            print(json.dumps(f, indent=2) if a.json else scan_text(f))
            return 0
        gaps, stale = check(a.repo, a.doc)
        if not gaps and not stale:
            print(f"{a.doc} covers every release fact found in the repo, and everything it names exists.")
            return 0
        if gaps:
            print("Missing from the doc:\n" + "\n".join(f"  - {g}" for g in gaps))
        if stale:
            print("Named in the doc but wrong:\n" + "\n".join(f"  - {s}" for s in stale))
        return 1
    except SpareKeyError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
