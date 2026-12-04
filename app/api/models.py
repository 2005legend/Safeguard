"""Pydantic request & response models for Safeguard FastAPI endpoints."""

from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator, model_validator


class ChatMessage(BaseModel):
    role: str = Field(..., description="Message role: user, assistant, or system")
    content: str = Field(..., min_length=1, description="Message text")

    @field_validator("role")
    @classmethod
    def validate_role(cls, v: str) -> str:
        allowed = {"user", "assistant", "system"}
        if v not in allowed:
            raise ValueError(f"Invalid role '{v}'. Must be one of {sorted(allowed)}")
        return v


class ChatRequest(BaseModel):
    session_id: str = Field(default="default", min_length=1)
    message: Optional[str] = Field(default=None)
    messages: Optional[List[ChatMessage]] = Field(default=None)
    memory: Optional[Dict[str, Any]] = Field(default=None)
    language_code: str = Field(default="en-US")

    @model_validator(mode="after")
    def ensure_message_or_messages(self) -> "ChatRequest":
        if self.messages is not None and len(self.messages) > 0:
            return self
        if self.message is not None and self.message.strip():
            return self
        raise ValueError("Either non-empty 'message' or non-empty 'messages' is required")


class ToolCall(BaseModel):
    tool_name: str
    arguments: Dict[str, Any] = Field(default_factory=dict)
    verdict: Optional[str] = None


class ChatResponse(BaseModel):
    response: str
    session_id: str = "default"
    tool_calls: List[ToolCall] = Field(default_factory=list)
    requires_confirmation: bool = False
    confirmation_id: Optional[str] = None
    action_id: Optional[str] = None
    decision: str = "completed"
    persona_level: str = "balanced"
    speech_rate: str = "normal"


class TranscriptionResult(BaseModel):
    text: str
    confidence: float = Field(..., ge=0.0, le=1.0)
    language: str = "en-US"
    codemix_text: Optional[str] = None
    english_translation: Optional[str] = None
    readback_required: bool = False
    readback_prompt: Optional[str] = None
    backend: str = "voice_api_bridge"


class VoiceResponse(BaseModel):
    transcription: TranscriptionResult
    response: str
    session_id: str = "default"
    tool_calls: List[ToolCall] = Field(default_factory=list)
    requires_confirmation: bool = False
    confirmation_id: Optional[str] = None
    action_id: Optional[str] = None
    decision: str = "completed"
    persona_level: str = "balanced"
    tts_hints: Optional[Dict[str, Any]] = None


class ConfirmationDecision(str, Enum):
    APPROVE = "approve"
    REJECT = "reject"


class ConfirmRequest(BaseModel):
    session_id: str = Field(default="default", min_length=1)
    confirmation_id: Optional[str] = Field(default=None)
    action_id: Optional[str] = Field(default=None)
    token: Optional[str] = Field(default=None)
    decision: ConfirmationDecision
    auth_phrase: Optional[str] = Field(default=None)

    @model_validator(mode="after")
    def require_identifier(self) -> "ConfirmRequest":
        if not (self.action_id or self.confirmation_id or self.token):
            raise ValueError("One of 'action_id', 'confirmation_id', or 'token' is required")
        return self

    @property
    def effective_action_id(self) -> Optional[str]:
        return self.action_id or self.confirmation_id


class ConfirmResponse(BaseModel):
    status: str
    executed: bool
    result: Optional[Any] = None
    message: str


class MemoryEntry(BaseModel):
    key: str
    value: Any


class MemoryQueryResponse(BaseModel):
    session_id: str
    entries: Dict[str, Any] = Field(default_factory=dict)
    total_keys: int = 0


class MemoryUpdateRequest(BaseModel):
    session_id: str = Field(default="default", min_length=1)
    entries: Dict[str, Any] = Field(..., min_length=1)

    @field_validator("entries")
    @classmethod
    def ensure_non_empty_entries(cls, v: Dict[str, Any]) -> Dict[str, Any]:
        if not v:
            raise ValueError("entries must not be empty")
        return v


class MemoryUpdateResponse(BaseModel):
    status: str = "updated"
    session_id: str
    updated_keys: List[str] = Field(default_factory=list)


class PersonaUpdateRequest(BaseModel):
    session_id: str = Field(default="default", min_length=1)
    level: str = Field(..., pattern="^(novice|balanced|expert)$")
    accessibility_mode: Optional[bool] = None


class PersonaResponse(BaseModel):
    session_id: str
    level: str
    friction_multiplier: float
    speech_rate: str
    max_sentences: int
    jargon: str
    comprehension_checks: bool
    accessibility_mode: bool
    steps: str
    version: int
