"""Fetch and cache only the JP raw costume rows needed by the lore export."""

import logging
import re
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import httpx

from .costume import Appearances, resolve_appearances
from .pipeline import PLAYABLE_TYPES
from .utils import download_data, read_data, write_data

logger = logging.getLogger(__name__)
_URL = "https://api.atlasacademy.io/raw/JP/servant"
_PREFIX = "raw_costumes_jp_v1_"
type Record = dict[str, Any]


class _UnsupportedSearch(Exception):
    pass


def _check_search(response: httpx.Response) -> None:
    if response.status_code in {400, 404, 405, 422} or (
        response.status_code == 403 and b"More than 100 items found" in response.read()
    ):
        raise _UnsupportedSearch


def _fetch(directory: Path, url: str, *, search: bool = False) -> Any:
    with TemporaryDirectory(dir=directory) as tmp:
        path = download_data(
            Path(tmp) / "response", url, check_error=_check_search if search else None
        )
        try:
            return read_data(path)
        except ValueError as exc:
            raise ValueError(f"Invalid JSON from {url}: {exc}") from exc


def _owner(record: Record) -> int:
    if isinstance(record, dict) and isinstance(record.get("mstSvt"), dict):
        owner = record["mstSvt"].get("id")
        if type(owner) is int and owner > 0:
            return owner
    raise ValueError("Invalid raw servant: expected positive mstSvt.id")


def _bases(record: Record, owner: int, assets: dict[int, int]) -> dict[int, int | None]:
    if _owner(record) != owner or not isinstance(record.get("mstSvtCostume"), list):
        raise ValueError(f"Servant {owner}: incorrect owner or invalid mstSvtCostume")
    bases = {}
    for row in record["mstSvtCostume"]:
        if not isinstance(row, dict):
            raise ValueError(f"Servant {owner}: invalid costume row")
        cid = row.get("id")
        if type(cid) is not int or cid < 11:
            raise ValueError(f"Servant {owner}: invalid costume id {cid!r}")
        context = f"Servant {owner}, costume {cid}, asset {assets.get(cid)}"
        if type(row.get("svtId")) is not int or row["svtId"] != owner or cid in bases:
            raise ValueError(f"{context}: incorrect svtId or duplicate row")
        script = row.get("script", {})
        if not isinstance(script, dict):
            raise ValueError(f"{context}: invalid script")
        bases[cid] = script.get("supportBaseLimitCount")
    return bases


def _compact(record: Record) -> Record:
    return {
        "mstSvt": {"id": _owner(record)},
        "mstSvtCostume": [
            {key: row[key] for key in ("svtId", "id", "script") if key in row}
            for row in record["mstSvtCostume"]
        ],
    }


def _batch(records: list[Record], expected: set[int]) -> dict[int, Record]:
    if not isinstance(records, list):
        raise ValueError("Expected a raw servant search result list")
    found = {}
    for record in records:
        owner = _owner(record)
        if owner in expected:
            if owner in found:
                raise ValueError(f"Servant {owner}: duplicate search result")
            found[owner] = {"mstSvt": {"id": owner}, "mstSvtCostume": record.get("mstSvtCostume")}
    return found


def load_appearances(
    directory: Path, lore: list[Record], ids: dict[int, dict[int, int]], *, force: bool
) -> Appearances:
    groups = defaultdict(set)
    titles = {}
    for raw in lore:
        kind = raw.get("type")
        if kind not in PLAYABLE_TYPES:
            continue
        owner = raw["id"]
        if owner not in ids and not raw.get("extraAssets", {}).get("faces", {}).get("costume"):
            continue
        cls = raw.get("className")
        if (
            type(owner) is not int
            or owner <= 0
            or not isinstance(cls, str)
            or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", cls)
        ):
            raise ValueError(f"Invalid servant id or class: {owner!r}, {cls!r}")
        if owner in titles:
            raise ValueError(f"Servant {owner}: duplicate costume owner")
        groups[kind, cls].add(owner)
        costumes = (raw.get("profile") or {}).get("costume") or {}
        titles[owner] = {c["id"]: c.get("name", "") for c in costumes.values()}

    result: Appearances = {}
    # Keep only the small costume rows until every group has passed validation.
    # A late failure must leave the previous lore and its raw inputs in sync.
    pending: dict[Path, Record | list[Record]] = {}
    for (kind, cls), expected in sorted(groups.items()):
        path = directory / f"{_PREFIX}{kind}_{cls}.json"
        singles = {i: directory / f"{_PREFIX}svt_{i}.json" for i in expected}
        cached = not force and path.exists()
        if cached:
            records = _batch(read_data(path), expected)
        elif not force and all(p.exists() for p in singles.values()):
            records = {}
        else:
            url = f"{_URL}/search?type={kind}&className={cls}"
            try:
                records = _batch(_fetch(directory, url, search=True), expected)
            except _UnsupportedSearch:
                logger.info("Search unavailable for %s; fetching individual servants", url)
                records = {}

        for owner in sorted(expected):
            assets = ids.get(owner, {})
            record = records.get(owner)
            bases = _bases(record, owner, assets) if record else {}
            if not record or assets.keys() - bases.keys():
                single = singles[owner]
                reuse = not force and single.exists()
                if reuse:
                    record = read_data(single)
                    bases = _bases(record, owner, assets)
                if not reuse or assets.keys() - bases.keys():
                    record = _fetch(directory, f"{_URL}/{owner}")
                    bases = _bases(record, owner, assets)
                    record = _compact(record)
                    pending[single] = record
                cached = False
            records[owner] = record
            result.update(resolve_appearances(owner, assets, titles[owner], bases))
        if not cached:
            pending[path] = [_compact(records[i]) for i in sorted(expected)]
    with TemporaryDirectory(dir=directory) as tmp:
        for target, data in pending.items():
            write_data(Path(tmp) / target.name, data)
        for target in pending:
            (Path(tmp) / target.name).replace(target)
    return result
