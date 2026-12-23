---
role: plan
created: 2026-11-16
last_updated: 2026-12-23
status: open
note: Open work only. Finished work is deleted from here; git history keeps it.
---

# Job Digest — Plan

What is still to do. What the system does is in [SPEC.md](SPEC.md), the reasons behind decisions are in [DECISIONS.md](DECISIONS.md), and Wingman's rules are in [WINGMAN.md](WINGMAN.md). Work ships in small increments that the owner reviews before they are committed, and each increment updates SPEC and this file.

## Next, in order

1. **Operator alerts** (SPEC §11).
   - Email `ALERT_TO` when a source returns zero jobs for 3 runs in a row (`alerts.silent_runs`), a migration fails, or the database is unreachable; then fail the workflow.
   - Add the `alerts.silent_runs` setting and its environment override to the settings and tests.
2. **Dedupe, in small steps alongside alerts** (SPEC §5.4). Each step is switched on source by source as it proves itself.
   - **Now:** merge copies of one job, keep the richest, fill `also_on`, and show it in the email. Today a copy is skipped instead, per profile and only across sources, and a Himalayas copy always wins.
   - **Now:** a local, read-only `dupes` report listing near-duplicate pairs across stored jobs, to measure misses and false merges before changing rules. Add the command to SPEC §12 first.
   - **Later:** better company and title normalization with a fixture set of true and false pairs.
   - **Later:** same-source reposts. SPEC §5.4 has no same-source condition, so a "same title, different location" pair from one source would merge; decide the rule and write it in SPEC first.
   - **Much later:** closed-job detection (SPEC §5.5), after a trial shows which sources return a complete feed.
3. **Jobicy and RemoteOK** (SPEC §4), once the merge covers them, so one job does not arrive twice. Trial each source first; record the findings in SPEC §4.1.
4. **Wingman**: planning only. Nothing is built until the owner agrees a step. The first step to plan is the "needs your decision" guard (WINGMAN §6). After it, in the owner's order: the `trust` field, a triage command for `unmatched.yaml`, the first collector adapter once a source passes the terms check, then the fill design.
5. **Friends.** Run for a few days for the owner alone, then add friends (SPEC §2.3).

## Open work, not yet scheduled

- **Calibration** (deferred by the owner). Run `dry-run` for every profile over several days of stored jobs. Set each profile's `min_fit` and `skills_saturation`. Add every skill false positive found to the fixture set. Measure the share of jobs with unknown regions.
- **CI and security scans.** zizmor, pip-audit, a CodeQL workflow and Dependabot are not in the repository.
- **Fresh-fork check** of the HOWTO, end to end.
- **Live-run recheck.** Confirm in the live runs that the next day sends no repeats and the workflow logs show counts only.
- **Email polish.** Thin-day and empty-day wording and the HTML template (SPEC §9.3).
- **Remote check** for a source that also lists on-site jobs (SPEC §6). Needed when such a source is added.

## Open questions

- RemoteOK: does a multi-tag filter (`python,golang`) mean AND or OR?
- Which sources return a complete feed (`complete_feed`)?
- Wingman: which hosts to fill first; the word list for "needs your decision" questions and the `trust` default; the retention period for screenshots and traces under `private/`.

## Later (after v1)

- **Notifiers:** Resend (second adapter), Outlook via OAuth.
- **Channels:** WhatsApp, Telegram.
- **Sources:** company ATS boards (Greenhouse, Lever, Ashby).
- **Filtering:** timezone-overlap filtering using the stored `timezone_restriction`.
- **Pay:** pay-based scoring, with currency conversion.
- **Eligibility:** an LLM check for jobs whose regions are unknown.
- **Wingman:** tailored text, application tracking, job choice and form filling. See WINGMAN §1 and §8.
- **Outreach:** a separate project (browser extension) that drafts cold emails for the job page being viewed. Not part of this repository.
- **Calibration tooling:** a `label <job> good|bad` command to build a labelled set for tuning weights.
- **Liveness:** a pre-send check that the apply link still works, for the selected jobs only.
- **Profile tooling:** generate a profile from a personal facts file; a company-geography preference; a UI to create and edit profiles.
- **Overlap:** flag jobs that appear under several of a user's profiles, and show which profiles overlap most.
- **Users:** per-user profiles with a UI for editing skills, weights and roles; the configurable newsletter. Recheck source terms on redistribution before any public newsletter.
