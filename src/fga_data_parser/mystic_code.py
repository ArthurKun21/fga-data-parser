from pydantic import Field

from .models import Model
from .skill import Skill


class Assets(Model):
    male: str
    female: str


class MysticCode(Model):
    id: int
    name: str
    assets: Assets
    skills: list[Skill] = Field(default_factory=list)
