from __future__ import annotations

from pathlib import Path
from typing import Optional

from weijia_sim.common.config_loader import INPUT_DIR, load_scenario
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


def run_simulation(
    *,
    scenario_id: str,
    until: Optional[float],
    output_others: bool,
    out_dir: Optional[str],
) -> dict:
    try:
        results = run_montecarlo_parallel_for_scenario(
            scenario_id=scenario_id,
            until=until,
            out_base_dir=out_dir,
            output_others=output_others,
        )
        if not results:
            return {"ok": False, "scenario_id": scenario_id, "error": "No Monte Carlo results were produced."}
        failed = [r for r in results if not r.get("ok", False)]
        if failed:
            first_error = str(failed[0].get("error", "Unknown simulation error"))
            return {"ok": False, "scenario_id": scenario_id, "error": first_error}
        return {
            "ok": True,
            "scenario_id": scenario_id,
            "error": "",
        }
    except Exception as e:
        return {
            "ok": False,
            "scenario_id": scenario_id,
            "error": f"{type(e).__name__}: {e}",
        }
