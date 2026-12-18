import asyncio
import itertools
import json
import random
import socket
import subprocess
import sys
import time

import paho.mqtt.client as mqtt
import pytest
from amqtt.broker import Broker

from shiftspar.demo import layout_data, readings, scenario
from shiftspar.domain import DomainError, Plan, flow
from shiftspar.mqtt import TOPIC
from shiftspar.store import Workspace


@pytest.fixture
def work(tmp_path):
    result = Workspace(tmp_path / "shift.sqlite")
    result.init(layout_data())
    return result


def test_min_cut_oracle():
    layout = layout_data()
    rng = random.Random(430)
    # Independent enumeration of every s–t cut for the split four-asset network.
    nodes = [f"{row.id}{suffix}" for row in layout.assets for suffix in ("_in", "_out")]
    for _ in range(40):
        rates = {asset.id: rng.randrange(asset.capacity + 1) for asset in layout.assets}
        arcs = [
            ("start", "feed_in", 17),
            ("pack_out", "stop", 17),
            *[(f"{a.id}_in", f"{a.id}_out", rates[a.id]) for a in layout.assets],
            *[(f"{e.source}_out", f"{e.target}_in", e.capacity) for e in layout.edges],
        ]
        cuts = []
        for combo in itertools.product((False, True), repeat=len(nodes)):
            side = {node for node, included in zip(nodes, combo, strict=True) if included} | {
                "start"
            }
            cuts.append(sum(n for a, b, n in arcs if a in side and b not in side))
        assert flow(layout, rates) == min(cuts)


def test_stream_replay_and_labels(work, tmp_path):
    data = list(readings())
    work.ingest(data[:177])
    work.ingest(data[181:])
    assert set(work.ingest(data[177:181])["rebuilt"]) == {r["asset"] for r in data[177:181]}
    offline = Workspace(tmp_path / "offline.sqlite")
    offline.init(layout_data())
    offline.ingest(data)
    for minute in range(80):
        assert work.snapshot(minute)[1] == offline.snapshot(minute)[1]
    assert work.snapshot()[1] == offline.snapshot(79)[1]
    statuses = []
    with work.connect() as cx:
        for row in cx.execute(
            "SELECT explanation FROM reading WHERE asset='press-b' ORDER BY minute"
        ):
            statuses.append(json.loads(row["explanation"])["status"])
    assert [m for m, status in enumerate(statuses) if status == "DERATED"] == list(range(57, 65))
    assert work.snapshot(44)[1]["press-a"]["latest"]["status"] == "FAULT"
    assert work.snapshot(99)[1]["press-a"]["latest"]["status"] == "STALE"


def test_shift_and_optimizer_oracle(work):
    work.ingest(list(readings()))
    assert work.evaluate(scenario(79))[1]["output_total"] == 192
    assert work.evaluate(scenario(79, True))[1]["output_total"] == 164
    plan = scenario(79, True, True)
    ref, report = work.evaluate(plan)
    targets = []
    for press in range(2, 9):
        for pack in range(7, 12):
            if pack in (press, press + 1):
                continue
            output = sum(
                0 if m == pack else 9 if m in (press, press + 1) or 4 <= m < 8 else 16
                for m in range(12)
            )
            targets.append(output)
    assert report["output_total"] == max(targets) == 155
    assert work.replay(ref)
    blocked = Plan.model_validate(plan.model_dump() | {"crew": [0] * 12})
    assert work.evaluate(blocked)[1]["status"] == "INFEASIBLE"


def test_conflicting_readings_rollback(work):
    first, second, *_ = readings(1)
    work.ingest([first])
    with pytest.raises(DomainError, match="conflicts"):
        work.ingest([second, first | {"id": "another"}])
    assert work.snapshot()[1][second["asset"]]["latest"] is None
    assert work.ingest([first])["duplicates"] == 1


def test_real_broker_redelivery(work, tmp_path):
    async def exercise():
        ready = tmp_path / "subscribed"
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        broker = Broker(
            {
                "listeners": {"default": {"type": "tcp", "bind": f"127.0.0.1:{port}"}},
                "plugins": {
                    "amqtt.plugins.authentication.AnonymousAuthPlugin": {"allow_anonymous": True}
                },
            }
        )
        await broker.start()
        code = """
from pathlib import Path
import sys
from shiftspar.mqtt import subscribe
from shiftspar.store import Workspace
subscribe(Workspace(Path(sys.argv[1])), int(sys.argv[2]), on_ready=lambda: Path(sys.argv[3]).touch())
"""
        process = subprocess.Popen(
            [sys.executable, "-c", code, str(work.path), str(port), str(ready)]
        )
        try:
            for _ in range(100):
                if ready.is_file():
                    break
                await asyncio.sleep(0.03)
            assert ready.is_file()

            def publish():
                producer = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
                producer.connect("127.0.0.1", port)
                producer.loop_start()
                try:
                    rows = list(readings(3))
                    for row in (rows[8], rows[0], rows[8], rows[4]):
                        packet = producer.publish(TOPIC, json.dumps(row), qos=1)
                        packet.wait_for_publish(timeout=4)
                        assert packet.is_published()
                finally:
                    producer.disconnect()
                    producer.loop_stop()

            await asyncio.to_thread(publish)
            until = time.monotonic() + 4
            stored = []
            while time.monotonic() < until:
                with work.connect() as cx:
                    stored = [r["id"] for r in cx.execute("SELECT id FROM reading ORDER BY minute")]
                if len(stored) == 3:
                    break
                await asyncio.sleep(0.03)
            assert stored == ["feed-0", "feed-1", "feed-2"]
        finally:
            process.terminate()
            process.wait(timeout=5)
            await broker.shutdown()

    asyncio.run(exercise())


def test_zone_exclusion_even_with_spare_crew(work):
    work.ingest(list(readings()))
    plan = scenario(79).model_dump() | {
        "crew": [2] * 12,
        "tasks": [
            {"id": "work-a", "asset": "press-a", "earliest": 0, "due": 2, "duration": 2, "crew": 1},
            {"id": "work-b", "asset": "press-b", "earliest": 0, "due": 2, "duration": 2, "crew": 1},
        ],
    }
    assert work.evaluate(Plan.model_validate(plan))[1]["status"] == "INFEASIBLE"


def test_replay_detects_changed_plan_even_when_output_is_the_same(work):
    work.ingest(list(readings()))
    ref, _ = work.evaluate(scenario(79))
    assert work.replay(ref)
    changed = work.scenario(ref)["problem"] | {"title": "Another shift"}
    with work.connect(write=True) as cx:
        cx.execute(
            "UPDATE scenario SET title=?, problem=? WHERE id=?",
            (changed["title"], json.dumps(changed), ref),
        )
    assert not work.replay(ref)
