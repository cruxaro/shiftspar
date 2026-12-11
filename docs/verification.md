# Verification

```sh
uv sync --locked --python 3.12
uv run --locked ruff check src scripts tests
uv run --locked ruff format --check src scripts tests
uv run --locked pytest -q
uv run --locked python -m scripts.measure
npm ci --ignore-scripts
npx playwright install chromium
npm run browser
uv build --no-sources
```

The anomaly exercise uses 24 chronological commissioning samples per asset, then a disjoint holdout with labeled vibration and temperature deviations. A timepoint after commissioning cannot change the earlier baseline. Verify equality of streaming and offline results at all 80 timepoints, including delivery of a delayed telemetry batch. Repeated MQTT deliveries use an actual local aMQTT broker and QoS 1. No live facility or proprietary dataset participates.

The flow oracle enumerates all 256 split-network cuts in each of 40 generated capacity configurations. The scheduling oracle computes throughput independently for every feasible pairing in the sample. The sustained test writes 12,000 observations in batches of 100 and measures snapshot reads on a separate connection during ingestion. It compares the final live and historical states. A browser test exercises the replay, maintenance entry, quick scenario, exact scenario replay and mobile comparison.

Outstanding checks include native Linux and hosted macOS wheel installation, MQTT behavior and browser verification. Audit the source archive and bundle provenance at the recorded candidate tag.
