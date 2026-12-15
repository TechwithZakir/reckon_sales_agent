"""Model Registry rows (blueprint 6.2, 6.3): capabilities, seeded fallback, S3's ``rows_for`` and the DocType fields;
plus the image adapters' use of real SDK parameter names and reference MIME types."""

import inspect
import json
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

from reckon_sales_agent.providers.media import registry as reg
from reckon_sales_agent.providers.media.base import sniff_extension, sniff_mime
from reckon_sales_agent.providers.media.image_gemini import GeminiImageProvider
from reckon_sales_agent.providers.media.image_openai import OpenAIImageProvider
from reckon_sales_agent.providers.video_registry import merge_video_registry

DOCTYPE = Path(__file__).parents[1] / "reckon_sales_agent" / "reckon_sales_agent" / "doctype"
PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 20
JPEG = b"\xff\xd8\xff\xe0" + b"x" * 20
WEBP = b"RIFF\x00\x00\x00\x00WEBPVP8 " + b"x" * 20


def row(**kw):
    base = {"provider": "openai", "model": "m1", "tier": "standard", "price_per_image": 0.1, "enabled": 1}
    base.update(kw)
    return base


class RowsForTests(unittest.TestCase):
    ROWS = [row(), row(model="v1", capability="video", unit_price=0.5, price_per_image=0),
            row(model="t1", capability="tts", unit_price=0.00002, price_per_image=0),
            row(model="s1", capability="stt", unit_price=0.006), row(model="i2", capability="image")]

    def test_filters_by_capability_both_call_styles(self):
        for call in (lambda c: reg.rows_for(self.ROWS, c), lambda c: reg.rows_for(c, self.ROWS)):
            self.assertEqual([r["model"] for r in call("image")], ["m1", "i2"])         # no capability = image
            self.assertEqual([r["model"] for r in call("video")], ["v1"])
            self.assertEqual([r["model"] for r in call("tts")], ["t1"])
            self.assertEqual([r["model"] for r in call("stt")], ["s1"])

    def test_fills_capability_and_unit_and_leaves_the_input_alone(self):
        out = reg.rows_for(self.ROWS, "video")[0]
        self.assertEqual((out["capability"], out["unit"]), ("video", "second"))
        self.assertNotIn("unit", self.ROWS[1])
        self.assertEqual(reg.rows_for(self.ROWS, "image")[0]["unit"], "image")
        self.assertEqual(reg.rows_for(self.ROWS, "tts")[0]["unit"], "character")
        self.assertEqual(reg.rows_for(self.ROWS, "stt")[0]["unit"], "minute")

    def test_unknown_capability_is_an_error_and_empty_is_empty(self):
        with self.assertRaises(ValueError):
            reg.rows_for(self.ROWS, "llm")
        self.assertEqual(reg.rows_for([], "video"), [])

    def test_public_functions_stay_stable(self):
        for name in ("TIERS", "ImageModelEntry", "SEED_MODELS", "entry_from_row", "merge_registry", "rows_for"):
            self.assertTrue(hasattr(reg, name), name)
        self.assertEqual(list(inspect.signature(reg.merge_registry).parameters), ["rows", "include_seeds"])


class MergeTests(unittest.TestCase):
    def test_no_rows_means_seeded_defaults(self):
        keys = {e.key for e in reg.merge_registry([])}
        self.assertEqual(keys, {e.key for e in reg.SEED_MODELS})

    def test_an_image_row_overrides_its_seed_and_a_new_one_is_added(self):
        merged = {e.key: e for e in reg.merge_registry([row(model="gpt-image-2.6-flare", price_per_image=0.09), row(model="new")])}
        self.assertEqual(merged["openai/gpt-image-2.6-flare"].price_per_image(), 0.09)
        self.assertIn("openai/new", merged)

    def test_video_voice_and_transcription_rows_never_become_image_models(self):
        merged = {e.key for e in reg.merge_registry([row(model="v1", capability="video", unit_price=0.5),
                                                      row(model="t1", capability="tts", unit_price=0.1)])}
        self.assertNotIn("openai/v1", merged)
        self.assertNotIn("openai/t1", merged)

    def test_same_rows_still_feed_the_video_registry(self):
        merged = merge_video_registry([row(model="v1", capability="video", unit_price=0.5, price_per_image=0),
                                       row(model="img", capability="image")])
        self.assertIn("openai/v1", {e.key for e in merged})
        self.assertNotIn("openai/img", {e.key for e in merged})

    def test_unit_price_stands_in_when_there_is_no_image_price(self):
        entry = reg.entry_from_row({"provider": "Gemini", "model": "g", "unit_price": 0.2})
        self.assertEqual((entry.spec.provider, entry.price_per_image()), ("gemini", 0.2))

    def test_new_registry_fields_are_read(self):
        entry = reg.entry_from_row(row(input_modalities="text, image", output_modalities="image", context_limit=1000,
                                       structured_output=1, retention_policy="zero", region="eu"))
        self.assertEqual((entry.spec.input_modalities, entry.spec.context_limit, entry.spec.structured_output,
                          entry.spec.retention_policy, entry.spec.region), (["text", "image"], 1000, True, "zero", "eu"))

    def test_bad_rows_are_skipped_not_fatal(self):
        merged = reg.merge_registry([{"provider": "x"}, row(tier="gold"), row(model="ok")])
        self.assertIn("openai/ok", {e.key for e in merged})


class DocTypeFieldTests(unittest.TestCase):
    def fields(self, name):
        doc = json.loads((DOCTYPE / name / f"{name}.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted(doc["field_order"]), sorted(f["fieldname"] for f in doc["fields"]), name)
        return {f["fieldname"]: f for f in doc["fields"]}

    def test_model_registry_has_the_blueprint_6_2_fields(self):
        f = self.fields("model_registry")
        for name in ("provider", "model", "display_name", "capability", "unit", "unit_price", "enabled", "tier", "languages",
                     "retention_policy", "region", "availability", "tenant_allowlist", "effective_from", "priority",
                     "input_modalities", "output_modalities", "context_limit", "structured_output",
                     "default_task_mapping"):
            self.assertIn(name, f)
        self.assertEqual(f["capability"]["options"].split("\n"), ["image", "video", "tts", "stt"])
        self.assertEqual(f["provider"]["fieldtype"], "Data")          # video and voice vendors are not a fixed list
        self.assertFalse(f["price_per_image"].get("reqd"))

    def test_media_asset_matches_blueprint_8_4(self):
        f = self.fields("media_asset")
        for name in ("company", "campaign", "asset_type", "drive_file_id", "drive_folder_id", "filename", "mime_type",
                     "file_size", "checksum_sha256", "current_revision", "generation_job", "provider", "model",
                     "prompt_version", "approval_status", "created_by_user"):
            self.assertIn(name, f)

    def test_revision_approval_usage_and_processing_job_match_blueprint_8_4(self):
        revision = self.fields("media_asset_revision")
        for name in ("asset", "revision", "drive_file_id", "checksum_sha256", "change_description", "generation_job",
                     "canva_design", "approval_status", "drive_folder_id", "human_review_required"):
            self.assertIn(name, revision)
        approval = self.fields("media_approval")
        for name in ("company", "asset", "revision", "requested_by", "decided_by", "status", "comment", "decided_on"):
            self.assertIn(name, approval)
        usage = self.fields("media_generation_usage")
        for name in ("company", "job", "provider", "model", "category", "quantity", "unit", "actual_cost", "currency",
                     "row_type", "latency_ms"):
            self.assertIn(name, usage)
        job = self.fields("media_processing_job")
        for name in ("company", "source_asset", "operation", "status", "workspace_ref", "output_drive_file_id",
                     "error_detail", "cleanup_status", "cleanup_error"):
            self.assertIn(name, job)
        self.assertIn("Resize", job["operation"]["options"].split("\n"))
        self.assertIn("Failed", job["cleanup_status"]["options"].split("\n"))
        gen = self.fields("media_generation_job")
        for name in ("company", "campaign", "request_details", "provider", "model", "estimated_cost", "actual_cost",
                     "status", "workspace_ref", "drive_upload_status", "error_message", "trace_id", "operation"):
            self.assertIn(name, gen)

    def test_every_value_the_code_writes_to_a_select_is_an_option(self):
        gen = self.fields("media_generation_job")
        self.assertTrue({"generate", "variation", "resize", "logo_overlay"} <= set(gen["operation"]["options"].split("\n")))
        self.assertTrue({"Not started", "Pending", "Uploading", "Verified", "Failed"}
                        <= set(gen["drive_upload_status"]["options"].split("\n")))
        asset = self.fields("media_asset")
        self.assertTrue({"generated", "uploaded", "derived"} <= set(asset["origin"]["options"].split("\n")))
        self.assertTrue({"product", "logo", "reference"} <= set(asset["reference_role"]["options"].split("\n")))
        self.assertEqual(set(self.fields("media_approval")["status"]["options"].split("\n")), {"Approved", "Rejected"})
        self.assertEqual(set(self.fields("media_generation_usage")["row_type"]["options"].split("\n")), {"Usage", "Metric"})
        logo = set(self.fields("brand_profile")["logo_position"]["options"].split("\n"))
        from reckon_sales_agent.media.imaging import LOGO_POSITIONS
        self.assertEqual(logo, set(LOGO_POSITIONS))

    def test_changed_doctypes_have_a_fresh_modified_stamp_so_migrate_picks_them_up(self):
        for name in ("media_asset", "media_asset_revision", "media_generation_job", "media_generation_usage",
                     "media_approval", "media_processing_job", "brand_profile", "model_registry"):
            doc = json.loads((DOCTYPE / name / f"{name}.json").read_text(encoding="utf-8"))
            self.assertGreaterEqual(doc["modified"], "2026-12-13", name)


class AdapterTests(unittest.TestCase):
    def test_reference_mime_follows_the_bytes(self):
        self.assertEqual((sniff_mime(PNG), sniff_mime(JPEG), sniff_mime(WEBP), sniff_mime(b"?")),
                         ("image/png", "image/jpeg", "image/webp", "image/png"))
        self.assertEqual((sniff_extension(JPEG), sniff_extension(WEBP)), ("jpg", "webp"))

    def test_openai_edit_labels_jpeg_correctly_asks_for_high_fidelity_and_uses_real_sdk_parameters(self):
        calls = []

        class Images:
            def edit(self, **kw):
                calls.append(kw)
                import base64
                return NS(data=[NS(b64_json=base64.b64encode(PNG).decode())], usage=None)

        OpenAIImageProvider("k", client=NS(images=Images())).generate("a product on a table", "1:1", [JPEG, PNG])
        kw = calls[0]
        self.assertEqual([item[2] for item in kw["image"]], ["image/jpeg", "image/png"])
        self.assertTrue(kw["image"][0][0].endswith(".jpg"))
        self.assertEqual(kw["input_fidelity"], "high")
        try:
            from openai.resources.images import Images as RealImages
        except ImportError:
            self.skipTest("openai SDK not installed")
        accepted = set(inspect.signature(RealImages.edit).parameters)
        self.assertTrue(set(kw) <= accepted, set(kw) - accepted)
        generate = set(inspect.signature(RealImages.generate).parameters)
        self.assertTrue({"model", "prompt", "size", "n", "output_format", "timeout"} <= generate)

    def test_gemini_reference_parts_use_the_real_mime_and_sdk_types(self):
        try:
            from google.genai import types
        except ImportError:
            self.skipTest("google-genai not installed")
        seen = {}

        class Models:
            def generate_content(self, model, contents, config):
                seen["contents"], seen["config"] = contents, config
                part = NS(inline_data=NS(data=PNG, mime_type="image/png"))
                return NS(candidates=[NS(content=NS(parts=[part]))], prompt_feedback=None, usage_metadata=None)

        GeminiImageProvider("k", client=NS(models=Models())).generate("a product", "4:5", [JPEG])
        self.assertEqual(seen["contents"][1].inline_data.mime_type, "image/jpeg")
        self.assertEqual(seen["config"].image_config.aspect_ratio, "4:5")
        self.assertEqual(list(seen["config"].response_modalities), ["IMAGE"])
        self.assertIn("aspect_ratio", types.ImageConfig.model_fields)


if __name__ == "__main__":
    unittest.main()
