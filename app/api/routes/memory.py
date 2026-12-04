"""GET /memory and POST /memory endpoints."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Query, status

import app.services as services
from app.api.models import MemoryQueryResponse, MemoryUpdateRequest, MemoryUpdateResponse

router = APIRouter()


@router.get("/memory", response_model=MemoryQueryResponse, status_code=status.HTTP_200_OK)
async def get_memory(
    session_id: str = Query(default="default", min_length=1),
    keys: Optional[str] = Query(default=None),
) -> MemoryQueryResponse:
    key_list = [k.strip() for k in keys.split(",") if k.strip()] if keys else None
    entries = services.memory_store.query(session_id=session_id, keys=key_list)
    return MemoryQueryResponse(
        session_id=session_id,
        entries=entries,
        total_keys=len(entries),
    )


@router.post("/memory", response_model=MemoryUpdateResponse, status_code=status.HTTP_200_OK)
async def update_memory(request: MemoryUpdateRequest) -> MemoryUpdateResponse:
    updated = services.memory_store.update(
        session_id=request.session_id,
        entries=request.entries,
    )
    return MemoryUpdateResponse(
        status="updated",
        session_id=request.session_id,
        updated_keys=updated,
    )
