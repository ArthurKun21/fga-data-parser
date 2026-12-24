import argparse
import logging
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from google.protobuf.message import EncodeError
from rich.logging import RichHandler

from .costume_source import load_appearances
from .pb import craft_essences_to_bytes, mystic_codes_to_bytes, servants_to_bytes
from .pipeline import (
    build_costume_lore,
    build_craft_essences,
    build_mystic_codes,
    build_servants,
)
from .utils import download_data, read_data, staged_cache, write_bytes, write_data

logger = logging.getLogger(__name__)

# All five game servers; JP first because it anchors the translation table.
REGIONS = ("JP", "CN", "TW", "KR", "NA")
# JP never requests this: its servants come from the lore export below, which
# is the same data plus each servant's profile.
SERVANT_URL = "https://api.atlasacademy.io/export/{region}/nice_servant.json"
# JP only: costume ids are region-independent master data and JP is the superset.
SERVANT_LORE_URL = "https://api.atlasacademy.io/export/JP/nice_servant_lore.json"
MYSTIC_CODE_URL = "https://api.atlasacademy.io/export/{region}/nice_mystic_code.json"
CRAFT_ESSENCE_URL = "https://api.atlasacademy.io/export/{region}/nice_equip.json"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="fga-data-parser",
        description="Convert raw Atlas Academy data into data files for FGA.",
    )
    parser.add_argument(
        "--regions",
        nargs="+",
        choices=REGIONS,
        default=REGIONS,
        help="game servers to fetch data from (default: all regions)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="re-download the raw data even if it is already cached",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path.cwd(),
        help="directory for the cached raw data and generated files (default: current directory)",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="enable debug logging",
    )
    return parser.parse_args(argv)


def setup_logging(*, verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(message)s",
        datefmt="[%X]",
        handlers=[RichHandler(rich_tracebacks=True, show_path=False)],
    )


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    setup_logging(verbose=args.verbose)

    try:
        args.output_dir.mkdir(parents=True, exist_ok=True)
        _parse_servants(args.output_dir, args.regions, force=args.force)
    except (ValueError, RuntimeError, OSError, EncodeError) as exc:
        logger.error("Failed to generate servant data: %s", exc)
        return 1

    for region in args.regions:
        _parse_equipment(args.output_dir, region, force=args.force)

    return 0


def _parse_servants(output_dir: Path, regions: Sequence[str], *, force: bool) -> None:
    """Publish the servant exports and their shared inputs together."""
    counts = {}
    with staged_cache(output_dir) as staging:

        def load(path: Path, url: str) -> list[dict[str, Any]]:
            if force or not path.exists():
                path = staging / path.name
                download_data(path, url, force=force)
            return read_data(path)

        lore = load(output_dir / "nice_servant_lore.json", SERVANT_LORE_URL)
        if not isinstance(lore, list) or not lore:
            raise ValueError("Expected a nonempty JP servant lore list")
        registrations = build_costume_lore(lore)
        appearances = load_appearances(
            output_dir, lore, registrations, staging=staging, force=force
        )

        def generate(region: str, raw: list[dict[str, Any]]) -> None:
            servants = build_servants(
                raw, region=region, costume_ids=registrations.ids, appearances=appearances
            )
            output = _region_file(staging, "servant_data", region)
            write_data(output, servants)
            _write_proto(output, servants, servants_to_bytes, region=region)
            counts[region] = len(servants)

        # JP uses the lore export itself. Release its voice lines and then the
        # whole document before loading another region, even when JP was last.
        if "JP" in regions:
            for servant in lore:
                servant.pop("profile", None)
            generate("JP", lore)
        del lore
        for region in regions:
            if region != "JP":
                path = _region_file(output_dir, "nice_servant", region)
                generate(region, load(path, SERVANT_URL.format(region=region)))

    for region, count in counts.items():
        output = _region_file(output_dir, "servant_data", region)
        pb_output = output.with_suffix(".pb") if region == "JP" else None
        logger.info("Wrote %d servants to %s", count, _outputs(output, pb_output))


def _region_file(output_dir: Path, stem: str, region: str) -> Path:
    """JP keeps the unsuffixed primary names; other regions feed the
    translation join and only need JSON."""
    if region == "JP":
        return output_dir / f"{stem}.json"
    return output_dir / f"{stem}.{region.lower()}.json"


def _write_proto(
    output: Path, models: Any, to_bytes: Callable[[Any], bytes], *, region: str
) -> Path | None:
    """Only JP gets protobuf outputs; other regions are intermediate data."""
    if region != "JP":
        return None
    pb_output = output.with_suffix(".pb")
    write_bytes(pb_output, to_bytes(models))
    return pb_output


def _parse_equipment(output_dir: Path, region: str, *, force: bool) -> None:
    mystic_code_file = _region_file(output_dir, "nice_mystic_code", region)
    download_data(mystic_code_file, MYSTIC_CODE_URL.format(region=region), force=force)
    mystic_codes = build_mystic_codes(read_data(mystic_code_file))
    mystic_code_output = _region_file(output_dir, "mystic_code_data", region)
    write_data(mystic_code_output, mystic_codes)
    mystic_code_pb_output = _write_proto(
        mystic_code_output, mystic_codes, mystic_codes_to_bytes, region=region
    )
    logger.info(
        "Wrote %d mystic codes to %s",
        len(mystic_codes),
        _outputs(mystic_code_output, mystic_code_pb_output),
    )

    craft_essence_file = _region_file(output_dir, "nice_equip", region)
    download_data(craft_essence_file, CRAFT_ESSENCE_URL.format(region=region), force=force)
    craft_essences = build_craft_essences(read_data(craft_essence_file))
    craft_essence_output = _region_file(output_dir, "craft_essence_data", region)
    write_data(craft_essence_output, craft_essences)
    craft_essence_pb_output = _write_proto(
        craft_essence_output, craft_essences, craft_essences_to_bytes, region=region
    )
    logger.info(
        "Wrote %d craft essences to %s",
        len(craft_essences),
        _outputs(craft_essence_output, craft_essence_pb_output),
    )


def _outputs(json_output: Path, pb_output: Path | None) -> str:
    return f"{json_output} and {pb_output}" if pb_output else str(json_output)
