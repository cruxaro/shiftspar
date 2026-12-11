import math
import random
from functools import cache

from .domain import DomainError, capacity, flow


def solve(layout, states, plan):
    assets = {asset.id: asset for asset in layout.assets}
    if any(row.asset not in assets for row in plan.outages + plan.tasks):
        raise DomainError("scenario refers to equipment outside this layout")
    current = {key: capacity(asset, states[key]) for key, asset in assets.items()}
    base = [
        {out.asset for out in plan.outages if out.start <= slot < out.stop}
        for slot in range(plan.horizon)
    ]

    @cache
    def throughput(down):
        return flow(layout, {key: 0 if key in down else cap for key, cap in current.items()})

    base_out = [throughput(frozenset(slot)) for slot in base]
    used = [0] * plan.horizon
    reservations = [set() for _ in range(plan.horizon)]
    scheduled = [set() for _ in range(plan.horizon)]
    choices = {}
    ordered = sorted(plan.tasks, key=lambda x: (x.due - x.earliest - x.duration, x.id))
    best_key, best_schedule, best_output = None, None, None
    evaluated = 0

    def enumerate_slots(index):
        nonlocal best_key, best_schedule, best_output, evaluated
        if index == len(ordered):
            evaluated += 1
            output = [
                throughput(frozenset(slot | simulated))
                for slot, simulated in zip(base, scheduled, strict=True)
            ]
            tie = tuple(choices[item.id] for item in sorted(ordered, key=lambda item: item.id))
            key = (-sum(output), sum(tie), tie)
            if best_key is None or key < best_key:
                best_key, best_schedule, best_output = key, choices.copy(), output
            return
        job = ordered[index]
        zone = assets[job.asset].zone
        for start in range(job.earliest, job.due - job.duration + 1):
            slots = range(start, start + job.duration)
            if any(
                used[slot] + job.crew > plan.crew[slot] or zone in reservations[slot]
                for slot in slots
            ):
                continue
            for slot in slots:
                used[slot] += job.crew
                reservations[slot].add(zone)
                scheduled[slot].add(job.asset)
            choices[job.id] = start
            enumerate_slots(index + 1)
            for slot in slots:
                used[slot] -= job.crew
                reservations[slot].remove(zone)
                scheduled[slot].remove(job.asset)
            del choices[job.id]

    enumerate_slots(0)
    if best_output is None:
        return {
            "status": "INFEASIBLE",
            "baseline": base_out,
            "evaluated": evaluated,
            "reason": "no placement meets every deadline, crew limit and zone exclusion",
        }
    schedule = [
        {
            "task": job.id,
            "asset": job.asset,
            "start": best_schedule[job.id],
            "stop": best_schedule[job.id] + job.duration,
            "crew": job.crew,
        }
        for job in sorted(plan.tasks, key=lambda job: (best_schedule[job.id], job.id))
    ]
    return {
        "status": "FEASIBLE",
        "baseline": base_out,
        "output": best_output,
        "schedule": schedule,
        "baseline_total": sum(base_out),
        "output_total": sum(best_output),
        "evaluated": evaluated,
        "forecast": forecast(layout, states, plan, schedule, base),
        "starting_capacity": current,
    }


def forecast(layout, states, plan, schedule, outages):
    generator = random.Random(plan.seed)
    probabilities = {}
    availability = {asset.id: [0] * plan.horizon for asset in layout.assets}
    totals = []
    downtime = [set(values) for values in outages]
    for job in schedule:
        for minute in range(job["start"], job["stop"]):
            downtime[minute].add(job["asset"])
    for asset in layout.assets:
        stateset = states[asset.id]
        counts = stateset["counts"]
        visits = sum(counts.values())
        fail = (0.25 + counts["up_down"]) / (25 + counts["up_down"] + counts["up_stay"])
        recover = (2 + counts["down_up"]) / (10 + counts["down_stay"] + counts["down_up"])
        probabilities[asset.id] = {"fail": fail, "recover": recover, "observed_pairs": visits}
    for _ in range(plan.trials):
        condition = {key: value["mode"] == "running" for key, value in states.items()}
        total = 0
        for minute in range(plan.horizon):
            capacities = {}
            for asset in layout.assets:
                estimate = states[asset.id].get("latest")
                assumed = (
                    0
                    if not estimate or not estimate["calibrated"] or estimate["status"] == "STALE"
                    else asset.capacity
                )
                if estimate and estimate["status"] == "DERATED":
                    assumed = assumed * 3 // 5
                up = condition[asset.id]
                usable = up and asset.id not in downtime[minute] and assumed > 0
                availability[asset.id][minute] += int(usable)
                capacities[asset.id] = assumed if usable else 0
                draw = generator.random()
                prob = probabilities[asset.id]
                condition[asset.id] = draw >= prob["fail"] if up else draw < prob["recover"]
            total += flow(layout, capacities)
        totals.append(total)
    totals.sort()
    return {
        "availability": {
            key: [round(v / plan.trials, 4) for v in series] for key, series in availability.items()
        },
        "transitions": probabilities,
        "p10": totals[math.ceil(plan.trials * 0.1) - 1],
        "median": totals[math.ceil(plan.trials * 0.5) - 1],
        "p90": totals[math.ceil(plan.trials * 0.9) - 1],
    }
