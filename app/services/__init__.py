"""Service container exposing patchable module-level instances."""

from pathlib import Path

from dotenv import load_dotenv

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
load_dotenv(_PROJECT_ROOT / ".env", override=False)
load_dotenv(_PROJECT_ROOT / "TalkTrans" / ".env", override=False)

from app.security.egress_filter import IntegratedEgressFilter
from src.core.orchestrator import Orchestrator

from .memory_store import AppMemoryService
from .orchestrator import ChatResult, OrchestratorService
from .speech_to_text import SpeechToTextService
from .tool_executor import ToolCallRequest, ToolExecutor

_core_orchestrator = Orchestrator()

egress_filter = IntegratedEgressFilter()
memory_store = AppMemoryService(store=_core_orchestrator.memory_store)
tool_executor = ToolExecutor(core=_core_orchestrator.tool_executor)
speech_to_text = SpeechToTextService()
llm = _core_orchestrator.pllm
orchestrator = OrchestratorService(core=_core_orchestrator, egress_filter=egress_filter)

__all__ = [
    "ChatResult",
    "OrchestratorService",
    "SpeechToTextService",
    "ToolCallRequest",
    "ToolExecutor",
    "AppMemoryService",
    "egress_filter",
    "llm",
    "memory_store",
    "orchestrator",
    "speech_to_text",
    "tool_executor",
]
