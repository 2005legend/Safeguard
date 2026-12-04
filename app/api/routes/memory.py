"""GET /memory, POST /memory, GET /memory/entries, DELETE /memory/{key}."""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query, status

import app.services as services
from app.api.models import (
    MemoryDeleteResponse,
    MemoryEntriesResponse,
    MemoryEntryMeta,
    MemoryQueryResponse,
    MemoryUpdateRequest,
    MemoryUpdateResponse,
)

router = APIRouter()

EXPIRING_SOON_SECONDS = 24 * 60 * 60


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


@router.get(
    "/memory/entries",
    response_model=MemoryEntriesResponse,
    status_code=status.HTTP_200_OK,
)
async def get_memory_entries(
    session_id: str = Query(default="default", min_length=1),
    include_expired: bool = Query(default=False),
) -> MemoryEntriesResponse:
    """Metadata-rich view for the Memory Inspector (source, confidence, TTL)."""
    raw: List[Dict[str, Any]] = services.memory_store.entries(
        session_id, include_expired=include_expired
    )
    now = time.time()
    entries = [MemoryEntryMeta(**item) for item in raw]
    conflicts = [entry.key for entry in entries if entry.conflict]
    expiring_soon = [
        entry.key
        for entry in entries
        if entry.expires_at is not None
        and 0 <= float(entry.expires_at) - now <= EXPIRING_SOON_SECONDS
    ]
    return MemoryEntriesResponse(
        session_id=session_id,
        entries=entries,
        total_keys=len(entries),
        conflicts=conflicts,
        expiring_soon=expiring_soon,
    )


@router.delete(
    "/memory/{key}",
    response_model=MemoryDeleteResponse,
    status_code=status.HTTP_200_OK,
)
async def delete_memory_entry(
    key: str,
    session_id: str = Query(default="default", min_length=1),
) -> MemoryDeleteResponse:
    removed = services.memory_store.delete(session_id, key)
    if not removed:
        raise HTTPException(status_code=404, detail=f"Memory key '{key}' not found")
    return MemoryDeleteResponse(
        status="deleted", session_id=session_id, key=key, removed=True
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
