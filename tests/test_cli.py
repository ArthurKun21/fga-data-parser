import json
from pathlib import Path
from typing import Any

import pytest
from google.protobuf.message import EncodeError
from test_pipeline import make_equip, make_mystic_code, make_servant, stage_skill

from fga_data_parser import cli, costume_source, servant_pb2

COSTUME = {"100120": {"id": 12, "battleCharaId": 100120, "name": "衣装"}}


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

    def fetch(directory, url, *, search=False):
        assert search
        requested.append("jp/raw")
        row = {"svtId": 100100, "id": 12, "script": {"supportBaseLimitCount": 1}}
        return [{"mstSvt": {"id": 100100}, "mstSvtCostume": [row]}]

    monkeypatch.setattr(costume_source, "_fetch", fetch)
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


@pytest.mark.parametrize("force", [False, True])
@pytest.mark.parametrize(
    "previous",
    [
        b"",
        b'{"broken":',
        b'[{"id":1}]',
        b'[{"id":1,"costumes":[{"battle_chara_id":99,"appearance_ascensions":[3]}]}]',
        b'[{"id":100100,"costumes":[{"battle_chara_id":100120,"appearance_ascensions":[2]}]}]',
    ],
)
def test_jp_overwrites_without_loading_previous_output(tmp_path, monkeypatch, previous, force):
    _stub_download(monkeypatch, {"jp": _jp_raw_data()})
    output = tmp_path / "servant_data.json"
    output.write_bytes(previous)
    read = cli.read_data

    def read_input(path):
        assert not path.name.startswith("servant_data")
        return read(path)

    monkeypatch.setattr(cli, "read_data", read_input)
    args = ["--output-dir", str(tmp_path), "--regions", "JP"]
    assert cli.main([*args, "--force"] if force else args) == 0
    assert json.loads(output.read_bytes())[0]["costumes"][0]["appearance_ascensions"] == [1]


@pytest.mark.parametrize("new_base", [2, None])
def test_regional_refresh_then_offline_jp_overwrites_appearances(tmp_path, monkeypatch, new_base):
    jp, na = _jp_raw_data(), _na_raw_data()
    for servant in (jp["nice_servant_lore"][0], na["nice_servant"][0]):
        servant["extraAssets"]["faces"]["ascension"]["2"] = "face_2.png"
    args = ["--output-dir", str(tmp_path), "--regions"]
    output = tmp_path / "servant_data.json"
    proto = tmp_path / "servant_data.pb"
    expected = [] if new_base is None else [new_base]

    with monkeypatch.context() as online:
        _stub_download(online, {"jp": jp, "na": na})
        assert cli.main([*args, "JP"]) == 0
        original = output.read_bytes(), proto.read_bytes()

        def fetch(directory, url, *, search):
            row = {"svtId": 100100, "id": 12, "script": {"supportBaseLimitCount": new_base}}
            return [{"mstSvt": {"id": 100100}, "mstSvtCostume": [row]}]

        online.setattr(costume_source, "_fetch", fetch)
        assert cli.main([*args, "NA", "--force"]) == 0
        assert (output.read_bytes(), proto.read_bytes()) == original
        regional = json.loads((tmp_path / "servant_data.na.json").read_bytes())
        assert regional[0]["costumes"][0]["appearance_ascensions"] == expected

    monkeypatch.setattr("httpx.stream", lambda *a, **kw: pytest.fail("unexpected request"))
    assert cli.main([*args, "JP"]) == 0
    assert json.loads(output.read_bytes())[0]["costumes"][0]["appearance_ascensions"] == expected
    decoded = servant_pb2.ServantList.FromString(proto.read_bytes())
    assert list(decoded.servants[0].costumes[0].appearance_ascensions) == expected


@pytest.mark.parametrize(
    ("failure", "reason"),
    [
        ("enum", "is not a valid ServantFlag"),
        ("empty", "no playable servants"),
        ("json", "interrupted JSON write"),
        ("protobuf", "protobuf encoding error"),
        ("promotion", "replacement failed"),
        ("regional", "invalid costume face key"),
        ("wrong_document", "NA servant export must be a list"),
    ],
)
def test_rejected_refresh_preserves_inputs_and_offline_replay(
    tmp_path, monkeypatch, caplog, failure, reason
):
    args = ["--output-dir", str(tmp_path), "--regions", "NA", "JP"]
    data = {**_jp_raw_data(), **_na_raw_data()}
    servant = data["nice_servant_lore"][0]
    servant["extraAssets"]["faces"]["ascension"]["2"] = "face_2.png"
    row = {"svtId": 100100, "id": 12, "script": {"supportBaseLimitCount": 1}}
    record = {"mstSvt": {"id": 100100}, "mstSvtCostume": [row]}

    def download(path, url, *, force):
        path.write_text(json.dumps(data[path.stem.removesuffix(".na")]))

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
        elif failure == "json":

            def fail_write(path, models):
                path.write_bytes(b"[")
                raise OSError("interrupted JSON write")

            online.setattr(cli, "write_data", fail_write)
        elif failure == "protobuf":

            def fail_encode(models):
                raise EncodeError("protobuf encoding error")

            online.setattr(cli, "servants_to_bytes", fail_encode)
        elif failure == "promotion":
            replace = Path.replace

            def fail_replace(source, target):
                if target == tmp_path / "servant_data.pb":
                    jp = tmp_path / "servant_data.json"
                    assert jp.read_bytes() != previous[jp.name]
                    raise OSError("replacement failed")
                return replace(source, target)

            online.setattr(Path, "replace", fail_replace)
        elif failure == "regional":
            data["nice_servant"][0]["extraAssets"]["faces"]["costume"]["0100120"] = "alias"
        elif failure == "wrong_document":
            data["nice_servant"] = {}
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
        ([_plain_servant()], "missing JP profile.costume"),
        ([{**_lore_servant(), "profile": {}}], "missing JP profile.costume"),
        (
            [
                {
                    **_lore_servant(),
                    "profile": {"costume": {"100120": {"id": 12, "battleCharaId": 100120}}},
                }
            ],
            "Servant 100100, costume 12, asset 100120: missing or invalid JP profile.costume.name",
        ),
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
