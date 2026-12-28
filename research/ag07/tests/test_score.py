import csv
import unittest
from copy import deepcopy

from research.ag07.common import Invalid, canonical, digest
from research.ag07.intake import freeze, schedule
from research.ag07.report import report, table
from research.ag07.review import make_codes, packet, read_ratings
from research.ag07.score import compare, run_rules, validate_responses
from research.ag07.statistics import interval, kappa, mcnemar, paired, percentiles
from research.ag07.tests.fixtures import dataset, predictions


class ScoringTests(unittest.TestCase):
    def setUp(self):
        self.manifest = freeze(dataset(True))
        self.plan = schedule(self.manifest)
        self.rules = run_rules(self.plan)
        self.extra = predictions(self.manifest)

    def test_negative_controls_and_raw_format(self):
        summary = compare(self.manifest, self.rules + self.extra)
        self.assertEqual(summary["ledger"]["requested"], 0)
        self.assertIsNone(summary["ledger"]["settled_usd"])
        self.assertIsNone(summary["ledger"]["trace_modeled_usd"])
        controls = summary["comparators"]
        self.assertEqual(controls["literal-v1"]["overall"]["metrics"]["case_exact"]["n"], 5)
        self.assertEqual(controls["abstain-v1"]["overall"]["metrics"]["case_exact"]["n"], 2)
        test = controls["test-arm"]
        self.assertEqual(test["overall"]["repeated_cases"], 2)
        for key, n, d in [
            ("repeat_agreement", 2, 2),
            ("raw_repeat", 1, 2),
            ("correct_repeat", 1, 2),
            ("supported_repeat", 1, 1),
            ("invalid_or_unsupported", 4, 10),
            ("proper_unknown", 1, 2),
            ("case_exact", 3, 6),
            ("reference_agreement", 6, 10),
            ("change_sensitivity", 1, 2),
            ("changed_output", 1, 2),
            ("invalid", 1, 10),
            ("unsupported", 3, 10),
        ]:
            metric = test["overall"]["metrics"][key]
            self.assertEqual((metric["n"], metric["d"], metric["rate"]), (n, d, n / d))
        self.assertEqual(len(summary["errors"]), 14)
        self.assertEqual(sum(row["comparator"] == "test-arm" for row in summary["errors"]), 4)
        self.assertEqual(test["holdout"]["summary"]["eligible_cases"], 5)
        self.assertEqual(test["validation"]["eligible_cases"], 1)
        self.assertEqual(test["holdout_by_specialist"]["AG06"]["summary"]["eligible_cases"], 0)
        self.assertEqual(test["holdout_by_specialist"]["AG04"]["summary"]["eligible_cases"], 1)
        self.assertEqual(test["holdout"]["floor_status"], "awaiting_review")
        self.assertEqual(test["ambiguity"]["errors"]["invalid"], 1)
        self.assertEqual(test["by_specialist"]["AG04"]["metrics"]["change_sensitivity"]["rate"], 1)
        self.assertEqual(test["by_specialist"]["AG03"]["metrics"]["change_sensitivity"]["rate"], 0)
        self.assertEqual(test["holdout"]["versus_literal"]["losses"], 1)
        self.assertIn("Synthetic instrumentation only", report(summary))
        self.assertNotIn("Expected independent", report(summary))
        self.assertNotIn("phantom", report(summary) + table(summary))
        self.assertEqual(len(list(csv.DictReader(table(summary).splitlines()))), 57)

    def test_failed_partial_cases(self):
        self.extra[1].update(outcome="timeout", text=None)
        rows = self.rules + self.extra[:3]
        test = compare(self.manifest, rows)["comparators"]["test-arm"]["overall"]
        self.assertEqual(
            (test["attempted"], test["successful"], test["failed"], test["not_requested"]),
            (3, 2, 1, 7),
        )
        self.assertEqual(test["complete_cases"], 0)
        self.assertIsNone(test["metrics"]["completed_case_exact"]["rate"])
        self.assertEqual(test["metrics"]["case_exact"]["rate"], 0)
        self.assertIsNone(test["metrics"]["repeat_agreement"]["rate"])
        self.assertIsNone(test["metrics"]["change_sensitivity"]["ci95"])
        self.assertEqual(test["metrics"]["proper_unknown"]["d"], 2)
        self.assertEqual(test["metrics"]["proper_unknown"]["n"], 0)

    def test_malformed_repetition_is_not_semantic_agreement(self):
        for row in self.extra[:2]:
            row["text"] = "unstructured response"
        metrics = compare(self.manifest, self.rules + self.extra[:2])["comparators"]["test-arm"][
            "overall"
        ]["metrics"]
        self.assertEqual(metrics["raw_repeat"]["rate"], 1)
        self.assertEqual(metrics["repeat_agreement"]["rate"], 0)
        self.assertEqual(metrics["invalid"]["rate"], 1)

    def test_duplicate_foreign_and_modified_records(self):
        for change in [
            dict(comparator="unknown"),
            dict(model="other"),
            dict(effort="other"),
            dict(task="foreign"),
            dict(input_sha256="drift"),
            dict(outcome="failed"),
            dict(text=None),
            dict(meter={}),
            dict(latency_ms=True),
            dict(text="a" * 32769),
            dict(text="unapproved@example.invalid"),
        ]:
            record = dict(self.extra[0], **change)
            with self.subTest(change=list(change)), self.assertRaises(Invalid):
                validate_responses(self.manifest, [record], self.plan, False)
        with self.assertRaisesRegex(Invalid, "repeat_attempt"):
            validate_responses(self.manifest, self.extra + self.extra, self.plan, False)
        with self.assertRaisesRegex(Invalid, "cannot_submit_baseline"):
            validate_responses(self.manifest, self.rules, self.plan, False)
        with self.assertRaisesRegex(Invalid, "missing_baseline"):
            compare(self.manifest, self.rules[1:])
        self.rules[0]["text"] = "altered"
        with self.assertRaisesRegex(Invalid, "baseline_drift"):
            compare(self.manifest, self.rules)

    def test_only_preregistered_cases(self):
        self.manifest["comparators"][0]["cases"] = ["test-6"]
        with self.assertRaisesRegex(Invalid, "outside_scope"):
            validate_responses(self.manifest, self.extra, self.plan, False)

    def test_no_quality_floor_invented(self):
        self.manifest["quality"] = None
        summary = compare(self.manifest, self.rules)
        self.assertEqual(
            summary["comparators"]["literal-v1"]["holdout"]["floor_status"], "no_floor"
        )
        self.assertIn("No candidate can be accepted", report(summary))


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.manifest = freeze(dataset())
        self.rows = run_rules(schedule(self.manifest))
        self.codes = make_codes(self.rows)
        self.packet = packet(self.manifest, self.rows, self.codes)
        self.document = dict(
            packet_sha256=digest(self.packet),
            rubric="test-only",
            ratings=[
                dict(review_id=code, reviewer=reviewer, accept=True, correction_seconds=1)
                for code in self.codes
                for reviewer in ("test-a", "test-b")
            ],
        )

    def ratings(self):
        return read_ratings(self.manifest, self.rows, self.codes, self.document)

    def test_blind_packet(self):
        self.assertEqual(len(self.packet), 20)
        for entry in self.packet:
            self.assertEqual(set(entry), {"review_id", "input", "reference", "response"})
        self.assertNotIn("literal-v1", canonical(self.packet))
        self.assertNotEqual(make_codes(self.rows), self.codes)
        with self.assertRaisesRegex(Invalid, "review_key_mismatch"):
            packet(self.manifest, self.rows, {})

    def test_complete_review_and_bound(self):
        result = compare(self.manifest, self.rows, ratings=self.ratings())["comparators"][
            "literal-v1"
        ]
        self.assertEqual(result["overall"]["ratings"], 20)
        self.assertEqual(result["overall"]["correction_seconds"], 20)
        self.assertEqual(result["holdout"]["floor_status"], "meets_declared_bounds")
        self.assertEqual(result["holdout"]["reviewed_versus_literal"]["ci95"], [0.0, 0.0])
        self.manifest["quality"]["min_families"] = 6
        result = compare(self.manifest, self.rows, ratings=self.ratings())
        self.assertEqual(
            result["comparators"]["literal-v1"]["holdout"]["floor_status"], "insufficient_families"
        )

    def test_reject_or_incomplete_review(self):
        for rating in self.document["ratings"]:
            if self.codes[rating["review_id"]][0] == "abstain-v1":
                rating["accept"] = False
        result = compare(self.manifest, self.rows, ratings=self.ratings())
        self.assertEqual(
            result["comparators"]["abstain-v1"]["holdout"]["floor_status"], "below_declared_bounds"
        )
        self.document["ratings"] = self.document["ratings"][1:]
        result = compare(self.manifest, self.rows, ratings=self.ratings())
        self.assertEqual(
            result["comparators"]["abstain-v1"]["holdout"]["floor_status"], "awaiting_review"
        )

    def test_bad_votes_and_mismatched_packet(self):
        for change in [
            dict(accept=1),
            dict(reviewer="unlisted"),
            dict(review_id="x"),
            dict(correction_seconds=-1),
        ]:
            doc = deepcopy(self.document)
            doc["ratings"][0].update(change)
            with self.assertRaises(Invalid):
                read_ratings(self.manifest, self.rows, self.codes, doc)
        self.document["ratings"].append(self.document["ratings"][0])
        with self.assertRaisesRegex(Invalid, "duplicate_vote"):
            self.ratings()
        self.document["packet_sha256"] = "other"
        with self.assertRaisesRegex(Invalid, "wrong_packet"):
            self.ratings()


class UncertaintyTests(unittest.TestCase):
    def test_paired_discordance_and_clustering(self):
        self.assertEqual(mcnemar(0, 0), 1)
        self.assertEqual(mcnemar(4, 0), 0.125)
        self.assertEqual(mcnemar(1, 4), 0.375)
        pairs = [("one", True, False), ("one", True, False), ("two", False, True)]
        result = paired(pairs)
        self.assertEqual(result["families"], 2)
        self.assertAlmostEqual(result["delta"], 1 / 3)
        self.assertEqual(result["ci95"], [-1.0, 1.0])
        self.assertIsNone(result["exact_mcnemar_p"])
        self.assertEqual(result, paired(pairs[::-1]))
        self.assertIsNone(interval([("one", 1, 2), ("one", 0, 1), ("two", 0, 0)]))
        self.assertIsNone(paired([])["delta"])

    def test_kappa_and_latency(self):
        self.assertEqual(kappa([(True, False), (False, True)]), -1)
        self.assertEqual(kappa([(True, True), (False, False)]), 1)
        self.assertIsNone(kappa([(True, True)]))
        self.assertIsNone(kappa([]))
        self.assertEqual(percentiles([None, 1, 3, 7, 4]), {"50": 3, "95": 7})
