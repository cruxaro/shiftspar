import json
import os
import sqlite3
from collections import defaultdict
from contextlib import closing, contextmanager

from .domain import (
    DomainError,
    Layout,
    Maintenance,
    Plan,
    Reading,
    advance,
    canonical,
    fingerprint,
    new_state,
)
from .plan import solve

SCHEMA = """
CREATE TABLE layout (id INTEGER PRIMARY KEY CHECK(id=1), config TEXT NOT NULL) STRICT;
CREATE TABLE reading (
 id TEXT PRIMARY KEY, asset TEXT NOT NULL, minute INTEGER NOT NULL, signal TEXT NOT NULL,
 explanation TEXT NOT NULL, UNIQUE(asset,minute)
) STRICT;
CREATE TABLE state (asset TEXT PRIMARY KEY, value TEXT NOT NULL) STRICT;
CREATE TABLE maintenance (
 id TEXT PRIMARY KEY, asset TEXT NOT NULL, minute INTEGER NOT NULL, value TEXT NOT NULL
) STRICT;
CREATE TABLE scenario (
 id TEXT PRIMARY KEY, title TEXT NOT NULL, problem TEXT NOT NULL, inputs TEXT NOT NULL, result TEXT NOT NULL
) STRICT;
PRAGMA user_version=1;
"""
LIMIT = 20_000


class Workspace:
    def __init__(self, path):
        self.path = path.resolve()

    def init(self, layout):
        fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
        with closing(sqlite3.connect(self.path)) as cx, cx:
            cx.execute("PRAGMA journal_mode=WAL")
            cx.executescript(SCHEMA)
            cx.execute("INSERT INTO layout VALUES (1,?)", (layout.model_dump_json(),))
            cx.executemany(
                "INSERT INTO state VALUES (?,?)",
                [(asset.id, canonical(new_state())) for asset in layout.assets],
            )

    @contextmanager
    def connect(self, write=False):
        if not self.path.is_file() or self.path.stat().st_mode & 0o077:
            raise DomainError("initialize a private workspace with mode 0600")
        with (
            closing(sqlite3.connect(self.path.as_uri() + "?mode=rw", timeout=4, uri=True)) as cx,
            cx,
        ):
            cx.row_factory = sqlite3.Row
            cx.execute("PRAGMA synchronous=FULL")
            if cx.execute("PRAGMA user_version").fetchone()[0] != 1:
                raise DomainError("unknown workspace version")
            cx.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield cx

    def layout(self):
        with self.connect() as cx:
            return layout_from(cx)

    def ingest(self, readings):
        if not 1 <= len(readings) <= 1000:
            raise DomainError("supply one to 1000 readings per atomic batch")
        ordered = defaultdict(list)
        for raw in readings:
            reading = Reading.model_validate(raw)
            ordered[reading.asset].append(reading)
        duplicates = 0
        added = 0
        rebuilt = []
        with self.connect(write=True) as cx:
            states = {
                row["asset"]: json.loads(row["value"]) for row in cx.execute("SELECT * FROM state")
            }
            if set(ordered) - states.keys():
                raise DomainError("unknown equipment identifier")
            for asset, items in ordered.items():
                state = states[asset]
                count = cx.execute(
                    "SELECT count(*) FROM reading WHERE asset=?", (asset,)
                ).fetchone()[0]
                inserted = []
                for item in sorted(items, key=lambda row: row.minute):
                    content = item.model_dump(mode="json")
                    rendered = canonical(content)
                    existing = cx.execute(
                        "SELECT signal FROM reading WHERE id=? OR (asset=? AND minute=?)",
                        (item.id, asset, item.minute),
                    ).fetchone()
                    if existing is not None:
                        if existing["signal"] != rendered:
                            raise DomainError(
                                "reading ID or equipment minute conflicts with stored data"
                            )
                        duplicates += 1
                        continue
                    if count >= LIMIT:
                        raise DomainError("asset telemetry limit reached")
                    cx.execute(
                        "INSERT INTO reading VALUES (?,?,?,?,'{}')",
                        (item.id, asset, item.minute, rendered),
                    )
                    count += 1
                    inserted.append(content)
                if not inserted:
                    continue
                added += len(inserted)
                if state["minute"] is not None and inserted[0]["minute"] <= state["minute"]:
                    state = new_state()
                    inserted = [
                        json.loads(row["signal"])
                        for row in cx.execute(
                            "SELECT signal FROM reading WHERE asset=? ORDER BY minute", (asset,)
                        )
                    ]
                    rebuilt.append(asset)
                for row in inserted:
                    explanation = advance(state, row)
                    cx.execute(
                        "UPDATE reading SET explanation=? WHERE id=?",
                        (canonical(explanation), row["id"]),
                    )
                cx.execute("UPDATE state SET value=? WHERE asset=?", (canonical(state), asset))
        return {"added": added, "duplicates": duplicates, "rebuilt": sorted(rebuilt)}

    def snapshot(self, at=None):
        if at is not None and not 0 <= at <= 10_000_000:
            raise DomainError("replay minute is outside the supported range")
        with self.connect() as cx:
            layout = layout_from(cx)
            if at is None:
                states = {
                    r["asset"]: json.loads(r["value"]) for r in cx.execute("SELECT * FROM state")
                }
                at = max(
                    (s["minute"] for s in states.values() if s["minute"] is not None), default=0
                )
            else:
                states = {asset.id: new_state() for asset in layout.assets}
                for row in cx.execute(
                    "SELECT signal FROM reading WHERE minute<=? ORDER BY asset,minute", (at,)
                ):
                    reading = json.loads(row["signal"])
                    advance(states[reading["asset"]], reading)
        for state in states.values():
            if state["latest"] and at - state["minute"] > 5:
                state["latest"]["status"] = "STALE"
        return layout, states, at

    def equipment(self, asset):
        with self.connect() as cx:
            item = next((row for row in layout_from(cx).assets if row.id == asset), None)
            if item is None:
                raise DomainError("unknown equipment identifier")
            recent = [
                json.loads(r["explanation"])
                for r in cx.execute(
                    "SELECT explanation FROM reading WHERE asset=? ORDER BY minute DESC LIMIT 32",
                    (asset,),
                )
            ]
            history = [
                json.loads(r["value"])
                for r in cx.execute(
                    "SELECT value FROM maintenance WHERE asset=? ORDER BY minute DESC LIMIT 100",
                    (asset,),
                )
            ]
        return item, recent, history

    def maintenance(self, item: Maintenance):
        data = item.model_dump(mode="json")
        ref = fingerprint(data)[:24]
        with self.connect(write=True) as cx:
            if not cx.execute("SELECT 1 FROM state WHERE asset=?", (item.asset,)).fetchone():
                raise DomainError("unknown equipment identifier")
            cx.execute(
                "INSERT OR IGNORE INTO maintenance VALUES (?,?,?,?)",
                (ref, item.asset, item.minute, canonical(data)),
            )
        return ref

    def evaluate(self, plan: Plan):
        layout, states, _ = self.snapshot(plan.as_of)
        result = solve(layout, states, plan)
        data = plan.model_dump(mode="json")
        ref = fingerprint([data, states, result])[:28]
        with self.connect(write=True) as cx:
            cx.execute(
                "INSERT OR IGNORE INTO scenario VALUES (?,?,?,?,?)",
                (ref, plan.title, canonical(data), canonical(states), canonical(result)),
            )
        return ref, result

    def scenarios(self):
        with self.connect() as cx:
            return [
                unpack(row)
                for row in cx.execute("SELECT * FROM scenario ORDER BY rowid DESC LIMIT 80")
            ]

    def scenario(self, ref):
        with self.connect() as cx:
            row = cx.execute("SELECT * FROM scenario WHERE id=?", (ref,)).fetchone()
        if row is None:
            raise DomainError("no such scenario")
        return unpack(row)

    def replay(self, ref):
        row = self.scenario(ref)
        if fingerprint([row["problem"], row["inputs"], row["result"]])[:28] != ref:
            return False
        plan = Plan.model_validate(row["problem"])
        if row["title"] != plan.title:
            return False
        return canonical(solve(self.layout(), row["inputs"], plan)) == canonical(row["result"])


def layout_from(cx):
    return Layout.model_validate_json(
        cx.execute("SELECT config FROM layout WHERE id=1").fetchone()[0]
    )


def unpack(row):
    return dict(row) | {key: json.loads(row[key]) for key in ("problem", "inputs", "result")}
