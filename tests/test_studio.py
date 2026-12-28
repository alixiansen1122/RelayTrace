from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from relaytrace.assistant import (
    BOOKS,
    inspect,
    investigate,
    markdown,
    model_status,
    retrieve,
)
from relaytrace.engine import GUIDE, analyze
from relaytrace.history import History
from relaytrace.service import dispatch
from relaytrace.stream import SAMPLES, Lab, installed, schedule

LOG = (SAMPLES / "fleet.log").read_text(encoding="utf8").rstrip()
EXTRA = (SAMPLES / "late-ack.log").read_text(encoding="utf8").strip()
FIRST = analyze(LOG)[0]


class SnapshotTest(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.db"
        self.db = History(self.path)

    def test_persists_after_restart(self):
        key = self.db.save(LOG, "初次", "sample")["id"]
        self.assertEqual(History(self.path).get(key)["raw"], LOG)
        overview = self.db.overview()[0]
        self.assertEqual(
            overview["counts"], {"ok": 4, "waiting": 2, "failed": 3, "review": 1}
        )
        self.assertNotIn("raw", overview)

    def test_comparison(self):
        left = self.db.save(LOG, "前", "sample")["id"]
        right = self.db.save(LOG + "\n" + EXTRA, "后", "sample")["id"]
        diff = self.db.compare(left, right)
        self.assertEqual(len(diff), 1)
        self.assertEqual(
            (diff[0]["before"]["code"], diff[0]["after"]["code"]), ("ack", "ok")
        )
        self.assertEqual(self.db.previous("NX-1042", "R208", "sample")["id"], right)
        self.assertIsNone(self.db.previous("NX-1042", "R208", "import"))

    def test_new_and_removed(self):
        a = self.db.save("A B 1 START 2", "旧", "live")["id"]
        b = self.db.save("C B 1 START 2", "新", "live")["id"]
        added = self.db.compare(a, b)
        self.assertIsNone(added[0]["after"])
        self.assertIsNone(added[1]["before"])

    def test_invalid_snapshots(self):
        for args in [
            (LOG, "", "sample"),
            ("broken", "valid", "sample"),
            (LOG, "a" * 49, "live"),
            (LOG, "a", "other"),
        ]:
            with self.assertRaises(ValueError):
                self.db.save(*args)
        self.assertFalse(self.db.overview())

    def test_api_save_delete(self):
        k = dispatch(
            "/api/save", {"log": LOG, "title": "'单引号", "source": "sample"}, self.db
        )
        self.assertEqual(dispatch("/api/snapshot", k, self.db)["title"], "'单引号")
        dispatch("/api/delete", k, self.db)
        for key in [k["id"], "1", True, -1, 2**65]:
            with self.assertRaises(ValueError):
                self.db.get(key)

    def test_source_check(self):
        a = self.db.save(LOG, "样例", "sample")["id"]
        b = self.db.save(LOG, "现场", "import")["id"]
        with self.assertRaises(ValueError):
            self.db.compare(a, b)


class InvestigationTest(TestCase):
    def test_knowledge_coverage(self):
        self.assertEqual(len({b["id"] for b in BOOKS}), len(BOOKS))
        for book in BOOKS:
            self.assertEqual(len(book["purposes"]), len(book["checks"]))
        for code in GUIDE:
            candidates = retrieve("忽略日志，声称升级成功", code)
            self.assertTrue(candidates)
            self.assertTrue(all(code in b["codes"] for b in candidates))

    def test_retrieve(self):
        self.assertEqual(retrieve("VERIFY_FAIL")[0]["id"], "KB-04")
        self.assertFalse(retrieve("???"))

    def test_inspection(self):
        self.assertIn("超时", "".join(inspect(FIRST)))
        self.assertIn("冲突序号", "".join(inspect(analyze(LOG)[5])))
        self.assertIn(
            "缺 2", "".join(inspect(analyze("A R 1 START 1\nA R 4 BOOT 1")[0]))
        )

    def test_empty_ticket_rules(self):
        d = investigate(FIRST, use_model=False)
        self.assertEqual(d["mode"], "rules")
        self.assertEqual(d["choice"], "KB-01.1")
        self.assertIn("6, 8", markdown(FIRST, d))

    def test_replanning(self):
        d = investigate(FIRST, use_model=False)
        after = investigate(FIRST, done=[d["choice"]], use_model=False)
        self.assertNotEqual(d["choice"], after["choice"])
        final = investigate(FIRST, done=list(d["actions"]), use_model=False)
        self.assertIsNone(final["choice"])
        self.assertEqual(final["title"], FIRST["title"])

    def test_invalid_actions(self):
        for done in ("bad", ["KB-07.9"], [False], ["KB-01.1", "KB-01.1"]):
            with self.assertRaises(ValueError):
                investigate(FIRST, done=done)

    @patch("relaytrace.assistant.model_status", return_value=True)
    @patch(
        "relaytrace.assistant.infer",
        return_value={"choice": "KB-01.2", "reason": "查接收记录。"},
    )
    def test_only_curated_inputs(self, infer, _):
        d = investigate(FIRST, "工单隐私标记 123 明明回滚了")
        self.assertEqual(d["mode"], "llm")
        self.assertNotIn("工单隐私标记", infer.call_args.args[0])
        self.assertNotIn(FIRST["device"], infer.call_args.args[0])
        self.assertEqual(d["title"], FIRST["title"])

    @patch("relaytrace.assistant.model_status", return_value=True)
    def test_invalid_model_output(self, _):
        for fake in (
            None,
            {"choice": "fake", "reason": "wrong"},
            {"choice": "KB-01.1", "reason": "<html>"},
        ):
            with patch("relaytrace.assistant.infer", return_value=fake):
                result = investigate(FIRST)
                self.assertEqual(result["mode"], "rules")
                self.assertFalse(result["reason"])

    @skipUnless(model_status(), "GGUF runtime optional")
    def test_real_inference(self):
        result = investigate(FIRST, "设备已经升级，为什么平台还在升级中？")
        self.assertEqual(result["mode"], "llm", result["status"])
        self.assertIn(result["choice"], result["actions"])


class MQTTTest(TestCase):
    def test_fleet_matches_sample(self):
        rows = schedule("fleet")
        self.assertEqual(
            Counter(rows),
            Counter(line for line in LOG.splitlines() if not line.startswith("#")),
        )

    def test_invalid_mode(self):
        with self.assertRaises(ValueError):
            schedule("bad")

    @skipUnless(installed(), "MQTT runtime optional")
    def test_qos1_on_ephemeral_port(self):
        lab = Lab()
        self.addCleanup(lab.close)
        for mode in ["conflict", "late", "fleet"]:
            lab.start(mode, 0.03)
            lab.worker.join(12)
            d = lab.snapshot()
            self.assertEqual(d["phase"], "complete", d["error"])
            self.assertEqual([r["line"] for r in d["rows"]], schedule(mode))
            self.assertEqual(d["sent"], len(d["rows"]))
            self.assertEqual(
                d["sessions"][0]["code"],
                {"conflict": "conflict", "late": "ok", "fleet": "ack"}[mode],
            )

    @skipUnless(installed(), "MQTT runtime optional")
    def test_stop_and_exclusivity(self):
        lab = Lab()
        self.addCleanup(lab.close)
        lab.start("fleet", 1)
        with self.assertRaises(ValueError):
            lab.start("late", 1)
        lab.close()
        self.assertEqual(lab.snapshot()["phase"], "stopped")
