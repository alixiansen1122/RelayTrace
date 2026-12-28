import argparse
import json
from pathlib import Path

from .engine import MAX_BYTES, analyze
from .model import evaluate
from .server import serve


def main():
    parser = argparse.ArgumentParser(prog="python -m relaytrace")
    commands = parser.add_subparsers(dest="cmd", required=True)
    ui = commands.add_parser("serve")
    ui.add_argument("--port", type=int, default=8787)
    ui.add_argument("--open", action="store_true")
    report = commands.add_parser("report")
    report.add_argument("path", type=Path)
    report.add_argument("device")
    report.add_argument("run")
    report.add_argument("--question", default="")
    report.add_argument("--rules", action="store_true")
    ev = commands.add_parser("eval")
    ev.add_argument("--split", choices=["dev", "test"], default="test")
    log = commands.add_parser("analyze")
    log.add_argument("path", type=Path)
    args = parser.parse_args()
    try:
        if args.cmd == "serve":
            if not 0 <= args.port <= 65535:
                parser.error("invalid port")
            return serve(args.port, args.open)
        if args.cmd == "eval":
            out = evaluate(args.split)
        else:
            with args.path.open("rb") as stream:
                raw = stream.read(MAX_BYTES + 1).decode("utf-8-sig")
            if args.cmd == "report":
                from .service import dispatch

                result = dispatch(
                    "/api/investigate",
                    {
                        "log": raw,
                        "device": args.device,
                        "run": args.run,
                        "question": args.question,
                        "use_model": not args.rules,
                    },
                )
                print(result["report"])
                return
            out = analyze(raw)
        print(json.dumps(out, ensure_ascii=False, indent=2))
    except (OSError, ValueError) as err:
        parser.error(str(err))


if __name__ == "__main__":
    main()
