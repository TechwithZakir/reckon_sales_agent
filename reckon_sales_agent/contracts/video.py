"""Video and voice contract (docs/architecture/contracts.md section 13). Lead-owned; no Frappe imports."""

from __future__ import annotations

from typing import Literal, Protocol

from pydantic import BaseModel, Field, model_validator

MAX_SCENES = 12
MAX_SCENE_SECONDS = 10.0
MAX_TOTAL_SECONDS = 60.0
VideoAspect = Literal["9:16", "16:9", "1:1", "4:5"]
VideoJobStatus = Literal["queued", "storyboard_review", "generating_scenes", "voice", "assembling", "quality_check",
                         "needs_review", "uploading", "completed", "failed", "cancelled"]


class Scene(BaseModel):
    no: int = Field(ge=1, le=MAX_SCENES)
    visual_prompt: str = Field(min_length=3, max_length=1200)
    narration: str = Field(default="", max_length=600)
    seconds: float = Field(gt=0, le=MAX_SCENE_SECONDS)


class Storyboard(BaseModel):
    """Typed, bounded plan a person approves before any scene is paid for."""
    title: str = Field(min_length=1, max_length=140)
    language: Literal["English", "Bangla"] = "English"
    aspect_ratio: VideoAspect = "9:16"
    scenes: list[Scene] = Field(min_length=1, max_length=MAX_SCENES)

    @model_validator(mode="after")
    def _bounded(self) -> Storyboard:
        if [s.no for s in self.scenes] != list(range(1, len(self.scenes) + 1)):
            raise ValueError("Scene numbers must run 1, 2, 3 without gaps.")
        if sum(s.seconds for s in self.scenes) > MAX_TOTAL_SECONDS:
            raise ValueError(f"The video may be at most {int(MAX_TOTAL_SECONDS)} seconds long.")
        return self


class VideoRequest(BaseModel):
    campaign: str | None = None
    brief: str = Field(min_length=3, max_length=4000)
    language: Literal["English", "Bangla"] = "English"
    aspect_ratio: VideoAspect = "9:16"
    target_seconds: float = Field(default=15.0, ge=5.0, le=MAX_TOTAL_SECONDS)
    with_voiceover: bool = True
    with_subtitles: bool = True
    reference_asset_ids: list[str] = Field(default_factory=list)
    provider_tier: Literal["economy", "standard", "premium"] = "standard"
    budget_limit: float | None = None
    idempotency_key: str | None = None


class VideoJobRef(BaseModel):
    job_id: str
    status: VideoJobStatus
    estimated_cost: float = 0.0
    trace_id: str


class VideoProvider(Protocol):
    """One video model adapter. Returns the clip bytes only to the pipeline (temp workspace), never to state."""
    def estimate_cost(self, seconds: float, aspect_ratio: str, tier: str) -> float: ...
    def generate_scene(self, prompt: str, seconds: float, aspect_ratio: str, reference_bytes: list[bytes]) -> tuple[bytes, dict]: ...


class TTSProvider(Protocol):
    def supports(self, language: str) -> bool: ...
    def estimate_cost(self, characters: int) -> float: ...
    def synthesize(self, text: str, language: str) -> tuple[bytes, dict]: ...


class STTProvider(Protocol):
    def supports(self, language: str) -> bool: ...
    def estimate_cost(self, seconds: float) -> float: ...
    def transcribe(self, audio: bytes, language: str) -> list[tuple[float, float, str]]: ...  # (start, end, text)


class VideoService(Protocol):
    """Implemented in reckon_sales_agent/media/video/service.py (Lane A); company comes from the server session."""
    def create_storyboard(self, company: str, user: str, request: VideoRequest) -> VideoJobRef: ...
    def get_storyboard(self, company: str, user: str, job_id: str) -> Storyboard: ...
    def approve_storyboard(self, company: str, user: str, job_id: str, storyboard: Storyboard | None = None) -> VideoJobRef:
        """Approving (optionally with edits, re-validated) is what releases the scene spend."""
    def get_job(self, company: str, user: str, job_id: str) -> dict: ...
    def cancel_job(self, company: str, user: str, job_id: str) -> VideoJobRef: ...
    def retry_scene(self, company: str, user: str, job_id: str, scene_no: int) -> VideoJobRef: ...
