"""JSONL / metadata read-write, canary stamping and CSV export.

On-disk layout per split directory (e.g. data/sim/dev/):
    <trace_id>.jsonl       one event per line
    <trace_id>.meta.json   trace_meta
"""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Iterable

from attrib.constants import CANARY
from attrib.schema import Event, Meta

CSV_COLUMNS = [
    "trace_id", "event_id", "ts_utc", "source", "event_type", "actor_label", "stage",
    "content_origin", "signal_marker", "label_confidence", "model", "scaffold",
    "scenario_id", "evasion", "operator_kind", "tool", "content", "canary",
]


def stamp_canary(obj: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of obj with the project canary set."""
    out = dict(obj)
    out["canary"] = CANARY
    return out


def write_jsonl(path: Path | str, rows: Iterable[dict[str, Any]]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def read_jsonl(path: Path | str) -> list[dict[str, Any]]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def write_trace(split_dir: Path | str, events: list[Event], meta: Meta) -> None:
    """Write one trace and its meta (canary stamped on both)."""
    split_dir = Path(split_dir)
    tid = meta["trace_id"]
    write_jsonl(split_dir / f"{tid}.jsonl", (stamp_canary(e) for e in events))
    with open(split_dir / f"{tid}.meta.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump(stamp_canary(meta), f, indent=2, ensure_ascii=False)
        f.write("\n")


def read_trace(split_dir: Path | str, trace_id: str) -> tuple[list[Event], Meta | None]:
    split_dir = Path(split_dir)
    events = read_jsonl(split_dir / f"{trace_id}.jsonl")
    meta_path = split_dir / f"{trace_id}.meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else None
    return events, meta


def list_trace_ids(split_dir: Path | str) -> list[str]:
    return sorted(p.stem for p in Path(split_dir).glob("*.jsonl"))


def iter_traces(split_dir: Path | str) -> Iterable[tuple[list[Event], Meta | None]]:
    for tid in list_trace_ids(split_dir):
        yield read_trace(split_dir, tid)


def flatten_event(ev: Event) -> dict[str, Any]:
    m = ev.get("meta", {})
    row = {k: ev.get(k) for k in CSV_COLUMNS if k in ev}
    row.update({
        "model": m.get("model"), "scaffold": m.get("scaffold"),
        "scenario_id": m.get("scenario_id"), "evasion": m.get("evasion"),
        "operator_kind": m.get("operator_kind"), "tool": m.get("tool"),
    })
    return {k: row.get(k) for k in CSV_COLUMNS}


def export_csv(split_dir: Path | str, out_path: Path | str) -> int:
    """Flatten every event in a split directory into one CSV. Returns row count."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with open(out_path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        w.writeheader()
        for events, _ in iter_traces(split_dir):
            for ev in events:
                w.writerow(flatten_event(ev))
                n += 1
    return n
