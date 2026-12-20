# Multiple profiles per user — design

Approved in conversation on 2026-12-20. Written for: the engineer implementing the profile increment.

## Intent

One person wants several job searches (for example a backend-lead search, an engineering-manager search and an AI-backend search) from the same account. Each search has its own roles, skills and thresholds, and gets its own daily email. Shared facts (timezone, eligible regions, languages, level exclusions) are written once.

## Goals

- One `profile.yaml` (and one `JOB_DIGEST_PROFILE` secret) holds shared settings plus a `profiles:` list.
- `validate-profile` checks every profile.
- Each profile has an `id` (database key) and a `name` (email subject tag), both set in the YAML.
- Each profile carries its own `profile_version`.

## Non-goals

- No database or email changes in this increment. Storing `profile_id` (new Alembic migration) and per-profile emails come with the selection and email increments.
- No UI for creating profiles. A user edits the YAML.
- No flagging of jobs that appear under several profiles (backlog).
- The flat single-profile file shape is dropped. A single profile is a list of one.

## File shape

```yaml
user_id: me
timezone: Europe/Berlin
eligible_regions: [Germany, EU, Worldwide]
primary_languages: [Python, Go]
exclude:                       # shared
  levels: [Intern, Junior]
  roles: [Frontend, Mobile]
min_fit: 45                    # optional shared default
scoring: {}                    # optional shared default

profiles:
  - id: backend-lead           # ^[a-z][a-z0-9-]*$, unique
    name: Backend Lead         # non-blank
    profile_version: 1
    enabled: true              # optional, default true; `run` sends only enabled profiles
    role_tiers: [{points: 40, titles: [Tech Lead]}]
    skills: [{name: Python, weight: 10}]
    skills_saturation: 40      # optional
    exclude: {roles: [Manager]}   # added to the shared lists
    min_fit: 50                # optional override
```

## Merge rules

- A profile inherits every shared field.
- `exclude.roles`, `exclude.levels` and `exclude.title_languages` are the shared list followed by the profile's list, without duplicates.
- A profile's `min_fit`, `scoring` and `skills_saturation` replace the shared value when present.
- After merging, `min_fit` must exist; if neither the shared level nor the profile sets it, that is an error naming the profile.
- The loader returns one merged `Profile` per entry, with `id` and `name` added.

## Approaches considered

1. **Shared fields plus a `profiles:` list in one file (chosen).** One secret, shared values written once, matches the per-user path for friends later.
2. Three separate files. Needs three secrets or an ad-hoc bundle, and repeats shared fields.
3. One merged profile. Blurs role and skill weights and makes `min_fit` tuning meaningless.

## Left to the builder

Error wording, the exact regex helper, test fixtures, and the neutral sample profiles in `profile.example.yaml`.
