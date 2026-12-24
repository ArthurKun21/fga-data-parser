import pytest

from fga_data_parser.costume import resolve_appearances
from fga_data_parser.pipeline import build_costume_ids, build_costume_lore

THIRD = "簡易霊衣（第三再臨）"  # noqa: RUF001


@pytest.mark.parametrize("name", [None, False, 1, [], "", "  "])
def test_registered_costumes_require_jp_titles(name):
    row = {"id": 13, "battleCharaId": 102850, "name": name}
    with pytest.raises(ValueError, match=r"Servant 102800, costume 13, asset 102850: .*name"):
        build_costume_lore([{"id": 102800, "profile": {"costume": {"102850": row}}}])


def test_lore_joins_names_and_assets_within_each_form():
    rows = [
        {"id": 11, "battleCharaId": 100130, "name": "衣装"},
        {"id": 11, "battleCharaId": 200130, "name": THIRD},
    ]
    index = build_costume_lore(
        [
            {"id": owner, "profile": {"costume": {str(row["battleCharaId"]): row}}}
            for owner, row in zip((100100, 200100), rows, strict=True)
        ]
    )
    assert index.ids == {100100: {11: 100130}, 200100: {11: 200130}}
    assert index.titles == {100100: {11: "衣装"}, 200100: {11: THIRD}}


@pytest.mark.parametrize(
    ("owner", "cid", "asset", "base", "title", "expected"),
    [
        (304800, 11, 304830, 1, "（第一再臨）", (1,)),  # noqa: RUF001
        (304800, 12, 304840, 2, "（第二再臨）", (2,)),  # noqa: RUF001
        (304800, 13, 304850, 3, "", (3, 4)),
        (4000100, 11, 4000130, 2, "", (2,)),
        (800100, 17, 800190, 3, "", (3, 4)),
        (102800, 13, 102850, None, THIRD, (3, 4)),
        (123, 11, 999, None, THIRD + "限定", ()),
        (123, 11, 999, None, "Third Ascension", ()),
    ],
)
def test_catalog(owner, cid, asset, base, title, expected):
    result = resolve_appearances(owner, {cid: asset}, {cid: title}, {cid: base})
    assert result[owner, asset].stages == expected
    assert (600710, 600740) not in result


def test_reversed_chain():
    assets = {21: 800220, 20: 800210, 17: 800190}
    matches = resolve_appearances(800100, assets, {}, {21: 20, 20: 17, 17: 3})
    assert matches[800100, 800210].evidence == "reference 17"
    assert matches[800100, 800220].stages == (3, 4)
    assert resolve_appearances(600710, {}, {}, {}) == {}


@pytest.mark.parametrize("base", [True, False, 1.0, "1", [], {}, 0, -1, 4, 10, 11, 12])
def test_invalid_or_foreign_reference(base):
    with pytest.raises(ValueError, match="Servant 1, costume 11, asset 123"):
        resolve_appearances(1, {11: 123}, {}, {11: base})


def test_cycles_and_contradictions():
    assets = {11: 123, 12: 124}
    with pytest.raises(ValueError, match="cyclic"):
        resolve_appearances(1, assets, {}, {11: 12, 12: 11})
    with pytest.raises(ValueError, match="contradicts"):
        resolve_appearances(1, assets, {11: THIRD}, {11: 12, 12: 1})


@pytest.mark.parametrize(("cid", "asset"), [(11, 222), (12, 111)])
def test_conflicting_lore(cid, asset):
    first = {"111": {"id": 11, "battleCharaId": 111, "name": "first"}}
    second = {str(asset): {"id": cid, "battleCharaId": asset, "name": "second"}}
    with pytest.raises(ValueError, match="duplicate registration"):
        build_costume_ids([{"id": 1, "profile": {"costume": c}} for c in (first, second)])


@pytest.mark.parametrize("key", ["304840", "unknown"])
def test_lore_asset_key_must_match_registration(key):
    costumes = {key: {"id": 11, "battleCharaId": 304830}}
    with pytest.raises(ValueError, match=f"Servant 304800, costume 11, asset 304830: .*{key}"):
        build_costume_ids([{"id": 304800, "profile": {"costume": costumes}}])


@pytest.mark.parametrize("profile", [None, [], {"costume": None}, {"costume": {"123": None}}])
def test_invalid_lore_profile(profile):
    with pytest.raises(ValueError, match="Servant 1"):
        build_costume_ids([{"id": 1, "profile": profile}])
