"""TikTok. Content Posting API needs a TikTok audit before public posts (an unaudited app can only post private), so
publishing is a documented stub. The Display API reads video counts once the app is approved for ``video.list``. Docs:
https://developers.tiktok.com/doc/content-posting-api-get-started , https://developers.tiktok.com/doc/tiktok-api-v2-video-query
"""

from __future__ import annotations

from reckon_sales_agent.providers.social.base import ChannelAdapter, chunks, vendor_upload_url
from reckon_sales_agent.providers.social.errors import ChannelError, failure
from reckon_sales_agent.providers.social.http import checked
from reckon_sales_agent.providers.social.types import (
    AccountInfo,
    PostStatus,
    PublishResult,
    TokenSet,
    insight_row,
)

API = "https://open.tiktokapis.com/v2"
AUTHORIZE_URL = "https://www.tiktok.com/v2/auth/authorize/"
SCOPES = ("user.info.basic", "video.list")  # video.publish is added only after the TikTok audit


def _error_in_body(data: dict) -> bool:
    code = (data.get("error") or {}).get("code")
    return bool(code) and code != "ok"        # TikTok answers HTTP 200 with error.code "ok" on success


class TikTokAdapter(ChannelAdapter):
    platform, slug, publish_capability, comments_capability = "TikTok", "tiktok", "needs_review", "none"

    def manual_message(self):
        return "TikTok has not approved Reckon's app to publish yet (TikTok audit). Please post the video on TikTok by hand."

    def _call(self, method, path, **kw):
        headers = {"Authorization": f"Bearer {self.token}"}
        return checked(self.http.send(method, f"{API}/{path}", headers=headers, **kw), self.platform, "tiktok",
                       _error_in_body)

    def check_account(self) -> str:
        user = (self._call("GET", "user/info/", params={"fields": "open_id,display_name"}).get("data") or {}).get("user") or {}
        return user.get("display_name") or self.account_id

    def publish(self, text, video_bytes=None, privacy="SELF_ONLY", **_kw):
        """Direct post of one video. ``SELF_ONLY`` (private) until TikTok has audited the app."""
        if not self.publish_enabled:
            raise self._stub()
        if not video_bytes:
            raise ChannelError("TikTok needs a video to post.", kind="content")
        size = len(video_bytes)
        init = self._call("POST", "post/publish/video/init/", json={
            "post_info": {"title": text[:2200], "privacy_level": privacy, "disable_comment": False},
            "source_info": {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": size, "total_chunk_count": 1}})
        data = init.get("data") or {}
        if not data.get("publish_id") or not data.get("upload_url"):
            raise failure(self.platform, "unavailable")
        url = vendor_upload_url(data["upload_url"], self.platform, ("tiktokapis.com", "tiktokcdn.com", "tiktokcdn-us.com"))
        put = self.http.send("PUT", url, headers={"Content-Type": "video/mp4", "Content-Length": str(size),
                                                  "Content-Range": f"bytes 0-{size - 1}/{size}"}, data=video_bytes)
        if put.status >= 300:
            raise failure(self.platform, "unavailable")
        return PublishResult(str(data["publish_id"]), "")

    def post_status(self, post_id):
        data = self._call("POST", "post/publish/status/fetch/", json={"publish_id": post_id}).get("data") or {}
        status = str(data.get("status") or "")
        state = ("published" if status == "PUBLISH_COMPLETE" else "failed" if status == "FAILED"
                 else "processing" if status else "unknown")
        ids = data.get("publicaly_available_post_id") or []      # TikTok's own spelling
        return PostStatus(state, str(data.get("fail_reason") or "")[:40], str(ids[0]) if ids else str(post_id))

    def fetch_insights(self, post_ids, now=None):
        stamp, rows = self.stamp(now), []
        for group in chunks(post_ids, 20):
            data = self._call("POST", "video/query/", params={"fields": "id,view_count,like_count,comment_count,share_count"},
                              json={"filters": {"video_ids": group}})
            for video in (data.get("data") or {}).get("videos") or []:
                rows.append(insight_row(video["id"], stamp, impressions=video.get("view_count"),
                                        video_views=video.get("view_count"), likes=video.get("like_count"),
                                        comments=video.get("comment_count"), shares=video.get("share_count")))
        return rows

    def _token(self, form):
        data = checked(self.http.send("POST", f"{API}/oauth/token/", data=form), self.platform, "tiktok",
                       lambda d: bool(d.get("error")) and d.get("error") != "ok")
        if not data.get("access_token"):
            raise failure(self.platform, "reconnect")
        return TokenSet(data["access_token"], data.get("refresh_token") or "", int(data.get("expires_in") or 86400),
                        str(data.get("open_id") or ""))

    def refresh_token(self, refresh_token, client_id, client_secret):
        if not refresh_token:
            raise failure(self.platform, "reconnect")
        return self._token({"client_key": client_id, "client_secret": client_secret, "grant_type": "refresh_token",
                            "refresh_token": refresh_token})

    def exchange_code(self, code, redirect_uri, client_id, client_secret, verifier=""):
        return self._token({"client_key": client_id, "client_secret": client_secret, "code": code,
                            "grant_type": "authorization_code", "redirect_uri": redirect_uri, "code_verifier": verifier})

    def identify(self, token):
        adapter = TikTokAdapter("", token, self.http)
        user = (adapter._call("GET", "user/info/", params={"fields": "open_id,display_name"}).get("data") or {}).get("user") or {}
        return [AccountInfo(str(user["open_id"]), user.get("display_name") or str(user["open_id"]))] if user.get("open_id") else []
