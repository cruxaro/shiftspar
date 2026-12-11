# Architecture

ShiftSpar is a causal equipment and material-flow model for a simulated shift. It keeps an immutable asset DAG and an append-only log of typed observations. The live estimate and per-reading explanation commit with a batch. Late readings rebuild only the affected asset in event order. Replays recompute the same chronological estimator at an explicit cutoff.

State estimation uses data captured before the evaluated reading. Initial healthy commissioning readings establish a fixed baseline for each asset; later absolute deviations are scored against sample variance with a minimum scale. Explicit faults and simulated derating affect usable capacity. Capacity, dependency and maintenance windows drive the model rather than detector scores alone.

Each minute is a discrete simulation interval. Node splitting enforces machine capacity and preserves conservation at branches and joins. A deterministic flow calculation maximizes completed units through the graph. It assumes compatible material, zero carryover buffers and minute-level transits. Forecasts estimate smoothed transition rates from prior observed operating pairs and sample availability with a recorded seed. Finite scheduling enumerates allowed windows with clear bounds and precomputes flow for repeated outage sets. The objective maximizes completed units and breaks ties by earlier maintenance.

The native broker adapter subscribes to one exact local topic with QoS 1. Durable application IDs handle retransmission and out-of-order delivery. MQTT connects on explicit command. No MQTT topic or action controls equipment.

- [AI4I public synthetic benchmark](https://archive.ics.uci.edu/dataset/601/ai4i+2020+predictive+maintenance+dataset). Useful for equipment feature selection. The shipped lab uses an independent generated sequence because it needs labeled change points, a dependency graph and maintenance windows.
- [SimPy machine shop example](https://simpy.readthedocs.io/en/stable/examples/machine_shop.html). Informs explicit resource use and repair downtime. Fixed minutes keep this project's model tractable.
- [OASIS MQTT 5.0 QoS semantics](https://docs.oasis-open.org/mqtt/mqtt/v5.0/mqtt-v5.0.html). Transport acknowledgment and application identity cover different failure modes.
