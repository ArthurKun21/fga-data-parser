"""Convert parsed models into protobuf messages for the .pb outputs."""

from google.protobuf.message import Message

from . import common_pb2, craft_essence_pb2, mystic_code_pb2, servant_pb2
from .craft_essence import CraftEssence, CraftEssenceSkill
from .mystic_code import MysticCode
from .servant import (
    AppendPassive,
    AppendPassiveSkill,
    Costume,
    NoblePhantasm,
    Servant,
    ServantAssetGroup,
    ServantAssets,
)
from .skill import ScriptFunction, Skill, SkillLocked


def servants_to_bytes(servants: list[Servant]) -> bytes:
    """Serialize servants into servant_data.pb bytes."""
    return _serialize(
        servant_pb2.ServantList(servants=[_servant_message(servant) for servant in servants])
    )


def craft_essences_to_bytes(craft_essences: list[CraftEssence]) -> bytes:
    """Serialize craft essences into craft_essence_data.pb bytes."""
    return _serialize(
        craft_essence_pb2.CraftEssenceList(
            craft_essences=[_craft_essence_message(ce) for ce in craft_essences]
        )
    )


def mystic_codes_to_bytes(mystic_codes: list[MysticCode]) -> bytes:
    """Serialize mystic codes into mystic_code_data.pb bytes."""
    return _serialize(
        mystic_code_pb2.MysticCodeList(
            mystic_codes=[_mystic_code_message(mystic_code) for mystic_code in mystic_codes]
        )
    )


def _serialize(message: Message) -> bytes:
    return message.SerializeToString(deterministic=True)


def _servant_message(servant: Servant) -> servant_pb2.Servant:
    return servant_pb2.Servant(
        id=servant.id,
        collection_no=servant.collection_no,
        name=servant.name,
        class_name=servant.class_name,
        rarity=servant.rarity,
        flag=servant_pb2.Servant.ServantFlag.Value(servant.flag.name),
        assets=_servant_assets_message(servant.assets),
        gender=servant.gender,
        nps=[_noble_phantasm_message(np) for np in servant.nps],
        skills=[_skill_message(skill) for skill in servant.skills],
        append_passives=[
            _append_passive_message(append_passive) for append_passive in servant.append_passives
        ],
        costumes=[_costume_message(costume) for costume in servant.costumes],
        alternate_forms_id=servant.alternate_forms_id,
    )


def _costume_message(costume: Costume) -> servant_pb2.Costume:
    message = servant_pb2.Costume(
        id=costume.id,
        battle_chara_id=costume.battle_chara_id,
        short_name=costume.short_name,
        costume_collection_no=costume.costume_collection_no,
    )
    if costume.ascension is not None:
        message.ascension = costume.ascension
    return message


def _noble_phantasm_message(noble_phantasm: NoblePhantasm) -> servant_pb2.NoblePhantasm:
    return servant_pb2.NoblePhantasm(
        id=noble_phantasm.id,
        num=noble_phantasm.num,
        name=noble_phantasm.name,
        detail=noble_phantasm.detail,
        card_type=common_pb2.CardType.Value(noble_phantasm.card_type.name),
        targets=[
            servant_pb2.NoblePhantasmTarget.Value(target.name) for target in noble_phantasm.targets
        ],
        locked=[_skill_locked_message(lock) for lock in noble_phantasm.locked],
        displaced=[_skill_locked_message(lock) for lock in noble_phantasm.displaced],
    )


def _skill_locked_message(lock: SkillLocked) -> common_pb2.SkillLocked:
    message = common_pb2.SkillLocked()
    if lock.costume is not None:
        message.costume = lock.costume
    if lock.ascension is not None:
        message.ascension = lock.ascension
    return message


def _servant_assets_message(assets: ServantAssets) -> servant_pb2.ServantAssets:
    return servant_pb2.ServantAssets(
        chara_graph=_servant_asset_group_message(assets.chara_graph),
        faces=_servant_asset_group_message(assets.faces),
        commands=_servant_asset_group_message(assets.commands),
        status=_servant_asset_group_message(assets.status),
    )


def _servant_asset_group_message(group: ServantAssetGroup) -> servant_pb2.ServantAssetGroup:
    return servant_pb2.ServantAssetGroup(
        ascension=group.ascension,
        costume=group.costume,
        transform_group=group.transform_group,
    )


def _append_passive_message(append_passive: AppendPassive) -> servant_pb2.AppendPassive:
    return servant_pb2.AppendPassive(
        num=append_passive.num,
        skill=_append_passive_skill_message(append_passive.skill),
    )


def _append_passive_skill_message(
    skill: AppendPassiveSkill,
) -> servant_pb2.AppendPassiveSkill:
    return servant_pb2.AppendPassiveSkill(
        id=skill.id,
        num=skill.num,
        name=skill.name,
        original_name=skill.original_name,
        detail=skill.detail,
        icon=skill.icon,
    )


def _skill_message(skill: Skill) -> common_pb2.Skill:
    return common_pb2.Skill(
        id=skill.id,
        num=skill.num,
        name=skill.name,
        detail=skill.detail,
        icon=skill.icon,
        cooldown=skill.cooldown,
        functions=[_script_function_message(function) for function in skill.functions],
        locked=[_skill_locked_message(lock) for lock in skill.locked],
        displaced=[_skill_locked_message(lock) for lock in skill.displaced],
        unlock_ascension=skill.unlock_ascension,
    )


def _script_function_message(function: ScriptFunction) -> common_pb2.ScriptFunction:
    message = common_pb2.ScriptFunction(target=common_pb2.SkillTarget.Value(function.target.name))
    if function.act_select_index is not None:
        message.act_select_index = function.act_select_index
    if function.choice2 is not None:
        message.choice2.detail = function.choice2.detail
        message.choice2.optionA = function.choice2.option_a
        message.choice2.optionB = function.choice2.option_b
    if function.choice3 is not None:
        message.choice3.detail = function.choice3.detail
        message.choice3.optionA = function.choice3.option_a
        message.choice3.optionB = function.choice3.option_b
        message.choice3.optionC = function.choice3.option_c
    if function.np2 is not None:
        message.np2.detail = function.np2.detail
        message.np2.optionA = function.np2.option_a
        message.np2.optionB = function.np2.option_b
    if function.np3 is not None:
        message.np3.detail = function.np3.detail
        message.np3.optionA = function.np3.option_a
        message.np3.optionB = function.np3.option_b
        message.np3.optionC = function.np3.option_c
    if function.transform is not None:
        message.transform.target = function.transform.target
        if function.transform.ascension is not None:
            message.transform.ascension = function.transform.ascension
    return message


def _craft_essence_message(craft_essence: CraftEssence) -> craft_essence_pb2.CraftEssence:
    return craft_essence_pb2.CraftEssence(
        id=craft_essence.id,
        collection_no=craft_essence.collection_no,
        name=craft_essence.name,
        original_name=craft_essence.original_name,
        type=craft_essence.type,
        flag=craft_essence_pb2.CraftEssence.CraftEssenceFlag.Value(craft_essence.flag.name),
        rarity=craft_essence.rarity,
        cost=craft_essence.cost,
        assets=craft_essence_pb2.CraftEssenceAssets(
            chara_graph=craft_essence.assets.chara_graph,
            faces=craft_essence.assets.faces,
            equip_face=craft_essence.assets.equip_face,
        ),
        atk_max=craft_essence.atk_max,
        hp_max=craft_essence.hp_max,
        skills=[_craft_essence_skill_message(skill) for skill in craft_essence.skills],
    )


def _craft_essence_skill_message(
    skill: CraftEssenceSkill,
) -> craft_essence_pb2.CraftEssenceSkill:
    return craft_essence_pb2.CraftEssenceSkill(
        id=skill.id,
        name=skill.name,
        original_name=skill.original_name,
        detail=skill.detail,
    )


def _mystic_code_message(mystic_code: MysticCode) -> mystic_code_pb2.MysticCode:
    return mystic_code_pb2.MysticCode(
        id=mystic_code.id,
        name=mystic_code.name,
        assets=mystic_code_pb2.Assets(
            male=mystic_code.assets.male,
            female=mystic_code.assets.female,
        ),
        skills=[_skill_message(skill) for skill in mystic_code.skills],
    )
