"""Image workflow completeness (blueprint 6.4, 7.1, 7.3): estimate, job list, references, sizes, logo, carousel pack,
quality controls, usage rows and metrics. Everything runs on the in-memory world with fake providers."""

import io
import unittest

from media_world import World

from reckon_sales_agent.contracts.errors import (
    PermissionDenied,
    ProviderUnavailable,
    Timeout,
    ValidationFailed,
)
from reckon_sales_agent.contracts.media import MediaGenerationRequest
from reckon_sales_agent.media import budget as bud
from reckon_sales_agent.media import imaging
from reckon_sales_agent.media.metrics import build_snapshot, classify_provider_error
from reckon_sales_agent.media.usage_media import overview
from reckon_sales_agent.providers.media.fake import make_png
from reckon_sales_agent.storage.schema import TENANT_PROPERTY

ACME_MGR, ACME_USER, BETA_MGR, BETA_USER = "mgr@acme", "usr@acme", "mgr@beta", "usr@beta"
needs_pillow = unittest.skipUnless(imaging.pillow_available(), "Pillow not installed")


def req(brief="A sunny shop front for our spring sale", **kw):
    return MediaGenerationRequest(brief=brief, **kw)


class Base(unittest.TestCase):
    def setUp(self):
        self.w = World()
        self.addCleanup(self.w.cleanup)
        self.svc = self.w.service

    def approved_asset(self, brief="A sunny shop front for our spring sale", company="acme", **kw):
        user, mgr = f"usr@{company}", f"mgr@{company}"
        ref = self.svc.create_generation(company, user, req(brief, **kw))
        self.w.run_queue()
        asset = self.w.repo.jobs[ref.job_id]["asset"]
        self.svc.decide_approval(company, mgr, asset, 1, "approve")
        return asset

    def put_in_drive(self, company, data, name="photo.png", mime="image/png", props=True):
        """A file the person picked in their own Drive (not made by the app)."""
        drive = self.w.drives[company]
        folder = self.w.conn.rows[company].root_folder_id
        meta = drive._new({"name": name, "mimeType": mime, "parents": [folder], "size": str(len(data)),
                           "appProperties": {TENANT_PROPERTY: company} if props else {}}, data)
        return meta["id"]


class EstimateTests(Base):
    def test_estimate_shape_and_no_spend(self):
        before = len(self.w.budget._rows)
        out = self.svc.estimate_cost("acme", ACME_USER, req())
        self.assertEqual(set(out) >= {"available", "estimated_cost", "currency", "per_item"}, True)
        self.assertTrue(out["available"])
        self.assertEqual(out["currency"], "USD")
        self.assertEqual(len(out["per_item"]), 1)
        item = out["per_item"][0]
        self.assertEqual(set(item) >= {"label", "provider", "model", "unit_cost"}, True)
        self.assertEqual(out["estimated_cost"], item["unit_cost"])
        self.assertEqual(len(self.w.budget._rows), before)            # nothing reserved
        self.assertEqual(self.w.repo.jobs, {})                         # nothing created
        self.assertEqual(self.w.queue, [])

    def test_carousel_estimate_prices_every_slide(self):
        out = self.svc.estimate_cost("acme", ACME_USER, req(asset_type="carousel"))
        self.assertEqual(len(out["per_item"]), 5)
        self.assertAlmostEqual(out["estimated_cost"], sum(i["unit_cost"] for i in out["per_item"]))
        self.assertEqual([i["label"] for i in out["per_item"]][:2], ["Slide 1", "Slide 2"])

    def test_estimate_equals_what_create_reserves(self):
        out = self.svc.estimate_cost("acme", ACME_USER, req(provider_tier="premium"))
        ref = self.svc.create_generation("acme", ACME_USER, req(provider_tier="premium"))
        self.assertEqual(out["estimated_cost"], ref.estimated_cost)

    def test_permission_company_and_unavailable(self):
        with self.assertRaises(PermissionDenied):
            self.svc.estimate_cost("acme", BETA_USER, req())
        with self.assertRaises(PermissionDenied):
            self.svc.estimate_cost("acme", "stranger@x", req())
        self.w.repo.brands["acme"] = {"allowed_providers": "nobody"}
        out = self.svc.estimate_cost("acme", ACME_USER, req())
        self.assertFalse(out["available"])
        self.assertEqual(out["estimated_cost"], 0.0)
        self.assertTrue(out["reason"])

    def test_estimate_says_whether_the_budget_allows_it(self):
        self.w.repo.brands["acme"] = {"monthly_media_budget": 0.01}
        out = self.svc.estimate_cost("acme", ACME_USER, req())
        self.assertFalse(out["within_budget"])
        out = self.svc.estimate_cost("acme", ACME_USER, req(budget_limit=0.001))
        self.assertFalse(out["within_budget"])

    def test_estimate_checks_references_belong_to_the_company(self):
        other = self.approved_asset(company="beta")
        with self.assertRaises(PermissionDenied):
            self.svc.estimate_cost("acme", ACME_USER, req(reference_asset_ids=[other]))


class ListJobsTests(Base):
    def test_shape_order_and_trimmed_brief(self):
        first = self.svc.create_generation("acme", ACME_USER, req("x" * 300))
        second = self.svc.create_generation("acme", ACME_USER, req("second picture please"))
        self.w.run_queue()
        rows = self.svc.list_jobs("acme", ACME_USER)
        self.assertEqual([r["job_id"] for r in rows], [second.job_id, first.job_id])        # newest first
        row = rows[1]
        self.assertEqual(set(row), {"job_id", "asset_type", "status", "brief", "estimated_cost", "actual_cost",
                                    "created_at", "asset", "usage"})
        self.assertEqual(len(row["brief"]), 120)
        self.assertEqual(row["status"], "needs_review")
        self.assertTrue(row["asset"])
        self.assertGreater(row["actual_cost"], 0)

    def test_only_the_callers_company(self):
        self.svc.create_generation("acme", ACME_USER, req())
        self.svc.create_generation("beta", BETA_USER, req("beta job"))
        self.assertEqual(len(self.svc.list_jobs("acme", ACME_USER)), 1)
        self.assertEqual(self.svc.list_jobs("beta", BETA_USER)[0]["brief"], "beta job")
        with self.assertRaises(PermissionDenied):
            self.svc.list_jobs("acme", BETA_USER)

    def test_carousel_is_one_entry_and_limit_and_status_filter_work(self):
        self.svc.create_carousel("acme", ACME_USER, req("Three tips. One. Two. Three.", asset_type="carousel"), 3)
        self.svc.create_generation("acme", ACME_USER, req("single"))
        self.w.run_queue()
        rows = self.svc.list_jobs("acme", ACME_USER)
        self.assertEqual(sorted(r["asset_type"] for r in rows), ["carousel", "image"])
        carousel = [r for r in rows if r["asset_type"] == "carousel"][0]
        self.assertEqual(carousel["status"], "needs_review")
        self.assertGreater(carousel["actual_cost"], 0)
        self.assertEqual(len(self.svc.list_jobs("acme", ACME_USER, limit=1)), 1)
        self.assertEqual(self.svc.list_jobs("acme", ACME_USER, status="failed"), [])
        self.assertEqual(len(self.svc.list_jobs("acme", ACME_USER, status="needs_review")), 2)


class ReferenceTests(Base):
    def test_a_picked_product_photo_becomes_a_reference_asset_and_feeds_generation(self):
        file_id = self.put_in_drive("acme", make_png(64, 64, (10, 120, 200)), props=False)
        view = self.svc.register_reference("acme", ACME_USER, file_id, "product", "Spring")
        self.assertEqual((view.drive_file_id, view.approval_status, view.extra["origin"]),
                         (file_id, "approved", "uploaded"))
        self.assertEqual(view.extra["reference_role"], "product")
        self.assertEqual(self.w.drives["acme"].files[file_id]["appProperties"][TENANT_PROPERTY], "acme")
        again = self.svc.register_reference("acme", ACME_USER, file_id, "product")
        self.assertEqual(again.name, view.name)                                         # not registered twice
        ref = self.svc.create_generation("acme", ACME_USER, req(reference_asset_ids=[view.name]))
        self.w.run_queue()
        job = self.svc.get_job("acme", ACME_USER, ref.job_id)
        self.assertEqual(job["status"], "needs_review")
        self.assertEqual(self.w.providers.made[-1].calls[0]["references"], 1)           # bytes came from Drive
        asset = self.svc.get_asset("acme", ACME_USER, job["asset"])
        self.assertTrue(asset.extra["human_review_required"])                           # product identity needs a person
        self.assertIn("Human review required for brand-critical content.", asset.extra["review_reasons"])

    def test_other_companys_file_not_a_picture_and_bad_role_are_refused(self):
        foreign = self.put_in_drive("beta", make_png(64, 64, (1, 2, 3)))
        with self.assertRaises(ValidationFailed):
            self.svc.register_reference("acme", ACME_USER, foreign)                     # beta's Drive: not visible to acme
        doc = self.put_in_drive("acme", b"%PDF-1.4", "x.pdf", "application/pdf")
        with self.assertRaises(ValidationFailed):
            self.svc.register_reference("acme", ACME_USER, doc)
        fake_png = self.put_in_drive("acme", b"not really a png", "y.png")
        with self.assertRaises(ValidationFailed):
            self.svc.register_reference("acme", ACME_USER, fake_png)
        good = self.put_in_drive("acme", make_png(64, 64, (9, 9, 9)))
        with self.assertRaises(ValidationFailed):
            self.svc.register_reference("acme", ACME_USER, good, "meme")
        marked_for_beta = self.put_in_drive("acme", make_png(64, 64, (8, 8, 8)))
        self.w.drives["acme"].files[marked_for_beta]["appProperties"] = {TENANT_PROPERTY: "beta"}
        with self.assertRaises(PermissionDenied):
            self.svc.register_reference("acme", ACME_USER, marked_for_beta)

    def test_logo_reference_always_needs_human_review_on_generation(self):
        self.w.repo.brands["acme"] = {"logo_required": 1}
        ref = self.svc.create_generation("acme", ACME_USER, req())
        self.w.run_queue()
        asset = self.svc.get_asset("acme", ACME_USER, self.w.repo.jobs[ref.job_id]["asset"])
        self.assertTrue(asset.extra["human_review_required"])
        self.assertTrue(any("logo" in r.lower() for r in asset.extra["review_reasons"]))


@needs_pillow
class DerivedTests(Base):
    def test_resize_makes_new_assets_linked_to_the_original_and_never_overwrites(self):
        asset = self.approved_asset()
        before = dict(self.w.repo.assets[asset])
        file_before = self.w.drives["acme"].data[before["drive_file_id"]]
        refs = self.svc.create_resize("acme", ACME_USER, asset, ["instagram"])
        self.assertEqual(len(refs), 3)
        self.assertTrue(all(r.estimated_cost == 0 for r in refs))
        self.w.run_queue()
        derived = [a for a in self.w.repo.assets.values() if a.get("origin") == "derived"]
        self.assertEqual(len(derived), 3)
        for item in derived:
            self.assertEqual((item["source_asset"], item["approval_status"], item["drive_file_id"]),
                             (asset, "pending_approval", ""))
            revision = self.w.repo.get_revision(item["name"], 1)
            self.assertEqual(revision["operation"], "resize")
            self.assertIn("Resized to", revision["change_description"])
            self.assertIn("social-resizer@", revision["skill_pins"])
            self.assertEqual(revision["source_revision"], 1)
        self.assertEqual(self.w.repo.assets[asset], before)                                # original untouched
        self.assertEqual(self.w.drives["acme"].data[before["drive_file_id"]], file_before)
        self.assertEqual(len(self.w.repo.revisions(asset)), 1)

    def test_derived_pictures_go_through_the_same_approval_and_drive_upload(self):
        asset = self.approved_asset()
        self.svc.create_resize("acme", ACME_USER, asset, ["story_9_16"])
        self.w.run_queue()
        item = [a for a in self.w.repo.assets.values() if a.get("origin") == "derived"][0]
        with self.assertRaises(PermissionDenied):
            self.svc.decide_approval("acme", ACME_USER, item["name"], 1, "approve")      # a user cannot approve
        view = self.svc.decide_approval("acme", ACME_MGR, item["name"], 1, "approve")
        self.assertEqual(view.approval_status, "approved")
        stored = self.w.repo.assets[item["name"]]
        self.assertTrue(stored["drive_file_id"])
        self.assertEqual(stored["drive_folder_id"], self.w.drives["acme"].files[stored["drive_file_id"]]["parents"][0])
        self.assertEqual(self.w.workspaces.list_job_ids(), [])                              # temp files cleaned
        self.assertNotEqual(stored["drive_file_id"], self.w.repo.assets[asset]["drive_file_id"])

    def test_resize_needs_a_drive_copy_a_known_size_and_the_same_company(self):
        ref = self.svc.create_generation("acme", ACME_USER, req())
        self.w.run_queue()
        draft = self.w.repo.jobs[ref.job_id]["asset"]
        with self.assertRaises(ValidationFailed):
            self.svc.create_resize("acme", ACME_USER, draft, ["square"])
        asset = self.approved_asset("another picture")
        with self.assertRaises(ValidationFailed):
            self.svc.create_resize("acme", ACME_USER, asset, ["nonsense"])
        with self.assertRaises(PermissionDenied):
            self.svc.create_resize("beta", BETA_USER, asset, ["square"])

    def test_resize_idempotency_key_returns_the_same_job(self):
        asset = self.approved_asset()
        first = self.svc.create_resize("acme", ACME_USER, asset, ["square"], idempotency_key="resize-key-0001")
        again = self.svc.create_resize("acme", ACME_USER, asset, ["square"], idempotency_key="resize-key-0001")
        self.assertEqual(first[0].job_id, again[0].job_id)

    def test_logo_overlay_uses_the_brand_logo_inside_the_margin_and_is_flagged_for_review(self):
        asset = self.approved_asset()
        logo_id = self.put_in_drive("acme", make_png(32, 16, (200, 0, 0)), "logo.png")
        self.w.repo.brands["acme"] = {"logo_drive_file_id": logo_id, "logo_position": "top_left",
                                      "logo_scale_pct": 30, "logo_margin_pct": 10}
        ref = self.svc.create_logo_overlay("acme", ACME_USER, asset)
        self.w.run_queue()
        job = self.svc.get_job("acme", ACME_USER, ref.job_id)
        self.assertEqual(job["status"], "needs_review")
        view = self.svc.get_asset("acme", ACME_USER, job["asset"])
        self.assertTrue(view.extra["human_review_required"])
        self.assertEqual(view.extra["origin"], "derived")
        data = b"".join(self.svc.open_asset("acme", ACME_USER, view.name))
        from PIL import Image
        picture = Image.open(io.BytesIO(data)).convert("RGB")
        x, y, w, h = imaging.logo_box(picture.size, (32, 16), "top_left", 30, 10)
        self.assertEqual(picture.getpixel((x + w // 2, y + h // 2)), (200, 0, 0))
        self.assertNotEqual(picture.getpixel((0, 0)), (200, 0, 0))                           # margin is free

    def test_logo_overlay_needs_a_logo_and_the_logo_must_be_this_companys(self):
        asset = self.approved_asset()
        with self.assertRaises(ValidationFailed):
            self.svc.create_logo_overlay("acme", ACME_USER, asset)
        other = self.approved_asset(company="beta")
        with self.assertRaises(PermissionDenied):
            self.svc.create_logo_overlay("acme", ACME_USER, asset, logo_asset=other)

    def test_a_failed_resize_leaves_no_temp_file_and_no_spend(self):
        asset = self.approved_asset()
        self.svc.create_resize("acme", ACME_USER, asset, ["square"])
        self.w.drives["acme"].corrupt = False
        stored = self.w.repo.assets[asset]["drive_file_id"]
        self.w.drives["acme"].data[stored] = b"damaged"
        self.w.run_queue()
        derived = [j for j in self.w.repo.jobs.values() if j.get("operation") == "resize"][0]
        self.assertEqual(derived["status"], "failed")
        self.assertEqual(self.w.workspaces.list_job_ids(), [])
        self.assertEqual([r for r in self.w.budget._rows.values() if r.category == "processing"], [])

    def test_resize_records_a_zero_cost_processing_usage_row(self):
        asset = self.approved_asset()
        self.svc.create_resize("acme", ACME_USER, asset, ["square"])
        self.w.run_queue()
        rows = [r for r in self.w.budget._rows.values() if r.category == "processing"]
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0].unit, rows[0].actual_cost, rows[0].status), ("operation", 0.0, "Reconciled"))


class CarouselPackTests(Base):
    def make_carousel(self, approve=False, brief="Faster checkout. Less paper. Train staff."):
        ref = self.svc.create_carousel("acme", ACME_USER, req(brief,
                                                              asset_type="carousel", campaign="Spring"), 3)
        self.w.run_queue()
        if approve:
            for kid in self.w.repo.children(ref.job_id):
                self.svc.decide_approval("acme", ACME_MGR, kid["asset"], 1, "approve")
        return ref

    def test_every_slide_carries_the_same_branding_instruction(self):
        ref = self.make_carousel()
        briefs = [k["brief"] for k in self.w.repo.children(ref.job_id)]
        self.assertEqual(len(briefs), 3)
        for number, brief in enumerate(briefs, start=1):
            self.assertIn(f"Slide {number} of 3", brief)
            self.assertIn("same colours, fonts", brief)

    def test_export_lists_each_slide_in_order_and_is_ready_only_when_all_saved(self):
        ref = self.make_carousel()
        before = self.svc.export_carousel("acme", ACME_USER, ref.job_id)
        self.assertEqual([s["slide"] for s in before["slides"]], [1, 2, 3])
        self.assertFalse(before["ready"])
        self.assertEqual(before["slides"][0]["export_name"], "Spring-slide-01.png")
        for kid in self.w.repo.children(ref.job_id):
            self.svc.decide_approval("acme", ACME_MGR, kid["asset"], 1, "approve")
        out = self.svc.export_carousel("acme", ACME_USER, ref.job_id)
        self.assertTrue(out["ready"])
        self.assertTrue(all(s["drive_file_id"] for s in out["slides"]))
        with self.assertRaises(PermissionDenied):
            self.svc.export_carousel("beta", BETA_USER, ref.job_id)

    def test_campaign_pack_groups_slides_and_says_what_is_missing(self):
        self.make_carousel(approve=True)
        single = self.svc.create_generation("acme", ACME_USER, req("Poster", campaign="Spring"))
        self.w.run_queue()
        pack = self.svc.campaign_pack("acme", ACME_USER, "Spring")
        kinds = sorted(g["kind"] for g in pack["groups"])
        self.assertEqual(kinds, ["carousel", "image"])
        self.assertEqual(pack["totals"]["assets"], 4)
        self.assertEqual(pack["totals"]["approved"], 3)
        self.assertEqual(pack["totals"]["waiting"], 1)
        self.assertFalse(pack["ready"])
        self.svc.decide_approval("acme", ACME_MGR, self.w.repo.jobs[single.job_id]["asset"], 1, "approve")
        self.assertTrue(self.svc.campaign_pack("acme", ACME_USER, "Spring")["ready"])
        self.assertEqual(self.svc.campaign_pack("beta", BETA_USER, "Spring")["totals"]["assets"], 0)


class AssetMetadataTests(Base):
    def test_design_fields_are_filled_from_generation_to_drive(self):
        ref = self.svc.create_generation("acme", ACME_USER, req())
        self.w.run_queue()
        job = self.w.repo.jobs[ref.job_id]
        asset = self.w.repo.assets[job["asset"]]
        for key in ("provider", "model", "prompt_version", "generation_job", "file_size", "origin"):
            self.assertTrue(asset.get(key), key)
        self.assertTrue(asset["prompt_version"].startswith("image-prompt-engineer@"))
        self.assertEqual(asset["generation_job"], ref.job_id)
        revision = self.w.repo.get_revision(job["asset"], 1)
        self.assertTrue(revision["change_description"])
        self.assertEqual(job["drive_upload_status"], "Pending")
        self.svc.decide_approval("acme", ACME_MGR, job["asset"], 1, "approve")
        asset = self.w.repo.assets[job["asset"]]
        self.assertTrue(asset["drive_folder_id"])
        self.assertEqual(self.w.repo.get_revision(job["asset"], 1)["drive_folder_id"], asset["drive_folder_id"])
        self.assertEqual(self.w.repo.jobs[ref.job_id]["drive_upload_status"], "Verified")
        approval = self.w.repo.get_approval(job["asset"], 1)
        self.assertEqual((approval["status"], approval["requested_by"], approval["decided_by"]),
                         ("Approved", ACME_USER, ACME_MGR))
        self.assertTrue(approval["decided_on"])

    def test_variation_is_a_new_revision_with_its_change_description(self):
        asset = self.approved_asset()
        self.svc.create_variation("acme", ACME_USER, asset, "make the sky orange")
        self.w.run_queue()
        revision = self.w.repo.get_revision(asset, 2)
        self.assertEqual(revision["change_description"], "make the sky orange")
        self.assertEqual(self.w.repo.get_revision(asset, 1)["approval_status"], "approved")


class QualityControlTests(Base):
    def test_text_in_the_brief_warns_and_flags_human_review(self):
        ref = self.svc.create_generation("acme", ACME_USER, req('A banner with the headline "Eid Sale"'))
        self.w.run_queue()
        job = self.svc.get_job("acme", ACME_USER, ref.job_id)
        self.assertEqual(job["quality_status"], "needs_attention")
        self.assertTrue(any("words" in n or "text" in n for n in job["quality_notes"]))
        asset = self.svc.get_asset("acme", ACME_USER, job["asset"])
        self.assertTrue(asset.extra["human_review_required"])

    def test_plain_brief_has_no_review_flag_and_prompt_relevance_is_only_a_note(self):
        from reckon_sales_agent.media.quality import check_image
        _facts, report = check_image(make_png(64, 64, (1, 2, 3)), "1:1", min_side=16, brief="a calm lake")
        self.assertFalse(report.human_review_required)
        self.assertTrue(any("matches your brief" in n for n in report.info()))
        self.assertEqual(report.notes(), [])                            # info never turns into a warning

    def test_resolution_advice_and_near_duplicate(self):
        from reckon_sales_agent.media.quality import check_image
        _f, report = check_image(make_png(64, 64, (1, 2, 3)), "1:1", min_side=16, recommended_side=1024)
        self.assertTrue(any("1024" in n for n in report.notes()))

    @needs_pillow
    def test_near_duplicate_is_warned_not_failed(self):
        from PIL import Image

        from reckon_sales_agent.media.quality import check_image

        def picture(width, flip=False):
            image = Image.new("RGB", (width, width))
            for x in range(width):
                for y in range(width):
                    value = int(255 * x / width)
                    image.putpixel((x, y), (255 - value if flip else value, 30, 60))
            out = io.BytesIO()
            image.save(out, "PNG")
            return out.getvalue()

        original, resized = picture(128), picture(120)
        known = {imaging.perceptual_hash(original)}
        _f, report = check_image(resized, "1:1", min_side=16, known_phashes=known)
        self.assertTrue(report.passed)
        self.assertTrue(any("almost the same" in n for n in report.notes()))
        self.assertTrue(report.phash)
        _f, other = check_image(picture(128, flip=True), "1:1", min_side=16, known_phashes=known)
        self.assertFalse(any("almost the same" in n for n in other.notes()))


class UsageAndMetricsTests(Base):
    def test_usage_row_keeps_provider_response_details(self):
        ref = self.svc.create_generation("acme", ACME_USER, req())
        self.w.run_queue()
        row = self.w.budget.get(self.w.repo.jobs[ref.job_id]["usage"])
        self.assertEqual((row.status, row.category, row.unit, row.quantity, row.currency),
                         ("Reconciled", "image", "image", 1.0, "USD"))
        self.assertRegex(row.resolution, r"^\d+x\d+$")
        self.assertIn("images=1", row.response_meta)
        self.assertNotIn("A sunny", row.response_meta)                  # never the prompt

    def test_calls_latency_fallbacks_and_errors_become_metric_rows_not_spend(self):
        self.w.repo.brands["acme"] = {"allow_cross_retention": 1}
        self.w.providers.failures["openai/gpt-image-2.6-flare"] = [ProviderUnavailable("busy", "HTTPStatusError status=429")]
        spend_before = bud.spent(self.w.budget, "acme", self.svc._period())
        self.svc.create_generation("acme", ACME_USER, req())
        self.w.run_queue()
        metrics = self.w.budget.metric_rows("acme", self.svc._period())
        cats = sorted(r.category for r in metrics)
        self.assertEqual(cats.count("provider_call"), 2)
        self.assertEqual(cats.count("fallback"), 1)
        self.assertEqual(cats.count("latency"), 1)
        errors = [r for r in metrics if r.category == "provider_error"]
        self.assertEqual([e.unit for e in errors], ["429"])
        self.assertTrue(all(r.row_type == "Metric" and r.counted == 0 for r in metrics))
        self.assertGreater(bud.spent(self.w.budget, "acme", self.svc._period()), spend_before)
        self.assertEqual(self.w.repo.jobs[next(iter(self.w.repo.jobs))]["fallback_count"], 1)

    def test_overview_breaks_spend_down_and_reports_fallback_rate(self):
        self.w.repo.brands["acme"] = {"allow_cross_retention": 1}
        self.w.providers.failures["openai/gpt-image-2.6-flare"] = [Timeout("slow", "t")]
        self.svc.create_generation("acme", ACME_USER, req())
        self.svc.create_generation("acme", ACME_USER, req("another"))
        self.w.run_queue()
        data = overview(self.w.budget, "acme", self.svc._period(), 5.0)
        self.assertEqual(set(data["by_category"]), {"image"})
        self.assertAlmostEqual(sum(data["by_provider"].values()), data["actual"], places=5)
        self.assertEqual(data["fallbacks"], 2)                          # the test provider book fails each job once
        self.assertEqual(data["provider_calls"], 4)
        self.assertEqual(data["fallback_rate"], 0.5)
        self.assertEqual(data["provider_errors"], 2)
        self.assertEqual(data["images"], 2)                              # metric rows are not images

    def test_error_classification(self):
        self.assertEqual(classify_provider_error(ProviderUnavailable("x", "APIError status=429")), "429")
        self.assertEqual(classify_provider_error(ProviderUnavailable("x", "InternalServerError status=503")), "5xx")
        self.assertEqual(classify_provider_error(ProviderUnavailable("x", "502")), "5xx")
        self.assertEqual(classify_provider_error(Timeout("x", "")), "timeout")
        self.assertEqual(classify_provider_error(ValidationFailed("x", "other")), "other")


class FakeSource:
    def __init__(self, **kw):
        self.kw = kw

    def jobs_by_status(self):
        return self.kw.get("jobs", {})

    def usage_totals(self):
        return self.kw.get("usage", {})

    def metric_totals(self):
        return self.kw.get("metrics", {})

    def upload_totals(self):
        return self.kw.get("uploads", {})

    def orphaned_temp_files(self):
        return self.kw.get("orphans", 0)

    def revoked_connections(self):
        return self.kw.get("revoked", 0)

    def cleanup_failures(self):
        return self.kw.get("cleanup", 0)


class MetricsSnapshotTests(unittest.TestCase):
    def test_empty_snapshot_has_every_key_with_zeros(self):
        snap = build_snapshot(FakeSource(), now=0)
        self.assertEqual(set(snap), {"generated_at", "jobs_by_status", "images_generated", "cost", "fallback_count",
                                     "provider_calls", "fallback_rate", "provider_errors", "provider_latency_ms",
                                     "uploads", "orphaned_temp_files", "revoked_connections", "cleanup_failures"})
        self.assertEqual(snap["jobs_by_status"]["needs_review"], 0)
        self.assertEqual(snap["provider_errors"], {"429": 0, "5xx": 0, "timeout": 0, "other": 0})
        self.assertEqual(snap["fallback_rate"], 0.0)

    def test_values_are_carried_and_rates_computed(self):
        snap = build_snapshot(FakeSource(
            jobs={"completed": 3, "failed": 1, "bogus": 9}, usage={"images": 4, "total": 0.28, "by_provider": {"openai": 0.28}},
            metrics={"calls": 8, "fallbacks": 2, "errors": {"429": 1, "5xx": 1}, "latencies": [100, 300]},
            uploads={"failures": 2, "retries": 5, "verification_failures": 1}, orphans=3, revoked=1, cleanup=2), now=0)
        self.assertEqual(snap["jobs_by_status"]["completed"], 3)
        self.assertNotIn("bogus", snap["jobs_by_status"])
        self.assertEqual((snap["images_generated"], snap["cost"]["total"]), (4, 0.28))
        self.assertEqual((snap["fallback_count"], snap["fallback_rate"]), (2, 0.25))
        self.assertEqual(snap["provider_latency_ms"], {"count": 2, "avg": 200, "max": 300})
        self.assertEqual(snap["uploads"], {"failures": 2, "retries": 5, "verification_failures": 1})
        self.assertEqual((snap["orphaned_temp_files"], snap["revoked_connections"], snap["cleanup_failures"]), (3, 1, 2))

    def test_snapshot_holds_numbers_only(self):
        import json
        text = json.dumps(build_snapshot(FakeSource(usage={"by_provider": {"openai": 1}}), now=0))
        self.assertNotIn("token", text.lower())


if __name__ == "__main__":
    unittest.main()
