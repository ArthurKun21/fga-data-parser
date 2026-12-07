import logging
from dataclasses import dataclass, field
from typing import Any, Self

from .enums import SkillTarget

logger = logging.getLogger(__name__)

# The ascension stage of each limitCount 0-4. A stage is what the asset maps
# are keyed by and what the game shows: the second ascension covers
# limitCounts 1 and 2, the third and fourth are limitCounts 3 and 4.
ASCENSION_STAGE_BY_LIMIT_COUNT = {0: 1, 1: 2, 2: 2, 3: 3, 4: 4}

# Valid ascension stages, the key space of every ascension asset map.
ASCENSION_STAGE_MIN = 1
ASCENSION_STAGE_MAX = 4


def ascension_stage(limit_count: int) -> int:
    """Convert a raw limitCount 0-4 into its ascension stage 1-4.

    Args:
        limit_count (int): The raw limitCount.

    Returns:
        int: The ascension stage.

    Raises:
        ValueError: The limitCount is not 0-4.
    """
    try:
        return ASCENSION_STAGE_BY_LIMIT_COUNT[limit_count]
    except KeyError:
        raise ValueError(f"Unknown limitCount: {limit_count}") from None


@dataclass
class Choice2Detail:
    detail: str
    option_a: str
    option_b: str


@dataclass
class Choice3Detail:
    detail: str
    option_a: str
    option_b: str
    option_c: str


@dataclass
class NoblePhantasm2Update:
    detail: str
    option_a: str
    option_b: str


@dataclass
class NoblePhantasm3Update:
    detail: str
    option_a: str
    option_b: str
    option_c: str


@dataclass
class TransformDetail:
    # target: id of the servant being transformed into (raw svals "Value").
    # ascension: the ascension stage (1-4) the servant is transformed into
    # (raw svals "SetLimitCount", a limitCount); None when the servant keeps
    # its current stage. Only meaningful when target is the servant's own id.
    target: int
    ascension: int | None = None


@dataclass
class ScriptFunction:
    target: SkillTarget
    # 0-based index of the SelectAddInfo choice button that gates this action;
    # None = unconditional. The choice entry runs first, then only the actions
    # whose index matches the picked button run.
    act_select_index: int | None = None
    choice2: Choice2Detail | None = None
    choice3: Choice3Detail | None = None
    np2: NoblePhantasm2Update | None = None
    np3: NoblePhantasm3Update | None = None
    transform: TransformDetail | None = None


@dataclass
class SkillLocked:
    # One stage: exactly one side is meaningful. costume carries the id of a
    # costume stage (11+), ascension that of an ascension stage (1-4); None =
    # not that kind of stage.
    costume: int | None = None
    ascension: int | None = None


@dataclass
class Skill:
    id: int
    num: int
    name: str
    detail: str
    icon: str
    cooldown: int
    functions: list[ScriptFunction] = field(default_factory=list)
    # Stage gates (see SkillLocked); empty = available in every form
    # (see pipeline._equip_costume_locks).
    locked: list[SkillLocked] = field(default_factory=list)
    # Stages where a gated skill of the same slot takes over (see
    # pipeline._apply_displacements); empty = never displaced.
    displaced: list[SkillLocked] = field(default_factory=list)
    # Ascension stage (1-4) the servant must have reached to unlock the skill
    # (raw "condLimitCount" converted); 0 = no ascension requirement.
    unlock_ascension: int = 0

    @classmethod
    def create(
        cls,
        id: int,
        num: int,
        name: str,
        detail: str,
        icon: str,
        cooldown: list[int],
        scripts: dict[str, Any],
        functions: list[dict[str, Any]],
        locked: list[SkillLocked],
        unlock_ascension: int = 0,
    ) -> Self:
        """
        Create a new Skill instance from raw Atlas data.

        Args:
            id (int):
                The unique identifier of the skill.
            num (int):
                The skill number.
            name (str):
                The name of the skill.
            detail (str):
                The description or details of the skill.
            icon (str):
                The icon path or identifier for the skill.
            cooldown (list[int]):
                The cooldown values per skill level; only the highest is kept.
            scripts (dict[str, Any]):
                The skill's raw "script" dictionary.
            functions (list[dict[str, Any]]):
                The skill's raw "functions" list.
            locked (list[SkillLocked]):
                The stages this skill is gated to; empty when it is available
                in every form.
            unlock_ascension (int):
                The ascension the skill unlocks at; 0 by default.

        Returns:
            Skill: A new instance of the Skill class.
        """
        script_functions: list[ScriptFunction] = []

        # Choices come from the script, every other target from the functions.
        choice = cls._check_for_choice_from_scripts(scripts, functions)
        if choice is not None:
            script_functions.append(choice)
        script_functions.extend(cls._check_functions(functions))

        # If no target is found, default to [SkillTarget.TARGET_ALL]
        if len(script_functions) == 0:
            script_functions.append(ScriptFunction(target=SkillTarget.TARGET_ALL))

        script_functions = cls._dedupe_functions(script_functions)

        # Only take the highest cooldown value
        return cls(
            id=id,
            num=num,
            name=name,
            detail=detail,
            icon=icon,
            cooldown=max(cooldown, default=0),
            functions=script_functions,
            locked=locked,
            unlock_ascension=unlock_ascension,
        )

    @staticmethod
    def _check_for_choice_from_scripts(
        scripts: dict[str, Any], functions: list[dict[str, Any]]
    ) -> ScriptFunction | None:
        """
        Build the choice ScriptFunction from a skill's "script" dictionary.

        Looks for 'SelectAddInfo' and maps its title and button names onto a
        Choice2/Choice3 entry. The title becomes the payload detail because the
        raw button entries carry no description text. Button counts other than
        2 or 3 are ignored.

        Some skills (e.g. 2301100 skill 2535550) use art-only buttons with no
        "name". Those buttons fall back to the detail of the first buff of the
        first function whose svals ActSelectIndex equals the button index —
        btn array position and ActSelectIndex value are the same 0-based
        branch. Buttons that resolve to neither are dropped.

        Args:
            scripts (dict[str, Any]): A dictionary containing script information
                with 'SelectAddInfo' data.
            functions (list[dict[str, Any]]): The skill's raw "functions" list,
                used to name unnamed buttons.

        Returns:
            ScriptFunction | None: The choice entry, or None when the script
                has no usable selection.
        """
        select_add_info: list[dict[str, Any]] = scripts.get("SelectAddInfo", [])
        if len(select_add_info) == 0:
            return None

        first_select_add_info = select_add_info[0]
        title = first_select_add_info.get("title", "")

        button_info: list[dict[str, Any]] = first_select_add_info.get("btn", [])
        options: list[str] = []
        for index, button in enumerate(button_info):
            name = button.get("name", "")
            if not name:
                name = Skill._buff_detail_for_index(functions, index)
            if name:
                options.append(name)

        match len(options):
            case 2:
                return ScriptFunction(
                    target=SkillTarget.CHOICE_2,
                    choice2=Choice2Detail(detail=title, option_a=options[0], option_b=options[1]),
                )
            case 3:
                return ScriptFunction(
                    target=SkillTarget.CHOICE_3,
                    choice3=Choice3Detail(
                        detail=title,
                        option_a=options[0],
                        option_b=options[1],
                        option_c=options[2],
                    ),
                )
            case _:
                if options:
                    logger.debug(
                        "Ignoring %d command buttons from scripts: %s",
                        len(options),
                        options,
                    )
                return None

    @staticmethod
    def _buff_detail_for_index(functions: list[dict[str, Any]], index: int) -> str:
        """
        Label an unnamed choice button through the functions gated to it.

        The first function whose svals ActSelectIndex equals the button index
        carries the branch's buff; its detail is the label. A function without
        a usable detail is skipped so a later function on the same branch can
        still supply one.

        Args:
            functions (list[dict[str, Any]]): The skill's raw "functions" list.
            index (int): The 0-based choice button index.

        Returns:
            str: The buff detail, or "" when no gated function has one.
        """
        for function in functions:
            if Skill._act_select_index(function) != index:
                continue
            buffs: list[dict[str, Any]] = function.get("buffs", [])
            if buffs:
                detail = buffs[0].get("detail", "")
                if detail:
                    return detail
        return ""

    @staticmethod
    def _check_functions(functions: list[dict[str, Any]]) -> list[ScriptFunction]:
        """
        Derive the function-driven ScriptFunction entries from raw Atlas functions.

        Each relevant function contributes at most one entry. The command NP type
        change is appended last because it spans several functions: the
        player-team function's funcPopupText describes the effect (the payload
        detail) and each enemy-team function's funcPopupText is one option.

        Args:
            functions (list[dict[str, Any]]): The skill's raw "functions" list.

        Returns:
            list[ScriptFunction]: The derived entries, possibly empty.
        """
        script_functions: list[ScriptFunction] = []

        np_detail: str | None = None
        np_options: list[str] = []

        for function in functions:
            target_type = function.get("funcTargetType", "")
            if len(target_type) == 0:
                continue

            match target_type:
                case "ptOne":
                    script_functions.append(
                        ScriptFunction(
                            target=SkillTarget.TARGET_ONE,
                            act_select_index=Skill._act_select_index(function),
                        )
                    )
                case "ptselectOneSub":
                    script_functions.append(
                        ScriptFunction(
                            target=SkillTarget.ORDER_CHANGE,
                            act_select_index=Skill._act_select_index(function),
                        )
                    )
                case "commandTypeSelfTreasureDevice":
                    popup_text = function.get("funcPopupText", "")
                    if function.get("funcTargetTeam", "") == "enemy":
                        if popup_text:
                            np_options.append(popup_text)
                    elif np_detail is None:
                        np_detail = popup_text
                case _:
                    pass

            match function.get("funcType", ""):
                case "transformServant":
                    script_functions.append(Skill._transform_function(function))
                case _:
                    pass

        match len(np_options):
            case 2:
                script_functions.append(
                    ScriptFunction(
                        target=SkillTarget.COMMAND_NP_TYPE_2,
                        np2=NoblePhantasm2Update(
                            detail=np_detail or "",
                            option_a=np_options[0],
                            option_b=np_options[1],
                        ),
                    )
                )
            case 3:
                script_functions.append(
                    ScriptFunction(
                        target=SkillTarget.COMMAND_NP_TYPE_3,
                        np3=NoblePhantasm3Update(
                            detail=np_detail or "",
                            option_a=np_options[0],
                            option_b=np_options[1],
                            option_c=np_options[2],
                        ),
                    )
                )
            case _:
                # Command NP options are only meaningful alongside a
                # CommandNPType2/3 target, so drop orphans.
                if np_options:
                    logger.debug("Ignoring %d command NP types: %s", len(np_options), np_options)

        return script_functions

    @staticmethod
    def _act_select_index(function: dict[str, Any]) -> int | None:
        """
        Read the ActSelectIndex condition from a raw function.

        svals are per skill level but the value is identical across all of
        them, so the first entry is enough; None = unconditional.

        Args:
            function (dict[str, Any]): The raw function.

        Returns:
            int | None: The 0-based choice button index, or None.
        """
        svals: list[dict[str, Any]] = function.get("svals", [])
        if not svals:
            return None
        return svals[0].get("ActSelectIndex")

    @staticmethod
    def _transform_function(function: dict[str, Any]) -> ScriptFunction:
        """
        Build the Transform entry from a transformServant function.

        The payload needs the transform target's servant id (svals "Value") and
        the ascension stage it is transformed into (svals "SetLimitCount", a
        limitCount). The stage is None when the servant keeps its current one:
        no SetLimitCount, or UseUserSpecifiedLimitCount is 1. Without svals
        there is nothing to record, so only the target survives.

        Args:
            function (dict[str, Any]): The raw transformServant function.

        Returns:
            ScriptFunction: The transform entry.
        """
        svals: list[dict[str, Any]] = function.get("svals", [])
        if not svals:
            return ScriptFunction(target=SkillTarget.TRANSFORM)

        transform_info = svals[0]
        keeps_stage = "SetLimitCount" not in transform_info or (
            transform_info.get("UseUserSpecifiedLimitCount") == 1
        )
        return ScriptFunction(
            target=SkillTarget.TRANSFORM,
            act_select_index=Skill._act_select_index(function),
            transform=TransformDetail(
                target=transform_info.get("Value", 0),
                ascension=None if keeps_stage else ascension_stage(transform_info["SetLimitCount"]),
            ),
        )

    @staticmethod
    def _dedupe_functions(functions: list[ScriptFunction]) -> list[ScriptFunction]:
        """Collapse consecutive entries with the same target and condition into the first."""
        deduped: list[ScriptFunction] = []
        for function in functions:
            if (
                deduped
                and deduped[-1].target == function.target
                and deduped[-1].act_select_index == function.act_select_index
            ):
                previous = deduped[-1]
                previous.choice2 = previous.choice2 or function.choice2
                previous.choice3 = previous.choice3 or function.choice3
                previous.np2 = previous.np2 or function.np2
                previous.np3 = previous.np3 or function.np3
                previous.transform = previous.transform or function.transform
                continue
            deduped.append(function)
        return deduped
