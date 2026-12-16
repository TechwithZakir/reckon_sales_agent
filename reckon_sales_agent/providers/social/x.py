"""X (Twitter) API v2. Reading and writing both need a paid developer plan, so publishing is a documented stub and the
insight reader answers "paid access needed" in plain words when the plan does not allow it. Docs:
https://docs.x.com/x-api/posts/post-lookup-by-post-ids , https://docs.x.com/resources/fundamentals/authentication/oauth-2-0/user-access-token
"""

from __future__ import annotations

import base64

from reckon_sales_agent.providers.social.base import ChannelAdapter, chunks
from reckon_sales_agent.providers.social.errors import ChannelError, failure
from reckon_sales_agent.providers.social.http import checked
from reckon_sales_agent.providers.social.types import (
    AccountInfo,
    CommentRow,
    PostStatus,
    PublishResult,
    TokenSet,
    insight_row,
)

API = "https://api.x.com/2"
AUTHORIZE_URL = "https://x.com/i/oauth2/authorize"
SCOPES = ("tweet.read", "users.read", "offline.access")  # tweet.write only after the owner buys write access


class XAdapter(ChannelAdapter):
    platform, slug, publish_capability = "X", "x", "needs_review"

    def manual_message(self):
        return "Posting to X needs a paid X developer plan. Please post it on X by hand."

    def _get(self, path: str, **params) -> dict:
        reply = self.http.send("GET", f"{API}/{path}", headers={"Authorization": f"Bearer {self.token}"}, params=params)
        return checked(reply, self.platform, "x")

    def check_account(self) -> str:
        data = (self._get("users/me").get("data") or {})
        return data.get("username") or self.account_id

    def publish(self, text, image_bytes=None, **_kw):
        if not self.publish_enabled:
            raise self._stub()
        if image_bytes:
            raise ChannelError("Pictures on X are posted by hand for now.", kind="review", manual=True)
        reply = self.http.send("POST", f"{API}/tweets", headers={"Authorization": f"Bearer {self.token}"}, json={"text": text})
        data = (checked(reply, self.platform, "x").get("data") or {})
        if not data.get("id"):
            raise failure(self.platform, "unavailable")
        return PublishResult(str(data["id"]), f"https://x.com/i/status/{data['id']}")

    def post_status(self, post_id):
        data = (self._get(f"tweets/{post_id}").get("data") or {})
        return PostStatus("published" if data.get("id") else "unknown", post_id=str(post_id))

    def fetch_insights(self, post_ids, now=None):
        stamp, rows = self.stamp(now), []
        for group in chunks(post_ids, 100):
            data = self._get("tweets", ids=",".join(group), **{"tweet.fields": "public_metrics"})
            for tweet in data.get("data") or []:
                m = tweet.get("public_metrics") or {}
                rows.append(insight_row(tweet["id"], stamp, impressions=m.get("impression_count"),
                                        likes=m.get("like_count"), comments=m.get("reply_count"),
                                        shares=(m.get("retweet_count") or 0) + (m.get("quote_count") or 0),
                                        saves=m.get("bookmark_count")))
        return rows

    def fetch_comments(self, post_id, limit=25):
        data = self._get("tweets/search/recent", query=f"conversation_id:{post_id}", max_results=max(10, min(limit, 100)),
                         **{"tweet.fields": "author_id,created_at"})
        return [CommentRow(str(t["id"]), str(post_id), str(t.get("text") or ""), str(t.get("author_id") or ""),
                           str(t.get("created_at") or "")) for t in data.get("data") or [] if t.get("id")]

    def _basic(self, client_id, client_secret):
        return {"Authorization": "Basic " + base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()}

    def _token(self, form, client_id, client_secret):
        data = checked(self.http.send("POST", f"{API}/oauth2/token", headers=self._basic(client_id, client_secret),
                                      data=form), self.platform, "x")
        if not data.get("access_token"):
            raise failure(self.platform, "reconnect")
        return TokenSet(data["access_token"], data.get("refresh_token") or "", int(data.get("expires_in") or 7200))

    def refresh_token(self, refresh_token, client_id, client_secret):
        if not refresh_token:
            raise failure(self.platform, "reconnect")
        return self._token({"grant_type": "refresh_token", "refresh_token": refresh_token, "client_id": client_id},
                           client_id, client_secret)

    def exchange_code(self, code, redirect_uri, client_id, client_secret, verifier=""):
        return self._token({"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri,
                            "code_verifier": verifier, "client_id": client_id}, client_id, client_secret)

    def identify(self, token):
        data = checked(self.http.send("GET", f"{API}/users/me", headers={"Authorization": f"Bearer {token}"}),
                       self.platform, "x").get("data") or {}
        return [AccountInfo(str(data["id"]), data.get("username") or str(data["id"]))] if data.get("id") else []
