"""Bounded, volatile HTTP device input. No connection to a production gateway."""

from datetime import UTC, datetime
from threading import RLock
from time import monotonic

from .engine import ID, MAX_BYTES, MAX_EVENTS, analyze, parse


class Inbox:
    def __init__(self, clock=monotonic):
        self.clock = clock
        self.lock = RLock()
        self.devices = {}
        self.rows = []
        self.size = 0

    def receive(self, device, model, battery, rssi, event):
        if not all(isinstance(x, str) and ID.fullmatch(x) for x in (device, model)):
            raise ValueError("设备编号与型号不符合协议")
        if (
            type(battery) is not int
            or not 0 <= battery <= 100
            or type(rssi) is not int
            or not -150 <= rssi <= 0
        ):
            raise ValueError("电量或信号强度越界")
        if event is not None:
            if (
                not isinstance(event, str)
                or not event.isascii()
                or not event.isprintable()
                or len(event) > 220
                or not event.strip()
                or event.lstrip().startswith("#")
            ):
                raise ValueError("一次只接收一条事件")
            event = " ".join(event.split())
            groups = parse(event)
            if next(iter(groups))[0] != device:
                raise ValueError("事件与设备编号不符")
        with self.lock:
            if device not in self.devices and len(self.devices) >= 500:
                raise ValueError("设备数超过限制")
            if event:
                if (
                    len(self.rows) >= MAX_EVENTS
                    or self.size + len(event) + 1 > MAX_BYTES
                ):
                    raise ValueError("接入缓冲区已满，请先导出并重启服务")
                self.rows.append(event)
                self.size += len(event) + 1
            self.devices[device] = {
                "device": device,
                "model": model,
                "battery": battery,
                "rssi": rssi,
                "seen": datetime.now(UTC).isoformat(),
                "tick": self.clock(),
            }
            return {"device": device, "accepted": True, "events": len(self.rows)}

    def snapshot(self):
        with self.lock:
            now = self.clock()
            devices = [
                {
                    "device": d["device"],
                    "model": d["model"],
                    "battery": d["battery"],
                    "rssi": d["rssi"],
                    "seen": d["seen"],
                    "online": now - d["tick"] < 60,
                }
                for d in self.devices.values()
            ]
            raw = "\n".join(self.rows)
        return {"devices": devices, "log": raw, "sessions": analyze(raw) if raw else []}
