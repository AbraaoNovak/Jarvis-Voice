"""Live system information for the interface."""

from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel

router = APIRouter(tags=["system"])


class GpuOut(BaseModel):
    name: str
    memory_used_mib: int
    memory_total_mib: int
    utilization_percent: int | None


class SystemResponse(BaseModel):
    gpus: list[GpuOut]


@router.get("/system", response_model=SystemResponse)
async def system(request: Request) -> SystemResponse:
    gpus = await request.app.state.gpu_monitor.status()
    return SystemResponse(gpus=[GpuOut.model_validate(gpu, from_attributes=True) for gpu in gpus])
