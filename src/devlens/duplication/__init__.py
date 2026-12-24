"""Duplicated code: exact copies and copies with renamed identifiers (Day 10).

Two pieces of code are copies when their tokens match one by one and their names match under a
consistent renaming (D-078): ``user`` may become ``pet``, but then everywhere in the copy.
Literals must be equal. This is a *parameterized match* (B. S. Baker, 1995): every name is
replaced by the distance to its previous occurrence inside the piece, or by "new", and two
pieces match exactly when these encodings are equal.

How the copies are found:

1. a rolling hash gives every window of ``min_tokens`` tokens its encoding, in linear time;
   windows with equal hashes are the seeds. Most windows are unique: two bitmaps find the
   hashes seen more than once before any position is kept, so memory follows the seeds, not
   the size of the repository;
2. a seed is extended in both directions for as long as *all* its occurrences keep matching,
   checked token by token, so names far apart must be consistent too;
3. a piece copied in several places is one group with every location (D-081). Groups are
   reported from the largest; one that adds nothing new, because its locations are already
   reported in larger ones, is dropped.

Everything is deterministic: the same files always give the same groups.
"""

from __future__ import annotations

from array import array
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from devlens.code.tokens import TokenStream
from devlens.report import (
    Clone,
    Duplication,
    DuplicationThresholds,
    Finding,
    Location,
    Severity,
)

#: Rolling hash: a Mersenne prime makes an accidental collision (about 1 in 10^18 per pair)
#: irrelevant; the base is any large constant, fixed so that results never change.
_MODULUS = (1 << 61) - 1
_BASE = 1_000_003_000_017
#: No window starts at this position (hashes are below ``_MODULUS``).
_NO_WINDOW = 1 << 63
#: Locations named in the message of a finding; ``related`` lists them all.
_NAMED = 3


def analyze_duplication(
    groups: Sequence[Mapping[str, TokenStream]],
    thresholds: DuplicationThresholds | None = None,
) -> tuple[Duplication, list[Finding]]:
    """Find the copies in each group of files; a group holds the files of one language family,
    by path (JavaScript is compared with TypeScript, never with Ruby)."""
    thresholds = thresholds or DuplicationThresholds()
    clones: list[Clone] = []
    compared = duplicated = 0
    for files in groups:
        corpus = _Corpus(files)
        found, lines = corpus.clones(thresholds.min_tokens, thresholds.min_lines)
        clones += found
        compared += corpus.lines
        duplicated += lines
    clones.sort(key=_rank)
    result = Duplication(
        compared_lines=compared,
        duplicated_lines=duplicated,
        ratio=round(duplicated / compared, 4) if compared else 0.0,
        clones=clones,
    )
    return result, [_finding(clone, thresholds.medium) for clone in clones]


def _rank(clone: Clone) -> tuple[int, int, str, int]:
    first = clone.locations[0]
    return (-clone.lines, -clone.tokens, first.path, first.line or 0)


def _finding(clone: Clone, medium: int) -> Finding:
    first, *others = clone.locations
    places = ", ".join(f"{at.path}:{at.line}" for at in others[:_NAMED])
    if len(others) > _NAMED:
        places += f" and {len(others) - _NAMED} more"
    renamed = " with renamed identifiers" if clone.renamed else ""
    return Finding(
        rule_id="duplication.clone",
        severity=Severity.MEDIUM if clone.lines >= medium else Severity.LOW,
        message=(
            f"{clone.lines} lines at {first.path}:{first.line} are repeated{renamed} at {places}"
        ),
        location=first,
        related=others,
    )


@dataclass(frozen=True)
class _Group:
    """Pieces of ``length`` tokens starting at each of ``starts`` (positions in the corpus)."""

    starts: tuple[int, ...]
    length: int


class _Corpus:
    """The tokens of several files, one after the other, addressed by one position.

    Arrays, not lists: a large repository has millions of tokens."""

    def __init__(self, files: Mapping[str, TokenStream]) -> None:
        self._paths: list[str] = []
        #: The file each token belongs to, as an index of ``_paths``.
        self._file = array("i")
        self._line = array("i")
        self._end_line = array("i")
        #: A number per distinct text.
        self._text = array("i")
        #: For names, how many tokens back (and ahead) the same name appears in the file; 0
        #: when it does not, and always 0 for the other tokens.
        self._back = array("i")
        self._ahead = array("i")
        self._is_name = bytearray()
        #: Where each file starts and ends.
        self._bounds: list[tuple[int, int]] = []
        #: Lines holding at least one token.
        self.lines = 0

        ids: dict[bytes, int] = {}
        for path in sorted(files):
            stream = files[path]
            start = len(self._text)
            self._paths.append(path)
            self._text.extend(ids.setdefault(text, len(ids)) for text in stream.texts)
            self._is_name += stream.names
            self._line += stream.lines
            self._end_line += stream.end_lines
            self._file += array("i", [len(self._bounds)]) * len(stream)
            self._back += array("i", [0]) * len(stream)
            self._ahead += array("i", [0]) * len(stream)
            last: dict[int, int] = {}
            for at in range(start, len(self._text)):
                if self._is_name[at]:
                    before = last.get(self._text[at])
                    if before is not None:
                        self._back[at] = self._ahead[before] = at - before
                    last[self._text[at]] = at
            self._bounds.append((start, len(self._text)))
            self.lines += len(self._token_lines(start, len(self._text)))

    def _token_lines(self, start: int, end: int) -> set[int]:
        lines: set[int] = set()
        for at in range(start, end):
            lines.update(range(self._line[at], self._end_line[at] + 1))
        return lines

    # Seeds --------------------------------------------------------------------------------------

    def _seeds(self, window: int) -> tuple[dict[int, list[int]], dict[int, int]]:
        """The positions whose window appears more than once, by hash, and the hash of each."""
        # Names and other tokens never share a code: names are even, the others odd. A name new
        # to the window is 2.
        code = array(
            "q",
            (
                2 * self._back[at] + 2 if self._is_name[at] else 2 * self._text[at] + 3
                for at in range(len(self._text))
            ),
        )
        powers = [1] * window
        for exponent in range(1, window):
            powers[exponent] = powers[exponent - 1] * _BASE % _MODULUS
        top = powers[window - 1]
        # First pass: the hash of every window, and which hashes come back. A bitmap slot is
        # shared by several hashes, so "twice" may be wrong, never "once": the second pass
        # still checks.
        hashes = array("Q", [_NO_WINDOW]) * len(code)
        size = 1 << max(16, (8 * len(code)).bit_length())
        mask = size - 1
        once = bytearray(size >> 3)
        twice = bytearray(size >> 3)
        for start, end in self._bounds:
            if end - start < window:
                continue
            value = 0
            for at in range(start, start + window):
                value = (value * _BASE + code[at]) % _MODULUS
            for at in range(start, end - window + 1):
                if at > start:
                    # The token leaving the window; when it is a name used again inside it,
                    # that next use becomes the first one, "new".
                    gone = at - 1
                    value -= (2 if self._is_name[gone] else code[gone]) * top
                    ahead = self._ahead[gone]
                    if ahead and ahead < window:
                        value -= 2 * ahead * powers[window - 1 - ahead]
                    entering = at + window - 1
                    incoming = 2 if self._back[entering] >= window else code[entering]
                    value = (value * _BASE + incoming) % _MODULUS
                hashes[at] = value
                slot = value & mask
                byte, bit = slot >> 3, 1 << (slot & 7)
                if once[byte] & bit:
                    twice[byte] |= bit
                else:
                    once[byte] |= bit
        del code, once
        # Second pass: keep the positions of the hashes that may repeat.
        found: dict[int, list[int]] = defaultdict(list)
        for at, value in enumerate(hashes):
            if value != _NO_WINDOW:
                slot = value & mask
                if twice[slot >> 3] >> (slot & 7) & 1:
                    found[value].append(at)
        seeds = {value: places for value, places in found.items() if len(places) > 1}
        return seeds, {at: value for value, places in seeds.items() for at in places}

    # Extension ----------------------------------------------------------------------------------

    def _extend(self, places: list[int], window: int) -> _Group:
        """Grow a seed while every occurrence keeps matching the first one."""
        first = places[0]
        others = places[1:]
        length = window
        room = min(self._bounds[self._file[at]][1] - at for at in places)
        while length < room and self._same_after(first, others, length):
            length += 1
        before = 0
        room = min(at - self._bounds[self._file[at]][0] for at in places)
        while before < room and self._same_before(first, others, before + 1, length + before):
            before += 1
        return _Group(starts=tuple(at - before for at in places), length=length + before)

    def _same_after(self, first: int, others: list[int], length: int) -> bool:
        """Whether the token right after pieces of ``length`` tokens matches everywhere."""
        at = first + length
        if not self._is_name[at]:
            text = self._text[at]
            return all(
                self._text[o + length] == text and not self._is_name[o + length] for o in others
            )
        back = self._back[at] if self._back[at] <= length else 0
        for other in others:
            position = other + length
            if not self._is_name[position]:
                return False
            distance = self._back[position]
            if (distance if distance <= length else 0) != back:
                return False
        return True

    def _same_before(self, first: int, others: list[int], step: int, length: int) -> bool:
        """The same, for the token ``step`` places before the seeds; ``length`` is what the
        pieces measure without it."""
        at = first - step
        if not self._is_name[at]:
            text = self._text[at]
            return all(self._text[o - step] == text and not self._is_name[o - step] for o in others)
        ahead = self._ahead[at] if self._ahead[at] <= length else 0
        for other in others:
            position = other - step
            if not self._is_name[position]:
                return False
            distance = self._ahead[position]
            if (distance if distance <= length else 0) != ahead:
                return False
        return True

    # Groups -------------------------------------------------------------------------------------

    def clones(self, min_tokens: int, min_lines: int) -> tuple[list[Clone], int]:
        """The groups worth reporting, and how many lines they cover."""
        seeds, value_at = self._seeds(min_tokens)
        done: set[int] = set()
        candidates: list[_Group] = []
        for at in sorted(value_at):
            value = value_at[at]
            if value in done:
                continue
            places = seeds[value]
            group = self._extend(places, min_tokens)
            # Every seed inside the group with the same number of occurrences would grow into
            # this very group.
            start = group.starts[0]
            for inside in range(start, start + group.length - min_tokens + 1):
                other = value_at.get(inside)
                if other is not None and len(seeds[other]) == len(places):
                    done.add(other)
            done.add(value)
            kept = self._separate(group, min_lines)
            if len(kept.starts) > 1:
                candidates.append(kept)
        candidates.sort(key=lambda g: (-self._height(g), -g.length, g.starts))
        return self._select(candidates)

    def _span(self, start: int, length: int) -> tuple[int, int]:
        return self._line[start], self._end_line[start + length - 1]

    def _height(self, group: _Group) -> int:
        """Lines of the longest copy (copies may be laid out differently)."""
        spans = (self._span(at, group.length) for at in group.starts)
        return max(end - start + 1 for start, end in spans)

    def _separate(self, group: _Group, min_lines: int) -> _Group:
        """Drop the copies that are too short and those overlapping the previous one: in a
        repetitive list, a piece matches itself moved by one item."""
        kept: list[int] = []
        free = 0
        for start in sorted(group.starts):
            first, last = self._span(start, group.length)
            if start >= free and last - first + 1 >= min_lines:
                kept.append(start)
                free = start + group.length
        return _Group(starts=tuple(kept), length=group.length)

    def _select(self, candidates: list[_Group]) -> tuple[list[Clone], int]:
        covered: dict[int, set[int]] = defaultdict(set)
        clones = []
        for group in candidates:
            pieces = [
                (self._file[at], self._token_lines(at, at + group.length)) for at in group.starts
            ]
            if all(2 * len(lines & covered[file]) >= len(lines) for file, lines in pieces):
                continue  # Already reported, mostly, in larger groups.
            for file, lines in pieces:
                covered[file] |= lines
            clones.append(self._clone(group))
        return clones, sum(len(lines) for lines in covered.values())

    def _clone(self, group: _Group) -> Clone:
        first = group.starts[0]
        text = self._text[first : first + group.length]
        locations = []
        for at in group.starts:
            line, end_line = self._span(at, group.length)
            path = self._paths[self._file[at]]
            locations.append(Location(path=path, line=line, end_line=end_line))
        return Clone(
            lines=self._height(group),
            tokens=group.length,
            renamed=any(self._text[at : at + group.length] != text for at in group.starts[1:]),
            locations=locations,
        )


__all__ = ["analyze_duplication"]
