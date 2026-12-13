# EP exporter

Saves the Empires Pierce Discord as TXT files, ready to drop into a Claude chat. It uses a real Discord bot (a bot token, not your account), so there's no self-bot risk.

You pick the channels; it makes **one TXT per channel**:
- A plain channel's file has its messages in order, in the same format as the old DiscordKit exports. So the analytics playbook scripts work unchanged on the #server-game-chat file.
- A forum's file holds all its active posts, each in its own `=====` section with its tags. A channel's threads go in that channel's file the same way.
- Naming a **category** exports every channel in it, one file each.
- The top of each file says the period and message counts. The Discord post lists anything it couldn't find, couldn't read, or that had no messages.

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

python -m exporter --channels "1316837993126035568, 1195561201170665522" --days 5
open exports              # shows the files in Finder
```

Other options:
```bash
python -m exporter --days 7       # the channels in config.json "channels" (or everything if that's empty)
python -m exporter --since 2026-11-20
python -m exporter --no-post      # don't post to Discord, just save the files
```
`--days` and `--since` don't move the "last export" marker, so the next plain `python -m exporter` still picks up where the last one ended.

## Running it from GitHub (no Mac needed, works from your phone's browser)
1. Open the repo → **Actions** → **EP export** → **Run workflow**.
2. **channels**: paste the IDs, separated by commas, for example `1316837993126035568, 1195561201170665522`. Leave it blank to use the `channels` list in config.json. If that list is empty too, it exports every channel minus `exclude_ids`.
3. **days** (default 5) or **since** (a start date like `2026-12-01`).
4. Click **Run workflow**. About a minute later the files are posted in your export channel.

When you list channels, you get exactly those, even ones in `exclude_ids`. The exclude list only applies when exporting everything.

To skip pasting the same IDs every time, put them in `"channels"` in config.json (with notes after `#` if you like), for example `["1316837993126035568 # game chat", "1195561201170665522 # another channel"]`.

The automatic every-5-days export is turned off. The workflow file says how to turn it back on.

## Using the files with Claude
Attach the two TXT files to a chat in the Empires Pierce project. Attaching handles big files better than pasting, and in the project, Claude also has the context brief, analytics playbook and post-mortems for background.
