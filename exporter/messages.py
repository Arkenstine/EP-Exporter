"""Turn Discord API messages (or DiscordKit TXT exports, for testing) into one shape."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo


@dataclass
class Msg:
    time: datetime          # timezone-aware, in the server's local zone
    channel: str            # label from config, e.g. "server-game-chat"
    author: str             # Discord display name
    author_id: str
    content: str
    embeds: list[str]       # flattened text of each embed
    attachments: int = 0
    is_relay: bool = False  # posted by the Minecraft<->Discord bridge


def _embed_text(e: dict) -> str:
    parts = []
    if (e.get("author") or {}).get("name"):
        parts.append(e["author"]["name"])
    for key in ("title", "description"):
        if e.get(key):
            parts.append(e[key])
    for f in e.get("fields") or []:
        parts.append(f"{f.get('name', '')}: {f.get('value', '')}")
    if (e.get("footer") or {}).get("text"):
        parts.append(e["footer"]["text"])
    return "\n".join(p for p in parts if p)


def from_api(raw: dict, label: str, tz: ZoneInfo, relay_names: list[str], relay_ids: list[str]) -> Msg:
    a = raw.get("author") or {}
    name = a.get("global_name") or a.get("username") or "unknown"
    username = a.get("username") or ""
    is_relay = (str(a.get("id")) in relay_ids) or any(
        n.lower() in (name.lower(), username.lower()) for n in relay_names
    )
    return Msg(
        time=datetime.fromisoformat(raw["timestamp"]).astimezone(tz),
        channel=label,
        author=name,
        author_id=str(a.get("id", "")),
        content=raw.get("content") or "",
        embeds=[t for t in (_embed_text(e) for e in raw.get("embeds") or []) if t],
        attachments=len(raw.get("attachments") or []),
        is_relay=is_relay,
    )


_HDR = re.compile(r"^\[(\d+/\d+/\d+, \d+:\d+ [AP]M)\] (.+)$", re.M)


def from_discordkit_txt(path: Path, label: str, tz: ZoneInfo, relay_names: list[str]) -> list[Msg]:
    """Read an old DiscordKit TXT export. Only for testing the pipeline offline."""
    txt = path.read_text(encoding="utf-8")
    heads = list(_HDR.finditer(txt))
    out = []
    for i, m in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(txt)
        body = txt[m.end():end].strip()
        author = m.group(2).strip()
        content, embeds = body, []
        if "{Embed}" in body:
            content, _, rest = body.partition("{Embed}")
            embeds = [rest.strip()]
        out.append(Msg(
            time=datetime.strptime(m.group(1), "%m/%d/%y, %I:%M %p").replace(tzinfo=tz),
            channel=label,
            author=author,
            author_id="",
            content=content.strip(),
            embeds=embeds,
            is_relay=any(author.startswith(n) for n in relay_names),
        ))
    return out
