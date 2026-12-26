"""Provider usage. Returns usage UNITS (credits / minutes), not currency — callers must keep that distinction.
Note: /v1/usage/character-stats is marked deprecated upstream; migrate to workspace analytics when available."""
from .client import client


def usage_series(start_ms: int, end_ms: int, metric: str = "credits", interval: str = "day") -> list[dict]:
    data = client().json("GET", "/v1/usage/character-stats", params={
        "start_unix": start_ms, "end_unix": end_ms, "metric": metric, "aggregation_interval": interval,
        "include_workspace_metrics": "true"})
    times = data.get("time", [])
    totals = [sum(vals) for vals in zip(*data.get("usage", {}).values())] if data.get("usage") else [0] * len(times)
    return [{"time_ms": t, "quantity": q, "unit": metric} for t, q in zip(times, totals)]
