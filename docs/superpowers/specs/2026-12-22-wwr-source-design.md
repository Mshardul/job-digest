# We Work Remotely source

Approved 2026-12-22. SPEC, ARCHITECTURE, SECURITY and PLAN take priority over this document.

## Intent

Add a second source so each profile has more eligible jobs to choose from. The last production run selected 5, 4 and 10 jobs for the three profiles against a cap of 10.

## Goals

- Read the We Work Remotely (WWR) Back-End and DevOps RSS feeds (SPEC §4), two requests a day.
- WWR jobs reach every enabled profile's gates and scoring.
- A job never appears twice because two sources list it.

## Non-goals

- Jobicy and RemoteOK.
- Scraping web pages.
- Closed-job detection.
- Full cross-source dedupe (keeping the richest copy, filling `also_on`): stays in PLAN milestone 4.

## Design

- **Adapter:** `sources/wwr.py`, behind the `Source` protocol, using `feedparser` and the shared HTTP client. `complete_feed` stays false.
- **Candidates:** WWR has no keyword search, so every WWR job is linked to every enabled profile. The role gates do the filtering.
- **Regions and remote:** the feed's `region` field drives the region gate. Every listing counts as remote.
- **Duplicates:** a job with the same normalized company and title as a Himalayas job, or as one already sent to that profile, is skipped for that profile.
- **Email:** the job shows "via We Work Remotely" and links to the original listing.
- **Tests:** made-up sample feeds in `tests/fixtures/wwr/`; no live calls.
- **Docs:** SPEC and PLAN change in the same pull request.

## Approaches considered

- **WWR first (chosen):** on 2026-12-22, 168 of 214 listings from the last 30 days were marked "Anywhere in the World".
- **Jobicy first:** the spec's filters returned 12 Asia-Pacific and 3 anywhere listings; without them the results were mostly US and Europe.
- **All three sources at once:** more to review, and two of them add little now.

## Left to the builder

- Splitting the feed's `Company: Title` heading.
- How the Himalayas-specific source wiring in `cli.py` becomes per-source.
