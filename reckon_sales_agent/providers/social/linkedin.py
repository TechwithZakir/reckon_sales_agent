"""LinkedIn organization page. Publishing: existing client (Posts API). Docs:
https://learn.microsoft.com/linkedin/marketing/community-management/organizations/share-statistics
https://learn.microsoft.com/linkedin/shared/authentication/programmatic-refresh-tokens
"""

from __future__ import annotations

from urllib.parse import quote

from reckon_sales_agent.providers.social.base import ChannelAdapter, chunks, vendor_upload_url
from reckon_sales_agent.providers.social.errors import failure
from reckon_sales_agent.providers.social.http import checked
from reckon_sales_agent.providers.social.types import (
    AccountInfo,
    CommentRow,
    PostStatus,
    PublishResult,
    TokenSet,
    insight_row,
)

LINKEDIN_VERSION = "202509"
TOKEN_URL = "https://www.linkedin.com/oauth/v2/accessToken"
REST = "https://api.linkedin.com/rest"


class LinkedInAdapter(ChannelAdapter):
    platform, slug, publish_capability = "LinkedIn", "linkedin", "api"

    def __init__(self, account_id, token, transport=None, version: str = LINKEDIN_VERSION, **options):
        super().__init__(account_id, token, transport, **options)
        org = str(account_id).strip()
        self.urn = org if org.startswith("urn:li:") else f"urn:li:organization:{org}"
        self.headers = {"Authorization": f"Bearer {token}", "LinkedIn-Version": version,
                        "X-Restli-Protocol-Version": "2.0.0"}

    def _get(self, url: str, **params) -> dict:
        return checked(self.http.send("GET", url, headers=self.headers, params=params or None), self.platform, "linkedin")

    def check_account(self) -> str:
        data = self._get(f"{REST}/organizations/{self.urn.rsplit(':', 1)[-1]}")
        return data.get("localizedName") or self.urn

    def publish(self, text, link=None, image_bytes=None, alt_text="", title="", **_kw):
        if not self.publish_enabled:
            raise self._stub()
        content = None
        if image_bytes:
            init = checked(self.http.send("POST", f"{REST}/images?action=initializeUpload", headers=self.headers,
                                          json={"initializeUploadRequest": {"owner": self.urn}}), self.platform, "linkedin")
            value = init.get("value") or {}
            if not value.get("uploadUrl") or not value.get("image"):
                raise failure(self.platform, "unavailable")
            url = vendor_upload_url(value["uploadUrl"], self.platform, ("linkedin.com", "licdn.com"))
            put = self.http.send("PUT", url, headers={"Authorization": self.headers["Authorization"]}, data=image_bytes)
            checked(put, self.platform, "linkedin")
            content = {"media": {"id": value["image"], "altText": (alt_text or "")[:4000]}}
        elif link:
            content = {"article": {"source": link, "title": (title or link)[:200]}}
        body = {"author": self.urn, "commentary": text, "visibility": "PUBLIC", "lifecycleState": "PUBLISHED",
                "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [], "thirdPartyDistributionChannels": []},
                "isReshareDisabledByAuthor": False}
        if content:
            body["content"] = content
        reply = self.http.send("POST", f"{REST}/posts", headers=dict(self.headers, **{"Content-Type": "application/json"}),
                               json=body)
        checked(reply, self.platform, "linkedin")
        urn = reply.headers.get("x-restli-id")
        if not urn:
            raise failure(self.platform, "unavailable")
        return PublishResult(urn, f"https://www.linkedin.com/feed/update/{urn}")

    def post_status(self, post_id):
        data = self._get(f"{REST}/posts/{quote(str(post_id), safe='')}")
        state = str(data.get("lifecycleState") or "")
        return PostStatus({"PUBLISHED": "published", "PROCESSING": "processing", "DRAFT": "processing"}.get(state, "unknown"),
                          state, str(post_id))

    def fetch_insights(self, post_ids, now=None):
        stamp, rows = self.stamp(now), []
        for kind, param in (("share", "shares"), ("ugcPost", "ugcPosts")):
            urns = [p for p in post_ids if str(p).startswith(f"urn:li:{kind}:")]
            for group in chunks(urns, 20):
                listing = ",".join(quote(u, safe="") for u in group)
                url = (f"{REST}/organizationalEntityShareStatistics?q=organizationalEntity&organizationalEntity="
                       f"{quote(self.urn, safe='')}&{param}=List({listing})")
                data = checked(self.http.send("GET", url, headers=self.headers), self.platform, "linkedin")
                for row in data.get("elements") or []:
                    s = (row or {}).get("totalShareStatistics") or {}
                    urn = row.get(kind) or row.get("share") or row.get("ugcPost")
                    if urn:
                        rows.append(insight_row(urn, stamp, impressions=s.get("impressionCount"),
                                                reach=s.get("uniqueImpressionsCount"), clicks=s.get("clickCount"),
                                                likes=s.get("likeCount"), comments=s.get("commentCount"),
                                                shares=s.get("shareCount")))
        return rows

    def fetch_comments(self, post_id, limit=25):
        data = self._get(f"{REST}/socialActions/{quote(str(post_id), safe='')}/comments", count=min(limit, 50))
        return [CommentRow(str(c.get("id") or c.get("$URN") or ""), str(post_id),
                           str(((c.get("message") or {}).get("text")) or ""), str(c.get("actor") or ""),
                           str((c.get("created") or {}).get("time") or ""))
                for c in data.get("elements") or [] if isinstance(c, dict)]

    def refresh_token(self, refresh_token, client_id, client_secret):
        if not refresh_token:
            raise failure(self.platform, "reconnect")
        return _token(self, {"grant_type": "refresh_token", "refresh_token": refresh_token, "client_id": client_id,
                             "client_secret": client_secret})

    def exchange_code(self, code, redirect_uri, client_id, client_secret, verifier=""):
        return _token(self, {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri,
                             "client_id": client_id, "client_secret": client_secret})

    def identify(self, token):
        headers = dict(self.headers, Authorization=f"Bearer {token}")
        acls = checked(self.http.send("GET", f"{REST}/organizationAcls", headers=headers, params={
            "q": "roleAssignee", "role": "ADMINISTRATOR", "state": "APPROVED"}), self.platform, "linkedin")
        out = []
        for row in acls.get("elements") or []:
            urn = str(row.get("organization") or "")
            if row.get("state", "APPROVED") == "APPROVED" and urn.startswith("urn:li:organization:"):
                org = urn.rsplit(":", 1)[-1]
                info = checked(self.http.send("GET", f"{REST}/organizations/{org}", headers=headers), self.platform,
                               "linkedin")
                out.append(AccountInfo(org, info.get("localizedName") or org))
        return out


def _token(adapter, form: dict) -> TokenSet:
    data = checked(adapter.http.send("POST", TOKEN_URL, data=form), adapter.platform, "linkedin")
    if not data.get("access_token"):
        raise failure(adapter.platform, "reconnect")
    return TokenSet(data["access_token"], data.get("refresh_token") or "", int(data.get("expires_in") or 5184000))
