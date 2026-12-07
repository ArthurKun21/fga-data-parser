from typing import Any

import pytest

from fga_data_parser.craft_essence import CraftEssenceAssets, CraftEssenceSkill
from fga_data_parser.enums import (
    CardType,
    CraftEssenceFlag,
    NoblePhantasmTarget,
    ServantFlag,
    SkillTarget,
)
from fga_data_parser.mystic_code import Assets
from fga_data_parser.pipeline import build_craft_essences, build_mystic_codes, build_servants
from fga_data_parser.servant import (
    AppendPassive,
    AppendPassiveSkill,
    Costume,
    ServantAssetGroup,
    ServantAssets,
)
from fga_data_parser.skill import Choice2Detail, ScriptFunction, Skill, SkillLocked, TransformDetail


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
                "condLimitCount": 0,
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


def stage_gated_skill(
    skill_id: int,
    num: int,
    svt_id: int,
    release_conditions: list[list[dict[str, Any]]],
) -> dict[str, Any]:
    """A live slot `num` skill with one skillSvts row per condition list."""
    return {
        "id": skill_id,
        "num": num,
        "name": f"Skill {skill_id}",
        "detail": "Detail.",
        "icon": "icon.png",
        "coolDown": [8],
        "script": {},
        "functions": live_functions(),
        "skillSvts": [skill_svts_entry(svt_id, conditions) for conditions in release_conditions],
    }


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
    # per-entry npSvts list still carries. The row of the NPC sharing the NP is
    # not hers, so its gate is ignored.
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
            },
            skill_svts_entry(800101, [costume_condition(19)]),
        ],
    }

    (servant,) = build_servants([make_servant(id=800100, noblePhantasms=[raw_np])])

    assert servant.nps[0].locked == [SkillLocked(costume=12), SkillLocked(costume=13)]


def test_np_collects_stage_locks_without_np_svts() -> None:
    # Melusine-shaped: dragon ascension figure 3 (stages 3 and 4) OR the
    # costume stage (13).
    raw_np = {
        "id": 304802,
        "num": 1,
        "name": "Hollow Heart Albion",
        "card": "1",
        "functions": live_functions(),
        "releaseConditions": [costume_condition(3), costume_condition(13, cond_group=1)],
    }

    (servant,) = build_servants([make_servant(id=304800, noblePhantasms=[raw_np])])

    assert servant.nps[0].locked == [
        SkillLocked(ascension=3),
        SkillLocked(ascension=4),
        SkillLocked(costume=13),
    ]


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


def test_sprite_assets_repeat_stage_three_under_stage_four() -> None:
    # commands and status ship one sprite for three stages, so the stage-4 key
    # repeats the third sprite and every ascension map answers all four stages.
    commands = {"ascension": {"1": "command_1.png", "3": "command_3.png"}}
    raw_servant = make_servant(
        extraAssets={
            "faces": {"ascension": {"1": "face_1.png", "4": "face_4.png"}},
            "commands": commands,
            # Without a third sprite there is nothing to repeat under stage 4.
            "status": {"ascension": {"1": "status_1.png"}},
        }
    )

    servant = build_servants([raw_servant])[0]

    assert servant.assets.faces.ascension == {"1": "face_1.png", "4": "face_4.png"}
    assert servant.assets.commands.ascension == {
        "1": "command_1.png",
        "3": "command_3.png",
        "4": "command_3.png",
    }
    assert servant.assets.status.ascension == {"1": "status_1.png"}
    assert commands == {"ascension": {"1": "command_1.png", "3": "command_3.png"}}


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
    # costumes; the AND'd questClear condition is deliberately ignored. The row
    # of the NPC sharing the skill is not hers, so its gate is ignored too.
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
            skill_svts_entry(9942770, [costume_condition(17)]),
        ],
    }

    (servant,) = build_servants([make_servant(id=800100, skills=[raw_skill])])

    assert servant.skills[0].locked == [SkillLocked(costume=12), SkillLocked(costume=13)]


def test_skill_collects_locks_across_cond_groups() -> None:
    # Melusine-shaped: one entry gated to the dragon ascension figure 3 (so
    # stages 3 and 4) OR the costume stage (13).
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

    (servant,) = build_servants([make_servant(id=304800, skills=[raw_skill])])

    assert servant.skills[0].locked == [
        SkillLocked(ascension=3),
        SkillLocked(ascension=4),
        SkillLocked(costume=13),
    ]


def test_unknown_ascension_gate_raises() -> None:
    # Ascension figure 3 is the only verified one; any other fails loudly.
    raw_skill = stage_gated_skill(2512650, 1, 4000100, [[costume_condition(2)]])

    with pytest.raises(ValueError, match="Unknown ascension figure in a stage gate: 2"):
        build_servants([make_servant(id=4000100, skills=[raw_skill])])


@pytest.mark.parametrize(("cond_limit_count", "expected"), [(0, 1), (1, 2), (2, 2), (3, 3), (4, 4)])
def test_skill_unlock_ascension_is_the_stage_of_cond_limit_count(
    cond_limit_count: int, expected: int
) -> None:
    # condLimitCount is a limitCount and the second ascension covers two of
    # them, so every second skill (1) and Mash's third skill (2) share stage 2.
    raw_skill = {**stage_gated_skill(133000, 3, 800100, []), "condLimitCount": cond_limit_count}

    servant = build_servants([make_servant(id=800100, skills=[raw_skill])])[0]

    assert servant.skills[0].unlock_ascension == expected
    assert servant.skills[0].displaced == []


def test_unknown_unlock_limit_count_raises() -> None:
    raw_skill = {**stage_gated_skill(57550, 3, 100100, []), "condLimitCount": 5}

    with pytest.raises(ValueError, match="Unknown limitCount: 5"):
        build_servants([make_servant(skills=[raw_skill])])


def test_ascension_gated_skill_displaces_the_ungated_slot() -> None:
    # U-Olga Marie-shaped: the kit gated to ascension figure 3 replaces the
    # ungated kit at stages 3 and 4; other slots are untouched.
    raw_skills = [
        stage_gated_skill(2516650, 1, 4000100, []),
        stage_gated_skill(2512650, 1, 4000100, [[costume_condition(3)]]),
        stage_gated_skill(2517450, 2, 4000100, []),
    ]

    servant = build_servants([make_servant(id=4000100, skills=raw_skills)])[0]

    base, gated, other_slot = servant.skills
    assert base.locked == []
    assert base.displaced == [SkillLocked(ascension=3), SkillLocked(ascension=4)]
    assert gated.locked == [SkillLocked(ascension=3), SkillLocked(ascension=4)]
    assert gated.displaced == []
    assert other_slot.displaced == []


def test_displacement_ignores_priority() -> None:
    # Elisabeth-shaped: the gated NPs have a lower priority than the NP they
    # replace, so priority is no signal.
    def np(np_id: int, priority: int, release_conditions: list[dict[str, Any]]) -> dict[str, Any]:
        return {
            "id": np_id,
            "num": 1,
            "priority": priority,
            "name": f"NP {np_id}",
            "card": "2",
            "functions": live_functions(),
            "releaseConditions": release_conditions,
        }

    raw_nps = [
        np(306201, 103, []),
        np(306202, 102, [costume_condition(3)]),
        np(306204, 104, [costume_condition(3)]),
    ]

    (servant,) = build_servants([make_servant(id=306200, noblePhantasms=raw_nps)])

    base, *gated = servant.nps
    assert base.displaced == [SkillLocked(ascension=3), SkillLocked(ascension=4)]
    assert [np_.displaced for np_ in gated] == [[], []]


def test_costume_gated_skills_displace_each_other() -> None:
    # Mash-shaped: the base skill yields to every costume kit, and each
    # costume kit yields to the other costumes' kits.
    raw_skills = [
        stage_gated_skill(1000, 1, 800100, []),
        stage_gated_skill(459550, 1, 800100, [[costume_condition(12)], [costume_condition(13)]]),
        stage_gated_skill(2476450, 1, 800100, [[costume_condition(17)]]),
    ]

    servant = build_servants([make_servant(id=800100, skills=raw_skills)])[0]

    base, ortinax, paladin = servant.skills
    assert base.displaced == [
        SkillLocked(costume=12),
        SkillLocked(costume=13),
        SkillLocked(costume=17),
    ]
    assert ortinax.locked == [SkillLocked(costume=12), SkillLocked(costume=13)]
    assert ortinax.displaced == [SkillLocked(costume=17)]
    assert paladin.locked == [SkillLocked(costume=17)]
    assert paladin.displaced == [SkillLocked(costume=12), SkillLocked(costume=13)]


def test_ascension_transform_swaps_in_the_gated_kit() -> None:
    # Tam Lin Lancelot: skill 888550 transforms into her own id at ascension 3,
    # where skill 888575 and NP 304802 are gated in and take over from it.
    transform_function = {
        "funcType": "transformServant",
        "funcTargetType": "self",
        "svals": [{"Value": 304800, "SetLimitCount": 3}],
    }
    dragon_gates = [[costume_condition(3)], [costume_condition(13, cond_group=1)]]
    raw_skills = [
        {**stage_gated_skill(888550, 3, 304800, []), "functions": [transform_function]},
        stage_gated_skill(888575, 3, 304800, dragon_gates),
    ]
    raw_nps = [
        {
            "id": np_id,
            "num": 1,
            "name": f"NP {np_id}",
            "card": card,
            "functions": live_functions(),
            "releaseConditions": conditions,
        }
        for np_id, card, conditions in [
            (304801, "1", []),
            (304802, "2", [costume_condition(3), costume_condition(13, cond_group=1)]),
        ]
    ]

    servant = build_servants([make_servant(id=304800, skills=raw_skills, noblePhantasms=raw_nps)])[
        0
    ]

    before, after = servant.skills
    assert before.functions == [
        ScriptFunction(
            target=SkillTarget.TRANSFORM,
            transform=TransformDetail(target=304800, ascension=3),
        )
    ]
    assert before.displaced == [
        SkillLocked(ascension=3),
        SkillLocked(ascension=4),
        SkillLocked(costume=13),
    ]
    assert after.locked == before.displaced
    assert after.displaced == []
    base_np, dragon_np = servant.nps
    assert base_np.displaced == before.displaced
    assert dragon_np.locked == before.displaced


def test_transform_into_the_first_ascension_step_is_stage_two() -> None:
    # Ptolemaios-shaped: the back-transform sets limitCount 1, which already
    # shows the second ascension's art.
    raw_skill = {
        **stage_gated_skill(2281675, 3, 205000, []),
        "functions": [
            {
                "funcType": "transformServant",
                "funcTargetType": "self",
                "svals": [{"Value": 205000, "SetLimitCount": 1}],
            }
        ],
    }

    (servant,) = build_servants([make_servant(id=205000, skills=[raw_skill])])

    assert servant.skills[0].functions == [
        ScriptFunction(
            target=SkillTarget.TRANSFORM,
            transform=TransformDetail(target=205000, ascension=2),
        )
    ]


def test_transform_without_set_limit_count_keeps_the_stage() -> None:
    (servant,) = build_servants([make_servant(skills=[transform_skill(505600)])])

    assert servant.skills[0].functions == [
        ScriptFunction(
            target=SkillTarget.TRANSFORM,
            transform=TransformDetail(target=505600, ascension=None),
        )
    ]


def test_costumes_skip_the_ascension_figures_and_are_sorted() -> None:
    # Melusine-shaped: the costume map also lists her ascension figures.
    basic_servant = {
        "id": 100100,
        "costume": {
            "100130": {
                "id": 13,
                "costumeCollectionNo": 41,
                "battleCharaId": 100130,
                "shortName": "赤熱偏位",
            },
            "100110": {"id": 1, "costumeCollectionNo": 0, "battleCharaId": 100110, "shortName": ""},
            "100140": {
                "id": 11,
                "costumeCollectionNo": 9,
                "battleCharaId": 100140,
                "shortName": "オルテナウス",
            },
        },
    }

    (servant,) = build_servants([make_servant()], raw_basic_servants=[basic_servant])

    assert servant.costumes == [
        Costume(
            id=11,
            battle_chara_id=100140,
            short_name="オルテナウス",
            costume_collection_no=9,
        ),
        Costume(id=13, battle_chara_id=100130, short_name="赤熱偏位", costume_collection_no=41),
    ]


def test_servant_without_basic_entry_has_no_costumes() -> None:
    (servant,) = build_servants([make_servant()])
    (other,) = build_servants([make_servant()], raw_basic_servants=[{"id": 505600}])

    assert servant.costumes == []
    assert other.costumes == []


def _costume_row(costume_id: int, figure: int) -> dict[str, Any]:
    return {
        "id": costume_id,
        "costumeCollectionNo": 1,
        "battleCharaId": figure,
        "shortName": f"costume {costume_id}",
    }


def test_costume_ascension_resolves_chains() -> None:
    basic_servant = {
        "id": 100100,
        "costume": {
            "100130": _costume_row(11, 100130),
            "100140": _costume_row(12, 100140),
            "100150": _costume_row(13, 100150),
            "100190": _costume_row(17, 100190),
            "100210": _costume_row(20, 100210),
        },
    }
    # 13 and 20 point at another costume; 12 is a costume without an ascension.
    bases = {100100: {11: 2, 12: None, 13: 17, 17: 3, 20: 17}}

    (servant,) = build_servants(
        [make_servant()], raw_basic_servants=[basic_servant], costume_bases=bases
    )

    assert [(costume.id, costume.ascension) for costume in servant.costumes] == [
        (11, 2),
        (12, None),
        (13, 3),
        (17, 3),
        (20, 3),
    ]


def test_costume_ascension_is_unset_without_game_data() -> None:
    basic_servant = {"id": 100100, "costume": {"100130": _costume_row(11, 100130)}}

    (servant,) = build_servants([make_servant()], raw_basic_servants=[basic_servant])

    assert servant.costumes[0].ascension is None


def test_costume_ascension_unknown_costume_target_raises() -> None:
    basic_servant = {"id": 100100, "costume": {"100130": _costume_row(11, 100130)}}

    with pytest.raises(ValueError, match="unknown costume 99"):
        build_servants(
            [make_servant()],
            raw_basic_servants=[basic_servant],
            costume_bases={100100: {11: 99}},
        )


def test_costume_ascension_cycle_raises() -> None:
    basic_servant = {"id": 100100, "costume": {"100130": _costume_row(11, 100130)}}

    with pytest.raises(ValueError, match="cycle"):
        build_servants(
            [make_servant()],
            raw_basic_servants=[basic_servant],
            costume_bases={100100: {11: 12, 12: 11}},
        )


def test_costume_ascension_out_of_range_raises() -> None:
    basic_servant = {"id": 100100, "costume": {"100130": _costume_row(11, 100130)}}

    with pytest.raises(ValueError, match="unsupported support base limit count 5"):
        build_servants(
            [make_servant()],
            raw_basic_servants=[basic_servant],
            costume_bases={100100: {11: 5}},
        )


def test_builds_mystic_codes() -> None:
    (mystic_code,) = build_mystic_codes([make_mystic_code()])

    assert mystic_code.id == 200
    assert mystic_code.name == "Chaldea Uniform"
    assert mystic_code.assets == Assets(male="male.png", female="female.png")
    # Mystic codes have no ascensions, so their skills are never gated,
    # displaced or locked behind one, whatever their raw condLimitCount says.
    skill = mystic_code.skills[0]
    assert (skill.locked, skill.displaced, skill.unlock_ascension) == ([], [], 0)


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
