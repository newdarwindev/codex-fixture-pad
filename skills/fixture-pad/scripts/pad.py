"""Look up gamepad buttons, without opening devices, starting processes or sending input."""

import json
import re
import sys

BUTTONS = "ABXY↑→↓←Z"


def load(path):
    with open(path, encoding="utf-8") as file:
        data = json.loads(file.read(262145))
    bindings = data["bindings"]
    if data.get("version") != 1 or not isinstance(bindings, dict) or not bindings:
        raise ValueError("Expected a fixture map v1")
    for seq, cmd in bindings.items():
        if (
            not 1 <= len(seq) <= 8
            or any(k not in BUTTONS or seq[:i] in bindings for i, k in enumerate(seq))
            or not re.fullmatch(r"(?:hi|\.[a-z.]+)(?: [A-Za-z0-9_-]+)*", cmd)
            or len(cmd) > 128
        ):
            raise ValueError("Invalid or ambiguous fixture map")
    return data


def lookup(data, seq):
    bindings = data["bindings"]
    if seq.startswith((".", "hi")):
        seq = next((key for key, cmd in bindings.items() if cmd == seq), None)
        if not seq:
            raise ValueError("Unknown fixture")
    if seq in bindings:
        return {"buttons": seq, "prompt": bindings[seq]}
    hints = data.get("hints", {})
    options = {}
    for key in BUTTONS:
        code = seq + key
        if any(row.startswith(code) for row in bindings):
            label = str(bindings.get(code, hints.get(code, "…")))
            options[key] = "".join(c for c in label[:48] if c.isprintable())
    if not options:
        raise ValueError("No match")
    return {"buttons": seq, "next": options}


if __name__ == "__main__":
    try:
        _, path, sequence = sys.argv
        print(json.dumps(lookup(load(path), sequence), ensure_ascii=False))
    except (OSError, KeyError, ValueError, TypeError) as exc:
        sys.exit(str(exc))
