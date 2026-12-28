"""Counterfactual tests on isolated copies of a synthetic upgrade, never a real device."""

from dataclasses import dataclass
from random import Random
from time import perf_counter

from .engine import GUIDE, ID, analyze


@dataclass(frozen=True)
class Case:
    key: str
    group: str
    name: str
    expected: str
    operations: tuple
    duplicates: int = 0


# The oracle is specified here, independently of the production classifier.
CASES = [
    Case("control", "基准", "完整事件链", "ok", ()),
    Case("shuffle", "传输", "乱序到达", "ok", ("shuffle",)),
    Case("dup_boot", "传输", "启动事件重发", "ok", ("copy:4",), 1),
    Case("dup_ack", "传输", "确认消息重发", "ok", ("copy:5",), 1),
    Case("drop_ack", "传输", "丢失平台确认", "ack", ("drop:5",)),
    Case("drop_boot", "传输", "缺少启动事件", "partial", ("drop:4",)),
    Case("drop_start", "传输", "采集窗口缺开头", "partial", ("drop:1",)),
    Case("timeout", "传输", "下载中断", "download", ("cut:2", "3 TIMEOUT")),
    Case(
        "retry",
        "传输",
        "重试后恢复",
        "ok",
        ("cut:2", "3 TIMEOUT", "4 RETRY", "5 VERIFY_OK", "6 BOOT @", "7 ACK @"),
    ),
    Case("verify", "固件", "验包失败", "verify", ("cut:2", "3 VERIFY_FAIL")),
    Case("rollback", "固件", "启动后回滚", "rollback", ("cut:4", "5 ROLLBACK")),
    Case("wrong_boot", "固件", "启动到其他版本", "version", ("cut:3", "4 BOOT !")),
    Case("wrong_ack", "一致性", "平台确认版本错误", "conflict", ("cut:4", "5 ACK !")),
    Case("collision", "一致性", "同序号双终态", "conflict", ("5 ROLLBACK",)),
    Case("after_ack", "一致性", "确认后继续下载", "conflict", ("6 DOWNLOAD",)),
    Case("restart", "一致性", "复用升级轮次", "conflict", ("6 START @",)),
    Case(
        "early_ack",
        "一致性",
        "启动前确认",
        "conflict",
        ("cut:3", "4 ACK @", "5 BOOT @"),
    ),
    Case("stall", "固件", "校验完成尚未启动", "running", ("cut:3",)),
]
CATALOG = {c.key: c for c in CASES}


def catalog():
    return [
        {
            "key": c.key,
            "name": c.name,
            "group": c.group,
            "expected": c.expected,
            "expectation": GUIDE[c.expected][1],
        }
        for c in CASES
    ]


def run_suite(keys, seed=42, version="2.4.1", repeat=1):
    if not isinstance(keys, list) or not 1 <= len(keys) <= len(CASES):
        raise ValueError("请选择有效场景")
    if any(not isinstance(k, str) or k not in CATALOG for k in keys) or len(
        set(keys)
    ) != len(keys):
        raise ValueError("场景不存在或重复")
    if not isinstance(version, str) or not ID.fullmatch(version):
        raise ValueError("目标版本无效")
    if (
        type(seed) is not int
        or not 0 <= seed <= 999999
        or type(repeat) is not int
        or not 1 <= repeat <= 20
    ):
        raise ValueError("种子或重复次数越界")
    results = []
    started = perf_counter()
    for key in keys:
        c = CATALOG[key]
        for i in range(repeat):
            rng = Random(f"{key}:{seed + i}")
            original = ["1 START @", "2 DOWNLOAD", "3 VERIFY_OK", "4 BOOT @", "5 ACK @"]
            rows = original.copy()
            for op in c.operations:
                action, _, arg = op.partition(":")
                if action == "shuffle":
                    rng.shuffle(rows)
                    if rows == original:
                        rows.reverse()
                elif action == "copy":
                    rows.insert(rng.randrange(len(rows) + 1), original[int(arg) - 1])
                elif action == "drop":
                    rows.pop(int(arg) - 1)
                elif action == "cut":
                    rows = rows[: int(arg)]
                else:
                    rows.append(op)
            prefix = f"LAB-{key} T{seed + i}"
            alt = "old" if version != "old" else "other"
            raw = "\n".join(
                f"{prefix} {r.replace('@', version).replace('!', alt)}" for r in rows
            )
            s = analyze(raw)[0]
            results.append(
                {
                    "key": key,
                    "name": c.name,
                    "group": c.group,
                    "seed": seed + i,
                    "expected": c.expected,
                    "actual": s["code"],
                    "title": s["title"],
                    "expected_title": GUIDE[c.expected][1],
                    "passed": s["code"] == c.expected
                    and s["duplicates"] == c.duplicates,
                    "duplicates": s["duplicates"],
                    "expected_duplicates": c.duplicates,
                    "log": raw,
                }
            )
    return {
        "cases": results,
        "passed": sum(r["passed"] for r in results),
        "total": len(results),
        "elapsed_ms": round((perf_counter() - started) * 1000, 2),
        "parameters": {
            "keys": keys,
            "seed": seed,
            "version": version,
            "repeat": repeat,
        },
    }
