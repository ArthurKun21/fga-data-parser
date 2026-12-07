from dataclasses import dataclass, field

from .enums import CardType, NoblePhantasmTarget, ServantFlag
from .skill import Skill, SkillLocked

# Stage numbers from here on are costume ids; below are the ascension stages 1-4.
COSTUME_ID_MIN = 11


@dataclass
class NoblePhantasm:
    id: int
    num: int
    name: str
    detail: str
    card_type: CardType
    targets: list[NoblePhantasmTarget] = field(default_factory=list)
    # Stage gates (see SkillLocked); empty = available in every form.
    locked: list[SkillLocked] = field(default_factory=list)
    # Stages where a gated NP of the same slot takes over; empty = never
    # displaced.
    displaced: list[SkillLocked] = field(default_factory=list)


@dataclass
class ServantAssetGroup:
    # Image URLs of one aspect, keyed by stage: ascension by the ascension
    # stages "1"-"4" (commands and status repeat "3" under "4"), costume by
    # the costume's figure id (Costume.battle_chara_id).
    ascension: dict[str, str] = field(default_factory=dict)
    costume: dict[str, str] = field(default_factory=dict)
    transform_group: dict[str, str] = field(default_factory=dict)


@dataclass
class ServantAssets:
    chara_graph: ServantAssetGroup
    faces: ServantAssetGroup
    commands: ServantAssetGroup
    status: ServantAssetGroup


@dataclass
class AppendPassiveSkill:
    id: int
    num: int
    name: str
    original_name: str
    detail: str
    icon: str


@dataclass
class AppendPassive:
    num: int
    skill: AppendPassiveSkill


@dataclass
class Costume:
    # id: the stage number (11+) that skill and NP gates refer to.
    id: int
    # Figure id: the key of the costume asset maps.
    battle_chara_id: int
    short_name: str
    # Release number over all costumes; 0 for story-only variants a player can
    # never equip.
    costume_collection_no: int
    # Ascension stage (1-4) the costume's appearance is tied to; None when the
    # costume works at any ascension. A raw support base limit count that
    # points at another costume id is resolved to that costume's stage.
    ascension: int | None = None


@dataclass
class Servant:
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
    alternate_forms_id: list[int] = field(default_factory=list)
    # Sorted by id; the ascension figures are not listed.
    costumes: list[Costume] = field(default_factory=list)
