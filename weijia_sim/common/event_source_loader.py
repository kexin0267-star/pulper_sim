from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple
import csv
import json
from weijia_sim.common.event import BreakEvent, RateChangeEvent, OccupancySetEvent, EventManager


# -----------------------------
# helpers
# -----------------------------
def _to_float(x: Any, *, field_name: str, rownum: int) -> float:
    try:
        return float(x)
    except Exception as e:
        raise ValueError(f"CSV row {rownum}: field '{field_name}' not a float: {x!r}") from e


def _to_opt_float(x: Any, *, field_name: str, rownum: int) -> Optional[float]:
    if x is None:
        return None
    s = str(x).strip()
    if s == "" or s.lower() == "nan":
        return None
    return _to_float(s, field_name=field_name, rownum=rownum)


def _parse_params(x: Any, *, rownum: int) -> Dict[str, Any]:
    if x is None:
        return {}
    s = str(x).strip()
    if not s:
        return {}
    try:
        v = json.loads(s)
    except Exception as e:
        raise ValueError(f"CSV row {rownum}: params not valid JSON: {s!r}") from e
    if v is None:
        return {}
    if not isinstance(v, dict):
        raise ValueError(f"CSV row {rownum}: params must be JSON object/dict, got {type(v)}")
    return v


def _push(d: Dict[str, Dict[str, List[Any]]], run_id: str, device_id: str, ev: Any) -> None:
    d.setdefault(run_id, {}).setdefault(device_id, []).append(ev)


# -----------------------------
# NEW: load mixed events csv
# -----------------------------
def load_events_csv(
    csv_path: str,
    *,
    strict: bool = True,
) -> EventManager:
    """
    CSV header expected:
      run_id,device_id,start,end,event_type,params,note

    Returns:
      EventManager with two dicts:
        - break_events
        - rate_change_events
    """
    required = {"run_id", "device_id", "start", "end", "event_type", "params"}  # note optional
    mgr = EventManager()

    with open(csv_path, "r", newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames is None:
            raise ValueError("CSV has no header row")

        header = {h.strip() for h in reader.fieldnames if h}
        missing = required - header
        if missing:
            raise ValueError(f"CSV missing required columns: {sorted(missing)}")

        for rownum, row in enumerate(reader, start=2):
            try:
                run_id = str(row.get("run_id", "")).strip()
                device_id = str(row.get("device_id", "")).strip()
                if not run_id or not device_id:
                    raise ValueError("empty run_id or device_id")

                start = _to_float(row.get("start", ""), field_name="start", rownum=rownum)
                end_opt = _to_opt_float(row.get("end", ""), field_name="end", rownum=rownum)

                et = str(row.get("event_type", "")).strip()
                if not et:
                    raise ValueError("empty event_type")

                params = _parse_params(row.get("params", ""), rownum=rownum)
                note = str(row.get("note", "") or "").strip()

                if et == "break":
                    if end_opt is None:
                        raise ValueError("break event must have end")
                    end = float(end_opt)
                    if end <= start:
                        raise ValueError(f"break end must be > start ({start}->{end})")

                    mgr.add_break(BreakEvent(
                        run_id=run_id,
                        device_id=device_id,
                        start=start,
                        end=end,
                        params=params,
                        note=note,
                    ))

                elif et == "rate_change":
                    # you decided interval-based
                    if "interval" not in params:
                        raise ValueError("rate_change params must contain 'interval'")
                    _ = float(params["interval"])  # validate

                    mgr.add_rate_change(RateChangeEvent(
                        run_id=run_id,
                        device_id=device_id,
                        start=start,
                        end=end_opt,
                        params=params,
                        note=note,
                    ))

                elif et == "occupancy_set":
                    # 允许 params 是任意 dict，由设备自己解释
                    # 但至少得是一个 dict（_parse_params 已保证）
                    mgr.add_occupancy_set(OccupancySetEvent(
                        run_id=run_id,
                        device_id=device_id,
                        start=start,
                        end=end_opt,
                        params=params,
                        note=note,
                    ))
                else:
                    raise ValueError(f"unknown event_type={et!r}")

            except Exception as e:
                if strict:
                    raise ValueError(f"Bad CSV row {rownum}: {row} | error: {e}") from e
                continue

    mgr.finalize()
    return mgr

if __name__ == "__main__":
    mgr = load_events_csv("../input/k_broken_real.csv")
    print(mgr.occupancy_set_events["r001"]["inner_1"])