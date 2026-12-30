---
name: spare-key
description: Write down how a repo gets released, so someone other than the maintainer could do it. Maps the release workflows, secrets, version files, tags and hidden outside settings, asks the maintainer what the repo cannot show, writes RELEASING.md, and checks it against the repo. Use when the user asks to document their release process, write RELEASING.md or MAINTAINING.md, hand a project over, add a co-maintainer, or worries that only they know how to release.
argument-hint: "[folder]"
---

# Spare Key

If only one person knows how to release a project, that person is a single point of failure. Write the process down so a co-maintainer could ship a release without asking.

The script is `${CLAUDE_PLUGIN_ROOT}/skills/spare-key/scripts/releasemap.py`. It needs Python 3.9 or later and git. It reads files only.

Never read `.env` files, secret stores or credentials, and never put a secret value in the doc. Name each secret and say where it comes from, nothing more.

## 1. Scan

Target: $ARGUMENTS (if empty, the current folder).

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/spare-key/scripts/releasemap.py" scan <folder>
```

Then read the release workflows, release scripts and release tool configs it lists. Work out the real order of steps: what a person does, what CI does after, and what someone must finish by hand (publishing a draft release, approving an environment, a manual `cargo publish`).

If the repo already has a release doc, treat it as a draft to correct, not a source of truth. Check it in step 4.

## 2. Ask what the repo cannot show

Ask the maintainer these in one message, and only the ones that apply:

- Who else can publish on each registry (npm, PyPI, crates.io and so on), and is two-factor on?
- Where does each secret come from, who can renew it, and when does it expire?
- Do any environments need approval, and from whom?
- Is anything done outside CI, such as a manual publish, a Homebrew formula, an announcement or a docs deploy?
- What usually goes wrong, and how do you undo a bad release?

If they don't know an answer, write "Unknown" in the doc and list it as a risk. Never guess.

## 3. Write the doc

Write `RELEASING.md` at the repo root unless the project already uses another name. Keep it short and in this order:

1. **Before you start:** the access a releaser needs (registry accounts, repo permissions), without secret values.
2. **Steps:** numbered and copy-pasteable, from version bump to verified release. Name every file that holds the version.
3. **What CI does:** each release workflow by file name, what starts it and what it publishes.
4. **Outside settings:** anything configured outside the repo that the release depends on, such as trusted publishing on PyPI or npm, environment rules or a token owner. Say what breaks if it changes, for example "renaming `publish.yaml` breaks PyPI publishing".
5. **If it goes wrong:** how to undo or fix a bad release, from the maintainer's answer.
6. **Risks:** single points of failure and unknowns, each with a suggested fix such as adding a second registry owner.

Write for a capable developer who has never released this project. Use the repo's real commands, file names and tag format. Mark anything you inferred rather than read in a file or heard from the maintainer.

## 4. Check it

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/spare-key/scripts/releasemap.py" check RELEASING.md --repo <folder>
```

It lists release facts the doc leaves out and things the doc names that don't exist. Fix the doc and run it again until it passes. If a gap is deliberate, say why in the doc.

## 5. Hand over

Show the doc and list the risks first, starting with the worst. Do not commit, push, tag, publish or change any setting. Suggest the user ask a co-maintainer to try the next release from the doc alone, since that is the real test.

Once it is committed, the user can run step 4 in CI so the doc fails a check when the workflows change.
