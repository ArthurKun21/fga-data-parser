import logging
from typing import Any, Self

from pydantic import Field

from .enums import SkillTarget
from .models import Model

logger = logging.getLogger(__name__)

# The game counts five limitCounts for four ascensions: the 2nd ascension spans
# two of them. Ascensions are the keys of the servant ascension assets (1-4).
LIMIT_COUNT_ASCENSION = {0: 1, 1: 2, 2: 2, 3: 3, 4: 4}


class Choice2Detail(Model):
    detail: str
    option_a: str
    option_b: str


class Choice3Detail(Model):
    detail: str
    option_a: str
    option_b: str
    option_c: str


class NoblePhantasm2Update(Model):
    detail: str
    option_a: str
    option_b: str


class NoblePhantasm3Update(Model):
    detail: str
    option_a: str
    option_b: str
    option_c: str


class TransformDetail(Model):
    # target: id of the servant being transformed into (raw svals "Value").
    # ascension: ascension of the transform target as the 1-4 ascension key of
    # the servant ascension assets; 0 when the transform keeps the current
    # ascension. Only meaningful when target is the servant's own id.
    target: int
    ascension: int


class ScriptFunction(Model):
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


class SkillLocked(Model):
    # One stage gate: exactly one side is meaningful. costume carries the
    # limitCount of a costume stage (11+), ascension that of an ascension
    # stage (0-4); None = not that kind of gate.
    costume: int | None = None
    ascension: int | None = None


class Skill(Model):
    id: int
    num: int
    name: str
    detail: str
    icon: str
    cooldown: int
    functions: list[ScriptFunction] = Field(default_factory=list)
    # Stage gates (see SkillLocked and pipeline._equip_costume_locks). Raw: an
    # ungated entry can still lose stages to a gated slot sibling
    # (pipeline._resolve_stages), which is what the lists below record.
    locked: list[SkillLocked] = Field(default_factory=list)
    # Stages the skill is usable in, resolved per slot by
    # pipeline._resolve_stages: ascensions are the keys of the servant's
    # ascension assets (1-4), costumes the keys of its costume assets (the
    # costume's battleCharaId). Both stay empty for mystic-code skills.
    ascensions: list[int] = Field(default_factory=list)
    costumes: list[int] = Field(default_factory=list)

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
        ascensions: list[int] | None = None,
        costumes: list[int] | None = None,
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
                The raw stage gates of the skill; empty when it has none,
                which does not by itself mean it is usable in every stage
                (see ascensions).
            ascensions (list[int]):
                The ascensions (1-4) the skill is usable in; empty until
                pipeline._resolve_stages fills them in.
            costumes (list[int]):
                The costumes (battleCharaId) the skill is usable in; empty
                until pipeline._resolve_stages fills them in.

        Returns:
            Skill: A new instance of the Skill class.
        """
        script_functions: list[ScriptFunction] = []

        # Choices come from the script, every other target from the functions.
        choice = cls._check_for_choice_from_scripts(scripts, functions)
        if choice is not None:
            script_functions.append(choice)
        script_functions.extend(cls._check_functions(functions, skill_id=id))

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
            ascensions=[] if ascensions is None else ascensions,
            costumes=[] if costumes is None else costumes,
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
    def _check_functions(functions: list[dict[str, Any]], *, skill_id: int) -> list[ScriptFunction]:
        """
        Derive the function-driven ScriptFunction entries from raw Atlas functions.

        Each relevant function contributes at most one entry. The command NP type
        change is appended last because it spans several functions: the
        player-team function's funcPopupText describes the effect (the payload
        detail) and each enemy-team function's funcPopupText is one option.

        Args:
            functions (list[dict[str, Any]]): The skill's raw "functions" list.
            skill_id (int): The skill's Atlas id, for error messages.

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
                    script_functions.append(Skill._transform_function(function, skill_id=skill_id))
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
    def _transform_function(function: dict[str, Any], *, skill_id: int) -> ScriptFunction:
        """
        Build the Transform entry from a transformServant function.

        The payload needs the transform target's servant id (svals "Value") and
        its ascension (svals "SetLimitCount" mapped onto the ascension key, 0
        when the ascension is kept); without svals there is nothing to record,
        so only the target survives.

        Args:
            function (dict[str, Any]): The raw transformServant function.
            skill_id (int): The skill's Atlas id, for error messages.

        Returns:
            ScriptFunction: The transform entry.
        """
        svals: list[dict[str, Any]] = function.get("svals", [])
        if not svals:
            return ScriptFunction(target=SkillTarget.TRANSFORM)

        transform_info = svals[0]
        return ScriptFunction(
            target=SkillTarget.TRANSFORM,
            act_select_index=Skill._act_select_index(function),
            transform=TransformDetail(
                target=transform_info.get("Value", 0),
                ascension=Skill._transform_ascension(transform_info, skill_id),
            ),
        )

    @staticmethod
    def _transform_ascension(transform_info: dict[str, Any], skill_id: int) -> int:
        """
        Read the ascension a transform lands on as the ascension key (1-4).

        svals "SetLimitCount" is the game's internal limitCount (0-4). A
        transform without one, or with "UseUserSpecifiedLimitCount" 1, keeps
        the servant's current ascension, which reads as 0. An unmapped
        limitCount raises.

        Args:
            transform_info (dict[str, Any]): The raw transform svals entry.
            skill_id (int): The skill's Atlas id, for the error message.

        Returns:
            int: The ascension key, or 0 when the ascension is kept.
        """
        if transform_info.get("UseUserSpecifiedLimitCount") == 1:
            return 0
        limit_count = transform_info.get("SetLimitCount")
        if limit_count is None:
            return 0
        if limit_count not in LIMIT_COUNT_ASCENSION:
            msg = f"Skill {skill_id}: unknown transform SetLimitCount {limit_count!r}"
            raise ValueError(msg)
        return LIMIT_COUNT_ASCENSION[limit_count]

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
