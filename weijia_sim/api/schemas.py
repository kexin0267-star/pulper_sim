from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str = "ok"
    time: datetime = Field(default_factory=datetime.utcnow)


class ScenarioListResponse(BaseModel):
    scenarios: list[str]


class RunIdListResponse(BaseModel):
    scenario_id: str
    run_ids: list[str]


class SimulateRequest(BaseModel):
    scenario_id: str = Field(..., description="Scenario file name without extension, e.g. 's_multi_4_real_rate_change'")
    run_id: str = Field("r001", description="Run id key used for event_manager maps, e.g. 'r001'")
    until: Optional[float] = Field(None, description="Override sim end time (same unit as scenario sim_time.until)")
    output_others: bool = Field(False, description="Whether to also export per-target CSVs and other optional outputs")
    out_dir: Optional[str] = Field(
        None,
        description="Optional absolute output directory. If omitted, a unique folder under WEIJIA_BASE_DIR/api_output is created.",
    )


class SimulateResponse(BaseModel):
    ok: bool
    scenario_id: str
    run_id: str
    out_dir: str
    files: list[str] = Field(default_factory=list)
    elapsed_s: float
    error: str = ""
    meta: dict[str, Any] = Field(default_factory=dict)
