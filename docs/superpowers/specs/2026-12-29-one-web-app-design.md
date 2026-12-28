---
role: plan
status: done
created: 2026-12-29
last_updated: 2026-12-29
---

# One local web app

## Why

The tracker and Wingman are separate commands, servers and pages. The owner wants one app with tabs, and three more features will be added to it: "why this score", the feedback report in the page, and editing answers. Building the shell first means each is built once, in its final place.

## Goals

- One command, one server, one token, one page with tabs: Answer form, Match feedback, Jobs.
- Switching tabs keeps what was pasted, edited and filtered.
- Each tab does what its page does today.
- Adding a tab means adding files, not growing one large page.

## Not goals

- New features. "Why this score", the feedback report and answer editing each get their own design.
- A visual redesign, a framework, a build step or a new dependency.
- Hosting, accounts or remote access.

## Approaches

| Approach | Trade-off |
|---|---|
| One HTML file | Simplest move; already about 590 lines before new tabs |
| Parts per tab, joined by the server (picked) | Small files per tab; the server does a little assembly |
| Separate pages with links | Least change; switching reloads and loses pasted input and edits |

## Design

- **Command:** `job-digest web [--port 8765] [--answers PATH]`, and `make web`. `tracker`, `wingman-web`, `make tracker` and `make wingman` are removed.
- **Layout:** a side menu on the left holds the app name and the tabs; the active tab fills the rest. Chosen over top tabs, which leave tables wider, because it has room for more sections. Behaviour on narrow windows is the builder's call.
- **Page:** a shell (side menu, shared styles and script helpers) plus one part per tab. The server joins them into one HTML response, so the content security policy stays as it is. Parts cannot collide on names in the joined script.
- **Server:** one app checks the host and token once, then routes each API path to the Wingman or tracker code. Those stay separate modules: Wingman code gets no database access, and tracker code never reads answers. Each keeps its own lock, so a slow database does not stall answering.
- **Database:** opened, and its schema upgraded, the first time the Jobs tab is used, not at start. A missing or broken database, or a bad profile configuration, shows an error in the Jobs tab; the other tabs keep working.
- **First tab:** Answer form, so starting the app touches no database.
- **Profile pickers:** stay inside their tabs. The answers file and the configured profiles are different lists.
- **Unchanged:** listens on `127.0.0.1` only, refuses to run when `GITHUB_ACTIONS=true`, logs carry counts only.

## Documents to update in the same change

SPEC §2.1, §12 and §13; WINGMAN §1 and §5.1; SECURITY (local pages); ARCHITECTURE; HOWTO, including the warning about schema upgrades; CHANGELOG; and a DECISIONS entry that replaces the separate tracker page of 2026-12-28.

## Tests

The current server tests move to the combined app. New cases: routing, a database failure that leaves answering working, the database not opened before the Jobs tab is used, and every part present in the served page.

## Left to the builder

File and module names, how parts are joined and scoped, and error wording.
