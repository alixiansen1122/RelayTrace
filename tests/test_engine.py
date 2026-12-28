import itertools
import unittest

from relaytrace.engine import analyze
from relaytrace.server import ROOT


def status(*events):
    text = "\n".join(f"A R1 {n} {kind}" for n, kind in enumerate(events, 1))
    return analyze(text)[0]["code"]


class StateTest(unittest.TestCase):
    def test_happy_path(self):
        self.assertEqual(status("START 2", "BOOT 2", "ACK 2"), "ok")

    def test_partial_not_failure(self):
        for events in [("BOOT 2", "ACK 2"), ("START 2", "ACK 2"), ("ROLLBACK",)]:
            self.assertEqual(status(*events), "partial")

    def test_waiting(self):
        self.assertEqual(status("START 2", "BOOT 2"), "ack")
        self.assertEqual(status("START 2", "TIMEOUT", "RETRY"), "download")
        self.assertEqual(status("START 2", "TIMEOUT", "VERIFY_OK"), "running")

    def test_timeout_recovers(self):
        self.assertEqual(status("START 2", "TIMEOUT", "RETRY", "BOOT 2", "ACK 2"), "ok")

    def test_explicit_failure(self):
        self.assertEqual(status("START 2", "VERIFY_FAIL"), "verify")
        self.assertEqual(status("START 2", "BOOT 2", "ROLLBACK"), "rollback")
        self.assertEqual(status("START 2", "BOOT 1"), "version")

    def test_ack_version_conflict(self):
        self.assertEqual(status("START 2", "BOOT 2", "ACK 3"), "conflict")

    def test_invalid_order(self):
        for seq in [
            ("ACK 2", "BOOT 2"),
            ("BOOT 2", "DOWNLOAD"),
            ("VERIFY_OK", "VERIFY_FAIL"),
            ("VERIFY_OK", "RETRY"),
            ("VERIFY_FAIL", "ACK 2"),
            ("BOOT 2", "ACK 2", "ROLLBACK"),
            ("START 2", "BOOT 2"),
            ("BOOT 2", "BOOT 2"),
        ]:
            with self.subTest(events=seq):
                self.assertEqual(status("START 2", *seq), "conflict")

    def test_identity_and_round_isolation(self):
        data = "A X 1 START 2\nB X 1 START 2\nA X 2 BOOT 2\nA Y 3 ACK 2"
        self.assertEqual(
            [s["code"] for s in analyze(data)], ["ack", "partial", "running"]
        )

    def test_permutation_invariance(self):
        rows = ["A X 1 START 2", "A X 4 RETRY", "A X 9 BOOT 2", "A X 10 ACK 2"]
        for permutation in itertools.permutations(rows):
            s = analyze("\n".join(permutation))[0]
            self.assertEqual(s["code"], "ok")
            self.assertEqual([e["seq"] for e in s["events"]], [1, 4, 9, 10])

    def test_duplicate_preserves_evidence(self):
        row = "A X 1 START 2"
        s = analyze(f"# comment\n{row}\n\n{row}")[0]
        self.assertEqual(s["duplicates"], 1)
        self.assertEqual(s["events"][0]["lines"], [2, 4])

    def test_sequence_collision_keeps_both(self):
        s = analyze("A X 1 START 2\nA X 1 START 3")[0]
        self.assertEqual(s["code"], "conflict")
        self.assertEqual(len(s["events"]), 2)
        self.assertIsNone(s["target"])

    def test_bad_rows_rejected(self):
        for text in [
            "",
            "#",
            "A X 1",
            "A X 1 START",
            "A X 0 BOOT 2",
            "A X 01 RETRY",
            "A X 1 RUN",
            "A X 1 TIMEOUT 2",
            "A X 2 BOOT <img>",
            None,
        ]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                analyze(text)

    def test_limits(self):
        for text in ["#" * 262145, "X Y 1 START 1\n" * 3001]:
            with self.assertRaises(ValueError):
                analyze(text)

    def test_late_ack_only_affects_target(self):
        samples = ROOT / "samples"
        log = (samples / "fleet.log").read_text(encoding="utf8")
        extra = (samples / "late-ack.log").read_text(encoding="utf8")
        before, after = analyze(log), analyze(log.rstrip() + "\n" + extra)
        self.assertEqual((before[0]["code"], after[0]["code"]), ("ack", "ok"))
        self.assertEqual(before[1:], after[1:])
