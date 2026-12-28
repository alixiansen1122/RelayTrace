"""Server-generated tickets: verified log, original assessment and retest evidence."""

import json
from contextlib import closing

from .engine import analyze
from .history import SOURCES


def select_session(raw, device, run):
    for item in analyze(raw):
        if (item["device"], item["run"]) == (device, run):
            return item
    raise ValueError("找不到相同设备及轮次")


class Tickets:
    def __init__(self, archive):
        self.archive = archive
        with closing(archive.connect()) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS tickets(
              id INTEGER PRIMARY KEY AUTOINCREMENT, device TEXT, run TEXT, source TEXT,
              title TEXT, status TEXT, report TEXT, raw TEXT, logbook TEXT, retest TEXT,
              created TEXT DEFAULT CURRENT_TIMESTAMP, updated TEXT DEFAULT CURRENT_TIMESTAMP)""")

    def all(self):
        with closing(self.archive.connect()) as db:
            return [
                dict(r)
                for r in db.execute("""SELECT id,device,run,source,title,status,created,updated
                        FROM tickets ORDER BY updated DESC,id DESC""")
            ]

    def get(self, key):
        with closing(self.archive.connect()) as db:
            r = db.execute("SELECT * FROM tickets WHERE id=?", (key,)).fetchone()
            if not r:
                raise ValueError("工单不存在")
            return dict(**dict(r), timeline=json.loads(r["logbook"]))

    def create(self, s, source, report, raw):
        if source not in SOURCES:
            raise ValueError("来源无效")
        with closing(self.archive.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT count(*) FROM tickets").fetchone()[0] >= 200:
                raise ValueError("工单已达 200 份上限")
            key = db.execute(
                """INSERT INTO tickets(device,run,source,title,status,report,raw,logbook)
                 VALUES(?,?,?,?,?,?,?,?)""",
                (
                    s["device"],
                    s["run"],
                    source,
                    s["title"],
                    "open",
                    report,
                    raw,
                    json.dumps(["建单 · " + s["title"]]),
                ),
            ).lastrowid
        return self.get(key)

    def change(self, key, action, raw=None):
        with closing(self.archive.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            t = self.get(key)
            if action == "delete":
                db.execute("DELETE FROM tickets WHERE id=?", (key,))
                return {"deleted": key}
            if t["status"] == "open" and action == "review":
                state, text = "review", "开始排查，等待同轮次复核日志"
            elif t["status"] == "review" and action == "retest":
                s = select_session(raw, t["device"], t["run"])
                before = select_session(t["retest"] or t["raw"], t["device"], t["run"])
                if before["target"] and s["target"] != before["target"]:
                    raise ValueError("目标版本与原工单不符")

                # Compare complete event identity, not arrival order or input line numbers.
                def events(row):
                    return {(e["seq"], e["kind"], e["version"]) for e in row["events"]}

                if not events(before).issubset(events(s)):
                    raise ValueError("补录不能抹去原始证据；新轮次请单独建单")
                state = "closed" if s["state"] == "ok" else "review"
                text = (
                    "复核 · "
                    + s["title"]
                    + ("，已关闭" if state == "closed" else "，继续排查")
                )
            elif t["status"] == "review" and action == "archive":
                state, text = "archived", "保留原判定，已归档（不计为已确认）"
            else:
                raise ValueError("不支持的工单状态变化")
            db.execute(
                """UPDATE tickets SET status=?,logbook=?,updated=CURRENT_TIMESTAMP,
                       retest=COALESCE(?,retest) WHERE id=?""",
                (
                    state,
                    json.dumps(t["timeline"] + [text]),
                    raw if action == "retest" else None,
                    key,
                ),
            )
        return self.get(key)
