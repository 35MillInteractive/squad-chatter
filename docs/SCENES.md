# Scene scripts

Scenes are plain text files. The bridge reads every `*.txt` file in `squadchatter/story/scripts` except `README.txt`, plus the scene files of any content pack that is currently on.

`selbina.txt` is a short example that ships with the addon. The Port Altonis scene ships in `packs/altonis` and is loaded only while that pack is active. An old copy of `port_altonis.txt` left in `story/scripts` is also ignored while the Altonis pack is off.

After you edit a scene, type `/sc reload`. `/sc play` lists what was parsed. `/sc play <name>` runs one immediately, in any mode, including `script`.

Lines starting with `#` are comments. Blank lines are ignored.

## A scene

A file can hold more than one scene. A scene starts with a line of equals signs:

```
== arrive_selbina
```

The name is whatever follows `==`, lowercased, with spaces turned into underscores. That is the name `/sc play` expects.

Then header lines, then steps. A header line is `key: value`. These keys are headers, not dialogue:

| Key | Meaning |
|---|---|
| `title:` | Shown in `/sc play`. Defaults to the scene name. |
| `when:` | A trigger. You can write more than one. Any one of them can start the scene. |
| `once:` | `yes`, `true`, `1`, or `y` means the scene plays automatically only the first time. That is remembered in `story/state.json`. `/sc play` still runs it. |
| `chance:` | 0–100. Roll for an automatic play. A trailing `%` is fine. Default 100. |
| `cooldown:` | Seconds before an automatic replay. A trailing `s` is fine. Default 60. |
| `needs:` | Comma-separated mate names. Every one must be enabled and summoned, or the scene will not auto-play. `/sc play` ignores this. |
| `desc:` | Accepted as a header and ignored. |

Anything else shaped like `Name: line` is dialogue. `narrate: text` is narration.

## Triggers

`when:` is `kind` then an argument.

| Kind | Fires when |
|---|---|
| `zone` | You zone into that name. Matching ignores case. A numeric argument matches the zone id (`when: zone 249`). The bridge window prints every zone it sees, name and id. |
| `defeat` | A defeat message contains the argument (case-insensitive). |
| `item` | An obtain message contains the argument. |
| `say` | A chat line contains the argument. |
| `level` | You reach that level. `when: level 21` or `when: level 21+` (the `+` is stripped; it is still an exact level, not "this level or higher"). |
| `start` | No argument. The scene is eligible whenever automatic scenes are checked. `once` and `cooldown` still apply. |

Automatic triggers run only in `script` and `mixed`. They do not run in `ai`. `/sc play` runs a scene in every mode, and it ignores `once`, `cooldown`, `chance`, and `needs`.

An automatic play also has to win the `chance` roll, be off cooldown, and not already be recorded as `once`. `needs` must all be enabled and summoned. The quiet period after a scene stops the model from filling in. It does not cancel another scene whose trigger just fired.

## Steps

In order:

| Line | Effect |
|---|---|
| `Kade: Stay behind me.` | If `Kade` is an enabled, summoned squad mate (name or alias), the line is party chat: `(Kade) Stay behind me.` |
| `Moogli: Kupo!` | A speaker who is not a summoned mate is an NPC line, printed as say: `Moogli : Kupo!` |
| `narrate: Gulls wheel overhead.` | Narration, printed as `~ Gulls wheel overhead. ~` |
| `@wait 2` | Pause that many seconds. One number. If you omit it, the pause is 1 second. |
| `@note some canon fact` | Appends a canon note, the same as `/sc note`. |
| `@set_talkativeness Kade chatty` | Sets that mate's talkativeness. Same words and numbers as `/sc talk`. |
| `@mood Kade quiet` | Same as `@set_talkativeness`. |
| `@add_interest Kade "the sea" 0.7 sea,ship,harbor` | Sets or adds an interest. Weight is 0–1. The last token, if you pass it, is comma-separated keywords. |
| `@set_interest_weight Kade "the sea" 0.9` | Sets the weight of an interest. Keywords stay as they were. |
| `@set_style mmo` | Sets the global style (`fantasy`, `mmo`, or `mixed`) and saves it. |
| `@set_style Kade mmo` | Sets one mate or one active guest. |

Quotes follow normal shell rules, because the bridge splits `@` lines with Python's `shlex`. Use them when a topic has spaces. A bad quote is logged and that line is skipped.

An unknown `@` verb is logged (`unknown scene action`) and skipped. A line the parser cannot read is logged with the file name and line number.

`@wait` is scaled by `delay_scale` in `config.json`. So are the gaps between lines (`scene_line_gap_seconds`, default 2.5). After the last step, `mixed` mode keeps the model quiet for `scene_quiet_seconds` (default 8).

A squad speaker who is not summoned is skipped. The line is not printed. NPC lines still print.

Scene lines are logged at memory weight `w_script_line` (0.8) and count as player-involved. The Tale Keeper also keeps them as the current scene for a few minutes, so later chat can refer to what just happened.

Style does not rewrite scene lines. They are printed as you wrote them.

## What gets saved

- `story/state.json` holds `played_once` (scene names that had `once: yes` and have played) and how far auto-summaries have read. This file is created at runtime. It is not part of a fresh download.
- Talkativeness, interests, and style changes from `@` lines are saved onto the mate's sheet, and a line is appended to `story/nudge_log.md`.

## Example

```
# Comments start with a hash.

== arrive_selbina
title: Salt air
when: zone Selbina
once: yes
needs: Kade
narrate: Gulls wheel over the pier.
Kade: Selbina. Smells like salt and somebody's dinner.
@wait 2
Kade: A ship town. Stay close to me on the docks.
@add_interest Kade "the sea" 0.65 sea,ship,harbor,dock
@note The party reached Selbina.

== moogli_hello
title: A familiar moogle
when: say moogli
once: no
cooldown: 600
needs: Kade
Moogli: Kupo! Did someone call?
@wait 1.5
Kade: Small, loud, and strangely cheerful.
```

`/sc play arrive_selbina` runs the first scene. `/sc play moogli_hello` runs the second. Zoning into Selbina runs the first one automatically, once, if Kade is summoned.
