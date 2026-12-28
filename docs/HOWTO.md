---
role: truth
created: 2026-11-16
last_updated: 2026-12-29
note: Task-oriented steps for running your own copy.
---

# Job Digest — How-to Guide

Practical, task-oriented steps for running and maintaining your own Job Digest. For what the app does see [SPEC.md](SPEC.md), for how it fits together see [HLD.md](HLD.md) and [ARCHITECTURE.md](ARCHITECTURE.md), and for the privacy guards see [SECURITY.md](SECURITY.md).

**Contents**
1. [Set up your own copy from scratch](#1-set-up-your-own-copy-from-scratch)
2. [Repository security setup (GitHub settings)](#repository-security-setup-github-settings)
3. [Daily digest workflow](#daily-digest-workflow)
4. [Tune a profile](#4-tune-a-profile)
5. [Use Wingman](#5-use-wingman)
6. [Stay up to date](#6-stay-up-to-date)
7. [Troubleshooting](#7-troubleshooting)

---

## 1. Set up your own copy from scratch

Everything here is free. Plan on about an hour, most of it waiting on accounts. At the end you will have a daily email with the best new remote jobs for each search you set up.

Job Digest is meant to be forked: your fork has your own schedule, database, mail account and profile. Nothing is shared with anyone else.

### What you need

| You need | Why | Free |
|---|---|---|
| A GitHub account | Your fork and the daily scheduled run | Yes |
| `git` | Clone your fork | Yes |
| [`uv`](https://docs.astral.sh/uv/) | Installs Python 3.12 and the dependencies | Yes |
| [GitHub CLI `gh`](https://cli.github.com) | Optional. Sets secrets and settings from the terminal | Yes |
| A [Neon](https://neon.com) account | The production Postgres database. Skip it for local-only trials | Yes |
| A Gmail account with 2-Step Verification | Sends the email. Any SMTP account works | Yes |
| A code editor | To edit your profile | Yes |

### Step 1: Install the tools

```bash
git --version          # any recent git
curl -LsSf https://astral.sh/uv/install.sh | sh     # installs uv
uv --version
brew install gh        # or see https://cli.github.com for other systems
gh auth login          # choose GitHub.com, HTTPS, and log in through the browser
```

You do not install Python yourself: `uv sync` in step 3 fetches Python 3.12 if it is missing.

### Step 2: Fork and clone

On GitHub, open the repository and press **Fork**. Then, replacing `<you>` with your GitHub name:

```bash
git clone https://github.com/<you>/job-digest.git
cd job-digest
```

Or in one go with the CLI: `gh repo fork Mshardul/job-digest --clone`, then `cd job-digest`.

### Step 3: Install and check

```bash
make setup
make test-fast
```

`make` on its own lists every target.

Expected: `make setup` ends without errors and prints `pre-commit installed at .git/hooks/pre-commit`; the tests report no failures. A number of tests are skipped because they need a Postgres database; that is normal.

The pre-commit hook scans every commit for secrets and refuses private files such as `.env` and `profile.yaml`. Keep it installed.

### Step 4: Create the database

- **Local trials only:** skip this. The default `DATABASE_URL=sqlite:///job_digest.db` creates a file in the repository folder, which git ignores.
- **For the daily run:** create a free Neon project, open **Connection Details**, and copy the connection string. It starts with `postgresql://`. Change that start to `postgresql+psycopg://` and keep the rest, including `?sslmode=require`. Store it for step 5 and, later, as the `DATABASE_URL` secret.

Neon pauses an idle database after about five minutes and wakes it on the next connection. The first connection retries a few times, which covers that.

### Step 5: Set up email

With Gmail:

1. Turn on 2-Step Verification for your Google account.
2. Open <https://myaccount.google.com/apppasswords> and create an app password. Paste it without spaces.
3. Use host `smtp.gmail.com` and port `587`.

Sending from your own address to your own address is the simplest setup.

### Step 6: Create your local files

```bash
make init
```

It creates `.env` and `profile.yaml` from the examples and never overwrites an existing file. Both files are private and git ignores them. Do not paste either into a chat, an issue or an AI tool.

**`.env`** holds credentials: `DATABASE_URL`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `NOTIFY_TO` (who gets the digests) and optionally `ALERT_TO`. Put quotes around any value containing `&`.

**`profile.yaml`** holds your searches. The top part is shared by all searches:

| Key | Meaning |
|---|---|
| `user_id` | Any short name for you |
| `timezone` | For example `Europe/Berlin`; times in emails use it |
| `eligible_regions` | Countries and regions you can work from, plus `Worldwide` if you accept jobs open to anyone |
| `primary_languages` | Programming languages you work in |
| `exclude` | Role types, levels and title languages you never want |
| `min_fit` | Lowest role-plus-skills fit a job needs (0 to 80) |

Under `profiles:` each search has an `id`, a `name` (it tags the email subject), a `profile_version`, `role_tiers` (titles with points) and `skills` (with weights). A single search is a list of one. Set `enabled: false` on any search you are not ready to send. The comments in `profile.example.yaml` explain every field, and SPEC §2.4 holds the exact rules.

Keep a copy of `profile.yaml` somewhere safe. A GitHub secret cannot be read back once saved.

### Step 7: Check the profile

```bash
make validate
```

Expected: it ends by saying the profile is valid. Errors name the profile and the field to fix. A warning that `min_fit` is low means skills alone could qualify a job; raise `min_fit` or accept it.

### Step 8: Try it locally, nothing is sent

```bash
make preview-fresh
```

This fetches listings, scores them for every profile and prints the email that would be sent for each, with scores. It takes a few minutes because requests are spaced out. It never sends mail and refuses to run in GitHub Actions, because the output contains job content. After one fetch, `make preview` re-scores stored jobs without fetching, and `make preview PROFILE=<id>` shows one profile.

If the output looks wrong, go to [Tune a profile](#4-tune-a-profile) before continuing.

### Step 9: Add GitHub secrets

In your fork: **Settings → Secrets and variables → Actions → New repository secret**, or from the terminal with `gh`. Replace `<you>/job-digest` with your fork.

| ☐ | Secret | Required | Value |
|---|---|---|---|
| ☐ | `DATABASE_URL` | Yes | The Neon string from step 4 (`postgresql+psycopg://...`) |
| ☐ | `SMTP_HOST` | Yes | `smtp.gmail.com` |
| ☐ | `SMTP_PORT` | Yes | `587` |
| ☐ | `SMTP_USERNAME` | Yes | Your email address |
| ☐ | `SMTP_PASSWORD` | Yes | The app password from step 5 |
| ☐ | `NOTIFY_TO` | Yes | Where every profile's digest goes |
| ☐ | `ALERT_TO` | No | Where operator alerts go (defaults to `NOTIFY_TO`) |
| ☐ | `JOB_DIGEST_PROFILE` | Yes | The full contents of `profile.yaml` |

```bash
gh secret set SMTP_HOST --repo <you>/job-digest                     # prompts for the value
make push-profile
```

A missing required secret stops the run with a message that names it. When you change a profile, run `make push-profile` and bump that profile's `profile_version`.

### Step 10: Turn on the security settings

Follow [Repository security setup](#repository-security-setup-github-settings) below. It is a few commands, and it matters because your fork is public and its workflow logs are public.

### Step 11: Enable the workflows and run once

GitHub disables scheduled workflows on new forks. Open the **Actions** tab, press **I understand my workflows, go ahead and enable them**, then run the digest by hand:

```bash
make trigger
```

It asks you to type `trigger`. Then look at the run:

```bash
make logs
```

While the run is still going this shows its progress; run it again once it has finished to see the full log.

Expected: the run finishes green, and the log shows counts only, never job titles, companies or addresses. One email per enabled profile arrives at `NOTIFY_TO`. The first one may land in spam; mark it **Not spam** once.

### Step 12: Go live

- Enable profiles one at a time (`enabled: true`), updating the secret each time, so a noisy search does not flood the inbox.
- The schedule is `15 2 * * *` (02:15 UTC) in `.github/workflows/digest.yml`. Edit that one line to change the time. GitHub may start a scheduled run a little late.
- GitHub disables schedules on public repositories after 60 days without repository activity. There is no keepalive workflow. If emails stop, re-enable the schedule in the **Actions** tab, or push any small change.

You are done. The next sections cover tuning and upkeep.

---

## Repository security setup (GitHub settings)

All of these are free on public repositories. Secret scanning and push protection are on by default for public repositories; the rest must be switched on once per repository (and once per fork).


| Setting                                 | Why                                                   | Free on public repos |
| ----------------------------------------- | ------------------------------------------------------- | ---------------------- |
| Secret scanning                         | Flags known secret formats already in the repository  | Yes                  |
| Push protection                         | Rejects a push that contains a known secret           | Yes                  |
| Private vulnerability reporting         | Lets people report issues privately (SECURITY.md §4) | Yes                  |
| Dependabot alerts                       | Warns about vulnerable dependencies                   | Yes                  |
| Dependabot security updates             | Opens pull requests that fix vulnerable dependencies  | Yes                  |
| Default workflow permissions: read-only | A workflow gets write access only if it asks for it   | Yes                  |

### Turn them on with the GitHub CLI

Replace `OWNER/REPO` with your repository (for a fork, your fork).

```bash
# Private vulnerability reporting
gh api -X PUT repos/OWNER/REPO/private-vulnerability-reporting

# Dependabot alerts, then security updates
gh api -X PUT repos/OWNER/REPO/vulnerability-alerts
gh api -X PUT repos/OWNER/REPO/automated-security-fixes

# Secret scanning and push protection (already on for public repositories)
gh api -X PATCH repos/OWNER/REPO --input - <<'JSON'
{"security_and_analysis": {
  "secret_scanning": {"status": "enabled"},
  "secret_scanning_push_protection": {"status": "enabled"}
}}
JSON

# Default workflow permissions: read-only
gh api -X PUT repos/OWNER/REPO/actions/permissions/workflow \
  -f default_workflow_permissions=read \
  -F can_approve_pull_request_reviews=false
```

### Check the result

```bash
gh api repos/OWNER/REPO/private-vulnerability-reporting --jq .enabled
gh api repos/OWNER/REPO --jq '.security_and_analysis'
gh api repos/OWNER/REPO/actions/permissions/workflow
```

Expect `true`, every status `enabled`, and `"default_workflow_permissions":"read"`.

---

## Daily digest workflow

After secrets are set, open **Actions → digest → Run workflow** to run it by hand. Logs must show counts only. What each run does is in SPEC §3. A source or profile that fails does not stop the others, but the run then ends red so GitHub flags it.

---

## 4. Tune a profile

Do this locally, never in Actions: the commands print job content, so they refuse to run there.

1. `make preview-fresh`, then read each profile's would-be email. Note jobs you would not apply to and good jobs that are missing.
2. `make export-review` writes `review/<profile>.csv`: the jobs sent, the best ones not sent, and a sample of rejected ones with the reason. Type your opinion in the `verdict` column. These files are private and git ignores them.
3. Change the profile: role tiers and points, skill weights and aliases, `skills_saturation`, `min_fit`, exclusions. A skill that matches the wrong thing gets `case_sensitive`, `require_near` or `scope: title_tags` (SPEC §7.3).
4. Bump that profile's `profile_version`, then `make preview PROFILE=<id>` to re-score stored jobs without fetching.
5. Repeat until the list looks right. Then run `make push-profile`.

To see why one job scored as it did, run `make explain JOB='<job id or URL>'` (keep the quotes: a URL with `&` breaks without them). To see the counts of recent runs, run `make funnel`. To list likely duplicate stored jobs, run `make dupes`, or `make dupes DAYS=60` for a longer window. All three are local only.

**Mark the jobs you were sent.** `make web` prints a link to open; the Jobs tab lists every emailed job: mark each good or bad, set where the application stands and add a note. `make feedback` then counts your good and bad marks by score band, role tier and skill, to guide step 3. Open the Jobs tab once before the first `feedback`, as that creates the tables. Opening it updates the database schema, so with your real database, first open it only after that change is on `main`; otherwise the scheduled run fails.

Signs to look for: many jobs excluded as `role` means your tiers are too narrow; an empty email with plenty of fetched jobs usually means `min_fit` is too high.

---

## 5. Use Wingman

Wingman answers application-form questions from your own handbook of prepared answers (WINGMAN.md). It runs on your machine, never in Actions, and the main command uses no AI and no network.

1. `mkdir -p private && cp private.example/answers.example.yaml private/answers.yaml`.
2. Replace every sample answer with your own. The folder `private/` is git ignored and blocked by the pre-commit hook. In the YAML, put quotes around any wording that contains a `?` inside `[...]`, for example `variants: ["When can you start?"]`.
3. On an application form, copy its questions into a text file, one per line, then run:

   ```bash
   uv run job-digest answer questions.txt          # or: uv run job-digest answer  (then paste, Ctrl-D)
   uv run job-digest answer questions.txt --profile <id>   # use that profile's overrides
   ```

   Each question prints as one of three outcomes:

   | Outcome | Meaning |
   |---|---|
   | `MATCH` | Close enough to a stored wording. It shows the answer and the wording it matched, so check them at a glance |
   | `UNSURE` | Similar to something stored, but not enough. No answer is printed; the closest wording is shown |
   | `NO MATCH` | Nothing close |

4. Answer the `UNSURE` and `NO MATCH` questions by hand. Each one is also saved, wording only, in `private/unmatched.yaml`. When you have time, add them (and their answers) to `private/answers.yaml`, and the same questions will match next time. Delete `unmatched.yaml` entries as you go. The web app's New questions tab lists the same questions and can save them for you.
5. You fill the form and submit it yourself. Wingman never does.

Matching is by wording, so a rewording you have not stored comes back `UNSURE`. Add the new wording to that entry's `variants` and it will match. The thresholds are constants in `src/job_digest/wingman/matcher.py`; tune them once you have seen real forms.

**Web page.** `make web` prints a link to open. On the Answer form tab, paste either questions, one per line, or the form's HTML, then press Find answers. To get the HTML: in the browser's developer tools, right-click the element that holds the form, then Copy, then Copy outerHTML. For a form in several steps, do this once per step. Press Save in the right panel to keep an answer in `private/answers.yaml`. Close matches wait under Match feedback for Approve or Reject, and questions with no answer yet under New questions. The previous file is kept as `private/answers.yaml.bak`.

**Optional: the Claude skill.** `wingman` does the same matching by meaning when you open the repository in Claude Code and paste questions or a screenshot. It sends your answers to Claude, so use it only if you want that. The question collector in `src/job_digest/wingman/` refuses any host that is not on its allowlist.

---

## 6. Stay up to date

Releases are tagged and listed in `CHANGELOG.md`. Press **Sync fork** on your fork's GitHub page, pull it, and run `uv sync`. Database migrations apply automatically when `run`, `fetch` or `send` starts, or when the Jobs tab of `web` is first opened; `preview` only checks, so run `make preview-fresh` after an upgrade. If a release changes the profile format, update your local `profile.yaml`, run `make push-profile`.

### Check the database size

Run this in the Neon SQL editor now and then. It prints table names, row estimates and sizes only. Add the numbers to [BENCHMARKS.md](BENCHMARKS.md) so growth can be compared over time.

```sql
select relname, n_live_tup as approx_rows,
       pg_size_pretty(pg_total_relation_size(relid)) as total_size
from pg_stat_user_tables order by pg_total_relation_size(relid) desc;
```

---

## 7. Troubleshooting

| Symptom | Likely cause | What to do |
|---|---|---|
| The run stops with a message naming a variable | A required secret or `.env` value is missing | Set it (step 9) and run again |
| A command fails before doing anything | A tool or local file is missing | Run `make doctor` |
| `make validate` reports an error | A profile field is wrong | The message names the profile and field; fix it in `profile.yaml` |
| No scheduled run happened | Workflows are disabled on a new fork, or 60 days passed without activity | Open the **Actions** tab and enable them; run once by hand |
| SMTP authentication fails | Normal password used, or 2-Step Verification is off | Create an app password (step 5) and update `SMTP_PASSWORD` |
| No email arrived | Spam folder, or every profile is `enabled: false`, or nothing qualified | Check spam and mark **Not spam**; check `enabled`; an empty day still sends a short "no matches" email |
| Database connection fails on the first try | Neon is waking up | It retries by itself; if it keeps failing set `JOB_DIGEST_DB_WARMUP_ON_START=true` |
| Fetch fails with HTTP 429 | A source is rate limiting | The client backs off and retries; run again later. The run ends red if a query still failed |
| `preview` or `preview-fresh` refuses to run | You ran it in GitHub Actions, where logs are public | Run it on your machine |
| Pre-commit blocks a commit with "Blocked private file" | A private file such as `.env`, `profile.yaml` or something in `private/` was staged | Unstage it with `git restore --staged <file>` |
| Emails are noisy or empty | `min_fit` or the role tiers need tuning | See [Tune a profile](#4-tune-a-profile) |
| Your profile change has no effect in the daily run | The secret still holds the old file | Run `make push-profile` |
