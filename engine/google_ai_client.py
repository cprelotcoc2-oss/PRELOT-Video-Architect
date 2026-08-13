"""
PRELOT-Video-Architect - Google AI client
------------------------------------------
Thin wrapper over the Gemini API (Interactions API for images, Veo for
video), used by the STORYBOARD step to generate real thumbnails/clips
from a shot's compiled prompt instead of picking a file by hand.

The API key is never stored in this repo. It is read, in order, from:
    1. the GEMINI_API_KEY environment variable
    2. the GOOGLE_AI_API_KEY environment variable
    3. config/secrets.json  -> {"google_ai_api_key": "..."}

config/secrets.json is git-ignored; create it yourself and paste your key
there, or set an environment variable.
"""

from __future__ import annotations

import base64
import io
import json
import os
import time
import wave
from pathlib import Path
from typing import Optional

import requests

BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
IMAGE_MODEL = "gemini-3.1-flash-image"
VIDEO_MODEL = "veo-3.1-generate-preview"
VOICE_MODEL = "gemini-3.1-flash-tts-preview"

# name -> short style hint, shown in the voice picker.
AVAILABLE_VOICES = {
    "Kore": "ferme",
    "Puck": "enjouee",
    "Zephyr": "lumineuse",
    "Sulafat": "chaleureuse",
    "Achird": "amicale",
    "Charon": "informative",
    "Leda": "juvenile",
    "Aoede": "legere",
    "Gacrux": "mature",
    "Schedar": "neutre",
}
DEFAULT_VOICE = "Kore"

SECRETS_PATH = Path(__file__).resolve().parent.parent / "config" / "secrets.json"


def load_api_key() -> Optional[str]:
    """Return the Google AI key from the environment, else config/secrets.json."""
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if key:
        return key

    key = os.environ.get("GOOGLE_AI_API_KEY", "").strip()
    if key:
        return key

    if SECRETS_PATH.exists():
        try:
            data = json.loads(SECRETS_PATH.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return None
        key = str(data.get("google_ai_api_key", "")).strip()
        if key:
            return key

    return None


class MissingGoogleAIKeyError(RuntimeError):
    """Raised when no Google AI API key can be found."""

    def __init__(self):
        super().__init__(
            "No Google AI (Gemini) API key found.\n\n"
            "Set the GEMINI_API_KEY environment variable, or create\n"
            f"{SECRETS_PATH}\n"
            'containing: {"google_ai_api_key": "..."}'
        )


class GoogleAIClient:
    """Generates images (Nano Banana) and video (Veo) from a text prompt."""

    def __init__(self):
        api_key = load_api_key()
        if not api_key:
            raise MissingGoogleAIKeyError()
        self.api_key = api_key

    def _headers(self) -> dict:
        return {"x-goog-api-key": self.api_key, "Content-Type": "application/json"}

    @staticmethod
    def _check_response(response: requests.Response) -> None:
        if response.status_code in (401, 403):
            raise RuntimeError(
                "Cle Google AI invalide ou expiree. Regenere-la sur "
                "aistudio.google.com/apikey"
            )
        if response.status_code == 429:
            raise RuntimeError(
                "Quota ou limite de debit Google AI atteint. Verifie ton "
                "tier sur aistudio.google.com."
            )
        response.raise_for_status()

    def generate_image(self, prompt: str) -> bytes:
        """Generate a single image from a text prompt, return its raw bytes."""
        payload = {
            "model": IMAGE_MODEL,
            "input": [{"type": "text", "text": prompt}],
        }
        response = requests.post(
            f"{BASE_URL}/interactions", headers=self._headers(), json=payload, timeout=120
        )
        self._check_response(response)
        data = response.json()

        for step in data.get("steps", []):
            for block in step.get("content", []):
                if block.get("type") == "image" and "data" in block:
                    return base64.b64decode(block["data"])

        raise RuntimeError("No image returned by the Gemini API.")

    def generate_speech(self, text: str, voice: str = DEFAULT_VOICE) -> bytes:
        """Generate speech audio for text, return a playable WAV file's bytes."""
        payload = {
            "model": VOICE_MODEL,
            "input": text,
            "response_format": {"type": "audio"},
            "generation_config": {"speech_config": [{"voice": voice}]},
        }
        response = requests.post(
            f"{BASE_URL}/interactions", headers=self._headers(), json=payload, timeout=120
        )
        self._check_response(response)
        data = response.json()

        audio_block = None
        channels, sample_rate = 1, 24000
        for step in data.get("steps", []):
            for block in step.get("content", []):
                if block.get("type") == "audio" and "data" in block:
                    audio_block = block
                    channels = block.get("channels", 1)
                    sample_rate = block.get("sample_rate", 24000)
                    break
            if audio_block:
                break

        if audio_block is None:
            raise RuntimeError("No audio returned by the Gemini API.")

        pcm_bytes = base64.b64decode(audio_block["data"])

        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as wav_file:
            wav_file.setnchannels(channels)
            wav_file.setsampwidth(2)
            wav_file.setframerate(sample_rate)
            wav_file.writeframes(pcm_bytes)

        return buffer.getvalue()

    def generate_video(
        self,
        prompt: str,
        resolution: str = "720p",
        aspect_ratio: str = "16:9",
        duration_seconds: int = 4,
        poll_interval: float = 10.0,
        on_progress: Optional[callable] = None,
    ) -> bytes:
        """
        Generate a short video from a text prompt, return its raw bytes.
        Blocks while polling the long-running operation; call this from a
        worker thread, not the UI thread.
        """
        payload = {
            "instances": [{"prompt": prompt}],
            "parameters": {
                "resolution": resolution,
                "aspectRatio": aspect_ratio,
                "durationSeconds": duration_seconds,
            },
        }
        response = requests.post(
            f"{BASE_URL}/models/{VIDEO_MODEL}:predictLongRunning",
            headers=self._headers(),
            json=payload,
            timeout=120,
        )
        self._check_response(response)
        operation_name = response.json().get("name")
        if not operation_name:
            raise RuntimeError("Video generation did not return an operation name.")

        while True:
            time.sleep(poll_interval)
            if on_progress is not None:
                on_progress()

            status_response = requests.get(
                f"{BASE_URL}/{operation_name}", headers=self._headers(), timeout=60
            )
            self._check_response(status_response)
            status = status_response.json()

            if status.get("done"):
                samples = (
                    status.get("response", {})
                    .get("generateVideoResponse", {})
                    .get("generatedSamples", [])
                )
                if not samples:
                    raise RuntimeError("Video generation finished with no output.")

                video_uri = samples[0].get("video", {}).get("uri")
                if not video_uri:
                    raise RuntimeError("Video generation finished with no video URI.")

                video_response = requests.get(
                    video_uri, headers=self._headers(), timeout=300
                )
                self._check_response(video_response)
                return video_response.content
