# break_source_loader.py
from __future__ import annotations
from weijia_sim.common.data_config import RunBreakWindow  # 或 BreakWindow

from typing import Dict, List, Any

import csv


def _to_float(x: Any, field: str, *, rownum: int) -> float:
    try:
        return float(x)
    except Exception as e:
        raise ValueError(f"CSV row {rownum}: field '{field}' not a float: {x!r}") from e


def _merge_overlaps(windows: List[RunBreakWindow]) -> List[RunBreakWindow]:
    if not windows:
        return []
    merged: List[RunBreakWindow] = []
    cur_s = windows[0]["start"]
    cur_e = windows[0]["end"]
    for w in windows[1:]:
        s, e = w["start"], w["end"]
        if s <= cur_e:  # overlap or touch
            if e > cur_e:
                cur_e = e
        else:
            merged.append({"start": cur_s, "end": cur_e})
            cur_s, cur_e = s, e
    merged.append({"start": cur_s, "end": cur_e})
    return merged


def load_break_source_csv(
    csv_path: str,
    *,
    merge_overlaps: bool = True,
    strict: bool = True,
) -> Dict[str, Dict[str, List[RunBreakWindow]]]:
    """
    返回:
      {
        run_id: {
          device_id: [ {"start":..., "end":...}, ... ]
        }
      }
    """
    required = {"run_id", "device_id", "start", "end"}
    out: Dict[str, Dict[str, List[RunBreakWindow]]] = {}

    with open(csv_path, "r", newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames is None:
            raise ValueError("CSV has no header row")

        header = {h.strip() for h in reader.fieldnames if h is not None}
        missing = required - header
        if missing:
            raise ValueError(f"CSV missing required columns: {sorted(missing)}")

        for rownum, row in enumerate(reader, start=2):
            try:
                run_id = str(row.get("run_id", "")).strip()
                device_id = str(row.get("device_id", "")).strip()
                if not run_id or not device_id:
                    raise ValueError("empty run_id or device_id")

                start = _to_float(row.get("start", ""), "start", rownum=rownum)
                end = _to_float(row.get("end", ""), "end", rownum=rownum)
                if end <= start:
                    raise ValueError(f"end <= start ({start} -> {end})")

                out.setdefault(run_id, {}).setdefault(device_id, []).append(
                    {"start": start, "end": end}
                )

            except Exception as e:
                if strict:
                    raise ValueError(f"Bad CSV row {rownum}: {row} | error: {e}") from e
                continue

    # sort + merge
    for run_id, dev_map in out.items():
        for dev_id, wins in dev_map.items():
            wins.sort(key=lambda w: (w["start"], w["end"]))
            if merge_overlaps:
                dev_map[dev_id] = _merge_overlaps(wins)

    return out


def pick_run(
    break_map: Dict[str, Dict[str, List[RunBreakWindow]]],
    run_id: str,
    *,
    default_empty: bool = False,
) -> Dict[str, List[RunBreakWindow]]:
    if run_id in break_map:
        return break_map[run_id]
    if default_empty:
        return {}
    raise KeyError(f"run_id not found: {run_id}")

if __name__ == "__main__":
    all_runs = load_break_source_csv("../input/break_events.csv")

    for run_id in all_runs.keys():
        break_map = pick_run(all_runs, run_id)
        print(run_id, break_map)
