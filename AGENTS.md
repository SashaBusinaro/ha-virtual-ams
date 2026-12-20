# AGENTS.md

Guidance for AI agents (Claude Code, Copilot, Cursor, etc.) working in this repository.

## What this repo is

A **HACS-compatible Home Assistant custom integration** for virtual filament inventory
management (Virtual AMS). The integration source lives in `custom_components/virtual_ams/`.

## Hard rules

- **Write everything in English** — code, comments, docstrings, commit messages,
  PR descriptions, documentation.
- **Never edit `CHANGELOG.md` manually** — it is managed by `release-please`.
- **Never bump `version` in `manifest.json` manually** — `release-please` does it.
- **Never edit `.release-please-manifest.json`** — same reason.
- **Use Conventional Commits** (`feat:`, `fix:`, `docs:`, `chore:`, `refactor:`,
  `perf:`, `ci:`, `test:`). Bumps and changelog entries depend on the prefix.
  For breaking changes, always place the description on the **same line** as
  `BREAKING CHANGE: <description>` (never leave `BREAKING CHANGE:` empty with
  bullets on following lines, or `release-please` renders an empty `* ` bullet
  in `CHANGELOG.md` and release notes).
- **Pin Ruff only in `.pre-commit-config.yaml`** — do not add `ruff` to `requirements.txt`.
- **Avoid Recorder database bloat** — exclude high-cardinality or large dict/list
  attributes (such as `spools` on the inventory sensor) from Recorder history using
  `_unrecorded_attributes`.
- **Do not commit secrets** or files under `config/` other than
  `config/configuration.yaml` (enforced by `.gitignore`).

## Project layout

```text
custom_components/virtual_ams/         # integration source
  __init__.py          # async_setup_entry / async_unload_entry — entry point
  config_flow.py       # UI config flow
  const.py             # DOMAIN, LOGGER, constants
  coordinator.py       # DataUpdateCoordinator
  data.py              # runtime_data dataclass + typed ConfigEntry alias
  diagnostics.py       # integration diagnostics export
  entity.py            # shared base entity
  icons.json           # entity and service icon definitions
  sensor.py            # sensor platform (inventory, active_spool, active_spool_weight)
  services.py          # service action handlers (register_spool, update_spool, remove_spool)
  store.py             # persistent storage for spool inventory
  frontend/            # bundled Lovelace card (virtual-ams-card.js)
  brand/               # integration brand images
  translations/        # UI strings (en.json canonical, it.json available)
  services.yaml        # service definitions
  manifest.json        # HA integration metadata
config/                # HA dev config loaded by scripts/develop
scripts/               # setup / lint / test / develop wrappers
tests/                 # pytest test suite
```

## Common tasks

Four shell entry points cover the dev loop:

- `scripts/setup` — create `venv/` (recreates it on platform or Python version mismatch), install dev deps (`requirements.txt`), install pre-commit hooks
- `scripts/lint` — auto-calls `scripts/setup` if the venv is missing or invalid, then runs `pre-commit run --all-files` (same pipeline as CI)
- `scripts/test` — auto-calls `scripts/setup` if the venv is missing or invalid, then runs `pytest`
- `scripts/develop` — auto-calls `scripts/setup` if the venv is missing or invalid, then starts Home Assistant on port 8123 with the integration loaded

For CI parity, `scripts/lint` and the `lint.yml` workflow both run `pre-commit run --all-files` — no separate ruff invocation needed.

VS Code users have equivalent **tasks** (`Setup`, `Lint`, `Test`, `Run Home Assistant`)
and an **F5 debug** configuration. Do not duplicate task definitions; extend
`.vscode/tasks.json` if a new common task is genuinely needed.

## Adding a new platform / entity type

1. Create `custom_components/virtual_ams/<platform>.py` or a subdirectory.
2. Subclass the relevant HA entity and the shared base entity in `entity.py` for coordinator wiring.
3. Append the `Platform` enum value to the `PLATFORMS` list in `__init__.py`.
4. Add translation keys to `translations/en.json` if the entity is user-facing.

## Validation

CI runs four workflows on every push and PR (see `.github/workflows/`):

- **lint.yml** — `pre-commit run --all-files` (ruff check + format, codespell, JSON/YAML validation) on Python 3.14.
- **test.yml** — `pytest` test suite on Python 3.14.
- **validate.yml** — `hassfest` (manifest, structure, translations) and HACS validation. Runs daily on cron too.
- **release-please.yml** — opens / updates the Release PR on `main`. Requires
  the repo setting *"Allow GitHub Actions to create and approve pull requests"*.

A change that touches `manifest.json`, `hacs.json`, or `translations/` will fail
fast if the JSON shape is wrong — fix locally with `pre-commit run --all-files`
before pushing.

## Python 3.14 syntax

The integration targets Python 3.14 (`target-version = "py314"` in `.ruff.toml`). Do not flag 3.14-native syntax as an issue or suggest workarounds for older versions.

- **PEP 649 — lazy annotations**: forward references in annotations do not need to be quoted and `from __future__ import annotations` is not required. Names defined later in the module can be referenced in annotations without quoting.
- **`except TypeA, TypeB:`** without parentheses is valid Python 3.14 syntax.

## Ruff configuration

Defined in `.ruff.toml`, deliberately mirroring `home-assistant/core`
(`target-version = "py314"`, `select = ["ALL"]`, narrow `ignore` list). Do not
relax rules globally — prefer `# noqa: <code>` with a one-line justification
when a single line genuinely needs to break a rule.

## Dependencies

- `requirements.txt` is the single source of truth for dev / CI deps.
  Dependabot updates it weekly with grouped PRs (see `.github/dependabot.yml`).
- `homeassistant` and `pytest-homeassistant` are **excluded** from Dependabot —
  they must stay in lockstep with each other and with the `homeassistant` key
  in `hacs.json`. Bump all three together manually.

## When in doubt

- Match patterns already in the repo before introducing new ones.
- Prefer editing existing files over creating new ones.
- Keep changes minimal and focused — don't introduce abstractions beyond what the task requires.
