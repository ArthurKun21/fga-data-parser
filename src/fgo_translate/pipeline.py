"""Build a JP-text -> translated-text table.

Two sources merge into one flat map keyed by the Atlas JP text so consumers
can translate any game text (names, skills, noble Phantasms, buffs, ...) with
a single lookup; missing regions fall back to the jp text on the consumer side:

- Cross-referenced Atlas text (see the atlas module): official per-region game
  text from the parser's outputs, keyed by the exact JP strings consumers look
  up. It wins where present.
- The Chaldea app's mappings: mapping tables keyed by the Atlas JP text and
  holding per-region translations (JP/CN/TW/NA/KR) fill the gaps, and a patch
  file is deep-merged on top with patch values winning, like the app does.
"""

import logging
from pathlib import Path
from typing import Any

from fga_data_parser.models import Model
from fga_data_parser.utils import read_data

logger = logging.getLogger(__name__)

# Region keys of the TranslationProto message; the JSON output uses the same
# keys. The JP region is the key itself and is not stored separately.
REGIONS = ("cn", "tw", "na", "kr")

# Mapping tables folded into the flat translation map. Keys are the Atlas JP
# text (names, skill descriptions with [{0}] placeholders, ...).
TABLE_NAMES = (
    "svt_names",
    "entity_names",
    "ce_names",
    "mc_names",
    "skill_names",
    "skill_detail",
    "td_names",
    "td_detail",
    "buff_names",
    "buff_detail",
    # funcPopupText strings the parser copies into script-function payloads
    # (NP type updates, ...); skills a region does not share yet rely on it.
    "func_popuptext",
)

# Sections of mappings/misc.json folded into the flat map. Only these are
# keyed by the skill popup JP text the parser emits (choice dialog titles and
# button names, NP type select); the rest are identifier-keyed ($default,
# Function, SkillScript, condBranchSkillInfo) or unrelated UI text, and
# flattening them would seed the table with keys that are not game text.
MISC_SECTIONS = ("SelectAddInfo", "selectTreasureDeviceInfo")

# Private-use characters the app normalizes in every downloaded file.
_PUA_REPLACEMENTS = {
    ord("\ue000"): "{jin}",
    ord("\ue001"): "鯖",
    ord("\ue002"): "辿",
    ord("\ue00b"): "槌",
    **{ord(chr(code_point)): "▓" for code_point in range(0xE003, 0xE00B)},
}


class Translation(Model):
    """Translated text for one JP string; None regions fall back to jp."""

    jp: str
    cn: str | None = None
    tw: str | None = None
    na: str | None = None
    kr: str | None = None

    def to_json(self) -> dict[str, str]:
        data: dict[str, str] = self.model_dump(exclude_none=True)
        return data


def build_translations(
    chaldea_dir: Path,
    atlas_entries: dict[str, dict[str, str]] | None = None,
    used_texts: set[str] | None = None,
    required_texts: set[str] | None = None,
) -> dict[str, Translation]:
    """Build the flat JP-text -> Translation map.

    atlas_entries are the cross-referenced Atlas entries from the parser's
    per-region outputs (see atlas.build_atlas_entries); official regional text
    wins where present, the Chaldea tables only fill gaps, and the mapping
    patch still wins last like the app's deep merge. na values are renamed
    Altria -> Artoria whatever the source (see _fix_na). used_texts prunes the
    final table to the JP texts the parser outputs contain (see
    atlas.collect_used_texts); None keeps every key. required_texts are the
    translatable parser texts (see atlas.collect_translatable_texts): ones no
    source covered are added as translation-less entries so the key exists for
    consumers and the overwrite queue; None adds nothing.
    """
    flat: dict[str, dict[str, str]] = {}
    if atlas_entries:
        flat.update(atlas_entries)
        # Propagate the Atlas keys to both spellings before the Chaldea
        # tables merge, so official text claims both spellings.
        _register_middle_dot_aliases(flat)
    else:
        logger.info("No Atlas-derived entries; building from the Chaldea mappings only")

    for table_name in TABLE_NAMES:
        raw = read_data(chaldea_dir / "mappings" / f"{table_name}.json")
        for jp_text, regions in raw.items():
            _merge_regions(flat.setdefault(normalize_text(jp_text), {}), regions, fill_only=True)

    misc_path = chaldea_dir / "mappings" / "misc.json"
    for jp_text, regions in _flatten_misc(read_data(misc_path)).items():
        _merge_regions(flat.setdefault(normalize_text(jp_text), {}), regions, fill_only=True)

    patch_path = chaldea_dir / "dist" / "mappingPatch.json"
    if patch_path.exists():
        patch = read_data(patch_path)
        for table_name, entries in patch.items():
            if table_name == "misc":
                entries = _flatten_misc(entries)
            elif table_name not in TABLE_NAMES:
                continue
            for jp_text, regions in entries.items():
                # Patch values win, like the app's deep merge.
                _merge_regions(flat.setdefault(normalize_text(jp_text), {}), regions)
    else:
        logger.debug("No mapping patch at %s", patch_path)

    _register_middle_dot_aliases(flat)

    if used_texts is not None:
        pruned = {key: regions for key, regions in flat.items() if key in used_texts}
        logger.info("Pruned %d keys unused by the parser outputs", len(flat) - len(pruned))
        flat = pruned

    if required_texts:
        added = sorted(required_texts - flat.keys())
        for key in added:
            # No source covers this parser text, but the key still belongs in
            # the table: consumers fall back to jp, and the overwrite queue
            # records it for manual / machine translation.
            flat[key] = {}
        if added:
            logger.info("Added %d sourceless keys from the parser outputs", len(added))

    translations = {key: _translation(key, regions) for key, regions in flat.items()}
    _log_coverage(translations)
    return translations


def translations_to_json(
    translations: dict[str, Translation],
) -> dict[str, dict[str, dict[str, str]]]:
    """Convert the flat table to the JSON output shape (keys sorted)."""
    return {
        "translations": {
            jp_text: translation.to_json() for jp_text, translation in sorted(translations.items())
        }
    }


def load_overwrite_translations(path: Path) -> dict[str, dict[str, str | None]]:
    """Load the manual overwrite table; a missing file is an empty table.

    Entries hold only the regions the build is missing: null while unfilled,
    the provided translation once filled. The file is hand-edited, so
    structural mistakes fail loudly instead of silently dropping manual
    translations. Entries from before the null format that echo the jp text
    are tolerated and ignored — the key is the jp text itself.
    """
    if not path.exists():
        return {}
    raw = read_data(path)
    if not isinstance(raw, dict) or not isinstance(raw.get("translations"), dict):
        raise ValueError(f"{path}: expected a {{'translations': {{...}}}} object")
    table: dict[str, dict[str, str | None]] = {}
    for jp_text, entry in raw["translations"].items():
        if not isinstance(entry, dict):
            raise ValueError(f"{path}: entry {jp_text!r} must be an object")
        regions: dict[str, str | None] = {}
        for region, value in entry.items():
            if region == "jp":
                if not isinstance(value, str) or not value:
                    raise ValueError(f"{path}: entry {jp_text!r} jp must be a non-empty string")
                continue
            if region not in REGIONS:
                raise ValueError(f"{path}: entry {jp_text!r} has unknown region {region!r}")
            if value is not None and (not isinstance(value, str) or not value):
                raise ValueError(
                    f"{path}: entry {jp_text!r} region {region!r} must be null "
                    "or a non-empty string"
                )
            regions[region] = value
        table[jp_text] = regions
    return table


def apply_overwrite_translations(
    translations: dict[str, Translation],
    overwrite: dict[str, dict[str, str | None]],
) -> dict[str, dict[str, str | None]]:
    """Fill missing regions from the overwrite table; return the table to persist.

    Existing values are never replaced; na fills are renamed like the built
    values (see _fix_na). A persisted entry holds only the regions missing
    from the freshly built table — null while unfilled, the applied value once
    filled, because the next run rebuilds the table from the Chaldea data and
    would lose the value otherwise. Keys the build fully translated itself,
    and keys unknown to it, are dropped as clutter.
    """
    updated: dict[str, dict[str, str | None]] = {}
    fills = 0
    for jp_text, translation in translations.items():
        entry = overwrite.get(jp_text, {})
        missing = [region for region in REGIONS if getattr(translation, region) is None]
        for region in missing:
            value = entry.get(region)
            if value is not None:
                setattr(translation, region, _fix_na(value) if region == "na" else value)
                fills += 1
        if missing:
            updated[jp_text] = {region: getattr(translation, region) for region in missing}
    logger.info("Overwrite translations: applied %d fills, %d entries pending", fills, len(updated))
    return updated


def overwrite_translations_to_json(
    overwrite: dict[str, dict[str, str | None]],
) -> dict[str, dict[str, dict[str, str | None]]]:
    """Convert the overwrite table to the JSON output shape (keys sorted)."""
    return {"translations": dict(sorted(overwrite.items()))}


def _translation(jp_text: str, regions: dict[str, str]) -> Translation:
    return Translation(
        jp=jp_text,
        cn=regions.get("cn"),
        tw=regions.get("tw"),
        na=_fix_na(regions.get("na")),
        kr=regions.get("kr"),
    )


def _fix_na(text: str | None) -> str | None:
    """Rename Altria to Artoria in NA text, like the parser's JP name fix."""
    # Atlas and Chaldea both spell the NA name "Altria"; FGA expects "Artoria".
    # One replace per casing keeps the case. A plain substring replace, so
    # derived names follow (Mount Altriang).
    if text is None:
        return text
    return (
        text.replace("Altria", "Artoria").replace("altria", "artoria").replace("ALTRIA", "ARTORIA")
    )


def _merge_regions(entry: dict[str, str], regions: dict[str, Any], *, fill_only: bool = False):
    """Merge normalized region values into an entry.

    Null/non-string values are dropped. With fill_only, existing regions are
    kept (later tables only fill gaps); otherwise patch values win.
    """
    for region, name in regions.items():
        normalized = region.lower()
        if normalized not in REGIONS or not isinstance(name, str):
            continue
        if fill_only and normalized in entry:
            continue
        entry[normalized] = name


def _flatten_misc(payload: dict[str, Any]) -> dict[str, dict[str, str]]:
    """Flatten the selected sections of a misc payload into one JP-keyed map.

    Used for mappings/misc.json and the identical misc section of the mapping
    patch; the first section claiming a JP key wins, like the tables.
    """
    flattened: dict[str, dict[str, str]] = {}
    for section in MISC_SECTIONS:
        for jp_text, regions in payload.get(section, {}).items():
            flattened.setdefault(jp_text, regions)
    return flattened


# The parser keeps Atlas' halfwidth katakana middle dot (魔術礼装･カルデア)
# while the Chaldea tables use the fullwidth ・; without aliasing, keys from
# one source would never merge with or be found via the other.
_HALF_WIDTH_DOT = "･"
_FULL_WIDTH_DOT = "・"


def _register_middle_dot_aliases(flat: dict[str, dict[str, str]]) -> None:
    """Register every entry under both middle-dot spellings (fill-only)."""
    for key, regions in list(flat.items()):
        if _HALF_WIDTH_DOT in key:
            alias = key.replace(_HALF_WIDTH_DOT, _FULL_WIDTH_DOT)
        elif _FULL_WIDTH_DOT in key:
            alias = key.replace(_FULL_WIDTH_DOT, _HALF_WIDTH_DOT)
        else:
            continue
        for region, value in regions.items():
            flat.setdefault(alias, {}).setdefault(region, value)


def _log_coverage(translations: dict[str, Translation]) -> None:
    counts = {
        region: sum(1 for translation in translations.values() if getattr(translation, region))
        for region in REGIONS
    }
    summary = ", ".join(f"{region}: {count}" for region, count in counts.items())
    logger.info("Translation coverage: %d keys (%s)", len(translations), summary)


def normalize_text(text: str) -> str:
    return text.translate(_PUA_REPLACEMENTS)
