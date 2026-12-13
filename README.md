# EP exporter

Saves the Empires Pierce Discord as TXT files, ready to drop into a Claude chat. It uses a real Discord bot (a bot token, not your account), so there's no self-bot risk.

Each export is two files:
- `EP-<start>-to-<end>-discord.txt`: every channel, thread and forum post the bot can read, minus the IDs you exclude. Each channel and forum post gets its own `=====` section, with forum tags. The top of the file lists message counts per channel, what was excluded, and what the bot couldn't read.
- `EP-<start>-to-<end>-game-chat.txt`: the #server-game-chat relay, in the same format as the old DiscordKit exports, so the analytics playbook scripts work on it unchanged.

Files over 8 MB are split into parts so they still fit in a Discord upload.

## Setup (about 15 minutes, on a Mac)

**1. Create the bot**
1. https://discord.com/developers/applications → **New Application** (for example "EP Exporter").
2. **Bot** tab → **Reset Token** → copy it. Same page: turn on **Message Content Intent** and save.
3. **OAuth2 → URL Generator**: tick `bot`, then **View Channels, Read Message History, Send Messages, Attach Files**. Open the URL and add the bot to the server.
4. Private channels need the bot added to them by hand if you want them exported. The file header lists anything it couldn't read.

**2. Fill in config.json**
Discord → Settings → Advanced → **Developer Mode** on, then right-click to **Copy ID**:
- `guild_id`: the server icon
- `game_chat_channel_id`: #server-game-chat
- `exclude_ids`: channels, whole categories, forums or single forum posts to skip (for example tickets). A note after `#` is fine: `"123456 # tickets"`.
- `export_channel`: optional. A private channel where the bot posts the files. Leave it `""` to only save files on your Mac.

**3. Run it**
In Terminal, in this folder:
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
open -e .env              # paste the bot token, save, close

python -m exporter        # everything since the last export (first time: the last 5 days)
open exports              # shows the files in Finder
```

Other periods:
```bash
python -m exporter --days 7
python -m exporter --since 2026-11-20
python -m exporter --no-post      # don't post to Discord, just save the files
```
`--days` and `--since` don't move the "last export" marker, so the next plain `python -m exporter` still picks up where the last one ended.

## Running it from GitHub (no Mac needed)
Repo → **Actions** → **EP export** → **Run workflow**. About a minute later the two files are posted in your export channel. Each run covers everything since the previous run. The first run covers the last 5 days.

The automatic every-5-days export is off; the workflow file says how to turn it back on.

## Using the files with Claude
Attach the two TXT files to a chat in the Empires Pierce project. Attaching handles big files better than pasting, and in the project, Claude also has the context brief, analytics playbook and post-mortems for background.
