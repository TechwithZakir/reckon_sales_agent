"""Facebook Page and Instagram professional account (Graph API).

Publishing is done by the existing clients in ``agents/social.py`` (Facebook text, link and picture; Instagram needs a
public picture URL, which the Drive-only rule does not allow, so the publishing service makes it a "post by hand" task).
This adapter adds health checks, insights and comments. Page tokens made from a long-lived user token do not expire.
Docs: https://developers.facebook.com/docs/graph-api/reference/insights ,
https://developers.facebook.com/docs/instagram-platform/reference/ig-media/insights
"""

from __future__ import annotations

from reckon_sales_agent.providers.social.base import ChannelAdapter
from reckon_sales_agent.providers.social.errors import ChannelError, failure
from reckon_sales_agent.providers.social.http import checked
from reckon_sales_agent.providers.social.types import (
    CommentRow,
    PostStatus,
    PublishResult,
    insight_row,
)

META_VERSION = "v23.0"
# Page post metrics: the older post_impressions family was retired by Meta; these are the current names.
FB_POST_METRICS = "post_media_view,post_total_media_view_unique,post_clicks"
IG_MEDIA_METRICS = "views,reach,likes,comments,shares,saved"


def _metric_values(data: dict) -> dict:
    out = {}
    for row in data.get("data") or []:
        if not isinstance(row, dict) or not row.get("name"):
            continue
        value = (row.get("total_value") or {}).get("value")
        if value is None:
            values = row.get("values") or [{}]
            value = values[0].get("value") if isinstance(values[0], dict) else None
        out[row["name"]] = value if not isinstance(value, dict) else sum(v for v in value.values() if isinstance(v, int))
    return out


class _Meta(ChannelAdapter):
    def __init__(self, account_id, token, transport=None, version: str = META_VERSION, **options):
        super().__init__(account_id, token, transport, **options)
        self.base = f"https://graph.facebook.com/{version}"

    def _get(self, path: str, **params) -> dict:
        reply = self.http.send("GET", f"{self.base}/{path}", params=dict(params, access_token=self.token))
        return checked(reply, self.platform, "meta")

    def refresh_token(self, refresh_token, client_id, client_secret):
        # A Page token from a long-lived user token does not expire; when Meta invalidates it the person reconnects.
        raise failure(self.platform, "reconnect")


class FacebookAdapter(_Meta):
    platform, slug, publish_capability = "Facebook Page", "facebook", "api"

    def check_account(self) -> str:
        return self._get(self.account_id, fields="name").get("name") or self.account_id

    def publish(self, text, link=None, image_bytes=None, mime_type="image/png", **_kw):
        """Publish to THIS adapter's Page (``account_id``) only. A picture is uploaded as bytes, never fetched by URL."""
        if not self.account_id:
            raise ChannelError("Choose the Facebook Page to post to.", kind="content")
        if image_bytes:
            reply = self.http.send("POST", f"{self.base}/{self.account_id}/photos", data={
                "caption": text, "access_token": self.token}, files={"source": ("post", image_bytes, mime_type)})
        else:
            body = {"message": text, "access_token": self.token}
            if link:
                body["link"] = link
            reply = self.http.send("POST", f"{self.base}/{self.account_id}/feed", data=body)
        data = checked(reply, self.platform, "meta")
        post_id = data.get("post_id") or data.get("id")
        if not post_id:
            raise ChannelError("Facebook did not confirm the post.", kind="unavailable")
        return PublishResult(str(post_id), f"https://www.facebook.com/{post_id}")

    def post_status(self, post_id):
        data = self._get(post_id, fields="id,is_published")
        return PostStatus("published" if data.get("is_published", True) else "processing", post_id=str(post_id))

    def fetch_insights(self, post_ids, now=None):
        stamp, rows = self.stamp(now), []
        for post_id in [str(p) for p in post_ids if p]:
            data = self._get(post_id, fields=("shares,comments.summary(total_count).limit(0),"
                                              "reactions.summary(total_count).limit(0),"
                                              f"insights.metric({FB_POST_METRICS})"))
            m = _metric_values(data.get("insights") or {})
            views = m.get("post_media_view", 0)
            rows.append(insight_row(
                post_id, stamp, impressions=views, reach=m.get("post_total_media_view_unique"), clicks=m.get("post_clicks"),
                likes=((data.get("reactions") or {}).get("summary") or {}).get("total_count"),
                comments=((data.get("comments") or {}).get("summary") or {}).get("total_count"),
                shares=(data.get("shares") or {}).get("count")))
        return rows

    def fetch_comments(self, post_id, limit=25):
        data = self._get(f"{post_id}/comments", fields="id,message,from{name},created_time", limit=min(limit, 100))
        return [CommentRow(str(c["id"]), str(post_id), str(c.get("message") or ""),
                           str((c.get("from") or {}).get("name") or ""), str(c.get("created_time") or ""))
                for c in data.get("data") or [] if isinstance(c, dict) and c.get("id")]


class InstagramAdapter(_Meta):
    platform, slug, publish_capability = "Instagram", "instagram", "manual"

    def manual_message(self):
        return ("Instagram only takes a picture from a public web address, which would take it out of your Google "
                "Drive. Please post it on Instagram by hand.")

    def check_account(self) -> str:
        return self._get(self.account_id, fields="username").get("username") or self.account_id

    def post_status(self, post_id):
        data = self._get(post_id, fields="id,permalink")
        return PostStatus("published" if data.get("id") else "unknown", post_id=str(post_id))

    def fetch_insights(self, post_ids, now=None):
        stamp, rows = self.stamp(now), []
        for post_id in [str(p) for p in post_ids if p]:
            m = _metric_values(self._get(f"{post_id}/insights", metric=IG_MEDIA_METRICS))
            rows.append(insight_row(post_id, stamp, impressions=m.get("views"),
                                    reach=m.get("reach"), likes=m.get("likes"), comments=m.get("comments"),
                                    shares=m.get("shares"), saves=m.get("saved")))
        return rows

    def fetch_comments(self, post_id, limit=25):
        data = self._get(f"{post_id}/comments", fields="id,text,username,timestamp", limit=min(limit, 50))
        return [CommentRow(str(c["id"]), str(post_id), str(c.get("text") or ""), str(c.get("username") or ""),
                           str(c.get("timestamp") or ""))
                for c in data.get("data") or [] if isinstance(c, dict) and c.get("id")]
