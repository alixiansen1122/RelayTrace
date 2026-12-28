import os
import sys
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase, TestCase, skipUnless

from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from relaytrace.devices import Inbox
from relaytrace.engine import analyze
from relaytrace.experiments import CASES, run_suite
from relaytrace.gateway import make_app
from relaytrace.history import History
from relaytrace.knowledge import Library, chunks, encoder
from relaytrace.stream import Lab
from relaytrace.tickets import Tickets

RAW = "AB R2 1 START 1.2\nAB R2 2 BOOT 1.2"
ACK = RAW + "\nAB R2 3 ACK 1.2"


def sample_pdf():
    writer = PdfWriter()
    for line in ("Power supply checks", "E7603 Missing platform ACK"):
        page = writer.add_blank_page(500, 500)
        name = NameObject
        font = DictionaryObject(
            {
                name("/Type"): name("/Font"),
                name("/Subtype"): name("/Type1"),
                name("/BaseFont"): name("/Helvetica"),
            }
        )
        page[name("/Resources")] = DictionaryObject(
            {name("/Font"): DictionaryObject({name("/F"): font})}
        )
        contents = DecodedStreamObject()
        contents.set_data(f"BT /F 15 Tf 40 380 Td ({line}) Tj ET".encode())
        page[name("/Contents")] = contents
    buf = BytesIO()
    writer.write(buf)
    return buf.getvalue()


class TempDB(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = History(Path(folder.name) / "test.sqlite3")


class DeviceTest(TestCase):
    def test_heartbeat(self):
        now = [10]
        box = Inbox(clock=lambda: now[0])
        box.receive("A", "ESP", 50, -60, None)
        self.assertTrue(box.snapshot()["devices"][0]["online"])
        now[0] = 70
        self.assertFalse(box.snapshot()["devices"][0]["online"])
        self.assertFalse(box.snapshot()["sessions"])

    def test_identity(self):
        box = Inbox()
        for invalid in [
            "B R 1 START 1",
            "A R 1 START 1\nA R 2 BOOT 1",
            "A R 1 BOOT",
            "# data",
        ]:
            with self.assertRaises(ValueError):
                box.receive("A", "M1", 30, -80, invalid)
        self.assertFalse(box.snapshot()["devices"])


class ExperimentTest(TestCase):
    def test_oracles(self):
        result = run_suite([c.key for c in CASES], repeat=20)
        self.assertEqual(result["passed"], 360)
        self.assertEqual(result["total"], 360)

    def test_determinism(self):
        a = run_suite(["shuffle", "dup_ack"], seed=71)
        b = run_suite(["shuffle", "dup_ack"], seed=71)
        self.assertEqual(a["cases"], b["cases"])
        self.assertNotEqual(
            a["cases"][0]["log"], run_suite(["control"])["cases"][0]["log"]
        )

    def test_reject_unknown(self):
        for keys in ([], ["invalid"], ["drop_boot"] * 2):
            with self.assertRaises(ValueError):
                run_suite(keys)


class LibraryTest(TempDB):
    def test_pdf_pages(self):
        result = chunks("test.pdf", sample_pdf())
        self.assertEqual(result[1], (2, "E7603 Missing platform ACK"))

    def test_reject_unreadable(self):
        for title, body in (
            ("file.pdf", b"not pdf"),
            ("file.md", b"\xff"),
            ("app.exe", b"text"),
            ("zero.md", b""),
        ):
            with self.assertRaises(ValueError):
                chunks(title, body)

    def test_index_lifecycle(self):
        kb = Library(self.db)
        doc = kb.add("guide.md", "固件回退：回滚后检查活动分区与系统重启日志".encode())
        with self.assertRaises(ValueError):
            kb.add("same.md", "固件回退：回滚后检查活动分区与系统重启日志".encode())
        result = Library(self.db).search("固件回退", include_books=False)
        self.assertEqual(result[0]["title"], "guide.md")
        kb.remove(doc["id"])
        self.assertEqual(kb.list(), [])
        self.assertFalse(kb.search("固件回退", include_books=False))

    @skipUnless(os.getenv("RELAY_BGE"), "Optional BGE files")
    def test_real_embedding(self):
        matrix = encoder().encode(["升级固件", "升级固件", "查询天气"])
        self.assertEqual(matrix.shape, (3, 512))
        self.assertGreater(float(matrix[0] @ matrix[1]), float(matrix[0] @ matrix[2]))


class WorkflowTest(TempDB):
    def setUp(self):
        super().setUp()
        self.t = Tickets(self.db)
        self.key = self.t.create(analyze(RAW)[0], "sample", "report", RAW)["id"]

    def test_guarded_closure(self):
        with self.assertRaises(ValueError):
            self.t.change(self.key, "retest", ACK)
        self.t.change(self.key, "review")
        for bad in (
            ACK.replace("R2", "R3"),
            ACK.replace("1.2", "1.3"),
            "AB R2 3 ACK 1.2",
        ):
            with self.assertRaises(ValueError):
                self.t.change(self.key, "retest", bad)
        self.assertEqual(self.t.change(self.key, "retest", RAW)["status"], "review")
        self.assertEqual(self.t.change(self.key, "retest", ACK)["status"], "closed")

    def test_conflict_cannot_be_removed(self):
        self.t.change(self.key, "review")
        self.t.change(self.key, "retest", RAW + "\nAB R2 3 ROLLBACK")
        with self.assertRaises(ValueError):
            self.t.change(self.key, "retest", ACK)
        self.assertEqual(self.t.change(self.key, "archive")["status"], "archived")


class PlatformTest(TempDB):
    def setUp(self):
        super().setUp()
        self.client = TestClient(
            make_app(8787, self.db, Lab()), base_url="http://localhost:8787"
        )
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def test_live_ws(self):
        with self.client.websocket_connect("ws://localhost:8787/ws") as socket:
            self.assertEqual(socket.receive_json()["external"]["devices"], [])
            for line in ACK.splitlines():
                data = {
                    "device": "AB",
                    "model": "M",
                    "battery": 80,
                    "rssi": -77,
                    "event": line,
                }
                self.assertEqual(
                    self.client.post("/api/ingest", json=data).status_code, 200
                )
                update = socket.receive_json()
            self.assertEqual(update["external"]["sessions"][0]["code"], "ok")
            self.assertEqual(update["live"]["phase"], "idle")

    def test_documents_and_report(self):
        r = self.client.post(
            "/api/documents", files={"file": ("manual.pdf", sample_pdf())}
        )
        self.assertEqual(r.json()["chunks"], 2)
        result = self.client.get("/api/search?q=E7603").json()
        self.assertEqual(result[0]["page"], 2)
        args = {
            "device": "AB",
            "run": "R2",
            "log": RAW,
            "use_model": False,
            "question": "E7603 ACK",
            "source": "import",
        }
        ticket = self.client.post("/api/tickets", json=args).json()
        self.assertIn("manual.pdf 第 2 页", ticket["report"])
        self.assertIn("trace_ack", ticket["report"])
        self.client.delete("/api/documents/1")
        self.assertFalse(self.client.get("/api/documents").json())

    def test_experiments_isolated(self):
        cases = self.client.post(
            "/api/experiments", json={"keys": ["verify", "drop_ack"]}
        )
        self.assertEqual(cases.json()["passed"], 2)
        self.assertEqual(self.client.get("/api/devices").json()["log"], "")

    def test_static_build(self):
        for asset in ("/", "/ui/console.js", "/ui/console.css", "/openapi.json"):
            self.assertEqual(self.client.get(asset).status_code, 200)


class MCPTest(IsolatedAsyncioTestCase):
    async def test_stdio(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        p = StdioServerParameters(
            command=sys.executable,
            args=["-B", "-m", "relaytrace.tools"],
            env={"PYTHONUTF8": "1"},
        )
        async with stdio_client(p) as (r, w), ClientSession(r, w) as client:
            await client.initialize()
            self.assertEqual(
                {t.name for t in (await client.list_tools()).tools},
                {"inspect_log", "search_manuals", "lookup_snapshot", "reproduce"},
            )
            result = await client.call_tool("reproduce", {"code": "ack"})
            self.assertFalse(result.isError)
            self.assertIn("drop_ack", result.content[0].text)
