# Squad Chatter 4.0

An optional pack for **XI Forever Offline 0.4.22**. Forever now ships its own squad chat. Squad Chatter can run the whole conversation, or sit beside Forever and add only the pieces Forever does not have. In-game testing found the first way works better.

## Two ways to play

**1. Full Squad Chatter (recommended).** In the Forever launcher, turn off **Squad mates talk** (RULES > AI CHAT). Quit the game first if it is open, then start Forever again, so `squad_chat.py` is not left running. Squad Chatter then handles party replies, chime-ins, emotes, skillchain callouts, and the extras below.

**2. Extras only.** Leave **Squad mates talk** on. Forever keeps party chat, including written-lines mode. Squad Chatter steps aside in party, so you do not hear two answers, and adds only the extras. A leftover `squad_chat.py` still counts as Forever's chat until it exits.

## Extras

When Forever's **Squad mates talk** switch is on (`rates.json` key `squad_chat`, the default), Forever owns party chat. This pack then stays out of that channel: no second answer, no second emote reaction, no skillchain line on top of theirs.

What this pack still adds:

- A quiet **linkshell** (Moogle Brigade). Rarer than party chat, and never during a fight.
- **Guest NPCs** you walk up to (say chat, not party).
- **Scripted scenes.** Narration and NPC lines still play. A scene line that would be a squad mate in party chat is skipped while Forever owns that channel.
- **`/sc story`**, a readout of the quest and mission log from the client's own packets. Forever's tale keeper already knows your **missions** (the server sends them). It does not show this panel, and its story line is missions, not quests.
- **`/sc talk`** saves talkativeness on this pack's overlay. Forever's own chat keeps using the number on the mate's sheet in the launcher.

When `squad_chat` is off **and** `squad_chat.py` is not running, this pack may speak in party again, the way 3.4 did. Forever can still show built-in server lines. `native_squad_ignore` in `config.json` filters those.

The model here stays **`llama3.2:3b`**. Forever's sidecar uses `gemma4:12b` (about 8 GB of video memory). A second large model would fight that one. Linkshell, guest, and scene lines are short, so the small model is the right one.

No accounts. No internet while you play. Squad files are read from Forever and never written back. Your extras stay in `squad/overlay/`. A normal Forever install never sees the Kingdom of Altonis pack. That pack loads only when the Altonis mod is detected. It adds no Altonis weapon skills. Relic and mythic weapon skills stay opt-in on each sheet's `ws` list.

```
Ashita addon (squadchatter.lua)  <-- files in bridge\ -->  Python bridge  <-->  local Ollama
```

## What it looks like

A group hello in party chat lines the mates up:

![Party chat: the player says hey how are yall doing today, and Rinonana and Kade answer in a chain](docs/images/party-chat.png)

`/sc story` shows what the Tale Keeper is allowed to talk about. Your own writing comes first, then the mission you are on, then the zone. It does not talk about missions you have not reached.

![/sc story: own story, Bastok mission log, zone Selbina](docs/images/story-focus.png)

The `!squad` line in the first shot is Forever's own command. Squad Chatter ignores chat that starts with `!` or `/`, so those lines are not treated as something you said to the squad.

## Features

- **Party chat only when Forever's squad chat is off.** Unsummoned mates never speak in party. When Forever's chat is on, Forever's tale keeper is the director (your story, then the current mission, then the zone, then interests, and never a future mission).
- **Three modes:** `ai`, `script` (no model at all), or `mixed` (scenes when they trigger, AI the rest of the time).
- **Tale Keeper.** Topic order is your story, then your current mission or quest, then the zone, then personal interests.
- **Group replies.** "y'all", "everyone", "you two", and a plain hello line up who answers, and later mates hear what was just said.
- **Emotes.** `/wave`, `/bow`, `/em`, and the rest get a short reaction from the mate you aimed at.
- **Skillchain callouts** from templates. No model, so they are instant. Text only.
- **A quiet linkshell** you recruit yourself (`/sc ls`). It never talks during a fight.
- **Guest NPCs** you walk up and talk to.
- **Forever sync.** Reads the launcher's squad files read-only (personality, greetings, jobs, levels) and lays your own edits on top. If Forever's own AI chat is on, Squad Chatter stays quieter so two voices do not talk at once.
- **Content packs.** Altonis (Moogli, Nomadi, Port Altonis) stays out of a vanilla install.

Kade ships as an example sheet. Slot 2 through 6 are blank templates, disabled. A mate only speaks while that name is in your party.

## Requirements

- **XI Forever Offline** with **Ashita v4**
- **Python 3.8+** (the bridge)
- **Ollama**, with a model pulled. The default is `llama3.2:3b`
- **Windows** for the one-click installer. The addon and the bridge themselves are ordinary files

Pulling a model needs a network connection once. After that, play offline.

## Quick install

1. Unzip the release (or clone this repo).
2. Close the game, Ashita, xiloader, and any Squad Chatter bridge window.
3. Double-click **`Install-SquadChatter.bat`**.

The installer finds your XI Forever folder (it starts at `C:\XIForeverOffline\XI Forever Offline`, then searches, then asks you to pick the folder). It copies `squadchatter` into Ashita's `addons` folder, keeps your sheets and story if you already had a copy, adds `/addon load squadchatter` to `Ashita\scripts\xiforever.txt`, and puts a **SquadChatter Bridge** shortcut on the desktop. If Python or Ollama is missing, it offers to install them with winget and pulls `llama3.2:3b` when Ollama is there.

Details of what the script does, and how to remove it, are in the installer itself. `install.bat` runs the same script.

## Manual install

1. Copy the `squadchatter` folder into Ashita's `addons` folder (the one that contains `fps`, `logs`, `timestamp`, and the rest).
2. Once: `ollama pull llama3.2:3b`
3. Double-click `squadchatter\start_bridge.bat` and leave that window open while you play.
4. In game: `/addon load squadchatter`
   To load it every time, add that same line to `Ashita\scripts\xiforever.txt`.
5. In party chat, say hello. With Forever's squad chat on, Forever's mates answer. `/sc say` is for when that switch is off. `/sc ls list` and `/sc story` are the extras.

Upgrading by hand: close the bridge and unload the addon, replace the `.lua` and `.py` files and `data\`, and **keep** your `config.json`, `squad\*.json`, `story\`, and `linkshell\members\`. New config keys are optional; missing ones use the defaults in the bridge.

## First run

1. The bridge window should say the model is OK, or tell you the exact `ollama pull` to run. Script mode does not need Ollama.
2. In game, `/sc status`. You want a line back from the bridge (mode, model, who is summoned). "No answer from the bridge" means the window is not running.
3. Summon a squad mate and, in party chat, try `hey how are yall doing today :)`. If Forever's squad chat is on, those answers are Forever's. `/sc status` should say this pack is not speaking in party.
4. `/sc story` prints the focus: your notes, the mission log, the zone.
5. `/sc who` lists enabled sheets and how talkative each one is.

Commands: [docs/COMMANDS.md](docs/COMMANDS.md). Settings: [docs/CONFIG.md](docs/CONFIG.md). Scenes: [docs/SCENES.md](docs/SCENES.md).

## Troubleshooting

- **Nothing happens.** `/sc status`. Start `start_bridge.bat` (or the desktop shortcut) and leave it open. `/addon list` should include `squadchatter`.
- **Ollama not reachable.** Start Ollama from the tray, or run `ollama serve`. Or `/sc mode script` and use only scenes.
- **Model missing.** Run the `ollama pull` the bridge prints, or set `ollama.model` in `config.json` to a name from `ollama list`.
- **A mate never answers.** They only speak while summoned (`require_in_party` is true). `/sc debug`, say a party line, `/sc debug` again: the addon prints the last lines with their chat-mode numbers. The table is at the top of `squadchatter.lua`.
- **Replies are slow or cut off.** A smaller model, or lower `ollama.num_predict` (120 is the default and is enough for one or two sentences).
- **Too chatty or too quiet.** `/sc chance 20`, or `/sc talk <name> quiet`. `/sc ls` is a separate, quieter channel.
- **Two squads talking at once.** Forever's own AI chat is on. Squad Chatter holds ambient lines in that case. See `forever_sync` in [docs/CONFIG.md](docs/CONFIG.md).
- **After a Forever update** Ashita may be replaced. Run the installer again, or copy the `squadchatter` folder back. Your sheets and story stay in that folder.
- The bridge window prints everything it does. It is safe to delete `bridge\*.jsonl` and `bridge\*.txt` while the bridge is closed.

## For Forever

Hurami: the layout, the file bridge, the packets, and where this could sit inside Forever are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). The Tale Keeper (`talekeeper.py`) does not touch the game. It only decides topic and who answers.

## Credits

Created by **Eric Tapia / 35 Mill Interactive**.

Built for **FFXI Forever** by **Hurami**. Squad mates, the client, and the launcher squad files belong to that project. Squad Chatter reads them and does not write them.

Ollama and the model weights are their own projects. This repo does not ship a model.

## License

[MIT](LICENSE). Copyright 2026 Eric Tapia / 35 Mill Interactive.
