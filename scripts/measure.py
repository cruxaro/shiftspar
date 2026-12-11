"""Measure bounded sustained telemetry with concurrent equipment reads."""

import json
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from shiftspar.demo import layout_data, readings
from shiftspar.store import Workspace


def main():
    with tempfile.TemporaryDirectory(prefix="shiftspar-load-") as scratch:
        workspace = Workspace(Path(scratch) / "measure.sqlite")
        workspace.init(layout_data())
        dataset = list(readings(3000))
        size = 100

        def write():
            start = time.perf_counter()
            count = 0
            for index in range(0, len(dataset), size):
                count += workspace.ingest(dataset[index : index + size])["added"]
            return count, time.perf_counter() - start

        with ThreadPoolExecutor(max_workers=1) as pool:
            writing = pool.submit(write)
            read_times = []
            while not writing.done():
                before = time.perf_counter_ns()
                _, states, minute = workspace.snapshot()
                assert len(states) == 4 and minute >= 0
                read_times.append((time.perf_counter_ns() - before) / 1e6)
                time.sleep(0.002)
            received, seconds = writing.result()
        assert received == len(dataset) and read_times
        assert workspace.snapshot()[1] == workspace.snapshot(2999)[1]
        read_times.sort()
        print(
            json.dumps(
                {
                    "records": received,
                    "write_seconds": seconds,
                    "writes_per_second": received / seconds,
                    "concurrent_reads": len(read_times),
                    "read_p95_ms": read_times[(len(read_times) * 95 - 1) // 100],
                },
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
