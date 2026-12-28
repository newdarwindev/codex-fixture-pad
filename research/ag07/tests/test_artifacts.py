import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from research.ag07 import artifacts
from research.ag07.__main__ import main
from research.ag07.common import Invalid, canonical, decode, sha
from research.ag07.tests.fixtures import dataset, predictions


class BundleTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.source = self.root / "source"
        self.frozen = self.root / "frozen"
        self.run = self.root / "run"
        self.review = self.root / "review"
        self.source.write_text(canonical(dataset(True)))

    def cli(self, *args, code=0):
        output, err = StringIO(), StringIO()
        with redirect_stdout(output), redirect_stderr(err):
            status = main(list(map(str, args)))
        self.assertEqual(status, code, err.getvalue())
        if code == 2:
            self.assertNotIn(str(self.root), err.getvalue())
            self.assertEqual(output.getvalue(), "")
            return err.getvalue()
        return json.loads(output.getvalue())

    def test_real_zero_receipt_and_reproducibility(self):
        source = Path(__file__).parents[1] / "evidence/intake.json"
        inventory = self.cli("freeze", source, self.frozen)
        self.assertEqual(inventory["accepted_unique"], 0)
        self.assertEqual(self.cli("plan", self.frozen, code=3)["reason"], "no_verified_cases")
        self.assertTrue(self.cli("verify", self.frozen)["verified"])
        self.cli("run", self.frozen, self.run)
        self.cli("run", self.frozen, self.review)
        self.assertTrue(self.cli("verify", self.run)["verified"])
        snapshot = self.root / "snapshot"
        receipt = self.cli("collect", self.run, snapshot)
        self.assertEqual(receipt["gate"], "no_verified_cases")
        self.assertEqual(receipt["ledger"]["requested"], 0)
        self.assertEqual((snapshot / "receipt-index.jsonl").stat().st_size, 0)
        self.assertEqual(len((snapshot / "exclusions.jsonl").read_text().splitlines()), 8)
        self.assertIn("output_exists", self.cli("collect", self.run, snapshot, code=2))
        for generated, published in (
            (self.frozen / "manifest.json", "manifest.json"),
            (self.run / "report.md", "report.md"),
            (self.run / "tables.csv", "tables.csv"),
            (snapshot / "progress.json", "receipt.json"),
        ):
            self.assertEqual(generated.read_bytes(), (source.parent / published).read_bytes())
        for name in artifacts.RUN_FILES:
            self.assertEqual((self.run / name).read_bytes(), (self.review / name).read_bytes())
        summary = decode((self.run / "summary.json").read_bytes())
        self.assertEqual(summary["ledger"]["accounting_status"], "no_calls")
        self.assertEqual((self.run / "responses.jsonl").stat().st_size, 0)
        self.assertIsNone(
            summary["comparators"]["literal-v1"]["overall"]["metrics"]["case_exact"]["rate"]
        )
        self.assertIn("Evaluation stopped", (self.run / "report.md").read_text())
        self.assertEqual(os.stat(self.run).st_mode & 0o077, 0)
        self.assertTrue(all(not (os.stat(p).st_mode & 0o077) for p in self.run.iterdir()))

    def test_complete_local_import_and_ratings(self):
        inventory = self.cli("freeze", self.source, self.frozen)
        self.assertEqual(self.cli("plan", self.frozen, code=3)["reason"], "test_only")
        manifest = decode((self.frozen / "manifest.json").read_bytes())
        path = self.root / "submission"
        path.write_text(
            canonical(
                dict(
                    set_id=inventory["set_id"],
                    responses=predictions(manifest),
                    approval=None,
                    settlement=None,
                )
            )
        )
        self.cli("run", self.frozen, self.run, "--submission", path)
        self.assertIn(
            "test_collection_forbidden", self.cli("collect", self.run, self.root / "denied", code=2)
        )
        self.assertFalse((self.root / "denied").exists())
        verified = artifacts.verify(self.run, True)
        self.assertEqual(len(verified["responses.jsonl"]), 30)
        self.assertEqual(len(verified["blind.jsonl"]), 30)
        self.assertIn("Synthetic instrumentation only", verified["report.md"])
        self.assertNotIn("test-arm", canonical(verified["blind.jsonl"]))
        ratings = [
            dict(review_id=r["review_id"], reviewer=rid, accept=False, correction_seconds=0)
            for r in verified["blind.jsonl"]
            for rid in ("test-a", "test-b")
        ]
        source = self.root / "votes"
        source.write_text(
            canonical(
                dict(
                    rubric="test-only",
                    packet_sha256=verified["summary.json"]["packet_sha256"],
                    ratings=ratings,
                )
            )
        )
        self.cli("review", self.run, source, self.review)
        result = artifacts.verify(self.review, True)
        self.assertEqual(
            result["summary.json"]["comparators"]["test-arm"]["overall"]["ratings"], 20
        )
        self.assertEqual(
            result["summary.json"]["comparators"]["test-arm"]["holdout"]["floor_status"],
            "below_declared_bounds",
        )
        self.assertEqual(verified["blind.jsonl"], result["blind.jsonl"])
        self.assertIsNone(verified["ratings.json"])
        self.assertIn(
            "already_reviewed", self.cli("review", self.review, source, self.root / "again", code=2)
        )

    def test_storage_gate_before_open_and_loss_of_headroom(self):
        low = SimpleNamespace(free=1)
        high = SimpleNamespace(free=2**32)
        with (
            patch.object(artifacts.shutil, "disk_usage", return_value=low),
            patch.object(artifacts, "_read") as read,
        ):
            self.assertIn(
                "insufficient_storage", self.cli("freeze", self.source, self.frozen, code=2)
            )
            read.assert_not_called()
        with patch.object(artifacts.shutil, "disk_usage", side_effect=[high, low]):
            self.assertIn("lost_headroom", self.cli("freeze", self.source, self.frozen, code=2))
        self.assertFalse(self.frozen.exists())
        with patch.object(artifacts.shutil, "disk_usage", side_effect=OSError):
            self.cli("freeze", self.source, self.frozen, code=2)

    def test_no_overwrite_or_read_of_symlink(self):
        self.cli("freeze", self.source, self.frozen)
        self.assertIn("output_exists", self.cli("freeze", self.source, self.frozen, code=2))
        self.cli("verify", self.frozen)
        link = self.root / "alias"
        link.symlink_to(self.source)
        self.assertIn("not_bounded_regular_file", self.cli("freeze", link, self.run, code=2))
        self.assertFalse(self.run.exists())
        (self.frozen / "other").write_text("x")
        self.assertIn("unexpected_bundle_members", self.cli("verify", self.frozen, code=2))

    def test_detect_both_bytes_and_resealed_inconsistent_results(self):
        self.cli("freeze", self.source, self.frozen)
        self.cli("run", self.frozen, self.run)
        changed = self.run / "tables.csv"
        changed.write_text("incorrect")
        self.assertIn("checksum_mismatch", self.cli("verify", self.run, code=2))
        hashes = self.run / "checksums.json"
        entries = json.loads(hashes.read_text())
        entries["tables.csv"] = sha(changed.read_bytes())
        hashes.write_text(canonical(entries))
        self.assertIn("derived_record_mismatch", self.cli("verify", self.run, code=2))

    def test_reject_wrong_frozen_submission_and_bad_file(self):
        self.cli("freeze", self.source, self.frozen)
        self.source.write_text(
            canonical(dict(set_id="wrong", responses=[], approval=None, settlement=None))
        )
        self.assertIn(
            "submission_set_mismatch",
            self.cli("run", self.frozen, self.run, "--submission", self.source, code=2),
        )
        self.assertFalse(self.run.exists())
        self.source.write_text("broken JSON never log this")
        self.assertNotIn("never log", self.cli("freeze", self.source, self.run, code=2))
        self.assertFalse(self.run.exists())
        with self.assertRaisesRegex(Invalid, "wrong_bundle_type"):
            artifacts.verify(self.frozen, True)
