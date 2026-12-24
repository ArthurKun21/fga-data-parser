import logging
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from .costume import COSTUME_ID_MIN, Appearances, CostumeLore
from .craft_essence import CraftEssence, CraftEssenceAssets, CraftEssenceSkill
from .enums import CardType, CraftEssenceFlag, NoblePhantasmTarget, ServantFlag
from .mystic_code import Assets, MysticCode
from .servant import (
    AppendPassive,
    AppendPassiveSkill,
    Costume,
    NoblePhantasm,
    Servant,
    ServantAssetGroup,
    ServantAssets,
)
from .skill import Skill, SkillLocked

logger = logging.getLogger(__name__)

# Only these servant types are playable in FGO.
PLAYABLE_TYPES = {"normal", "heroine"}

# releaseConditions condType that pins a skill/NP entry to specific limitCount
# stages (0-4 ascension, 11+ costume). Other cond types (questClear, svtLimit,
# ...) are deliberately not captured.
EQUIP_WITH_TARGET_COSTUME = "equipWithTargetCostume"

# Highest internal limitCount of each ascension (the inverse of
# skill.LIMIT_COUNT_ASCENSION). A skill unlocks, and a gate applies, in every
# ascension whose limitCount reaches it, which is why the 4th ascension (4)
# follows a 3rd-ascension gate (3).
ASCENSION_MAX_LIMIT_COUNT = {1: 0, 2: 2, 3: 3, 4: 4}
# Ascension gates (condNum) that reading is known to hold for: 3 is the only
# one in Atlas data, and 4 (final ascension only) comes out the same either
# way. A gate of 0-2 has never been seen and 5-10 is neither an ascension nor
# a costume id; both are resolved by the rule but flagged (see _resolve_stages).
KNOWN_ASCENSION_GATES = {3, 4}
_INT32_MAX = 2**31 - 1


@dataclass(frozen=True)
class _ServantStages:
    face_ascensions: list[int]
    costumes: dict[int, int | None]

    @property
    def kit_ascensions(self) -> list[int]:
        # Unreleased forms can have skills and NPs before they have any faces.
        return self.face_ascensions or list(ASCENSION_MAX_LIMIT_COUNT)


def playable_servants(raw_servants: list[dict[str, Any]], *, region: str) -> list[dict[str, Any]]:
    """Validate the owner IDs shared by the lore join and stage resolution."""
    if not isinstance(raw_servants, list):
        raise ValueError(f"{region} servant export must be a list")
    playable = []
    seen: set[int] = set()
    for index, raw in enumerate(raw_servants):
        if not isinstance(raw, dict) or not isinstance(raw.get("type"), str):
            raise ValueError(f"{region} servant at index {index}: invalid record or type")
        if raw["type"] not in PLAYABLE_TYPES:
            continue
        owner = raw.get("id")
        if type(owner) is not int or not 0 < owner <= _INT32_MAX or owner in seen:
            raise ValueError(
                f"{region} servant at index {index}: invalid or duplicate id {owner!r}"
            )
        seen.add(owner)
        playable.append(raw)
    if region == "JP" and not playable:
        raise ValueError("JP export contains no playable servants")
    return playable


def build_servants(
    raw_servants: list[dict[str, Any]],
    *,
    region: str = "JP",
    costume_ids: dict[int, dict[int, int]] | None = None,
    appearances: Appearances | None = None,
) -> list[Servant]:
    """Convert raw Atlas servant data into Servant models, sorted by collection number.

    The FGA-facing name fixes and dedupe suffixes only apply to JP names;
    other regions must keep their official text because it feeds the
    translation table as values.

    costume_ids: servant id -> costume id -> battleCharaId (see
    build_costume_ids); without it only ascensions can be resolved.
    appearances: JP evidence keyed by servant id and battleCharaId.
    """
    playable = playable_servants(raw_servants, region=region)
    playable.sort(key=lambda raw: raw.get("collectionNo", 0))

    servant_list: list[Servant] = []

    # To prevent duplicate names
    name_cache: set[str] = set()

    # Transform edges per servant id, used to link alternate forms.
    transform_targets: dict[int, set[int]] = {}

    for raw in playable:
        class_name = raw.get("className", "")
        name = raw.get("name", "")
        if region == "JP":
            name = _fix_name(
                name,
                gender=raw.get("gender", ""),
                class_name=class_name,
                rarity=raw.get("rarity", 0),
            )
            name = _dedupe_name(name, class_name=class_name, seen=name_cache)

        nps = _build_nps(raw.get("noblePhantasms", []))
        raw_skills = _live_entries(raw.get("skills", []))
        skills = _parse_skills(raw_skills)
        servant_id = raw["id"]
        stages = _servant_stages(raw, costume_ids or {})
        # Noble Phantasms carry no unlock threshold; skills unlock at their
        # condLimitCount.
        _resolve_stages(nps, servant_id=servant_id, stages=stages)
        _resolve_stages(
            skills,
            servant_id=servant_id,
            stages=stages,
            unlocks={
                skill.id: raw_skill.get("condLimitCount", 0)
                for skill, raw_skill in zip(skills, raw_skills, strict=True)
            },
        )
        servant = Servant(
            id=servant_id,
            collection_no=raw.get("collectionNo", 0),
            name=name,
            class_name=class_name,
            rarity=raw.get("rarity", 0),
            flag=ServantFlag(raw.get("flag", "")),
            assets=_build_servant_assets(
                raw.get("extraAssets", {}), collection_no=raw.get("collectionNo", 0)
            ),
            gender=raw.get("gender", ""),
            nps=nps,
            skills=skills,
            append_passives=_build_append_passives(raw.get("appendPassive", [])),
            costumes=_build_costumes(
                stages=stages,
                skills=skills,
                nps=nps,
                servant_id=servant_id,
                region=region,
                appearances=appearances or {},
            ),
        )
        _validate_costumes(servant)
        servant_list.append(servant)

        targets = _transform_target_ids(raw)
        if targets:
            transform_targets[servant.id] = targets

    # Both forms reference each other even when the raw data only transforms
    # one way (e.g. Aoko's NP swaps her into a form that never swaps back).
    for servant in servant_list:
        referenced = set(transform_targets.get(servant.id, set()))
        for source_id, ids in transform_targets.items():
            if servant.id in ids:
                referenced.add(source_id)
        servant.alternate_forms_id = sorted(referenced)

    return servant_list


def _validate_costumes(servant: Servant) -> None:
    """Every regional costume and appearance must be addressable in its face maps."""
    faces = servant.assets.faces
    assets = [costume.battle_chara_id for costume in servant.costumes]
    if assets != sorted(map(int, faces.costume)):
        raise ValueError(f"Servant {servant.id}: costume IDs do not match the costume faces")
    for costume in servant.costumes:
        keys = costume.appearance_ascensions
        if keys != sorted(set(keys)) or any(str(key) not in faces.ascension for key in keys):
            raise ValueError(
                f"Servant {servant.id}, asset {costume.battle_chara_id}: invalid appearances {keys}"
            )


def build_mystic_codes(raw_mystic_codes: list[dict[str, Any]]) -> list[MysticCode]:
    """Convert raw Atlas mystic code data into MysticCode models, sorted by id."""
    mystic_code_list: list[MysticCode] = []

    for raw in raw_mystic_codes:
        item_assets = raw.get("extraAssets", {}).get("item", {})
        mystic_code = MysticCode(
            id=raw.get("id", 0),
            name=raw.get("name", ""),
            assets=Assets(
                male=item_assets.get("male", ""),
                female=item_assets.get("female", ""),
            ),
            skills=_parse_skills(raw.get("skills", []), num_from_index=True),
        )
        mystic_code_list.append(mystic_code)

    mystic_code_list.sort(key=lambda mystic_code: mystic_code.id)
    return mystic_code_list


def build_craft_essences(raw_equips: list[dict[str, Any]]) -> list[CraftEssence]:
    """Convert raw Atlas craft essence data into CraftEssence models.

    Sorted by collection number.
    """
    craft_essence_list: list[CraftEssence] = []

    for raw in raw_equips:
        craft_essence = CraftEssence(
            id=raw.get("id", 0),
            collection_no=raw.get("collectionNo", 0),
            name=raw.get("name", ""),
            original_name=raw.get("originalName", ""),
            type=raw.get("type", ""),
            flag=CraftEssenceFlag(raw.get("flag", "")),
            rarity=raw.get("rarity", 0),
            cost=raw.get("cost", 0),
            assets=_build_craft_essence_assets(raw.get("extraAssets", {})),
            atk_max=raw.get("atkMax", 0),
            hp_max=raw.get("hpMax", 0),
            skills=_build_craft_essence_skills(raw.get("skills", [])),
        )
        craft_essence_list.append(craft_essence)

    craft_essence_list.sort(key=lambda craft_essence: craft_essence.collection_no)
    return craft_essence_list


def build_costume_ids(lore_servants: list[dict[str, Any]]) -> dict[int, dict[int, int]]:
    """Map servant id -> costume id -> battleCharaId from the nice_servant_lore export."""
    return build_costume_lore(lore_servants).ids


def build_costume_lore(lore_servants: list[dict[str, Any]]) -> CostumeLore:
    """Validate the JP title and asset together before discarding the profile."""
    costume_ids: dict[int, dict[int, int]] = {}
    titles: dict[int, dict[int, str]] = {}
    for index, raw in enumerate(lore_servants):
        if not isinstance(raw, dict):
            raise ValueError(f"Invalid JP lore servant at index {index}")
        owner = raw.get("id")
        profile = raw.get("profile", {})
        if not isinstance(profile, dict) or not isinstance(profile.get("costume", {}), dict):
            raise ValueError(f"Servant {owner}: invalid profile or profile.costume mapping")
        if "costume" not in profile and (faces := servant_faces(raw).get("costume")):
            raise ValueError(f"Servant {owner}, assets {list(faces)}: missing JP profile.costume")
        for key, costume in profile.get("costume", {}).items():
            if not isinstance(costume, dict):
                raise ValueError(f"Servant {owner}, asset {key}: invalid costume registration")
            cid, asset = costume.get("id"), costume.get("battleCharaId")
            context = f"Servant {owner}, costume {cid}, asset {asset}"
            if (
                type(owner) is not int
                or not 0 < owner <= _INT32_MAX
                or type(cid) is not int
                or not COSTUME_ID_MIN <= cid <= _INT32_MAX
                or type(asset) is not int
                or not 4 < asset <= _INT32_MAX
            ):
                raise ValueError(f"{context}: invalid registration")
            if key != str(asset):
                raise ValueError(
                    f"{context}: profile.costume key {key!r} disagrees with battleCharaId"
                )
            costumes = costume_ids.setdefault(owner, {})
            if cid in costumes or asset in costumes.values():
                raise ValueError(f"{context}: duplicate registration")
            name = costume.get("name")
            if not isinstance(name, str) or not name.strip():
                raise ValueError(f"{context}: missing or invalid JP profile.costume.name")
            costumes[cid] = asset
            titles.setdefault(owner, {})[cid] = name
    return CostumeLore(costume_ids, titles)


def _build_craft_essence_assets(extra_assets: dict[str, Any]) -> CraftEssenceAssets:
    def equip_images(group: str) -> dict[str, str]:
        return extra_assets.get(group, {}).get("equip", {})

    return CraftEssenceAssets(
        chara_graph=equip_images("charaGraph"),
        faces=equip_images("faces"),
        equip_face=equip_images("equipFace"),
    )


def _build_craft_essence_skills(raw_skills: list[dict[str, Any]]) -> list[CraftEssenceSkill]:
    skills: list[CraftEssenceSkill] = []
    for raw in raw_skills:
        skill = CraftEssenceSkill(
            id=raw.get("id", 0),
            name=raw.get("name", ""),
            original_name=raw.get("originalName", ""),
            detail=raw.get("detail", ""),
        )
        skills.append(skill)
    return skills


def _fix_name(name: str, *, gender: str, class_name: str, rarity: int) -> str:
    """Apply manual name fixes so names match what FGA expects."""
    # Atlas spells it "Altria"; use the official "Artoria" localization.
    if "Altria" in name:
        name = name.replace("Altria", "Artoria")

    # The summer version of BB shares the base name in the data.
    if name == "BB" and rarity == 5:
        name = "BB (Summer)"

    # The female Kishinami Hakuno (Caster) is better known as Hakunon.
    if name == "Kishinami Hakuno" and gender == "female":
        name = "Kishinami Hakunon"

    # Summer Ereshkigal ships under her beast class name.
    if name == "Ereshkigal" and class_name == "beastEresh":
        name = "Ereshkigal (Summer)"

    return name


def _dedupe_name(name: str, *, class_name: str, seen: set[str]) -> str:
    """Ensure a unique name by suffixing the servant's class until it is."""
    if name not in seen:
        seen.add(name)
        return name

    candidate = f"{name} ({class_name})"
    counter = 2
    while candidate in seen:
        candidate = f"{name} ({class_name}) {counter}"
        counter += 1
    seen.add(candidate)
    return candidate


def _build_servant_assets(extra_assets: dict[str, Any], *, collection_no: int) -> ServantAssets:
    def asset_group(group: str) -> ServantAssetGroup:
        group_assets = extra_assets.get(group, {})
        return ServantAssetGroup(
            ascension=group_assets.get("ascension", {}),
            costume=group_assets.get("costume", {}),
            transform_group=group_assets.get("transformGroup", {}),
        )

    chara_graph = asset_group("charaGraph")
    # Special case: servants without a collection number are not obtainable
    # yet (upcoming or NPC-only), so skip their card art.
    if collection_no == 0:
        chara_graph = ServantAssetGroup()

    return ServantAssets(
        chara_graph=chara_graph,
        faces=asset_group("faces"),
        commands=asset_group("commands"),
        status=asset_group("status"),
    )


def _build_append_passives(raw_append_passives: list[dict[str, Any]]) -> list[AppendPassive]:
    append_passives: list[AppendPassive] = []
    for raw in raw_append_passives:
        skill = raw.get("skill", {})
        append_passive = AppendPassive(
            num=raw.get("num", 0),
            skill=AppendPassiveSkill(
                id=skill.get("id", 0),
                num=skill.get("num", 0),
                name=skill.get("name", ""),
                original_name=skill.get("originalName", ""),
                detail=skill.get("detail", ""),
                icon=skill.get("icon", ""),
            ),
        )
        append_passives.append(append_passive)
    return append_passives


def _live_entries(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The skills or noble Phantasms that are live.

    An empty functions list marks a placeholder that is not live yet (a newly
    released servant's kit, or a pending upgrade), which is dropped.
    """
    return [entry for entry in entries if entry.get("functions")]


def _build_nps(raw_nps: list[dict[str, Any]]) -> list[NoblePhantasm]:
    """Convert raw Atlas NP dicts into NoblePhantasm models.

    NPs with an empty functions list are placeholders for not-yet-live entries
    (newly released servants ship them while still locked) and are dropped.
    """
    nps: list[NoblePhantasm] = []
    for raw in _live_entries(raw_nps):
        np = NoblePhantasm(
            id=raw.get("id", 0),
            num=raw.get("num", 0),
            name=raw.get("name", ""),
            detail=raw.get("detail", ""),
            card_type=CardType.from_atlas(raw.get("card", "")),
            targets=_noble_phantasm_targets(raw),
            # The top-level releaseConditions alone drop conditions that the
            # per-entry npSvts list still carries, so both are scanned.
            locked=_equip_costume_locks(
                [raw.get("releaseConditions")]
                + [svt.get("releaseConditions") for svt in raw.get("npSvts", [])]
            ),
        )
        nps.append(np)
    return nps


def _noble_phantasm_targets(raw_np: dict[str, Any]) -> list[NoblePhantasmTarget]:
    """Mark NPs that swap the servant into an alternate form after firing."""
    for function in raw_np.get("functions", []):
        if function.get("funcType", "") == "transformServant":
            return [NoblePhantasmTarget.NOBLE_PHANTASM_TARGET_TRANSFORM]
    return []


def _equip_costume_locks(
    release_conditions: list[list[dict[str, Any]] | None],
) -> list[SkillLocked]:
    """Collect the stage gates an entry is pinned to, sorted; empty = ungated.

    Conditions are OR'd across skillSvts/npSvts entries; within one entry's list
    they can be AND'd with other cond types (observed: questClear), which are
    ignored here. Costumes occupy limitCounts 11+, ascensions 0-4.
    """
    locks: dict[int, SkillLocked] = {}
    for conditions in release_conditions:
        for condition in conditions or []:
            if condition.get("condType") == EQUIP_WITH_TARGET_COSTUME:
                limit_count = condition["condNum"]
                locks[limit_count] = SkillLocked(
                    costume=limit_count if limit_count >= COSTUME_ID_MIN else None,
                    ascension=None if limit_count >= COSTUME_ID_MIN else limit_count,
                )
    return [locks[limit_count] for limit_count in sorted(locks)]


def servant_faces(raw_servant: dict[str, Any]) -> dict[str, Any]:
    owner = raw_servant.get("id")
    assets = raw_servant.get("extraAssets", {})
    faces = assets.get("faces", {}) if isinstance(assets, dict) else None
    if not isinstance(faces, dict) or any(
        not isinstance(faces.get(group, {}), dict) for group in ("costume", "ascension")
    ):
        raise ValueError(f"Servant {owner}: invalid extraAssets.faces")
    # The asset maps keep string keys. An alias like "01" would make a numeric
    # stage point at a missing face or silently overwrite another costume.
    for key in faces.get("ascension", {}):
        if key not in ("1", "2", "3", "4"):
            raise ValueError(f"Servant {owner}: Unknown ascension: {key}")
    for key in faces.get("costume", {}):
        if (
            not isinstance(key, str)
            or not key.isascii()
            or not key.isdecimal()
            or key.startswith("0")
            or len(key) > 10
            or not 4 < int(key) <= _INT32_MAX
        ):
            raise ValueError(f"Servant {owner}: invalid costume face key {key!r}")
    return faces


def _servant_stages(
    raw_servant: dict[str, Any], costume_ids: dict[int, dict[int, int]]
) -> _ServantStages:
    """Collect the stages a servant's skills and NPs are resolved against.

    Ascensions are the keys of its face assets. Costumes are keyed by costume asset key
    (battleCharaId), holding the costume id its skill gates refer to. The id
    comes from the lore export and is None for assets it lists no costume for,
    e.g. an alternate form sharing its base servant's costume (Hyde 600710).
    """
    faces = servant_faces(raw_servant)
    ascensions = sorted(map(int, faces.get("ascension", {})))

    costume_by_asset = {
        battle_chara_id: costume_id
        for costume_id, battle_chara_id in costume_ids.get(raw_servant.get("id", 0), {}).items()
    }
    asset_keys = sorted(map(int, faces.get("costume", {})))
    return _ServantStages(ascensions, {key: costume_by_asset.get(key) for key in asset_keys})


def _ascension_reaches(ascension: int, limit_count: int) -> bool:
    """Whether an ascension's limitCount has reached the given one.

    Raises on an ascension outside 1-4, i.e. an asset key the game has no
    limitCount for.
    """
    max_limit_count = ASCENSION_MAX_LIMIT_COUNT.get(ascension)
    if max_limit_count is None:
        msg = f"Unknown ascension: {ascension!r}"
        raise ValueError(msg)
    return max_limit_count >= limit_count


def _gated_ascensions(ascensions: list[int], gates: set[int]) -> set[int]:
    """The ascensions a set of ascension gates (limitCounts) applies to."""
    return {
        ascension
        for ascension in ascensions
        if any(_ascension_reaches(ascension, gate) for gate in gates)
    }


def _split_gates(locked: list[SkillLocked]) -> tuple[set[int], set[int]]:
    """Split stage gates into ascension gates (limitCounts) and costume ids."""
    return (
        {lock.ascension for lock in locked if lock.ascension is not None},
        {lock.costume for lock in locked if lock.costume is not None},
    )


def _resolve_stages(
    entries: list[Skill | NoblePhantasm],
    *,
    servant_id: int,
    stages: _ServantStages,
    unlocks: dict[int, int] | None = None,
) -> None:
    """Fill in the ascensions and costumes each entry is usable in.

    Entries sharing a slot (num) are resolved together: a gated entry is usable
    exactly where one of its gates applies, and an ungated one wherever it is
    unlocked and no slot sibling is gated, so a gated kit replaces the base
    kit. An ascension gate applies from its ascension on (the 4th follows the
    3rd); a costume gate applies to that costume alone. Costumes sit at the
    final ascension, so unlock thresholds are not applied to them.

    An ascension gate outside KNOWN_ASCENSION_GATES has never been seen in
    Atlas data: it is resolved by the same rule but logged as unverified, and
    a costume gate with no costume to resolve to raises.

    stages.costumes: costume asset key -> costume id (see _servant_stages); a costume
    the lore export has no id for belongs to no gate, so ungated entries stay
    usable in it.
    unlocks: entry id -> the limitCount it unlocks at (skills only).
    """
    unlocks = unlocks or {}
    ascensions, costumes = stages.kit_ascensions, stages.costumes
    every_ascension, every_costume = set(ascensions), set(costumes.values())
    slots: dict[int, list[Skill | NoblePhantasm]] = defaultdict(list)
    for entry in entries:
        slots[entry.num].append(entry)

    for slot in slots.values():
        gates = [_split_gates(entry.locked) for entry in slot]
        for index, entry in enumerate(slot):
            ascension_gates, costume_gates = gates[index]
            for gate in sorted(ascension_gates - KNOWN_ASCENSION_GATES):
                logger.warning(
                    "Servant %d: entry %d is gated to ascension limitCount %d, which no "
                    "Atlas export has shown before (only 3 occurs). It is resolved as "
                    "applying from that ascension on, a reading that is unverified for "
                    "this value",
                    servant_id,
                    entry.id,
                    gate,
                )
            # A costume gate with no costume to resolve to would silently
            # misplace the whole slot, so it fails loudly instead.
            if missing := costume_gates - every_costume:
                raise ValueError(
                    f"Servant {servant_id}: entry {entry.id} is gated to costume id(s) "
                    f"{sorted(missing)} that none of its costume assets resolve to; if "
                    "the costume is new, the cached nice_servant_lore.json is probably "
                    "stale (re-run with --force)"
                )
            gated = bool(ascension_gates or costume_gates)
            siblings = gates[:index] + gates[index + 1 :]
            sibling_ascensions = {gate for other_gates, _ in siblings for gate in other_gates}
            sibling_costumes = {
                costume_id for _, other_costumes in siblings for costume_id in other_costumes
            }

            # A gated entry is usable exactly where its own gates apply; an
            # ungated one wherever no slot sibling is gated.
            usable = (
                _gated_ascensions(ascensions, ascension_gates)
                if gated
                else every_ascension - _gated_ascensions(ascensions, sibling_ascensions)
            )
            usable_costumes = costume_gates if gated else every_costume - sibling_costumes
            unlocked_at = unlocks.get(entry.id, 0)
            entry.ascensions = [
                ascension
                for ascension in ascensions
                if ascension in usable and _ascension_reaches(ascension, unlocked_at)
            ]
            entry.costumes = sorted(
                asset_key
                for asset_key, costume_id in costumes.items()
                if costume_id in usable_costumes
            )


def _build_costumes(
    *,
    stages: _ServantStages,
    skills: list[Skill],
    nps: list[NoblePhantasm],
    servant_id: int,
    region: str,
    appearances: Appearances,
) -> list[Costume]:
    """Use regional kits and restrict JP appearance matches to real faces."""
    # Resolved skill ascensions include unlock thresholds. Compare the gates
    # directly because costumes always have the final ascension's unlocks.
    ascensions = stages.kit_ascensions
    gates = [_split_gates(entry.locked) for entry in [*skills, *nps] if entry.locked]
    gated_stages = [(_gated_ascensions(ascensions, limits), ids) for limits, ids in gates]
    has_ascension_gates = any(limits for limits, _ in gates)

    result = []
    for asset, costume_id in stages.costumes.items():
        matching = []
        if has_ascension_gates:
            matching = [
                ascension
                for ascension in ascensions
                if all((ascension in keys) == (costume_id in ids) for keys, ids in gated_stages)
            ]
        match = appearances.get((servant_id, asset))
        evidence = match.stages if match and costume_id is not None else ()
        compatible = [key for key in stages.face_ascensions if key in evidence]
        if evidence and not compatible:
            logger.warning(
                "%s servant %d, costume %s, asset %d: no face stage matching %s",
                region,
                servant_id,
                costume_id,
                asset,
                evidence,
            )
        result.append(
            Costume(
                battle_chara_id=asset,
                costume_id=costume_id or 0,
                ascensions=matching,
                skill_ids=[skill.id for skill in skills if asset in skill.costumes],
                np_ids=[np.id for np in nps if asset in np.costumes],
                appearance_ascensions=compatible,
            )
        )
    return result


def _transform_target_ids(raw_servant: dict[str, Any]) -> set[int]:
    """Collect the servant ids this servant's skills and NPs transform it into.

    Self-transforms (the target is the servant's own id, e.g. ascension swaps)
    are not alternate forms.
    """
    servant_id = raw_servant.get("id", 0)
    targets: set[int] = set()
    groups = [raw_servant.get("skills", []), raw_servant.get("noblePhantasms", [])]
    for group in groups:
        for entry in group:
            for function in entry.get("functions", []):
                if function.get("funcType", "") != "transformServant":
                    continue
                svals: list[dict[str, Any]] = function.get("svals", [])
                if not svals:
                    continue
                target_id = svals[0].get("Value", 0)
                if target_id and target_id != servant_id:
                    targets.add(target_id)
    return targets


def _parse_skills(
    raw_skills: list[dict[str, Any]],
    *,
    num_from_index: bool = False,
) -> list[Skill]:
    """Convert raw Atlas skill dicts into Skill models.

    num_from_index: mystic code skills all report num 0 in the Atlas export
    (an Atlas bug), so their position is used as the skill number instead.

    Skills with an empty functions list are placeholders for not-yet-live
    entries (newly released servants ship them while still locked) and are
    dropped; numbering stays contiguous over the kept skills.

    The stages each skill is usable in depend on the whole servant, so they
    start empty here and are resolved by build_servants.
    """
    skill_list: list[Skill] = []
    for index, raw in enumerate(_live_entries(raw_skills)):
        skill = Skill.create(
            id=raw.get("id", 0),
            num=index if num_from_index else raw.get("num", 0),
            name=raw.get("name", ""),
            detail=raw.get("detail", ""),
            icon=raw.get("icon", ""),
            cooldown=raw.get("coolDown", []),
            scripts=raw.get("script", {}),
            functions=raw.get("functions", []),
            locked=_equip_costume_locks(
                [entry.get("releaseConditions") for entry in raw.get("skillSvts", [])]
            ),
        )
        skill_list.append(skill)
    return skill_list
