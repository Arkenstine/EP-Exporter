"""Minimal Discord REST client that uses a real bot token (never a user token)."""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone

import requests

API = "https://discord.com/api/v10"
DISCORD_EPOCH_MS = 1420070400000


def snowflake_for(dt: datetime) -> int:
    ms = int(dt.astimezone(timezone.utc).timestamp() * 1000)
    return max(0, (ms - DISCORD_EPOCH_MS) << 22)


class NoAccess(RuntimeError):
    """The bot can't see this channel or thread (403) or it no longer exists (404)."""


class Discord:
    def __init__(self, token: str):
        if not token:
            raise SystemExit("DISCORD_BOT_TOKEN is not set.")
        self.s = requests.Session()
        self.s.headers.update({
            "Authorization": f"Bot {token}",
            "User-Agent": "DiscordBot (https://github.com/ep-exporter, 1.0)",
        })

    def _request(self, method: str, path: str, **kw) -> requests.Response:
        for _ in range(8):
            r = self.s.request(method, API + path, timeout=30, **kw)
            if r.status_code == 429:
                wait = float(r.json().get("retry_after", 1.0))
                time.sleep(wait + 0.25)
                continue
            if r.headers.get("X-RateLimit-Remaining") == "0":
                time.sleep(float(r.headers.get("X-RateLimit-Reset-After", 1.0)))
            if r.status_code in (403, 404):
                raise NoAccess(f"{r.status_code} on {path}")
            if r.status_code >= 400:
                raise RuntimeError(f"Discord {method} {path} -> {r.status_code}: {r.text[:300]}")
            return r
        raise RuntimeError(f"Discord {method} {path}: still rate limited after retries")

    def guild_channels(self, guild_id: str) -> list[dict]:
        return self._request("GET", f"/guilds/{guild_id}/channels").json()

    def active_threads(self, guild_id: str) -> list[dict]:
        return self._request("GET", f"/guilds/{guild_id}/threads/active").json().get("threads", [])

    def archived_threads(self, channel_id: str, since: datetime, private: bool = False) -> list[dict]:
        """Threads (forum posts included) archived after `since`, newest first."""
        kind = "private" if private else "public"
        out, before = [], None
        while True:
            params = {"limit": 100}
            if before:
                params["before"] = before
            data = self._request("GET", f"/channels/{channel_id}/threads/archived/{kind}", params=params).json()
            threads = data.get("threads", [])
            for t in threads:
                ts = (t.get("thread_metadata") or {}).get("archive_timestamp")
                if ts and datetime.fromisoformat(ts) < since:
                    return out
                out.append(t)
            if not data.get("has_more") or not threads:
                return out
            before = (threads[-1].get("thread_metadata") or {}).get("archive_timestamp")

    def messages_after(self, channel_id: str, after_id: int) -> list[dict]:
        """Every message in the channel newer than after_id, oldest first."""
        out: dict[str, dict] = {}
        cursor = after_id
        while True:
            batch = self._request(
                "GET", f"/channels/{channel_id}/messages",
                params={"limit": 100, "after": str(cursor)},
            ).json()
            if not batch:
                break
            for m in batch:
                out[m["id"]] = m
            cursor = max(int(m["id"]) for m in batch)
            if len(batch) < 100:
                break
        return sorted(out.values(), key=lambda m: int(m["id"]))

    def latest_messages(self, channel_id: str, limit: int = 200) -> list[dict]:
        """The newest `limit` messages (used for reference channels like #rules)."""
        out: list[dict] = []
        before = None
        while len(out) < limit:
            params = {"limit": min(100, limit - len(out))}
            if before:
                params["before"] = before
            batch = self._request("GET", f"/channels/{channel_id}/messages", params=params).json()
            if not batch:
                break
            out.extend(batch)
            before = min(batch, key=lambda m: int(m["id"]))["id"]
            if len(batch) < params["limit"]:
                break
        return sorted(out, key=lambda m: int(m["id"]))

    def post_files(self, channel_id: str, content: str, files: list[tuple[str, bytes]]) -> None:
        """Post up to 10 files in one message."""
        payload = {
            "content": content[:2000],
            "allowed_mentions": {"parse": []},
            "attachments": [{"id": i, "filename": name} for i, (name, _) in enumerate(files)],
        }
        parts = {"payload_json": (None, json.dumps(payload), "application/json")}
        for i, (name, data) in enumerate(files):
            parts[f"files[{i}]"] = (name, data, "text/plain")
        self._request("POST", f"/channels/{channel_id}/messages", files=parts)

    def post_text(self, channel_id: str, content: str) -> None:
        self._request("POST", f"/channels/{channel_id}/messages",
                      json={"content": content[:2000], "allowed_mentions": {"parse": []}})
