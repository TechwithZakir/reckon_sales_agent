import ast
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from reckon_sales_agent.media.video import ffmpeg as ff
from reckon_sales_agent.media.video.state import SCENE_STATUSES, STATUSES

ROOT = Path(__file__).resolve().parents[1] / "reckon_sales_agent"
DOCTYPES = ROOT / "reckon_sales_agent" / "doctype"


def load(folder):
    return json.loads((DOCTYPES / folder / f"{folder}.json").read_text(encoding="utf-8"))


def field(doc, name):
    return next(f for f in doc["fields"] if f["fieldname"] == name)


class DocTypeTests(unittest.TestCase):
    def test_new_doctypes_are_valid_company_scoped(self):
        for folder, name in (("video_generation_job", "Video Generation Job"), ("video_scene", "Video Scene")):
            doc = load(folder)
            self.assertEqual(doc["name"], name)
            company = field(doc, "company")
            self.assertEqual((company["fieldtype"], company["options"], company.get("reqd")), ("Link", "Company", 1))
            self.assertEqual(doc["field_order"], [f["fieldname"] for f in doc["fields"]])
            self.assertFalse([f["fieldname"] for f in doc["fields"] if f.get("unique")], "review unique flags")
            roles = {p["role"]: p for p in doc["permissions"]}
            for ordinary in ("Reckon Sales Agent Admin", "Reckon Sales Agent Manager", "Reckon Sales Agent User"):
                self.assertFalse(roles[ordinary].get("write") or roles[ordinary].get("create") or roles[ordinary].get("delete"))
            self.assertTrue((DOCTYPES / folder / "__init__.py").exists())

    def test_status_options_match_state_machine(self):
        self.assertEqual(field(load("video_generation_job"), "status")["options"].split("\n"), list(STATUSES))
        self.assertEqual(field(load("video_scene"), "status")["options"].split("\n"), list(SCENE_STATUSES))

    def test_job_stores_counts_and_names_not_media_or_subtitle_text(self):
        names = {f["fieldname"] for f in load("video_generation_job")["fields"]}
        self.assertTrue({"subtitle_lines", "voice_file", "storyboard", "usage_keys"} <= names)
        self.assertFalse(names & {"transcript", "subtitle_text", "file", "attach", "media"})
        self.assertFalse({f["fieldtype"] for f in load("video_generation_job")["fields"]} & {"Attach", "Attach Image"})

    def test_shared_phase3_json_changes_are_minimal(self):
        self.assertEqual(field(load("media_asset"), "asset_type")["options"].split("\n"), ["image", "carousel", "video"])
        self.assertEqual(field(load("media_generation_job"), "asset_type")["options"].split("\n"), ["image", "carousel", "video"])
        usage = field(load("media_generation_usage"), "job")
        self.assertEqual((usage["fieldtype"], usage.get("reqd")), ("Data", 1))

    def test_controllers_compile_and_guard_company(self):
        for folder in ("video_generation_job", "video_scene"):
            source = (DOCTYPES / folder / f"{folder}.py").read_text(encoding="utf-8")
            ast.parse(source)
            self.assertIn("resolve_company", source)
            self.assertIn("same_company", source)
        usage = (DOCTYPES / "media_generation_usage" / "media_generation_usage.py").read_text(encoding="utf-8")
        self.assertIn("Video Generation Job", usage)

    def test_video_package_starts_no_threads_and_has_no_shell(self):
        for path in (ROOT / "media" / "video").glob("*.py"):
            text = path.read_text(encoding="utf-8")
            for banned in ("import threading", "shell=True", "os.system", "os.popen", "import frappe\n\n\ndef "):
                self.assertNotIn(banned, text, f"{path.name}: {banned}")
        for path in (ROOT / "media" / "video").glob("*.py"):
            if path.name not in ("frappe_ports.py", "ffmpeg.py"):
                self.assertNotIn("import frappe", path.read_text(encoding="utf-8"), path.name)

    def test_subprocess_is_started_only_in_ffmpeg_module(self):
        for path in ROOT.rglob("*.py"):
            if "subprocess" in path.read_text(encoding="utf-8") and "media" in path.parts and "video" in path.parts:
                self.assertEqual(path.name, "ffmpeg.py")


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg is not installed here")
class RealFFmpegSmokeTests(unittest.TestCase):
    def test_real_assembly_and_probe(self):
        cfg = ff.FFmpegConfig(shutil.which("ffmpeg"), shutil.which("ffprobe"), timeout_seconds=120)
        with tempfile.TemporaryDirectory() as tmp:
            for i in (1, 2):
                subprocess.run([cfg.ffmpeg, "-loglevel", "error", "-f", "lavfi", "-i", "color=c=blue:s=320x240:d=2",
                                "-pix_fmt", "yuv420p", f"scene-{i:02d}.mp4"], cwd=tmp, check=True)
            subprocess.run([cfg.ffmpeg, "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=220:duration=3",
                            "voice.wav"], cwd=tmp, check=True)
            (Path(tmp) / "subs.srt").write_text("1\n00:00:00,000 --> 00:00:01,500\nHello\n", encoding="utf-8")
            asm = ff.Assembler(cfg, ff.SubprocessRunner(), ff.MemoryRenderLock(), Path(tmp))
            out = asm.assemble(ff.AssemblyPlan(clips=[("scene-01.mp4", 2.0), ("scene-02.mp4", 2.0)], width=360,
                                               height=640, output="final.mp4", audio="voice.wav",
                                               subtitles="subs.srt"), "smoke")
            info = asm.probe(out)
            self.assertEqual((info.width, info.height, info.has_audio), (360, 640, True))
            self.assertAlmostEqual(info.duration, 4.0, delta=0.5)
            self.assertIsNotNone(asm.loudness(out))


if __name__ == "__main__":
    unittest.main()
