"""Resolve appearance evidence independently of skill and NP gates."""

import re
from dataclasses import dataclass

# Atlas uses limitCounts 0-4 for ascensions and 11+ for costume IDs.
COSTUME_ID_MIN = 11
_TITLE = re.compile(r"（第([一二三])再臨）\Z")  # noqa: RUF001
_STAGES = {1: (1,), 2: (2,), 3: (3, 4)}


@dataclass(frozen=True)
class Appearance:
    stages: tuple[int, ...]
    evidence: str


type Appearances = dict[tuple[int, int], Appearance]


@dataclass(frozen=True)
class CostumeLore:
    """JP registrations, keyed by servant ID then the owner's small costume ID."""

    ids: dict[int, dict[int, int]]
    titles: dict[int, dict[int, str]]


def resolve_appearances(
    owner: int, assets: dict[int, int], titles: dict[int, str], bases: dict[int, int | None]
) -> Appearances:
    """All three inputs use this owner's small costume IDs."""
    result: Appearances = {}
    visiting: set[int] = set()

    def resolve(cid: int) -> Appearance:
        key = owner, assets[cid]
        if key in result:
            return result[key]
        context = f"Servant {owner}, costume {cid}, asset {assets[cid]}"
        if cid in visiting:
            raise ValueError(f"{context}: cyclic costume reference")
        if cid not in bases:
            raise ValueError(f"{context}: missing registered raw row")
        visiting.add(cid)
        name = titles.get(cid, "")
        if not isinstance(name, str):
            raise ValueError(f"{context}: invalid JP title")
        title = _TITLE.search(name)
        titled = _STAGES["一二三".index(title[1]) + 1] if title else ()
        base = bases[cid]
        if base is None:
            match = Appearance(titled, "title" if titled else "unclassified")
        elif type(base) is not int:
            raise ValueError(f"{context}: invalid supportBaseLimitCount {base!r}")
        elif base in _STAGES:
            match = Appearance(_STAGES[base], f"base {base}")
        elif base >= COSTUME_ID_MIN and base in assets:
            match = Appearance(resolve(base).stages, f"reference {base}")
        else:
            raise ValueError(f"{context}: unsupported base or broken reference {base}")
        if titled and match.stages != titled:
            raise ValueError(f"{context}: JP title contradicts base {base}")
        visiting.remove(cid)
        result[key] = match
        return match

    for cid in assets:
        resolve(cid)
    return result
