# Apply helper — design (v1)

Status: draft for approval. Nothing is built until this is approved. SPEC, ARCHITECTURE, SECURITY and PLAN win over this file; the spec changes listed in §9 are made in the same pull request as the code.

## 1. Intent and why

Job Digest emails the best ten jobs per profile. Applying to them is the slow part. In order of pain, the owner's problems are:

1. Retyping the same answers on every application form.
2. Writing tailored text (cover note, "why us") per job.
3. Tracking what was applied to and what happened.
4. Deciding which digest jobs are worth applying to.

This design covers **step 1 only**. Steps 2 to 4 are later increments, each added to the spec first (§8).

## 2. Goals, non-goals, anti-goals

**Goals**
- A bank of the questions application forms most often ask, each with a prepared answer, kept in a private local file.
- A skill that, given a form's questions, returns the prepared answers, flags questions with no answer yet, and adds your new answers to the bank.
- A small guarded script that collects the first set of questions from application forms, once per source.

**Non-goals (v1)**
- Filling forms, clicking submit, logging in. Anything that submits without the owner's review is out for now.
- Tailored text per job (step 2), tracking (step 3), evaluating jobs (step 4).
- Fetching pages during an application. Fetching is only for the one-time bank collection.
- Any paid service.

**Anti-goals** (a failure even if it technically works)
- Personal data in the repository, in logs, or in CI.
- Fetching a site whose terms or robots.txt forbid it.
- The helper submitting an application.

## 3. Constraints

- AGENTS.md: work from the spec; no live API calls in tests (fixtures only); never commit private data; never log content; keep it free.
- Himalayas' terms forbid automated tools and its robots.txt disallows `/apply`. The helper never fetches a Himalayas page, and never follows a Himalayas `apply_url` redirect. For a Himalayas job the owner opens the link and gives the employer's URL.
- ARCHITECTURE §3.3: permission first, feed before scraping, page scraping only where terms allow and only for missing fields, two scripts (structure mapper and collector).
- The answers file is personal data. When the skill runs, the answers enter the Claude session. That is the owner's choice. The skill never runs in CI.

## 4. Approaches considered

| Form factor | Trade-off | Verdict |
|---|---|---|
| Plain answers file, no code | Free and private, but the owner searches by hand; reworded questions miss; nothing grows the bank | Rejected |
| **Skill over a plain answers file** | Matches reworded questions by meaning; captures new questions; the file is portable; needs a Claude session and is not deterministic | **Chosen** |
| `job-digest` CLI with keyword lookup | Deterministic, fits the database; weak at fuzzy matching; cannot draft text | Kept for step 3 (tracking) |
| Browser extension or form filler | Heavy; terms problems on Himalayas and per employer site | Later, by itself |

Bank gathering: a small guarded Playwright script collects the first question set, once per source, then the owner fills in the answers. Hand collection alone was considered and rejected by the owner.

## 5. Design

### 5.1 Flow

```
(once per source)  owner gives form URL ─► collector script ─► private/questions/<source>.yaml
                                                                     │
                                                      skill merges ─► private/answers.yaml (owner writes answers)

(each application) owner pastes questions or a screenshot ─► skill matches ─► answers shown
                   unmatched question ─► skill asks owner ─► appended to answers.yaml
```

### 5.2 Parts

| Part | Where | In git |
|---|---|---|
| Skill `apply-helper` | `.claude/skills/apply-helper/SKILL.md` | Yes |
| Collector script and per-source adapters | `scripts/collect_questions/` | Yes |
| Answers, collected questions, CV | `private/` | **No** (gitignored) |
| Neutral example of the answers file | `private.example/answers.example.yaml` | Yes |

### 5.3 Answers file

`private/answers.yaml`, plain YAML so the skill can be replaced without losing the data. Each entry:

| Field | Meaning |
|---|---|
| `id` | Stable key, for example `notice-period` |
| `question` | Canonical wording |
| `variants` | Other wordings seen on real forms |
| `kind` | `fact` (name, links, work authorization), `choice` (yes/no, dropdown), or `narrative` (long text; v1 stores one base answer, tailoring is step 2) |
| `answer` | The prepared answer |
| `profiles` | Optional per-profile overrides, keyed by profile id |
| `seen_on` | Sources where the question appeared |

### 5.4 Skill behaviour

- Input: pasted question text or a screenshot taken by the owner. Never a URL fetched by the skill.
- For each question, return the matching `answer`, or say there is no match. For a no-match, ask the owner, then append a new entry with the new wording.
- Never submit, never fill a page, never read anything outside `private/` and the example files.
- Output answers as plain text for the owner to copy.

### 5.5 Collector script

- Headed Playwright, started by the owner, run locally only; refuses to run in GitHub Actions.
- One adapter per source, each reading only question labels and field types from one form page. It never fills a field, logs in or clicks submit.
- Guards, in this order: (1) the domain is on the allowlist, which a domain joins only after the ARCHITECTURE §3.3 terms check; (2) the site's robots.txt allows the path; (3) one page load per URL given by the owner, with 2 to 5 seconds of random jitter between requests (SPEC §4.3 etiquette; jitter is politeness, not permission).
- Output: `private/questions/<source>.yaml`. Logs carry counts only.
- Tests use sanitized fixture HTML; the guards (allowlist, robots, Actions refusal) each have a test. No live requests in tests.
- Playwright is an optional dependency group (`collect`), so CI and the digest install do not pull it.

### 5.6 Guards for the private folder

`/private/` is added to `.gitignore`, to the pre-commit blocked-file hook, and to SECURITY.md §1 and §1.1. AGENTS.md rule 6 gets one narrow exception: the skill reads `private/answers.yaml` when the owner invokes it. `.env`, `profile.yaml` and the database stay off limits.

## 6. Decided by the owner

1. Order of pain: a (retyping), b (tailoring), d (tracking), c (job choice).
2. Form factor: a skill over a plain answers file; a CLI is added later for tracking.
3. Skill and bank live in this repository; answers, CV and later tracking sit in a gitignored `private/` folder.
4. Question input to the skill is pasted text or a screenshot. The first question set comes from a small headed Playwright script, once per source, with jitter, and only on sites that pass the allowlist and robots.txt guards.
5. The setup guide goes into an expanded `docs/HOWTO.md`; the README section becomes a short summary that links to it.

## 7. My calls (check these)

- The skill is named `apply-helper` and lives under `.claude/skills/`.
- The answers entry format in §5.3, including `kind` and per-profile overrides.
- `private/` as the folder name for the examples (`private.example/`), mirroring `profile.example.yaml`.
- The script lives in `scripts/` and uses an optional dependency group.
- The SKILL.md text is shown to the owner for approval before it is written, since it is a Claude file.

## 8. Roadmap after v1 (each needs a spec section first)

| Step | What | Needs |
|---|---|---|
| 2 | Tailored cover notes and "why us" answers per job | Job text from the digest or review CSV; the `narrative` entries as a base |
| 3 | Tracking applications | A CLI command and a table keyed by `(user_id, profile_id, job_id)`, with a migration |
| 4 | Choosing which jobs to apply to | Probably the existing score plus the `verdict` column in `make review` |
| Later | Browser form filling with the owner clicking submit | A terms check per site; its own design |

## 9. Changes this work makes

- SPEC: a new section for the apply helper (scope, non-goals, privacy), and a note in §2.2 that it is no longer deferred.
- PLAN: move "Apply helper" from Later to an increment; note steps 2 to 4.
- SECURITY and AGENTS: `private/` rules and the rule 6 exception (§5.6).
- `.gitignore` and `scripts/block_private_files.py`: block `private/`.
- Tests: script guards and the example answers file's shape.

## 10. Companion documents (separate deliverables)

- `docs/HLD.md`: Mermaid diagrams of the whole app (system context, daily run, per-profile evaluation, data model, where the owner acts, privacy boundary, and the apply helper drawn as planned). It links to SPEC and ARCHITECTURE and does not copy them.
- `docs/HOWTO.md`: expanded into a from-scratch setup guide (fork, accounts, database, email, profiles, secrets, workflows, first run, troubleshooting). The README's "Run your own copy" shrinks to a summary and links here.

## 11. Open for the builder

- Which source the first adapter targets. It is decided by the §3.3 terms check on the forms behind the owner's digest jobs. The owner picks the first source when that check is done.
- Exact allowlist format and the robots.txt library (standard library `urllib.robotparser` is the default).
- The shape of `answers.example.yaml` beyond the fields in §5.3.
