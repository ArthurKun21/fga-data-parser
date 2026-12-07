from pathlib import Path
from typing import Any

import pytest

from fga_data_parser.game_data import COSTUME_FILE, load_costume_bases
from fga_data_parser.utils import write_data


def _write_costumes(game_data_dir: Path, rows: list[dict[str, Any]]) -> None:
    path = game_data_dir / COSTUME_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    write_data(path, rows)


def test_load_costume_bases_keeps_unset_costumes(tmp_path) -> None:
    _write_costumes(
        tmp_path,
        [
            {"svtId": 100100, "id": 11, "script": {"supportBaseLimitCount": 2}},
            {"svtId": 100100, "id": 12, "script": {}},
            {"svtId": 100100, "id": 13},
            # Ascension-form rows never reach mstSvtCostume, but guard the filter.
            {"svtId": 100100, "id": 1, "script": {}},
            {"svtId": 200100, "id": 11, "script": {"supportBaseLimitCount": 1}},
        ],
    )

    assert load_costume_bases(tmp_path) == {
        100100: {11: 2, 12: None, 13: None},
        200100: {11: 1},
    }


def test_load_costume_bases_missing_checkout_raises(tmp_path) -> None:
    with pytest.raises(FileNotFoundError, match="git clone"):
        load_costume_bases(tmp_path)


def test_load_costume_bases_rejects_non_integer_value(tmp_path) -> None:
    _write_costumes(
        tmp_path,
        [{"svtId": 100100, "id": 11, "script": {"supportBaseLimitCount": "2"}}],
    )

    with pytest.raises(ValueError, match="supportBaseLimitCount is not an int"):
        load_costume_bases(tmp_path)


def test_load_costume_bases_rejects_malformed_row(tmp_path) -> None:
    _write_costumes(tmp_path, [{"id": 11, "script": {}}])

    with pytest.raises(ValueError, match="svtId"):
        load_costume_bases(tmp_path)
