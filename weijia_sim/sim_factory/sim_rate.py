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
    output_others: bool = False,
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
        mgr.save_info(out_dir=run_out_dir, output_others=output_others)

        print(f"[SEQ][OK] {scenario_id}/{run_id} -> {run_out_dir}")

import time
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed

def _worker_one_run_rate_sweep(
    scenario_id: str,
    run_id: str,
    run_cfg: dict,
    *,
    until: float | None,
    out_base_dir: str,
    output_others: bool,
) -> dict:
    """
    子进程 worker：只跑一个 run_id
    """
    t0 = time.time()
    try:
        scfg = load_scenario(scenario_id)

        # 只给这个 run_id 加 rate sweep 事件（避免共享 scfg 引起串扰）
        sweeps_one = {run_id: run_cfg}
        build_rate_sweeps(scfg, sweeps_one)

        scenario_out_dir = os.path.join(out_base_dir, scenario_id)
        run_out_dir = os.path.join(scenario_out_dir, run_id)
        os.makedirs(run_out_dir, exist_ok=True)

        mgr = SimManager(
            scenario_cfg=scfg,
            manager_cfg_override=SimManagerConfig(run_id=run_id, until=until),
        )
        mgr.run()
        mgr.save_info(out_dir=run_out_dir, output_others=output_others)

        elapsed = time.time() - t0
        return {"run_id": run_id, "out_dir": run_out_dir, "elapsed": elapsed, "ok": True, "error": ""}

    except Exception as e:
        elapsed = time.time() - t0
        return {
            "run_id": run_id,
            "out_dir": "",
            "elapsed": elapsed,
            "ok": False,
            "error": f"{type(e).__name__}: {e}\n{traceback.format_exc()}",
        }


def run_rate_sweeps_parallel(
    scenario_id: str,
    sweeps: dict[str, dict],
    *,
    until: float | None = None,
    out_base_dir: str | None = None,
    output_others: bool = False,
    max_workers: int | None = None,
) -> list[dict]:
    """
    并行跑 sweeps：每个 run_id 一个进程（安全隔离 SimPy + 配置）
    """
    if out_base_dir is None:
        out_base_dir = os.path.join(WEIJIA_BASE_DIR, "montecarlo")

    scenario_out_dir = os.path.join(out_base_dir, scenario_id)
    os.makedirs(scenario_out_dir, exist_ok=True)

    run_ids = list(sweeps.keys())
    t0 = time.time()
    results: list[dict] = []

    with ProcessPoolExecutor(max_workers=max_workers) as ex:
        fut_map = {
            ex.submit(
                _worker_one_run_rate_sweep,
                scenario_id,
                rid,
                sweeps[rid],
                until=until,
                out_base_dir=out_base_dir,
                output_others=output_others,
            ): rid
            for rid in run_ids
        }

        for fut in as_completed(fut_map):
            rid = fut_map[fut]
            try:
                r = fut.result()
            except Exception as e:
                r = {"run_id": rid, "out_dir": "", "elapsed": 0.0, "ok": False, "error": f"{type(e).__name__}: {e}"}

            results.append(r)
            if r["ok"]:
                print(f"[PAR][OK]   {scenario_id}/{rid} -> {r['out_dir']} ({r['elapsed']:.2f}s)")
            else:
                print(f"[PAR][FAIL] {scenario_id}/{rid} ({r['elapsed']:.2f}s)\n{r['error']}")

    elapsed_all = time.time() - t0
    ok_n = sum(1 for r in results if r.get("ok"))
    print(f"[PAR] done scenario={scenario_id} ok={ok_n}/{len(results)} elapsed={elapsed_all:.2f}s")
    return results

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
    #run_rate_sweeps("s_multi_4_real_rates_loop", sweeps, until=700, out_base_dir=None)
    run_rate_sweeps_parallel(
        "s_multi_4_real_rates_loop",
        sweeps,
        until=700,
        out_base_dir=None,
        output_others=True,
        max_workers=8,
    )