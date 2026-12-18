---
name: update
description: Bring an existing job-agent install up to date after `git pull` — install dependencies and database changes, explain what's new in plain words, and ask only for the new settings or facts this person hasn't filled in yet, without touching their existing private data. Use when the user says /update, "I pulled", "update my setup", "what changed", or after a pull on a machine that already has private/profile.yaml. For a first-time install use /setup instead.
---

# /update — after `git pull`

The person already uses job-agent (their `private/` folder and `.env` exist). Never overwrite,
reorder or delete their existing values; only add what's new. Unknown facts → ask, never guess.
Never commit. Run commands from the repo root (`uv` may be at `~/.local/bin/uv`). If
`private/profile.yaml` doesn't exist, stop and suggest `/setup`.

## 1. Code and database
- `git status --short` — if they have local changes to tracked files (not `private/`), mention
  them; don't discard anything. If the pull stopped with a conflict, explain it, show both
  sides, and let them choose — personal changes belong in `private/`, which git never touches.
- If they haven't pulled yet, ask before running `git pull`.
- `./scripts/start.sh` — Docker, database, new dependencies, database migrations, config check.
  Report problems plainly (see README → Troubleshooting).

## 2. What's new (short, plain words)
- Find the entries in `CHANGELOG.md` added since their last pull:
  `git diff ORIG_HEAD..HEAD -- CHANGELOG.md` (if ORIG_HEAD is missing or the diff is empty
  because they pulled earlier, ask when they last updated and use entries since that date).
- Explain **New** and **Changed** in 3–6 plain bullets. If something is unclear, check
  `git log --oneline ORIG_HEAD..HEAD` and the newest entries in
  `project-context/decisions.md`. Base it only on what those say.
- Collect every **Action needed** line: you'll walk through them in step 3.

## 3. Action needed, new facts and settings (ask only for what's missing)
0. **Action needed lines from the changelog**, one at a time: do what you safely can (with
   their OK), and for manual steps (sign in again, get a key, install an app) explain exactly
   what to do and wait until they confirm. Settings they cover are handled below.
Work out what's new by comparing files — never from a hard-coded list, so this works for any
future update. Files named `<name>.example.<variant>.yaml` (e.g.
`profile.example.data-scientist.yaml`) are alternative templates for `private/<name>.yaml`, not
separate files: use them only to explain keys.

1. **Existing private files vs their examples.** For each `config/<name>.example.yaml` whose
   `private/<name>.yaml` exists (facts, profile, …): keys in the example that the private file
   lacks are new. `uv run job-agent check-config` also lists facts still `ASK`. Use the
   example's comments to explain each new key. Ask for values **one at a time, short questions,
   skippable**; add them to the private file next to related keys, keeping every existing line
   and comment. Optional keys with a sensible default can be skipped — say what the default does.
   If the newest decision entries say a field was renamed, split or replaced, offer to move the
   person's old value into the new shape, show the result, and save only after they agree.
2. **New example files with no private copy.** For each `config/<name>.example.yaml` with no
   `private/<name>.yaml`: explain what it is from its comments and ask whether to create it. If
   the example is off by default (e.g. `enabled: false`), create it that way and let them switch
   it on. Never ask for sensitive or voluntary answers yourself (demographics, CTC they haven't
   chosen to share) — tell them which file to fill in.
3. **`.env`:** compare keys in `.env.example` with `.env`. List new keys in one line with what
   they do; most have defaults (then nothing is required). Ask only for ones `check-config`
   reports as missing, or that the person wants to change. Never print secret values.

## 4. Check and hand over
- `uv run job-agent check-config --db` → everything ok (remaining ASK facts are fine).
- One closing message: what was updated, anything still ASK, and how to use what's new
  (commands and skills as named in the README).
