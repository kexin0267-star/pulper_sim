# fluid_container.py
from __future__ import annotations

from typing import List
import simpy

from .custom_container import MinLevelContainer
from .sim_settings import SimSetting
from .commons import DeviceType, TankRecorder   # ⬅️ add TankRecorder
from .logger import log                         # ⬅️ add log
from decimal import Decimal
class FluidContainer:
    """
    Base class for any simulation unit that *holds fluid*.
    Only metadata is defined here:
        - id
        - capacity

    Flow behaviors are implemented in subclasses (Tank, Pulper, etc).
    """

    def __init__(self, device_id: str,
                 capacity: Decimal,
                 sim_settings: SimSetting,
                 device_type: DeviceType) -> None:
        self.id = device_id
        self.capacity = capacity
        self.sim_settings = sim_settings
        self.link_flow_rates = {} # downstream
        self.link_flow_delay = {}
        self.device_type = device_type
        self.maximum_level_volume = None
        self.minimum_level_volume = None
        self.container: MinLevelContainer = None
        self.linked_tank_link_info = {}

    def __repr__(self):
        return f"{self.__class__.__name__}(id={self.id!r}, capacity={self.capacity})"

    # ------------------------------------------------------------------
    # Process lifecycle (subclasses override)
    # ------------------------------------------------------------------
    def init_process(self):
        """Start internal SimPy processes (Tank get_process, etc)."""
        pass

    # ------------------------------------------------------------------
    # PUBLIC INTERFACE (optional to implement)
    # ------------------------------------------------------------------
    def put(self, *args, **kwargs):
        """Public API for adding fluid. Subclasses override if applicable."""
        raise NotImplementedError(f"{self.__class__.__name__} does not implement put().")

    def get(self, *args, **kwargs):
        """Public API for removing fluid. Subclasses override if applicable."""
        raise NotImplementedError(f"{self.__class__.__name__} does not implement get().")

    # ------------------------------------------------------------------
    # INTERNAL SIMPY HOOKS
    # Subclasses implement these for their SimPy processes
    # ------------------------------------------------------------------
    def _put_process(self, *args, **kwargs):
        """SimPy process for put(). Subclasses override."""
        raise NotImplementedError(f"{self.__class__.__name__} does not implement _put_process().")

    def _get_process(self, *args, **kwargs):
        """SimPy process for get(). Subclasses override."""
        raise NotImplementedError(f"{self.__class__.__name__} does not implement _get_process().")

    def  set_linked_container(self,  *args, **kwargs):
        raise NotImplementedError(f"{self.__class__.__name__} does not implement set_linked_container.")
    def  set_linked_container_info(self,  *args, **kwargs):
        raise NotImplementedError(f"{self.__class__.__name__} does not implement set_linked_container_info.")
    def get_plannable_free_capacity(self,  *args, **kwargs):
        raise NotImplementedError(f"{self.__class__.__name__} does not implement set_linked_container.")


class FluidContainerManager:
    def __init__(self,
                 env: simpy.Environment,
                 sim_settings: SimSetting,
                 fluid_instances: List[FluidContainer],
                 tank_recorder: TankRecorder | None = None):
        self.env = env
        self.sim_settings = sim_settings
        self.fluid_instances = fluid_instances
        self.tank_recorder = tank_recorder or TankRecorder()

        # Attach recorder to any container that knows how to accept it
        for inst in self.fluid_instances:
            if hasattr(inst, "set_recorder"):
                inst.set_recorder(self.tank_recorder)
            elif hasattr(inst, "set_tank_recorder"):
                inst.set_tank_recorder(self.tank_recorder)

    def monitor(self):
        """
        Generic level monitor for all FluidContainer subclasses.
        """
        dt = self.sim_settings.pipe_flow_dt
        offset = 0.1
        # wait offset from time 0
        yield self.env.timeout(offset)

        while True:
            current_time = self.sim_settings.get_current_time(self.env.now)

            for unit in self.fluid_instances:
                level, max_volume, min_volume = unit.get_monitor_state()

                log(f"[{current_time}] LEVEL MONITOR | {unit.device_type} {unit.id}: {level:.3f} m³")

                self.tank_recorder.record(
                    tank_id=unit.id,
                    source_id="monitor",
                    action="monitor",
                    volume=0.0,
                    timestamp=current_time,
                    max_volume=max_volume,
                    min_volume=min_volume,
                    current_level=level,
                    sim_time=self.env.now,
                    capacity=unit.capacity,
                )

            yield self.env.timeout(dt)