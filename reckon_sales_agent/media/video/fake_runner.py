"""A fake FFmpeg runner for tests and sandbox smoke runs without FFmpeg. It understands the argument lists built in
``ffmpeg.py`` and the placeholder clip format of ``providers/video_fake.py`` (and the WAV from ``tts_fake``).
It never executes anything. Every call is recorded in ``calls``.
"""

from __future__ import annotations

import json
from pathlib import Path

from reckon_sales_agent.media.video.ffmpeg import RunResult
from reckon_sales_agent.providers.tts_fake import parse_wav
from reckon_sales_agent.providers.video_fake import make_fake_clip, parse_fake_clip
from reckon_sales_agent.storage.workspace import WorkspaceManager


class FakeRunner:
    def __init__(self, mean_db: float = -22.0, max_db: float = -4.0, fail_on: set[str] | None = None,
                 hang_on: set[str] | None = None, output_override: dict[str, bytes] | None = None,
                 filters_text: str = " ... subtitles        V->V       Render text subtitles onto input video.\n"):
        self.calls: list[list[str]] = []
        self.mean_db, self.max_db = mean_db, max_db
        self.fail_on, self.hang_on = set(fail_on or ()), set(hang_on or ())      # matched against the output name
        self.output_override = dict(output_override or {})
        self.filters_text = filters_text

    # -- helpers ----------------------------------------------------------------------------------------------
    @staticmethod
    def _inputs(args: list[str]) -> list[str]:
        return [args[i + 1] for i, a in enumerate(args) if a == "-i" and i + 1 < len(args)]

    def _clip(self, cwd: str, name: str) -> dict:
        data = (Path(cwd) / name).read_bytes()
        info = parse_fake_clip(data)
        if info is not None:
            return info
        wav = parse_wav(data)
        if wav is not None:
            return {"seconds": wav[0], "width": 0, "height": 0, "audio": True, "subtitles": False, "kind": "audio"}
        raise ValueError("unknown input")

    # -- the runner interface ---------------------------------------------------------------------------------
    def run(self, args: list[str], cwd: str, timeout: float) -> RunResult:
        self.calls.append(list(args))
        tool = Path(args[0]).name.lower()
        if "ffprobe" in tool:
            return self._probe(args, cwd)
        if "volumedetect" in args:
            if self._clip(cwd, self._inputs(args)[0]).get("audio"):
                return RunResult(0, "", f"[Parsed_volumedetect_0] mean_volume: {self.mean_db} dB\n"
                                        f"[Parsed_volumedetect_0] max_volume: {self.max_db} dB\n")
            return RunResult(0, "", "")
        if "-filters" in args:
            return RunResult(0, self.filters_text)
        output = args[-1]
        if output in self.hang_on:
            return RunResult(-1, timed_out=True)
        if output in self.fail_on:
            return RunResult(1, "", "fake failure")
        inputs = self._inputs(args)
        if any(i.startswith("testsrc=") for i in inputs):                         # real-media test clip
            size = inputs[0].split("size=")[1].split(":")[0].split("x")
            merged = {"seconds": float(args[args.index("-t") + 1]), "width": int(size[0]), "height": int(size[1]),
                      "audio": True, "subtitles": False}
        elif "-f" in args and args[args.index("-f") + 1] == "concat":
            names = [line.split("'")[1] for line in (Path(cwd) / inputs[0]).read_text().splitlines() if line]
            infos = [self._clip(cwd, n) for n in names]
            merged = {"seconds": sum(i["seconds"] for i in infos), "width": infos[0]["width"],
                      "height": infos[0]["height"], "audio": False, "subtitles": False}
        elif "-filter_complex" in args:                                          # logo and text overlays
            merged = {**self._clip(cwd, inputs[0])}
        elif "-af" in args and "silenceremove" in args[args.index("-af") + 1]:   # voice clean: same audio, new name
            body = (Path(cwd) / inputs[0]).read_bytes()
            WorkspaceManager(Path(cwd).parent).write(Path(cwd).name, output, [body])
            return RunResult(0)
        elif "-vf" in args and "-map" in args and "-t" not in args and "-an" not in args:      # platform resize
            vf = args[args.index("-vf") + 1]
            size = vf.split("scale=")[1].split(":")
            merged = {**self._clip(cwd, inputs[0]), "width": int(size[0]), "height": int(size[1])}
        elif args.count("-i") >= 2 and "-shortest" in args:                      # audio mix
            video, audio = self._clip(cwd, inputs[0]), self._clip(cwd, inputs[1])
            seconds = video["seconds"] if "apad" in args else min(video["seconds"], audio["seconds"])
            merged = {**video, "seconds": seconds, "audio": True}
        elif args.count("-i") >= 2 and "mov_text" in args:                       # soft subtitles
            merged = {**self._clip(cwd, inputs[0]), "subtitles": True}
        elif any(a.startswith("subtitles=") for a in args):
            if "-vf" in args and not (Path(cwd) / inputs[0]).is_file():
                return RunResult(1, "", "no such file")
            merged = {**self._clip(cwd, inputs[0]), "subtitles": True}
        else:                                                                    # normalize one scene
            source = self._clip(cwd, inputs[0])
            vf = args[args.index("-vf") + 1]
            size = vf.split("scale=")[1].split(":")
            merged = {**source, "seconds": float(args[args.index("-t") + 1]), "width": int(size[0]),
                      "height": int(size[1]), "audio": False}
        body = self.output_override[output] if output in self.output_override else make_fake_clip(
            merged["seconds"], merged["width"], merged["height"], "", merged.get("audio", False),
            merged.get("subtitles", False))
        folder = Path(cwd)
        WorkspaceManager(folder.parent).write(folder.name, output, [body])     # the workspace is the only writer
        return RunResult(0)

    def _probe(self, args: list[str], cwd: str) -> RunResult:
        name = self._inputs(args)[0]
        info = self._clip(cwd, name)
        size = (Path(cwd) / name).stat().st_size
        streams = []
        if info.get("kind") != "audio":
            streams.append({"codec_type": "video", "codec_name": "h264", "width": info["width"],
                            "height": info["height"], "r_frame_rate": "30/1", "pix_fmt": "yuv420p",
                            "duration": f"{info['seconds']:.3f}"})
        if info.get("audio"):
            streams.append({"codec_type": "audio", "codec_name": "aac", "sample_rate": "44100",
                            "duration": f"{info['seconds']:.3f}"})
        return RunResult(0, json.dumps({"streams": streams,
                                        "format": {"duration": f"{info['seconds']:.3f}", "size": str(size)}}))
