"""World for the Social Content tests: the real publishing service and Media Studio fakes (PublishWorld) plus the in-memory
content ports. No bench."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from publish_world import PublishWorld  # noqa: E402

from reckon_sales_agent.content_studio.fakes import build_deps  # noqa: E402
from reckon_sales_agent.content_studio.items import ContentService  # noqa: E402
from reckon_sales_agent.content_studio.library import MediaRepoCatalog  # noqa: E402


class ContentWorld(PublishWorld):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.deps = build_deps(lambda: self.now, media_publisher=self.pub)
        self.deps.catalog = MediaRepoCatalog(self.repo)
        for company in ("acme", "beta"):
            self.deps.checks.add(f"mgr@{company}", company, "manager")
            self.deps.checks.add(f"usr@{company}", company, "writer")
            self.deps.accounts.add(company, f"{company}-fb", "Facebook Page", f"{company} Facebook")
            self.deps.accounts.add(company, f"{company}-li", "LinkedIn", f"{company} LinkedIn")
            self.deps.accounts.add(company, f"{company}-ig", "Instagram", f"{company} Instagram")
        self.svc = ContentService(self.deps, lambda: self.now)
        self.repo_c = self.deps.repo

    def picture(self, company="acme"):
        """An approved picture version: ``{"asset", "revision"}`` ready to attach."""
        asset, revision = self.seed_approved(company)
        return {"asset": asset, "revision": revision}

    def fb_post(self, company="acme", media=False, caption="Eid sale starts today", **extra):
        variant = {"channel": "facebook", "account": f"{company}-fb", "caption": caption, "hashtags": ["#eid"], **extra}
        if media:
            variant["media"] = [self.picture(company)]
        return variant

    def approved_item(self, company="acme", variants=None, title="Eid sale"):
        """A Draft item made by the writer and approved by the manager. Returns its name."""
        view = self.svc.create_item(company, f"usr@{company}", title, variants=variants or [self.fb_post(company)])
        self.svc.submit_for_approval(company, f"usr@{company}", view["name"])
        self.svc.approve_item(company, f"mgr@{company}", view["name"], view["revision"])
        return view["name"]

    def later(self, seconds=3600):
        return self.now + seconds

    def advance(self, seconds):
        self.now += seconds
