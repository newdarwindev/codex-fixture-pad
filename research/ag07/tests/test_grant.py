"""Accounting-only test vectors. No case content, credential, network or real trace."""

import unittest
from copy import deepcopy
from decimal import Decimal

from research.ag07.common import Invalid, sha
from research.ag07.grant import CHECKS, capacity, check_plan, money, price, reconcile
from research.ag07.intake import freeze
from research.ag07.tests.fixtures import dataset

AT = "2026-12-28T12:00:00Z"


def metadata(stable=1, changed=0, missing=0, ambiguous=0, sol=False):
    # Exercise pure arithmetic without constructing or qualifying a case.
    rows = []
    for cohort, count in (("stable", stable), ("changed", changed), ("missing", missing)):
        for i in range(count):
            rows.append(
                dict(
                    case_id=f"test-{cohort}-{i}",
                    cohort=cohort,
                    views=[dict(reason="ambiguous" if i < ambiguous else "missing")],
                )
            )
    ids = [r["case_id"] for r in rows]
    arms = [dict(role="luna", id="test-l", cases=ids)]
    if sol:
        arms.append(dict(role="sol", id="test-s", cases=ids))
    return dict(cases=rows, set_id="test-hash", mode="independent", quality=True, comparators=arms)


def checks(**updates):
    evidence = dict.fromkeys(CHECKS.split(), True)
    evidence.update(
        set_id="test-hash",
        run="test",
        approved_at=AT,
        expires_at="2026-12-28T20:00:00Z",
        deadline="2026-12-28T18:00:00Z",
        rpm=100,
        tpm=300000,
        max_seconds=2,
        available_usd="8.00",
        allocated_usd="2.56",
        prior=dict(
            spent_usd="0",
            pending_usd="0",
            retries_usd="0",
            ambiguous_missing_luna=0,
            luna=dict(stable=0, changed=0, missing=0),
            sol=dict(stable=0, changed=0, missing=0),
        ),
        other_portfolio_usd="82.44",
        sol_question="test-question",
        expansion=False,
    )
    return dict(evidence, **updates)


def record(i=0, role="luna"):
    receipt = sha(f"test-only-{i}".encode())
    tid = sha(("aniagents-evaluation" + receipt).encode())[:32]
    meter = dict(
        receipt=receipt,
        session="AG07-20261228-test",
        environment="aniagents-evaluation",
        observation=sha(tid.encode())[:16],
        trace=tid,
        synthetic=False,
        usage=dict(input=25, input_cached_tokens=5, output=10),
        langfuse_usd=7.5e-6,
    )
    return dict(
        comparator="test-l" if role == "luna" else "test-s",
        task="test-task",
        started=f"2026-12-28T12:00:0{i}Z",
        latency_ms=250,
        outcome="ok",
        meter=meter,
    )


class CapacityTests(unittest.TestCase):
    def test_exact_cost_basis(self):
        self.assertEqual(1542 * price("luna") + 18 * price("sol"), Decimal("0.6066"))
        self.assertEqual(6000 * price("luna"), Decimal("1.8"))
        self.assertEqual(7542 * price("luna") + 18 * price("sol"), Decimal("2.4066"))
        self.assertEqual(capacity(metadata())["retries"], 0)
        for value in ("-1", True, 0.2, "NaN", "Infinity", "1e-2", ""):
            with self.assertRaises(Invalid):
                money(value)

    def test_revised_envelope_is_cumulative(self):
        plan = capacity(metadata(changed=3519))
        self.assertEqual(plan["extra_luna"], 6499)
        self.assertEqual(plan["original_r1"]["expanded_estimate_usd"], "2.41")
        self.assertEqual(plan["preapproved_reservation_usd"], "2.56")
        self.assertEqual(plan["portfolio_working_usd"], "85.00")
        self.assertEqual(8042 * price("luna") + 18 * price("sol"), Decimal("2.5566"))
        approval = checks()
        approval["prior"].update(spent_usd="2.40", pending_usd="0.15", retries_usd="0.0094")
        result = check_plan(metadata(), approval, AT)
        self.assertEqual(result["remaining_after_reservation_usd"], "0")
        approval["prior"]["retries_usd"] = "0.00940001"
        with self.assertRaisesRegex(Invalid, "allocation"):
            check_plan(metadata(), approval, AT)
        approval = checks()
        approval["prior"]["luna"]["stable"] = 615
        with self.assertRaisesRegex(Invalid, "stable_capacity"):
            check_plan(metadata(), approval, AT)
        approval = checks()
        approval["prior"]["sol"]["stable"] = 6
        with self.assertRaisesRegex(Invalid, "sol_capacity"):
            check_plan(metadata(sol=True), approval, AT)

    def test_luna_and_sol_capacity(self):
        self.assertEqual(capacity(metadata(308, 269, 388, 1))["extra_luna"], 1)
        self.assertEqual(capacity(metadata(3, 3, 5, sol=True))["calls"]["sol"], 17)
        for args, reason in [
            (dict(stable=309), "stable_capacity"),
            (dict(missing=388), "expansion_scope"),
            (dict(changed=3520), "luna_capacity"),
            (dict(stable=4, sol=True), "sol_capacity"),
            (dict(missing=6, sol=True), "sol_capacity"),
        ]:
            with self.subTest(args=args), self.assertRaisesRegex(Invalid, reason):
                capacity(metadata(**args))

    def test_prerequisite_decisions(self):
        m = metadata()
        for patch, reason in [
            (dict(cases=[], comparators=[]), "no_verified_cases"),
            (dict(quality=None), "no_independent_floor"),
            (dict(comparators=[]), "no_provider_subset"),
            ({}, "missing_owner_evidence"),
        ]:
            self.assertEqual(check_plan(dict(m, **patch), None, AT)["reason"], reason)
        self.assertEqual(check_plan(freeze(dataset()), None, AT)["reason"], "test_only")
        self.assertEqual(check_plan(m, checks(), AT)["status"], "prerequisites_recorded")

    def test_each_technical_gate_is_mandatory(self):
        for key in CHECKS.split():
            with self.subTest(key=key), self.assertRaisesRegex(Invalid, "unconfirmed_gate"):
                check_plan(metadata(), checks(**{key: False}), AT)
        for amend, reason in [
            (dict(set_id="other"), "unbound_approval"),
            (dict(run="Bad Run"), "invalid_run"),
            (dict(deadline=AT), "outside_window"),
            (dict(expires_at="unknown"), "expected_utc"),
            (dict(expires_at="2026-12-28T12:00:04Z"), "elapsed_bound"),
            (dict(tpm=1399), "rate_limit"),
            (dict(available_usd="0"), "insufficient_funds"),
            (dict(allocated_usd="2.57"), "allocation"),
            (dict(allocated_usd="0.00059"), "allocation"),
            (dict(other_portfolio_usd="85"), "portfolio_cap"),
        ]:
            with self.subTest(amend=amend), self.assertRaisesRegex(Invalid, reason):
                check_plan(metadata(), checks(**amend), AT)
        with self.assertRaisesRegex(Invalid, "no_premium_question"):
            check_plan(metadata(sol=True), checks(sol_question=None), AT)
        with self.assertRaisesRegex(Invalid, "expansion_not_approved"):
            check_plan(metadata(changed=270), checks(), AT)
        self.assertEqual(
            check_plan(metadata(changed=270), checks(expansion=True), AT)["extra_luna"], 1
        )


class ReceiptTests(unittest.TestCase):
    def test_known_trace_and_settlement_are_distinct(self):
        usage = reconcile(metadata(), [record()], checks(), None)
        self.assertEqual(usage["successful"], 1)
        self.assertEqual(usage["input_tokens"], 30)
        self.assertEqual(usage["cached_input_tokens"], 5)
        self.assertEqual(usage["output_including_reasoning"], 10)
        self.assertEqual(usage["standard_estimate_usd"], "0.000008")
        self.assertEqual(usage["trace_modeled_usd"], "0.0000075")
        self.assertIsNone(usage["settled_usd"])
        self.assertEqual(usage["reserved_pending_usd"], "0.0006")
        settlement = dict(run="test", set_id="test-hash", evidence="test-only", usd="0.000007")
        usage = reconcile(metadata(), [record()], checks(), settlement)
        self.assertEqual(usage["settled_usd"], "0.000007")
        self.assertEqual(usage["accounting_status"], "settled")
        with self.assertRaisesRegex(Invalid, "settled_overrun"):
            reconcile(metadata(), [record()], checks(), dict(settlement, usd="5"))
        with self.assertRaisesRegex(Invalid, "unmatched_settlement"):
            reconcile(metadata(), [], None, settlement)

    def test_meter_mismatches_stop(self):
        for change in [
            dict(session="other"),
            dict(environment="test"),
            dict(synthetic=True),
            dict(receipt="bad"),
            dict(trace="x"),
            dict(observation="x"),
            dict(usage={"input": 999, "input_cached_tokens": 2, "output": 1}),
            dict(usage={"input": 10, "output": 401}),
            dict(usage={}),
            dict(langfuse_usd=0),
            dict(langfuse_usd=0.00031),
            dict(receipt="0" * 64),
            dict(extra_content=True),
        ]:
            row = record()
            row["meter"].update(change)
            with self.subTest(change=change), self.assertRaises(Invalid):
                reconcile(metadata(), [row], checks(), None)

    def test_duplicates_rate_limits_and_out_of_order(self):
        first, second = record(), record(1)
        with self.assertRaisesRegex(Invalid, "duplicate_receipt"):
            reconcile(
                metadata(), [first, dict(second, meter=deepcopy(first["meter"]))], checks(), None
            )
        with self.assertRaisesRegex(Invalid, "rate_limit"):
            reconcile(metadata(), [first, second], checks(rpm=1), None)
        with self.assertRaisesRegex(Invalid, "out_of_order"):
            reconcile(metadata(), [second, first], checks(), None)
        with self.assertRaisesRegex(Invalid, "elapsed_bound"):
            reconcile(metadata(), [dict(first, latency_ms=5000)], checks(), None)
        with self.assertRaisesRegex(Invalid, "missing_prerequisites"):
            reconcile(metadata(), [first], None, None)

    def test_incomplete_or_failed_trace_holds_reserve(self):
        failed = dict(record(), meter=None, outcome="meter_error")
        ledger = reconcile(metadata(), [failed], checks(), None)
        self.assertEqual(ledger["failed"], 1)
        self.assertFalse(ledger["usage_complete"])
        self.assertEqual(ledger["accounting_status"], "stop_reconcile")
        self.assertEqual(ledger["reserved_pending_usd"], "0.0006")
        with self.assertRaisesRegex(Invalid, "attempt_after_stop"):
            reconcile(metadata(), [failed, record(1)], checks(), None)

    def test_premium_only_after_lower_tier(self):
        with self.assertRaisesRegex(Invalid, "missing_luna_pair"):
            reconcile(metadata(sol=True), [record(1, "sol")], checks(), None)
        ledger = reconcile(metadata(sol=True), [record(), record(1, "sol")], checks(), None)
        self.assertEqual(ledger["successful"], 2)


class CollectionTests(unittest.TestCase):
    def test_only_allowlisted_receipt_fields(self):
        from research.ag07.collection import _provider_rows

        rows = [
            dict(
                record(),
                input_sha256="unit-hash",
                text="never retain this",
                model="test",
                effort="none",
            ),
            dict(
                record(1),
                input_sha256="unit-hash",
                text=None,
                model="test",
                effort="none",
                outcome="failed",
                meter=None,
            ),
            dict(comparator="literal-v1"),
        ]
        traces, evidence, index = _provider_rows({"test-l": {"role": "luna"}}, rows, {})
        self.assertEqual((len(traces), len(evidence), len(index)), (1, 2, 1))
        self.assertEqual(index[0]["receipt"], rows[0]["meter"]["receipt"])
        self.assertEqual((index[0]["trace_line"], index[0]["response_line"]), (1, 1))
        self.assertEqual(evidence[0]["response_sha256"], sha(rows[0]["text"].encode()))
        self.assertNotIn("never retain this", str([traces, evidence, index]))
        self.assertNotIn("meter", evidence[0])

    def test_cost_readback_by_tier(self):
        a, b = record(), record(1, "sol")
        b["meter"]["langfuse_usd"] = "0.000150"
        ledger = reconcile(metadata(sol=True), [a, b], checks(), None)
        self.assertEqual(ledger["by_role"]["sol"]["input"], 30)
        self.assertEqual(ledger["by_role"]["luna"]["trace_usd"], "0.0000075")
        self.assertEqual(ledger["trace_modeled_usd"], "0.0001575")
        self.assertIsNone(ledger["stop_reason"])

    def test_preregistered_paid_metadata_only(self):
        from research.ag07.intake import _comparators

        scopes = [{"case_id": "test-metadata", "attestations": ["provider_export"]}]
        luna = dict(
            id="test-a", role="luna", model="gpt-6-luna", effort="low", cases=["test-metadata"]
        )
        sol = dict(
            id="test-b", role="sol", model="gpt-6.2-sol", effort="medium", cases=["test-metadata"]
        )
        _comparators([luna, sol], scopes)
        with self.assertRaisesRegex(Invalid, "no_export_rights"):
            _comparators([luna], [dict(scopes[0], attestations=[])])
        with self.assertRaisesRegex(Invalid, "unpaired_sol"):
            _comparators([sol], scopes)
        for arms in (
            [dict(luna, effort="medium")],
            [dict(sol, model="gpt-6.3-astra")],
            [dict(luna, model="gpt-6-luna-extra")],
            [luna, dict(luna, id="test-c")],
        ):
            with self.assertRaises(Invalid):
                _comparators(arms, scopes)

    def test_paired_cost_uses_whole_cases_only(self):
        from research.ag07.score import _paired_cost

        m = metadata(sol=True)
        m["cases"][0]["family"] = "test-family"
        tasks = {"test-stable-0": [{"task": "a"}, {"task": "b"}]}
        index = {
            (arm, task): dict(outcome="ok", meter={"langfuse_usd": cost})
            for arm, cost in [("test-s", 0.0001), ("test-l", 0.00001)]
            for task in ("a", "b")
        }
        result = _paired_cost(m, tasks, index)
        self.assertAlmostEqual(result["mean_usd"], 0.00018)
        self.assertEqual(result["complete_pairs"], 1)
        self.assertIsNone(result["ci95"])
        del index["test-s", "b"]
        self.assertIsNone(_paired_cost(m, tasks, index)["mean_usd"])
