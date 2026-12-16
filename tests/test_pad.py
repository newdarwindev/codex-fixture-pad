import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "skills/fixture-pad/scripts")
)
import pad


class Pad(unittest.TestCase):
    def read(self, bindings):
        with tempfile.TemporaryDirectory() as root:
            file = Path(root) / "map"
            file.write_text(
                json.dumps(dict(version=1, bindings=bindings, hints={"↑": "Work"}))
            )
            return pad.load(file)

    def test_lookup(self):
        data = self.read({"↑X": "..", "ZA": "hi", "ZB": ".tts music Warm jazz"})
        self.assertEqual(pad.lookup(data, "")["next"]["↑"], "Work")
        self.assertEqual(pad.lookup(data, "Z")["next"]["A"], "hi")
        self.assertEqual(pad.lookup(data, "↑X")["prompt"], "..")
        self.assertEqual(pad.lookup(data, "hi")["buttons"], "ZA")
        self.assertEqual(pad.lookup(data, ".tts music Warm jazz")["buttons"], "ZB")
        for key in ("L", "R", ".. all", "ZZ"):
            with self.assertRaises(ValueError):
                pad.lookup(data, key)

    def test_invalid(self):
        for bad in (
            {},
            {"": "hi"},
            {"A": "hi", "AB": ".."},
            {"LLLL": "hi"},
            {"Z": "!cmd"},
            {"ZA": ".. \r\nBAD"},
            {"A": "hi; echo oops"},
            {"B": ".sh $x"},
            {"X": ".game a" + "z" * 128},
        ):
            with self.assertRaises(ValueError):
                self.read(bad)


if __name__ == "__main__":
    unittest.main()
