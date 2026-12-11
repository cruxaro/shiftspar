# Simulated operations engagement

A simulated packaging planner needs to choose maintenance times without disrupting a parallel press line. Confirm whether the facility's actual line has buffers, transport delay, setup times, incompatible products or crew skill constraints. Identify the planner, simulated telemetry owner and maintenance coordinator. The model assumes compatible flow, a fixed minute tick and shared headcount. Keep actual control systems outside the deployment.

Have the team verify the machine graph, capacity per minute and zones on an offline synthetic shift. Replay the two labeled sensor changes and inspect the affected machine and downstream throughput. Simulate loss of one press, then plan maintenance around the modeled interruption. Check crew and deadlines against the existing work-order process. Hand off the backup, local broker configuration, anomaly evidence and scenario replay procedure. Validate precision, forecast calibration and capacity against any future bounded representative dataset before relying on it for planning decisions.

## Interview preparation

Give a short explanation of node-split capacity and the difference between historical telemetry replay and frozen scenario replay. In a two-minute walk-through, compare the uninterrupted shift with the press outage and show why the optimal maintenance choice overlaps one task with the planned outage. Explain when a buffer-aware discrete-event model is required.

| Question | Design point |
| --- | --- |
| How do parallel presses coexist? | Material conservation lets the shared feed split across both paths. |
| How is machine capacity enforced? | A node's input and output are joined by one capacity arc. |
| How do you validate max flow? | Independently enumerate all cuts of the small graph. |
| Why keep the scheduler bounded? | Exact candidate enumeration makes infeasibility and optimality explainable within the accepted space. |
| What limits overlap? | Crew caps and exclusive equipment zones per minute. |
| How does commissioning avoid leakage? | Fixed calibration uses earlier running observations only. |
| What happens after late telemetry? | Rebuild the affected asset in event order within the ingest transaction. |
| Does QoS 1 prevent duplicates? | An application identity makes redelivery idempotent. |
| Is simulated outage behavior authoritative? | It follows explicit capacity and topology assumptions and requires calibration before operational use. |
| What drives future availability? | Smoothed observed up/down transitions plus the fixed scenario outages. |

Study `domain.py`, `plan.py` and the test oracles. Use a seeded simulation to demonstrate the result independently.
