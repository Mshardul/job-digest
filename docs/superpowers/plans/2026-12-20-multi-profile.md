# Multi-profile configuration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the single-profile file with shared settings plus a `profiles:` list, loaded and validated per profile.

**Architecture:** A `ProfileFile` pydantic model parses the YAML; a merge step turns each entry into one fully resolved `Profile` (with `id`, `name`). Consumers (CLI, log masking) take a list of profiles. No database or email changes.

**Tech Stack:** Python 3.12, pydantic v2, PyYAML, pytest, ruff, mypy.

**Spec:** [docs/superpowers/specs/2026-12-20-multi-profile-design.md](../specs/2026-12-20-multi-profile-design.md)

## Global Constraints

- Never commit `profile.yaml`, real skills, regions, roles or weights; `profile.example.yaml` uses neutral values only (Europe/Berlin, Germany, TypeScript, Kotlin style).
- Never log content: validation messages carry field paths and rule text only, never profile values.
- Type hints everywhere; `uv run mypy src` clean. No new dependencies.
- Before staging: `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy src`, `uv run pytest`, `uv run pre-commit run --files <staged files>` all pass.
- Commit is made by the user; the agent stages and suggests the message.

## Review Focus

- Duplicate profile ids (case differences included) → validation error naming the id.
- Empty or missing `profiles:` list, or `profiles:` not a list → clear error, not a traceback.
- Old flat file (top-level `role_tiers`) → error pointing at the new shape.
- Neither shared nor profile sets `min_fit` → error naming the profile.
- Merging must not mutate the shared `exclude` lists (profile A's extra exclusions must not leak into profile B).

---

### Task 1: Profile file model, merge and validation

**Files:**
- Modify: `src/job_digest/config/profile.py`
- Test: `tests/unit/config/test_profile.py`, `tests/unit/test_cli_validate_profile.py`

**Interfaces:**
- Produces:
  - `Profile` gains `id: str` and `name: str`; all other fields unchanged (still the flat, merged shape).
  - `load_profiles() -> list[Profile]` (raises `ValueError` with joined messages).
  - `validate_profile() -> tuple[list[str], list[str]]` keeps its signature; messages are prefixed `profiles.<index>` by the existing formatter.
  - Remove `load_profile()`.

- [x] **Step 1: Write the failing tests** in `tests/unit/config/test_profile.py`: `test_merges_shared_fields_into_each_profile`, `test_exclude_lists_are_unioned_without_duplicates`, `test_profile_overrides_min_fit_scoring_and_saturation`, `test_shared_exclude_not_mutated_between_profiles` (profile A adds `Manager`; profile B's merged `exclude.roles` lacks it), `test_duplicate_ids_rejected` (`backend-lead` twice, and `Backend-Lead` rejected by the id pattern), `test_missing_min_fit_everywhere_is_an_error`, `test_empty_profiles_list_rejected`, `test_flat_legacy_file_gets_clear_error` (message mentions `profiles`), `test_per_profile_profile_version_required`. Update the CLI validate test to use the new shape.
- [x] **Step 2: Run** `uv run pytest tests/unit/config/test_profile.py -v`. Expected: FAIL.
- [x] **Step 3: Implement** in `profile.py`: `ProfileEntry` (`id` pattern `^[a-z][a-z0-9-]*$`, `name` non-blank, `profile_version >= 1`, `role_tiers`, `skills`, optional `skills_saturation`, `exclude`, `min_fit`, `scoring`), `ProfileFile` (shared `user_id`, `timezone`, `eligible_regions`, optional `primary_languages`, `exclude`, `min_fit`, `scoring`; `profiles: list[ProfileEntry]` with `min_length=1` and a unique-id validator; `extra="forbid"` so a flat legacy file fails, with a validator message mentioning `profiles`), and `merge(file: ProfileFile) -> list[Profile]` following the merge rules in the spec, building new lists so shared data is never mutated. `validate_profile()` warns per profile when `min_fit <= scoring.skills_fit`, prefixing the profile id.
- [x] **Step 4: Run** `uv run pytest tests/unit/config -v`. Expected: PASS.

### Task 2: Consumers use a list of profiles

**Files:**
- Modify: `src/job_digest/redaction.py`, `src/job_digest/cli.py`, `src/job_digest/config/__init__.py`
- Test: `tests/unit/test_redaction.py`, `tests/unit/test_cli.py`

**Interfaces:**
- Consumes: `load_profiles() -> list[Profile]` from Task 1.
- Produces: `RedactionFilter(profiles: Sequence[Profile] | None = None)`, `RedactingFormatter(profiles=...)`, `setup_logging(profiles: Sequence[Profile] | None = None, level: int = logging.INFO) -> None`; `config` exports `load_profiles` in place of `load_profile`.

- [x] **Step 1: Update tests** so redaction tests build two profiles and assert values from both (a skill, a region, a role title) are masked; add `test_profile_id_and_name_are_masked`.
- [x] **Step 2: Run** `uv run pytest tests/unit/test_redaction.py -v`. Expected: FAIL.
- [x] **Step 3: Implement** the signature changes; pattern building loops over all profiles and includes each profile's `id` and `name`. `cli._load_profile_for_logging` returns `list[Profile] | None`.
- [x] **Step 4: Run** `uv run pytest -q`. Expected: all pass.

### Task 3: Example file and docs

**Files:**
- Modify: `profile.example.yaml`, `docs/SPEC.md`, `docs/PLAN.md`, `docs/ARCHITECTURE.md`, `README.md`, `CHANGELOG.md`
- Test: `tests/unit/config/test_profile.py`

- [x] **Step 1: Write failing test** `test_example_profile_is_valid` loading `profile.example.yaml` through `ProfileFile` and asserting two profiles with distinct ids.
- [x] **Step 2: Rewrite `profile.example.yaml`** in the new shape with two neutral profiles and comments for each field.
- [x] **Step 3: Update docs:** SPEC §2.1 (one user, several profiles), §3 (steps run per profile), §8/§9 (one email per profile, subject tag `[name]`), §10.4 (version per profile); PLAN thin-slice increment 2 and a backlog item "flag jobs that appear under several of a user's profiles and show which profiles overlap most; UI to create profiles"; ARCHITECTURE §4 (one secret, `profiles:` list); README profile step; CHANGELOG entry.
- [x] **Step 4: Run** `uv run pytest -q`. Expected: PASS.

### Task 4: Real local profile (not committed)

**Files:**
- Create: `profile.yaml` (git-ignored)

- [ ] **Step 1: Build `profile.yaml`** from the data the user pasted in the conversation: three profiles (`backend-lead`, `eng-manager`, `ai-backend`; names `Backend Lead`, `Eng Manager`, `AI Backend`), regions India/APAC/Asia/Worldwide/Anywhere/Global, `min_fit: 45`, tier points 40/30/18, `skills_saturation: 40`, `require_near` and `case_sensitive` on `Go`, shared and per-profile exclusions as in the spec.
- [ ] **Step 2: Run** `uv run job-digest validate-profile`. Expected: `Profile is valid.` with no errors.
- [ ] **Step 3: Run** `git check-ignore profile.yaml` (prints the path) and `git status --short` (must not list it).

Blocked: the real profile data is not in this conversation, and `profile.yaml` is not in the working tree. Do not invent a private profile.

### Task 5: Verify and stage

- [x] **Step 1: Run** all checks from Global Constraints.
- [x] **Step 2: Stage** every changed file except `profile.yaml`, then suggest the commit message: `feat: multiple profiles per user in one profile file`. (Not staged: the user will commit and push by hand.)
