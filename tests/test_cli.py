import json
import logging
from pathlib import Path
from typing import Any

import pytest
from test_pipeline import make_equip, make_mystic_code, make_servant, stage_skill

from fga_data_parser import cli, costume_source
from fga_data_parser.costume import Appearance

COSTUME = {"100120": {"id": 12, "battleCharaId": 100120}}


def _plain_servant() -> dict[str, Any]:
    """A servant as nice_servant.json carries it."""
    return make_servant(
        extraAssets={
            "faces": {
                "ascension": {"1": "face_1.png"},
                "costume": {"100120": "face_costume.png"},
            }
        },
        skills=[stage_skill(1, 1)],
    )


def _lore_servant() -> dict[str, Any]:
    """The same servant as nice_servant_lore.json carries it: plus a profile and,
    to tell the two sources apart in the output, a skill the plain export lacks."""
    return {
        **_plain_servant(),
        "skills": [stage_skill(1, 1), stage_skill(2, 1)],
        "profile": {"costume": COSTUME},
    }


def _other_exports() -> dict[str, list[dict[str, Any]]]:
    return {"nice_mystic_code": [make_mystic_code()], "nice_equip": [make_equip()]}


def _jp_raw_data() -> dict[str, list[dict[str, Any]]]:
    # No "nice_servant": JP must get its servants from the lore export.
    return {"nice_servant_lore": [_lore_servant()], **_other_exports()}


def _na_raw_data() -> dict[str, list[dict[str, Any]]]:
    return {"nice_servant": [_plain_servant()], **_other_exports()}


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

    def load(directory, lore, ids, *, staging, force):
        requested.append("jp/raw")
        assert ids == {100100: {12: 100120}}
        assert lore[0]["profile"]["costume"] == COSTUME
        return {(100100, 100120): Appearance((1,), "base 1")}

    monkeypatch.setattr(cli, "load_appearances", load)
    return requested


@pytest.mark.parametrize("regions", [("JP", "NA"), ("NA", "JP")])
def test_cli_writes_jp_proto_and_region_suffixed_json(tmp_path, monkeypatch, regions) -> None:
    requested = _stub_download(monkeypatch, {"jp": _jp_raw_data(), "na": _na_raw_data()})

    exit_code = cli.main(["--output-dir", str(tmp_path), "--regions", *regions])

    assert exit_code == 0
    # JP keeps the primary names and gets protobuf outputs; other regions
    # feed the translation join and only need JSON.
    assert (tmp_path / "servant_data.json").exists()
    assert (tmp_path / "servant_data.pb").exists()
    assert (tmp_path / "craft_essence_data.na.json").exists()
    assert not (tmp_path / "craft_essence_data.na.pb").exists()
    # The FGA-facing name fixes only apply to the JP output.
    jp = json.loads((tmp_path / "servant_data.json").read_text())
    na = json.loads((tmp_path / "servant_data.na.json").read_text())
    assert jp[0]["name"] == "Artoria Pendragon"
    assert na[0]["name"] == "Altria Pendragon"
    # JP's servants come from the lore export alone, so the plain export is
    # never fetched for JP; other regions keep it.
    assert "jp/nice_servant" not in requested
    assert not (tmp_path / "nice_servant.json").exists()
    assert requested.count("na/nice_servant") == 1
    assert (tmp_path / "nice_servant.na.json").exists()
    assert [skill["id"] for skill in jp[0]["skills"]] == [1, 2]
    assert [skill["id"] for skill in na[0]["skills"]] == [1]
    # The lore export is fetched once and serves every region's costume ids.
    assert requested.count("jp/nice_servant_lore") == 1
    assert requested.count("na/nice_servant_lore") == 0
    assert (tmp_path / "nice_servant_lore.json").exists()
    assert jp[0]["skills"][0]["costumes"] == [100120]
    assert na[0]["skills"][0]["costumes"] == [100120]
    # Regions share appearance evidence but resolve their own skills and NPs.
    assert requested.count("jp/raw") == 1
    costume = {
        "battle_chara_id": 100120,
        "costume_id": 12,
        "ascensions": [],
        "skill_ids": [1, 2],
        "np_ids": [100101],
        "appearance_ascensions": [1],
    }
    assert jp[0]["costumes"] == [costume]
    assert na[0]["costumes"] == [{**costume, "skill_ids": [1]}]
    assert all(100120 in skill["costumes"] for skill in jp[0]["skills"])
    assert jp[0]["nps"][0]["costumes"] == na[0]["nps"][0]["costumes"] == [100120]


def test_regions_without_jp_still_load_the_lore_for_costume_ids(tmp_path, monkeypatch) -> None:
    requested = _stub_download(monkeypatch, {"jp": _jp_raw_data(), "na": _na_raw_data()})
    built_for: list[str] = []
    build_servants = cli.build_servants

    def recording_build_servants(raw_servants, **kwargs):
        built_for.append(kwargs["region"])
        return build_servants(raw_servants, **kwargs)

    monkeypatch.setattr(cli, "build_servants", recording_build_servants)

    exit_code = cli.main(["--output-dir", str(tmp_path), "--regions", "NA"])

    assert exit_code == 0
    assert requested.count("jp/nice_servant_lore") == 1
    # JP's servants are only built when JP is requested.
    assert built_for == ["NA"]
    assert requested.count("jp/raw") == 1
    na = json.loads((tmp_path / "servant_data.na.json").read_text())
    assert na[0]["costumes"][0]["appearance_ascensions"] == [1]
    assert not (tmp_path / "servant_data.json").exists()


def test_invalid_refresh_stops_before_writing(tmp_path, monkeypatch, caplog) -> None:
    _stub_download(monkeypatch, {"jp": _jp_raw_data()})
    lore = tmp_path / "nice_servant_lore.json"
    lore.write_bytes(b"previous")

    def fail(*args, **kwargs):
        raise ValueError("broken reference")

    monkeypatch.setattr(cli, "load_appearances", fail)
    assert cli.main(["--output-dir", str(tmp_path), "--force", "--regions", "JP"]) == 1
    assert "broken reference" in caplog.text
    assert lore.read_bytes() == b"previous"
    assert not (tmp_path / "servant_data.pb").exists()


@pytest.mark.parametrize("previous", [None, [], [1]])
def test_jp_legacy_and_new_associations_are_allowed(tmp_path, monkeypatch, caplog, previous):
    _stub_download(monkeypatch, {"jp": _jp_raw_data()})
    costume = {"battle_chara_id": 100120}
    if previous is not None:
        costume["appearance_ascensions"] = previous
    baseline = tmp_path / "servant_data.json"
    baseline.write_text(json.dumps([{"id": 100100, "costumes": [costume]}]))
    with caplog.at_level(logging.INFO):
        assert cli.main(["--output-dir", str(tmp_path), "--regions", "JP"]) == 0
    assert ("added servant 100100 asset 100120: [] -> [1]" in caplog.text) == (not previous)
    assert json.loads(baseline.read_bytes())[0]["costumes"][0]["appearance_ascensions"] == [1]


@pytest.mark.parametrize("asset", [100120, 100130])
def test_failed_jp_comparison_preserves_all_outputs(tmp_path, monkeypatch, caplog, asset):
    _stub_download(monkeypatch, {"jp": _jp_raw_data(), "na": _na_raw_data()})
    costume = {"battle_chara_id": asset, "appearance_ascensions": [2]}
    baseline = json.dumps([{"id": 100100, "costumes": [costume]}]).encode()
    outputs = {
        "servant_data.json": baseline,
        "servant_data.pb": b"old",
        "servant_data.na.json": b"na",
    }
    for name, content in outputs.items():
        (tmp_path / name).write_bytes(content)
    assert cli.main(["--output-dir", str(tmp_path), "--force", "--regions", "NA", "JP"]) == 1
    assert f"servant 100100 asset {asset}: [2] ->" in caplog.text
    assert {p.name: p.read_bytes() for p in tmp_path.glob("*_data.*")} == outputs


def test_invalid_baseline_blocks_jp_only(tmp_path, monkeypatch):
    _stub_download(monkeypatch, {"jp": _jp_raw_data(), "na": _na_raw_data()})
    baseline = tmp_path / "servant_data.json"
    baseline.write_bytes(b"{}")
    args = ["--output-dir", str(tmp_path), "--regions"]
    assert cli.main([*args, "JP"]) == 1
    assert cli.main([*args, "NA"]) == 0
    assert baseline.read_bytes() == b"{}"


def test_cli_migrates_export_predating_costumes(tmp_path, monkeypatch, caplog):
    _stub_download(monkeypatch, {"jp": _jp_raw_data()})
    baseline = tmp_path / "servant_data.json"
    baseline.write_text('[{"id": 100100, "name": "old"}]')
    with caplog.at_level(logging.INFO):
        assert cli.main(["--output-dir", str(tmp_path), "--regions", "JP", "--force"]) == 0
    assert "Migrating servant_data.json" in caplog.text
    assert json.loads(baseline.read_bytes())[0]["costumes"][0]["appearance_ascensions"] == [1]


@pytest.mark.parametrize(
    ("failure", "reason"),
    [
        ("comparison", "changed servant 100100 asset 100120: [1] -> [2]"),
        ("enum", "is not a valid ServantFlag"),
        ("empty", "no playable servants"),
    ],
)
def test_rejected_refresh_preserves_inputs_and_offline_replay(
    tmp_path, monkeypatch, caplog, failure, reason
):
    args = ["--output-dir", str(tmp_path), "--regions", "JP"]
    data = _jp_raw_data()
    servant = data["nice_servant_lore"][0]
    servant["extraAssets"]["faces"]["ascension"]["2"] = "face_2.png"
    row = {"svtId": 100100, "id": 12, "script": {"supportBaseLimitCount": 1}}
    record = {"mstSvt": {"id": 100100}, "mstSvtCostume": [row]}

    def download(path, url, *, force):
        path.write_text(json.dumps(data[path.stem]))

    def fetch(directory, url, *, search=False):
        return [] if search else record

    def snapshot():
        return {p.name: p.read_bytes() for p in tmp_path.iterdir()}

    with monkeypatch.context() as online:
        online.setattr(cli, "download_data", download)
        online.setattr(costume_source, "_fetch", fetch)
        assert cli.main(args) == 0
        previous = snapshot()
        assert "raw_costumes_jp_v1_svt_100100.json" in previous
        servant["name"] = "Refreshed"
        row["script"]["supportBaseLimitCount"] = 2
        if failure == "enum":
            servant["flag"] = "unknown"
        elif failure == "empty":
            servant["type"] = "enemy"
        assert cli.main([*args, "--force"]) == 1
        assert reason in caplog.text
        assert snapshot() == previous

    monkeypatch.setattr("httpx.stream", lambda *a, **kw: pytest.fail("unexpected request"))
    assert cli.main(args) == 0
    assert snapshot() == previous


@pytest.mark.parametrize(
    ("lore", "message"),
    [
        ([], "nonempty JP servant lore"),
        ([None], "Invalid JP lore servant"),
        ([{}], "invalid record or type"),
        ([{"type": "normal"}], "invalid or duplicate id"),
        ([{"type": "enemy"}], "no playable servants"),
        ([_lore_servant(), _lore_servant()], "duplicate"),
        ([{**_lore_servant(), "profile": {"costume": []}}], "profile.costume"),
        ([{**_lore_servant(), "extraAssets": {"faces": None}}], "extraAssets.faces"),
    ],
)
def test_invalid_lore_is_reported_before_cache_promotion(
    tmp_path, monkeypatch, caplog, lore, message
):
    def download(path, url, *, force):
        path.write_text(json.dumps(lore))

    monkeypatch.setattr(cli, "download_data", download)
    monkeypatch.setattr("httpx.stream", lambda *a, **kw: pytest.fail("unexpected request"))
    assert cli.main(["--output-dir", str(tmp_path), "--regions", "JP"]) == 1
    assert message in caplog.text
    assert not list(tmp_path.iterdir())
