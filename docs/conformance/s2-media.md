# S2 conformance: Media Studio image, carousel, registry, usage, Drive metadata

Status: done / partial / missing. Evidence is a file or test in this repo.

| Design section | Requirement | Status | Evidence | What was done |
|---|---|---|---|---|
| 2.4 | AI image, variations, social creatives, carousels, platform variations, brand assets | done | media/service.py, media/imaging.py, test_media_workflow.py | resize presets, logo overlay, reference registration added |
| 2.4 | Canva, video, voice | n/a | S3 / S4 | not in this stream |
| 6.2 | Model registry fields (provider, model, capabilities, modalities, context limit, structured output, availability, region, pricing, retention, allowlist, task mapping) | done | model_registry.json, test_media_registry_rows.py | capability/unit/unit_price/modalities/context/structured/default_task_mapping added; rows first, seeds as fallback; `rows_for` |
| 6.3 | Routing, explicit logged fallback, no silent cross-retention | done (earlier) | providers/media/routing.py | unchanged |
| 6.4 | Estimate, reserve, execute, reconcile, record response metadata | done | media/budget.py, test_media_workflow.py | usage row now keeps resolution, tokens, latency, response meta |
| 6.4 | Usage per provider/model/category | done | usage_media.overview | by_provider, by_model, by_category |
| 6.4 | Fallback rate, provider latency | done | metric rows, usage_media.metric_totals | non-spending Metric rows |
| 6.4 | Drive storage consumption | done | storage/service.storage_usage | counts only |
| 6.4 | Search / Canva / LLM usage | missing here | other streams | category column supports them |
| 7.1 Image | references from Drive (product photos, logos), platform sizes, brand consistency | done | register_reference, create_resize, create_logo_overlay | |
| 7.1 Carousel | plan, slide copy, visuals, consistent branding, export each slide, campaign pack | done | create_carousel anchor text, export_carousel, campaign_pack, media/pack.py | |
| 7.2 | Skill folders and parts | partial | skills/media/*, test_media_skill_examples.py | added product-advertiser, campaign-packager, campaign-strategist, marketing-copywriter, real evaluation examples. video-scene-generator (S3), canva-design-assistant (S4) not mine |
| 7.3 | Quality: relevance, brand colours, product identity, logo integrity, text rendering, aspect, resolution, duplicates | partial | media/quality.py | relevance is a placeholder note only (needs a vision model); logo/product need human review (flagged on revision); near-duplicate needs Pillow |
| 7.3 | Human review for brand-critical content | done | human_review_required, review_reasons | |
| 8.3 | Folder structure, Drive IDs canonical, select/change root | done | storage/service.py, test_drive_folders.py, test_drive_acceptance.py | picked-folder verify/adopt, standard structure |
| 8.4 | DocType fields (all listed) | done | test_media_registry_rows.DocTypeFieldTests | prompt version, folder id, file size, change description, usage fields, approval requested_by/status, processing job operation/cleanup |
| 8.4 | Canva Design | n/a | S4 | |
| 8.5 | OAuth security | done (earlier) | test_storage_invariants.py | |
| 8.6 | Temp lifecycle, reconcile after crash | done | storage/cleanup.reconcile_orphans, test_drive_acceptance.ScratchReconciliation | |
| 8.7 | Ten acceptance bullets | done | test_drive_acceptance.AcceptanceBullets (test_1..test_10) | |

## LLM-driven image skills (7.2, 7.3 "generate prompt")

| Requirement | Where | Test |
|---|---|---|
| Skill `prompt.md` rendered with brief, brand and notes as quoted untrusted data | `media/llm_skills.py` `SkillRunner.run` (uses `SkillRegistry.render`) | `test_media_llm_skills` malicious-brief tests |
| Existing provider layer (`providers.llm`, `get_llm`), JSON out, pydantic-validated | `PromptOut`, `CarouselOut`, `BrandOut`, `ComplianceOut`, `ResizeOut` | invalid JSON, wrong shape, secret-like output |
| Retry once, then deterministic fallback with a plain note on the revision | `SkillRunner.run`; note stored in the revision `change_description` (carousel note travels in each slide job's `request_details`) | retry and fallback tests |
| Count in the Company AI quota and in Media Generation Usage (`llm`) | `_LlmMeter`; `frappe_ports._reserve_ai` (`USAGE_AI`); non-spending Metric row, tokens estimated at 4 characters each | quota and usage-row tests |
| Fake LLM for tests and for the sandbox with no key | `media/fake_llm.py`; used by `build()` when `rsa_media_allow_fake` is set and `get_llm` returns None | all |
| carousel-planner: slide-by-slide copy in English or Bangla | `check_carousel_language` rejects wrong language and wrong slide count | Bangla and English tests |
| brand-analyzer, brand-compliance-checker, social-resizer | `analyze_brand_notes`, `check_brand_compliance` (banned claims always found by rule), `plan_resize` (crop over 30% becomes padding) | service tests |
| creative-quality-checker with vision only if supported | The provider layer takes text only (`supports_images` is False), so the checks stay rule based and every revision says so | `test_quality_check_says_it_is_rule_based` |

Not verified: a real Anthropic/OpenAI call (no key used); the Frappe `get_llm` and quota wiring have not run on a bench.
