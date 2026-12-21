"""Git history (Day 12): how often each file changes, who changes it, and the hotspots.

Only commits that are not merges count (D-091), and the ones of bots are counted apart (D-095).
Nothing is read but commit dates, authors and the names of the files each commit changed: a
partial fetch without the old contents is enough (D-090).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime

from devlens.ingest.git import Commit, HistoryLog
from devlens.report import (
    AuthorShare,
    FileEntry,
    FileHistory,
    Finding,
    History,
    Hotspot,
    HotspotLimits,
    HotspotThresholds,
    Location,
    Severity,
)

#: Authors listed for one file; ``authors`` says how many there are.
TOP_AUTHORS = 3
_BOT = "[bot]"
_MAX_NAME = 80


@dataclass
class _Activity:
    commits: int = 0
    last: int = 0
    authors: Counter[int] = field(default_factory=Counter)


def analyze_history(
    log: HistoryLog, files: Sequence[FileEntry], thresholds: HotspotThresholds
) -> tuple[History, list[Finding]]:
    """The activity of the files that exist today, and the ones that change a lot and are
    complex (D-092)."""
    commits = [c for c in log.commits if not _is_bot(c)]
    people = _people(commits)
    activity = _activity(commits, people.ids, {entry.path for entry in files})
    hotspots = _hotspots(files, activity)
    history = History(
        status=log.status,
        problem=log.problem,
        since=_date(log.since) if log.since is not None else None,
        until=_date(log.until) if log.until is not None else None,
        commits=len(commits),
        bot_commits=len(log.commits) - len(commits),
        authors=len(people.names),
        files=[_file(path, found, people.names) for path, found in sorted(activity.items())],
        hotspots=hotspots,
    )
    return history, _findings(hotspots, files, thresholds)


def _is_bot(commit: Commit) -> bool:
    return _BOT in commit.author.lower() or _BOT in commit.email.lower()


def _date(timestamp: int) -> datetime:
    return datetime.fromtimestamp(timestamp, UTC)


# --------------------------------------------------------------------------------- authors


@dataclass(frozen=True)
class _People:
    #: Person of every (name, email) pair seen.
    ids: dict[tuple[str, str], int]
    names: dict[int, str]


def _people(commits: Iterable[Commit]) -> _People:
    """Who is who: commits with the same e-mail or the same name come from one person (D-093).

    People change e-mail (work, home, GitHub's ``noreply``) and the way they write their name;
    the most used name is the one shown."""
    used = Counter((c.author, c.email) for c in commits)
    parent: dict[str, str] = {}

    def find(key: str) -> str:
        parent.setdefault(key, key)
        while parent[key] != key:
            parent[key] = parent[parent[key]]
            key = parent[key]
        return key

    for name, email in used:
        # Something is always there: an empty name or e-mail joins nobody.
        keys = [f"{kind}:{v.strip().casefold()}" for kind, v in (("n", name), ("e", email)) if v]
        first = find(keys[0]) if keys else find("nobody")
        for key in keys[1:]:
            parent[find(key)] = first

    groups: dict[str, Counter[tuple[str, str]]] = defaultdict(Counter)
    for (name, email), count in used.items():
        key = f"n:{name.strip().casefold()}" if name else f"e:{email.strip().casefold()}"
        groups[find(key if name or email else "nobody")][(name, email)] += count

    ids: dict[tuple[str, str], int] = {}
    names: dict[int, str] = {}
    for number, group in enumerate(sorted(groups.values(), key=lambda g: min(g))):
        shown: Counter[str] = Counter()
        for (name, email), count in group.items():
            ids[(name, email)] = number
            shown[_public_name(name)] += count
        names[number] = min(shown, key=lambda n: (-shown[n], n))
    return _People(ids, names)


def _public_name(name: str) -> str:
    """The name without an e-mail address in it: reports never show one (D-093)."""
    text = "".join(c for c in name if c.isprintable())
    words = [w.strip("<>()").partition("@")[0] for w in text.split()]
    return " ".join(w for w in words if w)[:_MAX_NAME] or "unknown"


# --------------------------------------------------------------------------------- changes


def _activity(
    commits: Iterable[Commit], people: dict[tuple[str, str], int], existing: set[str]
) -> dict[str, _Activity]:
    """The changes of every file that exists today, newest commit first, so a renamed file keeps
    the history it had under its old name. A pure rename is not a change of the file."""
    activity: dict[str, _Activity] = defaultdict(_Activity)
    today: dict[str, str] = {}  # old path -> path today
    for commit in commits:
        touched = {today.get(path, path) for path in commit.changed}
        for path in touched & existing:
            found = activity[path]
            found.commits += 1
            found.last = max(found.last, commit.timestamp)
            found.authors[people[(commit.author, commit.email)]] += 1
        # Before this commit the file had its old name, and the new name was not this file.
        moves = {old: today.get(new, new) for old, new in commit.renamed}
        for _old, new in commit.renamed:
            today.pop(new, None)
        today.update(moves)
    return dict(activity)


def _file(path: str, found: _Activity, names: dict[int, str]) -> FileHistory:
    ranked = sorted(found.authors.items(), key=lambda item: (-item[1], names[item[0]]))
    return FileHistory(
        path=path,
        commits=found.commits,
        last_change=_date(found.last),
        authors=len(ranked),
        top_authors=[
            AuthorShare(name=names[person], commits=n, share=round(n / found.commits, 4))
            for person, n in ranked[:TOP_AUTHORS]
        ],
    )


# -------------------------------------------------------------------------------- hotspots


def _hotspots(files: Sequence[FileEntry], activity: dict[str, _Activity]) -> list[Hotspot]:
    spots = []
    for entry in files:
        found = activity.get(entry.path)
        complexity = max((f.complexity for f in entry.functions or []), default=0)
        if found and complexity:
            spots.append(
                Hotspot(
                    path=entry.path,
                    commits=found.commits,
                    max_complexity=complexity,
                    score=found.commits * complexity,
                )
            )
    return sorted(spots, key=lambda s: (-s.score, -s.commits, s.path))


def _findings(
    hotspots: Sequence[Hotspot], files: Sequence[FileEntry], thresholds: HotspotThresholds
) -> list[Finding]:
    functions = {entry.path: entry.functions or [] for entry in files}
    findings = []
    for spot in hotspots:
        if _above(spot, thresholds.medium):
            severity = Severity.MEDIUM
        elif _above(spot, thresholds.low):
            severity = Severity.LOW
        else:
            continue
        worst = max(functions[spot.path], key=lambda f: (f.complexity, -f.line))
        findings.append(
            Finding(
                rule_id="history.hotspot",
                severity=severity,
                message=(
                    f"{spot.path} changes often and is complex: {spot.commits} commits, and "
                    f"{worst.name} has a complexity of {worst.complexity}"
                ),
                location=Location(path=spot.path, line=worst.line, end_line=worst.end_line),
            )
        )
    return findings


def _above(spot: Hotspot, limits: HotspotLimits) -> bool:
    return spot.commits >= limits.commits and spot.max_complexity > limits.complexity


__all__ = ["analyze_history"]
