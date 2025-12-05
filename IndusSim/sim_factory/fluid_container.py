# fluid_container.py
from __future__ import annotations
from sim_settings import SimSetting
from commons import DeviceType
class FluidContainer:
    """
    Base class for any simulation unit that *holds fluid*.
    Only metadata is defined here:
        - id
        - capacity

    Flow behaviors are implemented in subclasses (Tank, Pulper, etc).
    """

    def __init__(self, device_id: str,
                 capacity: float,
                 sim_settings: SimSetting,
                 device_type: DeviceType) -> None:
        self.id = device_id
        self.capacity = capacity
        self.sim_settings = sim_settings
        self.link_flow_rates = {} # downstream
        self.link_flow_delay = {}
        self.device_type = device_type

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