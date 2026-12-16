# Codex Fixture Pad

A tiny Python 3 lookup skill for [Stean Deck](https://github.com/newdarwindev/stean-deck-platform).
It reads the same [JSON map](https://newdarwindev.github.io/stean-deck-platform/fixtures.json)
as the [button guide](https://newdarwindev.github.io/stean-deck-platform/).
The plugin has no dependencies, background process or network access.

### Install

Download the [released marketplace](https://github.com/newdarwindev/codex-fixture-pad/releases/latest/download/codex-fixture-pad-plugin.tar.gz)
and verify its SHA-256 against the release before unpacking. In its parent directory run

```sh
tar -xzf codex-fixture-pad-plugin.tar.gz
codex plugin marketplace add "$PWD/codex-fixture-pad"
codex plugin add codex-fixture-pad@codex-fixture-pad
codex plugin list --json
```

Stean installs and verifies the pinned package on each Kali guest. Its Workbench handles
device access and focus. L or R selects the pane. Press one button at a time and use
Start to cancel. For instance, Z then A selects `..`. An idle Codex composer is required.
A shell, an approval dialog or an unfinished draft will stay untouched.

### Standalone lookup

Run from the unpacked directory. The argument can be a sequence, a prefix, an empty
string for the root menu, or a quoted fixture for reverse lookup.

```sh
python3 -B skills/fixture-pad/scripts/pad.py /opt/stean/guide/fixtures.json ZA
python3 -B skills/fixture-pad/scripts/pad.py /opt/stean/guide/fixtures.json '.game list'
```

The v1 JSON format is `{"version":1,"bindings":{"ZA":"..","ZB":".. all"},"hints":{"Z":"Guide"}}`.
Each sequence uses A, B, X, Y, ↑, →, ↓, ← or Z. A completed sequence cannot be a prefix of
another. Hints are optional. Treat results as text for the Codex composer only.

Run `python3 -B -m unittest discover -s tests` in the source checkout to test the map reader.
