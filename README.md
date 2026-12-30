# Spare Key

**Could anyone else release your project tomorrow?**

On most projects, the release process lives in one person's head: which secret the publish step uses, which file holds the version, which setting on PyPI quietly trusts one workflow file. Spare Key is a Claude Code plugin that maps it out, asks you what the repo can't show, writes `RELEASING.md`, and checks the doc against the repo.

Here's a short release doc written for [Flask](https://github.com/pallets/flask), checked against the real repo:

```text
# Releasing Flask

1. Update the version in `pyproject.toml` and add the date in `CHANGES.rst`.
2. Push a tag like `3.1.4`. The `publish.yaml` workflow builds and uploads to PyPI.
3. Run `scripts/release.sh` if CI fails.
```

```text
Missing from the doc:
  - `.github/workflows/publish.yaml` uses trusted publishing, and the doc does not say renaming it breaks releases
  - `.github/workflows/publish.yaml` makes a draft release, and the doc never says to publish it
Named in the doc but wrong:
  - `scripts/release.sh` does not exist in the repo
```

The doc reads fine and would still leave the next person stuck: an unpublished draft release, a broken PyPI connection after an innocent rename, and a script that doesn't exist.

## Install

In Claude Code:

```
/plugin marketplace add bzucker4/spare-key
/plugin install spare-key@atlas-creative-spare-key
```

Needs Python 3.9 or later and git.

## Use

Inside your repo:

```
/spare-key:spare-key
```

Or just ask: "write down how to release this so someone else could do it."

## What it finds

- Each release workflow: what starts it, what it publishes, the secrets and environments it uses
- Settings outside the repo that a release depends on, like PyPI or npm trusted publishing
- Steps someone must finish by hand, like publishing a draft release
- Every file that holds the version, and versions that disagree
- A tag that's ahead of the version in your files
- Release scripts, Makefile targets and tools like release-please, Changesets and GoReleaser

Then it asks what no file shows: who else can publish, where each token comes from and when it expires, and how to undo a bad release. Anything you don't know goes in the doc as a risk.

## Keep it true

The check is a plain script, so you can run it in CI and have it fail when a workflow changes and the doc doesn't:

```bash
python3 skills/spare-key/scripts/releasemap.py check RELEASING.md
```

(Copy the script into your repo, or point at wherever the plugin is installed.)

## What it touches

- Reads repo files only. It sees secret names in workflows, never their values, and never opens `.env` files.
- Writes `RELEASING.md` and nothing else. It never commits, tags, publishes or changes a setting.
- No network requests and no telemetry. See [PRIVACY.md](PRIVACY.md).

Not covered yet: GitLab CI, CircleCI and other CI systems. It reads GitHub Actions only.

## Develop

```bash
git clone https://github.com/bzucker4/spare-key.git
cd spare-key
pip install pytest
pytest
```

## Support the work

Spare Key is free and MIT licensed. If it saves your project from a stuck release, you can [sponsor on GitHub](https://github.com/sponsors/bzucker4) or [buy me a coffee](https://buymeacoffee.com/atlascreative). A star helps other maintainers find it.

Also by Atlas Creative:

- [Cold Clone](https://github.com/bzucker4/cold-clone): find out if your README works for a stranger
- [Asked Twice](https://github.com/bzucker4/asked-twice): find the questions people keep opening issues about
- [Agent Audit](https://github.com/bzucker4/agent-audit): security check for Claude plugins, skills and MCP servers
- [Seller Ops](https://github.com/bzucker4/seller-ops): listings, sales summaries and launch kits for digital product sellers
- [Starter kits and templates](https://atlascreative0.gumroad.com)
