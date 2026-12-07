import json
from pathlib import Path
from typing import Any

import orjson
from test_pipeline import make_equip, make_mystic_code, make_servant

from fga_data_parser import cli


def _raw_data() -> dict[str, list[dict[str, Any]]]:
    return {
        "nice_servant": [make_servant()],
        "basic_servant": [make_basic_servant()],
        "nice_mystic_code": [make_mystic_code()],
        "nice_equip": [make_equip()],
    }


def make_basic_servant() -> dict[str, Any]:
    return {
        "id": 100100,
        "collectionNo": 2,
        "type": "normal",
        "costume": {
            "100130": {
                "id": 11,
                "costumeCollectionNo": 41,
                "battleCharaId": 100130,
                "shortName": "風王結界",
            }
        },
    }


def _write_game_data(tmp_path: Path) -> Path:
    game_data_dir = tmp_path / "fgo-game-data"
    path = game_data_dir / "master" / "mstSvtCostume.json"
    path.parent.mkdir(parents=True)
    path.write_bytes(
        orjson.dumps([{"svtId": 100100, "id": 11, "script": {"supportBaseLimitCount": 2}}])
    )
    return game_data_dir


def _stub_download(monkeypatch, raw_by_region: dict[str, dict[str, list[dict[str, Any]]]]) -> None:
    """Serve per-region fixture payloads instead of downloading the exports."""

    def download(file_path: Path, url: str, *, force: bool = False) -> None:
        region = url.split("/")[-2].lower()
        stem = file_path.name.removesuffix(".json")
        if stem.endswith(f".{region}"):
            stem = stem.removesuffix(f".{region}")
        file_path.write_bytes(orjson.dumps(raw_by_region[region][stem]))

    monkeypatch.setattr(cli, "download_data", download)


def test_cli_writes_jp_proto_and_region_suffixed_json(tmp_path, monkeypatch) -> None:
    _stub_download(monkeypatch, {"jp": _raw_data(), "na": _raw_data()})
    game_data_dir = _write_game_data(tmp_path)

    exit_code = cli.main(
        [
            "--output-dir",
            str(tmp_path),
            "--game-data",
            str(game_data_dir),
            "--regions",
            "JP",
            "NA",
        ]
    )

    assert exit_code == 0
    # JP keeps the primary names and gets protobuf outputs; other regions
    # feed the translation join and only need JSON.
    assert (tmp_path / "servant_data.json").exists()
    assert (tmp_path / "servant_data.pb").exists()
    assert (tmp_path / "craft_essence_data.na.json").exists()
    assert not (tmp_path / "craft_essence_data.na.pb").exists()
    assert (tmp_path / "nice_servant.na.json").exists()
    assert (tmp_path / "basic_servant.na.json").exists()
    # The FGA-facing name fixes only apply to the JP output.
    jp = json.loads((tmp_path / "servant_data.json").read_text())
    na = json.loads((tmp_path / "servant_data.na.json").read_text())
    assert jp[0]["name"] == "Artoria Pendragon"
    assert na[0]["name"] == "Altria Pendragon"
    # Costumes come from the same region's basic export; the JP game data
    # supplies their ascension base for every region.
    costume = {
        "id": 11,
        "battle_chara_id": 100130,
        "short_name": "風王結界",
        "costume_collection_no": 41,
        "ascension": 2,
    }
    assert jp[0]["costumes"] == [costume]
    assert na[0]["costumes"] == [costume]
