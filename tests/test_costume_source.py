from contextlib import contextmanager

import httpx
import pytest

from fga_data_parser.costume_source import load_appearances
from fga_data_parser.pipeline import build_costume_ids
from fga_data_parser.utils import staged_cache


def lore(owner, *, kind="normal", cls="saber", registered=True):
    costume = {"id": 11, "battleCharaId": 123, "detail": "（第三再臨）"}  # noqa: RUF001
    return {
        "id": owner,
        "type": kind,
        "className": cls,
        "collectionNo": 0,
        "profile": {"costume": {"123": costume} if registered else {}},
        "extraAssets": {"faces": {"costume": {"123": "url"}}},
    }


def raw(owner, script=None):
    row = {"svtId": owner, "id": 11}
    if script is not None:
        row["script"] = script
    return {"mstSvt": {"id": owner}, "mstSvtCostume": [row]}


@pytest.fixture
def server(monkeypatch):
    calls, replies = [], []

    @contextmanager
    def stream(method, url, timeout):
        calls.append(url.split("/servant/")[1])
        status, body = replies.pop(0)
        if status == 0:
            raise httpx.ReadError("interrupted")
        yield httpx.Response(status, json=body, request=httpx.Request(method, url))

    monkeypatch.setattr(httpx, "stream", stream)
    monkeypatch.setattr("time.sleep", lambda _: None)
    return calls, replies


def load(path, *owners, force=False):
    with staged_cache(path) as staging:
        return load_appearances(
            path, list(owners), build_costume_ids(list(owners)), staging=staging, force=force
        )


def test_groups_and_hidden_forms(tmp_path, server):
    calls, replies = server
    assert load(tmp_path, {"type": "normal", "id": 123}) == {}
    replies.extend(
        [
            (200, [raw(2, {"supportBaseLimitCount": 2})]),
            (
                200,
                [
                    raw(1, {"supportBaseLimitCount": 1}),
                    raw(3),
                    raw(4, {}),
                    {"mstSvt": {"id": 5}, "mstSvtCostume": []},
                ],
            ),
        ]
    )
    owners = [
        lore(1),
        lore(2, kind="heroine", cls="shielder"),
        lore(3),
        lore(4),
        lore(5, registered=False),
    ]
    result = load(tmp_path, *owners)
    assert calls == ["search?type=heroine&className=shielder", "search?type=normal&className=saber"]
    assert result[1, 123].stages == (1,)
    assert result[2, 123].stages == (2,)
    assert result[3, 123].stages == result[4, 123].stages == ()
    assert (5, 123) not in result
    assert load(tmp_path, *owners) == result


def test_null_script_falls_back_to_title(tmp_path, server):
    _, replies = server
    record = raw(1)
    record["mstSvtCostume"][0]["script"] = None
    replies.append((200, [record]))
    owner = lore(1)
    owner["profile"]["costume"]["123"]["name"] = "衣装（第三再臨）"  # noqa: RUF001

    result = load(tmp_path, owner)
    assert result[1, 123].stages == (3, 4)
    assert load(tmp_path, owner) == result


@pytest.mark.parametrize(
    "search",
    [
        (403, {"detail": "More than 100 items found. Please narrow down the query."}),
        (422, {}),
        (200, []),
        (200, [{"mstSvt": {"id": 1}, "mstSvtCostume": []}]),
    ],
)
def test_direct_fallback_and_individual_cache(tmp_path, server, search):
    calls, replies = server
    replies.extend([search, (200, raw(1, {"supportBaseLimitCount": 1}))])
    result = load(tmp_path, lore(1))
    assert calls == ["search?type=normal&className=saber", "1"]
    next(tmp_path.glob("*normal_saber.json")).unlink()
    assert load(tmp_path, lore(1)) == result
    replies.append((200, [raw(1, {"supportBaseLimitCount": 2})]))
    assert load(tmp_path, lore(1), force=True)[1, 123].stages == (2,)
    next(tmp_path.glob("*normal_saber.json")).unlink()
    assert load(tmp_path, lore(1))[1, 123].stages == (2,)
    assert len(calls) == 3


def test_partial_batch_missing_after_retry(tmp_path, server):
    calls, replies = server
    replies.extend([(200, [raw(1)]), (200, {"mstSvt": {"id": 2}, "mstSvtCostume": []})])
    with pytest.raises(ValueError, match="Servant 2, costume 11, asset 123: missing"):
        load(tmp_path, lore(1), lore(2))
    assert calls[1:] == ["2"]
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("status", [0, 403, 429, 503])
def test_refresh_failure_keeps_cache(tmp_path, server, status):
    calls, replies = server
    replies.extend([(200, [raw(1, {"supportBaseLimitCount": 3})]), *[(status, {})] * 3])
    previous = load(tmp_path, lore(1))
    with pytest.raises(RuntimeError, match="after 3 attempts"):
        load(tmp_path, lore(1), force=True)
    assert len(calls) == 4 and len(set(calls)) == 1
    assert load(tmp_path, lore(1)) == previous


@pytest.mark.parametrize(
    "response",
    [
        {},
        [{}],
        [raw(1, False)],
        [raw(1, {"supportBaseLimitCount": 4})],
        [raw(1), raw(1)],
        [{"mstSvt": {"id": 1}, "mstSvtCostume": [{"svtId": 2, "id": 11}]}],
    ],
)
def test_reject_bad_refresh(tmp_path, server, response):
    _, replies = server
    replies.extend([(200, [raw(1)]), (200, response)])
    previous = load(tmp_path, lore(1))
    with pytest.raises(ValueError):
        load(tmp_path, lore(1), force=True)
    assert load(tmp_path, lore(1)) == previous


def test_unsafe_class(tmp_path, server):
    with pytest.raises(ValueError, match="class"):
        load(tmp_path, lore(1, cls="../saber"))


def test_late_failure_preserves_earlier_groups(tmp_path, server):
    _, replies = server
    owners = [lore(1, cls="archer"), lore(2)]
    replies.extend(
        [
            (200, [raw(1, {"supportBaseLimitCount": 2})]),
            (200, [raw(2)]),
            (200, [raw(1)]),
            (200, [raw(2, {"supportBaseLimitCount": 99})]),
        ]
    )
    previous = load(tmp_path, *owners)
    with pytest.raises(ValueError, match="broken reference"):
        load(tmp_path, *owners, force=True)
    assert load(tmp_path, *owners) == previous
