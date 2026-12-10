"""FFmpeg assembly pipeline (RSA-703). The only place a subprocess is started for video.

Boundary rules (the reason this file exists in one piece):
* Binaries come from site config by absolute path (``resolve_binary``); never from a request, never via a shell.
* Every command is a fixed argument LIST built here. The only variable parts are validated numbers and file names the
  workspace generated (``safe_name``: letters, digits, dot, dash, underscore, space; no separators, no colon, never a
  leading dash). Subtitle and narration text only ever travels inside a file, never in an argument.
* Runs use ``shell=False``, no stdin, a scrubbed environment, the job workspace as working directory (so file
  arguments are bare names), low priority, a hard timeout, ``-fs`` and a post-check output size cap, and the whole
  process tree is killed on timeout.
* One render at a time per bench: ``RenderLock`` (Frappe cache lock with an expiry, or in memory in tests).
* Tests inject a ``Runner`` (see ``fake_runner.FakeRunner``); nothing here needs a real FFmpeg to be tested.
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from reckon_sales_agent.contracts.errors import (
    ProviderUnavailable,
    SalesAgentError,
    Timeout,
    ValidationFailed,
)
from reckon_sales_agent.storage.workspace import safe_file_name

DIMENSIONS = {"9:16": (720, 1280), "16:9": (1280, 720), "1:1": (720, 720)}
FPS = 30
MAX_OUTPUT_BYTES = 150 * 1024 * 1024
STRICT_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,99}$")
ALLOWED_EXT = {".mp4", ".wav", ".mp3", ".srt", ".txt"}
SUBTITLE_STYLE = "FontSize=18,Outline=1,Alignment=2,MarginV=60"
BASE = ("-hide_banner", "-loglevel", "error", "-nostdin", "-y")


_FILTER_CACHE: dict[str, bool] = {}          # ffmpeg path -> has the subtitles filter


class RenderBusy(SalesAgentError):
    code = "render_busy"


# --------------------------------------------------------------------------- config, validation

@dataclass(frozen=True)
class FFmpegConfig:
    ffmpeg: str
    ffprobe: str
    timeout_seconds: float = 300.0
    probe_timeout_seconds: float = 30.0
    max_output_bytes: int = MAX_OUTPUT_BYTES
    threads: int = 1
    nice: int = 10
    burn_subtitles: bool = True
    lock_ttl_seconds: int = 1500


def resolve_binary(configured: str | None, name: str) -> str:
    """Absolute path of ffmpeg/ffprobe: the configured path, else ``shutil.which``. Plain error if not usable."""
    candidate = (configured or "").strip() or shutil.which(name) or ""
    path = Path(candidate) if candidate else None
    if path is None or not path.is_absolute() or not path.is_file():
        raise ProviderUnavailable("Video assembly is not set up on this server yet. Ask your administrator.",
                                  f"{name} not found at an absolute path", code="ffmpeg_missing")
    return str(path)


def safe_name(name: str, extensions: set[str] | None = None) -> str:
    """A workspace-generated file name. Stricter than the workspace rule: nothing a filter or option parser could eat."""
    safe_file_name(name)
    if not STRICT_NAME.match(name) or ".." in name:
        raise ValidationFailed("This file name cannot be used.", "ffmpeg file name")
    if Path(name).suffix.lower() not in (extensions or ALLOWED_EXT):
        raise ValidationFailed("This file type cannot be used.", "ffmpeg file extension")
    return name


def _num(value, low: float, high: float, what: str) -> str:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value) \
            or value < low or value > high:
        raise ValidationFailed("A video setting is out of range.", f"{what}={value!r}")
    return f"{float(value):.3f}"


def scrub_detail(text: str, *, workdir: str | os.PathLike = "", binaries: tuple[str, ...] = (), limit: int = 1500) -> str:
    """The last ``limit`` characters of FFmpeg's error output for a technical log field: scratch and binary paths are
    replaced, control characters dropped. It is never shown in the API or the UI."""
    out = (text or "")[-limit * 2:]
    for needle, label in [(str(workdir), "<scratch>"), *((b, "<tool>") for b in binaries)]:
        if needle and needle not in (".", "/"):
            out = out.replace(needle, label).replace(needle.replace("\\", "/"), label)
    out = re.sub(r"(?:/[\w.\-]+){3,}|[A-Za-z]:\\[^\s:'\"]+", "<path>", out)     # any other absolute path
    out = "".join(ch if ch in "\n\t" or ch >= " " else " " for ch in out)
    return out.strip()[-limit:]


def _int(value, low: int, high: int, what: str) -> str:
    if isinstance(value, bool) or not isinstance(value, int) or value < low or value > high:
        raise ValidationFailed("A video setting is out of range.", f"{what}={value!r}")
    return str(value)


# --------------------------------------------------------------------------- argument builders (pure)

def _head(cfg: FFmpegConfig) -> list[str]:
    return [cfg.ffmpeg, *BASE, "-threads", _int(cfg.threads, 1, 4, "threads")]


def _tail(cfg: FFmpegConfig, dst: str) -> list[str]:
    return ["-threads", _int(cfg.threads, 1, 4, "threads"),
            "-fs", _int(cfg.max_output_bytes, 1024, 2 ** 31 - 1, "max_output_bytes"), safe_name(dst, {".mp4"})]


def build_normalize_args(cfg: FFmpegConfig, src: str, dst: str, width: int, height: int, seconds: float) -> list[str]:
    """One scene clip to the common size, frame rate and codec, silent, cut to its planned length."""
    w, h = _int(width, 64, 2160, "width"), _int(height, 64, 3840, "height")
    vf = f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,fps={FPS},format=yuv420p"
    return [*_head(cfg), "-i", safe_name(src, {".mp4"}), "-t", _num(seconds, 0.1, 60, "seconds"), "-vf", vf, "-an",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-movflags", "+faststart", *_tail(cfg, dst)]


def build_concat_list(names: list[str]) -> str:
    """Text of the concat list file (written to the workspace, never passed as an argument)."""
    if not names or len(names) > 24:
        raise ValidationFailed("The video has no scenes to join.", "concat count")
    return "".join(f"file '{safe_name(n, {'.mp4'})}'\n" for n in names)


def build_concat_args(cfg: FFmpegConfig, list_name: str, dst: str) -> list[str]:
    return [*_head(cfg), "-f", "concat", "-safe", "1", "-protocol_whitelist", "file", "-i",
            safe_name(list_name, {".txt"}), "-c", "copy", "-movflags", "+faststart", *_tail(cfg, dst)]


def build_audio_mix_args(cfg: FFmpegConfig, video: str, audio: str, dst: str, seconds: float | None = None) -> list[str]:
    """Put the voice track under the picture. The voice is padded with silence (``apad`` is endless), so the picture
    decides the length: ``-shortest`` ends at the picture and ``-t`` is a hard bound in case the picture is unknown."""
    bound = ["-t", _num(seconds, 0.1, 600, "seconds")] if seconds is not None else []
    return [*_head(cfg), "-i", safe_name(video, {".mp4"}), "-i", safe_name(audio, {".wav", ".mp3"}),
            "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-af", "apad", "-c:a", "aac", "-b:a", "128k", "-ar", "44100",
            "-ac", "2", "-shortest", *bound, "-movflags", "+faststart", *_tail(cfg, dst)]


def build_test_clip_args(cfg: FFmpegConfig, dst: str, width: int, height: int, seconds: float) -> list[str]:
    """A tiny genuine MP4 (test pattern, silent AAC track) for the fake video provider's real-media mode."""
    w, h, secs = _int(width, 64, 2160, "width"), _int(height, 64, 3840, "height"), _num(seconds, 0.1, 60, "seconds")
    return [*_head(cfg), "-f", "lavfi", "-i", f"testsrc=size={w}x{h}:rate=15:duration={secs}",
            "-f", "lavfi", "-i", f"anullsrc=r=44100:cl=stereo:d={secs}", "-t", secs, "-c:v", "libx264",
            "-preset", "ultrafast", "-crf", "35", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "32k", "-shortest",
            "-movflags", "+faststart", *_tail(cfg, dst)]


def build_filters_args(cfg: FFmpegConfig) -> list[str]:
    return [cfg.ffmpeg, "-hide_banner", "-nostdin", "-filters"]


def build_burn_subtitles_args(cfg: FFmpegConfig, video: str, srt: str, dst: str) -> list[str]:
    """Burn the subtitle file into the picture. The file name is validated; the text is only in the file."""
    name = safe_name(srt, {".srt"})
    return [*_head(cfg), "-i", safe_name(video, {".mp4"}), "-vf", f"subtitles=filename={name}:force_style='{SUBTITLE_STYLE}'",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-c:a", "copy", "-movflags", "+faststart",
            *_tail(cfg, dst)]


def build_soft_subtitles_args(cfg: FFmpegConfig, video: str, srt: str, dst: str) -> list[str]:
    """Add the subtitles as a selectable track (needs no subtitle renderer)."""
    return [*_head(cfg), "-i", safe_name(video, {".mp4"}), "-i", safe_name(srt, {".srt"}), "-map", "0", "-map", "1",
            "-c", "copy", "-c:s", "mov_text", "-movflags", "+faststart", *_tail(cfg, dst)]


def build_probe_args(cfg: FFmpegConfig, name: str) -> list[str]:
    return [cfg.ffprobe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", "-i",
            safe_name(name, {".mp4", ".wav", ".mp3"})]


def build_volumedetect_args(cfg: FFmpegConfig, name: str) -> list[str]:
    return [cfg.ffmpeg, "-hide_banner", "-nostdin", "-threads", _int(cfg.threads, 1, 4, "threads"), "-i",
            safe_name(name, {".mp4", ".wav", ".mp3"}), "-vn", "-af", "volumedetect", "-f", "null", "-"]


# --------------------------------------------------------------------------- probe parsing

@dataclass(frozen=True)
class ProbeInfo:
    duration: float
    width: int
    height: int
    size: int
    has_video: bool
    has_audio: bool
    fps: float = 0.0
    video_codec: str = ""
    audio_codec: str = ""


def _fps(text: str) -> float:
    try:
        num, _, den = str(text).partition("/")
        return round(float(num) / float(den or 1), 3) if float(den or 1) else 0.0
    except (TypeError, ValueError):
        return 0.0


def parse_probe(stdout: str) -> ProbeInfo:
    """Facts from ``ffprobe -print_format json``. Anything unreadable is a plain failure, not a guess."""
    try:
        data = json.loads(stdout)
        streams = data.get("streams") or []
        fmt = data.get("format") or {}
        video = next((s for s in streams if s.get("codec_type") == "video"), None)
        audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
        duration = float(fmt.get("duration") or (video or {}).get("duration") or 0)
        return ProbeInfo(duration=duration, width=int((video or {}).get("width") or 0),
                         height=int((video or {}).get("height") or 0), size=int(fmt.get("size") or 0),
                         has_video=video is not None, has_audio=audio is not None,
                         fps=_fps((video or {}).get("r_frame_rate") or "0/1"),
                         video_codec=str((video or {}).get("codec_name") or ""),
                         audio_codec=str((audio or {}).get("codec_name") or ""))
    except (ValueError, TypeError, AttributeError):
        raise ValidationFailed("The finished video could not be read back.", "ffprobe output unreadable") from None


_MEAN = re.compile(r"mean_volume:\s*(-?\d+(?:\.\d+)?|-inf)\s*dB")
_MAX = re.compile(r"max_volume:\s*(-?\d+(?:\.\d+)?|-inf)\s*dB")


def parse_volumedetect(stderr: str) -> tuple[float, float] | None:
    """(mean dB, max dB) from the volumedetect report; None when the file has no audio to measure."""
    mean, peak = _MEAN.search(stderr or ""), _MAX.search(stderr or "")
    if not mean or not peak:
        return None
    return float(mean.group(1).replace("-inf", "-120")), float(peak.group(1).replace("-inf", "-120"))


# --------------------------------------------------------------------------- running a process

@dataclass
class RunResult:
    returncode: int
    stdout: str = ""
    stderr: str = ""
    timed_out: bool = False


class Runner(Protocol):
    def run(self, args: list[str], cwd: str, timeout: float) -> RunResult: ...


def _child_env() -> dict[str, str]:
    """No inherited secrets: only what a plain tool run needs."""
    env = {"PATH": os.environ.get("PATH", ""), "LC_ALL": "C"}
    if sys.platform == "win32":
        env["SYSTEMROOT"] = os.environ.get("SYSTEMROOT", "")
    return env


def kill_tree(proc: subprocess.Popen) -> None:
    """Kill the process and everything it started."""
    try:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, timeout=15, check=False)
        else:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError, subprocess.SubprocessError):
        pass
    try:
        proc.kill()
    except OSError:
        pass


class SubprocessRunner:
    """The real runner: no shell, new process group, low priority, hard timeout, capped output text."""

    MAX_TEXT = 64 * 1024

    def __init__(self, nice: int = 10):
        self.nice = nice

    def _spawn_kwargs(self) -> dict:
        if sys.platform == "win32":
            flags = subprocess.CREATE_NEW_PROCESS_GROUP | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
            return {"creationflags": flags}
        nice = self.nice
        return {"start_new_session": True, "preexec_fn": (lambda: os.nice(nice)) if nice else None}

    def run(self, args: list[str], cwd: str, timeout: float) -> RunResult:
        if not args or not isinstance(args, list) or not all(isinstance(a, str) for a in args):
            raise ValidationFailed("The video step could not be started.", "bad argument list")
        proc = subprocess.Popen(args, cwd=cwd, shell=False, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, env=_child_env(), **self._spawn_kwargs())
        try:
            out, err = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            kill_tree(proc)
            try:
                proc.communicate(timeout=10)
            except subprocess.SubprocessError:
                pass
            return RunResult(-1, "", "", timed_out=True)
        return RunResult(proc.returncode, out.decode("utf-8", "replace")[:self.MAX_TEXT],
                         err.decode("utf-8", "replace")[:self.MAX_TEXT])


# --------------------------------------------------------------------------- render lock

class RenderLock(Protocol):
    def acquire(self, owner: str, ttl_seconds: int) -> bool: ...
    def release(self, owner: str) -> None: ...


class MemoryRenderLock:
    """In-process lock with expiry (tests, single-process smoke runs)."""

    def __init__(self, now: Callable[[], float] = time.time):
        self.now, self._owner, self._until = now, None, 0.0

    def acquire(self, owner: str, ttl_seconds: int) -> bool:
        if self._owner and self.now() < self._until and self._owner != owner:
            return False
        self._owner, self._until = owner, self.now() + ttl_seconds
        return True

    def release(self, owner: str) -> None:
        if self._owner == owner:
            self._owner, self._until = None, 0.0


class FrappeCacheRenderLock:
    """One render per bench: ``SET key owner NX EX ttl`` on the bench's Redis cache. Expires on its own if a worker
    dies. Imports Frappe lazily. NOTE: verify on the sandbox bench (the unit tests use ``MemoryRenderLock``)."""

    KEY = "rsa_video_render_lock"

    def _conn(self):
        import frappe

        return frappe.cache

    def acquire(self, owner: str, ttl_seconds: int) -> bool:
        return bool(self._conn().set(self.KEY, owner, nx=True, ex=int(ttl_seconds)))

    def release(self, owner: str) -> None:
        conn = self._conn()
        current = conn.get(self.KEY)
        current = current.decode() if isinstance(current, bytes) else current
        if current == owner:
            conn.delete(self.KEY)


def make_test_clip(cfg: FFmpegConfig, runner: Runner, workspaces, width: int, height: int, seconds: float) -> bytes:
    """Real-media mode of the fake video provider: a tiny genuine MP4, made by the configured FFmpeg through the same
    isolated runner, inside its own short-lived scratch folder (always removed)."""
    job = f"fakeclip-{os.urandom(6).hex()}"
    folder = workspaces.allocate(job)
    try:
        result = runner.run(build_test_clip_args(cfg, "clip.mp4", width, height, seconds), str(folder),
                            cfg.timeout_seconds)
        path = workspaces.file_path(job, "clip.mp4")
        if result.timed_out or result.returncode != 0 or not path.is_file() or path.stat().st_size <= 0:
            exc = ProviderUnavailable("The sample scene could not be made.", "test clip render failed",
                                      code="render_failed")
            exc.technical_detail = "step test clip: " + scrub_detail(result.stderr, workdir=folder,
                                                                     binaries=(cfg.ffmpeg, cfg.ffprobe))
            raise exc
        with open(path, "rb") as handle:
            return handle.read(cfg.max_output_bytes)
    finally:
        workspaces.release(job)


# --------------------------------------------------------------------------- the assembler

@dataclass
class AssemblyPlan:
    """Everything the assembler needs, as workspace file names (never paths, never text)."""
    clips: list[tuple[str, float]]            # (scene clip file, planned seconds), in scene order
    width: int
    height: int
    output: str                               # final file name
    audio: str | None = None
    subtitles: str | None = None              # an .srt file name
    steps: list[str] = field(default_factory=list)


class Assembler:
    def __init__(self, cfg: FFmpegConfig, runner: Runner, lock: RenderLock, workdir: Path):
        self.cfg, self.runner, self.lock, self.workdir = cfg, runner, lock, Path(workdir)

    # -- one step ------------------------------------------------------------------------------------------
    def _fail(self, exc: SalesAgentError, step: str, text: str) -> SalesAgentError:
        """Attach the failing step and a scrubbed stderr tail for the job's technical field (never user-facing)."""
        tail = scrub_detail(text, workdir=self.workdir, binaries=(self.cfg.ffmpeg, self.cfg.ffprobe))
        exc.technical_detail = f"step {step}: {tail}" if tail else f"step {step}"
        return exc

    def _step(self, args: list[str], output: str | None, timeout: float | None = None,
              label: str | None = None) -> RunResult:
        step = label or output or "probe"
        result = self.runner.run(args, str(self.workdir), timeout or self.cfg.timeout_seconds)
        if result.timed_out:
            self._drop(output)
            raise self._fail(Timeout("Putting the video together took too long and was stopped. Please try again.",
                                     "ffmpeg timeout", code="render_timeout"), step, "timed out")
        if result.returncode != 0:
            self._drop(output)
            raise self._fail(ProviderUnavailable("The video could not be put together. Please try again.",
                                                 f"ffmpeg exit {result.returncode}", code="render_failed"),
                             step, f"exit {result.returncode}: {result.stderr or ''}")
        if output:
            path = self.workdir / output
            size = path.stat().st_size if path.is_file() else 0
            if size <= 0:
                raise self._fail(ProviderUnavailable("The video could not be put together. Please try again.",
                                                     "ffmpeg produced no output", code="render_failed"),
                                 step, "no output file")
            if size >= self.cfg.max_output_bytes:
                self._drop(output)
                raise self._fail(ValidationFailed("The finished video is too large.", "output size cap",
                                                  code="render_too_large"), step, f"output {size} bytes")
        return result

    def can_burn_subtitles(self) -> bool:
        """True when this FFmpeg build has the ``subtitles`` filter (libass). Probed once per binary."""
        key = self.cfg.ffmpeg
        if key not in _FILTER_CACHE:
            try:
                result = self.runner.run(build_filters_args(self.cfg), str(self.workdir), self.cfg.probe_timeout_seconds)
                found = result.returncode == 0 and re.search(r"^\s*\S+\s+subtitles\s", result.stdout or "", re.M)
                _FILTER_CACHE[key] = bool(found)
            except (OSError, ValidationFailed):
                _FILTER_CACHE[key] = False
        return _FILTER_CACHE[key]

    def _drop(self, name: str | None) -> None:
        if name:
            (self.workdir / name).unlink(missing_ok=True)

    # -- probing -------------------------------------------------------------------------------------------
    def probe(self, name: str) -> ProbeInfo:
        result = self._step(build_probe_args(self.cfg, name), None, self.cfg.probe_timeout_seconds, label="probe")
        return parse_probe(result.stdout)

    def loudness(self, name: str) -> tuple[float, float] | None:
        result = self._step(build_volumedetect_args(self.cfg, name), None, self.cfg.probe_timeout_seconds,
                            label="loudness")
        return parse_volumedetect(result.stderr)

    # -- the render ----------------------------------------------------------------------------------------
    def assemble(self, plan: AssemblyPlan, owner: str) -> str:
        """Run the whole render under the bench-wide lock. Returns the final file name; intermediates are removed."""
        output = safe_name(plan.output, {".mp4"})
        for clip, seconds in plan.clips:                      # every name and number is checked before anything runs
            safe_name(clip, {".mp4"})
            _num(seconds, 0.1, 60, "seconds")
        if plan.audio:
            safe_name(plan.audio, {".wav", ".mp3"})
        if plan.subtitles:
            safe_name(plan.subtitles, {".srt"})
        if not self.lock.acquire(owner, self.cfg.lock_ttl_seconds):
            raise RenderBusy("Another video is being put together. Yours will start shortly.", "render lock busy")
        made: list[str] = []
        try:
            normalized = []
            for index, (clip, seconds) in enumerate(plan.clips, 1):
                name = f"norm-{index:02d}.mp4"
                self._step(build_normalize_args(self.cfg, clip, name, plan.width, plan.height, seconds), name,
                           label=f"normalize scene {index}")
                made.append(name)
                normalized.append(name)
            (self.workdir / "concat.txt").write_text(build_concat_list(normalized), encoding="ascii")
            made.append("concat.txt")
            current = "joined.mp4"
            self._step(build_concat_args(self.cfg, "concat.txt", current), current, label="join scenes")
            made.append(current)
            if plan.audio:
                total = sum(seconds for _, seconds in plan.clips)
                self._step(build_audio_mix_args(self.cfg, current, plan.audio, "mixed.mp4", total), "mixed.mp4",
                           label="add voiceover")
                made.append("mixed.mp4")
                current = "mixed.mp4"
            if plan.subtitles:
                current = self._subtitle_step(current, plan.subtitles, made)
            (self.workdir / output).unlink(missing_ok=True)
            os.replace(self.workdir / current, self.workdir / output)
            made = [m for m in made if m != current]
            return output
        finally:
            self.lock.release(owner)
            for name in made:
                self._drop(name)

    def _subtitle_step(self, current: str, srt: str, made: list[str]) -> str:
        if self.cfg.burn_subtitles and self.can_burn_subtitles():
            try:
                self._step(build_burn_subtitles_args(self.cfg, current, srt, "subbed.mp4"), "subbed.mp4",
                           label="burn subtitles")
                made.append("subbed.mp4")
                return "subbed.mp4"
            except ProviderUnavailable:          # no subtitle renderer in this FFmpeg build: use a selectable track
                pass
        self._step(build_soft_subtitles_args(self.cfg, current, srt, "subbed.mp4"), "subbed.mp4",
                   label="add subtitle track")
        made.append("subbed.mp4")
        return "subbed.mp4"
