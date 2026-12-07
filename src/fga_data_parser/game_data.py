"""Read the game-data checkout for data the Atlas exports do not expose.

The JP master data keeps the costume -> ascension binding in
``mstSvtCostume.script.supportBaseLimitCount``. Atlas' nice and basic exports
drop the ``script`` object, so the parser reads the file from the upstream
``atlasacademy/fgo-game-data`` checkout (see docs/fga_data_parser.md).
"""

import logging
from pathlib import Path
from typing import Any

from .servant import COSTUME_ID_MIN
from .utils import read_data

logger = logging.getLogger(__name__)

COSTUME_FILE = Path("master") / "mstSvtCostume.json"

CLONE_HINT = (
    "git clone --depth 1 --branch JP --filter=blob:none --sparse "
    "https://git.atlasacademy.io/atlasacademy/fgo-game-data.git fgo-game-data "
    "&& git -C fgo-game-data sparse-checkout set --no-cone /master/mstSvtCostume.json"
)


def load_costume_bases(game_data_dir: Path) -> dict[int, dict[int, int | None]]:
    """Map servant id -> costume id -> raw support base limit count.

    Every costume id is kept, including those without a value, so a chain can
    tell "costume without an ascension" apart from "not a costume".

    Args:
        game_data_dir: Path to the JP branch checkout of fgo-game-data.

    Returns:
        The raw values, keyed by servant id and costume id; None = unset.

    Raises:
        FileNotFoundError: The checkout or the costume file is missing.
        ValueError: A row is malformed.
    """
    path = game_data_dir / COSTUME_FILE
    if not path.exists():
        msg = f"{path} not found; clone the game data with:\n  {CLONE_HINT}"
        raise FileNotFoundError(msg)

    bases: dict[int, dict[int, int | None]] = {}
    for raw in read_data(path):
        svt_id = _required_int(raw, "svtId")
        costume_id = _required_int(raw, "id")
        if costume_id < COSTUME_ID_MIN:
            continue

        script = raw.get("script") or {}
        if not isinstance(script, dict):
            raise ValueError(f"Costume {svt_id}-{costume_id}: script is not an object")
        value = script.get("supportBaseLimitCount")
        if value is not None and not isinstance(value, int):
            raise ValueError(
                f"Costume {svt_id}-{costume_id}: supportBaseLimitCount is not an int: {value!r}"
            )
        bases.setdefault(svt_id, {})[costume_id] = value
    return bases


def _required_int(raw: dict[str, Any], key: str) -> int:
    value = raw.get(key)
    if not isinstance(value, int):
        raise ValueError(f"Costume row has no integer {key}: {raw!r}")
    return value
