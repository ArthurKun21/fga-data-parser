from pydantic import Field

from .enums import CardType, NoblePhantasmTarget, ServantFlag
from .models import Model
from .skill import Skill, SkillLocked


class NoblePhantasm(Model):
    id: int
    num: int
    name: str
    detail: str
    card_type: CardType
    targets: list[NoblePhantasmTarget] = Field(default_factory=list)
    # Raw stage gates (see SkillLocked); an ungated entry can still lose
    # stages to a gated slot sibling (pipeline._resolve_stages).
    locked: list[SkillLocked] = Field(default_factory=list)
    # Stages the noble Phantasm is usable in, resolved per slot exactly like
    # Skill.ascensions / Skill.costumes.
    ascensions: list[int] = Field(default_factory=list)
    costumes: list[int] = Field(default_factory=list)


class ServantAssetGroup(Model):
    ascension: dict[str, str] = Field(default_factory=dict)
    costume: dict[str, str] = Field(default_factory=dict)
    transform_group: dict[str, str] = Field(default_factory=dict)


class ServantAssets(Model):
    chara_graph: ServantAssetGroup
    faces: ServantAssetGroup
    commands: ServantAssetGroup
    status: ServantAssetGroup


class AppendPassiveSkill(Model):
    id: int
    num: int
    name: str
    original_name: str
    detail: str
    icon: str


class AppendPassive(Model):
    num: int
    skill: AppendPassiveSkill


class Costume(Model):
    # Key of the servant's costume assets and of Skill.costumes.
    battle_chara_id: int
    # Atlas costume id (11+), the costume side of SkillLocked; 0 for costume assets the
    # lore export lists no costume for (Hyde shares Jekyll's costume).
    costume_id: int
    # Ascensions in which the same gated skills and NPs are usable as in the costume. Empty
    # when the servant's kit does not change with the ascension, or no ascension has the
    # costume's kit.
    ascensions: list[int]
    # Ids of the servant's skills and noble Phantasms usable in the costume, in servant
    # order.
    skill_ids: list[int]
    np_ids: list[int]
    appearance_ascensions: list[int] = Field(default_factory=list)


class Servant(Model):
    id: int
    collection_no: int
    name: str
    class_name: str
    rarity: int
    flag: ServantFlag
    assets: ServantAssets
    gender: str
    nps: list[NoblePhantasm]
    skills: list[Skill]
    append_passives: list[AppendPassive]
    # One per key of assets.faces.costume, in ascending order.
    costumes: list[Costume]
    # Servant ids this form swaps with (via transform skills or NPs); always
    # references both ways even when the raw data only transforms one way.
    alternate_forms_id: list[int] = Field(default_factory=list)
