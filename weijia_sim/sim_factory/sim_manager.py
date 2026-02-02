from __future__ import annotations

import time
import os
import simpy
from typing import Optional, Dict, Set
from weijia_sim.common.config_loader import load_scenario, ScenarioConfig
from weijia_sim.common.break_utils import merge_break_windows
from weijia_sim.common.data_config import BreakWindow
from weijia_sim.sim_factory.batch_device import BatchPutGetDevice
from weijia_sim.sim_factory.end_device import KnifeEnd
from weijia_sim.sim_factory.link_rate_controller import LinkRateController, RateCtrlCfg
from weijia_sim.sim_factory.rotating_rack import RotatingRack
from weijia_sim.sim_factory.conveyor import Conveyor
from weijia_sim.sim_factory.outer_rack import OuterRack
from weijia_sim.sim_factory.folder_machine import FolderMachine
from weijia_sim.sim_factory.sim_monitor import SimMonitor
import weijia_sim.sim_factory.logger as logger
from weijia_sim.sim_factory.end_device import PackageEnd
from weijia_sim.sim_factory.logger import get_logger
from weijia_sim.common.paths import WEIJIA_BASE_DIR
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed


from weijia_sim.common.data_config import (
    RackToConveyorDropConfig,
    SimMonitorConfig,
    SimManagerConfig,
    DeviceRegistry
)
from weijia_sim.sim_factory.storage_rack import StorageRack


class SimManager:
    """
    统一管理仿真生命周期
    支持多个 outer / inner / folder / conveyors / end_devices
    """

    def __init__(
        self,
        scenario_cfg: ScenarioConfig,
        log_fn=print,
        manager_cfg_override: SimManagerConfig = None,
    ):
        until = scenario_cfg.meta.get("sim_time", {}).get("until", 60)
        manager_cfg=SimManagerConfig(
            until=until,
            run_id='r001',
        )
        if manager_cfg_override is not None:
            for field_name, value in manager_cfg_override.__dict__.items():
                if value is not None:
                    setattr(manager_cfg, field_name, value)
        monitor_dt = float(scenario_cfg.meta.get("sim_time", {}).get("dt", 1.0))
        monitor_cfg=SimMonitorConfig(
            interval=monitor_dt,
            enable_log=True,
        )

        enable_console = scenario_cfg.meta.get("log_option", {}).get("enable_console", True)
        logger.configure(console=enable_console, file=False)

        self.env = simpy.Environment()
        self.log = log_fn
        self.scenario_cfg = scenario_cfg
        self.manager_cfg = manager_cfg or SimManagerConfig()
        self.device_registry = DeviceRegistry()



        # -------- Monitor --------
        self.monitor = SimMonitor(
            env=self.env,
            cfg=monitor_cfg,
            log_fn=self.log,
        )

        self.run_id = manager_cfg.run_id
        if self.run_id and scenario_cfg.event_manager:
            if  scenario_cfg.event_manager.break_events and self.run_id not in scenario_cfg.event_manager.break_events:
                raise KeyError(f"run_id not found in break_events: {self.run_id}")

        # ============================================================
        # 1) 初始化多个 OuterRack
        # ============================================================
        self.outer_racks: Dict[str, OuterRack] = {}
        for cfg in scenario_cfg.outer_rack_cfgs:
            rack = OuterRack(self.env, cfg)
            self.outer_racks[rack.id] = rack
            self.device_registry.set(rack.id, rack)
            self.monitor.add_target(rack.id, rack)

        # ====================================
        # init storagerack
        self.storage_racks: Dict[str, StorageRack] = {}
        for cfg in scenario_cfg.storage_rack_cfgs:
            srack = StorageRack(self.env, cfg)
            self.storage_racks[srack.id] = srack
            self.device_registry.set(srack.id, srack)
            self.monitor.add_target(srack.id, srack)


        # ============================================================
        # 2) 初始化多个 FolderMachine
        # ============================================================
        self.folders: Dict[str, FolderMachine] = {}
        for cfg in scenario_cfg.folder_cfgs:
            fm = FolderMachine(env=self.env, cfg=cfg)
            self.folders[fm.id] = fm
            self.device_registry.set(fm.id, fm)
            self.monitor.add_target(fm.id, fm)

        # ============================================================
        # 3) 初始化多个 InnerRack
        # ============================================================
        self.inner_racks: Dict[str, RotatingRack] = {}
        for cfg in scenario_cfg.inner_rack_cfgs:
            params = cfg.params or {}
            self.roll_length_slots = int(params.get("roll_length_slots"))
            ir = RotatingRack(self.env, cfg)
            self.inner_racks[ir.id] = ir
            self.device_registry.set(ir.id, ir)
            self.monitor.add_target(ir.id, ir)

        # ============================================================
        # 4) 初始化多个 Conveyor
        # ============================================================
        self.conveyors: Dict[str, Conveyor] = {}
        for c_cfg in scenario_cfg.conveyor_cfgs:
            conv = Conveyor(
                env=self.env,
                cfg=c_cfg,
            )
            self.conveyors[conv.id] = conv
            self.device_registry.set(conv.id, conv)
            self.monitor.add_target(conv.id, conv)



        # ============================================================
        # 3) 初始化多个 BatchPutGetDevice
        # ============================================================
        self.batch_devices: Dict[str, BatchPutGetDevice] = {}
        for cfg in scenario_cfg.batch_device_cfgs:  # 新增解析 batchputgetdevices 配置
            batch_device = BatchPutGetDevice(
                env=self.env,
                cfg=cfg,
            )
            self.batch_devices[batch_device.id] = batch_device
            self.device_registry.set(batch_device.id, batch_device)
            self.monitor.add_target(batch_device.id, batch_device)
        # ============================================================
        # 6) 多 EndDevices（Knife 或未来其它设备）
        # ============================================================
        self.end_devices: Dict[str, object] = {}

        for ed_cfg in scenario_cfg.end_devices:
            hook_ids = getattr(ed_cfg, "hook_device_ids", None)
            if not hook_ids:
                continue


            if ed_cfg.type == "KnifeEnd":
                ed = KnifeEnd(cfg=ed_cfg)
            elif ed_cfg.type == 'PackageEnd':
                ed = PackageEnd(cfg=ed_cfg)
            else:
                raise ValueError(f"Unknown end_device type: {ed_cfg.type}")
            for hook_id in hook_ids:

                target = self.device_registry.get(hook_id)
                if target is None:
                    raise ValueError(
                        f"EndDevice '{ed_cfg.id}' references unknown device '{hook_id}'"
                    )

                params = ed_cfg.params or {}
                hook_port = params.get("hook_port", "drop")
                if not hasattr(target, "set_end_device"):
                    raise ValueError(
                        f"Device '{hook_id}' does not support end devices (missing set_end_device)"
                    )

                target.set_end_device(ed, port=hook_port)
                ed.add_instance(target.id, target)


                # ---- ASSERT: cutter conveyor slots == roll_length_slots ----
                if ed_cfg.type == "KnifeEnd" and isinstance(target, Conveyor):
                    if self.roll_length_slots is None:
                        raise ValueError(
                            "roll_length_slots must be defined in inner_rack params "
                            "when using KnifeEnd as cutter"
                        )

                    assert target.n == self.roll_length_slots, (
                        f"Cutter conveyor '{target.id}' n_slots={target.n} "
                        f"!= roll_length_slots={self.roll_length_slots}"
                    )
            self.end_devices[ed_cfg.id] = ed
            self.device_registry.set(ed_cfg.id, ed)
            self.monitor.add_target(ed_cfg.id, ed)

        for link in scenario_cfg.links:
            self._bind_link(link)

        self._apply_effective_breaks()
        self._apply_rate_changes()
        self._apply_occupancy_sets()

        ctrl = LinkRateController(
            self.env,
            device_registry=self.device_registry,
            links=self.scenario_cfg.links,
            cfg=RateCtrlCfg(
                check_dt=1.0,
                hi=0.9,
                lo=0.6,
                step_down=1.10,
                step_up=0.97,
                min_interval=0.1,
                max_interval=5.0,
            )
        )
        #ctrl.start()

        # ============================================================
        # 启动所有设备
        # ============================================================
        for fm in self.folders.values():
            fm.start_making()
        for ir in self.inner_racks.values():
            ir.setup()
        for conv in self.conveyors.values():
            conv.setup()

        self.monitor.start()

    def _bind_link(self, link):
        """
        根据 LinkConfig 把 from_id/from_port → to_id/to_port 连起来。

        当前支持两种：
        1) InnerRack.drop -> Conveyor.upstream  （使用 RackToConveyorDropConfig）
        2) Conveyor.discharge -> 任意 target_device （设置 Conveyor.set_target_device）
        """
        from_dev = self.device_registry.get(link.from_id)
        to_dev = self.device_registry.get(link.to_id)

        # 1) RotatingRack(Inner) -> Conveyor
        if isinstance(from_dev, RotatingRack) \
           and link.from_port == "drop" \
           and isinstance(to_dev, Conveyor) \
           and link.to_port == 'upstream':

            params = link.params or {}
            # 若 params 里没给 rack_drop_pos，就用 inner_rack 的第一个 drop_positions
            rack_drop_pos = params.get(
                "rack_drop_pos",
            )

            drop_cfg = RackToConveyorDropConfig(
                inner_rack_id=from_dev.id,
                rack_drop_pos=int(rack_drop_pos),
                conveyor_name=to_dev.id,
                conv_start_slot=int(params.get("conv_start_slot", 0)),
                conveyor_instance=to_dev,
            )
            from_dev.add_rack_to_conveyor_drop(drop_cfg)
            to_dev.add_upstream(from_dev.id,from_dev)

        # 2) Conveyor -> Conveyor
        elif isinstance(from_dev, Conveyor) and link.from_port == "drop" \
            and isinstance(to_dev, Conveyor) and link.to_port == 'upstream':
            from_dev.add_downstream(to_dev.id, to_dev)
            to_dev.add_upstream(from_dev.id,from_dev)

        # 3) OuterRack -> RotatingRack(Inner)
        elif isinstance(from_dev, OuterRack) \
           and link.from_port == "drop" \
           and isinstance(to_dev, RotatingRack) \
           and link.to_port == 'upstream':

            pickup_position = link.params.get('pickup_position', None)
            to_dev.set_upper_stream(upper_stream=from_dev,pickup_position=pickup_position)

        #4 FolderMachine -> OuterRack
        elif isinstance(from_dev, FolderMachine) \
           and link.from_port == "drop" \
           and isinstance(to_dev, OuterRack) \
           and link.to_port == 'upstream':
            from_dev.set_downstream(to_dev)

        #6 Converyor -> BatchPutGetDevice
        elif isinstance(from_dev, Conveyor) \
           and link.from_port == "drop" \
           and isinstance(to_dev, BatchPutGetDevice) \
           and link.to_port == 'upstream':
            from_dev.add_downstream(to_dev.id, to_dev)
            to_dev.add_upstream(from_dev)

        #7 BatchPutGetDevice -> StorageRack
        elif isinstance(from_dev, BatchPutGetDevice) \
              and link.from_port == "drop" \
                and isinstance(to_dev, StorageRack) \
                and link.to_port == 'upstream':
            from_dev.set_downstream(to_dev)

        #8 StorageRack -> Conveyor
        elif isinstance(from_dev, StorageRack) \
            and link.from_port == 'drop' \
            and isinstance(to_dev, Conveyor) and link.to_port == 'upstream':
            from_dev.register_consumer(to_dev.id)
            to_dev.add_upstream(from_dev.id,from_dev)
        #9 FolderMachine -> OuterRack
        elif isinstance(from_dev, FolderMachine) \
           and link.from_port == "drop" \
           and isinstance(to_dev, OuterRack)  \
           and link.to_port == 'upstream':
            from_dev.set_downstream(to_dev)

        #10 Converyor -> StorageRack
        elif isinstance(from_dev, Conveyor) \
           and link.from_port == "drop" \
           and isinstance(to_dev, StorageRack) \
           and link.to_port == 'upstream':
            from_dev.add_downstream(to_dev.id, to_dev)

        else:
            raise NotImplementedError(
            f"[SimManager] Unsupported link: "
            f"{link.from_id}.{link.from_port} -> {link.to_id}.{link.to_port}"
        )

    def _apply_effective_breaks(self) -> None:
        """
        Apply effective break windows to all devices for this run_id:
            effective = planned(cfg.break_windows) + run(event_manager.break_events[run_id][device_id])

        Must be called BEFORE starting any device processes (start_making/setup).
        """
        if self.run_id is None:
            return

        em = getattr(self.scenario_cfg, "event_manager", None)
        if em is None:
            return

        # run_map: device_id -> List[BreakEvent]
        run_map = (em.break_events.get(self.run_id, {}) or {})

        for dev_id, dev in self.device_registry.all().items():
            # planned windows from cfg (most devices)
            planned = []
            cfg = getattr(dev, "cfg", None)
            if cfg is not None and hasattr(cfg, "break_windows"):
                planned = list(cfg.break_windows or [])

            # planned windows from end_device_cfg (KnifeEnd etc.)
            ed_cfg = getattr(dev, "end_device_cfg", None)
            if ed_cfg is not None and hasattr(ed_cfg, "break_windows"):
                planned = list(ed_cfg.break_windows or [])

            # convert BreakEvent -> BreakWindow List
            run_events = list(run_map.get(dev_id, []) or [])

            run_wins: list[BreakWindow] = [
                {"start": float(ev.start), "end": float(ev.end)}
                for ev in run_events
            ]

            if not planned and not run_wins:
                continue

            effective = merge_break_windows(planned, run_wins)

            if hasattr(dev, "set_break_windows"):
                dev.set_break_windows(effective)
            else:
                raise ValueError(f"Device does not support setting break windows: {dev_id}")

    def _apply_rate_changes(self) -> None:
        """
        Schedule rate_change events for this run_id.

        Source:
            scenario_cfg.event_manager.rate_change_events[run_id][device_id] -> List[RateChangeEvent]

        Each RateChangeEvent uses:
            start: trigger time
            params["interval"]: new interval
        """
        if self.run_id is None:
            return

        em = getattr(self.scenario_cfg, "event_manager", None)
        if em is None:
            return

        run_map = em.rate_change_events.get(self.run_id, {}) or {}

        for dev_id, evs in run_map.items():

            if dev_id == 'all':
                # all converyors change rate
                for conv in self.conveyors.values():
                    for ev in (evs or []):
                        self.env.process(self._run_rate_change_event(conv.id, conv, ev))
                continue

            # 找到设备实例
            dev = self.device_registry.all().get(dev_id)
            if dev is None:
                raise KeyError(f"rate_change references unknown device_id: {dev_id}")

            # 必须支持 set_interval
            if not hasattr(dev, "set_interval"):
                raise ValueError(f"Device does not support set_interval: {dev_id}")

            for ev in (evs or []):
                # 每个事件一个 process（简单直观）
                self.env.process(self._run_rate_change_event(dev_id, dev, ev))

    def _run_rate_change_event(self, dev_id: str, dev: object, ev):
        """
        One scheduled rate_change event.
        """
        # ev.start is absolute simulation time
        delay = float(ev.start) - float(self.env.now)
        if delay > 0:
            yield self.env.timeout(delay)

        # interval comes from params
        new_interval = float(ev.params["interval"])

        # apply
        dev.set_interval(new_interval)

        # optional log
        try:
            self.log(f"[{self.env.now:0.2f}] rate_change | {dev_id}.interval = {new_interval}")
            print(f"[{self.env.now:0.2f}] rate_change | {dev_id}.interval = {new_interval}")
        except Exception:
            pass

    def _apply_occupancy_sets(self) -> None:
        """
        Schedule occupancy_set events for this run_id.

        Source:
            scenario_cfg.event_manager.occupancy_set_events[run_id][device_id] -> List[OccupancySetEvent]

        Each OccupancySetEvent uses:
            start: trigger time
            params: arbitrary dict interpreted by device.apply_state(params)
        """
        if self.run_id is None:
            return

        em = getattr(self.scenario_cfg, "event_manager", None)
        if em is None:
            return

        run_map = em.occupancy_set_events.get(self.run_id, {}) or {}

        for dev_id, evs in run_map.items():
            dev = self.device_registry.all().get(dev_id)
            if dev is None:
                raise KeyError(f"occupancy_set references unknown device_id: {dev_id}")

            # 必须支持 apply_state
            if not hasattr(dev, "apply_state"):
                raise ValueError(
                    f"Device does not support apply_state (required for occupancy_set): {dev_id}"
                )

            for ev in (evs or []):
                self.env.process(self._run_occupancy_set_event(dev_id, dev, ev))

    def _run_occupancy_set_event(self, dev_id: str, dev: object, ev):
        """
        One scheduled occupancy_set event (one-shot).
        """
        delay = float(ev.start) - float(self.env.now)
        if delay > 0:
            yield self.env.timeout(delay)

        # apply state override
        dev.apply_state(dict(ev.params or {}))

        # optional log
        try:
            self.log(f"[{self.env.now:0.2f}] occupancy_set | {dev_id} params={ev.params}")
        except Exception:
            pass

    def run(self, until: Optional[float] = None):
        t = until if until is not None else self.manager_cfg.until
        self.env.run(until=t)

        # --- sim_manager.py ---
    def save_info(self, out_dir: Optional[str] = None):
        if out_dir is None:
            self.monitor.save_info()
        else:
            self.monitor.save_info_to(out_dir, clear_first=True)




def _collect_run_ids_from_event_manager(scfg: ScenarioConfig) -> list[str]:
    """
    Collect run_ids from scenario_cfg.event_manager.
    If no event_manager / no keys exist, fallback to ['r001'].
    """
    em = getattr(scfg, "event_manager", None)
    if em is None:
        return ["r001"]

    keys: Set[str] = set()

    for m in [
        getattr(em, "break_events", None),
        getattr(em, "rate_change_events", None),
        getattr(em, "occupancy_set_events", None),
    ]:
        if isinstance(m, dict):
            keys.update(m.keys())

    if not keys:
        return ["r001"]

    return sorted(keys)


def run_montecarlo_for_scenario(
    scenario_id: str,
    *,
    until: Optional[float] = None,
    out_base_dir: Optional[str] = None,
    log_fn=print,
):
    """
    Run simulation for each run_id (rxxx) in a loop and dump outputs to:
      <out_base_dir>/<scenario_id>/<run_id>/

    Default out_base_dir:
      WEIJIA_BASE_DIR/ui_factory/montecarlo
    """
    scfg = load_scenario(scenario_id)

    run_ids = _collect_run_ids_from_event_manager(scfg)

    if out_base_dir is None:
        out_base_dir = os.path.join(WEIJIA_BASE_DIR, "montecarlo")

    scenario_out_dir = os.path.join(out_base_dir, scenario_id)
    os.makedirs(scenario_out_dir, exist_ok=True)

    for rid in run_ids:
        start_time = time.time()
        print(f"Starting simulation {rid}...")
        # per-run output folder
        run_out_dir = os.path.join(scenario_out_dir, rid)
        os.makedirs(run_out_dir, exist_ok=True)

        manager_cfg_override = SimManagerConfig(
            run_id=rid,
        )

        mgr = SimManager(
            scenario_cfg=scfg,
            log_fn=log_fn,
            manager_cfg_override=manager_cfg_override,
        )

        mgr.run()
        end_time = time.time()
        print(f"Simulation {rid} finished in {end_time - start_time:0.2f} seconds.")

        # save to run_out_dir
        mgr.save_info(out_dir=run_out_dir)

        try:
            log_fn(f"[MonteCarlo] scenario={scenario_id} run_id={rid} -> {run_out_dir}")
        except Exception:
            pass


def single_run():
    file_name = 's_multi_4_real'
    scfg = load_scenario(file_name)
    get_logger(filename=file_name)
    manager_cfg_override = SimManagerConfig(
        until=900.0,
        run_id='r001',
    )
    # 2️⃣ pass dataclass into manager
    manager = SimManager(
        scenario_cfg=scfg,
        manager_cfg_override=manager_cfg_override
    )
    start_time = time.time()
    print("Starting simulation...")
    manager.run()
    end_time = time.time()
    print(f"Simulation finished in {end_time - start_time:0.2f} seconds.")
    print("records head:", manager.save_info())


def _mc_worker_one_run(
    scenario_id: str,
    run_id: str,
    *,
    until: Optional[float],
    out_base_dir: str,
    enable_console_log: bool = False,
) -> dict:
    """
    Worker: run ONE (scenario_id, run_id) in an isolated process.

    Returns:
        {"run_id": ..., "out_dir": ..., "elapsed": ..., "ok": True/False, "error": "..."}
    """
    start_time = time.time()
    try:
        scfg = load_scenario(scenario_id)

        # (optional) override sim_time.until if caller provides until
        if until is not None:
            # keep same structure as your cfg usage; be defensive
            scfg.meta.setdefault("sim_time", {})
            scfg.meta["sim_time"]["until"] = float(until)

        # per-run output folder
        scenario_out_dir = os.path.join(out_base_dir, scenario_id)
        run_out_dir = os.path.join(scenario_out_dir, run_id)
        os.makedirs(run_out_dir, exist_ok=True)

        # IMPORTANT: do not print too much in worker; parallel console is messy
        start_time = time.time()
        if enable_console_log:
            print(f"[MC] start scenario={scenario_id} run_id={run_id}")

        mgr = SimManager(
            scenario_cfg=scfg,
            log_fn=(print if enable_console_log else (lambda *a, **k: None)),
            manager_cfg_override=SimManagerConfig(run_id=run_id),
        )

        mgr.run()
        sim_elapsed = time.time() - start_time

        mgr.save_info(out_dir=run_out_dir)

        elapsed = time.time() - start_time
        return {"run_id": run_id, "out_dir": run_out_dir, "sim_elapsed": sim_elapsed, "elapsed": elapsed, "ok": True, "error": ""}
    except Exception as e:
        elapsed = time.time() - start_time
        return {
            "run_id": run_id,
            "out_dir": "",
            "elapsed": elapsed,
            "ok": False,
            "error": f"{type(e).__name__}: {e}\n{traceback.format_exc()}",
        }

def run_montecarlo_parallel_for_scenario(
    scenario_id: str,
    *,
    until: Optional[float] = None,
    out_base_dir: Optional[str] = None,
    max_workers: Optional[int] = None,
    enable_console_log: bool = False,
):
    """
    Parallel MonteCarlo: run each run_id in its own process.

    Output:
      <out_base_dir>/<scenario_id>/<run_id>/

    Notes:
    - Uses ProcessPoolExecutor, safe for SimPy isolation.
    - On Windows, MUST be called under: if __name__ == "__main__": ...
    """
    scfg = load_scenario(scenario_id)
    run_ids = _collect_run_ids_from_event_manager(scfg)  # same logic you already use
    # your sequential runner is here: :contentReference[oaicite:1]{index=1}

    if out_base_dir is None:
        out_base_dir = os.path.join(WEIJIA_BASE_DIR, "montecarlo")

    scenario_out_dir = os.path.join(out_base_dir, scenario_id)
    os.makedirs(scenario_out_dir, exist_ok=True)

    # build tasks
    tasks = []
    for rid in run_ids:
        tasks.append((scenario_id, rid, until, out_base_dir, enable_console_log))

    results: list[dict] = []
    t0 = time.time()

    with ProcessPoolExecutor(max_workers=max_workers) as ex:
        fut_map = {
            ex.submit(
                _mc_worker_one_run,
                scenario_id,
                rid,
                until=until,
                out_base_dir=out_base_dir,
                enable_console_log=enable_console_log,
            ): rid
            for (_, rid, _, _, _) in tasks
        }

        for fut in as_completed(fut_map):
            rid = fut_map[fut]
            try:
                r = fut.result()
            except Exception as e:
                r = {"run_id": rid, "out_dir": "", "elapsed": 0.0, "ok": False, "error": f"{type(e).__name__}: {e}"}

            results.append(r)

            if r["ok"]:
                print(f"[MC][OK]   {rid} -> {r['out_dir']}  sim_time:{r['sim_elapsed']:.2f} (total time {r['elapsed']:.2f}s)")
            else:
                print(f"[MC][FAIL] {rid} ({r['elapsed']:.2f}s)\n{r['error']}")

    elapsed_all = time.time() - t0
    ok_n = sum(1 for r in results if r["ok"])
    print(f"[MC] done scenario={scenario_id} ok={ok_n}/{len(results)} elapsed={elapsed_all:.2f}s")

    return results


if __name__ == "__main__":
    # 1️⃣ load from input/
    #single_run()
    #run_montecarlo_for_scenario(
    #    "s_multi_4_real_rate_change",
    #)

    run_montecarlo_parallel_for_scenario(
        "s_multi_4_real_rate_change",
        max_workers=4,          # 不填就默认=CPU核数
    )
