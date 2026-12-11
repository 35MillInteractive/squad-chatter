# Squad Chatter

Your FFXI Forever squad talks back.

Squad Chatter is an [Ashita v4](https://github.com/AshitaXI/Ashita) addon plus a small Python bridge. Summoned squad mates chat in your party log, using a **local Ollama model**, **scenes you write**, or **both**. There are no accounts. After the model is on your PC, nothing about a conversation leaves the machine.

It is built for **XI Forever Offline**, the offline single-player 75-cap FFXI kit by Hurami, and it is vanilla-Forever compatible. The Kingdom of Altonis pack stays unloaded until that mod is actually there.

Created by **Eric Tapia / 35 Mill Interactive**.

![A party conversation in Selbina. The player says hello, and Rinonana and Kade answer one after the other.](docs/images/party-conversation.png)

*Party chat. One hello to the group, then a short chain: Rinonana answers, and Kade follows.*

![The /sc story command, showing story focus: your own story, the mission and quest log, and the zone Selbina.](docs/images/story-focus.png)

*`/sc story`. The Tale Keeper says what it is allowed to talk about: your notes, the mission log, then the zone.*

## What you need

- **XI Forever Offline** with **Ashita v4**
- **Python 3.8 or newer** (the bridge uses only the Python standard library)
- **Ollama**, with a model pulled. The default is `llama3.2:3b`. Script-only mode does not need Ollama.

## Quick install (Windows)

1. Download the latest release zip, or clone this repository.
2. Double-click **`Install-SquadChatter.bat`**.
3. Leave the window open and read it. It finds `C:\XIForeverOffline\XI Forever Offline` (or asks you), copies the addon, and keeps your sheets and story if you already had a copy.
4. If it offers Python or Ollama, say yes unless you already have them. It will pull `llama3.2:3b` when that model is missing.
5. Double-click the desktop shortcut **SquadChatter Bridge** and leave that window open while you play.

Close the game and the bridge before you run the installer. If `pol.exe`, xiloader, Ashita, FFXI, or the bridge is running, the installer stops and asks you to close them.

`install.bat` runs the same installer. `Uninstall-SquadChatter.bat` moves the addon aside (it does not throw your files away), takes the load line out of Ashita's startup script, and removes the desktop shortcut.

## Try it

In game:

```
/addon load squadchatter
/sc say hello everyone
/sc who
/sc story
```

You can also just talk in party chat. With one squad mate summoned, that mate answers even if you do not say their name. With two or more, words like "everyone" or "y'all" start a short reply chain.

If the bridge window is closed, `/sc status` tells you.

## What it does

- **Three modes.** `/sc mode ai` lets the local model write the lines. `/sc mode script` uses only your scenes. `/sc mode mixed` (the default) plays scenes when they trigger and lets the model fill the gaps.
- **Tale Keeper.** Ambient topics come from your own story first, then the mission or quest you are actually on, then the zone (weather and time of day when the client reports them), then a mate's interests. It does not talk about missions you have not reached.
- **Presence.** Only summoned mates speak. Anyone left at home can be mentioned. They are never spoken to, and they never answer.
- **Memory.** What you say and do is remembered. Idle banter between mates fades. Details are in [docs/CONFIG.md](docs/CONFIG.md).
- **Scenes.** Plain-text scripts in `squadchatter/story/scripts`. Syntax: [docs/SCENES.md](docs/SCENES.md).
- **Talkativeness and interests.** Per mate, saved on their sheet. Silent mates speak only when you use their name.
- **Styles.** `fantasy`, `mmo`, or `mixed`, for everyone or for one mate.
- **Guest NPCs.** An NPC you talk to can join the conversation until you walk away.
- **Emotes.** `/wave`, `/bow`, `/em`, and the rest get an answer from the mate you aimed them at.
- **Skillchain callouts.** Text-only tips (no model) for TP, weapon skills, chains, and bursts. `/sc sc normal` is the default.
- **Linkshell.** A quiet second channel of recruited characters. It never talks while you are fighting.
- **Forever sync.** Reads XI Forever's squad personalities, greetings, and jobs read-only, and keeps your extra tweaks in `squad/overlay`. If Forever's own AI chat is on, Squad Chatter holds its idle lines back so two systems are not both talking.
- **Content packs.** `packs/altonis` loads only when the Kingdom of Altonis mod is detected, or when you set `"altonis": "on"`.

Every command is listed in [docs/COMMANDS.md](docs/COMMANDS.md).

## Manual install

Use this if you would rather copy the folder yourself.

1. Copy the **`squadchatter`** folder into Ashita's `addons` folder (the one that contains `fps`, `logs`, and so on). Under the usual install that is:

   `C:\XIForeverOffline\XI Forever Offline\Ashita\addons\squadchatter`

2. Once, in a terminal: `ollama pull llama3.2:3b`
3. Double-click `squadchatter\start_bridge.bat`. Leave the window open.
4. Add this line to `Ashita\scripts\xiforever.txt` if it is not already there:

   ```
   /addon load squadchatter
   ```

5. Start the game, or type `/addon load squadchatter`.

On a later upgrade, replace the `.lua` and `.py` files and the `data` folder. Keep your `config.json`, `squad\*.json`, `story\`, and `linkshell\members`. The installer does that merge for you, and it keeps a timestamped backup of the old folder.

`kade.json` is an example squad mate (a quiet Galka monk). `slot2_template.json` through `slot6_template.json` are turned off until you set the real name, fill in the sheet, set `"enabled": true`, and type `/sc reload`. Forever sync can also fill sheets from the launcher's squad data.

## Troubleshooting

- **Nothing happens.** `/sc status`. "No answer from the bridge" means `start_bridge.bat` is not running. `/addon list` shows whether the addon loaded.
- **Ollama is not reachable.** Start Ollama (the tray icon, or `ollama serve`). Or use `/sc mode script`, which needs no model.
- **Model missing.** Run the `ollama pull ...` line the bridge prints, or set `ollama.model` in `config.json` to a model `ollama list` already shows.
- **A mate never answers party chat.** Chat mode numbers differ on some clients. `/sc debug`, say a party line, `/sc debug` again. The last 20 lines print with their mode numbers. The table is at the top of `squadchatter.lua`.
- **Replies are slow.** Use a smaller model, or lower `ollama.num_predict` (120 is the default, so lines can finish a sentence).
- **Too chatty or too quiet.** `/sc chance 20`, or `/sc talk <name> quiet`.
- **Two squads talking at once.** That is Forever's own AI chat plus Squad Chatter. Leave `forever_sync.respect_native_ai_chat` on (the default) so idle lines wait.
- **After a Forever update** Ashita is sometimes replaced. Run the installer again. It will not wipe your sheets or your story.
- **Safe to delete.** `bridge\*.jsonl` and `bridge\*.txt` are only the live pipe between the addon and the bridge.

The bridge window prints what it is doing. That log is the fastest way to see why a line was skipped.

## For Hurami

[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) is the handoff: how the addon, the file bridge, the Python process, and Ollama fit together; which packets are observed; how presence, memory, Forever sync, the linkshell, and content packs work; and where a native Forever integration could take over. Squad Chatter should keep the credit to Eric Tapia / 35 Mill Interactive if it ships inside Forever.

## Docs

| | |
|---|---|
| [docs/COMMANDS.md](docs/COMMANDS.md) | Every `/sc` command, checked against the addon and the bridge |
| [docs/CONFIG.md](docs/CONFIG.md) | `config.json` |
| [docs/SCENES.md](docs/SCENES.md) | Scene script syntax |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Integration notes and a short roadmap |
| [CHANGELOG.md](CHANGELOG.md) | v3.4.0 release notes and the v0.3.x history |

## Credits

Squad Chatter was created by **Eric Tapia / 35 Mill Interactive**.

It was built for **FFXI Forever** by **Hurami**. Forever's squad data is read, never written. Altonis content is a separate pack and stays off on a vanilla install.

## License

[MIT](LICENSE). Copyright 2026 Eric Tapia / 35 Mill Interactive.
