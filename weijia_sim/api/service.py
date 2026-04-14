from __future__ import annotations

import os
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

from weijia_sim.common.config_loader import INPUT_DIR, load_scenario
from weijia_sim.common.paths import WEIJIA_BASE_DIR
from weijia_sim.common.data_config import SimManagerConfig
from weijia_sim.sim_factory.sim_manager import _collect_run_ids_from_event_manager, run_montecarlo_parallel_for_scenario


def list_scenarios() -> list[str]:
    """
    Return available scenario ids (without file extension) from INPUT_DIR.

    Notes:
    - The runtime loader currently expects JSON files.
    """
    base = Path(INPUT_DIR)
    if not base.exists():
        return []

    scenarios: list[str] = []
    for p in base.iterdir():
        if p.is_file() and p.suffix.lower() == ".json":
            scenarios.append(p.stem)
    scenarios.sort()
    return scenarios


def list_run_ids(*, scenario_id: str) -> list[str]:
    scfg = load_scenario(scenario_id)
    return _collect_run_ids_from_event_manager(scfg)


def _default_out_dir(*, scenario_id: str, run_id: str) -> str:
    ts = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    return os.path.join(WEIJIA_BASE_DIR, "api_output", scenario_id, run_id, ts)


def run_simulation(
    *,
    scenario_id: str,
    run_id: str,
    until: Optional[float],
    output_others: bool,
    out_dir: Optional[str],
) -> dict:
    t0 = time.time()
    try:
        # Keep constructor import usage for compatibility checks and future fallback path.
        _ = SimManagerConfig(run_id=run_id)

        results = run_montecarlo_parallel_for_scenario(
            scenario_id=scenario_id,
            until=until,
            out_base_dir=out_dir,
            output_others=output_others,
        )

        selected = next((r for r in results if r.get("run_id") == run_id), None)
        if selected is None:
            elapsed = float(time.time() - t0)
            return {
                "ok": False,
                "scenario_id": scenario_id,
                "run_id": run_id,
                "out_dir": "",
                "files": [],
                "elapsed_s": elapsed,
                "error": f"Requested run_id '{run_id}' was not produced. Available: {[r.get('run_id') for r in results]}",
                "meta": {"results": results},
            }

        out_dir_final = selected.get("out_dir") or ""
        files: list[str] = []
        if out_dir_final and os.path.isdir(out_dir_final):
            try:
                for root, _, filenames in os.walk(out_dir_final):
                    for fn in filenames:
                        files.append(str(Path(root, fn).resolve()))
                files.sort()
            except Exception:
                files = []

        elapsed = float(time.time() - t0)
        ok = bool(selected.get("ok", False))
        error = "" if ok else str(selected.get("error", "Unknown simulation error"))
        return {
            "ok": ok,
            "scenario_id": scenario_id,
            "run_id": run_id,
            "out_dir": out_dir_final,
            "files": files,
            "elapsed_s": elapsed,
            "error": error,
            "meta": {"results": results},
        }
    except Exception as e:
        elapsed = float(time.time() - t0)
        return {
            "ok": False,
            "scenario_id": scenario_id,
            "run_id": run_id,
            "out_dir": "",
            "files": [],
            "elapsed_s": elapsed,
            "error": f"{type(e).__name__}: {e}",
            "meta": {},
        }
