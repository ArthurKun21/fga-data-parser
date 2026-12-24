"""Resolve appearance evidence independently of skill and NP gates."""

import logging
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)

# Atlas uses limitCounts 0-4 for ascensions and 11+ for costume IDs.
COSTUME_ID_MIN = 11
_TITLE = re.compile(r"（第([一二三])再臨）\Z")  # noqa: RUF001
_STAGES = {1: (1,), 2: (2,), 3: (3, 4)}


@dataclass(frozen=True)
class Appearance:
    stages: tuple[int, ...]
    evidence: str


type Appearances = dict[tuple[int, int], Appearance]
type AppearanceMap = dict[tuple[int, int], list[int]]


def appearance_map(rows: Iterable[tuple[int, int, list[int]]]) -> AppearanceMap:
    """Validate every costume, including unclassified assets, before comparing exports."""
    result: AppearanceMap = {}
    for owner, asset, stages in rows:
        if (
            type(owner) is not int
            or owner <= 0
            or type(asset) is not int
            or asset <= 0
            or not isinstance(stages, list)
            or any(type(n) is not int or not 1 <= n <= 4 for n in stages)
            or stages != sorted(set(stages))
            or (owner, asset) in result
        ):
            raise ValueError(
                f"Invalid or duplicate appearance for servant {owner}, asset {asset}: {stages}"
            )
        result[owner, asset] = stages
    return {key: stages for key, stages in result.items() if stages}


def previous_appearance_map(servants: list[dict[str, Any]]) -> AppearanceMap:
    """Read just the comparison fields, without imposing today's full schema on old data."""
    if not isinstance(servants, list) or not servants:
        raise ValueError("Expected a nonempty servant_data.json list")
    rows = []
    owners: set[int] = set()
    has_costumes = None
    has_appearances = None
    for servant in servants:
        if not isinstance(servant, dict):
            raise ValueError("Invalid servant in servant_data.json")
        owner = servant.get("id")
        if type(owner) is not int or owner <= 0 or owner in owners:
            raise ValueError(f"Invalid or duplicate servant id in servant_data.json: {owner!r}")
        owners.add(owner)
        if has_costumes is None:
            has_costumes = "costumes" in servant
        elif has_costumes != ("costumes" in servant):
            raise ValueError("Partially missing costumes in servant_data.json")
        costumes = servant.get("costumes", [])
        if not isinstance(costumes, list):
            raise ValueError(f"Invalid costumes for servant {owner} in servant_data.json")
        for costume in costumes:
            if not isinstance(costume, dict):
                raise ValueError(f"Invalid costume for servant {owner} in servant_data.json")
            if has_appearances is None:
                has_appearances = "appearance_ascensions" in costume
            elif has_appearances != ("appearance_ascensions" in costume):
                raise ValueError("Partially missing appearance_ascensions in servant_data.json")
            rows.append(
                (owner, costume.get("battle_chara_id"), costume.get("appearance_ascensions", []))
            )
    result = appearance_map(rows)
    if not has_costumes or has_appearances is False:
        logger.info("Migrating servant_data.json from before costume appearance tracking")
    return result


def appearance_changes(
    previous: AppearanceMap, current: AppearanceMap
) -> Iterator[tuple[int, int, list[int], list[int]]]:
    for key in sorted(previous.keys() | current.keys()):
        before, after = previous.get(key, []), current.get(key, [])
        if before != after:
            yield *key, before, after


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
