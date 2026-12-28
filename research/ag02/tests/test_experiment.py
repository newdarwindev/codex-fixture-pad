import importlib.util
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from fixtures import register

from ag02.__main__ import main
from ag02.classifiers import (
    LABELS,
    Lexical,
    MiniLM,
    Rules,
    Similarity,
    normalize,
    prediction,
    valid,
)
from ag02.common import canonical, output_dir, read_json, read_rows, write_json
from ag02.experiment import execute, intake_file, verify, with_reviews


class Classifiers(unittest.TestCase):
    def test_closed_category_and_state_contract(self):
        for label in (*LABELS, "defer"):
            self.assertTrue(valid(prediction(label, 0.7)))
        for bad in ({"action": "do"}, {"confidence": 0.1}, None, [], "bad"):
            self.assertFalse(valid(bad))
        for changes in (
            {"category": "other"},
            {"state": "wrong"},
            {"confidence": -1},
            {"confidence": True},
            {"confidence": float("nan")},
            {"prompt": "extra"},
        ):
            self.assertFalse(valid({**prediction("defer", 0.2), **changes}))

    def test_rules_reject_unseen_and_respect_context(self):
        classify = Rules()
        self.assertEqual(normalize("  TiTle--CAPTION… "), "title caption")
        self.assertEqual(classify("email", "incoming")["category"], "email_treat")
        self.assertEqual(classify("email", "direct")["category"], "email_trick")
        self.assertEqual(classify("proposal title", "direct")["category"], "proposal_trick")
        self.assertEqual(classify("proposal and title", "direct")["category"], "ambiguous")
        self.assertEqual(classify("    ", "unspecified")["category"], "out_of_scope")
        for row in register()["cases"]:
            guess = classify(row["text"], row["context"])
            self.assertTrue(valid(guess))
            self.assertEqual(guess["category"], row["reference"]["category"])

    def test_margin_and_nonfinite_guards(self):
        class Tied(Similarity):
            threshold = 0.2
            margin = 0.05

            def similarities(self, text):
                return [0.9, 0.89, 0.3, 0.1, 0.0]

        tied = Tied()
        self.assertEqual(tied("tiny tie", "direct")["category"], "defer")
        self.assertEqual(tied("   ", "direct")["category"], "out_of_scope")
        with patch.object(tied, "similarities", return_value=[float("nan")] * 5):
            with self.assertRaises(ValueError):
                tied("test", "direct")

    @unittest.skipUnless(importlib.util.find_spec("sklearn"), "optional lexical dependencies")
    def test_lexical_cpu(self):
        model = Lexical()
        self.assertEqual(model.labels.shape, (5, 2**18))
        self.assertEqual(model("invitation", "direct")["category"], "email_trick")
        self.assertEqual(model("xyzzxxzz", "direct")["category"], "out_of_scope")

    @unittest.skipUnless(os.getenv("AG02_MINILM"), "local pinned MiniLM files not specified")
    def test_real_minilm_shape_cpu_and_pinning(self):
        model = MiniLM(Path(os.environ["AG02_MINILM"]))
        self.assertEqual(model.labels.shape, (5, 384))
        self.assertEqual(model.identity["backend"], ["CPUExecutionProvider"])
        self.assertAlmostEqual(float(model.np.linalg.norm(model.encode("test"))), 1, places=6)
        self.assertEqual(model("roleplay interview practice", "direct")["category"], LABELS[4])
        self.assertEqual(model("x " * 255, "direct")["category"], "defer")
        with tempfile.TemporaryDirectory() as root:
            (Path(root) / "model.onnx").write_bytes(b"untrusted file")
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                MiniLM(Path(root))


class Workflow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "tests.json"
        self.frozen = self.root / "frozen"
        self.run_dir = self.root / "run"
        self.reviews = self.root / "opinions"
        self.review_dir = self.root / "review"
        write_json(self.source, register())
        intake_file(self.source, self.frozen, 9)

    def run_rules(self):
        execute(self.source, self.frozen, self.run_dir)

    def review_rows(self):
        return [
            dict(
                ticket=row["ticket"],
                reviewer_a="first",
                reviewer_b="second",
                accept_a=True,
                accept_b=True,
                accepted=True,
                adjudicator=None,
                correction_minutes=0,
            )
            for row in read_rows(self.run_dir / "blind.jsonl")
        ]

    def review(self, records):
        self.reviews.write_text("".join(canonical(r) + "\n" for r in records))
        return with_reviews(self.run_dir, self.reviews, self.review_dir)

    def test_real_cli_snapshot_runs_reviews_and_checksums(self):
        buf = StringIO()
        with redirect_stdout(buf):
            self.assertEqual(
                main(
                    [
                        "run",
                        "--input",
                        str(self.source),
                        "--frozen",
                        str(self.frozen),
                        "--out",
                        str(self.run_dir),
                    ]
                ),
                0,
            )
        summary = json.loads(buf.getvalue())
        self.assertEqual(summary["purpose"], "synthetic-test")
        self.assertEqual(summary["requests"], 0)
        self.assertEqual(verify(self.run_dir)["verified_files"], 9)
        self.assertEqual(len(list(read_rows(self.run_dir / "responses.jsonl"))), 9)
        self.assertEqual(len(list(read_rows(self.run_dir / "blind.jsonl"))), 8)
        self.assertEqual((self.run_dir / "evaluation-only.jsonl").read_bytes(), b"")
        self.assertIsNone(read_json(self.run_dir / "cost.json")["settled_usd"])
        for row in read_rows(self.run_dir / "blind.jsonl"):
            self.assertEqual(set(row), {"id", "ticket", "prediction"})
        for p in self.run_dir.iterdir():
            self.assertNotIn(register()["cases"][0]["text"], p.read_text())
        records = self.review_rows()
        records[0].update(accept_b=False, adjudicator="third")
        review = self.review(records)["review"]
        self.assertEqual(review["reviewed"], 8)
        self.assertIn("test_only", review["decisions"]["rules"]["reasons"])
        metrics = read_json(self.review_dir / "metrics.json")
        self.assertEqual(metrics["rules"]["splits"]["holdout"]["review"]["reviewed"], 7)
        self.assertEqual(verify(self.review_dir)["verified_files"], 3)

    def test_blind_tickets_and_disagreement(self):
        self.run_rules()
        rows = self.review_rows()
        for changes in (
            {"ticket": "bogus"},
            {"reviewer_a": "second"},
            {"accepted": False},
            {"correction_minutes": -1},
            {"accept_b": False},
            {"accept_b": False, "adjudicator": "second"},
        ):
            with self.assertRaises(ValueError):
                self.review([{**rows[0], **changes}])
        with self.assertRaises(ValueError):
            self.review([rows[0], rows[0]])
        summary = self.review(rows[:1])["review"]
        self.assertEqual(summary["pending"], 7)

    def test_immutable_and_hash_bound(self):
        data = register()
        data["cases"][0]["revision"] = "changed"
        self.source.write_text(canonical(data))
        with self.assertRaisesRegex(ValueError, "differs"):
            self.run_rules()
        self.assertFalse(self.run_dir.exists())
        with self.assertRaises(FileExistsError):
            intake_file(self.source, self.frozen, 9)
        (self.frozen / "manifest.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "checksum"):
            self.run_rules()

    def test_output_safety_symlinks_and_incomplete_run(self):
        repo = self.root / "checkout"
        repo.mkdir()
        (repo / ".git").mkdir()
        alias = self.root / "alias"
        alias.symlink_to(repo)
        with self.assertRaisesRegex(ValueError, "outside version"):
            output_dir(alias / "private")
        self.run_rules()
        target = self.run_dir / "cost.json"
        target.unlink()
        with self.assertRaisesRegex(ValueError, "incomplete"):
            verify(self.run_dir)

    def test_partial_replay_and_errors_do_not_echo_input(self):
        private = "must-not-appear-in-output"
        self.source.write_text('{"key": "' + private)
        stderr = StringIO()
        with redirect_stderr(stderr):
            self.assertEqual(
                main(["freeze", "--input", str(self.source), "--out", str(self.run_dir), "--max-cases", "2"]),
                2,
            )
            self.assertEqual(
                main(
                    [
                        "run",
                        "--input",
                        str(self.source),
                        "--frozen",
                        str(self.frozen),
                        "--events",
                        str(self.source),
                        "--out",
                        str(self.run_dir),
                    ]
                ),
                2,
            )
        self.assertNotIn(private, stderr.getvalue())
        self.assertNotIn(str(self.root), stderr.getvalue())
        self.assertFalse(self.run_dir.exists())

    def test_no_model_dispatch_in_plan(self):
        with redirect_stdout(StringIO()):
            self.assertEqual(main(["plan", "--frozen", str(self.frozen), "--out", str(self.run_dir)]), 0)
            self.assertEqual(main(["verify", str(self.run_dir)]), 0)
        result = read_json(self.run_dir / "preflight.json")
        self.assertEqual(result["status"], "hold")
        self.assertIn("fixtures_ineligible", result["reasons"])

    @unittest.skipUnless(
        os.getenv("AG02_MINILM") and importlib.util.find_spec("sklearn"), "optional CPU baselines"
    )
    def test_three_cpu_models_and_no_network(self):
        with patch("socket.socket.connect", side_effect=AssertionError("network access")):
            execute(self.source, self.frozen, self.run_dir, True, Path(os.environ["AG02_MINILM"]))
        results = read_json(self.run_dir / "run.json")
        self.assertEqual(set(results["models"]), {"rules", "lexical", "minilm"})
        self.assertEqual(len(list(read_rows(self.run_dir / "responses.jsonl"))), 27)
        for info in results["models"].values():
            self.assertEqual(info["predictions"], 9)
            self.assertGreater(info["examples_per_second"], 0)
        for decision in results["decisions"].values():
            self.assertEqual(decision["status"], "hold")

    def test_incomplete_output_has_no_completion_marker(self):
        with patch("ag02.experiment.footprint", return_value={"allocated_bytes": 10**12, "free_bytes": 0}):
            with self.assertRaisesRegex(ValueError, "storage allowance"):
                intake_file(self.source, self.run_dir, 9)
        self.assertFalse((self.run_dir / "checksums.json").exists())

    def test_journal_flush_and_cli_blind_review(self):
        # Exercise the chunk boundary with marked repeats for a software-only test.
        data = register()
        data["cases"][0]["repeats"] = [f"round-{i}" for i in range(242)]
        self.source.write_text(canonical(data))
        frozen = self.root / "chunked"
        intake_file(self.source, frozen, 250)
        execute(self.source, frozen, self.run_dir)
        self.assertEqual(len(list(read_rows(self.run_dir / "journal.jsonl"))), 250)
        reviews = self.review_rows()
        self.reviews.write_text("".join(canonical(row) + "\n" for row in reviews))
        with redirect_stdout(StringIO()):
            self.assertEqual(
                main(
                    [
                        "review",
                        "--run",
                        str(self.run_dir),
                        "--reviews",
                        str(self.reviews),
                        "--out",
                        str(self.review_dir),
                    ]
                ),
                0,
            )
        self.assertEqual(read_json(self.review_dir / "review.json")["reviewed"], 8)

    def test_empty_release_preserves_no_evidence_decision(self):
        source = Path(__file__).parents[1] / "empty.json"
        empty = self.root / "empty"
        intake_file(source, empty, 0)
        summary = execute(source, empty, self.run_dir)
        self.assertIn("no_holdout", summary["decisions"]["rules"]["reasons"])
        self.assertIsNone(read_json(self.run_dir / "metrics.json")["rules"]["splits"]["holdout"]["accuracy"])
        self.assertEqual(read_json(self.run_dir / "cost.json")["owner_allocation_usd"], 7.16)
        self.assertEqual((self.run_dir / "responses.jsonl").read_bytes(), b"")

    def test_even_complete_replay_arguments_cannot_unlock_test_cases(self):
        # The freeze includes a sealed hold. It must reject event import before reading any data.
        with self.assertRaisesRegex(ValueError, "preflight mismatch"):
            execute(
                self.source,
                self.frozen,
                self.run_dir,
                replay=(self.source, self.frozen, self.root / "nonexistent"),
            )
        self.assertFalse(self.run_dir.exists())
