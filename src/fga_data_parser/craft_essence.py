from pydantic import Field

from .enums import CraftEssenceFlag
from .models import Model


class CraftEssenceSkill(Model):
    id: int
    name: str
    original_name: str
    detail: str


class CraftEssenceAssets(Model):
    chara_graph: dict[str, str]
    faces: dict[str, str]
    equip_face: dict[str, str]


class CraftEssence(Model):
    id: int
    collection_no: int
    name: str
    original_name: str
    type: str
    flag: CraftEssenceFlag
    rarity: int
    cost: int
    assets: CraftEssenceAssets
    atk_max: int
    hp_max: int
    skills: list[CraftEssenceSkill] = Field(default_factory=list)
