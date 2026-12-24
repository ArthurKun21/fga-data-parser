import pytest

from fga_data_parser.costume import previous_appearance_map, resolve_appearances
from fga_data_parser.pipeline import build_costume_ids

THIRD = "簡易霊衣（第三再臨）"  # noqa: RUF001


@pytest.mark.parametrize("stages", [None, 1, "1", [True], [1.0], [0], [5], [1, 1], [4, 3]])
def test_invalid_previous_appearance(stages):
    costume = {"battle_chara_id": 304830, "appearance_ascensions": stages}
    with pytest.raises(ValueError, match="servant 304800, asset 304830"):
        previous_appearance_map([{"id": 304800, "costumes": [costume]}])


def test_previous_appearance_requires_consistent_schema():
    legacy = {"battle_chara_id": 304830}
    current = {"battle_chara_id": 304840, "appearance_ascensions": []}
    assert previous_appearance_map([{"id": 304800, "costumes": [legacy]}]) == {}
    with pytest.raises(ValueError, match="Partially missing"):
        previous_appearance_map([{"id": 304800, "costumes": [legacy, current]}])
    with pytest.raises(ValueError, match="duplicate"):
        previous_appearance_map([{"id": 304800, "costumes": [current, current]}])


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
    costumes = {
        "a": {"id": 11, "battleCharaId": 111},
        "b": {"id": cid, "battleCharaId": asset},
    }
    with pytest.raises(ValueError, match="duplicate registration"):
        build_costume_ids([{"id": 1, "profile": {"costume": costumes}}])
