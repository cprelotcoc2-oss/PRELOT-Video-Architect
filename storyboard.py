"""
PRELOT-Video-Architect - Storyboard
--------------------------------------
Implements the StoryboardRequest / ShotBlock structure exactly as
specified in prelot_template_artlist_storyboard.md, sections 1-3.

A StoryboardRequest groups a SongContext (link back to the Composer),
one shared ContinuityProfile, and a list of ShotBlocks. compile_all()
runs every shot through PromptArchitect, inheriting continuity where a
shot leaves a block blank.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import List, Optional

from continuity import ContinuityProfile
from prompt_architect import CompiledPrompt, PromptArchitect


@dataclass
class SongContext:
    """Reference back to the Composer (PRELOT_PROJECT_VISION.md section 6)."""

    project: str = ""
    artist: str = ""
    mood: str = ""
    bpm: int = 0
    genre: str = ""


@dataclass
class ShotBlock:
    """One storyboard shot, expressed in Prompt Architect block form (template section 3)."""

    shot_id: str
    subject: str = ""
    environment: str = ""
    action: str = ""
    composition: str = ""
    camera: str = ""
    lighting: str = ""
    style: str = ""
    fx: str = ""
    physics: str = ""
    continuity_note: str = ""
    negative: str = ""
    duration: int = 8
    aspect_ratio: str = "9:16"
    resolution: str = "1080p"
    provider: str = "artlist"
    mode: str = "text_to_video"
    thumbnail_path: str = ""


@dataclass
class StoryboardRequest:
    song_context: SongContext = field(default_factory=SongContext)
    continuity: ContinuityProfile = field(default_factory=ContinuityProfile)
    shots: List[ShotBlock] = field(default_factory=list)

    def add_shot(self, shot: ShotBlock) -> "StoryboardRequest":
        self.shots.append(shot)
        return self

    def compile_all(self, architect: Optional[PromptArchitect] = None) -> List[CompiledPrompt]:
        architect = architect or PromptArchitect()
        return [architect.compile_prompt(shot, continuity=self.continuity) for shot in self.shots]

    def to_dict(self) -> dict:
        return {
            "song_context": asdict(self.song_context),
            "continuity": self.continuity.to_dict(),
            "shots": [asdict(s) for s in self.shots],
        }

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent, ensure_ascii=False)

    @classmethod
    def from_dict(cls, data: dict) -> "StoryboardRequest":
        sb = cls(
            song_context=SongContext(**data.get("song_context", {})),
            continuity=ContinuityProfile.from_dict(data.get("continuity", {})),
        )
        for s in data.get("shots", []):
            sb.shots.append(ShotBlock(**s))
        return sb

    @classmethod
    def from_json(cls, text: str) -> "StoryboardRequest":
        return cls.from_dict(json.loads(text))
