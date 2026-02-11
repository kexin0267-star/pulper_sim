import os
from types import SimpleNamespace
from weijia_sim.common.config_loader import load_scenario
from weijia_sim.common.data_config import SimManagerConfig
from weijia_sim.common.paths import WEIJIA_BASE_DIR
from weijia_sim.sim_factory.sim_manager import SimManager  # 你这个文件里定义的 SimManager

from weijia_sim.common.event import RateChangeEvent, EventManager


def add_rate_change(
    scfg,
    *,
    run_id: str,
    start: float,
    interval: float,
    device_id: str = "all",
    note: str = "",
):
    """
    Create & insert a RateChangeEvent into scenario_cfg.event_manager
    """
    ev = RateChangeEvent(
        run_id=run_id,
        device_id=device_id,
        start=float(start),
        params={"interval": float(interval)},
        note=note,
    )

    if scfg.event_manager is None:
        scfg.event_manager = EventManager()

    scfg.event_manager.add_rate_change(ev)

def plan_conveyor_rates(
    scfg,
    *,
    run_id: str,
    base_interval: float,
    changes: list[tuple[float, float]],  # [(t, new_interval), ...]
):
    """
    Apply to ALL conveyors:
      - t=0   → base_interval
      - t=ti  → new interval
    """
    # initial rate
    add_rate_change(
        scfg,
        run_id=run_id,
        start=0.0,
        interval=base_interval,
        device_id="all",
        note="initial interval",
    )

    # subsequent changes
    for t, itv in changes:
        add_rate_change(
            scfg,
            run_id=run_id,
            start=t,
            interval=itv,
            device_id="all",
            note=f"change to {itv}",
        )

def build_rate_sweeps(scfg, sweeps: dict[str, dict]):
    """
    sweeps = {
      "r001": {"base": 0.5, "changes": [(240, 0.6)]},
      "r002": {"base": 0.5, "changes": [(240, 0.7)]},
    }
    """
    for run_id, cfg in sweeps.items():
        plan_conveyor_rates(
            scfg,
            run_id=run_id,
            base_interval=cfg["base"],
            changes=cfg.get("changes", []),
        )


def run_rate_sweeps(
    scenario_id: str,
    sweeps: dict[str, dict],
    *,
    until: float | None = None,
    out_base_dir: str | None = None,
):
    scfg = load_scenario(scenario_id)
    build_rate_sweeps(scfg, sweeps)

    if out_base_dir is None:
        out_base_dir = os.path.join(WEIJIA_BASE_DIR, "montecarlo")

    scenario_out_dir = os.path.join(out_base_dir, scenario_id)
    os.makedirs(scenario_out_dir, exist_ok=True)

    for run_id in sweeps.keys():
        run_out_dir = os.path.join(scenario_out_dir, run_id)
        os.makedirs(run_out_dir, exist_ok=True)

        mgr = SimManager(
            scenario_cfg=scfg,
            manager_cfg_override=SimManagerConfig(run_id=run_id, until=until),
        )

        mgr.run()
        mgr.save_info(out_dir=run_out_dir)

        print(f"[SEQ][OK] {scenario_id}/{run_id} -> {run_out_dir}")

# ----------------- example -----------------
if __name__ == "__main__":
    sweeps = {}

    values = [0.6,0.3,0.6,0.6]  # 0.1 ~ 1.0

    for i, val in enumerate(values, start=1):
        run_id = f"r{i:03d}"
        sweeps[run_id] = {
            "base": 0.6,
            "changes": [(0, val)]
        }
    run_rate_sweeps("s_multi_4_real_rates_loop", sweeps, until=700, out_base_dir=None)
