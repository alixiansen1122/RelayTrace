"""A bounded MQTT 3.1.1 lab. Only subscriber callbacks can add incoming events."""

import asyncio
import uuid
from collections import defaultdict
from datetime import UTC, datetime
from importlib.util import find_spec
from itertools import zip_longest
from pathlib import Path
from threading import Event, RLock, Thread

from .engine import analyze, parse
from .history import summarize

SAMPLES = Path(__file__).resolve().parent.parent / "samples"
MODES = ("fleet", "late", "conflict")


def schedule(mode):
    if mode not in MODES:
        raise ValueError("未知模拟场景")
    groups = defaultdict(list)
    for row in (SAMPLES / "fleet.log").read_text(encoding="utf8").splitlines():
        if row and not row.startswith("#"):
            groups[tuple(row.split()[:2])].append(row)
    if mode == "late":
        return groups["NX-1042", "R208"] + [
            (SAMPLES / "late-ack.log").read_text(encoding="utf8").strip()
        ]
    if mode == "conflict":
        return groups["NX-1073", "R208"]
    return [row for step in zip_longest(*groups.values()) for row in step if row]


def installed():
    return bool(find_spec("amqtt") and find_spec("paho"))


class Lab:
    def __init__(self):
        self.on_change = None
        self.lock = RLock()
        self.worker = None
        self.stop = Event()
        self.phase = "idle"
        self.mode = "fleet"
        self.error = ""
        self.sent = self.expected = self.port = 0
        self.topic = ""
        self.rows = []

    def _notify(self):
        callback = self.on_change
        if callback:
            callback()

    def start(self, mode, delay):
        rows = schedule(mode)
        if not installed():
            raise ValueError("MQTT 未安装，请按 README 安装 requirements.txt")
        if type(delay) not in (int, float) or not 0.03 <= delay <= 2:
            raise ValueError("消息间隔必须在 0.03 到 2 秒之间")
        with self.lock:
            if self.worker and self.worker.is_alive():
                raise ValueError("已有模拟任务正在运行")
            self.stop.clear()
            self.phase = "starting"
            self.error = ""
            self.sent = self.port = 0
            self.rows = []
            self.mode = mode
            self.expected = len(rows)
            self.topic = "relaytrace/" + uuid.uuid4().hex[:10]
            self.worker = Thread(target=self._run, args=(rows, delay), daemon=True)
            self.worker.start()
            self._notify()

    def cancel(self):
        self.stop.set()

    def close(self):
        self.cancel()
        if self.worker:
            self.worker.join(5)

    def snapshot(self):
        with self.lock:
            rows = self.rows.copy()
            data = {
                "phase": self.phase,
                "mode": self.mode,
                "error": self.error,
                "sent": self.sent,
                "expected": self.expected,
                "port": self.port,
                "rows": rows,
                "topic": self.topic,
                "installed": installed(),
            }
        raw = "\n".join(r["line"] for r in rows)
        data["sessions"] = summarize(analyze(raw)) if raw else []
        return data

    def _run(self, rows, delay):
        try:
            asyncio.run(self._broker(rows, delay))
            with self.lock:
                self.phase = "stopped" if self.stop.is_set() else "complete"
        except Exception as exc:  # noqa: BLE001 - worker must always publish a terminal state
            with self.lock:
                self.phase = "failed"
                self.error = (
                    f"消息服务异常：{type(exc).__name__}，请检查依赖和本机端口。"
                )

        finally:
            self._notify()

    async def _broker(self, rows, delay):
        from amqtt.broker import Broker

        broker = Broker(
            {
                "listeners": {
                    "default": {
                        "type": "tcp",
                        "bind": "127.0.0.1:0",
                        "max_connections": 8,
                    }
                },
                "plugins": {
                    "amqtt.plugins.authentication.AnonymousAuthPlugin": {
                        "allow_anonymous": True
                    }
                },
            }
        )
        await broker.start()
        try:
            # aMQTT 0.11.3 does not expose an accessor for an ephemeral port.
            port = broker._servers["default"].instance.sockets[0].getsockname()[1]
            with self.lock:
                self.port = port
            await asyncio.to_thread(self._exchange, rows, delay)
        finally:
            await broker.shutdown()

    def _exchange(self, rows, delay):
        import paho.mqtt.client as mqtt

        sub = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, protocol=mqtt.MQTTv311)
        pub = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, protocol=mqtt.MQTTv311)
        ready = Event()
        received = Event()
        pending = list(rows)

        def on_message(client, userdata, message):
            if message.retain or len(message.payload) > 256:
                return
            try:
                line = message.payload.decode("ascii")
                parse(line)
            except ValueError:
                return
            with self.lock:
                if not pending or line != pending[0] or len(self.rows) >= self.sent:
                    return
                pending.pop(0)
                self.rows.append(
                    {
                        "line": line,
                        "at": datetime.now(UTC).isoformat(timespec="milliseconds"),
                    }
                )
                received.set()
                self._notify()

        def on_subscribe(client, userdata, mid, reasons, properties):
            if reasons and not reasons[0].is_failure:
                ready.set()

        sub.on_message = on_message
        sub.on_subscribe = on_subscribe
        sub.on_connect = lambda client, *_: client.subscribe(self.topic, qos=1)
        try:
            for client in (sub, pub):
                client.connect("127.0.0.1", self.port, 15)
                client.loop_start()
            if not ready.wait(4):
                raise TimeoutError("subscription")
            with self.lock:
                self.phase = "running"
                self._notify()
            for i, row in enumerate(rows):
                pause = delay * (4 if self.mode == "late" and i == len(rows) - 1 else 1)
                if self.stop.wait(pause):
                    break
                received.clear()
                with self.lock:
                    self.sent += 1
                token = pub.publish(self.topic, row.encode("ascii"), qos=1)
                token.wait_for_publish(3)
                if not token.is_published() or not received.wait(3):
                    raise TimeoutError("delivery")
        finally:
            for client in (pub, sub):
                client.disconnect()
                client.loop_stop()


lab = Lab()
