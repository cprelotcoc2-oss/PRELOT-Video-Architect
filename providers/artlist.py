"""
PRELOT-Video-Architect - Artlist Provider Adapter
------------------------------------------------------
See PRELOT_PROJECT_VISION.md sections 19-22, and prior MCP exploration:

  - Artlist's public/enterprise API only covers the music catalog,
    not Studio (image/video generation, saved characters/locations).
  - The practical integration path today is the Artlist MCP connector
    (https://mcp.artlist.io/mcp), added as a custom connector and
    driven through Claude — not a direct HTTP call from a standalone
    Python process.
  - Generations via MCP consume existing Artlist plan credits and
    save to the connected Artlist account.

This adapter therefore does NOT call Artlist directly. It exists so
the rest of PRELOT-Video-Architect (Prompt Architect, Storyboard) can
be built and tested today against a stable interface, and later be
wired to:
  (a) a local MCP bridge process this app talks to, or
  (b) a future public Artlist Studio API, if one ships.

generate() / get_status() / download() raise NotImplementedError with
a clear message rather than silently no-op-ing, so nobody mistakes
this stub for a working integration.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Optional

from providers.base import VideoProvider


@dataclass
class VisualGenerationRequest:
    """Matches PRELOT_PROJECT_VISION.md section 22."""

    provider: str = "artlist"
    mode: str = "text_to_video"  # image_to_video | text_to_video | image_to_image
    prompt: str = ""
    duration: int = 8
    aspect_ratio: str = "9:16"
    resolution: str = "1080p"
    references: Dict[str, str] = field(default_factory=dict)  # first_frame, character, environment
    camera: str = ""
    motion: str = ""
    negative: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


class ArtlistProvider(VideoProvider):
    name = "artlist"

    def __init__(self, mcp_bridge: Optional[Any] = None):
        """
        mcp_bridge: an optional client object that actually talks to the
        Artlist MCP connector (generate/get_status/download methods).
        Left None in this standalone module since MCP orchestration
        happens on the Claude side today, not from local Python.
        """
        self.mcp_bridge = mcp_bridge

    def generate(self, request: Dict[str, Any]) -> str:
        if self.mcp_bridge is None:
            raise NotImplementedError(
                "ArtlistProvider has no MCP bridge configured. Route this "
                "VisualGenerationRequest through the Artlist MCP connector "
                "(https://mcp.artlist.io/mcp) via Claude instead of calling "
                "this stub directly."
            )
        return self.mcp_bridge.generate(request)

    def get_status(self, generation_id: str) -> str:
        if self.mcp_bridge is None:
            raise NotImplementedError("No MCP bridge configured for ArtlistProvider.")
        return self.mcp_bridge.get_status(generation_id)

    def download(self, generation_id: str) -> bytes:
        if self.mcp_bridge is None:
            raise NotImplementedError("No MCP bridge configured for ArtlistProvider.")
        return self.mcp_bridge.download(generation_id)
