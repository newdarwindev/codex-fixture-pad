---
name: fixture-pad
description: Look up a gamepad button sequence or fixture shortcut for Stean Deck using its published JSON map.
---

Use the local `/opt/stean/guide/fixtures.json` map or a map supplied by the user.
Run `python3 -B scripts/pad.py /opt/stean/guide/fixtures.json 'ZA'` relative to this skill.
Replace ZA with the requested sequence. Pass an empty sequence for the first choices.
For a reverse lookup, pass a quoted fixture prompt such as `'.game list'` instead.

Display the resulting prompt and button names. L and R only select keyboard focus.
Start clears the sequence. The Workbench adapter handles physical presses in the
focused Codex pane. Never run the returned strings as shell commands or forward
them to a different pane.
