---
role: truth
created: 2026-11-16
last_updated: 2026-12-29
note: Privacy and security guards. Every guard listed here is in place.
---

# Job Digest — Privacy and Security

Job Digest lives in a public repository, and workflow logs on a public repository are public. Privacy is therefore enforced by guards at every layer, not by care alone.

## 1. What must never be public

- Credentials: database URL and token, SMTP username and password.
- Email addresses: recipients and alert addresses.
- The personal profile: profile ids and names, skills, weights, roles, regions, score threshold.
- Job listings and digests: what was fetched, scored, excluded or sent.
- Wingman's private folder (`private/`): prepared answers, collected form questions, the CV, any tracking file, and later form-filling screenshots, DOM dumps and match traces.

None of these are ever committed, and none are ever written to workflow logs.

## 1.1 Coding agents

Agents working in this repository must not read private files.

- Never open, print, search, summarize, or quote `.env`, `profile.yaml`, `*.db`, `*.sqlite`, anything under `private/`, or any GitHub secret value. The one exception: the `wingman` skill reads `private/answers.yaml` when the owner invokes it.
- Never ask the user to paste a connection string, password, app password, or profile into chat.
- `.env.example` and `profile.example.yaml` may be read. They contain placeholders only.
- If a command needs a credential, name the environment variable and stop. The user sets it locally or in GitHub Secrets.
- Do not run `cat`, `less`, `grep`, or editor reads against `.env` or `profile.yaml`, even to "check" that a value was updated.

## 1.2 The local page

`job-digest web` writes under `private/` only: the review list, and `answers.yaml` with its backup when the owner presses Save or Approve. Answer text is never logged or put in an error message.

## 2. Guards

### 2.1 Pre-commit (local, before every commit)

- **gitleaks** scans staged changes for secrets.
- **Private-key detector** (`detect-private-key`).
- **Blocked-file hook** (`scripts/block_private_files.py`) rejects `.env`, `profile.yaml`, any `*.db` / `*.sqlite` / `*.sqlite3` file, and anything under `review/` or `private/`, even if `.gitignore` is bypassed with `git add -f`.

### 2.2 CI (every push and pull request)

- **gitleaks** over the full git history.
- The same **pre-commit hooks** as locally, over every file (§2.1).

### 2.3 GitHub repository settings

- Secret scanning with **push protection**, which rejects pushes containing known secret formats.
- **Dependabot** alerts and security updates.
- Default workflow token permissions set to read-only; each workflow requests only what it needs.
- Pull requests from forks never receive secrets.
- Third-party Actions pinned to full commit SHAs.
- Private vulnerability reporting enabled (§4).

### 2.4 Runtime

- **Log masking filter:** every log record passes through a filter that masks profile values from every profile, credentials and email addresses. GitHub masks registered secret values, but only exact matches; values derived from them (a single skill out of the profile YAML, a profile name, an address inside a sentence) are caught by this filter.
- **Counts only:** logs report counts ("himalayas: 47 fetched, 12 new") and non-identifying diagnostics such as gate names with counts, HTTP status codes and durations. Never titles, companies, scores, score breakdowns or addresses. Analysis data lives in the database and is read through local commands (SPEC §10.5).
- **Content commands refuse in Actions:** `dry-run` and any other command that prints job content detect GitHub Actions (`GITHUB_ACTIONS=true`) and exit with an error. A local `run` may list source job ids that failed to store; in Actions `run` prints only the failure count.
- **Validate output in Actions:** `validate-profile` prints only generic success or failure plus warning and error counts. It does not print profile ids, names, or other profile detail.
- **Startup failures:** a failed migration or database connection logs the exception class only and exits 1. The connection string is never printed.
- **Local app (`web`):** the server listens on `127.0.0.1` only, checks the `Host` header and requires a per-run token, so other web pages cannot read the answers or the tracked jobs.
- **Leak test:** a test runs the pipeline on fixtures with sample profiles and fails the build if any profile value or address appears in captured log output.

## 3. Fork owners

- Put credentials and the profile file only in your fork's GitHub Secrets (and a local, git-ignored `.env` / `profile.yaml`).
- Enable secret scanning and push protection in your fork's settings.
- Install the pre-commit hooks before making changes: `uv run pre-commit install`.
- Your fork is public too: treat its logs as public.

## 4. Reporting a vulnerability

Please report security issues privately through GitHub's **"Report a vulnerability"** button on the repository's Security tab, rather than in a public issue.
