"""Application API shared by HTTP clients and tests."""

from .assistant import investigate, markdown, model_status, retrieve
from .history import history
from .model import route
from .stream import installed, lab
from .tools import inspect_log

POST_PATHS = {
    "/api/" + name
    for name in (
        "analyze",
        "route",
        "investigate",
        "knowledge",
        "save",
        "snapshot",
        "delete",
        "compare",
        "start",
        "stop",
    )
}


def capabilities():
    return {"model": model_status(), "mqtt": installed()}


def dispatch(path, payload, archive=None, stream=lab):
    if not isinstance(payload, dict) or path not in POST_PATHS:
        raise ValueError("请求无效")
    if path in (
        "/api/save",
        "/api/snapshot",
        "/api/delete",
        "/api/compare",
        "/api/investigate",
    ):
        archive = archive or history()
    if path == "/api/save":
        return archive.save(
            payload.get("log"), payload.get("title"), payload.get("source")
        )
    if path == "/api/snapshot":
        return archive.get(payload.get("id"))
    if path == "/api/delete":
        return archive.delete(payload.get("id"))
    if path == "/api/compare":
        return {"changes": archive.compare(payload.get("before"), payload.get("after"))}
    if path == "/api/start":
        stream.start(payload.get("mode"), payload.get("delay", 0.35))
        return stream.snapshot()
    if path == "/api/stop":
        stream.cancel()
        return stream.snapshot()
    if path == "/api/knowledge":
        query = payload.get("query")
        if not isinstance(query, str) or len(query) > 240:
            raise ValueError("请输入不超过 240 字的检索词")
        from .assistant import BOOKS

        return {"books": retrieve(query) if query.strip() else BOOKS}
    sessions = inspect_log(payload.get("log"))
    if path == "/api/analyze":
        return {"sessions": sessions}
    for record in sessions:
        if (record["device"], record["run"]) != (
            payload.get("device"),
            payload.get("run"),
        ):
            continue
        if path == "/api/route":
            return route(record, payload.get("question"))
        result = investigate(
            record,
            payload.get("question", ""),
            payload.get("source", "import"),
            payload.get("done", []),
            payload.get("use_model", True),
            archive,
        )
        return {**result, "report": markdown(record, result)}
    raise ValueError("找不到该设备轮次")
