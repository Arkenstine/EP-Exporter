"""EP exporter: save Discord channels as TXT files for analysis in Claude.

  python -m exporter --channels "ID1, ID2"   only these channels, categories or forums (one TXT each)
  python -m exporter                 the channels in config.json "channels" (or every channel if that's empty)
  python -m exporter --days 7        the last 7 days (doesn't move the "last export" marker)
  python -m exporter --since 2026-12-01
  python -m exporter --no-post       only save files on this computer, don't post to Discord
  python -m exporter --scheduled     for GitHub: only runs if interval_days have passed
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timedelta

from .collect import collect
from .config import ROOT, load_config
from .discord_api import Discord
from .messages import Msg

STATE = ROOT / "state" / "last_export.json"
MAX_FILE = 8 * 1024 * 1024  # stay under Discord's 10 MB upload limit


def fmt(m: Msg) -> str:
    stamp = m.time.strftime("%m/%d/%y, %I:%M %p").replace(", 0", ", ")
    out = [f"[{stamp}] {m.author}"]
    if m.content:
        out.append(m.content)
    for e in m.embeds:
        out += ["{Embed}", e]
    if m.attachments:
        out.append(f"{{Attachments: {m.attachments}}}")
    return "\n".join(out) + "\n\n"


def period_label(a: datetime, b: datetime) -> str:
    return f"{a:%b} {a.day}–{b.day}, {b.year}" if a.month == b.month else f"{a:%b} {a.day} – {b:%b} {b.day}, {b.year}"


def split_parts(name: str, header: str, chunks: list[str]) -> list[tuple[str, bytes]]:
    """One file, or numbered parts if it's too big for a Discord upload."""
    parts, cur = [], header
    for c in chunks:
        if len((cur + c).encode()) > MAX_FILE and cur != header:
            parts.append(cur)
            cur = header + "(continued)\n\n"
        cur += c
    parts.append(cur)
    if len(parts) == 1:
        return [(f"{name}.txt", parts[0].encode())]
    return [(f"{name}-part{i}.txt", p.encode()) for i, p in enumerate(parts, 1)]


def safe_name(s: str) -> str:
    return re.sub(r"\s+", "-", re.sub(r"[^A-Za-z0-9 _-]+", " ", s).strip()).lower()[:60] or "channel"


def parse_ids(text: str) -> set[str]:
    """Pull Discord IDs out of anything: "123, 456 # court" or one per line."""
    return set(re.findall(r"\d{15,21}", text or ""))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Export EP Discord channels to TXT")
    ap.add_argument("--channels", help="channel, category, forum or thread IDs to export (comma separated)")
    ap.add_argument("--days", type=float)
    ap.add_argument("--since", help="YYYY-MM-DD")
    ap.add_argument("--no-post", action="store_true")
    ap.add_argument("--scheduled", action="store_true")
    args = ap.parse_args(argv)

    cfg = load_config()
    tz = cfg.timezone
    now = datetime.now(tz)
    st = json.loads(STATE.read_text()) if STATE.exists() else {}
    last = datetime.fromisoformat(st["last_export"]) if st.get("last_export") else None
    custom = bool(args.days or args.since)

    if args.scheduled and last and now < last + timedelta(days=cfg.interval_days) - timedelta(hours=2):
        print(f"Not due yet (last export {last:%b %-d %-I:%M %p}).")
        return 0
    if args.since:
        start = datetime.fromisoformat(args.since).replace(tzinfo=tz)
    elif args.days:
        start = now - timedelta(days=args.days)
    else:
        start = last or now - timedelta(days=cfg.interval_days)

    only = parse_ids(args.channels) if args.channels else set(cfg.include_ids)
    discord = Discord(cfg.discord_token)
    got = collect(discord, cfg, start, now, only=only)
    period = period_label(start, now)
    stamp = f"EP-{start:%Y-%m-%d}-to-{now:%Y-%m-%d}"

    # One file per channel; a forum's posts (and a channel's threads) go in that forum's / channel's file.
    by_label: dict[str, list[Msg]] = {}
    for m in got.msgs:
        by_label.setdefault(m.channel, []).append(m)
    groups: dict[str, list[str]] = {}
    for label in got.group:
        if label in by_label:
            groups.setdefault(got.group[label], []).append(label)
    empty = [l for l, g in got.group.items() if l == g and l not in by_label and l not in got.skipped]

    files: list[tuple[str, bytes]] = []
    for group, labels in groups.items():
        n = sum(len(by_label[l]) for l in labels)
        header = (f"# Empires Pierce export: {group}\n"
                  f"# {period} ({start:%Y-%m-%d %H:%M} to {now:%Y-%m-%d %H:%M} US Eastern)\n"
                  f"# {n:,} messages\n")
        if labels == [group]:  # a plain channel: messages straight through (same format as DiscordKit)
            files += split_parts(f"{stamp}-{safe_name(group)}", header + "\n", [fmt(m) for m in by_label[group]])
        else:
            header += "".join(f"#   {len(by_label[l]):>6}  {l}\n" for l in labels) + "\n"
            chunks = [f"\n===== {l} ({len(by_label[l])} messages) =====\n\n" + "".join(fmt(m) for m in by_label[l])
                      for l in labels]
            files += split_parts(f"{stamp}-{safe_name(group)}", header, chunks)

    folder = ROOT / "exports" / stamp
    folder.mkdir(parents=True, exist_ok=True)
    for name, data in files:
        (folder / name).write_bytes(data)

    notes = []
    if empty:
        notes.append("No messages in this period: " + ", ".join(empty))
    if got.not_found:
        notes.append("Not found (check the ID, or the bot can't see it): " + ", ".join(got.not_found))
    if got.skipped:
        notes.append("Not readable by the bot: " + ", ".join(sorted(set(got.skipped))))
    print(f"{len(got.msgs):,} messages → {len(files)} file(s) in {folder}")
    for n in notes:
        print(n)

    if cfg.export_channel and not args.no_post:
        what = "selected channels" if only else "all channels"
        text = f"📦 **EP export, {period}** ({what}): {len(got.msgs):,} messages in {len(files)} file(s)."
        if notes:
            text += "\n" + "\n".join(notes)[:1500]
        if not files:
            discord.post_text(cfg.export_channel, text)
        for i in range(0, len(files), 10):
            discord.post_files(cfg.export_channel, text if i == 0 else "(continued)", files[i:i + 10])
        print("Posted to Discord.")

    if not custom:
        STATE.parent.mkdir(exist_ok=True)
        STATE.write_text(json.dumps({"last_export": now.isoformat()}, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
