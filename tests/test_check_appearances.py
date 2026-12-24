import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]


@pytest.mark.parametrize(
    ("before", "after", "status", "message"),
    [
        (None, [1], 0, "added"),
        ([], [1], 0, "added"),
        ([1], [1], 0, ""),
        ([1], [2], 1, "changed"),
        ([1], [], 1, "removed"),
        ([1], None, 1, "removed"),
    ],
)
def test_release_guard(tmp_path, before, after, status, message):
    old, new = tmp_path / "old.json", tmp_path / "new.json"
    for path, stages in [(old, before), (new, after)]:
        costume = {"battle_chara_id": 304830}
        if stages is not None:
            costume["appearance_ascensions"] = stages
        rows = [] if path == new and stages is None else [costume]
        path.write_text(json.dumps([{"id": 304800, "costumes": rows}]))
    result = subprocess.run(
        [sys.executable, ROOT / "scripts/check_appearances.py", old, new],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == status
    if message:
        assert f"{message} servant 304800 asset 304830" in result.stderr


def test_release_guard_precedes_publication():
    workflow = (ROOT / ".github/workflows/release.yml").read_text().split("  data-update:")[1]
    assert workflow.index("cp servant_data.json") < workflow.index("name: Download files")
    assert (
        workflow.index("name: Download files")
        < workflow.index("python3 ")
        < workflow.index("git commit")
        < workflow.index("name: Create release")
    )
    assert "continue-on-error" not in workflow
