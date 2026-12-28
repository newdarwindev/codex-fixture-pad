"""Only abstract accounting vectors. No model input, real receipt, meter or inference."""

import unittest
from copy import deepcopy
from datetime import datetime, timezone

from fixtures import register

from ag02.budget import (
    EVIDENCE,
    LIMIT,
    NANO,
    R1_ESTIMATE,
    WORKING,
    funding_check,
    nanodollars,
    policy_summary,
    preflight,
    price,
    schedule_cost,
    timestamp,
)
from ag02.classifiers import prediction
from ag02.intake import PURPOSE, freeze
from ag02.receipts import ENVIRONMENT, meter_input, reconcile, sha

NOW = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)


def funds():
    return dict(approved_usd=7.16, eligible_remaining_usd=10, prior_lane_usd=0, portfolio_used_or_held_usd=0)


def job(model="luna", **changes):
    data = dict(
        id="slot",
        repeat="primary",
        model=model,
        effort="low",
        phase="base",
        max_input=300,
        max_output=60,
        retries=0,
        question=None if model == "luna" else "test-question",
    )
    return {**data, **changes}


def controls():
    # No register, text, reference labels or independent training material.
    slots = dict(
        purpose=PURPOSE,
        floor={"test_math_only": True},
        summary={"qualified_unique": 1},
        snapshot="test-slot",
        accepted=[dict(id="slot", source="stub", repeats=["repeat"], cohort="single")],
        sources=[dict(id="stub", allow_comparator=True)],
    )
    approval = dict(
        snapshot="test-slot",
        approved=True,
        evidence={k: "test-only" for k in EVIDENCE.split()},
        run="accounting-test",
        tier="standard",
        funding=funds(),
        starts=NOW.isoformat(),
        expires="2026-12-29T01:00:00+00:00",
        elapsed_seconds=600,
        rpm=6,
        jobs=[job()],
    )
    return slots, approval


def event(n=0, status="success", model="gpt-6-luna"):
    success = status in ("success", "meter_error")
    receipt = sha(f"software-test-{n}") if success else None
    meter = None
    if status == "success":
        trace = sha(ENVIRONMENT + receipt)
        meter = dict(
            environment=ENVIRONMENT,
            session="AG02-20261228-accounting-test",
            trace=trace[:32],
            observation=sha(trace[:32])[:16],
            usage=dict(input=80, input_cached_tokens=20, output=10),
            langfuse_usd=0.000014,
            synthetic=False,
        )
    unbilled = status == "unbilled_failure"
    return dict(
        id="slot",
        repeat="primary",
        model=model,
        effort="low",
        attempt=1,
        started=f"2026-12-28T12:00:{n * 2:02d}Z",
        finished=f"2026-12-28T12:00:{n * 2 + 1:02d}Z",
        status=status,
        receipt=receipt,
        input=100 if success else 0,
        cached=20 if success else 0,
        output=10 if success else 0,
        prediction=prediction("defer", 0.2) if success else None,
        meter=meter,
        settled_usd=0 if unbilled else None,
        settlement_record="zero" if unbilled else None,
    )


class Budget(unittest.TestCase):
    def test_rounded_r1_estimate_stays_separate_from_current_limit(self):
        luna = price("luna", 300, 60)
        total = 111082 * luna + 12 * price("sol", 400, 80) + 6 * price("astra", 500, 100)
        self.assertEqual(total, 6_732_120_000)
        self.assertEqual((total - R1_ESTIMATE + luna - 1) // luna, 36)
        with self.assertRaises(ValueError):
            funding_check({**funds(), "approved_usd": 6.73}, total)
        funding_check(funds(), total)
        self.assertEqual(nanodollars(6.73), R1_ESTIMATE)
        self.assertEqual(LIMIT, nanodollars(7.16))
        self.assertEqual(WORKING, 85 * NANO)
        self.assertEqual(policy_summary()["r1_portfolio_working_usd"], 80)
        self.assertEqual(policy_summary()["owner_allocation_usd"], 7.16)
        self.assertEqual(policy_summary()["expansion_model"], "luna")

    def test_caps_cumulative_and_precise(self):
        funding_check(funds(), LIMIT)
        funding_check({**funds(), "portfolio_used_or_held_usd": 77.84}, LIMIT)
        with self.assertRaisesRegex(ValueError, "cumulative"):
            funding_check({**funds(), "approved_usd": 10}, LIMIT + 1)
        for updates in (
            {"prior_lane_usd": 1, "portfolio_used_or_held_usd": 1},
            {"eligible_remaining_usd": 6},
            {"approved_usd": 0},
            {"portfolio_used_or_held_usd": 77.840000001},
            {"prior_lane_usd": 2},
        ):
            with self.assertRaises(ValueError):
                funding_check({**funds(), **updates}, LIMIT)
        for value in (True, -1, float("nan"), 0.0000000001):
            with self.assertRaises(ValueError):
                nanodollars(value)

    def test_fixtures_stay_closed_with_approval(self):
        manifest, _ = freeze(register())
        gate = preflight(manifest, controls()[1], NOW)
        self.assertEqual(gate["status"], "hold")
        self.assertIn("fixtures_ineligible", gate["reasons"])
        self.assertEqual(gate["request_commitment_usd"], 0)

    def test_owner_gates_funds_time_and_rate(self):
        slots, approval = controls()
        self.assertEqual(preflight(slots, approval, NOW)["status"], "preflight_only")
        for changes in (
            {"snapshot": "wrong"},
            {"approved": 1},
            {"run": "bad run"},
            {"evidence": {}},
            {"tier": "flex"},
            {"rpm": 0},
            {"elapsed_seconds": 1},
            {"expires": "2026-12-30T01:00:00Z"},
            {"starts": "2026-12-28T12:00:01Z"},
            {"expires": "2026-12-29T00:00:00"},
            {"jobs": []},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                preflight(slots, {**approval, **changes}, NOW)
        for dt in ("2026-12-28T12:10:00Z", "2026-12-29T01:00:00Z"):
            with self.assertRaises(ValueError):
                preflight(slots, approval, timestamp(dt))

    def test_bounded_premium_and_expansion(self):
        slots, _ = controls()
        bill, count = schedule_cost([job(retries=1), job("sol"), job("astra")], slots)
        self.assertEqual(count, 4)
        self.assertEqual(bill, 2 * 60_000 + 1_200_000 + 4_800_000)
        self.assertEqual(schedule_cost([job(phase="expansion")], slots)[0], 60_000)
        for premium in (job("sol", max_input=4801), job("astra", retries=1, max_output=301)):
            with self.assertRaisesRegex(ValueError, "premium token capacity"):
                schedule_cost([job(), premium], slots)
        for jobs in (
            [job("sol")],
            [job(), job("sol", question=None)],
            [job(), job("astra", phase="expansion")],
            [job(), job("sol", retries=4)],
            [job(), job("astra", retries=2)],
            [job(phase="expansion", retries=100000)],
            [job(retries=4432)],
            [job(phase="garbage")],
            [job(), job()],
            [job(effort="medium")],
            [job(id="unknown")],
            [job(repeat="missing")],
            [job(repeat="repeat")],
            [job(), job(repeat="repeat", phase="expansion")],
            [job(max_input=0)],
            [job(max_output=True)],
            [job(retries=-1)],
        ):
            with self.subTest(jobs=jobs), self.assertRaises(ValueError):
                schedule_cost(jobs, slots)
        slots["sources"][0]["allow_comparator"] = False
        with self.assertRaisesRegex(ValueError, "rights"):
            schedule_cost([job()], slots)


class Receipts(unittest.TestCase):
    def audit(self, events, jobs=None, **changes):
        slots, approval = controls()
        approval.update(changes)
        if jobs is not None:
            approval["jobs"] = jobs
        plan = preflight(slots, approval, NOW)
        return reconcile(slots, approval, plan, events)

    def test_no_content_meter_and_separate_settlement(self):
        row = event()
        payload = meter_input("accounting-test", row)
        self.assertEqual(set(payload), set("worker run receipt model input output cached".split()))
        self.assertEqual(payload["worker"], 2)
        results, ledger, summary = self.audit([row])
        self.assertEqual(summary["successes"], 1)
        self.assertEqual(summary["cached"], 20)
        self.assertEqual(summary["input_including_cached"], 100)
        self.assertEqual(summary["output_including_reasoning"], 10)
        self.assertAlmostEqual(summary["langfuse_usd"], 0.000014)
        self.assertAlmostEqual(summary["token_estimate_usd"], 0.000015)
        self.assertIsNone(summary["settled_usd"])
        self.assertTrue(summary["retain_reservation"])
        self.assertTrue(ledger[0]["evaluation_only"])
        self.assertEqual(results["luna"]["slot", "primary"]["status"], "ok")
        row.update(settled_usd=0.000012, settlement_record="test-only")
        summary = self.audit([row])[2]
        self.assertAlmostEqual(summary["settled_usd"], 0.000012)
        self.assertFalse(summary["retain_reservation"])

    def test_invalid_prose_is_hashed_only_and_still_costs(self):
        row = event()
        row["prediction"] = "arbitrary-invalid-prose"
        results, ledger, cost = self.audit([row])
        self.assertEqual(results["luna"]["slot", "primary"]["status"], "invalid")
        self.assertEqual(cost["successes"], 1)
        self.assertNotIn("arbitrary-invalid-prose", str(ledger))
        self.assertIsNone(ledger[0]["prediction"])

    def test_trace_and_receipt_mismatches_stop(self):
        for change in (
            {"synthetic": True},
            {"usage": {}},
            {"trace": "bad"},
            {"session": "bad"},
            {"observation": "bad"},
            {"environment": "test"},
            {"langfuse_usd": 0},
            {"langfuse_usd": 1 / NANO * 15001},
        ):
            row = event()
            row["meter"].update(change)
            with self.assertRaises(ValueError):
                self.audit([row])
        for change in (
            {"receipt": "raw"},
            {"meter": None},
            {"input": 301},
            {"cached": 101},
            {"output": 61},
            {"output": False},
            {"model": "wrong"},
            {"attempt": 2},
            {"settled_usd": 0.001},
            {"status": "other"},
            {"id": "wrong"},
            {"finished": "2026-12-28T12:10:00Z"},
        ):
            row = event()
            row.update(change)
            with self.assertRaises(ValueError):
                self.audit([row])

    def test_partial_coverage_and_premium_pair(self):
        jobs = [job(), job("sol")]
        summary = self.audit([event()], jobs=jobs)[2]
        self.assertEqual((summary["status"], summary["remaining_jobs"]), ("partial", 1))
        premium = event(1, model="gpt-6.2-sol-2026-12-01")
        _, _, cost = self.audit([event(), premium], jobs=jobs)
        self.assertEqual(cost["requests"], 2)
        self.assertEqual(cost["status"], "completed")
        duplicate = deepcopy(premium)
        duplicate["receipt"] = event()["receipt"]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.audit([event(), duplicate], jobs=jobs)
        with self.assertRaisesRegex(ValueError, "rate"):
            self.audit([event(), premium], jobs=jobs, rpm=1)

    def test_meter_failure_or_rate_limit_stops_following_request(self):
        for status in ("meter_error", "failure", "rate_limit"):
            first = event(status=status)
            summary = self.audit([first])[2]
            self.assertEqual(summary["status"], status)
            self.assertTrue(summary["retain_reservation"])
            self.assertIsNone(summary["langfuse_usd"])
            with self.assertRaisesRegex(ValueError, "stop"):
                self.audit([first, event(1)], [job(retries=1)])

    def test_retry_requires_unbilled_proof_and_reservation(self):
        failure = event(status="unbilled_failure")
        retry = dict(event(1), attempt=2)
        summary = self.audit([failure, retry], jobs=[job(retries=1)])[2]
        self.assertEqual((summary["retries"], summary["failures"], summary["successes"]), (1, 1, 1))
        self.assertEqual(summary["worst_case_usd"], 0.00012)
        with self.assertRaises(ValueError):
            self.audit([failure, retry])
        with self.assertRaises(ValueError):
            self.audit([dict(failure, settlement_record=None)], jobs=[job(retries=1)])

    def test_reject_mutated_plan_and_out_of_order_attempt(self):
        slots, approval = controls()
        plan = preflight(slots, approval, NOW)
        approval["jobs"][0]["retries"] = 1
        with self.assertRaisesRegex(ValueError, "preflight mismatch"):
            reconcile(slots, approval, plan, [event()])
        with self.assertRaisesRegex(ValueError, "order"):
            self.audit([event(2), event(1, model="gpt-6.2-sol")], [job(), job("sol")])

    def test_retry_charge_uncertainty_and_empty_prefix(self):
        summary = self.audit([])[2]
        self.assertEqual(summary["requests"], 0)
        self.assertIsNone(summary["langfuse_usd"])
        self.assertIsNone(summary["settled_usd"])
        self.assertTrue(summary["retain_reservation"])
        first = event(status="unbilled_failure")
        retry = dict(event(1), attempt=2)
        summary = self.audit([first, retry], jobs=[job(retries=1)])[2]
        self.assertEqual(summary["status"], "completed")
        self.assertEqual(summary["requested_unique"], 1)
        self.assertEqual(summary["repeated_unique"], 0)

    def test_repeat_after_rate_window_and_cached_zero(self):
        first = event()
        first["cached"] = 0
        first["meter"]["usage"] = dict(input=100, output=10)
        first["meter"]["langfuse_usd"] = 0.000014999999999999999
        repeat = dict(
            event(1), started="2026-12-28T12:01:00Z", finished="2026-12-28T12:01:02Z", repeat="repeat"
        )
        summary = self.audit([first, repeat], jobs=[job(), job(repeat="repeat")], rpm=1)[2]
        self.assertEqual(summary["requests"], 2)
        self.assertEqual(summary["requested_unique"], 1)
        self.assertEqual(summary["repeated_unique"], 1)
        self.assertEqual(summary["completed_unique"], 1)
        self.assertAlmostEqual(summary["langfuse_usd"], 0.000029)
