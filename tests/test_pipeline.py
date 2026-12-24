import logging
from typing import Any

import pytest

from fga_data_parser.costume import resolve_appearances
from fga_data_parser.craft_essence import CraftEssenceAssets, CraftEssenceSkill
from fga_data_parser.enums import (
    CardType,
    CraftEssenceFlag,
    NoblePhantasmTarget,
    ServantFlag,
    SkillTarget,
)
from fga_data_parser.mystic_code import Assets
from fga_data_parser.pipeline import (
    ASCENSION_MAX_LIMIT_COUNT,
    build_costume_ids,
    build_craft_essences,
    build_mystic_codes,
    build_servants,
)
from fga_data_parser.servant import (
    AppendPassive,
    AppendPassiveSkill,
    Servant,
    ServantAssetGroup,
    ServantAssets,
)
from fga_data_parser.skill import (
    LIMIT_COUNT_ASCENSION,
    Choice2Detail,
    ScriptFunction,
    Skill,
    SkillLocked,
)


def make_servant(**overrides: Any) -> dict[str, Any]:
    servant = {
        "id": 100100,
        "collectionNo": 1,
        "type": "normal",
        "name": "Altria Pendragon",
        "className": "saber",
        "gender": "female",
        "rarity": 5,
        "flag": "normal",
        "extraAssets": {
            "charaGraph": {
                "ascension": {"1": "chara_graph_1.png"},
                "costume": {"100100": "chara_graph_costume.png"},
            },
            "faces": {"ascension": {"1": "face_1.png"}},
            "commands": {"ascension": {"1": "command_1.png"}},
            "status": {"ascension": {"1": "status_1.png"}},
        },
        "appendPassive": [
            {
                "num": 1,
                "skill": {
                    "id": 3001000,
                    "num": 0,
                    "name": "Append Skill",
                    "originalName": "Append Skill",
                    "detail": "Detail text.",
                    "icon": "append_icon.png",
                },
            }
        ],
        "noblePhantasms": [
            {
                "id": 100101,
                "num": 1,
                "name": "Excalibur",
                "detail": "Deal heavy damage to all enemies.",
                "card": "2",
                "functions": live_functions(),
            }
        ],
        "skills": [],
    }
    servant.update(overrides)
    return servant


def make_mystic_code(**overrides: Any) -> dict[str, Any]:
    mystic_code = {
        "id": 200,
        "name": "Chaldea Uniform",
        "extraAssets": {"item": {"male": "male.png", "female": "female.png"}},
        "skills": [
            {
                "id": 9,
                "num": 0,
                "name": "Overload",
                "detail": "Detail.",
                "icon": "icon.png",
                "coolDown": [8, 7, 6, 5, 4, 3, 2, 1],
                "priority": 0,
                "script": {},
                "functions": live_functions(),
            }
        ],
    }
    mystic_code.update(overrides)
    return mystic_code


def transform_skill(target_id: int) -> dict[str, Any]:
    return {
        "id": 1,
        "num": 1,
        "name": "Transform",
        "detail": "Detail.",
        "icon": "icon.png",
        "coolDown": [7],
        "script": {},
        "functions": [
            {
                "funcType": "transformServant",
                "funcTargetType": "self",
                "svals": [{"Value": target_id}],
            }
        ],
    }


def transform_np(target_id: int) -> dict[str, Any]:
    return {
        "id": 1,
        "num": 1,
        "name": "Transform NP",
        "card": "1",
        "functions": [
            {
                "funcType": "transformServant",
                "funcTargetType": "self",
                "svals": [{"Value": target_id}],
            }
        ],
    }


def live_functions() -> list[dict[str, Any]]:
    # Every live skill/NP in the export carries at least one function; entries
    # with none are not-yet-released placeholders and get dropped when parsing.
    return [{"funcType": "damage", "funcTargetType": "enemy"}]


def costume_condition(cond_num: int, *, cond_group: int = 0) -> dict[str, Any]:
    return {
        "idx": 1,
        "condType": "equipWithTargetCostume",
        "condTargetId": 800100,
        "condNum": cond_num,
        "condGroup": cond_group,
    }


def skill_svts_entry(svt_id: int, release_conditions: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "svtId": svt_id,
        "num": 1,
        "priority": 1,
        "strengthStatus": 0,
        "releaseConditions": release_conditions,
    }


# Costume ids of the stage_servant fixture and the asset keys they resolve to.
COSTUME_IDS = {100100: {12: 100120, 13: 100130}}


def stage_servant(**overrides: Any) -> dict[str, Any]:
    """The fixture servant with all four ascensions and two costumes to resolve against."""
    return make_servant(
        extraAssets={
            "faces": {
                "ascension": {str(number): f"face_{number}.png" for number in (1, 2, 3, 4)},
                "costume": {str(key): f"face_{key}.png" for key in COSTUME_IDS[100100].values()},
            }
        },
        **overrides,
    )


def stage_skill(
    skill_id: int,
    num: int,
    *,
    cond_limit_count: int = 0,
    gates: list[int] | None = None,
) -> dict[str, Any]:
    """A live skill of the fixture servant; gates are equipWithTargetCostume condNums."""
    conditions = [costume_condition(gate) for gate in gates or []]
    return {
        "id": skill_id,
        "num": num,
        "name": "Skill",
        "detail": "Detail.",
        "icon": "icon.png",
        "coolDown": [8],
        "script": {},
        "functions": live_functions(),
        "condLimitCount": cond_limit_count,
        "skillSvts": [skill_svts_entry(100100, conditions)],
    }


def _stages(entries: list[Skill]) -> list[tuple[int, list[int], list[int]]]:
    return [(entry.id, entry.ascensions, entry.costumes) for entry in entries]


def _costume_kits(servant: Servant) -> list[tuple[int, int, list[int], list[int], list[int]]]:
    return [
        (
            costume.battle_chara_id,
            costume.costume_id,
            costume.ascensions,
            costume.skill_ids,
            costume.np_ids,
        )
        for costume in servant.costumes
    ]


def test_filters_out_non_playable_servants() -> None:
    servants = build_servants([make_servant(type="enemy"), make_servant(id=2)])

    assert [servant.id for servant in servants] == [2]


def test_sorts_by_collection_number() -> None:
    servants = build_servants(
        [
            make_servant(id=2, collectionNo=10),
            make_servant(id=1, collectionNo=2),
        ]
    )

    assert [servant.collection_no for servant in servants] == [2, 10]


def test_maps_numeric_card_values() -> None:
    (servant,) = build_servants([make_servant()])

    assert servant.nps[0].card_type is CardType.BUSTER
    assert servant.nps[0].card_type == "buster"
    assert servant.nps[0].targets == []


def test_np_parses_detail() -> None:
    (servant,) = build_servants([make_servant()])

    assert servant.nps[0].detail == "Deal heavy damage to all enemies."


def test_np_missing_detail_defaults_to_empty() -> None:
    raw_np = {"id": 600712, "num": 1, "name": "Live NP", "card": "2", "functions": live_functions()}

    (servant,) = build_servants([make_servant(noblePhantasms=[raw_np])])

    assert servant.nps[0].detail == ""


def test_np_with_transform_function_is_marked() -> None:
    (servant,) = build_servants([make_servant(noblePhantasms=[transform_np(2501500)])])

    assert servant.nps[0].targets == [NoblePhantasmTarget.NOBLE_PHANTASM_TARGET_TRANSFORM]


def test_np_collects_stage_locks_from_top_level_and_np_svts() -> None:
    # Mash-shaped: the top-level releaseConditions drop condNum 12, which the
    # per-entry npSvts list still carries.
    raw_np = {
        "id": 800105,
        "num": 1,
        "name": "Mold Camelot",
        "card": "2",
        "functions": live_functions(),
        "releaseConditions": [costume_condition(13)],
        "npSvts": [
            {
                "svtId": 800100,
                "releaseConditions": [costume_condition(12), costume_condition(13)],
            }
        ],
    }

    (servant,) = build_servants([stage_servant(noblePhantasms=[raw_np])], costume_ids=COSTUME_IDS)

    assert servant.nps[0].locked == [SkillLocked(costume=12), SkillLocked(costume=13)]


def test_np_collects_stage_locks_without_np_svts() -> None:
    # Melusine-shaped: dragon ascension (3) OR costume stage (13).
    raw_np = {
        "id": 304802,
        "num": 1,
        "name": "Hollow Heart Albion",
        "card": "1",
        "functions": live_functions(),
        "releaseConditions": [costume_condition(3), costume_condition(13, cond_group=1)],
    }

    (servant,) = build_servants([stage_servant(noblePhantasms=[raw_np])], costume_ids=COSTUME_IDS)

    assert servant.nps[0].locked == [SkillLocked(ascension=3), SkillLocked(costume=13)]


def test_np_without_release_conditions_has_no_locks() -> None:
    (servant,) = build_servants([make_servant()])

    assert servant.nps[0].locked == []


def test_excludes_nps_without_functions() -> None:
    # 600710-shaped: the first NP ships as a placeholder while the second is live.
    placeholder_np = {
        "id": 600711,
        "num": 0,
        "name": "Placeholder NP",
        "card": "1",
        "functions": [],
    }
    live_np = {
        "id": 600712,
        "num": 1,
        "name": "Live NP",
        "card": "2",
        "functions": live_functions(),
    }

    (servant,) = build_servants([make_servant(noblePhantasms=[placeholder_np, live_np])])

    assert [np.id for np in servant.nps] == [600712]


def test_np_missing_functions_key_is_dropped() -> None:
    # The export carries the key on every entry today; absence counts as empty.
    raw_np = {"id": 600711, "num": 0, "name": "Placeholder NP", "card": "1"}

    (servant,) = build_servants([make_servant(noblePhantasms=[raw_np])])

    assert servant.nps == []


def test_excludes_skills_without_functions() -> None:
    # A placeholder skill stays excluded even when release conditions are
    # pinned to it; only the live skill survives.
    placeholder_skill = {
        "id": 999999,
        "num": 2,
        "name": "Placeholder",
        "detail": "Detail.",
        "icon": "icon.png",
        "coolDown": [8],
        "script": {},
        "functions": [],
        "skillSvts": [skill_svts_entry(100100, [costume_condition(13)])],
    }

    (servant,) = build_servants([make_servant(skills=[transform_skill(505600), placeholder_skill])])

    assert [skill.id for skill in servant.skills] == [1]


def test_fully_locked_servant_parses_with_no_skills_and_nps() -> None:
    # 600710-style new release: every skill and NP is still a placeholder.
    raw_skill = {**transform_skill(505600), "functions": []}
    raw_np = {**transform_np(505600), "functions": []}

    (servant,) = build_servants([make_servant(skills=[raw_skill], noblePhantasms=[raw_np])])

    assert servant.skills == []
    assert servant.nps == []


def test_alternate_forms_reference_each_other() -> None:
    servants = build_servants(
        [
            make_servant(id=505700, collectionNo=0, skills=[transform_skill(505600)]),
            make_servant(id=505600, collectionNo=467, skills=[transform_skill(505700)]),
        ]
    )

    assert [servant.alternate_forms_id for servant in servants] == [[505600], [505700]]


def test_one_way_np_transform_gets_reverse_reference() -> None:
    servants = build_servants(
        [
            make_servant(id=2501400, collectionNo=413, noblePhantasms=[transform_np(2501500)]),
            make_servant(id=2501500, collectionNo=0),
        ]
    )

    by_id = {servant.id: servant for servant in servants}

    assert by_id[2501400].alternate_forms_id == [2501500]
    assert by_id[2501500].alternate_forms_id == [2501400]


def test_self_transform_is_not_an_alternate_form() -> None:
    (servant,) = build_servants([make_servant(id=205000, skills=[transform_skill(205000)])])

    assert servant.alternate_forms_id == []


def test_builds_servant_assets_and_append_passives() -> None:
    (servant,) = build_servants([make_servant()])

    assert servant.flag is ServantFlag.NORMAL
    assert servant.gender == "female"
    assert servant.assets == ServantAssets(
        chara_graph=ServantAssetGroup(
            ascension={"1": "chara_graph_1.png"},
            costume={"100100": "chara_graph_costume.png"},
        ),
        faces=ServantAssetGroup(ascension={"1": "face_1.png"}, costume={}),
        commands=ServantAssetGroup(ascension={"1": "command_1.png"}, costume={}),
        status=ServantAssetGroup(ascension={"1": "status_1.png"}, costume={}),
    )
    assert servant.append_passives == [
        AppendPassive(
            num=1,
            skill=AppendPassiveSkill(
                id=3001000,
                num=0,
                name="Append Skill",
                original_name="Append Skill",
                detail="Detail text.",
                icon="append_icon.png",
            ),
        )
    ]


def test_servant_missing_asset_groups_default_to_empty() -> None:
    (servant,) = build_servants([make_servant(extraAssets={})])

    assert servant.assets == ServantAssets(
        chara_graph=ServantAssetGroup(ascension={}, costume={}),
        faces=ServantAssetGroup(ascension={}, costume={}),
        commands=ServantAssetGroup(ascension={}, costume={}),
        status=ServantAssetGroup(ascension={}, costume={}),
    )


def test_servant_transform_group_assets_are_captured() -> None:
    (servant,) = build_servants(
        [
            make_servant(
                extraAssets={
                    "faces": {
                        "ascension": {"1": "face_1.png"},
                        "transformGroup": {"505731": "face_transform.png"},
                    }
                }
            )
        ]
    )

    assert servant.assets.faces == ServantAssetGroup(
        ascension={"1": "face_1.png"},
        costume={},
        transform_group={"505731": "face_transform.png"},
    )


def test_servant_unknown_flag_raises() -> None:
    with pytest.raises(ValueError, match="is not a valid ServantFlag"):
        build_servants([make_servant(flag="svtSomethingNew")])


def test_servant_without_collection_number_skips_chara_graph() -> None:
    (servant,) = build_servants([make_servant(collectionNo=0)])

    assert servant.assets.chara_graph == ServantAssetGroup()
    assert servant.assets.faces == ServantAssetGroup(ascension={"1": "face_1.png"}, costume={})
    assert servant.assets.commands == ServantAssetGroup(
        ascension={"1": "command_1.png"}, costume={}
    )
    assert servant.assets.status == ServantAssetGroup(ascension={"1": "status_1.png"}, costume={})


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({"name": "Altria Pendragon (Lily)"}, "Artoria Pendragon (Lily)"),
        ({"name": "BB", "rarity": 5, "className": "mooncancer"}, "BB (Summer)"),
        ({"name": "BB", "rarity": 4, "className": "mooncancer"}, "BB"),
        (
            {"name": "Kishinami Hakuno", "gender": "female", "className": "caster"},
            "Kishinami Hakunon",
        ),
        (
            {"name": "Kishinami Hakuno", "gender": "male", "className": "mooncancer"},
            "Kishinami Hakuno",
        ),
        ({"name": "Ereshkigal", "className": "beastEresh"}, "Ereshkigal (Summer)"),
        ({"name": "Ereshkigal", "className": "lancer"}, "Ereshkigal"),
    ],
)
def test_name_fixes(overrides: dict[str, Any], expected: str) -> None:
    (servant,) = build_servants([make_servant(**overrides)])

    assert servant.name == expected


def test_duplicate_names_get_class_suffix() -> None:
    servants = build_servants(
        [
            make_servant(id=1, name="Same Name"),
            make_servant(id=2, name="Same Name"),
        ]
    )

    assert [servant.name for servant in servants] == ["Same Name", "Same Name (saber)"]


def test_name_fixes_apply_only_to_jp() -> None:
    # Non-JP outputs feed the translation table as values; NA really does
    # ship "Altria" and the official text must survive untouched.
    (servant,) = build_servants([make_servant()], region="NA")

    assert servant.name == "Altria Pendragon"


def test_name_dedupe_applies_only_to_jp() -> None:
    servants = build_servants(
        [
            make_servant(id=1, name="Same Name"),
            make_servant(id=2, name="Same Name"),
        ],
        region="NA",
    )

    assert [servant.name for servant in servants] == ["Same Name", "Same Name"]


def test_repeated_duplicates_stay_unique() -> None:
    servants = build_servants(
        [
            make_servant(id=1, name="Same Name"),
            make_servant(id=2, name="Same Name"),
            make_servant(id=3, name="Same Name"),
        ]
    )

    assert [servant.name for servant in servants] == [
        "Same Name",
        "Same Name (saber)",
        "Same Name (saber) 2",
    ]


def test_parses_servant_skills() -> None:
    raw_skill = {
        "id": 9,
        "num": 2,
        "name": "Charisma B",
        "detail": "Increases allies' attack.",
        "icon": "icon.png",
        "coolDown": [7, 6, 5, 4, 3, 2, 1],
        "priority": 0,
        "script": {},
        "functions": [{"funcType": "addState", "funcTargetType": "ptAll"}],
    }

    (servant,) = build_servants([make_servant(skills=[raw_skill])])

    skill = servant.skills[0]
    assert isinstance(skill, Skill)
    assert skill.id == 9
    assert skill.num == 2
    assert skill.name == "Charisma B"
    assert skill.detail == "Increases allies' attack."
    assert skill.cooldown == 7
    assert skill.functions == [ScriptFunction(target=SkillTarget.TARGET_ALL)]
    assert skill.locked == []


def test_skill_unnamed_choice_buttons_fall_back_to_buff_details() -> None:
    # Jade Rabbit 2301100-shaped: art-only buttons without "name", labels
    # resolved from the buffs of the functions gated to each button index.
    raw_skill = {
        "id": 2535550,
        "num": 2,
        "name": "望月に踊る A",
        "detail": "Detail.",
        "icon": "icon.png",
        "coolDown": [8, 7, 6, 5, 4, 3, 2, 1, 0, 0],
        "priority": 0,
        "script": {
            "SelectAddInfo": [
                {
                    "title": "宝具タイプを選択してください",
                    "btn": [
                        {"conds": [{"cond": "NONE"}], "image": "btn_select_003"},
                        {"conds": [{"cond": "NONE"}], "image": "btn_select_004"},
                    ],
                }
            ]
        },
        "functions": [
            {
                "funcId": 22872,
                "funcType": "addStateShort",
                "funcTargetType": "self",
                "svals": [{"Rate": 1000, "ActSelectIndex": 0}],
                "buffs": [
                    {
                        "id": 5911,
                        "name": "月下",
                        "type": "tdTypeChangeBuster",
                        "detail": "宝具を全体攻撃宝具に変更する",
                    }
                ],
            },
            {
                "funcId": 22871,
                "funcType": "addStateShort",
                "funcTargetType": "self",
                "svals": [{"Rate": 1000, "ActSelectIndex": 1}],
                "buffs": [
                    {
                        "id": 5910,
                        "name": "日輪",
                        "type": "tdTypeChangeArts",
                        "detail": "宝具を単体攻撃宝具に変更する",
                    }
                ],
            },
        ],
    }

    (servant,) = build_servants([make_servant(skills=[raw_skill])])

    skill = servant.skills[0]
    assert isinstance(skill, Skill)
    assert skill.functions == [
        ScriptFunction(
            target=SkillTarget.CHOICE_2,
            choice2=Choice2Detail(
                detail="宝具タイプを選択してください",
                option_a="宝具を全体攻撃宝具に変更する",
                option_b="宝具を単体攻撃宝具に変更する",
            ),
        )
    ]


def test_skill_collects_costume_locks() -> None:
    # Mash-shaped: the gated skill's skillSvts entries pin it to the Ortenaus
    # costumes; the AND'd questClear condition is deliberately ignored.
    raw_skill = {
        "id": 459550,
        "num": 1,
        "name": "Bunker Bolt A",
        "detail": "Detail.",
        "icon": "icon.png",
        "coolDown": [8],
        "script": {},
        "functions": live_functions(),
        "skillSvts": [
            skill_svts_entry(
                800100,
                [
                    costume_condition(13),
                    {
                        "idx": 2,
                        "condType": "questClear",
                        "condTargetId": 3000124,
                        "condNum": 4,
                        "condGroup": 0,
                    },
                ],
            ),
            skill_svts_entry(800100, [costume_condition(12)]),
            skill_svts_entry(9942770, []),
        ],
    }

    (servant,) = build_servants([stage_servant(skills=[raw_skill])], costume_ids=COSTUME_IDS)

    assert servant.skills[0].locked == [SkillLocked(costume=12), SkillLocked(costume=13)]


def test_skill_collects_locks_across_cond_groups() -> None:
    # Melusine-shaped: one entry gated to the dragon ascension (3) OR the
    # costume stage (13).
    raw_skill = {
        "id": 888575,
        "num": 3,
        "name": "Ray Horizon A",
        "detail": "Detail.",
        "icon": "icon.png",
        "coolDown": [8],
        "script": {},
        "functions": live_functions(),
        "skillSvts": [
            skill_svts_entry(304800, [costume_condition(3), costume_condition(13, cond_group=1)]),
        ],
    }

    (servant,) = build_servants([stage_servant(skills=[raw_skill])], costume_ids=COSTUME_IDS)

    assert servant.skills[0].locked == [SkillLocked(ascension=3), SkillLocked(costume=13)]


@pytest.mark.parametrize(
    ("num", "cond_limit_count", "ascensions"),
    [
        (1, 0, [1, 2, 3, 4]),
        (2, 1, [2, 3, 4]),
        (3, 3, [3, 4]),
        # 30 servants unlock their 3rd skill only at the final ascension.
        (3, 4, [4]),
        # Mash's 3rd skill unlocks at the 2nd ascension.
        (3, 2, [2, 3, 4]),
    ],
)
def test_skills_unlock_at_their_cond_limit_count(
    num: int, cond_limit_count: int, ascensions: list[int]
) -> None:
    raw_skill = stage_skill(1, num, cond_limit_count=cond_limit_count)

    (servant,) = build_servants([stage_servant(skills=[raw_skill])], costume_ids=COSTUME_IDS)

    # Without a gated sibling the skill is usable in every costume as well.
    assert (servant.skills[0].ascensions, servant.skills[0].costumes) == (
        ascensions,
        [100120, 100130],
    )


def test_ascension_tables_are_two_views_of_one_mapping() -> None:
    assert sorted(LIMIT_COUNT_ASCENSION) == [0, 1, 2, 3, 4]
    for ascension, max_limit_count in ASCENSION_MAX_LIMIT_COUNT.items():
        reached = [
            limit_count
            for limit_count, mapped in LIMIT_COUNT_ASCENSION.items()
            if mapped == ascension
        ]

        assert max(reached) == max_limit_count


def test_ascension_gated_kit_replaces_the_base_kit() -> None:
    # U-Olga Marie-shaped: both kits carry the usual 0/1/3 unlock thresholds
    # and the gated one takes over from ascension 3 on - the 4th follows.
    unlocks = ((1, 0), (2, 1), (3, 3))
    base = [stage_skill(num, num, cond_limit_count=cond) for num, cond in unlocks]
    gated = [stage_skill(num + 3, num, cond_limit_count=cond, gates=[3]) for num, cond in unlocks]

    (servant,) = build_servants([stage_servant(skills=base + gated)], costume_ids=COSTUME_IDS)

    assert _stages(servant.skills) == [
        (1, [1, 2], [100120, 100130]),
        (2, [2], [100120, 100130]),
        # The base 3rd skill only unlocks where the gated one already took over.
        (3, [], [100120, 100130]),
        (4, [3, 4], []),
        (5, [3, 4], []),
        (6, [3, 4], []),
    ]
    # Both costumes keep the base kit, the one of the 1st and 2nd ascensions.
    assert _costume_kits(servant) == [
        (100120, 12, [1, 2], [1, 2, 3], [100101]),
        (100130, 13, [1, 2], [1, 2, 3], [100101]),
    ]


@pytest.mark.parametrize("region", ["JP", "NA"])
def test_plain_unrestricted_and_restricted_stages(region):
    # Two looks share a kit; a third costume changes its kit independently.
    owner = 999100
    ids = {11: 999130, 12: 999140, 13: 999150, 14: 999160}
    raw = stage_servant(id=owner, skills=[stage_skill(1, 3), stage_skill(2, 3, gates=[3, 13])])
    faces = raw["extraAssets"]["faces"]
    faces["costume"] = {str(asset): "costume" for asset in reversed(ids.values())}
    appearances = resolve_appearances(owner, ids, {}, {11: 1, 12: 2, 13: 3, 14: None})
    (servant,) = build_servants(
        [raw], region=region, costume_ids={owner: ids}, appearances=appearances
    )
    assert servant.assets.faces.ascension == faces["ascension"]
    assert [c.appearance_ascensions for c in servant.costumes] == [[1], [2], [3, 4], []]
    assert _costume_kits(servant) == [
        (999130, 11, [1, 2], [1], [100101]),
        (999140, 12, [1, 2], [1], [100101]),
        (999150, 13, [3, 4], [2], [100101]),
        (999160, 14, [1, 2], [1], [100101]),
    ]


def test_reference_inherits_only_appearance():
    raw = stage_servant(skills=[stage_skill(1, 1), stage_skill(2, 1, gates=[13])])
    appearances = resolve_appearances(100100, COSTUME_IDS[100100], {}, {12: 3, 13: 12})
    (servant,) = build_servants([raw], costume_ids=COSTUME_IDS, appearances=appearances)
    assert [c.appearance_ascensions for c in servant.costumes] == [[3, 4], [3, 4]]
    assert _costume_kits(servant) == [
        (100120, 12, [], [1], [100101]),
        (100130, 13, [], [2], [100101]),
    ]


@pytest.mark.parametrize("raw", [stage_servant(), make_servant()])
@pytest.mark.parametrize("region", ["JP", "NA"])
def test_duplicate_owners(raw, region):
    with pytest.raises(ValueError, match="duplicate id"):
        build_servants([raw, raw], region=region)


def test_empty_playable_jp_catalog_is_invalid():
    with pytest.raises(ValueError, match="no playable servants"):
        build_servants([make_servant(type="enemy")])
    assert build_servants([], region="NA") == []


def test_appearance_independent_of_regional_gates() -> None:
    ids = COSTUME_IDS[100100]
    raw = stage_servant(skills=[stage_skill(1, 3), stage_skill(2, 3, gates=[3, 13])])
    appearances = resolve_appearances(100100, ids, {}, {12: 3, 13: 3})
    (servant,) = build_servants(
        [raw], region="NA", costume_ids=COSTUME_IDS, appearances=appearances
    )
    assert _costume_kits(servant) == [
        (100120, 12, [1, 2], [1], [100101]),
        (100130, 13, [3, 4], [2], [100101]),
    ]
    assert [c.appearance_ascensions for c in servant.costumes] == [[3, 4], [3, 4]]
    assert _stages(servant.skills) == [(1, [1, 2], [100120]), (2, [3, 4], [100130])]
    assert servant.nps[0].costumes == [100120, 100130]


def test_costume_kit_falls_back_to_all_stages_without_faces() -> None:
    raw = stage_servant(skills=[stage_skill(1, 3), stage_skill(2, 3, gates=[3, 13])])
    del raw["extraAssets"]["faces"]["ascension"]
    appearances = resolve_appearances(100100, COSTUME_IDS[100100], {}, {12: 1, 13: 3})
    (servant,) = build_servants([raw], costume_ids=COSTUME_IDS, appearances=appearances)
    assert [c.ascensions for c in servant.costumes] == [[1, 2], [3, 4]]
    assert [c.appearance_ascensions for c in servant.costumes] == [[], []]


@pytest.mark.parametrize(
    ("keys", "expected"),
    [(None, []), ([], []), ([1, 2], []), ([1, 2, 3], [3]), ([4], [4]), ([1, 2, 3, 4], [3, 4])],
)
def test_appearance_requires_actual_face_keys(keys, expected, caplog):
    raw = stage_servant(skills=[stage_skill(1, 3)])
    appearances = resolve_appearances(100100, COSTUME_IDS[100100], {}, {12: None, 13: 3})
    faces = raw["extraAssets"]["faces"]
    if keys is None:
        del faces["ascension"]
    else:
        faces["ascension"] = {str(k): "face" for k in keys}
    (servant,) = build_servants([raw], costume_ids=COSTUME_IDS, appearances=appearances)
    assert [c.appearance_ascensions for c in servant.costumes] == [[], expected]
    assert servant.skills[0].ascensions == servant.nps[0].ascensions == (keys or [1, 2, 3, 4])
    assert servant.skills[0].costumes == [100120, 100130]
    assert ("asset 100130: no face stage" in caplog.text) == (not expected)
    assert "asset 100120: no face stage" not in caplog.text
    del faces["costume"]
    (servant,) = build_servants([raw], costume_ids=COSTUME_IDS, appearances=appearances)
    assert servant.costumes == []


def test_ascension_and_costume_gates_combine() -> None:
    # Melusine-shaped: the dragon skill covers the dragon ascensions OR
    # costume 13, and the base skill keeps the remaining costume.
    base = stage_skill(1, 3, cond_limit_count=3)
    gated = stage_skill(2, 3, cond_limit_count=3, gates=[3, 13])

    (servant,) = build_servants([stage_servant(skills=[base, gated])], costume_ids=COSTUME_IDS)

    assert _stages(servant.skills) == [(1, [], [100120]), (2, [3, 4], [100130])]
    # Costume 12 has the kit of the 1st/2nd ascensions, the dragon costume that
    # of the 3rd/4th.
    assert _costume_kits(servant) == [
        (100120, 12, [1, 2], [1], [100101]),
        (100130, 13, [3, 4], [2], [100101]),
    ]


@pytest.mark.parametrize(
    ("gate", "gated_ascensions", "base_ascensions", "flagged"),
    [
        # Only gate 3 occurs in Atlas data; 4 reads the same either way.
        (3, [3, 4], [1, 2], False),
        (4, [4], [1, 2, 3], False),
        # 0-2 have never been seen and are read like 3, from that ascension on.
        (0, [1, 2, 3, 4], [], True),
        (1, [2, 3, 4], [1], True),
        (2, [2, 3, 4], [1], True),
        # 5-10 is neither an ascension nor a costume id: no ascension reaches it.
        (5, [], [1, 2, 3, 4], True),
        (10, [], [1, 2, 3, 4], True),
    ],
)
def test_unseen_ascension_gates_are_resolved_and_flagged(
    gate: int,
    gated_ascensions: list[int],
    base_ascensions: list[int],
    flagged: bool,
    caplog: pytest.LogCaptureFixture,
) -> None:
    base = stage_skill(1, 1)
    gated = stage_skill(2, 1, gates=[gate])

    with caplog.at_level(logging.WARNING, logger="fga_data_parser.pipeline"):
        (servant,) = build_servants([stage_servant(skills=[base, gated])], costume_ids=COSTUME_IDS)

    # The output does not depend on the warning: the rule is applied as is.
    assert _stages(servant.skills) == [
        (1, base_ascensions, [100120, 100130]),
        (2, gated_ascensions, []),
    ]
    message = f"Servant 100100: entry 2 is gated to ascension limitCount {gate}"
    assert (message in caplog.text) is flagged


def test_costume_gated_kit_replaces_the_base_kit_in_that_costume() -> None:
    # Mash-shaped: each costume skill owns its costume only, and the base
    # skill keeps the plain ascensions and every costume without a gated sibling.
    raw_servant = make_servant(
        extraAssets={
            "faces": {
                "ascension": {
                    "1": "face_1.png",
                    "2": "face_2.png",
                    "3": "face_3.png",
                    "4": "face_4.png",
                },
                "costume": {
                    "100110": "face_110.png",
                    "100120": "face_120.png",
                    "100130": "face_130.png",
                },
            }
        },
        skills=[
            stage_skill(1, 1),
            stage_skill(2, 1, gates=[12]),
            stage_skill(3, 1, gates=[13]),
            stage_skill(4, 3, cond_limit_count=2, gates=[12]),
        ],
    )

    (servant,) = build_servants(
        [raw_servant], costume_ids={100100: {11: 100110, 12: 100120, 13: 100130}}
    )

    assert _stages(servant.skills) == [
        (1, [1, 2, 3, 4], [100110]),
        (2, [], [100120]),
        (3, [], [100130]),
        # Costumes sit at the final ascension, so unlock thresholds do not apply.
        (4, [], [100120]),
    ]
    assert _costume_kits(servant) == [
        (100110, 11, [], [1], [100101]),
        (100120, 12, [], [2, 4], [100101]),
        (100130, 13, [], [3], [100101]),
    ]


def test_np_ascension_gates_replace_the_base_np() -> None:
    # Elisabeth Báthory-shaped: the ascension-3 noble Phantasms replace the base one.
    raw_nps = [
        {"id": 1, "num": 1, "name": "Base", "card": "1", "functions": live_functions()},
        {
            "id": 2,
            "num": 1,
            "name": "Ascension 3",
            "card": "2",
            "functions": live_functions(),
            "releaseConditions": [costume_condition(3)],
        },
        {
            "id": 3,
            "num": 1,
            "name": "Ascension 3, strengthened",
            "card": "2",
            "functions": live_functions(),
            "releaseConditions": [costume_condition(3)],
        },
    ]

    (servant,) = build_servants([stage_servant(noblePhantasms=raw_nps)], costume_ids=COSTUME_IDS)

    # The ascension-gated pair takes no costume, so the base one keeps them all.
    assert _stages(servant.nps) == [
        (1, [1, 2], [100120, 100130]),
        (2, [3, 4], []),
        (3, [3, 4], []),
    ]
    assert _costume_kits(servant) == [
        (100120, 12, [1, 2], [], [1]),
        (100130, 13, [1, 2], [], [1]),
    ]


def test_np_costume_gates_replace_the_base_np() -> None:
    # Mash-shaped: the Ortenaus noble Phantasms exist in their costumes only,
    # while an off-slot one (her num 8) has no sibling and stays everywhere.
    raw_nps = [
        {"id": 1, "num": 1, "name": "Lord Chaldeas", "card": "2", "functions": live_functions()},
        {
            "id": 2,
            "num": 1,
            "name": "Mold Camelot",
            "card": "1",
            "functions": live_functions(),
            "releaseConditions": [costume_condition(12), costume_condition(13)],
        },
        {"id": 3, "num": 8, "name": "Paradigm Port", "card": "1", "functions": live_functions()},
    ]

    (servant,) = build_servants([stage_servant(noblePhantasms=raw_nps)], costume_ids=COSTUME_IDS)

    assert _stages(servant.nps) == [
        (1, [1, 2, 3, 4], []),
        (2, [], [100120, 100130]),
        (3, [1, 2, 3, 4], [100120, 100130]),
    ]
    assert _costume_kits(servant) == [
        (100120, 12, [], [], [2, 3]),
        (100130, 13, [], [], [2, 3]),
    ]


def test_ascensions_follow_the_face_asset_keys() -> None:
    raw_servant = make_servant(
        extraAssets={"faces": {"ascension": {"2": "face_2.png", "3": "face_3.png"}}},
        skills=[stage_skill(1, 1)],
    )

    (servant,) = build_servants([raw_servant])

    assert servant.skills[0].ascensions == [2, 3]


def test_ascensions_fall_back_to_all_four_without_face_assets() -> None:
    raw_servant = make_servant(extraAssets={"faces": {}}, skills=[stage_skill(1, 1)])

    (servant,) = build_servants([raw_servant])

    assert servant.skills[0].ascensions == [1, 2, 3, 4]


def test_unknown_ascension_asset_key_raises() -> None:
    # The game has no limitCount for a fifth ascension, so nothing could say
    # which skills it unlocks: fail loudly instead of resolving against it.
    raw_servant = make_servant(
        extraAssets={"faces": {"ascension": {"1": "face_1.png", "5": "face_5.png"}}},
        skills=[stage_skill(1, 1)],
    )

    with pytest.raises(ValueError, match="Unknown ascension: 5"):
        build_servants([raw_servant])


@pytest.mark.parametrize("key", ["0", "01", "-1", "+1", "1 ", "\uff11", "5", 1])
def test_invalid_ascension_face_keys_rejected_even_without_entries(key):
    raw = stage_servant(noblePhantasms=[])
    raw["extraAssets"]["faces"]["ascension"][key] = "invalid"
    with pytest.raises(ValueError, match="Servant 100100: Unknown ascension"):
        build_servants([raw])


@pytest.mark.parametrize(
    "key",
    ["0", "4", "0100120", "-123", "+123", "123 ", "\uff11\uff12\uff13", "", "2147483648", 123],
)
def test_invalid_costume_face_keys_rejected_before_normalization(key):
    raw = stage_servant()
    raw["extraAssets"]["faces"]["costume"][key] = "invalid"
    with pytest.raises(ValueError, match="Servant 100100: invalid costume face key"):
        build_servants([raw], region="NA")


def test_costume_gate_without_costume_assets_raises() -> None:
    gated_skill = stage_skill(1, 1, gates=[12])

    # The costume assets exist, but without the lore export the gate has no
    # costume to resolve to; the reverse (no costume assets) fails the same way.
    with pytest.raises(ValueError, match="Servant 100100: entry 1 is gated to costume id"):
        build_servants([stage_servant(skills=[gated_skill])])
    with pytest.raises(ValueError, match="Servant 100100: entry 1 is gated to costume id"):
        build_servants([make_servant(skills=[gated_skill])], costume_ids=COSTUME_IDS)


def test_costume_assets_unknown_to_the_lore_export_stay_usable() -> None:
    # Hyde-shaped: the costume is registered under Jekyll only, yet Hyde has
    # its costume assets and nothing is gated to them.
    (servant,) = build_servants([stage_servant(skills=[stage_skill(1, 1)])])

    assert servant.skills[0].costumes == [100120, 100130]
    # With no lore entry there is no costume id either.
    assert _costume_kits(servant) == [
        (100120, 0, [], [1], [100101]),
        (100130, 0, [], [1], [100101]),
    ]


def test_ungated_entries_available_in_every_costume() -> None:
    (servant,) = build_servants(
        [stage_servant(skills=[stage_skill(1, 1), stage_skill(2, 2)])], costume_ids=COSTUME_IDS
    )

    assert _costume_kits(servant) == [
        (100120, 12, [], [1, 2], [100101]),
        (100130, 13, [], [1, 2], [100101]),
    ]


def test_costume_availability_ignores_unlock_thresholds() -> None:
    base = stage_skill(1, 3, cond_limit_count=3)
    gated = stage_skill(2, 3, cond_limit_count=4, gates=[3, 13])

    (servant,) = build_servants([stage_servant(skills=[base, gated])], costume_ids=COSTUME_IDS)

    assert _stages(servant.skills) == [(1, [], [100120]), (2, [4], [100130])]
    assert _costume_kits(servant) == [
        (100120, 12, [1, 2], [1], [100101]),
        (100130, 13, [3, 4], [2], [100101]),
    ]


def test_servant_without_costume_assets_has_no_costumes() -> None:
    # The list follows the face assets, like Skill.costumes, not the chara
    # graph this fixture also carries a costume for.
    (servant,) = build_servants([make_servant()])

    assert servant.costumes == []


def test_builds_costume_ids() -> None:
    lore_servants = [
        {
            "id": 800100,
            "profile": {
                "costume": {
                    "800140": {"id": 12, "battleCharaId": 800140, "name": "衣装"},
                    "800150": {"id": 13, "battleCharaId": 800150, "name": "衣装2"},
                }
            },
        },
        {"id": 100100, "profile": {"costume": {}}},
        {"id": 100200},
    ]

    assert build_costume_ids(lore_servants) == {800100: {12: 800140, 13: 800150}}


def test_transform_ascension_is_normalized() -> None:
    # Ptolemaios' back-transform lands on limitCount 1, the 2nd ascension.
    raw_skill = {
        **transform_skill(205000),
        "functions": [
            {
                "funcType": "transformServant",
                "funcTargetType": "self",
                "svals": [{"Value": 205000, "SetLimitCount": 1}],
            }
        ],
    }

    (servant,) = build_servants([make_servant(skills=[raw_skill])])

    transform = servant.skills[0].functions[0].transform
    assert transform is not None
    assert transform.ascension == 2


def test_builds_mystic_codes() -> None:
    (mystic_code,) = build_mystic_codes([make_mystic_code()])

    assert mystic_code.id == 200
    assert mystic_code.name == "Chaldea Uniform"
    assert mystic_code.assets == Assets(male="male.png", female="female.png")
    # Mystic-code skills have no skillSvts, so they are never form-gated, and
    # no ascensions or costumes to be resolved against.
    assert mystic_code.skills[0].locked == []
    assert mystic_code.skills[0].ascensions == []
    assert mystic_code.skills[0].costumes == []


def test_mystic_code_skill_num_falls_back_to_index() -> None:
    raw_skills = [make_mystic_code()["skills"][0], make_mystic_code()["skills"][0]]
    raw_skills[1]["id"] = 10

    (mystic_code,) = build_mystic_codes([make_mystic_code(skills=raw_skills)])

    assert [skill.num for skill in mystic_code.skills] == [0, 1]


def test_mystic_code_excludes_skills_without_functions() -> None:
    raw_skills = [
        make_mystic_code()["skills"][0],
        {**make_mystic_code()["skills"][0], "id": 10, "functions": []},
        {**make_mystic_code()["skills"][0], "id": 11},
    ]

    (mystic_code,) = build_mystic_codes([make_mystic_code(skills=raw_skills)])

    assert [skill.id for skill in mystic_code.skills] == [9, 11]
    # Numbers stay contiguous over the kept skills.
    assert [skill.num for skill in mystic_code.skills] == [0, 1]


def test_missing_extra_assets_defaults_to_empty_strings() -> None:
    (mystic_code,) = build_mystic_codes([make_mystic_code(extraAssets={})])

    assert mystic_code.assets == Assets(male="", female="")


def test_mystic_codes_are_sorted_by_id() -> None:
    mystic_codes = build_mystic_codes(
        [make_mystic_code(id=30), make_mystic_code(id=10), make_mystic_code(id=20)]
    )

    assert [mystic_code.id for mystic_code in mystic_codes] == [10, 20, 30]


def make_equip(**overrides: Any) -> dict[str, Any]:
    equip = {
        "id": 9300010,
        "collectionNo": 191,
        "type": "servantEquip",
        "flag": "normal",
        "name": "星の王冠",
        "originalName": "星の王冠",
        "rarity": 5,
        "cost": 12,
        "atkMax": 2500,
        "hpMax": 400,
        "extraAssets": {
            "charaGraph": {"equip": {"9300010": "chara_graph.png"}},
            "faces": {"equip": {"9300010": "face.png"}},
            "equipFace": {"equip": {"9300010": "equip_face.png"}},
        },
        "skills": [
            {
                "id": 990338,
                "name": "星の王冠",
                "originalName": "星の王冠",
                "detail": "Detail text.",
            }
        ],
    }
    equip.update(overrides)
    return equip


def test_builds_craft_essences() -> None:
    (craft_essence,) = build_craft_essences([make_equip()])

    assert craft_essence.id == 9300010
    assert craft_essence.collection_no == 191
    assert craft_essence.name == "星の王冠"
    assert craft_essence.original_name == "星の王冠"
    assert craft_essence.type == "servantEquip"
    assert craft_essence.flag is CraftEssenceFlag.NORMAL
    assert craft_essence.rarity == 5
    assert craft_essence.cost == 12
    assert craft_essence.atk_max == 2500
    assert craft_essence.hp_max == 400
    assert craft_essence.assets == CraftEssenceAssets(
        chara_graph={"9300010": "chara_graph.png"},
        faces={"9300010": "face.png"},
        equip_face={"9300010": "equip_face.png"},
    )
    assert craft_essence.skills == [
        CraftEssenceSkill(
            id=990338,
            name="星の王冠",
            original_name="星の王冠",
            detail="Detail text.",
        )
    ]


def test_craft_essence_missing_asset_groups_default_to_empty() -> None:
    (craft_essence,) = build_craft_essences([make_equip(extraAssets={})])

    assert craft_essence.assets == CraftEssenceAssets(chara_graph={}, faces={}, equip_face={})


def test_craft_essence_skill_without_detail_defaults_to_empty() -> None:
    raw = make_equip()
    del raw["skills"][0]["detail"]

    (craft_essence,) = build_craft_essences([raw])

    assert craft_essence.skills[0].detail == ""


def test_craft_essences_are_sorted_by_collection_number() -> None:
    craft_essences = build_craft_essences(
        [make_equip(id=2, collectionNo=300), make_equip(id=1, collectionNo=100)]
    )

    assert [craft_essence.collection_no for craft_essence in craft_essences] == [100, 300]


def test_craft_essence_unknown_flag_raises() -> None:
    with pytest.raises(ValueError, match="is not a valid CraftEssenceFlag"):
        build_craft_essences([make_equip(flag="svtEquipSomethingNew")])
