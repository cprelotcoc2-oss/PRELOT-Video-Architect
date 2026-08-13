"""
PRELOT-Video-Architect - Visual Continuity
--------------------------------------------
Implements the `continuity` object described in
prelot_template_artlist_storyboard.md, section 2.

One StoryboardRequest carries a single Continuity DNA (character +
environment + cinematography), shared by every shot, so wardrobe /
location / camera language don't need to be retyped per shot.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Optional


@dataclass
class CharacterDNA:
    gender: str = ""
    wardrobe: str = ""
    hair: str = ""
    notes: str = ""


@dataclass
class EnvironmentDNA:
    location: str = ""
    fire: bool = False
    night: bool = False
    weather: str = ""


@dataclass
class CinematographyDNA:
    lens: str = ""
    movement_default: str = ""
    lighting: str = ""
    lut: str = ""


@dataclass
class ContinuityProfile:
    character: CharacterDNA = field(default_factory=CharacterDNA)
    environment: EnvironmentDNA = field(default_factory=EnvironmentDNA)
    cinematography: CinematographyDNA = field(default_factory=CinematographyDNA)

    def to_dict(self) -> dict:
        return {
            "character": asdict(self.character),
            "environment": asdict(self.environment),
            "cinematography": asdict(self.cinematography),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ContinuityProfile":
        return cls(
            character=CharacterDNA(**data.get("character", {})),
            environment=EnvironmentDNA(**data.get("environment", {})),
            cinematography=CinematographyDNA(**data.get("cinematography", {})),
        )
