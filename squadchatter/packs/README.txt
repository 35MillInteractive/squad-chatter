Content packs
=============
Each subfolder here is an optional content pack (for now: altonis\). A pack can add guest NPC sheets (guests\),
scenes, world notes and extra weapon skills, and is only loaded when its mod is detected or you force it.

Detection (read-only, nothing is changed on disk):
- The bridge looks for your XI Forever install root (the folder that holds "server" and "Ashita"), starting from the addon's folder.
  You can also set it yourself: config.json  "packs": {"install_root": "C:\\XIForeverOffline\\XI Forever Offline"}
- Each pack.json lists marker files/folders relative to that root. If any exists, the pack is on.
- Fallback while playing: a zone name or an NPC you talk to that matches the pack's runtime words turns it on for that session.

Override per pack in config.json:
  "packs": { "altonis": "auto" }     auto (default) = detect;  "on" = always load;  "off" = never load

/sc status and the bridge startup line show which packs are active and why.
