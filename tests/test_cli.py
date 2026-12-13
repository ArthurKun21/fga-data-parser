import json
from pathlib import Path
from typing import Any

from test_pipeline import make_equip, make_mystic_code, make_servant, stage_skill

from fga_data_parser import cli


def _raw_data() -> dict[str, list[dict[str, Any]]]:
    return {
        "nice_servant": [
            make_servant(
                extraAssets={
                    "faces": {
                        "ascension": {"1": "face_1.png"},
                        "costume": {"100120": "face_costume.png"},
                    }
                },
                skills=[stage_skill(1, 1)],
            )
        ],
        "nice_servant_lore": [
            {"id": 100100, "profile": {"costume": {"100120": {"id": 12, "battleCharaId": 100120}}}}
        ],
        "nice_mystic_code": [make_mystic_code()],
        "nice_equip": [make_equip()],
    }


def _stub_download(
    monkeypatch, raw_by_region: dict[str, dict[str, list[dict[str, Any]]]]
) -> list[str]:
    """Serve per-region fixture payloads instead of downloading the exports.

    Returns the requested "<region>/<stem>" names, in order.
    """
    requested: list[str] = []

    def download(file_path: Path, url: str, *, force: bool = False) -> None:
        region = url.split("/")[-2].lower()
        stem = file_path.name.removesuffix(".json")
        if stem.endswith(f".{region}"):
            stem = stem.removesuffix(f".{region}")
        requested.append(f"{region}/{stem}")
        file_path.write_bytes(json.dumps(raw_by_region[region][stem], ensure_ascii=False).encode())

    monkeypatch.setattr(cli, "download_data", download)
    return requested


def test_cli_writes_jp_proto_and_region_suffixed_json(tmp_path, monkeypatch) -> None:
    requested = _stub_download(monkeypatch, {"jp": _raw_data(), "na": _raw_data()})

    exit_code = cli.main(["--output-dir", str(tmp_path), "--regions", "JP", "NA"])

    assert exit_code == 0
    # JP keeps the primary names and gets protobuf outputs; other regions
    # feed the translation join and only need JSON.
    assert (tmp_path / "servant_data.json").exists()
    assert (tmp_path / "servant_data.pb").exists()
    assert (tmp_path / "craft_essence_data.na.json").exists()
    assert not (tmp_path / "craft_essence_data.na.pb").exists()
    assert (tmp_path / "nice_servant.na.json").exists()
    # The FGA-facing name fixes only apply to the JP output.
    jp = json.loads((tmp_path / "servant_data.json").read_text())
    na = json.loads((tmp_path / "servant_data.na.json").read_text())
    assert jp[0]["name"] == "Artoria Pendragon"
    assert na[0]["name"] == "Altria Pendragon"
    # Costume ids come from the one JP lore export and serve every region.
    assert requested.count("jp/nice_servant_lore") == 1
    assert requested.count("na/nice_servant_lore") == 0
    assert (tmp_path / "nice_servant_lore.json").exists()
    assert jp[0]["skills"][0]["costumes"] == [100120]
    assert na[0]["skills"][0]["costumes"] == [100120]
