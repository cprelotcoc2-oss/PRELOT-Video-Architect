"""
Test manuel de generation d'images (Nano Banana / gemini-3.1-flash-image)
et de video (Veo 3.1) via l'API Gemini (Google AI).

La cle est lue depuis GEMINI_API_KEY (nom standard Google), ou a defaut
GOOGLE_AI_API_KEY. Jamais en dur dans le code.

Usage:
    PowerShell:
        $env:GEMINI_API_KEY = "..."
        python test_google_ai.py
    bash:
        GEMINI_API_KEY=... python test_google_ai.py

Sorties: images et video sauvegardees dans projects/google_ai_test/
"""

import base64
import json
import os
import sys
import time
from pathlib import Path

import requests

BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
IMAGE_MODEL = "gemini-3.1-flash-image"
VIDEO_MODEL = "veo-3.1-generate-preview"

OUTPUT_DIR = Path(__file__).resolve().parent / "projects" / "google_ai_test"


def get_api_key() -> str:
    key = (
        os.environ.get("GEMINI_API_KEY", "").strip()
        or os.environ.get("GOOGLE_AI_API_KEY", "").strip()
    )
    if not key:
        print(
            "ERREUR: aucune cle trouvee (GEMINI_API_KEY ou GOOGLE_AI_API_KEY).\n\n"
            "Pour la definir:\n"
            '  PowerShell:  $env:GEMINI_API_KEY = "..."\n'
            "  cmd.exe:     set GEMINI_API_KEY=...\n"
            "  bash:        export GEMINI_API_KEY=...\n",
            file=sys.stderr,
        )
        sys.exit(1)
    return key


def test_generate_image(api_key: str) -> None:
    print("=" * 70)
    print(f"TEST 1: Generation d'image ({IMAGE_MODEL})")
    print("=" * 70)

    payload = {
        "model": IMAGE_MODEL,
        "input": [
            {
                "type": "text",
                "text": "A red apple on a white background, studio lighting, product photography",
            }
        ],
    }

    response = requests.post(
        f"{BASE_URL}/interactions",
        headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
        json=payload,
        timeout=120,
    )
    print(f"HTTP {response.status_code}")

    data = response.json()

    # Le base64 peut faire des centaines de Ko - on l'affiche tronque pour
    # garder la console lisible, mais l'image complete est sauvegardee sur
    # disque plus bas.
    printable = json.loads(json.dumps(data))
    for step in printable.get("steps", []):
        for block in step.get("content", []):
            if block.get("type") == "image" and "data" in block:
                block["data"] = f"<{len(block['data'])} caracteres base64, tronque pour l'affichage>"
    print(json.dumps(printable, indent=2, ensure_ascii=False))

    response.raise_for_status()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    saved = []
    for step in data.get("steps", []):
        for block in step.get("content", []):
            if block.get("type") == "image" and "data" in block:
                ext = ".png" if "png" in block.get("mime_type", "") else ".jpg"
                path = OUTPUT_DIR / f"test_image_{len(saved) + 1}{ext}"
                path.write_bytes(base64.b64decode(block["data"]))
                saved.append(path)

    if saved:
        print(f"\n{len(saved)} image(s) sauvegardee(s):")
        for p in saved:
            print(f"  {p}")
    else:
        print("\nAucune image trouvee dans la reponse.")


def test_generate_video(api_key: str) -> None:
    print()
    print("=" * 70)
    print(f"TEST 2: Generation video ({VIDEO_MODEL})")
    print("=" * 70)

    payload = {
        "instances": [
            {"prompt": "A red apple slowly rotating on a white background, studio lighting"}
        ],
        "parameters": {
            "resolution": "720p",
            "aspectRatio": "16:9",
            "durationSeconds": 4,
        },
    }

    response = requests.post(
        f"{BASE_URL}/models/{VIDEO_MODEL}:predictLongRunning",
        headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
        json=payload,
        timeout=120,
    )
    print(f"HTTP {response.status_code}")
    data = response.json()
    print(json.dumps(data, indent=2, ensure_ascii=False))
    response.raise_for_status()

    operation_name = data.get("name")
    if not operation_name:
        print("Pas de nom d'operation dans la reponse - impossible de suivre la generation.")
        return

    print(f"\nOperation lancee: {operation_name}")
    print("Attente de la fin de la generation (peut prendre plusieurs minutes)...")

    while True:
        time.sleep(10)
        status_response = requests.get(
            f"{BASE_URL}/{operation_name}",
            headers={"x-goog-api-key": api_key},
            timeout=60,
        )
        status_response.raise_for_status()
        status = status_response.json()

        if status.get("done"):
            print("\nReponse finale de l'operation:")
            print(json.dumps(status, indent=2, ensure_ascii=False))

            samples = (
                status.get("response", {})
                .get("generateVideoResponse", {})
                .get("generatedSamples", [])
            )
            if not samples:
                print("\nAucune video trouvee dans la reponse finale.")
                return

            OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
            for i, sample in enumerate(samples):
                video_uri = sample.get("video", {}).get("uri")
                if not video_uri:
                    continue
                video_response = requests.get(
                    video_uri, headers={"x-goog-api-key": api_key}, timeout=300
                )
                video_response.raise_for_status()
                path = OUTPUT_DIR / f"test_video_{i + 1}.mp4"
                path.write_bytes(video_response.content)
                print(f"Video sauvegardee: {path}")
            return

        print(".", end="", flush=True)


def main() -> None:
    api_key = get_api_key()
    test_generate_image(api_key)
    test_generate_video(api_key)


if __name__ == "__main__":
    main()
