import argparse
import os
import sqlite3
import sys
from pathlib import Path

from pydantic import ValidationError
from waitress import serve

from .demo import demo
from .domain import DomainError, Layout, Maintenance, Plan, canonical, decode
from .mqtt import subscribe
from .store import Workspace
from .web import app_for


def document(path):
    with path.open("rb") as stream:
        return decode(stream.read(1_048_577))


def main():
    parser = argparse.ArgumentParser(prog="shiftspar")
    parser.add_argument("--db", type=Path, default=Path("shiftspar.sqlite"))
    cmds = parser.add_subparsers(dest="cmd", required=True)
    for name in ("init", "ingest", "scenario", "maintenance"):
        cmds.add_parser(name).add_argument("json", type=Path)
    cmds.add_parser("demo")
    cmds.add_parser("replay").add_argument("scenario")
    state = cmds.add_parser("state")
    state.add_argument("--minute", type=int)
    mqtt = cmds.add_parser("subscribe")
    mqtt.add_argument("--port", type=int, required=True)
    ui = cmds.add_parser("serve")
    ui.add_argument("--port", type=int, default=8052)
    args = parser.parse_args()
    store = Workspace(args.db)
    try:
        out = None
        match args.cmd:
            case "init":
                store.init(Layout.model_validate(document(args.json)))
            case "demo":
                out = demo(store)
            case "ingest":
                data = document(args.json)
                if not isinstance(data, list):
                    raise DomainError("ingest expects a JSON array")
                out = store.ingest(data)
            case "maintenance":
                out = {
                    "maintenance": store.maintenance(
                        Maintenance.model_validate(document(args.json))
                    )
                }
            case "state":
                _layout, states, at = store.snapshot(args.minute)
                out = {"minute": at, "states": states}
            case "scenario":
                ref, data = store.evaluate(Plan.model_validate(document(args.json)))
                out = {"scenario": ref, "result": data}
            case "replay":
                matched = store.replay(args.scenario)
                print(canonical({"matches": matched}))
                return 0 if matched else 2
            case "subscribe":
                subscribe(
                    store,
                    args.port,
                    os.environ.get("SHIFTSPAR_MQTT_USER"),
                    os.environ.get("SHIFTSPAR_MQTT_PASSWORD"),
                )
            case "serve":
                secret = os.environ.get("SHIFTSPAR_SESSION_KEY", "")
                access = os.environ.get("SHIFTSPAR_ACCESS_TOKEN", "")
                if (
                    not 1024 <= args.port <= 65535
                    or min(len(secret), len(access)) < 32
                    or secret == access
                ):
                    raise DomainError(
                        "set distinct credentials of at least 32 characters and choose a valid port"
                    )
                serve(
                    app_for(store, access, secret),
                    host="127.0.0.1",
                    port=args.port,
                    threads=2,
                    connection_limit=20,
                    max_request_body_size=32768,
                    channel_timeout=15,
                )
        if out is not None:
            print(canonical(out))
        return 0
    except (DomainError, ValidationError, OSError, sqlite3.Error) as exc:
        print(f"shiftspar: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
