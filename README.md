# Squad Chatter 4.3.6

Give your XI Forever Offline squad a voice, talk to guests and follow your story as you travel. The new Windows app runs the bridge between Ashita and your local model. You can also play written scenes without a model.

**Playing on Forever 0.4.27 or later?** Open **Mods → Add from GitHub** and enter `35MillInteractive/squad-chatter`. Then [turn on the add-on and start the bridge](#install-from-the-mods-page). For a standalone install, use the [release zip](https://github.com/35MillInteractive/squad-chatter/releases/latest).

## Squad Chatter 4.3.6

- **Checked with Forever v0.5.10.** It also finds a running bridge more reliably on Windows.

## Squad Chatter 4.3.5

- **Linkshell chat stays in the linkshell.** Your squad no longer hears or answers what is said in a real linkshell. Party and say work as before.
- **PLAY starts Squad Chatter on Windows.** When Ashita loads or reloads the enabled add-on, the app starts minimized without music. An open app stays open and starts its bridge only if stopped. A separate bridge stays in control. Stopping the bridge lasts until the next load.
- For manual control, restore the app from the taskbar and clear **Open app and start bridge on PLAY**. The separate manual startup checkbox still applies. Python is required. Check the app for missing prerequisites. Linux and Wine keep manual startup.

- **Your squad's own words at the Mog Tent stations.** With [Mog Tent](https://github.com/35MillInteractive/mog-tent) 0.2.15 or newer, mates who work a station greet you and send you off in their own voice, drawn from their personality, their background and your story.
- Prices and items always come from the tent, and station lines never become part of your story. Without AI, the tent uses lines of its own.

## Squad Chatter 4.3.2

- The Mog Tent's camp points, such as the Hungry Hearth and the Camp Desk, stay out of your story. Using one no longer makes it a guest.

## Squad Chatter 4.3.1

- Works on Forever v0.5 as well as v0.4. Nothing else changed.

## Squad Chatter 4.3.0

- **Camp life in the Mog Tent.** With [Mog Tent](https://github.com/35MillInteractive/mog-tent) 0.2.6 or newer, the Tale Keeper knows which tent you're in, who sits by which station and whether you're sitting, standing or resting.
- `/sit` for lively fireside talk, stand for a slower pace, or `/heal` for one quiet line now and then. Your own story still comes first.
- Mates may react once when everyone settles in, when trouble passes or when it's nearly time to pack up. Trouble, leaving the tent or speaking up drops lines that were still waiting.
- Written camp scenes play in script and mixed modes, so campfire talk works without AI too. See the `camp` trigger in the [scene guide](https://github.com/35MillInteractive/squad-chatter/blob/main/docs/SCENES.md).
- `/sc camp` shows what your squad knows about the tent. `/sc camp on|off` turns camp talk on or off.
- If you don't use Mog Tent, chat stays the same. If Forever's own squad chat is on, camp talk stays quiet.

## Squad Chatter 4.2.8

- **Nearby mob awareness:** the add-on scans living monsters around you (read-only Ashita entity scan, default 35 yalms, nearby_mobs_radius 10-50) and sends the list to the bridge when it changes or every 5 seconds. Prompts get a line such as "Nearby mobs (within 35y): 2x Copper Quadav, 1x Ding Bat" or "Nearby mobs: none visible (safe/clear area)", plus "Just defeated: ...". The list is forgotten on a zone change or after 20 seconds without an update. A new rule tells mates to only mention monsters that are nearby, being fought, or just defeated, and that quest titles such as "Lure of the Wildcat" are not creatures. /sc nearby shows the current list.
- **Squad notebook tallies:** ask a mate in chat, e.g. "Rino, track how many Quadav we kill in your notebook", "keep count of bats we kill", "keep track of how many crystals we find". Kill tallies count up automatically from defeat lines; other tallies change when you talk about them ("add 1 to the crystal count", "mark down 2 more", "that's 4 now", "reset the Quadav count", "stop tracking Quadav"). Tallies are saved in story/tallies.json and shown in the prompt with exact counts, with the speaking mate's own notebook highlighted. Commands: /sc track <label> [mate] [kill|manual], /sc tally <label> [+N|-N|=N], /sc untrack <label>, /sc tallies.
- **Defeat lines now reach the bridge:** defeat lines arrive with a trailing 0x7F marker, so the add-on's "X defeats the Y." match never fired and no defeat events were ever sent. The marker is now stripped, so defeat reactions, linkshell defeat notes and kill tallies work.
- **Smarter skillchain suggestions:** backline mates (WHM, BLM, SMN, BRD, SCH, GEO, or healer/caster/mage roles) are left out of skillchain partner suggestions by default; a sheet can opt in with callouts.skillchain: true. The add-on reads your equipped main-hand weapon (read-only) so chains can be suggested between you and a melee mate. New skillchains settings: include_player (true), exclude_mates ([]), exclude_caster_jobs (true). Commands: /sc sc player on|off, /sc sc exclude <mate> on|off, /sc sc casters on|off, /sc sc weapon player <weapon|auto>.

## Squad Chatter 4.2.6

- **Narration toggle (`/sc narration on|off`)**: Turning `narration.enabled` off now restores the clean plain-speech prompt (no asterisks or action narration), and `/sc narration on|off` persists the setting to `config.json` immediately without a restart.
- **Better backstories & character sheets**: Forever-synced mate sheets are now split into short, clearly labelled sections (`PERSONALITY`, `QUIRK`, `GOAL`, `FEAR`, `BACKSTORY`, `HOOKS`, `RELATIONSHIPS`), `{player}` placeholders are filled in everywhere, Ollama `num_ctx` defaults to `8192` so long backstories do not overflow the context window, and the Tale Keeper now samples a mate's own hooks, backstory, and relationships for idle/zone topics.
- **No more self-answering**: Group chains never let the same mate speak twice in a row (even if a middle mate fails to reply), skip the extra back-and-forth when the last mate asked the player a question, and trim self-Q&A or stray second-speaker lines inside a single reply.
- **Cleanups**: Stripped FFXI colour/control codes from incoming squad speaker names and lines, cleaned LLM boilerplate out of auto-recaps (`recap_auto.md`), and updated the starter `kade.json` example to `WAR/MNK` (warrior training toward paladin).

## Squad Chatter 4.2.0

- On Windows, open **Updates → Check for updates** to see the next stable release and its notes. Close Forever, the game and servers before using **Install and restart**. Squad Chatter saves the bridge state, checks the download, then reopens. A launcher installation stays managed by Forever. Manual installs keep their files in place.
- Coming from 4.1? Use **Mods → Check for mod updates** in Forever this time, or install the release ZIP if you installed by hand. The new Updates tab is available from 4.2 onward.
- Actions appear on separate lines, each starting with the actor’s name. Use `/sc colors` to preview the chat colours and adjust `narration.you_mode` and `narration.other_mode` as needed.
- Altonis supplies its own guests and story pack. Vanilla Forever stays independent.
- Linux players can start the bridge with `sh squadchatter/start_bridge.sh` from the unpacked release. The desktop app requires Windows.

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

Squad Chatter uses **`llama3.2:3b`** so you can keep a small local model alongside Forever's own chat.

No account is needed. After setup you can play offline. Squad Chatter reads Forever's squad files and keeps your edits separately in `squad/overlay/`. It works with vanilla Forever. The Kingdom of Altonis pack activates only when Altonis is detected. Relic and mythic callouts stay opt-in on each sheet's `ws` list.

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

- XI Forever Offline with Ashita v4. The **Mods** page requires launcher 0.4.27 or later.
- Windows x64 with .NET Framework 4.8 for the app, and Python 3.8 or later for the bridge.
- For **AI** or **Mixed**, install [Ollama](https://ollama.com/download) and download `llama3.2:3b` once. The app can download the model. **Written** works without Ollama.

## Install from the Mods page

1. Close the game and stop its servers. Close any existing Squad Chatter app or bridge window.
2. In the Forever launcher, choose **Mods → Add from GitHub**. Paste `35MillInteractive/squad-chatter` and confirm. The launcher checks the zip against the release checksum.
3. On the **Addons** page, switch on **squadchatter**. This lets Ashita load the add-on when you play. If you have already started the game, `/addon load squadchatter` loads it for this session.
4. Press **PLAY**. On Windows the enabled add-on opens Squad Chatter minimized and starts the bridge. Check the connection in game with `/sc status`.

To update, stop the bridge and the game servers first. Choose **Check for mod updates** on the Mods page, then choose the available update. If Forever has replaced the add-on files, use **Reapply**.

To uninstall, choose **Turn off** before **Remove from list**. Turning it off restores previous program files, if any, and keeps your `config.json`, squad, story and linkshell. Removing the list entry alone leaves the files in place. On a first upgrade from a manual install, the installer backs up the add-on folder. When new settings are needed, it saves a dated copy of your config and fills in missing keys.

## Standalone Windows installer

1. Download **SquadChatter-v4.3.6.zip** from [Releases](https://github.com/35MillInteractive/squad-chatter/releases/tag/v4.3.6) and extract it. The release zip includes the compiled app.
2. Close the game, Ashita, xiloader and any Squad Chatter app or bridge window. Double-click **`Install-SquadChatter.bat`**.
3. Confirm your Forever folder. The installer copies the add-on, preserves your existing sheets and story, adds `/addon load squadchatter` to `Ashita\scripts\xiforever.txt` and creates a **SquadChatter Bridge** desktop shortcut. It can help you install Python and Ollama and pull the model.
4. Press **PLAY** with the add-on enabled. Use the shortcut for manual control. Use **`Uninstall-SquadChatter.bat`** to remove a standalone installation.

## The Squad Chatter app

The checklist tells you what is ready. Choose **Check again** after fixing a warning.

| Check | What it means |
| --- | --- |
| Add-on | The app looks for the add-on folder and its startup line. If it is off, enable **squadchatter** under **Addons**. |
| Python | The bridge needs Python 3.8 or later. If the check fails, install Python and reopen the app. |
| Ollama | The local AI service is reachable. Start Ollama if you want AI lines. |
| Model | If `llama3.2:3b` is missing, choose **Download** and follow progress in **Bridge log**. |
| Party chat | **Full Squad Chatter** means Squad Chatter handles party replies. **Extras only** means Forever handles them. Both are valid. |
| Content packs | Each pack shows whether it is active and why. No Altonis pack is expected on vanilla Forever. |

**Mixed** plays written scenes when they trigger and uses AI between scenes. **AI** lets the local model write the dialogue. **Written** uses scripted scenes and written lines without a model. Switching modes restarts a running bridge.

**Start the bridge** connects the app to the add-on. You can have it start whenever the app opens. **Stop the bridge** lets it save memory and story before exiting. Run one bridge at a time, either the app or `start_bridge.bat`.

**Conversation** shows chat from the bridge. **Bridge log** shows the raw messages. **Hide checklist** gives the conversation the full width. The folded button shows how many checks need attention. Use **Show checklist** to expand it. **Play/Pause** and the volume slider control the looping theme. The app remembers the panel, music and start preferences.

The bridge also checks `Ashita/squadchatter-packs/` for packs from other mods. If two packs have the same ID, the higher version wins. A pack requiring a newer Squad Chatter is skipped and listed in `/sc status`.

## Copy the files by hand

1. Copy the `squadchatter` folder into Ashita's `addons` folder (the one that contains `fps`, `logs`, `timestamp`, and the rest).
2. For AI or Mixed mode, run `ollama pull llama3.2:3b` once.
3. Double-click `squadchatter\start_bridge.bat` and leave that window open while you play.
4. In game: `/addon load squadchatter`
   To load it every time, add that same line to `Ashita\scripts\xiforever.txt`.
5. In party chat, say hello. With Forever's squad chat on, Forever's mates answer. `/sc say` is for when that switch is off. `/sc ls list` and `/sc story` are the extras.

Upgrading by hand: close the bridge and unload the addon, replace the `.lua` and `.py` files and `data\`, and **keep** your `config.json`, `squad\*.json`, `story\`, and `linkshell\members\`. New config keys are optional; missing ones use the defaults in the bridge.

## First run

1. Look for **Listening** in the app. If you prefer the console, open `start_bridge.bat` instead.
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
- **After a Forever update** Ashita may be replaced. Use **Reapply** in Mods, or rerun your standalone installer. Your sheets and story stay in that folder.
- The bridge window prints everything it does. It is safe to delete `bridge\*.jsonl` and `bridge\*.txt` while the bridge is closed.

## For Forever

Hurami: the layout, the file bridge, the packets, and where this could sit inside Forever are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). The Tale Keeper (`talekeeper.py`) does not touch the game. It only decides topic and who answers.

## Credits

Created by **35 Mill Interactive**.

Built for **FFXI Forever** by **Hurami**. Squad mates, the client, and the launcher squad files belong to that project. Squad Chatter reads them and does not write them.

Ollama and the model weights are their own projects. This repo does not ship a model.

**Music** — 35 Mill Interactive made “Mog Tent by the Campfire” for Squad Chatter. The song ships with the app and remains the property of 35 Mill Interactive. The MIT license excludes the song. Please ask before using it elsewhere. See the [music credit](squadchatter/music/README.txt).

## License

The code is licensed under [MIT](LICENSE). See the license for the copyright notice.

Altonis supplies its own pack. Install it through the Mods page to add Port Altonis and its guests.

## Linux

Use a native Linux installation of Python 3 and Ollama. Start Ollama and check that the model is available with `ollama list`. If you need to install it, run `ollama pull llama3.2:3b`.

The Mods page's Open button cannot launch the Windows Squad Chatter app on Linux. To run the bridge, open a terminal in the mod directory and enter

```sh
sh squadchatter/start_bridge.sh
```

Leave the terminal open while playing. Press Ctrl+C there to stop the bridge. The script starts the bridge only. The Windows app is still Windows-only.

The Linux launcher and Steam Deck setup still need testing with Squad Chatter. Forever disables its own AI chat on Steam Deck. Check memory and game performance before using a local model there.

## Narration

A party member or guest can mix dialogue and an action in one reply.
Actions appear on their own lines in the order they happened. Use
`/sc colors` to preview local colours. In `config.json`, set
`narration.you_mode` for your actions (default 7) and
`narration.other_mode` for others (default 121). Run `/sc reload`.
Set `narration.enabled` to false to hide actions. The default
`max_per_reply` is one action. Two people acting in the same beat get
one line each. Scripts accept `act: Lio nods.` alongside existing
`narrate:` lines. Member sheets can specify `pronouns`, e.g. `she/her`.
