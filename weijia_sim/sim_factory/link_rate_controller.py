from __future__ import annotations
from dataclasses import dataclass
from typing import Any, Iterable, Optional

@dataclass
class RateCtrlCfg:
    check_dt: float = 1.0

    # deadband
    hi: float = 0.90   # downstream too full -> slow upstream
    lo: float = 0.60   # downstream empty enough -> speed up upstream

    # step factors (slow down faster than speed up is usually more stable)
    step_down: float = 1.10  # interval *= 1.10
    step_up: float = 0.97    # interval *= 0.97

    min_interval: float = 0.05
    max_interval: float = 10.0

    # optional: ignore tiny changes
    min_rel_change: float = 0.01


class LinkRateController:
    """
    Scan all links:
      if downstream has congestion_ratio()
      and upstream has set_interval() + interval,
      then adapt upstream interval based on downstream congestion.

    Notes:
    - This is a "local" backpressure controller.
    - Chained effect happens naturally if you scan links from bottom to top
      (or run multiple passes each tick).
    """

    def __init__(self, env, *, device_registry, links: Iterable[Any], cfg: Optional[RateCtrlCfg] = None):
        self.env = env
        self.reg = device_registry
        self.links = list(links)
        self.cfg = cfg or RateCtrlCfg()

    def start(self):
        self.env.process(self._run())

    def _is_adjustable(self, dev) -> bool:
        return hasattr(dev, "set_interval") and hasattr(dev, "interval")

    def _has_congestion(self, dev) -> bool:
        return hasattr(dev, "congestion_ratio") and callable(getattr(dev, "congestion_ratio"))

    def _apply(self, upstream, pressure: float) -> None:
        if not self._is_adjustable(upstream):
            return

        itv = float(upstream.interval)

        # deadband -> no action
        if self.cfg.lo < pressure < self.cfg.hi:
            return

        if pressure >= self.cfg.hi:
            new_itv = min(self.cfg.max_interval, itv * self.cfg.step_down)
        else:  # pressure <= lo
            new_itv = max(self.cfg.min_interval, itv * self.cfg.step_up)

        # ignore tiny changes
        if abs(new_itv - itv) / max(1e-12, itv) < self.cfg.min_rel_change:
            return

        upstream.set_interval(new_itv)

    def _run(self):
        while True:
            yield self.env.timeout(self.cfg.check_dt)

            # 你可以把这里做成多 pass，让链式回压更明显
            # for _ in range(2):  # <- 想更“传导”，开 2-3 次就行
            for lk in self.links:
                # your LinkConfig fields: from_id, to_id
                try:
                    upstream = self.reg.get(lk.from_id)
                    downstream = self.reg.get(lk.to_id)
                except Exception:
                    continue

                if not self._has_congestion(downstream):
                    continue

                pressure = float(downstream.congestion_ratio())

                # Only slow/accelerate upstream devices that support set_interval
                if self._is_adjustable(upstream):
                    self._apply(upstream, pressure)
