from typing import Any

import pytest

from fga_data_parser.enums import SkillTarget
from fga_data_parser.skill import (
    Choice2Detail,
    Choice3Detail,
    NoblePhantasm2Update,
    NoblePhantasm3Update,
    ScriptFunction,
    Skill,
    SkillLocked,
    TransformDetail,
)


def create_skill(
    *,
    cooldown: list[int] | None = None,
    scripts: dict[str, Any] | None = None,
    functions: list[dict[str, Any]] | None = None,
    locked: list[SkillLocked] | None = None,
    ascensions: list[int] | None = None,
    costumes: list[int] | None = None,
) -> Skill:
    return Skill.create(
        id=1,
        num=1,
        name="Test Skill",
        detail="A test skill.",
        icon="icon.png",
        cooldown=[7, 6, 5, 4, 3, 2, 1] if cooldown is None else cooldown,
        scripts={} if scripts is None else scripts,
        functions=[] if functions is None else functions,
        locked=[] if locked is None else locked,
        ascensions=[] if ascensions is None else ascensions,
        costumes=[] if costumes is None else costumes,
    )


def command_np_functions(options: list[str]) -> list[dict[str, Any]]:
    functions = [
        {
            "funcType": "addStateShort",
            "funcTargetType": "commandTypeSelfTreasureDevice",
            "funcTargetTeam": "player",
            "funcPopupText": "NP type change",
        }
    ]
    functions.extend(
        {
            "funcType": "addStateShort",
            "funcTargetType": "commandTypeSelfTreasureDevice",
            "funcTargetTeam": "enemy",
            "funcPopupText": option,
        }
        for option in options
    )
    return functions


def select_add_info_scripts(button_names: list[str]) -> dict[str, Any]:
    return {
        "SelectAddInfo": [{"title": "Choose one", "btn": [{"name": name} for name in button_names]}]
    }


def select_add_info_script_buttons(buttons: list[dict[str, Any]]) -> dict[str, Any]:
    return {"SelectAddInfo": [{"title": "Choose one", "btn": buttons}]}


def gated_buff_function(index: int, detail: str) -> dict[str, Any]:
    return {
        "funcType": "addStateShort",
        "funcTargetType": "self",
        "svals": [{"ActSelectIndex": index}],
        "buffs": [{"id": 5911, "name": "Gated buff", "detail": detail}],
    }


def test_defaults_to_target_all_and_max_cooldown() -> None:
    skill = create_skill()

    assert skill.functions == [ScriptFunction(target=SkillTarget.TARGET_ALL)]
    assert skill.cooldown == 7


def test_locked_gates_are_carried_through() -> None:
    skill = create_skill(locked=[SkillLocked(costume=12), SkillLocked(ascension=3)])

    assert skill.locked == [SkillLocked(costume=12), SkillLocked(ascension=3)]


def test_stage_lists_default_to_empty() -> None:
    skill = create_skill()

    assert skill.ascensions == []
    assert skill.costumes == []


def test_stage_lists_are_carried_through() -> None:
    skill = create_skill(ascensions=[2, 3, 4], costumes=[100130])

    assert skill.ascensions == [2, 3, 4]
    assert skill.costumes == [100130]


def test_empty_cooldown_defaults_to_zero() -> None:
    skill = create_skill(cooldown=[])

    assert skill.cooldown == 0


def test_target_one() -> None:
    skill = create_skill(functions=[{"funcType": "addState", "funcTargetType": "ptOne"}])

    assert skill.functions == [ScriptFunction(target=SkillTarget.TARGET_ONE)]


def test_order_change() -> None:
    skill = create_skill(functions=[{"funcType": "addState", "funcTargetType": "ptselectOneSub"}])

    assert skill.functions == [ScriptFunction(target=SkillTarget.ORDER_CHANGE)]


def test_command_np_type_three() -> None:
    skill = create_skill(functions=command_np_functions(["Quick", "Arts", "Buster"]))

    assert skill.functions == [
        ScriptFunction(
            target=SkillTarget.COMMAND_NP_TYPE_3,
            np3=NoblePhantasm3Update(
                detail="NP type change", option_a="Quick", option_b="Arts", option_c="Buster"
            ),
        )
    ]


def test_command_np_type_two() -> None:
    skill = create_skill(functions=command_np_functions(["Quick", "Arts"]))

    assert skill.functions == [
        ScriptFunction(
            target=SkillTarget.COMMAND_NP_TYPE_2,
            np2=NoblePhantasm2Update(detail="NP type change", option_a="Quick", option_b="Arts"),
        )
    ]


def test_single_command_np_type_is_ignored() -> None:
    skill = create_skill(functions=command_np_functions(["Quick"]))

    assert skill.functions == [ScriptFunction(target=SkillTarget.TARGET_ALL)]


def test_command_np_options_without_popup_text_are_skipped() -> None:
    functions = [
        {
            "funcType": "addStateShort",
            "funcTargetType": "commandTypeSelfTreasureDevice",
            "funcTargetTeam": "enemy",
            "funcPopupText": "",
        },
        {
            "funcType": "addStateShort",
            "funcTargetType": "commandTypeSelfTreasureDevice",
            "funcTargetTeam": "enemy",
            "funcPopupText": "Arts",
        },
        {
            "funcType": "addStateShort",
            "funcTargetType": "commandTypeSelfTreasureDevice",
            "funcTargetTeam": "enemy",
            "funcPopupText": "Buster",
        },
    ]

    skill = create_skill(functions=functions)

    assert skill.functions == [
        ScriptFunction(
            target=SkillTarget.COMMAND_NP_TYPE_2,
            np2=NoblePhantasm2Update(detail="", option_a="Arts", option_b="Buster"),
        )
    ]


def test_target_one_with_command_np_types() -> None:
    functions = [
        {"funcType": "addState", "funcTargetType": "ptOne"},
        *command_np_functions(["Quick", "Arts"]),
    ]

    skill = create_skill(functions=functions)

    assert skill.functions == [
        ScriptFunction(target=SkillTarget.TARGET_ONE),
        ScriptFunction(
            target=SkillTarget.COMMAND_NP_TYPE_2,
            np2=NoblePhantasm2Update(detail="NP type change", option_a="Quick", option_b="Arts"),
        ),
    ]


def test_transform() -> None:
    skill = create_skill(
        functions=[
            {
                "funcType": "transformServant",
                "funcTargetType": "self",
                "svals": [{"Value": 100100, "SetLimitCount": 3}],
            }
        ]
    )

    assert skill.functions == [
        ScriptFunction(
            target=SkillTarget.TRANSFORM,
            transform=TransformDetail(target=100100, ascension=3),
        )
    ]


@pytest.mark.parametrize(
    ("svals", "ascension"),
    [
        ({"Value": 205000, "SetLimitCount": 3}, 3),
        # Ptolemaios' back-transform lands on limitCount 1, the 2nd ascension.
        ({"Value": 205000, "SetLimitCount": 1}, 2),
        ({"Value": 205000, "SetLimitCount": 0}, 1),
        # The Prelati pair keeps the player's chosen ascension.
        ({"Value": 505700, "SetLimitCount": 0, "UseUserSpecifiedLimitCount": 1}, 0),
        ({"Value": 1002100}, 0),
    ],
)
def test_transform_ascension_is_the_ascension_key(svals: dict[str, Any], ascension: int) -> None:
    skill = create_skill(
        functions=[{"funcType": "transformServant", "funcTargetType": "self", "svals": [svals]}]
    )

    transform = skill.functions[0].transform
    assert transform is not None
    assert (transform.target, transform.ascension) == (svals["Value"], ascension)


def test_transform_with_unknown_set_limit_count_raises() -> None:
    # A value outside the game's five limitCounts (here a costume's
    # battleCharaId) has no ascension to map to, so it must not pass silently.
    with pytest.raises(ValueError, match="Skill 1: unknown transform SetLimitCount 304830"):
        create_skill(
            functions=[
                {
                    "funcType": "transformServant",
                    "funcTargetType": "self",
                    "svals": [{"Value": 100100, "SetLimitCount": 304830}],
                }
            ]
        )


def test_transform_without_svals_has_no_payload() -> None:
    skill = create_skill(
        functions=[{"funcType": "transformServant", "funcTargetType": "self", "svals": []}]
    )

    assert skill.functions == [ScriptFunction(target=SkillTarget.TRANSFORM)]


def test_transform_with_act_select_index() -> None:
    # Prelati-shaped: the transform keeps the player's chosen ascension.
    skill = create_skill(
        functions=[
            {
                "funcType": "transformServant",
                "funcTargetType": "self",
                "svals": [
                    {
                        "Value": 505700,
                        "SetLimitCount": 0,
                        "ActSelectIndex": 1,
                        "UseUserSpecifiedLimitCount": 1,
                    }
                ],
            }
        ]
    )

    assert skill.functions == [
        ScriptFunction(
            target=SkillTarget.TRANSFORM,
            act_select_index=1,
            transform=TransformDetail(target=505700, ascension=0),
        )
    ]


def test_target_one_with_act_select_index() -> None:
    skill = create_skill(
        functions=[
            {
                "funcType": "addState",
                "funcTargetType": "ptOne",
                "svals": [{"ActSelectIndex": 1}],
            }
        ]
    )

    assert skill.functions == [ScriptFunction(target=SkillTarget.TARGET_ONE, act_select_index=1)]


def test_same_target_with_different_act_select_index_stays_distinct() -> None:
    functions = [
        {"funcType": "addState", "funcTargetType": "ptOne"},
        {"funcType": "addState", "funcTargetType": "ptOne", "svals": [{"ActSelectIndex": 1}]},
    ]

    skill = create_skill(functions=functions)

    assert skill.functions == [
        ScriptFunction(target=SkillTarget.TARGET_ONE),
        ScriptFunction(target=SkillTarget.TARGET_ONE, act_select_index=1),
    ]


def test_same_target_and_act_select_index_are_removed() -> None:
    functions = [
        {"funcType": "addState", "funcTargetType": "ptOne", "svals": [{"ActSelectIndex": 1}]},
        {"funcType": "addState", "funcTargetType": "ptOne", "svals": [{"ActSelectIndex": 1}]},
    ]

    skill = create_skill(functions=functions)

    assert skill.functions == [ScriptFunction(target=SkillTarget.TARGET_ONE, act_select_index=1)]


def test_two_buttons_create_choice2() -> None:
    skill = create_skill(scripts=select_add_info_scripts(["Buster", "Arts"]))

    assert skill.functions == [
        ScriptFunction(
            target=SkillTarget.CHOICE_2,
            choice2=Choice2Detail(detail="Choose one", option_a="Buster", option_b="Arts"),
        )
    ]


def test_three_buttons_create_choice3() -> None:
    skill = create_skill(scripts=select_add_info_scripts(["Buster", "Arts", "Quick"]))

    assert skill.functions == [
        ScriptFunction(
            target=SkillTarget.CHOICE_3,
            choice3=Choice3Detail(
                detail="Choose one", option_a="Buster", option_b="Arts", option_c="Quick"
            ),
        )
    ]


def test_other_button_counts_are_ignored() -> None:
    skill = create_skill(scripts=select_add_info_scripts(["Buster"]))

    assert skill.functions == [ScriptFunction(target=SkillTarget.TARGET_ALL)]


def test_empty_button_names_are_skipped() -> None:
    scripts = {"SelectAddInfo": [{"title": "Choose", "btn": [{"name": ""}, {"name": "Arts"}]}]}

    skill = create_skill(scripts=scripts)

    assert skill.functions == [ScriptFunction(target=SkillTarget.TARGET_ALL)]


def test_unnamed_buttons_fall_back_to_buff_details() -> None:
    # Jade Rabbit 2301100 skill 2535550: art-only buttons, labels from the
    # buffs of the functions gated to each button index.
    scripts = select_add_info_script_buttons(
        [{"image": "btn_select_003"}, {"image": "btn_select_004"}]
    )
    functions = [
        gated_buff_function(0, "宝具を全体攻撃宝具に変更する"),
        gated_buff_function(1, "宝具を単体攻撃宝具に変更する"),
    ]

    skill = create_skill(scripts=scripts, functions=functions)

    assert skill.functions == [
        ScriptFunction(
            target=SkillTarget.CHOICE_2,
            choice2=Choice2Detail(
                detail="Choose one",
                option_a="宝具を全体攻撃宝具に変更する",
                option_b="宝具を単体攻撃宝具に変更する",
            ),
        )
    ]


def test_three_unnamed_buttons_fall_back_to_buff_details() -> None:
    scripts = select_add_info_script_buttons(
        [{"image": "btn_0"}, {"image": "btn_1"}, {"image": "btn_2"}]
    )
    functions = [
        gated_buff_function(0, "Detail zero"),
        gated_buff_function(1, "Detail one"),
        gated_buff_function(2, "Detail two"),
    ]

    skill = create_skill(scripts=scripts, functions=functions)

    assert skill.functions == [
        ScriptFunction(
            target=SkillTarget.CHOICE_3,
            choice3=Choice3Detail(
                detail="Choose one",
                option_a="Detail zero",
                option_b="Detail one",
                option_c="Detail two",
            ),
        )
    ]


def test_named_button_keeps_script_name_over_buff_fallback() -> None:
    scripts = select_add_info_script_buttons([{"name": "Buster"}, {"image": "btn_select_004"}])
    functions = [
        gated_buff_function(0, "Ignored detail"),
        gated_buff_function(1, "Arts detail"),
    ]

    skill = create_skill(scripts=scripts, functions=functions)

    assert skill.functions == [
        ScriptFunction(
            target=SkillTarget.CHOICE_2,
            choice2=Choice2Detail(detail="Choose one", option_a="Buster", option_b="Arts detail"),
        )
    ]


def test_buffless_gated_function_is_skipped_for_later_one() -> None:
    scripts = select_add_info_script_buttons(
        [{"image": "btn_select_003"}, {"image": "btn_select_004"}]
    )
    functions = [
        gated_buff_function(0, ""),
        gated_buff_function(1, "Late detail one"),
        gated_buff_function(0, "Late detail zero"),
    ]

    skill = create_skill(scripts=scripts, functions=functions)

    assert skill.functions == [
        ScriptFunction(
            target=SkillTarget.CHOICE_2,
            choice2=Choice2Detail(
                detail="Choose one", option_a="Late detail zero", option_b="Late detail one"
            ),
        )
    ]


def test_unnamed_buttons_without_gated_buff_details_are_skipped() -> None:
    scripts = select_add_info_script_buttons(
        [{"image": "btn_select_003"}, {"image": "btn_select_004"}]
    )
    functions = [{"funcType": "addState", "funcTargetType": "ptAll"}]

    skill = create_skill(scripts=scripts, functions=functions)

    assert skill.functions == [ScriptFunction(target=SkillTarget.TARGET_ALL)]


def test_duplicate_targets_are_removed() -> None:
    functions = [
        {"funcType": "addState", "funcTargetType": "ptOne"},
        {"funcType": "addState", "funcTargetType": "ptOne"},
    ]

    skill = create_skill(functions=functions)

    assert skill.functions == [ScriptFunction(target=SkillTarget.TARGET_ONE)]
