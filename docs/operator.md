# Install and operate

Verify the release assets and install into a fresh environment.

For a source checkout, run `uv sync --locked --python 3.12` and prefix the
commands below with `uv run --locked`. This path lets you replay sample equipment telemetry and build a sample shift plan.

Use the following commands if you already have the archived candidate files.

```sh
shasum -a 256 -c SHA256SUMS
uv venv --python 3.12
uv pip sync --require-hashes shiftspar-runtime.txt
uv pip install --no-deps shiftspar-0.1.0rc1-py3-none-any.whl
source .venv/bin/activate
```

Use `shiftspar --db PATH` before each command to select a local workspace. `init layout.json` creates an immutable registry of assets, zones, directed material edges, input and output points, and material supply per minute. An asset includes `id`, `title`, `zone` and integer `capacity`. An edge includes `source`, `target` and `capacity`. See `shiftspar.demo.layout_data` for a complete example.

## Collect simulated telemetry

Pass a JSON array of up to 1000 readings to `shiftspar ingest readings.json`. Each reading supplies `id`, `asset`, integer `minute`, `mode` (running, stopped or fault), `vibration` and `temperature`. The simulation clock is a relative minute index.

To subscribe to the local test broker, start `shiftspar subscribe --port 1883` on the workspace and publish the same reading shape as one JSON object per message to `shiftspar/simulation/reading`. Use QoS 1 and stable IDs. The subscriber commits before acknowledging valid messages, permanently rejects invalid input, and leaves a transient storage failure unacknowledged. Persistent broker sessions govern undelivered messages and require a correctly configured local broker. Configure optional `SHIFTSPAR_MQTT_USER` and `SHIFTSPAR_MQTT_PASSWORD` through the private environment. The protocol adapter has no command or publish operations.

## Plan and replay

1. Inspect the registry and latest capacity. Commissioning requires 24 prior running samples. A reading more than five minutes behind the requested snapshot is stale. Positional state is estimated on the simulated clock.
2. Use the quick scenario form for one interruption. Use the custom form for outage intervals, multiple maintenance tasks and available crew per minute. Each maintenance window constrains the earliest start, latest completion, consecutive minute duration and required crew. Only one task can occupy the same equipment zone per minute.
3. Inspect expected deterministic completion, schedule feasibility and stochastic P10, median and P90 outcome. Availability forecasts assume stationary smoothed transitions and respond to scheduled downtime. Treat estimates based on few consecutive pairs as exploratory.
4. Compare scenarios on the same capture and horizon for the clearest result. Replay checks the stored title and the scenario ID derived from the plan, frozen inputs and result. It then recomputes the result with those inputs, even after telemetry is appended. Retain the original ID separately for comparison. Historical equipment replay recalculates from received observations up to the selected event minute. A newly received older observation can change this live history.
5. Enter maintenance completions as history. Maintenance tasks reserve capacity in the planned scenario. History entries are records, not controller commands.

To back up a workspace, stop the UI and subscriber and preserve the SQLite file and companion WAL files if present. To back up while running, use SQLite's backup interface. Restore to a separate private path and replay an existing scenario. At 20,000 readings per asset, create a new workspace around a documented boundary. JSON imports are bounded and no process needs a dedicated cloud service.
