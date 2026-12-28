import unittest

from relaytrace.engine import analyze
from relaytrace.model import KEYWORDS, dataset, evaluate, route, router


class RoutingTest(unittest.TestCase):
    def setUp(self):
        self.session = analyze("X R 1 START 2\nX R 2 BOOT 2")[0]

    def test_data_disjoint(self):
        seen = set()
        for split in ("train", "dev", "test"):
            for label, text in dataset(split):
                self.assertIn(
                    label, set(KEYWORDS) | (set() if split == "train" else {"unknown"})
                )
                self.assertNotIn(text, seen)
                seen.add(text)

    def test_unknown(self):
        self.assertEqual(router().predict("???")["label"], "unknown")
        self.assertEqual(route(self.session, "如何更换电池")["guard"], "abstain")

    def test_aligned(self):
        result = route(self.session, "设备已经升级，为什么平台还在升级中？")
        self.assertEqual(result["guard"], "aligned")

    def test_mismatch_cannot_change_status(self):
        original = self.session.copy()
        result = route(self.session, "设备自动回滚了")
        self.assertEqual(result["guard"], "mismatch")
        self.assertEqual(result["check"], self.session["check"])
        self.assertEqual(original, self.session)

    def test_invalid_input(self):
        for text in (123, " ", "x" * 241):
            with self.assertRaises(ValueError):
                route(self.session, text)

    def test_model_regression(self):
        result = evaluate()
        self.assertGreaterEqual(result["correct"] / result["size"], 0.8)
        self.assertGreaterEqual(result["rejected"] / result["other"], 0.75)
        self.assertEqual(result["size"], len(result["rows"]))
