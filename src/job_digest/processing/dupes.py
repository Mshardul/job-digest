"""Report likely duplicate listings. Nothing here changes what is sent."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence

from job_digest.models.job import Job
from job_digest.processing.normalize import normalize_title

LEGAL_SUFFIXES = frozenset(
    "inc incorporated llc ltd limited gmbh corp corporation co pvt private "
    "plc pte ag ab sa sas srl bv oy".split()
)

Group = list[Job]
JobKey = tuple[str, str]


def _groups(jobs: Iterable[Job]) -> dict[JobKey, Group]:
    """Listings by the key the digest matches on."""
    groups: dict[JobKey, Group] = {}
    for job in jobs:
        key = job.company_normalized, normalize_title(job.title)
        if all(key):
            groups.setdefault(key, []).append(job)
    return groups


def _core(company: str) -> tuple[str, ...]:
    words = company.split()
    while words and words[-1] in LEGAL_SUFFIXES:
        words.pop()
    return tuple(words)


def _variants(left: tuple[str, ...], right: tuple[str, ...]) -> bool:
    short, long = sorted((left, right), key=len)
    return long[: len(short)] == short


def _similar(left: str, right: str) -> bool:
    """Whether two titles share at least 60% of their words."""
    a, b = set(left.split()), set(right.split())
    return 5 * len(a & b) >= 3 * len(a | b)


def _is_cross_source(jobs: Group) -> bool:
    return len({job.source for job in jobs}) > 1


def _order(jobs: Group) -> tuple[bool, str, str]:
    first = jobs[0]
    return not _is_cross_source(jobs), first.company_normalized, first.title.lower()


def find_exact(jobs: Iterable[Job]) -> list[Group]:
    """Listings with the same company and title, whatever their dates."""
    found = [group for group in _groups(jobs).values() if len(group) > 1]
    return sorted(found, key=_order)


def find_near(jobs: Iterable[Job]) -> list[tuple[Group, Group]]:
    """Pairs of groups the digest keeps apart that look like one job."""
    # Variants share a first word, so only those are compared.
    blocks: dict[str, list[tuple[tuple[str, ...], str, Group]]] = {}
    for (company, title), group in _groups(jobs).items():
        core = _core(company)
        if core:
            blocks.setdefault(core[0], []).append((core, title, group))
    found: list[tuple[Group, Group]] = []
    for block in blocks.values():
        for index, (core, title, group) in enumerate(block):
            for other_core, other_title, other in block[index + 1 :]:
                if _variants(core, other_core) and _similar(title, other_title):
                    found.append((group, other))
    return sorted(found, key=lambda pair: _order(pair[0] + pair[1]))


def _clean(text: str) -> str:
    # Source text must not break a line or send terminal codes.
    return "".join(c for c in " ".join(text.split()) if c.isprintable())


def _listings(jobs: Group) -> list[str]:
    lines = []
    for job in jobs:
        # An empty list can also mean the place was not understood.
        regions = ", ".join(job.regions) or "\u2013"
        lines.append(
            "  "
            + _clean(
                f"{job.company} | {job.title} | {job.source} | {regions} | "
                f"{job.posted_at:%Y-%m-%d} | {job.source_url}"
            )
        )
    return lines


def _head(jobs: Group) -> str:
    label = "cross-source" if _is_cross_source(jobs) else "same-source"
    return _clean(f"{jobs[0].company} | {jobs[0].title} | {label}")


def format_dupes(jobs: Sequence[Job]) -> list[str]:
    exact = find_exact(jobs)
    near = find_near(jobs)
    cross = sum(_is_cross_source(group) for group in exact)
    lines = [
        "Exact matches",
        "The digest sends one of each group posted within the maximum job age.",
    ]
    for group in exact:
        lines += [_head(group), *_listings(group)]
    lines += ["", "Near matches"]
    for left, right in near:
        lines += [_head(left + right), *_listings(left), "  vs", *_listings(right)]
    lines += [
        "",
        f"{len(jobs)} listings, {len(exact)} exact groups "
        f"({cross} cross-source), {len(near)} near pairs",
    ]
    return lines


def _share_region(jobs: Group) -> bool:
    return bool(set.intersection(*(set(job.regions) for job in jobs)))


def _most_repeated(exact: list[Group]) -> str:
    counts: Counter[str] = Counter()
    names: dict[str, str] = {}
    for group in exact:
        key = group[0].company_normalized
        counts[key] += len(group)
        names.setdefault(key, _clean(group[0].company))
    return ", ".join(f"{names[key]} ({n})" for key, n in counts.most_common(5))


def format_summary(jobs: Sequence[Job], days: int) -> list[str]:
    exact = find_exact(jobs)
    near = [left + right for left, right in find_near(jobs)]
    sources = len({job.source for job in jobs})
    lines = [
        f"{len(jobs)} listings from {sources} sources, last {days} days",
        "",
        f"{'Exact matches':<16}{'groups':>8}{'same region':>14}"
        f"{'different or unknown':>23}",
    ]
    for label, cross in (("cross-source", True), ("same-source", False)):
        groups = [group for group in exact if _is_cross_source(group) is cross]
        same = sum(_share_region(group) for group in groups)
        lines.append(f"  {label:<14}{len(groups):>8}{same:>14}{len(groups) - same:>23}")
    lines += ["", f"{'Near matches':<16}{'pairs':>8}"]
    for label, cross in (("cross-source", True), ("same-source", False)):
        count = sum(_is_cross_source(pair) is cross for pair in near)
        lines.append(f"  {label:<14}{count:>8}")
    if exact:
        lines += ["", f"Most repeated: {_most_repeated(exact)}"]
    return lines
