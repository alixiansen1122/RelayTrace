"""Parse event streams; determine observed state without consulting the classifier."""

import re
from collections import defaultdict
from dataclasses import asdict, dataclass

ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,39}")
VERSIONED = {"START", "BOOT", "ACK"}
EVENTS = VERSIONED | {
    "DOWNLOAD",
    "TIMEOUT",
    "RETRY",
    "VERIFY_OK",
    "VERIFY_FAIL",
    "ROLLBACK",
}
MAX_BYTES = 256 * 1024
MAX_EVENTS = 3000

# state, title, observation, next check. These are protocol facts, not root causes.
GUIDE = {
    "ack": (
        "waiting",
        "缺少平台确认",
        "设备已启动目标版本，当前日志没有同轮 ACK。",
        "按设备和轮次核对平台接收记录。先补齐上报链路的证据，避免重复下发升级。",
    ),
    "download": (
        "waiting",
        "下载超时未闭环",
        "出现 TIMEOUT，后续未看到校验、启动或确认记录。",
        "核对下载进度、重试次数和链路日志。单次超时无法证明网络故障。",
    ),
    "rollback": (
        "failed",
        "设备发生回滚",
        "本轮记录到明确的 ROLLBACK 事件。",
        "保存启动日志，核对活动分区、复位原因与旧版本能否正常启动。",
    ),
    "verify": (
        "failed",
        "固件校验失败",
        "设备明确上报 VERIFY_FAIL。",
        "比对升级包清单与设备型号，核对传输字节数、包标识和校验记录。",
    ),
    "version": (
        "failed",
        "启动版本不符",
        "BOOT 报告的版本与本轮 START 的目标版本不一致。",
        "核对分区选择、固件清单和启动版本来源，确认本轮实际加载的镜像。",
    ),
    "conflict": (
        "review",
        "事件相互矛盾",
        "同轮出现序号冲突、终态冲突或不符合协议的事件顺序。",
        "分别导出平台与设备原始记录，核对轮次、序号分配及重放策略。不要覆盖冲突行。",
    ),
    "partial": (
        "review",
        "日志不足",
        "缺少起始记录或关键前置事件，无法还原完整升级过程。",
        "按设备及轮次补齐 START、BOOT 和平台 ACK，确认采集窗口。",
    ),
    "running": (
        "waiting",
        "升级进行中",
        "尚未观察到启动、确认或失败终态。",
        "获取后续事件并重放，不根据当前快照判超时。",
    ),
    "ok": (
        "ok",
        "升级已确认",
        "启动版本、目标版本和平台确认版本一致，事件顺序符合约定。",
        "保留本轮记录。若界面仍显示旧状态，核对查询轮次与缓存更新时间。",
    ),
}


@dataclass(frozen=True, order=True)
class Event:
    seq: int
    kind: str
    version: str = ""


def parse(log):
    if not isinstance(log, str) or len(log.encode("utf8")) > MAX_BYTES:
        raise ValueError("请输入不超过 256 KiB 的 UTF-8 文本")
    groups = defaultdict(dict)
    count = 0
    for line, raw in enumerate(log.splitlines(), 1):
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        count += 1
        if count > MAX_EVENTS:
            raise ValueError("单次最多接收 3000 条事件")
        parts = raw.split()
        if len(parts) not in (4, 5):
            raise ValueError(f"第 {line} 行：应有 4 或 5 列")
        device, run, seq, kind, *version = parts
        if (
            not ID.fullmatch(device)
            or not ID.fullmatch(run)
            or not re.fullmatch(r"[1-9][0-9]{0,6}", seq)
        ):
            raise ValueError(f"第 {line} 行：设备、轮次或序号格式错误")
        if kind not in EVENTS:
            raise ValueError(f"第 {line} 行：未知事件")
        if (kind in VERSIONED) != bool(version) or (
            version and not ID.fullmatch(version[0])
        ):
            raise ValueError(f"第 {line} 行：仅 START、BOOT、ACK 必须附版本")
        event = Event(int(seq), kind, *version)
        groups[device, run].setdefault(event, []).append(line)
    if not count:
        raise ValueError("没有可分析的事件")
    return groups


def classify(events):
    kinds = [e.kind for e in events]
    if len({e.seq for e in events}) != len(events):
        return "conflict"
    if any(
        kinds.count(k) > 1 for k in VERSIONED | {"VERIFY_OK", "VERIFY_FAIL", "ROLLBACK"}
    ):
        return "conflict"
    if "START" not in kinds:
        return "partial"
    if kinds[0] != "START":
        return "conflict"
    if any(k in ("ACK", "ROLLBACK", "VERIFY_FAIL") for k in kinds[:-1]):
        return "conflict"
    if "VERIFY_OK" in kinds and "VERIFY_FAIL" in kinds:
        return "conflict"
    if "VERIFY_OK" in kinds and any(
        k in ("TIMEOUT", "DOWNLOAD", "RETRY")
        for k in kinds[kinds.index("VERIFY_OK") + 1 :]
    ):
        return "conflict"
    if "BOOT" in kinds:
        boot = events[kinds.index("BOOT")]
        if any(k not in ("ACK", "ROLLBACK") for k in kinds[kinds.index("BOOT") + 1 :]):
            return "conflict"
        if kinds[-1] == "ROLLBACK":
            return "rollback"
        if kinds[-1] == "ACK" and events[-1].version != boot.version:
            return "conflict"
        if boot.version != events[0].version:
            return "version"
        return "ok" if kinds[-1] == "ACK" else "ack"
    if "ACK" in kinds:
        return "partial"
    if "ROLLBACK" in kinds:
        return "rollback"
    if "VERIFY_FAIL" in kinds:
        return "verify"
    if "TIMEOUT" in kinds and "VERIFY_OK" not in kinds:
        return "download"
    return "running"


def analyze(log):
    sessions = []
    for (device, run), rows in sorted(parse(log).items()):
        events = sorted(rows)
        code = classify(events)
        state, title, fact, check = GUIDE[code]
        sessions.append(
            {
                "device": device,
                "run": run,
                "code": code,
                "state": state,
                "title": title,
                "fact": fact,
                "check": check,
                "target": next((e.version for e in events if e.kind == "START"), None)
                if sum(e.kind == "START" for e in events) == 1
                else None,
                "duplicates": sum(len(lines) - 1 for lines in rows.values()),
                "events": [dict(**asdict(e), lines=rows[e]) for e in events],
            }
        )
    return sessions
