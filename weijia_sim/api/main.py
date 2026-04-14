from __future__ import annotations

from fastapi import FastAPI, HTTPException
from fastapi.responses import RedirectResponse

from weijia_sim.api.schemas import (
    HealthResponse,
    ScenarioListResponse,
    RunIdListResponse,
    SimulateRequest,
    SimulateResponse,
)
from weijia_sim.api.service import list_scenarios, list_run_ids, run_simulation


app = FastAPI(title="Weijia Simulation API", version="0.1.0")


@app.get("/", include_in_schema=False)
def root() -> RedirectResponse:
    return RedirectResponse(url="/docs")


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse()


@app.get("/scenarios", response_model=ScenarioListResponse)
def scenarios() -> ScenarioListResponse:
    return ScenarioListResponse(scenarios=list_scenarios())


@app.get("/scenarios/{scenario_id}/runs", response_model=RunIdListResponse)
def scenario_runs(scenario_id: str) -> RunIdListResponse:
    try:
        run_ids = list_run_ids(scenario_id=scenario_id)
    except Exception as e:
        raise HTTPException(status_code=404, detail=f"{type(e).__name__}: {e}")
    return RunIdListResponse(scenario_id=scenario_id, run_ids=run_ids)


@app.post("/simulate", response_model=SimulateResponse)
def simulate(req: SimulateRequest) -> SimulateResponse:
    res = run_simulation(
        scenario_id=req.scenario_id,
        until=req.until,
        output_others=req.output_others,
        out_dir=req.out_dir,
    )
    if not res["ok"]:
        raise HTTPException(status_code=400, detail=res.get("error", "Simulation failed"))
    return SimulateResponse(ok=res["ok"], scenario_id=res["scenario_id"])
