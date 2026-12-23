# Job Digest — High-Level Design

One-page-per-question diagrams of what Job Digest does, where data goes, and where the owner acts. This file shows the shape; the detail lives in [SPEC.md](SPEC.md) (what it does), [ARCHITECTURE.md](ARCHITECTURE.md) (how it is built) and [SECURITY.md](SECURITY.md) (privacy). **If a diagram disagrees with the spec, the spec wins.**

All diagrams are Mermaid, so GitHub renders them. They are neutral: no real profile, address or listing appears here.

**Legend.** Solid boxes and arrows are built. Dashed boxes and arrows are planned or not built yet. Status as of 2026-12-22; the table in §9 lists what is built.

Contents: [1 System context](#1-system-context) · [2 Daily run](#2-daily-run) · [3 Fetch and fan-out](#3-fetch-and-fan-out) · [4 Per-profile evaluation](#4-per-profile-evaluation) · [5 Data model](#5-data-model) · [6 Where you act](#6-where-you-act) · [7 Privacy boundary](#7-privacy-boundary) · [8 Wingman](#8-wingman) · [9 What is built](#9-what-is-built)

---

## 1. System context

Who and what talks to whom. Everything runs on free tiers (SPEC §2.1, ARCHITECTURE §1).

```mermaid
flowchart LR
    owner(["Owner"])

    subgraph gh["GitHub (public repository)"]
        repo["Code and docs"]
        actions["Actions: digest.yml<br/>daily cron 02:15 UTC"]
        secrets[("Secrets:<br/>credentials and profile")]
    end

    subgraph boards["Job boards (public feeds)"]
        him["Himalayas API"]
        wwr["We Work Remotely RSS"]
        other["Jobicy, RemoteOK"]
    end

    db[("Neon Postgres<br/>SQLite locally")]
    smtp["Gmail SMTP"]
    inbox(["Owner's inbox"])

    subgraph local["Owner's machine (private)"]
        files["profile.yaml, .env,<br/>private/, review/"]
        cli["job-digest CLI:<br/>dry-run, preview, review"]
    end

    owner -->|"forks, sets secrets"| gh
    repo --> actions
    secrets --> actions
    actions -->|"fetch"| him
    actions -->|"fetch"| wwr
    actions -.->|"planned"| other
    actions <-->|"store and read"| db
    actions -->|"one email per enabled profile"| smtp
    smtp --> inbox
    inbox -->|"reads digest, applies"| owner
    owner -->|"edits and tunes"| files
    files --> cli
    cli <-->|"same database"| db

    classDef planned stroke-dasharray: 5 5,color:#666
    class other planned
```

## 2. Daily run

What one scheduled run does, in order (SPEC §3). A source or profile failing does not stop the others; the run still exits non-zero so GitHub flags it.

```mermaid
sequenceDiagram
    autonumber
    participant Cron as GitHub Actions
    participant CLI as job-digest run
    participant Src as Sources
    participant DB as Database
    participant Mail as SMTP

    Cron->>CLI: validate-profile, then run
    CLI->>CLI: check env vars, load profiles, keep enabled ones
    CLI->>DB: migrate to the latest schema
    loop each distinct query
        CLI->>Src: fetch pages, one query at a time with a delay
        Src-->>CLI: listings
        CLI->>DB: store the page, link jobs to profiles
    end
    loop each enabled profile
        CLI->>DB: load candidates and earlier evaluations
        CLI->>CLI: gates, score, select the top 10
        CLI->>Mail: send one email
        Mail-->>CLI: accepted
        CLI->>DB: record sent history
    end
    CLI->>DB: record the run summary and funnel
    CLI-->>Cron: exit code, non-zero if anything failed
```

## 3. Fetch and fan-out

Fetch each distinct query once, evaluate once per profile (AGENTS rule 9, SPEC §4.0). A job found by two profiles' queries is a candidate for both.

```mermaid
flowchart TD
    p1["Profile A:<br/>role titles, top skills"] --> qa["Query list A"]
    p2["Profile B:<br/>role titles, top skills"] --> qb["Query list B"]
    common["Common queries"] --> qa
    common --> qb
    qa --> merge["Distinct queries,<br/>case-insensitive"]
    qb --> merge
    merge -->|"each query fetched once"| fetch["Himalayas search pages"]
    wwr["WWR feeds:<br/>no search, every job is a candidate"] --> jobs
    fetch --> jobs[("jobs table")]
    jobs -->|"profile_job_matches rows:<br/>which profile's query found it"| link["Links per profile"]
    link --> evA["Evaluate for profile A"]
    link --> evB["Evaluate for profile B"]
```

## 4. Per-profile evaluation

Gates, then score, then selection, independently for each enabled profile (SPEC §6 to §8). The first failing gate stores its name as the exclusion reason.

```mermaid
flowchart TD
    cand["Candidates:<br/>linked jobs posted in the last 30 days"] --> g0

    subgraph gates["Hard gates, in order"]
        g0["remote"]:::planned --> g1["region eligible or unknown"]
        g1 --> g2["title matches a role tier"]
        g2 --> g3["no excluded role, level<br/>or title language"]
        g3 --> g4["posted within max_age_days"]
        g4 --> g5["not closed"]:::planned
        g5 --> g6["never sent to this profile"]
    end

    g0 & g1 & g2 & g3 & g4 & g5 & g6 -.->|"first failure"| excl["status excluded,<br/>exclusion_reason stored"]

    g6 -->|"all pass"| score["Score: role fit up to 40 +<br/>skills fit up to 40 = fit"]
    score --> minfit{"fit at least min_fit?"}
    minfit -->|"no"| notsent["status eligible_not_sent"]
    minfit -->|"yes"| select["Recent bucket first,<br/>then older jobs if fewer than 10"]
    select --> top["Sort by score, newer wins ties,<br/>take the top 10"]
    top --> email["Render and send one email"]
    email --> sent["status sent,<br/>sent_history written after SMTP accepts"]

    classDef planned stroke-dasharray: 5 5,color:#666
```

`fit` (role, skills, minus the other-language penalty) decides whether a job qualifies; `score` is `fit` plus completeness and ranks the qualifying jobs (SPEC §7). The remote gate waits until a source can return non-remote jobs; the closed gate waits for `complete_feed` sources.

## 5. Data model

Five tables (SPEC §10). The per-profile tables share the key `(user_id, profile_id, job_id)`, so the same job can be sent to two profiles. Only key and headline columns are shown.

```mermaid
erDiagram
    jobs {
        int id PK
        text source
        text source_job_id
        text apply_url
        text title
        text company
        json regions
        datetime posted_at
        text description
    }
    profile_job_matches {
        text user_id PK
        text profile_id PK
        int job_id PK
        int profile_version
        text job_fingerprint
        datetime evaluated_at
    }
    job_evaluations {
        text user_id PK
        text profile_id PK
        int job_id PK
        text status
        int fit
        int score
        json score_breakdown
        text exclusion_reason
    }
    sent_history {
        text user_id PK
        text profile_id PK
        int job_id PK
        datetime sent_at
        int run_id
    }
    runs {
        int id PK
        datetime started_at
        text outcome
        json source_stats
        json funnel
    }

    jobs ||--o{ profile_job_matches : "found by a profile's search"
    jobs ||--o{ job_evaluations : "scored per profile"
    jobs ||--o{ sent_history : "sent per profile"
    runs ||--o{ sent_history : "sent during"
```

Statuses in `job_evaluations`: `sent`, `eligible_not_sent`, `excluded`, `closed`. A stored evaluation is reused when the profile version and the job fingerprint are unchanged.

## 6. Where you act

The owner's touchpoints, in the order they come up. Everything else is automatic.

```mermaid
flowchart TD
    subgraph once["Once"]
        s1["Fork the repo, create a Neon database,<br/>set up Gmail app password"]
        s2["Write profile.yaml and .env,<br/>run make validate"]
        s3["Add GitHub secrets,<br/>enable workflows, run digest once"]
        s1 --> s2 --> s3
    end

    subgraph tune["Tuning loop (before and after going live)"]
        t1["make dry-run:<br/>see each profile's would-be email"]
        t2["make review:<br/>review/profile.csv with a verdict column"]
        t3["Edit weights, min_fit, roles,<br/>bump profile_version,<br/>update the secret"]
        t1 --> t2 --> t3 --> t1
    end

    subgraph daily["Every day"]
        d1["Read the email for each profile"]
        d2["Open an apply link"]
        d3["Answer the form and submit yourself"]
        d1 --> d2 --> d3
    end

    s3 --> t1
    t3 -->|"enable profiles one at a time"| d1
    d2 -.->|"wingman skill<br/>matches your prepared answers"| d3

    classDef planned stroke-dasharray: 5 5,color:#666
```

Never automated: profile edits, enabling a profile, submitting an application.

## 7. Privacy boundary

The repository and workflow logs are public. Everything personal stays on the private side (SECURITY.md §1 and §2).

```mermaid
flowchart LR
    subgraph pub["Public"]
        code["Code, docs, tests,<br/>sanitized fixtures"]
        examples["Example files:<br/>.env.example, profile.example.yaml,<br/>private.example/"]
        logs["Workflow logs:<br/>counts only"]
    end

    subgraph priv["Private"]
        sec[("GitHub Secrets:<br/>credentials, profile")]
        loc["Local files:<br/>.env, profile.yaml,<br/>private/, review/*.csv"]
        dbp[("Database:<br/>jobs, scores, sent history")]
        inb["Email inbox"]
    end

    guard1{{"pre-commit hook:<br/>blocks private paths"}}
    guard2{{"log masking filter,<br/>content commands refuse in Actions"}}

    loc --> guard1 -->|"blocked from commits"| pub
    sec --> actions["digest.yml run"]
    actions --> dbp
    actions --> inb
    actions --> guard2 --> logs
```

## 8. Wingman

Step 1 of Wingman (SPEC §14). It is separate from the daily run: it never runs in Actions and never touches the database. Later steps are dashed.

```mermaid
flowchart TD
    form["Application form<br/>(owner opens it)"] -->|"owner copies the questions,<br/>one per line"| cmd["job-digest answer<br/>plain text matching, no AI"]
    answers[("private/answers.yaml")] --> cmd
    cmd -->|"MATCH"| out["Answer and matched wording<br/>shown for the owner to copy"]
    cmd -->|"UNSURE or NO MATCH"| unm[("private/unmatched.yaml<br/>wording only")]
    unm -->|"owner answers by hand,<br/>later adds to the handbook"| answers
    out --> submit(["Owner submits"])
    form -.->|"optional: paste or screenshot"| skill["wingman skill<br/>matches by meaning, uses Claude"]
    answers <-.-> skill
    skill -.-> out

    subgraph collect["Question collector (once per source)"]
        url["Owner gives a form URL"] --> guards{{"Guards:<br/>allowlist, robots.txt,<br/>final URL, jitter,<br/>never in Actions, never Himalayas"}}
        guards -->|"labels and field types only"| qs[("private/questions/source.yaml")]
    end
    qs -->|"owner writes answers"| answers

    skill -.-> fill["Later: Wingman fills the form,<br/>stops at blockers, owner submits"]:::planned
    skill -.-> s2["Step 2: tailored text per job"]:::planned
    skill -.-> s3["Step 3: track applications"]:::planned
    skill -.-> s4["Step 4: choose which jobs to apply to"]:::planned

    classDef planned stroke-dasharray: 5 5,color:#666
```

The collector has no source adapter yet, so its allowlist is empty and it refuses every site until the first adapter passes the terms check (ARCHITECTURE §3.3).

## 9. What is built

| Area | Built | Planned |
|---|---|---|
| Sources | Himalayas, We Work Remotely | Jobicy, RemoteOK |
| Gates | region, role, excluded role, level and title language, too old, already sent | remote, closed |
| Scoring | role fit, skills fit, completeness, other-language penalty | |
| Storage | five tables on SQLite and Postgres, Alembic migrations | retention (strip old descriptions), closed-job detection |
| Delivery | SMTP, compact email per profile | operator alerts, Resend, Outlook |
| Workflows | `ci.yml`, `digest.yml` | `keepalive.yml`, `codeql.yml` |
| Wingman | answers model and example file, `job-digest answer` matcher, optional skill, collector driver and guards | first source adapter, steps 2 to 4, form filling and its humanizer module |

Update this table and the dashed parts of the diagrams when a planned item lands.
