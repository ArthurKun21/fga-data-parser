"""Compare JP costume associations before committing or publishing the data."""

import json
import logging
import sys
from pathlib import Path

FIELD = "appearance_ascensions"


def mappings(path: Path, *, allow_legacy: bool = False) -> dict[tuple[int, int], list[int]]:
    servants = json.loads(path.read_bytes())
    rows = [(s["id"], c) for s in servants for c in s["costumes"]]
    if allow_legacy and not any(FIELD in c for _, c in rows):
        logging.info("Previous export predates appearance_ascensions")
        return {}
    result = {}
    for owner, costume in rows:
        key = owner, costume["battle_chara_id"]
        stages = costume[FIELD]
        if (
            not isinstance(stages, list)
            or any(type(n) is not int or not 1 <= n <= 4 for n in stages)
            or stages != sorted(set(stages))
            or key in result
        ):
            raise ValueError(f"Invalid or duplicate appearance for {key}: {stages}")
        result[key] = stages
    return {key: stages for key, stages in result.items() if stages}


def main(previous: Path, current: Path) -> int:
    old = mappings(previous, allow_legacy=True)
    new = mappings(current)
    failed = False
    for key in sorted(old.keys() | new.keys()):
        before, after = old.get(key, []), new.get(key, [])
        if before != after:
            change = "added" if not before else "changed" if after else "removed"
            logging.log(
                logging.ERROR if before else logging.INFO,
                "%s servant %d asset %d: %s -> %s",
                change,
                *key,
                before,
                after,
            )
            failed |= bool(before)
    if failed:
        logging.error("Review lost or changed costume associations before publication")
    return int(failed)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2])))
