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
    # Stage gates (see SkillLocked); empty = available in every form.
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
    # Servant ids this form swaps with (via transform skills or NPs); always
    # references both ways even when the raw data only transforms one way.
    alternate_forms_id: list[int] = Field(default_factory=list)
