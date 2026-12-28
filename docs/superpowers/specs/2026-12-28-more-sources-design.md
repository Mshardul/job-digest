---
role: plan
status: open
created: 2026-12-28
last_updated: 2026-12-28
---

# More remote job sources — design

## Why

The owner wants more remote job options. Today only Himalayas and We Work Remotely (WWR) are built.

## Scope

- Add the Jobicy and RemoteOK adapters.
- Add the WWR "programming" and "all other" category feeds.
- Skip cross-source copies that arrive in the same run.

Not in scope: the richest-copy merge and `also_on`, the `dupes` report, the WWR full-stack feed, company ATS boards, any new dependency or schema change.

## Approaches

Order of work:

- Merge first, then the sources: cleanest data, new jobs arrive last.
- **Sources first, merge later (chosen):** new jobs soonest, and real overlap data for the merge rules. Until the merge, the kept copy may not be the richest.
- Extra WWR feeds only: smallest change, smallest gain.

WWR feeds: "programming" and "all other" (chosen); adding "full-stack" was rejected for now because many of its titles are likely to fail the role gate.

## Trial findings (2026-12-28, one call each)

- Jobicy: `/api/jobs` works; `/api/v2/remote-jobs` answers with a migration notice. `industry=engineering` returned 21 jobs for `geo=apac`, 3 for `anywhere`, 2 for `india`, all dated 22 to 27 December. It asks for credit, a direct link and apply buttons that go to the job URL.
- RemoteOK: `tags=python,golang` means AND (6 jobs, exactly the overlap of 20 and 24). `tags=backend` returned 13. 9 of the 57 listings from the three single tags, before removing overlap, were from the last 30 days. The first array element is the terms notice, which asks for a follow link and the name Remote OK.
- WWR, new jobs in 30 days compared with today's two feeds: programming 22 (17 marked worldwide), all other 214 (151), full-stack 252 (138).

## Design

**Jobicy**

- Endpoint `https://jobicy.com/api/jobs` with `count=100`. Queries: `industry=engineering` with `geo=apac`, `geo=anywhere` and `geo=india`. One request each, no paging.
- `jobGeo` is split on commas and trimmed. `Anywhere` means worldwide.

**RemoteOK**

- Queries: `tags=python`, `tags=golang`, `tags=backend`. The notice element is skipped.
- `location` is free text. It is split on commas, and Indian cities map to India using the existing location helpers. Empty means unknown, so the job is kept. Unrecognised places are kept as written, so the region gate excludes them.
- A salary of 0 means no salary.

**WWR**

- Two more feed keys, `programming` and `other`, both on by default. Same parser.

**Both new sources**

- Registered in the source registry, using the shared HTTP client. A listing with no id, URL or date is skipped. The apply link is the listing URL the source gives. `complete_feed` is false.

**Same-run copies**

- Today a copy is skipped only if it was already sent or Himalayas lists it. Two other sources listing one new job would both reach the email. Among non-Himalayas copies with the same normalized company and title, the highest-scoring one is kept. Copies from one source are still never matched against each other.

**Spec and docs, same change**

- SPEC §4 (queries, Jobicy endpoint, WWR feeds), §4.1 (findings above), §4.5 (location mapping), and the deduplication text.
- PLAN: remove the Jobicy and RemoteOK item and the RemoteOK AND/OR question.
- DECISIONS: new entry. "Add Jobicy and RemoteOK before the dedupe merge." Reason: "More jobs is the current need; same-run copy skipping covers duplicates until the merge lands."

**Tests**

- Recorded, sanitized fixtures; no live calls. Mapping, location and skip rules are covered, plus one failed query per new source.

## Left to the builder

- Field-by-field mapping beyond the above, and fixture contents.
- `JOB_DIGEST_<SOURCE>_QUERIES` splits on commas, which breaks a Jobicy query override; check and fix or report.
