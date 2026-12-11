import hashlib
import json
import math
from collections import deque
from graphlib import CycleError, TopologicalSorter
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Key = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,39}$")]
Title = Annotated[str, StringConstraints(min_length=1, max_length=100)]
Tick = Annotated[int, Field(ge=0, le=10_000_000)]
Rate = Annotated[int, Field(ge=1, le=10000)]
BASELINE = 24


class DomainError(ValueError):
    pass


def canonical(value):
    return json.dumps(value, separators=(",", ":"), sort_keys=True, allow_nan=False)


def fingerprint(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def decode(raw, limit=1_048_576):
    if len(raw) > limit:
        raise DomainError("document exceeds the size limit")

    def unique(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise DomainError("duplicate properties in JSON document")
            obj[key] = value
        return obj

    def invalid(_):
        raise DomainError("non-finite JSON values are unsupported")

    try:
        return json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)
    except (ValueError, RecursionError, UnicodeError) as exc:
        raise DomainError("invalid JSON document") from exc


class Strict(BaseModel):
    model_config = ConfigDict(
        strict=True, extra="forbid", hide_input_in_errors=True, allow_inf_nan=False
    )


class Asset(Strict):
    id: Key
    title: Title
    zone: Key
    capacity: Rate


class Edge(Strict):
    source: Key
    target: Key
    capacity: Rate


class Layout(Strict):
    title: Title
    assets: list[Asset] = Field(min_length=1, max_length=16)
    edges: list[Edge] = Field(max_length=40)
    entry: list[Key] = Field(min_length=1, max_length=8)
    exit: list[Key] = Field(min_length=1, max_length=8)
    material_per_minute: Rate

    @model_validator(mode="after")
    def valid_graph(self):
        machines = {asset.id for asset in self.assets}
        if len(machines) != len(self.assets):
            raise ValueError("asset IDs must be unique")
        points = set(self.entry + self.exit)
        if (
            not points <= machines
            or len(set(self.entry)) != len(self.entry)
            or len(set(self.exit)) != len(self.exit)
        ):
            raise ValueError("invalid entry or exit asset IDs")
        graph = {machine: set() for machine in machines}
        for edge in self.edges:
            if edge.source not in graph or edge.target not in graph or edge.source == edge.target:
                raise ValueError("invalid material edge")
            if edge.source in graph[edge.target]:
                raise ValueError("duplicate material edge")
            graph[edge.target].add(edge.source)
        try:
            ordered = tuple(TopologicalSorter(graph).static_order())
        except CycleError as exc:
            raise ValueError("asset dependencies must form a directed acyclic graph") from exc
        reachable = set(self.entry)
        for node in ordered:
            if graph[node] & reachable:
                reachable.add(node)
        useful = set(self.exit)
        for node in reversed(ordered):
            if node in useful:
                useful.update(graph[node])
        if reachable & useful != machines:
            raise ValueError("each asset must lie on an entry-to-exit path")
        return self


class Reading(Strict):
    id: Key
    asset: Key
    minute: Tick
    mode: Literal["running", "stopped", "fault"]
    vibration: float = Field(ge=0, le=100)
    temperature: float = Field(ge=-30, le=250)


class Window(Strict):
    asset: Key
    start: int = Field(ge=0, le=24)
    stop: int = Field(ge=1, le=24)

    @model_validator(mode="after")
    def check_order(self):
        if self.stop <= self.start:
            raise ValueError("window end must follow the start")
        return self


class Task(Strict):
    id: Key
    asset: Key
    earliest: int = Field(ge=0, le=23)
    due: int = Field(ge=1, le=24)
    duration: int = Field(ge=1, le=12)
    crew: int = Field(ge=1, le=4)

    @model_validator(mode="after")
    def check_duration(self):
        if self.due - self.earliest < self.duration:
            raise ValueError("maintenance duration cannot fit the requested window")
        return self


class Plan(Strict):
    title: Title
    as_of: Tick
    horizon: int = Field(ge=1, le=24)
    crew: list[int] = Field(min_length=1, max_length=24)
    outages: list[Window] = Field(default_factory=list, max_length=16)
    tasks: list[Task] = Field(default_factory=list, max_length=4)
    seed: int = Field(default=11, ge=0, le=2**31 - 1)
    trials: int = Field(default=32, ge=8, le=64)

    @model_validator(mode="after")
    def compatible(self):
        if len(self.crew) != self.horizon or any(not 0 <= n <= 4 for n in self.crew):
            raise ValueError("provide one crew capacity from zero to four per minute")
        if len({task.id for task in self.tasks}) != len(self.tasks):
            raise ValueError("task IDs must be unique")
        if any(out.stop > self.horizon for out in self.outages) or any(
            task.due > self.horizon for task in self.tasks
        ):
            raise ValueError("windows extend beyond the simulation horizon")
        if math.prod(task.due - task.earliest - task.duration + 1 for task in self.tasks) > 50000:
            raise ValueError("tighten maintenance windows to at most 50,000 combinations")
        return self


class Maintenance(Strict):
    asset: Key
    minute: Tick
    minutes: int = Field(ge=1, le=240)
    note: Annotated[str, StringConstraints(min_length=4, max_length=400)]


def new_state():
    return {
        "minute": None,
        "mode": None,
        "features": {
            "vibration": {"n": 0, "mean": 0.0, "m2": 0.0},
            "temperature": {"n": 0, "mean": 0.0, "m2": 0.0},
        },
        "counts": {"up_stay": 0, "up_down": 0, "down_up": 0, "down_stay": 0},
        "latest": None,
    }


def advance(state, reading):
    mode = reading["mode"]
    stats = state["features"]
    reasons = []
    calibrated = stats["vibration"]["n"] >= BASELINE
    if state["minute"] is not None and reading["minute"] == state["minute"] + 1:
        previous = state["mode"] == "running"
        key = {
            (True, True): "up_stay",
            (True, False): "up_down",
            (False, True): "down_up",
            (False, False): "down_stay",
        }[(previous, mode == "running")]
        state["counts"][key] += 1
    for key, floor in (("vibration", 0.12), ("temperature", 0.35)):
        stat = stats[key]
        value = reading[key]
        if calibrated:
            spread = max(floor, math.sqrt(max(0.0, stat["m2"]) / (stat["n"] - 1)))
            score = abs(value - stat["mean"]) / spread
            if score >= 4.0:
                reasons.append(
                    {
                        "channel": key,
                        "measurement": value,
                        "baseline": round(stat["mean"], 4),
                        "deviations": round(score, 3),
                    }
                )
        elif mode == "running":
            stat["n"] += 1
            delta = value - stat["mean"]
            stat["mean"] += delta / stat["n"]
            stat["m2"] += delta * (value - stat["mean"])
    if mode == "fault":
        status = "FAULT"
    elif mode == "stopped":
        status = "STOPPED"
    elif not calibrated:
        status = "COMMISSIONING"
    elif reasons:
        status = "DERATED"
    else:
        status = "RUNNING"
    result = {
        "status": status,
        "reasons": reasons,
        "calibrated": calibrated,
        "minute": reading["minute"],
        "reading": reading["id"],
        "mode": mode,
        "vibration": reading["vibration"],
        "temperature": reading["temperature"],
    }
    state.update(latest=result, minute=reading["minute"], mode=mode)
    return result


def capacity(asset, state):
    latest = state.get("latest")
    if not latest or latest["status"] in ("FAULT", "STOPPED", "COMMISSIONING", "STALE"):
        return 0
    return (asset.capacity * 3) // 5 if latest["status"] == "DERATED" else asset.capacity


def flow(layout, capacities):
    graph = {}

    def connect(source, target, units):
        graph.setdefault(source, {})[target] = units
        graph.setdefault(target, {})[source] = 0

    for asset in layout.assets:
        connect((asset.id, "in"), (asset.id, "out"), capacities[asset.id])
    for edge in layout.edges:
        connect((edge.source, "out"), (edge.target, "in"), edge.capacity)
    start, end = ("@", "source"), ("@", "sink")
    connect(start, ("@", "feed"), layout.material_per_minute)
    for asset in layout.entry:
        connect(("@", "feed"), (asset, "in"), layout.material_per_minute)
    for asset in layout.exit:
        connect((asset, "out"), end, layout.material_per_minute)
    total = 0
    while True:
        previous = {start: None}
        queue = deque([start])
        while queue and end not in previous:
            here = queue.popleft()
            for other, left in graph[here].items():
                if left and other not in previous:
                    previous[other] = here
                    queue.append(other)
        if end not in previous:
            return total
        cursor, amount = end, layout.material_per_minute
        while previous[cursor] is not None:
            parent = previous[cursor]
            amount = min(amount, graph[parent][cursor])
            cursor = parent
        cursor = end
        while previous[cursor] is not None:
            parent = previous[cursor]
            graph[parent][cursor] -= amount
            graph[cursor][parent] += amount
            cursor = parent
        total += amount
