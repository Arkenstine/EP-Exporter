"""Find the channels, threads and forum posts to export (the ones you list, or everything minus exclusions) and pull the period's messages."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from .config import Config
from .discord_api import Discord, NoAccess, snowflake_for
from .messages import Msg, from_api

TEXT_TYPES = {0, 2, 5, 13}          # text, voice-channel chat, announcement, stage chat
THREAD_PARENTS = {0, 5, 15, 16}     # channels that can hold threads (15/16 = forum/media)
FORUM_TYPES = {15, 16}
THREAD_TYPES = {10, 11, 12}         # announcement thread, public thread, private thread


@dataclass
class Thread:
    id: str
    label: str
    forum: str
    title: str
    tags: list[str]
    created: datetime
    new_messages: int = 0
    starter: str = ""


@dataclass
class Collected:
    msgs: list[Msg] = field(default_factory=list)
    game_label: str = ""
    per_channel: dict[str, int] = field(default_factory=dict)
    threads: list[Thread] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)      # no access
    excluded: list[str] = field(default_factory=list)     # by config
    group: dict[str, str] = field(default_factory=dict)   # label -> the channel or forum whose file it goes in
    not_found: list[str] = field(default_factory=list)    # requested IDs that aren't channels the bot can see


def collect(discord: Discord, cfg: Config, start: datetime, end: datetime,
            only: set[str] | None = None) -> Collected:
    """only: channel, category, forum or thread IDs to export. Empty or None means every channel."""
    tz = cfg.timezone
    after, until = snowflake_for(start), snowflake_for(end)
    out = Collected()
    channels = {c["id"]: c for c in discord.guild_channels(cfg.guild_id)}
    # When you list channels, you get exactly those: the exclude list only applies to "export everything".
    excluded = (set() if only else set(cfg.exclude_ids)) | ({cfg.export_channel} if cfg.export_channel else set())

    def is_excluded(c: dict) -> bool:
        chain, cur = [], c
        while cur:  # thread -> channel -> category
            chain.append(cur["id"])
            cur = channels.get(cur.get("parent_id") or "")
        return any(i in excluded for i in chain)

    def chain_of(c: dict) -> list[str]:
        chain, cur = [], c
        while cur:
            chain.append(cur["id"])
            cur = channels.get(cur.get("parent_id") or "")
        return chain

    def wanted(c: dict) -> bool:
        return not only or any(i in only for i in chain_of(c))

    def name(c: dict) -> str:
        return c.get("name") or c["id"]

    def fetch(cid: str, label: str, last_id: str | None) -> list[Msg]:
        if last_id and int(last_id) <= after:
            return []  # nothing new, skip the API call
        try:
            raw = discord.messages_after(cid, after)
        except NoAccess:
            out.skipped.append(label)
            return []
        raw = [r for r in raw if int(r["id"]) <= until]
        got = [from_api(r, label, tz, cfg.relay_author_names, cfg.relay_author_ids) for r in raw]
        if got:
            out.per_channel[label] = out.per_channel.get(label, 0) + len(got)
        return got

    # 1. Plain channels
    for c in sorted(channels.values(), key=lambda c: c.get("position", 0)):
        if c.get("type") not in TEXT_TYPES:
            continue
        label = name(c)
        if not wanted(c):
            continue
        if is_excluded(c):
            out.excluded.append(label)
            continue
        if c["id"] == cfg.game_chat_channel_id:
            out.game_label = label
        out.group[label] = label
        out.msgs += fetch(c["id"], label, c.get("last_message_id"))

    # 2. Threads and forum posts: active ones, plus ones archived since the last run
    threads: dict[str, dict] = {}
    try:
        for t in discord.active_threads(cfg.guild_id):
            threads[t["id"]] = t
    except NoAccess:
        out.skipped.append("active threads list")
    for c in channels.values():
        if c.get("type") not in THREAD_PARENTS or is_excluded(c):
            continue
        kinds = [False, True] if cfg.include_private_threads and c.get("type") in (0, 5) else [False]
        for private in kinds:
            try:
                for t in discord.archived_threads(c["id"], start, private=private):
                    threads.setdefault(t["id"], t)
            except NoAccess:
                pass  # no history access in that channel; its own messages are already marked skipped
    for t in threads.values():
        if t.get("type") not in THREAD_TYPES:
            continue
        if t.get("type") == 12 and not cfg.include_private_threads:
            continue
        parent = channels.get(t.get("parent_id") or "", {})
        title = t.get("name") or t["id"]
        if not wanted(t):
            continue
        if is_excluded(t):
            out.excluded.append(f"{name(parent)} › {title}")
            continue
        tag_names = {x["id"]: x["name"] for x in parent.get("available_tags") or []}
        tags = [tag_names.get(x, "?") for x in t.get("applied_tags") or []]
        is_forum = parent.get("type") in FORUM_TYPES
        label = (f"forum {name(parent)} › {title}" if is_forum else f"{name(parent)} › thread: {title}")
        if tags:
            label += f" [{', '.join(tags)}]"
        out.group[label] = name(parent)
        got = fetch(t["id"], label, t.get("last_message_id"))
        out.msgs += got
        if got:
            created = datetime.fromtimestamp(((int(t["id"]) >> 22) + 1420070400000) / 1000, tz)
            starter = got[0].author if int(t["id"]) > after else ""  # a new post's first message is its opener
            out.threads.append(Thread(t["id"], label, name(parent), title, tags, created, len(got), starter))

    if only:
        seen = set(channels) | set(threads)
        out.not_found = sorted(i for i in only if i not in seen)
    out.msgs.sort(key=lambda m: m.time)
    return out
