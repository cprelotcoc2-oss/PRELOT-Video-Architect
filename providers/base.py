"""
PRELOT-Video-Architect - Provider Adapter (base interface)
--------------------------------------------------------------
See PRELOT_PROJECT_VISION.md section 21.

Every video-generation backend (Artlist, Kling, Luma, Runway,
local ComfyUI...) implements this interface so the rest of the app
(Prompt Architect, Storyboard, UI) never depends on a specific
vendor's request/response shape.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict


class VideoProvider(ABC):
    name: str = "base"

    @abstractmethod
    def generate(self, request: Dict[str, Any]) -> str:
        """Submit a generation request, return a generation_id."""
        raise NotImplementedError

    @abstractmethod
    def get_status(self, generation_id: str) -> str:
        """Return a status string: queued / running / done / error."""
        raise NotImplementedError

    @abstractmethod
    def download(self, generation_id: str) -> bytes:
        """Return the generated asset's bytes once status == done."""
        raise NotImplementedError
