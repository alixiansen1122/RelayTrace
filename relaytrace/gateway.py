"""Local FastAPI application. All mutation endpoints are same-origin only."""

import asyncio
import json
import os
import re
import socket
import sqlite3
import webbrowser
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from . import __version__
from .devices import Inbox
from .experiments import catalog, run_suite
from .history import history
from .knowledge import MAX_UPLOAD, Library
from .model import evaluate
from .service import POST_PATHS, capabilities, dispatch
from .stream import SAMPLES, lab
from .tickets import Tickets, select_session

WEB = Path(__file__).resolve().parent.parent / "web"
UI = [
    "index.html",
    "app.js",
    "style.css",
    "studio.js",
    "studio.css",
    "ui/console.js",
    "ui/console.css",
]


class DeviceEvent(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    device: str
    model: str
    battery: int
    rssi: int
    event: str | None = None


class Suite(BaseModel):
    keys: list[str]
    version: str = "2.4.1"
    seed: int = Field(default=42, ge=0, le=999999)
    repeat: int = Field(default=1, ge=1, le=20)


def allowed(headers, port):
    names = {f"localhost:{port}", f"127.0.0.1:{port}"}
    return headers.get("host") in names and headers.get("origin") in {
        None,
        *("http://" + h for h in names),
    }


def make_app(port=8787, archive=None, stream=lab):
    store = archive or history()
    library, tickets, inbox = Library(store), Tickets(store), Inbox()
    waiting = set()

    def signal():
        for event in tuple(waiting):
            event.set()

    @asynccontextmanager
    async def lifespan(app):
        loop = asyncio.get_running_loop()
        stream.on_change = lambda: loop.call_soon_threadsafe(signal)
        try:
            yield
        finally:
            stream.on_change = None
            await run_in_threadpool(stream.close)

    app = FastAPI(
        title="RelayTrace",
        version=__version__,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
    )

    @app.middleware("http")
    async def local(request: Request, call_next):
        headers = request.headers
        path = request.url.path
        error = None
        if not allowed(headers, port):
            error = 403, "仅允许本机同源访问"
        elif request.method == "POST":
            is_file = path == "/api/documents"
            mime = "multipart/form-data" if is_file else "application/json"
            size = headers.get("content-length", "")
            limit = MAX_UPLOAD + 65536 if is_file else 655360
            if headers.get("content-type", "").split(";")[0].lower() != mime:
                error = 415, "请求类型错误"
            elif (
                not re.fullmatch(r"[0-9]{1,7}", size)
                or int(size) > limit
                or "transfer-encoding" in headers
            ):
                error = 413, "请求体过大或长度无效"
        response = (
            JSONResponse({"error": error[1]}, error[0])
            if error
            else await call_next(request)
        )
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "object-src 'none'; frame-ancestors 'none'; base-uri 'none'; "
            f"connect-src 'self' ws://127.0.0.1:{port} ws://localhost:{port}"
        )
        return response

    @app.exception_handler(ValueError)
    async def invalid(request, exc):
        if isinstance(exc, (UnicodeError, json.JSONDecodeError)):
            return JSONResponse({"error": "不是有效 UTF-8 JSON"}, 400)
        return JSONResponse({"error": str(exc)}, 400)

    @app.exception_handler(sqlite3.Error)
    async def storage_error(request, exc):
        return JSONResponse({"error": "SQLite 读写失败，请检查本地目录权限"}, 503)

    @app.get("/api/info")
    def info():
        return dict(
            **capabilities(), version=__version__, dense=bool(os.getenv("RELAY_BGE"))
        )

    @app.get("/api/demo")
    def demo():
        return {
            k: (SAMPLES / f"{n}.log").read_text(encoding="utf8")
            for k, n in (("log", "fleet"), ("extra", "late-ack"))
        }

    @app.get("/api/eval")
    def evaluation():
        return evaluate()

    @app.get("/api/history")
    def snapshots():
        return {"snapshots": store.overview()}

    @app.get("/api/live")
    def current():
        return stream.snapshot()

    @app.post("/api/ingest")
    async def ingest(data: DeviceEvent):
        result = inbox.receive(**data.model_dump())
        signal()
        return result

    @app.get("/api/devices")
    def devices():
        return inbox.snapshot()

    @app.websocket("/ws")
    async def ws(socket: WebSocket):
        if not allowed(socket.headers, port):
            await socket.close(code=1008)
            return
        await socket.accept()
        ready = asyncio.Event()
        waiting.add(ready)

        async def listen():
            while True:
                msg = await socket.receive()
                if msg["type"] == "websocket.disconnect":
                    ready.set()
                    return

        listener = asyncio.create_task(listen())
        try:
            while not listener.done():
                ready.clear()
                await socket.send_json(
                    {"live": stream.snapshot(), "external": inbox.snapshot()}
                )
                try:
                    await asyncio.wait_for(ready.wait(), 10)
                except TimeoutError:
                    pass
        except (WebSocketDisconnect, RuntimeError, OSError):
            pass
        finally:
            waiting.discard(ready)
            listener.cancel()
            await asyncio.gather(listener, return_exceptions=True)

    @app.get("/api/scenarios")
    def cases():
        return catalog()

    @app.post("/api/experiments")
    def experiments(data: Suite):
        return run_suite(**data.model_dump())

    @app.get("/api/documents")
    def documents():
        return library.list()

    @app.post("/api/documents")
    def upload(file: UploadFile):
        return library.add(file.filename or "", file.file.read(MAX_UPLOAD + 1))

    @app.delete("/api/documents/{key}")
    def remove(key: int):
        return library.remove(key)

    @app.get("/api/search")
    def search(q: str):
        return library.search(q)

    @app.get("/api/tickets")
    def all_tickets():
        return tickets.all()

    @app.get("/api/tickets/{key}")
    def ticket(key: int):
        return tickets.get(key)

    @app.post("/api/tickets/{key}")
    def change(key: int, data: dict):
        return tickets.change(key, data.get("action"), data.get("log"))

    def create_ticket(data):
        s = select_session(data.get("log"), data.get("device"), data.get("run"))
        result = dispatch("/api/investigate", data, store, stream)
        return tickets.create(s, result["source"], result["report"], data["log"])

    @app.post("/api/tickets")
    def save_ticket(data: dict):
        return create_ticket(data)

    async def execute(request: Request):
        try:
            payload = json.loads((await request.body()).decode("utf8"))
            json.dumps(payload, ensure_ascii=False).encode("utf8")
        except (ValueError, RecursionError) as exc:
            raise ValueError("无法解析 UTF-8 JSON") from exc
        return await run_in_threadpool(
            dispatch, request.url.path, payload, store, stream
        )

    for path in sorted(POST_PATHS):
        app.add_api_route(path, execute, methods=["POST"], name=path.split("/")[-1])

    @app.get("/{asset:path}", include_in_schema=False)
    def static(asset: str):
        file = asset or "index.html"
        if file not in UI:
            return JSONResponse({"error": "资源不存在"}, 404)
        return FileResponse(WEB / file)

    return app


def serve(port, launch):
    import uvicorn

    host = "0.0.0.0" if os.getenv("RELAY_CONTAINER") == "1" else "127.0.0.1"
    with socket.socket() as listener:
        listener.bind((host, port))
        actual = listener.getsockname()[1]
        config = uvicorn.Config(
            make_app(actual), log_level="warning", access_log=False, proxy_headers=False
        )
        server = uvicorn.Server(config)
        url = f"http://127.0.0.1:{actual}"
        print(f"RelayTrace {__version__}  {url}  |  Ctrl+C to stop", flush=True)
        if launch:
            import threading

            threading.Timer(0.8, webbrowser.open, args=(url,)).start()
        try:
            server.run(sockets=[listener])
        except KeyboardInterrupt:
            pass
