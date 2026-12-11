# ShiftSpar

ShiftSpar models production through a simulated equipment network. Inspect equipment state and maintenance history, replay telemetry, and plan a shift with known outages and constrained maintenance. The simulation uses a material-flow network with capacity-constrained machines and buffers fixed at zero.

## Run the sample shift

Use Python 3.12 and uv. From source, run `uv sync --locked --no-dev --python 3.12` and prefix the following commands with `uv run --locked`. For an installed release, see the [operator guide](docs/operator.md).

```sh
shiftspar demo
export SHIFTSPAR_ACCESS_TOKEN="$(openssl rand -hex 32)"
export SHIFTSPAR_SESSION_KEY="$(openssl rand -hex 32)"
shiftspar serve
```

Open [Line state](http://127.0.0.1:8052) and sign in. Replay minute 44 to see the Press A fault or minute 60 to inspect Press B's vibration and temperature alert. Compare uninterrupted throughput with the press outage and scheduled maintenance. Create a new outage scenario or edit the crew availability and work orders in the custom scenario form.

The [operator guide](docs/operator.md) covers custom layouts, file or MQTT ingestion and replay. All equipment, telemetry and forecasts in the sample are synthetic. There is no machinery control interface.
