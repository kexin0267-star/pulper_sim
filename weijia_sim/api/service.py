from __future__ import annotations

import os
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

from weijia_sim.common.config_loader import INPUT_DIR, load_scenario
from weijia_sim.common.paths import WEIJIA_BASE_DIR
from weijia_sim.common.data_config import SimManagerConfig
from weijia_sim.sim_factory.sim_manager import SimManager, _collect_run_ids_from_event_manager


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
        scfg = load_scenario(scenario_id)
        manager = SimManager(
            scenario_cfg=scfg,
            manager_cfg_override=SimManagerConfig(run_id=run_id),
            log_fn=(lambda *a, **k: None),
        )

        manager.run(until=until)

        out_dir_final = out_dir or _default_out_dir(scenario_id=scenario_id, run_id=run_id)
        if not os.path.isabs(out_dir_final):
            out_dir_final = os.path.join(WEIJIA_BASE_DIR, out_dir_final)
        os.makedirs(out_dir_final, exist_ok=True)
        manager.save_info(out_dir=out_dir_final, output_others=output_others)

        files = []
        try:
            for root, _, filenames in os.walk(out_dir_final):
                for fn in filenames:
                    files.append(str(Path(root, fn).resolve()))
            files.sort()
        except Exception:
            files = []

        return {
            "ok": True,
            "scenario_id": scenario_id,
            "run_id": run_id,
            "out_dir": str(Path(out_dir_final).resolve()),
            "files": files,
            "elapsed_s": time.time() - t0,
            "error": "",
            "meta": {"sim_until": float(until) if until is not None else None},
        }
    except Exception as e:
        return {
            "ok": False,
            "scenario_id": scenario_id,
            "run_id": run_id,
            "out_dir": "",
            "files": [],
            "elapsed_s": time.time() - t0,
            "error": f"{type(e).__name__}: {e}",
            "meta": {},
        }
