"""Clean Alibaba container usage data and build an autoscaling time series."""

from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data" / "dataset.csv"
CLEAN_OUTPUT = ROOT / "data" / "container_usage_clean.csv"
TIMESERIES_OUTPUT = ROOT / "data" / "autoscaling_timeseries.csv"
CHUNK_SIZE = 100_000

COLUMNS = [
    "start_time",
    "container_id",
    "cpu_used_percent",
    "memory_used_percent",
    "disk_used_percent",
    "cpu_load_1m",
    "cpu_load_5m",
    "cpu_load_15m",
    "average_cpi",
    "average_llc_misses_per_1000_instructions",
    "maximum_cpi",
    "maximum_llc_misses_per_1000_instructions",
]
NUMERIC_COLUMNS = COLUMNS
def _clean_chunk(chunk):
    """Validate and normalize one raw CSV chunk."""
    if len(chunk.columns) != len(COLUMNS):
        raise ValueError(f"Expected {len(COLUMNS)} columns, found {len(chunk.columns)}")
    chunk.columns = COLUMNS
    for column in NUMERIC_COLUMNS:
        chunk[column] = pd.to_numeric(chunk[column], errors="coerce")
    chunk = chunk.replace([np.inf, -np.inf], np.nan)

    # Alibaba documents -1 and 101 as invalid disk-utilization values.
    chunk.loc[~chunk.disk_used_percent.between(0, 100), "disk_used_percent"] = np.nan
    for column in ["cpu_used_percent", "memory_used_percent"]:
        chunk.loc[~chunk[column].between(0, 100), column] = np.nan
    for column in ["cpu_load_1m", "cpu_load_5m", "cpu_load_15m",
                   "average_cpi", "average_llc_misses_per_1000_instructions",
                   "maximum_cpi", "maximum_llc_misses_per_1000_instructions"]:
        chunk.loc[chunk[column] < 0, column] = np.nan

    chunk = chunk.dropna(subset=["start_time", "container_id", "cpu_used_percent"])
    chunk["start_time"] = chunk["start_time"].astype("int64")
    chunk["container_id"] = chunk["container_id"].astype("int64")
    return chunk


def preprocess(source=SOURCE, clean_output=CLEAN_OUTPUT,
               timeseries_output=TIMESERIES_OUTPUT):
    """Create cleaned observations and an aggregated chronological dataset."""
    if not source.exists():
        raise FileNotFoundError(f"Missing source dataset: {source}")

    clean_output.parent.mkdir(parents=True, exist_ok=True)
    if clean_output.exists():
        clean_output.unlink()
    aggregates = {}
    rows_read = rows_written = 0
    first_chunk = True
    for chunk in pd.read_csv(source, header=None, chunksize=CHUNK_SIZE):
        rows_read += len(chunk)
        cleaned = _clean_chunk(chunk)
        rows_written += len(cleaned)
        cleaned.to_csv(clean_output, mode="w" if first_chunk else "a",
                       header=first_chunk, index=False)
        first_chunk = False
        for timestamp, group in cleaned.groupby("start_time"):
            state = aggregates.setdefault(timestamp, {
                "cpu_sum": 0.0, "cpu_count": 0, "cpu_max": -np.inf,
                "memory_sum": 0.0, "memory_count": 0, "memory_max": -np.inf,
                "disk_sum": 0.0, "disk_count": 0, "disk_max": -np.inf,
                "containers": set(),
            })
            cpu = group["cpu_used_percent"].dropna()
            memory = group["memory_used_percent"].dropna()
            disk = group["disk_used_percent"].dropna()
            state["cpu_sum"] += cpu.sum()
            state["cpu_count"] += len(cpu)
            state["cpu_max"] = max(state["cpu_max"], cpu.max() if not cpu.empty else -np.inf)
            state["memory_sum"] += memory.sum()
            state["memory_count"] += len(memory)
            state["memory_max"] = max(
                state["memory_max"], memory.max() if not memory.empty else -np.inf
            )
            state["disk_sum"] += disk.sum()
            state["disk_count"] += len(disk)
            state["disk_max"] = max(
                state["disk_max"], disk.max() if not disk.empty else -np.inf
            )
            state["containers"].update(group["container_id"].dropna().astype(int))

    if not aggregates:
        raise ValueError("No valid rows remain after cleaning")
    records = []
    for timestamp, state in aggregates.items():
        records.append({
            "start_time": timestamp,
            "cpu_mean": state["cpu_sum"] / state["cpu_count"],
            "cpu_max": state["cpu_max"],
            "memory_mean": state["memory_sum"] / state["memory_count"],
            "memory_max": state["memory_max"],
            "disk_mean": state["disk_sum"] / state["disk_count"],
            "active_containers": len(state["containers"]),
        })
    timeseries = pd.DataFrame(records).sort_values("start_time")
    timeseries["interval"] = np.arange(len(timeseries), dtype="int64")
    timeseries["elapsed_seconds"] = (
        timeseries["start_time"] - timeseries["start_time"].iloc[0]
    )
    timeseries.to_csv(timeseries_output, index=False)
    return {
        "rows_read": rows_read,
        "rows_written": rows_written,
        "clean_rows": len(timeseries),
        "clean_output": str(clean_output),
        "timeseries_output": str(timeseries_output),
    }


if __name__ == "__main__":
    print(preprocess())
