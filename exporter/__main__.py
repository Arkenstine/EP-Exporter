"""EP exporter: save Discord channels as TXT files for analysis in Claude.

  python -m exporter                 everything since the last export (first time: last 5 days)
  python -m exporter --days 7        the last 7 days (doesn't move the "last export" marker)
  python -m exporter --since 2026-12-01
  python -m exporter --no-post       only save files on this computer, don't post to Discord
  python -m exporter --scheduled     for GitHub: only runs if interval_days have passed
"""
from __future__ import annotations

import argparse
import json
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


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Export EP Discord channels to TXT")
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

    discord = Discord(cfg.discord_token)
    got = collect(discord, cfg, start, now)
    period = period_label(start, now)
    game = [m for m in got.msgs if got.game_label and m.channel == got.game_label]
    rest = [m for m in got.msgs if not (got.game_label and m.channel == got.game_label)]

    # Summary that heads both files
    counts = "\n".join(f"  {n:>6}  {label}" for label, n in got.per_channel.items())
    summary = (f"# Empires Pierce Discord export: {period}\n"
               f"# {start:%Y-%m-%d %H:%M} to {now:%Y-%m-%d %H:%M} US Eastern\n"
               f"# {len(got.msgs):,} messages from {len(got.per_channel)} channels, threads and forum posts\n"
               f"# Messages per channel:\n{counts}\n"
               f"# Excluded by config: {', '.join(sorted(set(got.excluded))) or 'none'}\n"
               f"# Not readable by the bot: {', '.join(sorted(set(got.skipped))) or 'none'}\n\n")

    by_label: dict[str, list[Msg]] = {}
    for m in rest:
        by_label.setdefault(m.channel, []).append(m)
    order = [l for l in got.per_channel if l in by_label]
    order = [l for l in order if " › " not in l] + [l for l in order if " › " in l]  # forum posts last
    chunks = []
    for label in order:
        ms = by_label[label]
        chunks.append(f"\n===== {label} ({len(ms)} messages) =====\n\n" + "".join(fmt(m) for m in ms))

    stamp = f"EP-{start:%Y-%m-%d}-to-{now:%Y-%m-%d}"
    files = split_parts(f"{stamp}-discord", summary, chunks)
    if game:
        files += split_parts(f"{stamp}-game-chat", summary.replace("Discord export", "in-game chat export"),
                             [fmt(m) for m in game])

    folder = ROOT / "exports" / stamp
    folder.mkdir(parents=True, exist_ok=True)
    for name, data in files:
        (folder / name).write_bytes(data)
    print(f"{len(got.msgs):,} messages → {len(files)} file(s) in {folder}")

    if cfg.export_channel and not args.no_post:
        text = (f"📦 **EP export, {period}**: {len(got.msgs):,} messages from {len(got.per_channel)} "
                f"channels and posts ({len(game):,} in-game).")
        if got.skipped:
            text += f"\nNot readable by the bot: {', '.join(sorted(set(got.skipped)))[:500]}"
        for i in range(0, len(files), 10):
            discord.post_files(cfg.export_channel, text if i == 0 else "(continued)", files[i:i + 10])
        print("Posted to Discord.")

    if not custom:
        STATE.parent.mkdir(exist_ok=True)
        STATE.write_text(json.dumps({"last_export": now.isoformat()}, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
