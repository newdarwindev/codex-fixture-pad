import json
import unittest
from copy import deepcopy
from pathlib import Path

from research.ag07.common import Invalid, canonical, decode, digest
from research.ag07.contract import UNKNOWN, classify, literal
from research.ag07.intake import (
    blind_inputs,
    freeze,
    inventory,
    schedule,
    verify_manifest,
)
from research.ag07.tests.fixtures import dataset, item, known, view


class IntakeTests(unittest.TestCase):
    def setUp(self):
        self.data = dataset()
        self.row = self.data["cases"][0]

    def assert_excluded(self, reason):
        result = freeze(self.data)
        self.assertIn(reason, [r["reason"] for r in result["exclusions"]])
        return result

    def test_empty_evaluation_is_distinct(self):
        source = Path(__file__).parents[1] / "evidence/intake.json"
        manifest = freeze(decode(source.read_bytes()))
        self.assertEqual(manifest["mode"], "independent")
        self.assertEqual(schedule(manifest), [])
        self.assertEqual(inventory(manifest)["excluded_sources"], 8)
        self.assertIsNone(inventory(manifest)["expected_cases"])
        self.assertEqual(inventory(manifest)["unknown"], 0)

    def test_schedule_is_exact_and_blind(self):
        manifest = freeze(self.data)
        plan = schedule(manifest)
        self.assertEqual(len(plan), 10)
        self.assertEqual(len({t["task"] for t in plan}), 10)
        self.assertEqual(plan[0]["payload"], plan[1]["payload"])
        self.assertEqual(plan[0]["input_sha256"], plan[1]["input_sha256"])
        self.assertEqual(plan[0]["repeat_id"], plan[1]["repeat_id"])
        self.assertIsNone(plan[4]["repeat_id"])
        self.assertNotEqual(plan[4]["input_sha256"], plan[5]["input_sha256"])
        for entry in blind_inputs(plan):
            self.assertEqual(set(entry), {"task", "input_sha256", "payload"})
            self.assertEqual(
                set(entry["payload"]),
                {"specialist", "protocol", "description", "revision", "catalog"},
            )
            self.assertEqual(entry["input_sha256"], digest(entry["payload"]))
        inv = inventory(manifest)
        self.assertEqual(inv["accepted_unique"], 6)
        self.assertEqual(inv["reference_views"], 8)
        self.assertEqual(inv["repeat_slots"], 2)
        self.assertEqual(inv["ambiguous_cases"], 1)
        self.assertEqual(inv["by_cohort"], dict(stable=2, changed=2, missing=2))
        self.assertEqual(inv["families"], dict(holdout=5, validation=1))
        self.assertEqual(set(inv["by_specialist"].values()), {1})
        verify_manifest(manifest)

    def test_freeze_order_and_content_commitment(self):
        manifest = freeze(self.data)
        self.data["cases"].reverse()
        self.assertEqual(manifest, freeze(self.data))
        self.row["views"][0]["input"]["description"] += " here"
        self.assertNotEqual(manifest["set_id"], freeze(self.data)["set_id"])
        with self.assertRaisesRegex(Invalid, "changed_set"):
            verify_manifest(manifest)

    def test_duplicate_ids_exclude_both(self):
        self.data["cases"].append(deepcopy(self.row))
        inv = inventory(self.assert_excluded("duplicate_id"))
        self.assertEqual((inv["submitted"], inv["accepted_unique"], inv["rejected"]), (7, 5, 2))

    def test_duplicate_payload_normalizes_before_split(self):
        other = deepcopy(self.row)
        other.update(case_id="test-copy", cluster="other")
        other["views"][0]["input"].update(description="COPPER    tile!", revision="v7")
        self.data["cases"].append(other)
        self.assertEqual(len(self.assert_excluded("duplicate_or_near_duplicate")["exclusions"]), 2)

    def test_near_duplicate_cluster_both_quarantined(self):
        self.row["cluster"] = self.data["cases"][1]["cluster"]
        self.assertEqual(
            inventory(self.assert_excluded("duplicate_or_near_duplicate"))["rejected"], 2
        )

    def test_cross_split_leakage(self):
        for key in ("family", "source", "reference_source"):
            with self.subTest(key=key):
                data = dataset()
                data["cases"][5][key] = data["cases"][0][key]
                result = freeze(data)
                self.assertEqual([r["reason"] for r in result["exclusions"]], ["split_leakage"] * 2)

    def test_training_metadata_only(self):
        self.data["training_registry"] = {"families": [self.row["family"]], "sources": ["held"]}
        self.assert_excluded("training_overlap")
        self.data["training_registry"] = {"families": [], "sources": [self.row["reference_source"]]}
        self.assert_excluded("source_overlap")
        self.data["training_registry"]["content"] = []
        with self.assertRaises(Invalid):
            freeze(self.data)

    def test_excluded_sources_stay_out(self):
        self.data["source_exclusions"] = [
            dict(source=self.row["source"], reason="unapproved", owner_decision="pending")
        ]
        self.assert_excluded("source_overlap")

    def test_rejected_and_unknown_are_separate_and_sanitized(self):
        self.data["cases"].extend(
            [
                dict(case_id="a", decision="reject", reason="rights", raw="never-store"),
                dict(case_id="b", decision="pending", reason="awaiting"),
                dict(case_id="c", decision="accept"),
                dict(case_id="d"),
            ]
        )
        manifest = freeze(self.data)
        inv = inventory(manifest)
        self.assertEqual((inv["rejected"], inv["unknown"]), (1, 3))
        self.assertNotIn("never-store", canonical(manifest))
        verify_manifest(manifest)

    def test_missing_rights_or_review(self):
        self.row["rights"] = ""
        self.assert_excluded("missing_provenance")
        self.row["rights"] = "test"
        self.row["attestations"].remove("reference_complete")
        self.assertEqual(inventory(self.assert_excluded("missing_review"))["unknown"], 1)

    def test_no_test_export_or_relabelling(self):
        self.row["attestations"].append("provider_export")
        self.assert_excluded("test_export")
        self.data["mode"] = "independent"
        with self.assertRaisesRegex(Invalid, "edition_mode"):
            freeze(self.data)
        self.data["edition"] = "other"
        self.assertEqual(inventory(freeze(self.data))["accepted_unique"], 0)

    def test_changed_requires_revision_and_meaning(self):
        a, b = self.data["cases"][2]["views"]
        b["input"]["revision"] = "r1"
        self.assert_excluded("revision_unchanged")
        b["input"] = dict(a["input"], revision="r2")
        b["gold"] = a["gold"]
        self.assert_excluded("context_unchanged")
        b["input"]["description"] = "Another card"
        self.assert_excluded("no_reference_change")

    def test_references_and_phase(self):
        a = self.row["views"][0]
        a["gold"] = known(item("alien"))
        self.assert_excluded("unavailable_reference")
        a.update(gold=UNKNOWN, reason="missing")
        self.assert_excluded("cohort_mismatch")
        self.row["views"].append(a)
        self.assert_excluded("wrong_view_count")
        self.data["cases"][4]["views"][0]["reason"] = "unsupported"
        self.assert_excluded("unknown_reason")

    def test_unsafe_or_non_plain_content(self):
        for value in (
            "a@b.test",
            "curl server",
            "https://test.invalid",
            "x\nY",
            "send this",
            "／home",
            "sk-abcdefghijk",
            ".game test",
            "$x",
            "a" * 2049,
        ):
            with self.subTest(value=value[:12]):
                self.row["views"][0]["input"]["description"] = value
                result = freeze(self.data)
                self.assertEqual(inventory(result)["rejected"], 1)
                self.assertNotIn(value, canonical(result))

    def test_invalid_headers_fail_closed(self):
        for key, value in (
            ("expected_cases", True),
            ("expected_cases", 5),
            ("protocol", "old"),
            ("mode", "demo"),
            ("quality", {}),
            ("cases", [{}]),
        ):
            with self.subTest(key=key), self.assertRaises(Invalid):
                freeze(dict(self.data, **{key: value}))
        with self.assertRaisesRegex(Invalid, "duplicate_identifier"):
            freeze(dict(self.data, quality=dict(self.data["quality"], reviewers=["a", "a"])))

    def test_reject_invalid_and_duplicate_json(self):
        for raw in ('{"a":1,"a":2}', "NaN", "Infinity", "{", b"\xff"):
            with self.assertRaises(Invalid):
                decode(raw)

    def test_comparator_contract(self):
        for key, value in (
            ("cases", ["test-none"]),
            ("role", "astra"),
            ("model", "gpt-6-luna"),
            ("id", "literal-v1"),
        ):
            data = dataset(True)
            data["comparators"][0][key] = value
            with self.subTest(key=key), self.assertRaises(Invalid):
                freeze(data)


class ContractTests(unittest.TestCase):
    def test_ambiguous_or_unavailable(self):
        choice = item()
        for description, aliases in [
            ("Lamp or table", ["lamp"]),
            ("Clay bowl", ["clay", "clay bowl"]),
            ("Missing mug", ["mug"]),
            ("Free", []),
        ]:
            payload = view(description, [(alias, choice) for alias in aliases], UNKNOWN)["input"]
            self.assertEqual(literal(payload), UNKNOWN)

    def test_argument_types_and_sequence(self):
        a, b = item(active=True), item("second")
        reference = known(a, b)
        payload = view("First then second", [("first", a), ("second", b)], reference)["input"]
        self.assertEqual(literal(payload), reference)
        for result, label in [
            (reference, "correct"),
            (known(b, a), "wrong_reference"),
            (known(item(active=1), b), "unsupported"),
            (known(item(active=1.0)), "invalid"),
            (known(item(active=[])), "invalid"),
            (UNKNOWN, "false_unknown"),
            (dict(UNKNOWN, fixtures=[]), "invalid"),
            (known(), "invalid"),
            (dict(reference, proof="claimed"), "invalid"),
        ]:
            self.assertEqual(classify(json.dumps(result), payload, reference)[0], label)
        self.assertEqual(classify(canonical(reference), payload, UNKNOWN)[0], "unsupported")
        self.assertEqual(
            classify('{"status":"unknown","status":"unknown"}', payload, UNKNOWN)[0], "invalid"
        )
