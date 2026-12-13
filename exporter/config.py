from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent


def load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, _, v = line.partition("=")
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


@dataclass
class Config:
    guild_id: str
    game_chat_channel_id: str
    export_channel: str
    exclude_ids: list[str]
    include_ids: list[str]              # export only these (empty = every channel)
    include_private_threads: bool
    relay_author_names: list[str]
    relay_author_ids: list[str]
    interval_days: float
    timezone: ZoneInfo

    @property
    def discord_token(self) -> str:
        return os.environ.get("DISCORD_BOT_TOKEN", "")


def load_config() -> Config:
    load_dotenv(ROOT / ".env")
    d = json.loads((ROOT / "config.json").read_text())
    clean = lambda x: str(x).split("#")[0].strip()
    return Config(
        guild_id=clean(d["guild_id"]),
        game_chat_channel_id=clean(d.get("game_chat_channel_id", "")),
        export_channel=clean(d.get("export_channel", "")),
        exclude_ids=[clean(x) for x in d.get("exclude_ids", []) if clean(x)],
        include_ids=[clean(x) for x in d.get("channels", []) if clean(x)],
        include_private_threads=bool(d.get("include_private_threads", False)),
        relay_author_names=d.get("relay_author_names", ["Empires Pierce Bot"]),
        relay_author_ids=[clean(x) for x in d.get("relay_author_ids", [])],
        interval_days=float(d.get("interval_days", 5)),
        timezone=ZoneInfo(d.get("timezone", "America/New_York")),
    )
