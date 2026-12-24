# Commands

Squad Chatter 4.0 is an extras pack on top of XI Forever Offline 0.4.22. `/sc` and `/squadchatter` are the same command. The addon swallows the line so the game does not also try to run it.

**While Forever's squad chat is on** (`rates.json` `squad_chat`, or `squad_chat.py` is running, including written-lines mode), these do **not** put a squad mate in party chat: `/sc say`, party-chat replies, emote reactions, skillchain callouts, and a scene line whose speaker is a summoned mate. `/sc say` tells you to talk in party chat instead. Forever answers there. The linkshell, guest NPCs, narration, and `/sc story` still work.

**While that switch is off and the sidecar is not running**, party commands work as they did in 3.4.

Every command below is implemented in `squadchatter/squadchatter.lua` and `squadchatter/squadchatter_bridge.py` (and `ls_engine.py` / `sc_engine.py` for the linkshell and skillchain subcommands).

Typing `/sc` or `/sc help` prints the short list from the addon. Anything the addon does not handle itself is sent to the bridge as `t: "cmd"`.

You do not need a command to talk. A party or say line that names a mate (or one of their aliases) is said to that mate. With exactly one mate summoned, a normal party line is said to that mate. Words such as y'all, everyone, you two, team, and squad address the whole group. The full word list is `is_group_address` in `talekeeper.py`.

Lines that start with `!` or `/` are not squad chat. The bridge logs them as `(command ignored)`. That includes Forever's own `!squad ...` lines. There is no `!squad sync` command in Squad Chatter. Forever sync runs by itself from `forever_sync` in `config.json` (see [CONFIG.md](CONFIG.md)).

## Talking

| Command | What it does |
|---|---|
| `/sc say <text>` | Say `<text>` to the whole squad (a group chain, not one named mate). The addon also prints `You (to the squad): ...`. Empty text prints the usage line. |
| Party / say chat | Not a `/sc` command. Naming a mate addresses them. One summoned mate: they answer even with no name. A greeting, a question, or a group word with two or more mates gets a short chain. |
| `/wave`, `/bow`, `/em ...` | Game emotes, not `/sc` commands. The addon forwards your own emote lines (chat modes 7 and 15) and the bridge answers. See `/sc emotes`. |

## Who is in the squad

| Command | What it does |
|---|---|
| `/sc who` | One line per **enabled** sheet: name, race, job, role, mood word, talkativeness 0-100, and their interests. If nobody is enabled: `No enabled members...` |
| `/sc enable <name>` | Turn a sheet on and save it. |
| `/sc disable <name>` | Turn a sheet off and save it. They stop speaking. |
| `/sc talk <name> <level>` | Set talkativeness and save it. `<level>` is `0-100` or a preset: `silent` or `mute` = 0, `quiet` = 25, `normal` = 50, `chatty` or `talkative` = 80. `0` only answers when you say their name. |
| `/sc mood <name> <preset>` | Same as `/sc talk`, but the usage line asks for `silent`, `quiet`, `normal`, or `chatty`. The bridge also accepts the other preset names (`mute`, `talkative`) because it checks the same preset table. |
| `/sc interest <name>` | List that mate's topics and weights. |
| `/sc interest <name> "<topic>" <0-1> [kw1,kw2]` | Set or add an interest and save the sheet. A number above 1 is treated as a percent (`70` becomes `0.70`). Keywords are one comma-separated token. Quotes matter: the line is split with shell-style quoting. |
| `/sc style` | Show the global talk style, and any mate who has their own. |
| `/sc style <fantasy\|mmo\|mixed>` | Set the global style and save `config.json`. |
| `/sc style <name> <fantasy\|mmo\|mixed>` | Set one mate's or active guest's style and save it. |
| `/sc style <name> <default\|reset\|global>` | Clear that override so they use the global style again. |

Styles: `fantasy` is in-character, `mmo` is fellow-player banter (pulls, TP, gear, camps; `lol` / `gj` sparingly), `mixed` is fantasy with an occasional player-style remark. Scene lines are the text you wrote; style does not rewrite them.

## Tale Keeper

| Command | What it does |
|---|---|
| `/sc mode` | Print the current mode and the usage line. |
| `/sc mode ai` | The local model writes squad dialogue. Saved to `config.json`. |
| `/sc mode script` | No model. Only scenes in `story\scripts` (and active content packs) speak. |
| `/sc mode mixed` | Scenes play when a trigger fires. The model fills everything else. This is the default. |
| `/sc chance <0-100>` | Ambient chatter rate for a mate whose talkativeness is 50. Saved. Out of range is clamped. With no number, prints the usage and the current value. |
| `/sc note <text>` | Append a dated canon line to `story\notes.md`. The squad treats it as story. |
| `/sc recap` | Print "Previously on..." (your `story\recap.md` plus auto-summaries) and the latest notes. |
| `/sc recap update` | Write a fresh auto-summary from the session log first, then show the recap. |
| `/sc play` | List scenes: name, title, triggers, and whether a `once` scene has already played. |
| `/sc scenes` | Same as `/sc play` with no name. |
| `/sc play <scene>` | Play that scene now, ignoring `once`, cooldown, chance, and `needs`. The name is lowercased and spaces become underscores. |
| `/sc story` | Print the current focus, in priority order: your own story (`story\player_story.md` and notes), the current scene beat if one is running, the mission/quest log, the zone, and the last topic the director chose. |
| `/sc story add <text>` | Append a dated line to `story\player_story.md` and treat it as canon. You can also edit that file by hand. |
| `/sc camp` | Show what the squad knows about your Mog Tent: style, seats, how you are resting and roughly how long is left. Needs the Mog Tent mod 0.2.6 or newer. |
| `/sc camp on` / `off` | Turn camp talk on or off. Saved in `config.json`. |

`/sc play <scene>` works in every mode, including `script`.

## Emotes

| Command | What it does |
|---|---|
| `/sc emotes` | Print on/off, reply style, and the per-mate cooldown. |
| `/sc narration on\|off` | Toggle third-person `*action*` narration lines and prompt rules (persisted to `config.json`). |
| `/sc emotes on` | Turn reactions on and save `config.json`. |
| `/sc emotes off` | Turn reactions off and save. |
| `/sc emotes test` | Pretend you waved at the first summoned mate (or at Kade if nobody is summoned) and run the normal reaction. |

A direct emote at a summoned mate always gets a reaction, with an 8 second cooldown per mate (`emotes.cooldown_seconds`). In battle the reply is a short canned line. Unsummoned mates do not react. A sheet can override canned lines with `"emote_replies": {"wave": ["..."]}`.

## Guests

| Command | What it does |
|---|---|
| `/sc guests` | List NPCs currently in the chatter (known vs generic, talkativeness, style, distance if the addon has one). |
| `/sc guest add <name>` | Bring that NPC in by hand. Fails if guests are off, the name is you or a squad mate, or generic guests are off and the name has no sheet. |
| `/sc guest drop <name>` | Dismiss a guest. `remove` is the same as `drop`. |

Talking to an NPC (outgoing packet 0x01A, category 0) or saying their name also brings in a guest, when `guests.enabled` is true. Guests do not speak in `script` mode.

## Skillchain callouts

`/sc sc` with no extra word, or `/sc sc status`, prints the engine status and the usage line. Callouts are template text. They do not call Ollama.

| Command | What it does |
|---|---|
| `/sc sc off` | Silent. Saved to `callouts.verbosity`. |
| `/sc sc minimal` | Skillchain and magic-burst lines only. |
| `/sc sc normal` | Also "TP ready" and opener/closer tips. This is the default. |
| `/sc sc full` | Also every weapon skill and burst reminders. |
| `/sc sc mute <name>` | That mate stops callouts. Saved on their sheet (`callouts.enabled` false). `off_for` is the same. |
| `/sc sc unmute <name>` | Turn that mate's callouts back on. `on_for` is the same. |
| `/sc sc test` | Play a fake chain through the templates (`Engine.simulate`). |
| `/sc sc pool <name>` | List the weapon skills the engine will suggest for that mate. `ws` is the same as `pool`. |
| `/sc sc info <weapon skill>` | Print what the table knows about that weapon skill. |
| `/sc sc list <category>` | List weapon skills in `relic`, `mythic`, `ergon`, `empyrean`, `aeonic`, `joke`, `later_other`, or `normal`. `mythic` also includes `ergon`. An unknown category prints the category names. |

Per-mate fields live on the sheet under `"callouts"`: `enabled`, `tone` (`plain`, `terse`, `bright`, `formal`), `weapon`, and `ws` (a list of names). An empty `ws` list is filled in as the bridge sees them used.

## Linkshell

`/sc ls <text>` says `<text>` in the fake linkshell, **unless** the first word is one of the commands below. A single word that is a command (`on`, `off`, `quiet`, `normal`, `chatty`, `list`, `status`, `help`, `archetypes`, `reload`) is the command. The same word with more text after it is chat: `/sc ls on the docks` is a sentence, not "turn the LS on".

`/sc ls` with nothing after it is `/sc ls status`.

The addon attaches your current target's name when the verb is `ls`, so `/sc ls recruit` with no name can use that target.

| Command | What it does |
|---|---|
| `/sc ls <text>` | You speak in the linkshell. Your line is echoed as `<You> text` in the LS chat mode (default 14). |
| `/sc ls say <text>` | Same as `/sc ls <text>`. |
| `/sc ls on` | Allow LS chatter. Saved. |
| `/sc ls off` | Silence the linkshell. Saved. |
| `/sc ls mute <minutes>` | Mute for that many minutes. `0` unmutes. `mute` without a number is chat, not a command. |
| `/sc ls quiet` | Rarer idle lines. Saved as `linkshell.preset`. |
| `/sc ls normal` | Default rate. |
| `/sc ls chatty` | More often, still quieter than the party. |
| `/sc ls name` | Print the current linkshell name. |
| `/sc ls name <new name>` | Rename it (trimmed to 24 characters) and save. |
| `/sc ls list` | Members: archetype, race, job, level, style, talkativeness. |
| `/sc ls archetypes` | The six templates in `linkshell\archetypes`: `veteran`, `joker`, `minmaxer`, `storyteller`, `newbie`, `leader`. |
| `/sc ls recruit [name] [archetype] [style]` | Add a member. No name: use your current target. No archetype: the least-used one. Style is `fantasy`, `mmo`, or `mixed`. Names are 2-20 letters, with `'` or `-` allowed. You cannot recruit yourself or a squad mate. Recruiting a kicked name with no archetype restores their archived sheet. |
| `/sc ls set <name> archetype <id>` | Replace that member's personality from the archetype. Talkativeness stays. |
| `/sc ls set <name> style <fantasy\|mmo\|mixed>` | Set that member's talk style. |
| `/sc ls talk <name> <level>` | Same level rules as `/sc talk`. `mood` is accepted as an alias of `talk`. |
| `/sc ls kick <name>` | Remove them from the roster and move the sheet to `linkshell\archive\` (it is not deleted). |
| `/sc ls enable <name>` | They may speak. |
| `/sc ls disable <name>` | They stay on the roster and stay quiet. |
| `/sc ls reload` | Re-read member sheets and archetypes. |
| `/sc ls status` | Name, on/off, preset, member count, mute, whether you are in battle, and how many lines have been said. |
| `/sc ls help` | Print the linkshell usage line. |

The linkshell does not speak while you or the party are in battle, nor for `combat_cooldown_seconds` (default 30) afterwards. A reply you trigger during a fight waits.

## Housekeeping

| Command | What it does |
|---|---|
| `/sc status` | The addon prints whether capture is on, how many lines it has sent and received, and the bridge folder. It then waits up to 4 seconds. The bridge replies with mode, model, whether Ollama has answered, enabled members and their talkativeness, the content-pack summary, and the Forever-sync summary. |
| `/sc reload` | Re-read `config.json`, content packs, Forever sync, squad sheets, the linkshell, guest sheets, and scenes. |
| `/sc on` | The addon captures chat and events again, and the bridge listens. |
| `/sc off` | The addon stops capturing. The bridge pauses (it still accepts `cmd`, `hello`, and `unload`). |
| `/sc debug` | Addon only. It is not sent to the bridge. Toggles a capture buffer. Turning it **off** prints the last 20 lines with the chat-mode number of each (`[mode N] ...`). Use this when a line is not recognized. |

An unknown `/sc` word returns `Unknown command '...'`. `/sc help lists them.`

## Scene actions

These are not chat commands. They are lines inside a scene file. Syntax: [SCENES.md](SCENES.md).

`@wait`, `@note`, `@set_talkativeness`, `@mood`, `@add_interest`, `@set_interest_weight`, `@set_style`.

- `/sc sc weapon <name> <weapon|auto>` — set or reset a squad mate's weapon type for skillchain callouts.
- `/sc guest add [name]` — add a guest NPC/bot (with no name, adds your current `<t>` target).
