# Scene scripts

Scenes are plain text files: `squadchatter/story/scripts/*.txt`, plus scene files shipped by an active content pack (`packs/altonis/port_altonis_scene.txt` is the Altonis example). The parser is `parse_scripts` and `Bridge.run_action` in `squadchatter_bridge.py`.

`readme.txt` in the scripts folder is skipped. A file named `port_altonis.txt` left in `story/scripts` from an older install is treated as the Altonis pack scene and is not loaded while that pack is off.

After you edit a file, type `/sc reload`. `/sc play` lists what was loaded. `/sc play <name>` runs one scene immediately.

`selbina.txt` is a short vanilla example. Read it next to this page.

## File shape

Blank lines and lines whose first character is `#` are comments.

```
== arrive_selbina
title: Salt air
when: zone Selbina
once: yes
chance: 100
cooldown: 300
needs: Kade
narrate: Gulls wheel over the pier.
Kade: Selbina. Smells like salt and somebody's dinner.
@wait 2
@note The party reached Selbina together.
@add_interest Kade "the sea" 0.65 sea,ship,harbor,dock
```

`== scene name` starts a scene. The name is trimmed, lowercased, and spaces become underscores. That is the name `/sc play` looks up.

A line before the first `==` is ignored (the bridge prints an error).

## Header lines

These keys are reserved. They are not spoken.

| Key | Meaning |
|---|---|
| `title:` | Shown in `/sc play`. Defaults to the scene name. |
| `when:` | A trigger. Repeat the line for more triggers. Any one of them can start the scene. |
| `once:` | `yes`, `true`, `1`, or `y` means the scene plays at most once. The name is stored in `story/state.json` under `played_once`. |
| `chance:` | 0-100. A trailing `%` is stripped. Default 100. Rolled only for automatic plays. |
| `cooldown:` | Seconds before an automatic replay. A trailing `s` is stripped. Default 60. |
| `needs:` | Comma-separated names. Each one must match an alias of a mate who is enabled **and summoned**. If not, an automatic play is skipped. |
| `desc:` | Reserved and ignored. It is not shown and not spoken. |

`/sc play <scene>` skips `once`, `cooldown`, `chance`, and `needs`.

## Triggers

`when: <kind> <argument>`

| Kind | Fires when |
|---|---|
| `zone` | You zone in. The argument matches the zone name, case-insensitive, or it is all digits and equals the current zone id (`when: zone 248`). The bridge window prints each zone name and id. |
| `defeat` | A defeat line. The argument is a case-insensitive substring of the mob name. |
| `item` | An obtain line. Substring match, case-insensitive. |
| `say` | Something you said (party, say, `/sc say`). Substring match, case-insensitive. `when: say moogli` matches "is moogli around". |
| `level` | A level-up line. `when: level 20` matches only level 20. A trailing `+` is stripped and then the number must still equal the level exactly. It does not mean "20 or higher". |
| `start` | The bridge receives `hello` from the addon (you zoned in or the bridge restarted) and the mode is `script` or `mixed`. It does not fire in `ai` mode. |
| `camp` | You are at your Mog Tent. Use a moment (`pitched`, `moved`, `all_seated`, `calm`, `last_light`, `packed`, `expired`) or `quiet` for a lull inside. Add a tent style (`windy`) or `sit`, `stand`, `heal` to narrow it: `when: camp quiet sit`. |

Camp scenes may use `{mate}`, `{mate2}` to `{mate5}`, and `{tanner}`, `{geologist}`, `{brewer}`, `{cook}`, `{blacksmith}` for whoever is seated there, plus `{player}` and `{style}`. If a needed seat is empty the scene is skipped. Trouble or leaving the tent stops it.

In `ai` mode, zone / defeat / level / item / say triggers do not play scenes (only `/sc play` and, for `start`, the rule above). In `script` and `mixed`, a matching scene that passes `can_play` runs, and the AI does not also answer that same event.

## Spoken lines

| Line | Result |
|---|---|
| `Kade: text` | If that name or alias is a summoned, enabled mate, the line is party chat: `(Kade) text`. |
| `Kade: text` when Kade is a squad sheet but not summoned | The line is skipped. The bridge logs `scene line skipped`. |
| `Moogli: text` | Any other speaker is an NPC say line: `Moogli : text`. |
| `narrate: text` | Narration. The addon prints `~ text ~` in chat mode 206. |

The name before the colon can be up to 40 characters. Lines the parser cannot read are logged and skipped.

Scene lines are remembered at the script weight (`memory.w_script_line`, default 0.8) and become a current scene beat for the Tale Keeper for a few minutes.

## Actions

A line starting with `@` is an action. The rest is split like a shell command, so quotes work.

| Action | Effect |
|---|---|
| `@wait 2` | Pause the scene for 2 seconds (times `delay_scale`). Missing number means 1 second. |
| `@note some canon fact` | Append a dated note to `story\notes.md`, same as `/sc note`. |
| `@set_talkativeness Kade chatty` | Set that mate's talkativeness and save the sheet. Same presets and 0-100 numbers as `/sc talk`. |
| `@mood Kade quiet` | Same as `@set_talkativeness`. |
| `@add_interest Kade "the sea" 0.7 sea,ship` | Set or add an interest. Weight, then an optional comma-separated keyword list. A weight above 1 is divided by 100. |
| `@set_interest_weight Kade "the sea" 0.9` | Set the weight of a topic. Same weight rule. Does not take a keyword list. |
| `@set_style mmo` | Set the global style (`fantasy`, `mmo`, or `mixed`) and save `config.json`. |
| `@set_style Kade mmo` | Set one mate's or active guest's style. |

Unknown `@` verbs are logged and skipped. A bad quote is logged and that line is skipped.

Between spoken lines the bridge waits `scene_line_gap_seconds` (default 2.5), scaled by `delay_scale`. After the last line, `scene_quiet_seconds` (default 8) keeps the model quiet in `mixed` mode.

## Pack scenes

A pack lists its scene files in `pack.json` (`"scenes": ["port_altonis_scene.txt"]`). They are parsed only while that pack is active. See `packs/README.txt` and [CONFIG.md](CONFIG.md).
