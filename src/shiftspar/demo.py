import random

from .domain import Layout, Maintenance, Plan


def layout_data():
    return Layout.model_validate(
        {
            "title": "Packaging line",
            "assets": [
                {"id": "feed", "title": "Metered feed", "zone": "intake", "capacity": 17},
                {"id": "press-a", "title": "Press A", "zone": "press-bay", "capacity": 10},
                {"id": "press-b", "title": "Press B", "zone": "press-bay", "capacity": 9},
                {"id": "pack", "title": "Final pack", "zone": "dispatch", "capacity": 16},
            ],
            "edges": [
                {"source": "feed", "target": "press-a", "capacity": 10},
                {"source": "feed", "target": "press-b", "capacity": 9},
                {"source": "press-a", "target": "pack", "capacity": 10},
                {"source": "press-b", "target": "pack", "capacity": 9},
            ],
            "entry": ["feed"],
            "exit": ["pack"],
            "material_per_minute": 17,
        }
    )


def readings(minutes=80):
    rng = random.Random(203384)
    assets = layout_data().assets
    for minute in range(minutes):
        for asset in assets:
            fault = asset.id == "press-a" and 44 <= minute < 50
            anomaly = asset.id == "press-b" and 57 <= minute < 65
            yield {
                "id": f"{asset.id}-{minute}",
                "asset": asset.id,
                "minute": minute,
                "mode": "fault" if fault else "running",
                "vibration": round(1.0 + rng.uniform(-0.14, 0.14) + (1.7 if anomaly else 0), 5),
                "temperature": round(48.0 + rng.uniform(-0.35, 0.35) + (12 if anomaly else 0), 5),
            }


def scenario(as_of, outage=False, service=False):
    return Plan.model_validate(
        {
            "title": "Maintenance during outage"
            if service
            else "Press A outage"
            if outage
            else "Uninterrupted shift",
            "as_of": as_of,
            "crew": [1] * 12,
            "horizon": 12,
            "outages": [{"asset": "press-a", "start": 4, "stop": 8}] if outage else [],
            "tasks": [
                {
                    "id": "inspect-a",
                    "asset": "press-a",
                    "earliest": 2,
                    "due": 10,
                    "duration": 2,
                    "crew": 1,
                },
                {
                    "id": "service-pack",
                    "asset": "pack",
                    "earliest": 7,
                    "due": 12,
                    "duration": 1,
                    "crew": 1,
                },
            ]
            if service
            else [],
        }
    )


def demo(workspace):
    workspace.init(layout_data())
    workspace.ingest(list(readings()))
    workspace.maintenance(
        Maintenance(asset="press-a", minute=51, minutes=4, note="Simulated bearing inspection")
    )
    results = []
    for outage, service in [(False, False), (True, False), (True, True)]:
        ref, report = workspace.evaluate(scenario(79, outage, service))
        results.append({"scenario": ref, "total": report["output_total"]})
    return results
