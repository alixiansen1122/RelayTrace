"""Explicit, local snapshots. Store raw input once; derive and compare by stable key."""

import json
import os
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

from .engine import GUIDE, analyze

SOURCES = {
    "sample": "内置样例",
    "live": "MQTT 模拟",
    "import": "本地导入",
    "http": "HTTP 接入",
    "lab": "隔离实验",
}
LIMIT = 100


def summarize(sessions):
    return [
        {
            "device": s["device"],
            "run": s["run"],
            "code": s["code"],
            "state": s["state"],
            "target": s["target"],
        }
        for s in sessions
    ]


def changes(before, after):
    left, right = (
        {(s["device"], s["run"]): s for s in rows} for rows in (before, after)
    )
    result = []
    for device, run in sorted(set(left) | set(right)):
        a, b = left.get((device, run)), right.get((device, run))
        if a != b:
            result.append({"device": device, "run": run, "before": a, "after": b})
    return result


class History:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(exist_ok=True, parents=True)
        with closing(self.connect()) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS snapshots (
                 id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT NOT NULL,
                 source TEXT NOT NULL, title TEXT NOT NULL,
                 raw TEXT NOT NULL, summary TEXT NOT NULL)""")

    def connect(self):
        conn = sqlite3.connect(self.path, timeout=5)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA secure_delete=ON")
        return conn

    def save(self, raw, title, source):
        if (
            not isinstance(title, str)
            or not 1 <= len(title.strip()) <= 48
            or not title.isprintable()
        ):
            raise ValueError("快照名称须为 1–48 个可打印字符")
        if not isinstance(source, str) or source not in SOURCES:
            raise ValueError("快照来源无效")
        summary = json.dumps(summarize(analyze(raw)), ensure_ascii=False)
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT count(*) FROM snapshots").fetchone()[0] >= LIMIT:
                raise ValueError("已达 100 份上限，请先删除不用的快照")
            cursor = db.execute(
                "INSERT INTO snapshots (created,source,title,raw,summary) VALUES (?,?,?,?,?)",
                (
                    datetime.now(UTC).isoformat(),
                    source,
                    title.strip(),
                    raw,
                    summary,
                ),
            )
            return {"id": cursor.lastrowid}

    def get(self, key):
        if type(key) is not int or not 0 < key < 2**63:
            raise ValueError("快照编号无效")
        with closing(self.connect()) as db:
            row = db.execute("SELECT * FROM snapshots WHERE id=?", (key,)).fetchone()
            if not row:
                raise ValueError("找不到快照，可能已删除")
            return {**dict(row), "summary": json.loads(row["summary"])}

    def delete(self, key):
        self.get(key)
        with closing(self.connect()) as db, db:
            db.execute("DELETE FROM snapshots WHERE id=?", (key,))
        return {"deleted": key}

    def overview(self):
        result = []
        with closing(self.connect()) as db:
            for row in db.execute(
                "SELECT id,created,title,source,summary FROM snapshots ORDER BY id DESC"
            ):
                sessions = json.loads(row["summary"])
                result.append(
                    {
                        "id": row["id"],
                        "created": row["created"],
                        "title": row["title"],
                        "source": row["source"],
                        "total": len(sessions),
                        "counts": Counter(s["state"] for s in sessions),
                        "reasons": Counter(
                            GUIDE[s["code"]][1] for s in sessions if s["state"] != "ok"
                        ),
                    }
                )
        return result

    def compare(self, before, after):
        a, b = self.get(before), self.get(after)
        if a["source"] != b["source"]:
            raise ValueError("只能比较相同来源的快照")
        return changes(a["summary"], b["summary"])

    def previous(self, device, run, source):
        with closing(self.connect()) as db:
            rows = db.execute(
                "SELECT id,created,summary FROM snapshots WHERE source=? ORDER BY id DESC",
                (source,),
            )
            for row in rows:
                for s in json.loads(row["summary"]):
                    if s["device"] == device and s["run"] == run:
                        return {
                            "id": row["id"],
                            "title": GUIDE[s["code"]][1],
                            "created": row["created"],
                        }
        return None


@lru_cache(maxsize=1)
def history():
    return History(
        os.getenv("RELAY_DB") or Path.home() / ".relaytrace" / "history.sqlite3"
    )
