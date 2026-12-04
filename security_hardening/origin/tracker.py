"""Origin tracking and TOOL_DERIVED authorization for autonomous-chain blocks."""

import logging
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Union

from ..config import load_config_if_exists, load_yaml
from ..shared import Origin, TaintLabel
from ..memory.gate import ProvenanceGate
from ..memory.system import MemorySystem

logger = logging.getLogger("security.origin")


@dataclass(frozen=True)
class ToolInvocation:
    tool_name: str
    args: Dict
    origin: Origin
    parent_invocation_id: Optional[str] = None
    id: str = ""


class OriginTracker:
    """Records tool invocations and classifies their origin."""

    def __init__(self, max_chain_depth: int = 3, log_invocations: bool = True) -> None:
        self.max_chain_depth = max_chain_depth
        self.log_invocations = log_invocations
        self.invocation_history: List[ToolInvocation] = []

    @classmethod
    def from_config(
        cls, path: Optional[Union[str, Path]] = None
    ) -> "OriginTracker":
        try:
            if path is None:
                config = load_config_if_exists("origin_config.yaml")
            else:
                config = load_yaml(path)
            tracking = config["origin"]["tracking"]
            return cls(
                max_chain_depth=int(tracking.get("max_chain_depth", 3)),
                log_invocations=bool(tracking.get("log_invocations", True)),
            )
        except Exception:  # noqa: BLE001 - config is optional
            return cls()

    def record_invocation(
        self,
        tool_name: str,
        args: Dict,
        origin: Origin,
        parent_invocation_id: Optional[str] = None,
    ) -> str:
        invocation_id = str(uuid.uuid4())
        invocation = ToolInvocation(
            id=invocation_id,
            tool_name=tool_name,
            args=args,
            origin=origin,
            parent_invocation_id=parent_invocation_id,
        )
        self.invocation_history.append(invocation)
        if self.log_invocations:
            logger.info(
                "Tool invocation recorded: %s origin=%s parent=%s id=%s",
                tool_name,
                origin.value,
                parent_invocation_id,
                invocation_id,
            )
        return invocation_id

    def determine_origin(
        self,
        triggered_by_user_request: bool,
        triggered_by_tool_output: bool,
        parent_invocation_id: Optional[str] = None,
        input_modality: Optional[str] = None,
    ) -> Origin:
        if triggered_by_user_request:
            return (
                Origin.USER_VOICE
                if input_modality == "voice"
                else Origin.USER_TEXT
            )
        if triggered_by_tool_output:
            return Origin.TOOL_DERIVED
        return Origin.SYSTEM

    def chain_depth(self, invocation_id: str) -> int:
        depth = 0
        by_id = {invocation.id: invocation for invocation in self.invocation_history}
        current = by_id.get(invocation_id)
        while current and current.parent_invocation_id:
            depth += 1
            current = by_id.get(current.parent_invocation_id)
        return depth


class AuthorizationChecker:
    """Blocks TOOL_DERIVED invocations that lack a user request."""

    def __init__(
        self,
        block_autonomous_chains: bool = True,
        tool_derived_requires_user_request: bool = True,
        alert_on_block: bool = True,
    ) -> None:
        self.block_autonomous_chains = block_autonomous_chains
        self.tool_derived_requires_user_request = (
            tool_derived_requires_user_request
        )
        self.alert_on_block = alert_on_block
        self.blocked_invocations: List[str] = []

    @classmethod
    def from_config(
        cls, path: Optional[Union[str, Path]] = None
    ) -> "AuthorizationChecker":
        try:
            if path is None:
                config = load_config_if_exists("origin_config.yaml")
            else:
                config = load_yaml(path)
            authorization = config["origin"]["authorization"]
            return cls(
                block_autonomous_chains=bool(
                    authorization.get("block_autonomous_chains", True)
                ),
                tool_derived_requires_user_request=bool(
                    authorization.get("tool_derived_requires_user_request", True)
                ),
                alert_on_block=bool(
                    authorization.get("alert_on_block", True)
                ),
            )
        except Exception:  # noqa: BLE001 - config is optional
            return cls()

    def authorize_invocation(
        self,
        tool_name: str,
        origin: Origin,
        user_request_present: bool,
    ) -> bool:
        if origin != Origin.TOOL_DERIVED or user_request_present:
            return True

        if not self.block_autonomous_chains:
            return True
        if not self.tool_derived_requires_user_request:
            return True

        self.blocked_invocations.append(tool_name)
        if self.alert_on_block:
            logger.warning(
                "Blocked autonomous tool invocation: %s (origin=%s)",
                tool_name,
                origin.value,
            )
        return False


class MemorySystemWithOrigin(MemorySystem):
    """Memory system that enforces origin authorization before provenance checks."""

    def __init__(
        self,
        db_path: str = ":memory:",
        provenance_gate: Optional[ProvenanceGate] = None,
        auth_checker: Optional[AuthorizationChecker] = None,
        encryption_key: Optional[bytes] = None,
        encryption_key_id: int = 1,
    ) -> None:
        super().__init__(
            db_path=db_path,
            provenance_gate=provenance_gate,
            encryption_key=encryption_key,
            encryption_key_id=encryption_key_id,
        )
        self.auth_checker = auth_checker or AuthorizationChecker()

    def write_with_origin_check(
        self,
        caller: str,
        key: str,
        value: str,
        taint: TaintLabel,
        session_id: str,
        origin: Origin,
        user_request_present: bool,
        tool_name: str = "memory_write",
    ) -> None:
        if not self.auth_checker.authorize_invocation(
            tool_name=tool_name,
            origin=origin,
            user_request_present=user_request_present,
        ):
            raise PermissionError(
                f"Blocked {origin.value} memory write without user request: "
                f"key={key}"
            )

        self.write(caller, key, value, taint, session_id)
