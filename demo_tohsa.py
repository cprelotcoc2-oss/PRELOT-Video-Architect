"""
PRELOT-Video-Architect - Demo: storyboard "Tiohtia"
-------------------------------------------------------
End-to-end example following prelot_template_artlist_storyboard.md
sections 2 and 5: a SongContext, a shared ContinuityProfile (forest
clearing, campfire, night), and two shots that inherit continuity
automatically where left blank.

Run:
    python demo_tohsa.py
"""

from continuity import CharacterDNA, CinematographyDNA, ContinuityProfile, EnvironmentDNA
from prompt_architect import PromptArchitect
from storyboard import ShotBlock, SongContext, StoryboardRequest


def build_storyboard() -> StoryboardRequest:
    sb = StoryboardRequest(
        song_context=SongContext(
            project="Tiohtia",
            artist="PRELOT",
            mood="nocturne, feu de camp, foret, emotion sans melancolie",
            bpm=120,
            genre="Organic / Afro / Deep House",
        ),
        continuity=ContinuityProfile(
            character=CharacterDNA(
                gender="female",
                wardrobe="flowing dark linen dress, minimal jewelry",
                hair="long dark hair, loose",
                notes="no face close-up unless specified per shot",
            ),
            environment=EnvironmentDNA(
                location="forest clearing",
                fire=True,
                night=True,
                weather="clear, light mist near ground",
            ),
            cinematography=CinematographyDNA(
                lens="35mm",
                movement_default="slow handheld orbit",
                lighting="warm firelight, cool moonlight fill",
                lut="warm amber shadows, desaturated blues",
            ),
        ),
    )

    sb.add_shot(
        ShotBlock(
            shot_id="01_establishing",
            subject="A woman with long dark hair, flowing dark linen dress",
            environment="Forest clearing at night, campfire, light ground mist",
            action="She slowly walks toward the fire, gaze lifted upward",
            composition="9:16 vertical, medium-full shot, low eye-level angle",
            camera="Slow handheld orbit, 35mm lens",
            lighting="Warm firelight on skin, cool moonlight rim light",
            style="Organic, cinematic, filmic grain, warm amber shadows",
            fx="Sparks drifting upward from the fire",
            physics="Fabric moving naturally with slow walk, hair drifting slightly",
            continuity_note="Reference shot - establishes character wardrobe and environment",
            negative="no neon colors, no oversaturation, no face close-up, no text overlay",
            duration=8,
            aspect_ratio="9:16",
            resolution="1080p",
            provider="artlist",
            mode="text_to_video",
        )
    )

    sb.add_shot(
        ShotBlock(
            shot_id="02_by_the_fire",
            action="She kneels by the fire, reaches a hand toward the warmth",
            composition="9:16 vertical, close-full shot, eye-level angle",
            continuity_note="Same character wardrobe and environment as shot 01",
            negative="no neon colors, no oversaturation, no text overlay",
            duration=6,
            aspect_ratio="9:16",
            resolution="1080p",
            provider="artlist",
            mode="text_to_video",
        )
    )

    return sb


def main() -> None:
    storyboard = build_storyboard()
    architect = PromptArchitect()

    compiled = storyboard.compile_all(architect)

    print("=== Storyboard JSON (StoryboardRequest) ===")
    print(storyboard.to_json())

    print("\n=== Compiled prompts (provider: artlist) ===")
    for c in compiled:
        status = "OK" if c.is_within_limit else "OVER LIMIT"
        flag = " [TRUNCATED]" if c.truncated else ""
        print(f"\n--- {c.shot_id} [{status}, {c.length}/{c.max_length} chars]{flag} ---")
        print(c.text)


if __name__ == "__main__":
    main()
