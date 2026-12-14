"""YouTube Shorts through the YouTube Data API v3. Upload (``videos.insert``) needs Google's OAuth app verification and
costs 1,600 of the 10,000 daily quota units, so publishing is a documented stub; reading statistics costs 1 unit. Docs:
https://developers.google.com/youtube/v3/docs/videos/list , https://developers.google.com/youtube/v3/determine_quota_cost
"""

from __future__ import annotations

from reckon_sales_agent.providers.social.base import ChannelAdapter, chunks
from reckon_sales_agent.providers.social.errors import failure
from reckon_sales_agent.providers.social.http import checked
from reckon_sales_agent.providers.social.types import AccountInfo, CommentRow, TokenSet, insight_row

API = "https://www.googleapis.com/youtube/v3"
TOKEN_URL = "https://oauth2.googleapis.com/token"
AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
SCOPES = ("https://www.googleapis.com/auth/youtube.readonly",)  # youtube.upload only after Google verification


class YouTubeAdapter(ChannelAdapter):
    platform, slug, publish_capability = "YouTube Shorts", "youtube", "needs_review"

    def manual_message(self):
        return ("YouTube has not verified Reckon's app to upload videos yet. Please upload the Short on YouTube by hand.")

    def _get(self, path: str, **params) -> dict:
        return checked(self.http.send("GET", f"{API}/{path}", headers={"Authorization": f"Bearer {self.token}"},
                                      params=params), self.platform, "google")

    def check_account(self) -> str:
        items = self._get("channels", part="snippet", mine="true").get("items") or []
        return ((items[0].get("snippet") or {}).get("title") if items else "") or self.account_id

    def fetch_insights(self, post_ids, now=None):
        stamp, rows = self.stamp(now), []
        for group in chunks(post_ids, 50):
            for item in self._get("videos", part="statistics", id=",".join(group)).get("items") or []:
                s = item.get("statistics") or {}   # YouTube sends counts as strings
                rows.append(insight_row(item["id"], stamp, impressions=s.get("viewCount"), video_views=s.get("viewCount"),
                                        likes=s.get("likeCount"), comments=s.get("commentCount")))
        return rows

    def fetch_comments(self, post_id, limit=25):
        data = self._get("commentThreads", part="snippet", videoId=post_id, maxResults=min(limit, 100), textFormat="plainText")
        out = []
        for thread in data.get("items") or []:
            c = ((thread.get("snippet") or {}).get("topLevelComment") or {}).get("snippet") or {}
            out.append(CommentRow(str(thread.get("id") or ""), str(post_id), str(c.get("textDisplay") or ""),
                                  str(c.get("authorDisplayName") or ""), str(c.get("publishedAt") or "")))
        return out

    def _token(self, form, keep_refresh=""):
        data = checked(self.http.send("POST", TOKEN_URL, data=form), self.platform, "google")
        if not data.get("access_token"):
            raise failure(self.platform, "reconnect")
        return TokenSet(data["access_token"], data.get("refresh_token") or keep_refresh, int(data.get("expires_in") or 3600))

    def refresh_token(self, refresh_token, client_id, client_secret):
        if not refresh_token:
            raise failure(self.platform, "reconnect")
        return self._token({"grant_type": "refresh_token", "refresh_token": refresh_token, "client_id": client_id,
                            "client_secret": client_secret}, keep_refresh=refresh_token)

    def exchange_code(self, code, redirect_uri, client_id, client_secret, verifier=""):
        return self._token({"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri,
                            "client_id": client_id, "client_secret": client_secret})

    def identify(self, token):
        data = checked(self.http.send("GET", f"{API}/channels", headers={"Authorization": f"Bearer {token}"},
                                      params={"part": "snippet", "mine": "true"}), self.platform, "google")
        return [AccountInfo(str(i["id"]), (i.get("snippet") or {}).get("title") or str(i["id"]))
                for i in data.get("items") or [] if i.get("id")]
