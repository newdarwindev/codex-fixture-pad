import math
import unittest

from fixtures import register

from ag02.classifiers import LABELS, prediction
from ag02.intake import PURPOSE
from ag02.metrics import (
    calibration,
    decision,
    evaluate,
    exact_mcnemar,
    paired,
    paired_interval,
    quantile,
    review_summary,
    score,
    wilson,
)


def result(label, p=0.9):
    return {"status": "ok", "prediction": prediction(label, p), "latency_ms": 5.0}


def floor():
    # Boundary values for testing arithmetic only. No actual acceptance values are supplied.
    return dict(
        min_macro_f1=1,
        min_coverage=0,
        max_selective_risk=0,
        max_ece=1,
        min_review_acceptance=1,
        min_abstention_recall=1,
        noninferiority_margin=0,
        reviewer="test",
        record="test",
        min_per_class=1,
    )


class Scoring(unittest.TestCase):
    def setUp(self):
        self.cases = register()["cases"][:7]
        self.perfect = {(c["id"], "primary"): result(c["reference"]["category"]) for c in self.cases}

    def test_missing_is_never_zero_quality(self):
        stats = score(self.cases, {})
        self.assertEqual(stats["unrequested"], 7)
        for k in ("accuracy", "macro_f1", "selective_risk", "coverage", "validity"):
            self.assertIsNone(stats[k])
        self.assertIsNone(stats["calibration"]["ece"])
        self.assertIsNone(stats["per_class"]["ambiguous"]["recall"])
        self.assertIsNone(stats["review"]["settled_cost_per_accepted_usd"])

    def test_macro_confusion_and_abstention(self):
        # 1 correct family, 1 wrong family, 1 correct ambiguity, 1 overconfident unsupported assignment.
        cases = self.cases[:2] + self.cases[5:]
        results = {
            ("test-0", "primary"): result("fixture_trick", 1),
            ("test-1", "primary"): result("fixture_trick", 0.75),
            ("test-5", "primary"): result("ambiguous", 0.5),
            ("test-6", "primary"): result("fixture_trick", 0.8),
        }
        s = score(cases, results)
        self.assertEqual(s["macro_f1"], 0.375)
        self.assertEqual(s["accuracy"], 0.5)
        self.assertEqual(s["coverage"], 0.75)
        self.assertEqual(s["selective_risk"], 2 / 3)
        self.assertEqual(s["abstention"]["target_recall"], 0.5)
        self.assertEqual(s["abstention"]["rate"], 0.25)
        self.assertEqual(s["abstention"]["unsupported_assignments"], 1)
        self.assertEqual(s["false_confident"]["errors"], 1)
        self.assertEqual(s["false_confident"]["rate_given_high"], 0.5)
        self.assertEqual(s["confusion"]["proposal_trick"]["fixture_trick"], 1)
        self.assertEqual(s["per_class"]["fixture_trick"]["precision"], 1 / 3)
        self.assertEqual(s["per_class"]["proposal_trick"]["recall"], 0)
        self.assertEqual(s["per_class"]["email_trick"]["support"], 0)
        self.assertAlmostEqual(s["calibration"]["top_label_brier"], (0.75**2 + 0.5**2 + 0.8**2) / 4)
        self.assertEqual(len(s["errors"]), 2)

    def test_undefined_assignment_risk_and_invalid_responses(self):
        results = {
            ("test-0", "primary"): result("defer", 0.2),
            ("test-1", "primary"): {"status": "failed"},
            ("test-2", "primary"): {"status": "invalid"},
            ("test-0", "test-repeat"): result("ambiguous"),
        }
        s = score(self.cases, results)
        self.assertEqual(s["requested_unique"], 3)
        self.assertEqual(s["unrequested"], 4)
        self.assertEqual(s["failed"], 1)
        self.assertEqual(s["invalid"], 1)
        self.assertEqual(s["accuracy"], 0)
        self.assertIsNone(s["selective_risk"])
        self.assertEqual(s["abstention"]["low_confidence"], 1)
        self.assertEqual(s["abstention"]["unnecessary_rate"], 1 / 3)
        self.assertEqual(
            s["repeats"], {"requested": 1, "unique_cases": 1, "comparable": 1, "label_agreement": 0}
        )

    def test_confidence_bin_edges_and_intervals(self):
        c = calibration([(1, True), (0.99, False), (0.1, True), (0.0, False)])
        self.assertEqual(c["bins"][9]["n"], 2)
        self.assertEqual(c["bins"][1]["n"], 1)
        self.assertAlmostEqual(c["ece"], (0.99 + 0.9) / 4)
        self.assertAlmostEqual(wilson(50, 100)[0], 0.40383153, places=6)
        self.assertAlmostEqual(wilson(50, 100)[1], 0.59616847, places=6)
        self.assertAlmostEqual(quantile([1, 2, 3], 0.95), 2.9)
        self.assertIsNone(quantile([], 0.5))

    def test_exact_mcnemar_and_bootstrap(self):
        self.assertEqual(exact_mcnemar(0, 0), 1)
        self.assertAlmostEqual(exact_mcnemar(4, 0), 0.125)
        self.assertAlmostEqual(exact_mcnemar(1, 3), 0.625)
        self.assertAlmostEqual(exact_mcnemar(1000, 1000), 1, places=6)
        self.assertIsNone(paired_interval({"one": [1, 0]}))
        grouped = {"one": [1, 1], "two": [-1]}
        self.assertEqual(paired_interval(grouped), [-1, 1])
        self.assertEqual(paired_interval(grouped), paired_interval(grouped))

    def test_pairing_is_restricted_to_shared_primary_cases(self):
        candidate = {
            ("test-0", "primary"): result("defer"),
            ("test-1", "primary"): result("proposal_trick"),
            ("test-0", "test-repeat"): result("fixture_trick"),
        }
        delta = paired(self.cases, self.perfect, candidate)
        self.assertEqual((delta["pairs"], delta["families"]), (2, 2))
        self.assertEqual(delta["delta"], -0.5)
        self.assertEqual(delta["baseline_only"], 1)
        self.assertIsNone(paired(self.cases, self.perfect, candidate, "accepted")["delta"])
        for k in list(candidate)[:2]:
            self.perfect[k]["settled_usd"] = 0
            candidate[k]["settled_usd"] = 0.1
        cost = paired(self.cases, self.perfect, candidate, "settled_usd")
        self.assertAlmostEqual(cost["delta"], 0.1)
        self.assertIsNone(cost["mcnemar_p"])

    def test_review_denominators_kappa_and_settlement(self):
        results = [
            dict(review=dict(accept_a=a, accept_b=b, accepted=a, correction_minutes=0.5), settled_usd=1)
            for a, b in ((True, True), (False, False), (True, False), (False, True))
        ]
        r = review_summary(results, 4)
        self.assertEqual(r["kappa"], 0)
        self.assertEqual(r["settled_cost_per_accepted_usd"], 2)
        self.assertEqual(r["correction_minutes"], 2)
        self.assertEqual(r["acceptance_all_eligible"], 0.5)
        self.assertIsNone(review_summary(results, 5)["acceptance_all_eligible"])
        results[0]["settled_usd"] = None
        self.assertIsNone(review_summary(results, 4)["settled_cost_per_accepted_usd"])
        self.assertIsNone(review_summary(results[:1], 1)["kappa"])

    def test_floor_logic_never_promotes_fixtures(self):
        manifest = register()
        manifest["floor"] = floor()
        for row in self.perfect.values():
            row["review"] = dict(accepted=True, accept_a=True, accept_b=True, correction_minutes=0)
        report = evaluate(manifest, self.cases, {"rules": self.perfect, "same": self.perfect})
        self.assertEqual(report["same"]["decision"]["reasons"], ["test_only"])
        self.assertEqual(report["same"]["paired_vs_rules"]["accepted"]["paired_family_ci95"], [0, 0])
        # Test the arithmetic on abstract aggregate counts, never qualify an input record.
        policy = {"purpose": PURPOSE, "floor": floor()}
        s = report["same"]["splits"]["holdout"]
        self.assertTrue(math.isclose(s["coverage"], 5 / len(LABELS)))
        self.assertEqual(decision(policy, s, None)["status"], "meets_floor_for_review")
        comparison = {"accepted": {"pairs": 7, "paired_family_ci95": [-0.1, 0.0]}}
        self.assertEqual(decision(policy, s, comparison)["reasons"], ["noninferiority_margin"])
        comparison["accepted"]["pairs"] = 6
        self.assertEqual(decision(policy, s, comparison)["status"], "hold")
        policy["floor"]["min_per_class"] = 2
        self.assertIn("insufficient_class_support", decision(policy, s, None)["reasons"])

    def test_risk_curve_and_repeat_cost_are_separate_from_primary_accuracy(self):
        values = {
            ("test-0", "primary"): {**result("fixture_trick", 0.95), "settled_usd": 0.01},
            ("test-0", "test-repeat"): {**result("defer"), "settled_usd": 0.02},
            ("test-1", "primary"): {**result("email_treat", 0.4), "settled_usd": 0.03},
        }
        for row in values.values():
            row["review"] = dict(accepted=True, accept_a=True, accept_b=True, correction_minutes=0)
        data = score(self.cases[:2], values)
        self.assertEqual(data["accuracy"], 0.5)
        curve = {r["threshold"]: r for r in data["risk_coverage"]}
        self.assertEqual(curve[0.9]["coverage"], 0.5)
        self.assertEqual(curve[0.9]["risk"], 0)
        self.assertIsNone(curve[1]["risk"])
        self.assertEqual(data["review"]["settled_cost_per_accepted_usd"], 0.03)
        values["test-0", "test-repeat"]["settled_usd"] = None
        self.assertIsNone(score(self.cases[:2], values)["review"]["settled_cost_per_accepted_usd"])

    def test_premium_is_paired_only_on_the_same_luna_subset(self):
        premium = {("test-1", "primary"): result("defer")}
        report = evaluate(
            register(), self.cases, {"rules": self.perfect, "luna": self.perfect, "sol": premium}
        )
        paired_stats = report["sol"]["paired_vs_luna"]["correct"]
        self.assertEqual(paired_stats["pairs"], 1)
        self.assertEqual(paired_stats["delta"], -1)
        self.assertIsNone(paired_stats["paired_family_ci95"])
        self.assertEqual(report["sol"]["splits"]["holdout"]["unrequested"], 6)

    def test_kappa_is_not_pooled_across_different_raters(self):
        results = [
            dict(
                review=dict(
                    reviewer_a=a, reviewer_b="b", accept_a=ok, accept_b=ok, accepted=ok, correction_minutes=0
                )
            )
            for a, ok in (("a", False), ("c", True))
        ]
        self.assertIsNone(review_summary(results, 2)["kappa"])

    def test_compare_against_independent_metric_implementation(self):
        try:
            from sklearn.metrics import (
                brier_score_loss,
                confusion_matrix,
                f1_score,
                recall_score,
            )
        except ImportError:
            self.skipTest("optional scikit-learn reference implementation")
        # Rotate the seven built-in software-test positions. No corpus rows are generated.
        for shift in range(7):
            predicted = [LABELS[(i + shift) % 7] if i % 2 else LABELS[i] for i in range(7)]
            confidence = [i / 6 for i in range(7)]
            outcomes = {
                (c["id"], "primary"): result(label, p)
                for c, label, p in zip(self.cases, predicted, confidence)
            }
            stats = score(self.cases, outcomes)
            expected = f1_score(LABELS, predicted, labels=LABELS, average="macro", zero_division=0)
            self.assertAlmostEqual(stats["macro_f1"], expected)
            matrix = confusion_matrix(LABELS, predicted, labels=LABELS)
            recalls = recall_score(LABELS, predicted, labels=LABELS, average=None, zero_division=0)
            for i, label in enumerate(LABELS):
                self.assertEqual([stats["confusion"][label][k] for k in LABELS], list(matrix[i]))
                self.assertEqual(stats["per_class"][label]["recall"], recalls[i])
            actual = [int(a == b) for a, b in zip(LABELS, predicted)]
            self.assertAlmostEqual(
                stats["calibration"]["top_label_brier"], brier_score_loss(actual, confidence, pos_label=1)
            )

    def test_failed_or_invalid_repeat_cannot_improve_agreement(self):
        trial = {**self.perfect, ("test-0", "test-repeat"): {"status": "failed"}}
        stats = score(self.cases, trial)
        self.assertEqual(stats["repeats"]["requested"], 1)
        self.assertIsNone(stats["repeats"]["label_agreement"])
        self.assertEqual(stats["requested_unique"], 7)
