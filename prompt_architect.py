"""
PRELOT-Video-Architect - Prompt Architect
--------------------------------------------
Compiles a ShotBlock (+ optional ContinuityProfile) into a single
provider-ready prompt string, following the exact rules in
prelot_template_artlist_storyboard.md, sections 3, 4 and 6.

Blocks (section 3):
    SUBJECT, ENVIRONMENT, ACTION, COMPOSITION, CAMERA, LIGHTING,
    STYLE, FX, PHYSICS, CONTINUITY, NEGATIVE, OUTPUT

Compilation formula (section 4):
    [SUBJECT], [ACTION], in [ENVIRONMENT].
    Camera: [CAMERA]. Lighting: [LIGHTING]. Style: [STYLE].
    [FX]. [PHYSICS]. Negative: [NEGATIVE].

COMPOSITION, CONTINUITY and OUTPUT are not folded into the compiled
sentence itself (see section 5's worked example) — COMPOSITION/OUTPUT
stay as generation metadata on the shot, CONTINUITY is a human-facing
note. What IS inherited from continuity automatically (section 6,
bullet 1) is the underlying content of SUBJECT / ENVIRONMENT / CAMERA
/ LIGHTING / STYLE whenever a shot leaves them blank.

Truncation priority if the compiled prompt exceeds MAX_PROMPT_LENGTH
(section 4): shorten STYLE first, then drop FX, then drop PHYSICS,
then trim NEGATIVE to its first few terms. SUBJECT / ACTION / CAMERA
/ LIGHTING are never cut.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from continuity import CharacterDNA, CinematographyDNA, ContinuityProfile, EnvironmentDNA
    from storyboard import ShotBlock

# PRELOT_PROJECT_VISION.md section 15 / template header.
MAX_PROMPT_LENGTH = 2000


@dataclass
class CompiledPrompt:
    shot_id: str
    provider: str
    text: str
    length: int
    max_length: int
    truncated: bool

    @property
    def is_within_limit(self) -> bool:
        return self.length <= self.max_length


def _continuity_subject(character: "CharacterDNA") -> str:
    return ", ".join(p for p in (character.gender, character.wardrobe, character.hair) if p)


def _continuity_environment(environment: "EnvironmentDNA") -> str:
    parts = [environment.location]
    if environment.night:
        parts.append("night")
    if environment.fire:
        parts.append("campfire")
    if environment.weather:
        parts.append(environment.weather)
    return ", ".join(p for p in parts if p)


def _continuity_camera(cine: "CinematographyDNA") -> str:
    return ", ".join(p for p in (cine.movement_default, cine.lens) if p)


class PromptArchitect:
    """
    Merges a ShotBlock with an optional ContinuityProfile and compiles
    the result into a single prompt string, enforcing MAX_PROMPT_LENGTH
    automatically per the truncation rule in section 4.
    """

    def compile_prompt(
        self,
        shot: "ShotBlock",
        continuity: Optional["ContinuityProfile"] = None,
        max_length: int = MAX_PROMPT_LENGTH,
    ) -> CompiledPrompt:
        subject = shot.subject or (_continuity_subject(continuity.character) if continuity else "")
        environment = shot.environment or (
            _continuity_environment(continuity.environment) if continuity else ""
        )
        camera = shot.camera or (_continuity_camera(continuity.cinematography) if continuity else "")
        lighting = shot.lighting or (continuity.cinematography.lighting if continuity else "")
        style = shot.style or (continuity.cinematography.lut if continuity else "")
        action = shot.action
        fx = shot.fx
        physics = shot.physics
        negative = shot.negative

        truncated = False
        text = self._render(subject, action, environment, camera, lighting, style, fx, physics, negative)

        if len(text) > max_length and style:
            truncated = True
            style = self._shorten(style)
            text = self._render(subject, action, environment, camera, lighting, style, fx, physics, negative)

        if len(text) > max_length and fx:
            truncated = True
            fx = ""
            text = self._render(subject, action, environment, camera, lighting, style, fx, physics, negative)

        if len(text) > max_length and physics:
            truncated = True
            physics = ""
            text = self._render(subject, action, environment, camera, lighting, style, fx, physics, negative)

        if len(text) > max_length and negative:
            truncated = True
            negative = self._trim_negative(negative)
            text = self._render(subject, action, environment, camera, lighting, style, fx, physics, negative)

        return CompiledPrompt(
            shot_id=shot.shot_id,
            provider=shot.provider,
            text=text,
            length=len(text),
            max_length=max_length,
            truncated=truncated,
        )

    @staticmethod
    def _render(subject, action, environment, camera, lighting, style, fx, physics, negative) -> str:
        parts = [f"{subject}, {action}, in {environment}.".strip()]
        if camera:
            parts.append(f"Camera: {camera}.")
        if lighting:
            parts.append(f"Lighting: {lighting}.")
        if style:
            parts.append(f"Style: {style}.")
        if fx:
            parts.append(f"FX: {fx}.")
        if physics:
            parts.append(f"Physics: {physics}.")
        if negative:
            parts.append(f"Negative: {negative}.")
        return " ".join(p for p in parts if p and p != ".")

    @staticmethod
    def _shorten(style: str) -> str:
        terms = [t.strip() for t in style.split(",") if t.strip()]
        return ", ".join(terms[: max(1, len(terms) // 2)])

    @staticmethod
    def _trim_negative(negative: str) -> str:
        terms = [t.strip() for t in negative.split(",") if t.strip()]
        return ", ".join(terms[:3])
