import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fixtures import register

from ag02.classifiers import COHORTS
from ag02.common import MAX_RECORD, canonical, disk_gate, parse, read_rows
from ag02.experiment import intake_file
from ag02.intake import PURPOSE, freeze


class Intake(unittest.TestCase):
    def test_empty_checked_in_snapshot(self):
        raw = json.loads((Path(__file__).parents[1] / "empty.json").read_text())
        m, rows = freeze(raw)
        self.assertFalse(rows)
        self.assertEqual(m["purpose"], PURPOSE)
        self.assertEqual(m["summary"]["missing_cohorts"], list(COHORTS))
        self.assertEqual(m["summary"]["excluded_counts"], {"rejected": 0, "undetermined": 0})
        self.assertIsNone(m["floor"])

    def test_register_separates_synthetic_from_independent(self):
        data = register()
        receipt, rows = freeze(data)
        self.assertEqual(len(rows), 8)
        self.assertEqual(receipt["summary"]["by_cohort"], {"single": 5, "mixed": 1, "unknown": 2})
        self.assertEqual(receipt["summary"]["by_split"], {"validation": 1, "holdout": 7})
        self.assertEqual(receipt["summary"]["planned_repeats"], 1)
        self.assertEqual(receipt["summary"]["qualified_unique"], 0)
        self.assertNotIn(rows[0]["text"], canonical(receipt))
        self.assertEqual(receipt, freeze(copy.deepcopy(data))[0])
        data["purpose"] = PURPOSE
        receipt, rows = freeze(data)
        self.assertFalse(rows)
        self.assertEqual(receipt["summary"]["excluded_counts"]["rejected"], 8)
        data["sources"][0]["kind"] = "licensed"
        self.assertFalse(freeze(data)[1], "test-only references remain ineligible")

    def test_unapproved_sources_and_training_overlap(self):
        for key, value, status in (
            ("kind", "model", "rejected"),
            ("approved", False, "rejected"),
            ("rights", None, "undetermined"),
            ("approved", 1, "undetermined"),
        ):
            with self.subTest(key=key, value=value):
                data = register()
                data["sources"][0][key] = value
                manifest, rows = freeze(data)
                self.assertFalse(rows)
                self.assertEqual(manifest["summary"]["excluded_counts"][status], 8)
        data = register()
        data["training_source_ids"].append("test-only")
        with self.assertRaisesRegex(ValueError, "source overlap"):
            freeze(data)

    def test_review_and_missing_references_are_distinct(self):
        data = register()
        rows = data["cases"]
        rows[0]["decision"] = "reject"
        rows[1]["decision"] = "unknown"
        rows[2]["reference"] = None
        rows[3]["reviewer"] = ""
        rows[4]["reference"]["complete"] = False
        rows[5].pop("revision")
        rows[6]["cohort"] = "single"
        rows[7]["source"] = "missing"
        m, accepted = freeze(data)
        self.assertFalse(accepted)
        self.assertEqual(m["summary"]["excluded_counts"], {"rejected": 2, "undetermined": 6})
        self.assertEqual(m["exclusions"][0]["reason"], "reviewer_rejected")
        self.assertEqual(m["exclusions"][1]["owner_decision"], "unknown")
        self.assertEqual(m["exclusions"][-1]["reason"], "missing_rights_or_source")

    def test_safety_flags_and_text_do_not_leak(self):
        for key, value in (
            ("language", "fr"),
            ("non_sensitive", False),
            ("fictional", 1),
            ("non_operational", None),
            ("text", "name@example.invalid"),
            ("text", "https://example.invalid"),
            ("text", "send this email"),
            ("text", "z" * 513),
            ("text", "\nfragment"),
            ("text", "   "),
            ("text", "012345678910"),
            ("text", "password"),
            ("repeats", ["primary"]),
            ("repeats", ["again", "again"]),
        ):
            data = register()
            data["cases"][0][key] = value
            m, rows = freeze(data)
            self.assertEqual(len(rows), 7, key)
            self.assertEqual(m["exclusions"][0]["status"], "rejected")
            if key == "text":
                self.assertNotIn(value, canonical(m))
        data = register()
        data["cases"][0]["action"] = "extra"
        self.assertEqual(freeze(data)[0]["exclusions"][0]["status"], "undetermined")

    def test_no_first_wins_on_duplicates_or_split_leakage(self):
        for key in ("family", "scenario", "cluster", "id", "text"):
            with self.subTest(key=key):
                data = register()
                first, last = data["cases"][0], data["cases"][-1]
                last[key] = first[key]
                if key == "text":
                    last[key] = first[key].upper() + "!!!"
                m, rows = freeze(data)
                self.assertEqual(len(rows), 6)
                self.assertEqual([item["row"] for item in m["exclusions"]], [0, 7])
                data["cases"].reverse()
                self.assertEqual(rows, freeze(data)[1])

    def test_noise_group_and_held_out_mixtures(self):
        data = register()
        data["cases"][1]["text"] = "shape a on caption A test Synthetic"
        data["cases"][5]["split"] = "validation"
        data["cases"][6]["split"] = "validation"
        data["cases"][3]["variant"] = "held_out_mixture"
        m, remaining = freeze(data)
        self.assertEqual(len(remaining), 3)
        self.assertEqual(m["summary"]["excluded_counts"]["rejected"], 5)

    def test_limits_and_disallowed_registers(self):
        with self.assertRaisesRegex(ValueError, "repeat capacity"):
            freeze(register(), 8)
        with self.assertRaisesRegex(ValueError, "case capacity"):
            freeze(register(), 7)
        for k, v in (("purpose", "training"), ("expected_unique", 4), ("floor", {}), ("version", None)):
            data = register()
            data[k] = v
            with self.assertRaises(ValueError):
                freeze(data)

    def test_bad_json_and_excessive_record(self):
        for item in ('{"x": 1, "x": 2}', '{"x":NaN}', '{"x":Infinity}', '{"x":-Infinity}'):
            with self.assertRaises(ValueError):
                parse(item)
        with tempfile.TemporaryDirectory() as root:
            p = Path(root) / "long"
            p.write_bytes(b" " * (MAX_RECORD + 1))
            with self.assertRaisesRegex(ValueError, "row exceeds"):
                list(read_rows(p))

    def test_disk_precedes_any_intake_read(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root) / "register"
            p.write_text("not-json")
            gate = disk_gate(p.parent, 1, 1)
            self.assertEqual(gate["required_bytes"], ((256 * 1024**2 + 49152 + 1) * 5 + 3) // 4)
            with (
                patch("ag02.common.shutil.disk_usage") as usage,
                patch("ag02.experiment.read_json") as reader,
            ):
                usage.return_value.free = gate["required_bytes"] - 1
                with self.assertRaisesRegex(ValueError, "storage"):
                    intake_file(p, p.parent / "out", 1)
                reader.assert_not_called()
                self.assertFalse((p.parent / "out").exists())

    def test_incomplete_metadata_and_same_family_grouping(self):
        data = register()
        data["cases"][0] = None
        data["cases"][1]["family"] = ""
        data["cases"][2]["context"] = "wrong"
        data["cases"][3]["family"] = data["cases"][4]["family"]
        manifest, rows = freeze(data)
        self.assertEqual(len(rows), 5)
        self.assertEqual(manifest["summary"]["excluded_counts"]["undetermined"], 3)
        self.assertEqual(manifest["summary"]["excluded_by_cohort"]["undetermined"]["unassigned"], 1)
