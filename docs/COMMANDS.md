# Commands

The addon registers `/sc` and `/squadchatter`. They are the same command. Anything that is not a Squad Chatter command is left alone.

Most commands are carried out by `squadchatter_bridge.py`. The addon itself only handles a few, then forwards the rest. The bridge has to be running (`start_bridge.bat`). If it is not, `/sc status` says so after about four seconds.

`/sc help` (or `/sc` with nothing after it) prints the short list from the addon. This page is the full list, taken from `squadchatter.lua`, `squadchatter_bridge.py`, `sc_engine.py`, and `ls_engine.py`.

## Talking

| Command | What it does |
|---|---|
| `/sc say <text>` | You speak to the whole squad. The addon also prints `You (to the squad): ...`. Silent mates do not answer. |
| Party chat or `/say` | You do not need a command. A line that contains a mate's name or alias is said to that mate. See [Talking without a command](#talking-without-a-command). |
| `/sc who` | Lists every enabled sheet: race, job, role, mood, talkativeness, and interests. |
| `/sc chance <0-100>` | Sets the ambient chatter rate for a mate whose talkativeness is 50, and saves it to `config.json`. |
| `/sc recap` | Prints "Previously on..." (your `story\recap.md`, plus auto-summaries) and the latest canon notes. |
| `/sc recap update` | Writes a fresh summary first, then prints the recap. |
| `/sc note <text>` | Appends a canon note to `story\notes.md`. The squad will not contradict it. |

Lines that start with `!` or `/` (including Forever's own `!squad ...` lines) are **not** treated as something you said to the squad.

## Your story

| Command | What it does |
|---|---|
| `/sc story` | Prints the Tale Keeper's focus, in priority order: your own story, the mission/quest log, the zone, and the last topic it chose. |
| `/sc story add <text>` | Appends a dated line to `story\player_story.md` and treats it as canon. You can also edit that file by hand. Lines starting with `#` are ignored. |

## Mates

Talkativeness is 0–100. Preset words: `silent` and `mute` = 0, `quiet` = 25, `normal` = 50, `chatty` and `talkative` = 80. A mate at 0 answers only when addressed by name.

| Command | What it does |
|---|---|
| `/sc talk <name> <0-100\|silent\|quiet\|normal\|chatty\|mute\|talkative>` | Sets that mate's talkativeness and saves the sheet. |
| `/sc mood <name> <silent\|quiet\|normal\|chatty>` | Same scale, preset words. `mute` and `talkative` are accepted too (`mute` is silent, `talkative` is chatty). |
| `/sc interest <name>` | Lists that mate's interests and weights. |
| `/sc interest <name> "<topic>" <0-1> [kw1,kw2]` | Sets or adds an interest. Keywords are comma-separated. Quotes matter when the topic has spaces. Saved to the sheet. |
| `/sc enable <name>` | Turns a sheet on and saves it. |
| `/sc disable <name>` | Turns a sheet off and saves it. An unsummoned mate still will not speak. `require_in_party` defaults to true. |

`/sc reload` picks up sheet edits. See [Housekeeping](#housekeeping).

## Mode, style, guests, emotes

| Command | What it does |
|---|---|
| `/sc mode` | Prints the current mode. |
| `/sc mode ai` | The local model writes squad lines. Scene triggers do not auto-play. `/sc play` still runs a scene. |
| `/sc mode script` | No model. Only scenes in `story\scripts` speak, including automatic triggers. Guests do not speak in this mode. |
| `/sc mode mixed` | Scenes auto-play when triggered. The model fills everything else, and stays quiet for a few seconds after a scene. This is the default. |
| `/sc play` | Lists scenes (name, title, triggers, and whether a `once` scene has already played). `/sc scenes` does the same. |
| `/sc play <scene>` | Plays that scene now, in any mode. The name is the `== name` line, with spaces turned into underscores. |
| `/sc style` | Prints the global style, and any mate with their own style. |
| `/sc style <fantasy\|mmo\|mixed>` | Sets the global style and saves `config.json`. |
| `/sc style <name> <fantasy\|mmo\|mixed>` | Sets one mate or one active guest. |
| `/sc style <name> <default\|reset\|global>` | That mate or guest goes back to the global style. |
| `/sc guests` | Lists guests who are in the conversation right now. |
| `/sc guest add <name>` | Brings that NPC in by hand. Fails if guests are off, the name is you or a squad mate, or generic guests are off and the name has no sheet. |
| `/sc guest drop <name>` | Drops an active guest. `remove` works the same way. |
| `/sc emotes` | Prints whether emote reactions are on, the reply style, and the cooldown. |
| `/sc emotes on` | Reactions on. Saved under `emotes` in `config.json`. |
| `/sc emotes off` | Reactions off. |
| `/sc emotes test` | Pretends you waved at your first summoned mate (or at Kade if nobody is summoned) and runs the reaction. |

Styles: `fantasy` is in-character Vana'diel speech. `mmo` is fellow-adventurer banter (pulls, TP, gear) that still stays inside the game world. `mixed` is mostly fantasy with an occasional player-style remark. A scene line is your text; style does not rewrite it.

Emotes the bridge recognizes, from the words the client prints: wave, bow, cheer, clap, laugh, cry, kneel, salute, poke, slap, hurray, no, yes, thank, point, think, doze, angry, sulk, blush, smile, stagger, jump, praise, welcome, farewell, dance, panic, upset, amazed, surprised, fume, shocked, comfort, sigh, grin, joy, stare, doubt, huh, psych. Anything else you do with `/em` is a custom emote. A sheet can override the canned lines with `"emote_replies": {"wave": ["..."]}`. `{player}` in a canned line becomes your character name.

A direct emote at a summoned mate always gets a reaction, with a per-mate cooldown (`emotes.cooldown_seconds`, default 8). In battle the reply is a short canned line. Unsummoned mates do not react.

## Skillchain callouts

`/sc sc` is text only. It does not call Ollama. With no extra word it prints the current status.

| Command | What it does |
|---|---|
| `/sc sc off` | No callouts. |
| `/sc sc minimal` | Skillchain and magic-burst lines only. |
| `/sc sc normal` | Also "TP ready" and opener/closer tips. This is the default. |
| `/sc sc full` | Also every weapon skill and burst reminders. |
| `/sc sc mute <name>` | That mate stops calling. Saved on the sheet as `callouts.enabled: false`. |
| `/sc sc unmute <name>` | Turns that mate's callouts back on. |
| `/sc sc off_for <name>` | Same as `mute`. |
| `/sc sc on_for <name>` | Same as `unmute`. |
| `/sc sc test` | Plays a made-up chain with your mates' real weapon-skill pools when they have them. |
| `/sc sc pool <name>` | Lists the weapon skills Squad Chatter will assume for that name. |
| `/sc sc ws <name>` | Same as `pool`. |
| `/sc sc info <weapon skill>` | One line about that weapon skill (properties, jobs, era). |
| `/sc sc list <category>` | Lists a category. `relic` and `mythic` are the useful ones. `mythic` also includes ergon. Other categories the table knows: `ergon`, `empyrean`, `aeonic`, `joke`, `later_other`, `normal`. An unknown category prints this list. |

Per-mate control also lives on the sheet: `"callouts": {"enabled": true, "tone": "terse", "weapon": "hand_to_hand", "ws": ["Combo", ...]}`. `tone` is `plain`, `terse`, `bright`, or `formal`. If `ws` is empty, the bridge learns skills as it sees them used, then guesses from `weapon`.

Your own weapon skills, so mates can suggest a chain with them, go in `config.json` under `callouts.player_ws`. The Tale Keeper also remembers skills it sees you use.

## Linkshell

`/sc ls` with no extra word prints linkshell status.

If the first word is not one of the commands below, the rest is something you **say** in the linkshell: `/sc ls hello, how's camp?` A sentence whose first word is a command name (`list`, `on`, `recruit`, ...) is parsed as that command. To force a sentence, use `/sc ls say <text>`.

Lines are printed in chat mode `linkshell.chat_mode` (default 14) using `linkshell.format` (default `<Name> text`). The linkshell never speaks while you are in battle, nor for `combat_cooldown_seconds` (default 30) afterwards. A reply you trigger during a fight waits until the fight is over.

| Command | What it does |
|---|---|
| `/sc ls <text>` | You talk in the linkshell. |
| `/sc ls say <text>` | Same, when you need to say a word that looks like a command. |
| `/sc ls on` | Opens the channel. Saved to `config.json`. |
| `/sc ls off` | Silent until you turn it on. |
| `/sc ls mute <minutes>` | Quiet for that many minutes. `0` unmutes. |
| `/sc ls quiet` | Rare unprompted lines. |
| `/sc ls normal` | Occasional lines. This is the default preset. |
| `/sc ls chatty` | More often, and still quieter than the party. |
| `/sc ls list` | Members, archetype, race, job, level, style, mood. |
| `/sc ls status` | Name, on/off, preset, member count, mute, and whether a fight is keeping it silent. |
| `/sc ls name <new name>` | Renames it (up to 24 characters). The default name is `Moogle Brigade`. |
| `/sc ls archetypes` | The archetypes you can recruit. |
| `/sc ls recruit [name] [archetype] [style]` | Recruits someone. With no name, the addon sends your current target. Style is `fantasy`, `mmo`, or `mixed`. |
| `/sc ls set <name> archetype <type>` | Changes a member's archetype and re-applies that template. |
| `/sc ls set <name> style <fantasy\|mmo\|mixed>` | Changes one member's style. |
| `/sc ls talk <name> <0-100\|silent\|quiet\|normal\|chatty>` | Talkativeness for one linkshell member. `mood` is accepted as a synonym. |
| `/sc ls kick <name>` | Removes them from the live roster and writes the sheet to `linkshell\archive\`. Recruiting the same name brings that sheet back. |
| `/sc ls enable <name>` / `/sc ls disable <name>` | On or off, without archiving. |
| `/sc ls reload` | Re-reads member sheets and archetypes. |

Shipped archetypes (the `id` in `linkshell\archetypes\*.json`): `veteran`, `joker`, `minmaxer`, `storyteller`, `newbie`, `leader`.

A recruit name must look like a character name: a letter, then 1–19 more letters, apostrophes, or hyphens.

`linkshell.hook_real_ls` defaults to false. When it is true, a real `/l` line you type is also sent to this linkshell and is not fed to the party squad. Leave it false and use `/sc ls <text>`.

## Housekeeping

| Command | What it does |
|---|---|
| `/sc status` | The addon prints whether capture is on, how many lines it has sent and received, and the bridge folder. The bridge then prints mode, model, whether Ollama answered, enabled mates, content-pack status, and Forever-sync status. |
| `/sc reload` | Re-reads `config.json`, runs Forever sync, reloads squad sheets, linkshell members, guest sheets, and scenes. |
| `/sc on` | The addon captures chat and events again, and the bridge listens. |
| `/sc off` | The addon stops capturing, and the bridge pauses. |
| `/sc debug` | Addon only (not sent to the bridge). Toggles debug. Turning it off prints the last 20 captured lines with their chat mode numbers. |
| `/sc help` | The short list, printed by the addon. |

## Talking without a command

These rules are in the bridge, not extra commands. They apply to party and say lines. They do not apply to lines that start with `!` or `/`.

- **One summoned mate.** A party line that names nobody is said to that mate, and they answer.
- **Follow-up.** If you spoke to a mate in the last `implicit_address.followup_seconds` (default 45), a line with no name goes back to that mate.
- **The whole group.** These words always address everyone who is here, and they beat the follow-up rule and the single-mate rule: y'all, yall, ya'll, you all, all of you, you guys, guys, everyone, everybody, team, party, squad, folks, gang, friends, both of you, you two, you three, you lot, the rest of you, the others, all of us, everyone's. `/sc say` is also a group line.
- **A bare greeting** with two or more mates (`hello`, `good morning`, and similar, with nobody's name) is also a group line, unless you are already in that 45-second follow-up.
- **Group chain.** The Tale Keeper picks who answers (talkativeness, mood, interest; someone you also named goes first; silent mates stay out), in what order. Each later mate can see the earlier replies. Lines are staggered (`group_chain.gap_min_seconds` to `gap_max_seconds`, default 1.5–4). At most one extra back-and-forth (`max_extra_exchanges`, `extra_chance` 35). In battle the chain is shorter: at most two voices, and no extra exchange.
- **A guest's name** in `/say` still goes to that guest when they have a sheet.

Only mates who are in the party list speak. If the addon has not reported a party yet, nobody speaks. Placeholder sheets (`Slot2Name` and the other templates) never speak.

## `!squad` is not a Squad Chatter command

Forever's own chat commands start with `!squad`. Squad Chatter does not implement `!squad sync <name>` or `!squad sync off`. It ignores those lines so they are not answered as party chat.

Which character's squad to read is `forever_sync.character` in `config.json`. `auto` (the default) uses the newest launcher backup. A character name uses that character's folder. Sync runs when the bridge starts, when you `/sc reload`, and about every `poll_seconds` (default 15) if those files changed. Details are in [CONFIG.md](CONFIG.md) and [ARCHITECTURE.md](ARCHITECTURE.md).
