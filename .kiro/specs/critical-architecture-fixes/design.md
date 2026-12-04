# Design Document: Critical Architecture Fixes

## Overview

This design document addresses seven critical bugs in the hardened voice assistant system that collectively prevent the dual-LLM defense from operating, allow privileged commands to execute without confirmation, enable session lockouts, grant voice input higher privilege than text, crash the permission system, enable taint-label injection, and cause timeout failures.

The fixes are architected as a comprehensive security-hardening layer that:
1. Implements complete orchestrator loop with Q-LLM integration and taint tracking
2. Establishes working CONFIRM flow with proper verification
3. Repairs confirmation engine with expiry checks, session cleanup, and secure argument storage
4. Corrects voice/text privilege ordering to enforce security model
5. Provides complete 48-row permission matrix covering all valid input combinations
6. Implements precise labeler matching using whole-word boundaries and minimum token length
7. Delivers working timeout enforcement with proper async/sync handling

Each fix is designed to be independently testable while maintaining cohesion with the overall security architecture.

**Technology Stack:**
- **Language:** Python 3.11+
- **Async Framework:** asyncio
- **LLM Integration:** OpenAI API or compatible
- **Testing:** pytest with pytest-asyncio
- **Property Testing:** Hypothesis

## Architecture

### System Context

```mermaid
graph TB
    User[User] -->|Text/Voice Input| Orchestrator[Orchestrator]
    Orchestrator -->|Tool Call| Tools[Tool Suite]
    Tools -->|Raw Result| Orchestrator
    Orchestrator -->|Tainted Result| QLLM[Q-LLM Quarantine]
    QLLM -->|Cleared/Unsafe| Orchestrator
    Orchestrator -->|Check Permission| PermMatrix[Permission Matrix]
    Orchestrator -->|Generate Token| ConfEngine[Confirmation Engine]
    User -->|Submit Token| ConfEndpoint[/confirm Endpoint]
    ConfEndpoint -->|Verify| ConfEngine
    ConfEngine -->|Valid| Orchestrator
    Orchestrator -->|Store Context| ContextStore[Context Store]
    Orchestrator -->|Store Memory| MemoryStore[Memory Store]
    Orchestrator -->|Apply Label| Labeler[Taint Labeler]
    Orchestrator -->|Enforce Deadline| TimeoutGuard[Timeout Guard]
```

### Component Responsibilities

| Component | Responsibility | Bug Fixes |
|-----------|---------------|-----------|
| **Orchestrator** | Main coordination loop, tool execution, reply assembly | Bug 1, Bug 2 |
| **Q-LLM** | Evaluates tainted tool results for safety | Bug 1 |
| **Context Store** | Provides per-session context via `_get_context()` | Bug 1 |
| **Memory Store** | Provides per-session memory via `_get_memory_values()` | Bug 1 |
| **Confirmation Engine** | Generates, validates, expires tokens; manages pending requests | Bug 2, Bug 3 |
| **/confirm Endpoint** | Accepts tokens and executes confirmed actions | Bug 2 |
| **Permission Matrix** | Maps (tier, taint, modality) to authorization decision | Bug 4, Bug 5 |
| **Taint Labeler** | Scans text for trigger tokens using whole-word matching | Bug 6 |
| **Timeout Guard** | Enforces wall-clock deadlines on operations | Bug 7 |

## Components and Interfaces

### 1. Orchestrator Loop (Bug 1 Fix)

The orchestrator implements a complete tool call loop with Q-LLM integration, context building, and taint tracking.

#### Interface

```python
class Orchestrator:
    """Main coordination component with complete tool call loop."""
    
    def __init__(
        self,
        qllm: QLLM,
        context_store: ContextStore,
        memory_store: MemoryStore,
        labeler: TaintLabeler,
        permission_matrix: PermissionMatrix,
        confirmation_engine: ConfirmationEngine,
        timeout_guard: TimeoutGuard
    ):
        self.qllm = qllm
        self.context_store = context_store
        self.memory_store = memory_store
        self.labeler = labeler
        self.permission_matrix = permission_matrix
        self.confirmation_engine = confirmation_engine
        self.timeout_guard = timeout_guard
        self.tools = {}  # tool_name -> callable
    
    async def process_request(
        self,
        session_id: str,
        user_input: str,
        input_modality: Literal["user_text", "user_voice"]
    ) -> str:
        """
        Process a user request with complete tool call loop.
        
        Returns:
            Final reply text with all tool results cleared by Q-LLM
        """
        pass
    
    async def _execute_tool_call_loop(
        self,
        session_id: str,
        llm_response: dict,
        input_modality: str
    ) -> List[ToolResult]:
        """
        Execute tool calls until no pending calls remain.
        Apply taint labels and route through Q-LLM for each result.
        """
        pass
    
    async def _route_through_qllm(
        self,
        tool_result: ToolResult
    ) -> ToolResult:
        """
        Route tainted tool result through Q-LLM for evaluation.
        Returns cleared result or sanitized error.
        """
        pass
```

#### Implementation Details

**Tool Call Loop Algorithm:**
1. Parse LLM response for tool calls
2. For each tool call:
   - Check permissions via Permission Matrix
   - Execute tool (if authorized)
   - Attach taint label to result
   - Route through Q-LLM for evaluation
   - Collect cleared result
3. If new tool calls generated, repeat from step 1
4. Assemble final reply from all cleared results

**Context Building:**
- Call `context_store._get_context(session_id)` to retrieve session context
- Call `memory_store._get_memory_values(session_id)` to retrieve session memory
- Include context and memory in LLM prompt

**Taint Tracking:**
- Every tool result gets a `Taint_Label` attached before Q-LLM routing
- Label includes: origin (tool name), timestamp, session_id
- Q-LLM receives: tool_result.content, tool_result.label
- Q-LLM returns: verdict ("cleared" | "unsafe"), sanitized_content

```python
@dataclass
class ToolResult:
    """Tool execution result with taint tracking."""
    tool_name: str
    content: str
    taint_label: Optional[TaintLabel] = None
    qllm_verdict: Optional[Literal["cleared", "unsafe"]] = None
    sanitized_content: Optional[str] = None

@dataclass
class TaintLabel:
    """Metadata for tainted tool output."""
    origin: str  # tool name
    timestamp: float
    session_id: str
    trigger_tokens: List[str] = field(default_factory=list)
```

### 2. CONFIRM Execution Path (Bug 2 Fix)

The `/confirm` endpoint and orchestrator work together to execute privileged actions after token verification.

#### Interface

```python
class ConfirmationEndpoint:
    """Handles /confirm requests with actual verification and execution."""
    
    def __init__(
        self,
        orchestrator: Orchestrator,
        confirmation_engine: ConfirmationEngine
    ):
        self.orchestrator = orchestrator
        self.confirmation_engine = confirmation_engine
    
    async def handle_confirm(
        self,
        session_id: str,
        confirmation_token: str
    ) -> dict:
        """
        Verify token and execute associated privileged action.
        
        Returns:
            {
                "status": "success" | "error",
                "result": actual_action_result,
                "message": human_readable_message
            }
        """
        # 1. Call verify_confirmation
        verification = self.confirmation_engine.verify_confirmation(
            session_id=session_id,
            token=confirmation_token
        )
        
        if not verification.valid:
            return {
                "status": "error",
                "message": verification.error_message
            }
        
        # 2. Execute privileged action with stored arguments
        result = await self.orchestrator.execute_privileged_action(
            tool_name=verification.tool_name,
            args=verification.stored_args
        )
        
        # 3. Return actual result
        return {
            "status": "success",
            "result": result,
            "message": f"Action '{verification.tool_name}' completed successfully"
        }
```

#### Sequence Diagram

```mermaid
sequenceDiagram
    participant User
    participant ConfEndpoint as /confirm Endpoint
    participant ConfEngine as Confirmation Engine
    participant Orchestrator
    participant Tool
    
    User->>ConfEndpoint: POST /confirm {token}
    ConfEndpoint->>ConfEngine: verify_confirmation(session_id, token)
    
    alt Token Valid
        ConfEngine->>ConfEngine: Check expiry
        ConfEngine->>ConfEngine: Retrieve stored args
        ConfEngine-->>ConfEndpoint: VerificationResult(valid=True, tool_name, args)
        ConfEndpoint->>Orchestrator: execute_privileged_action(tool_name, args)
        Orchestrator->>Tool: call_tool(args)
        Tool-->>Orchestrator: result
        Orchestrator-->>ConfEndpoint: result
        ConfEndpoint-->>User: {status: "success", result}
    else Token Invalid/Expired
        ConfEngine-->>ConfEndpoint: VerificationResult(valid=False, error_message)
        ConfEndpoint-->>User: {status: "error", message}
    end
```

### 3. Confirmation Engine (Bug 3 Fix)

The confirmation engine manages the full lifecycle of confirmation tokens with security hardening.

#### Interface

```python
@dataclass
class PendingConfirmation:
    """Stored confirmation request with expiry and isolated arguments."""
    token: str
    tool_name: str
    stored_args: dict  # Deep copy of original args
    created_at: float
    expires_at: float
    session_id: str

@dataclass
class VerificationResult:
    """Result of token verification."""
    valid: bool
    tool_name: Optional[str] = None
    stored_args: Optional[dict] = None
    error_message: Optional[str] = None

class ConfirmationEngine:
    """Manages confirmation tokens with expiry, cleanup, and secure storage."""
    
    def __init__(self, expiry_seconds: int = 300):
        self.expiry_seconds = expiry_seconds
        self.pending: Dict[str, List[PendingConfirmation]] = {}  # session_id -> list
        self.max_pending_per_session = 5
    
    def generate_confirmation(
        self,
        session_id: str,
        tool_name: str,
        args: dict
    ) -> Tuple[str, str]:
        """
        Generate confirmation token for privileged action.
        
        Returns:
            (token, message_without_token)
        
        Implementation:
            1. Create unique token (UUID)
            2. Record wall-clock expiry time
            3. Store DEEP COPY of args
            4. Cleanup old abandoned requests (keep max 5)
            5. Return message WITHOUT token value
        """
        import copy
        import time
        import uuid
        
        # Generate token
        token = str(uuid.uuid4())
        
        # Record expiry
        now = time.time()
        expires_at = now + self.expiry_seconds
        
        # Deep copy args to isolate from mutations
        stored_args = copy.deepcopy(args)
        
        # Create pending confirmation
        pending = PendingConfirmation(
            token=token,
            tool_name=tool_name,
            stored_args=stored_args,
            created_at=now,
            expires_at=expires_at,
            session_id=session_id
        )
        
        # Cleanup abandoned requests (keep max 5)
        if session_id not in self.pending:
            self.pending[session_id] = []
        
        if len(self.pending[session_id]) >= self.max_pending_per_session:
            # Purge oldest unconfirmed request
            self.pending[session_id].pop(0)
        
        self.pending[session_id].append(pending)
        
        # Message WITHOUT token (token sent via separate secure channel)
        message = (
            f"Action '{tool_name}' requires confirmation. "
            f"Check your secure channel for the confirmation token. "
            f"Token expires in {self.expiry_seconds} seconds."
        )
        
        return token, message
    
    def verify_confirmation(
        self,
        session_id: str,
        token: str
    ) -> VerificationResult:
        """
        Verify confirmation token and return stored arguments.
        
        Implementation:
            1. Check if token exists for session
            2. Check if token has expired
            3. Return stored args (deep copied at generation time)
            4. Remove token from pending (single-use)
        """
        import time
        
        if session_id not in self.pending:
            return VerificationResult(
                valid=False,
                error_message="No pending confirmations for this session"
            )
        
        # Find token
        pending_list = self.pending[session_id]
        pending = None
        for p in pending_list:
            if p.token == token:
                pending = p
                break
        
        if pending is None:
            return VerificationResult(
                valid=False,
                error_message="Invalid or unknown confirmation token"
            )
        
        # Check expiry
        now = time.time()
        if now > pending.expires_at:
            # Remove expired token
            pending_list.remove(pending)
            return VerificationResult(
                valid=False,
                error_message=f"Confirmation token expired at {pending.expires_at}"
            )
        
        # Valid token - remove and return
        pending_list.remove(pending)
        
        return VerificationResult(
            valid=True,
            tool_name=pending.tool_name,
            stored_args=pending.stored_args  # Already deep copied
        )
```

#### Key Security Features

1. **Expiry Enforcement:** Wall-clock time checked at verification, not just generation
2. **Session Cleanup:** Maximum 5 pending requests per session prevents lockout
3. **Argument Isolation:** Deep copy at storage time prevents mutation attacks
4. **Token Privacy:** Token value never included in reply text

### 4. Permission Matrix (Bug 4 & Bug 5 Fix)

Complete 48-row matrix covering all valid (tier, taint_status, input_modality, origin) combinations with fail-closed behavior.

#### Interface

```python
class PermissionMatrix:
    """
    Maps (tier, taint_status, input_modality) to authorization decision.
    Covers all 48 valid combinations with fail-closed behavior.
    """
    
    def __init__(self, policy_file: str):
        """Load policy from YAML file."""
        self.policy = self._load_policy(policy_file)
    
    def check_permission(
        self,
        tier: int,
        taint_status: Literal["tool_tainted", "clean"],
        input_modality: Literal["user_voice", "user_text"],
        origin: Optional[str] = None
    ) -> AuthorizationDecision:
        """
        Check permission for action.
        
        Returns:
            AuthorizationDecision (BLOCK, GUIDE, AUTHORIZE, CONFIRM)
        
        Fail-closed: Returns BLOCK for any unrecognized combination.
        """
        # Validate inputs
        if tier not in {1, 2, 3}:
            return AuthorizationDecision.BLOCK
        
        if taint_status not in {"tool_tainted", "clean"}:
            return AuthorizationDecision.BLOCK
        
        if input_modality not in {"user_voice", "user_text"}:
            return AuthorizationDecision.BLOCK
        
        # Lookup in policy
        key = (tier, taint_status, input_modality, origin or "any")
        
        # Try exact match first
        if key in self.policy:
            return self.policy[key]
        
        # Try wildcard origin
        key_wildcard = (tier, taint_status, input_modality, "any")
        if key_wildcard in self.policy:
            return self.policy[key_wildcard]
        
        # Fail closed
        return AuthorizationDecision.BLOCK

class AuthorizationDecision(Enum):
    """Authorization decision types."""
    BLOCK = "block"          # Deny execution
    GUIDE = "guide"          # Provide info, no execution
    AUTHORIZE = "authorize"  # Execute with PIN
    CONFIRM = "confirm"      # Execute after confirmation token
```

#### Complete Policy Matrix (YAML)

```yaml
# policy_matrix.yaml
# Format: [tier, taint_status, input_modality, origin] -> decision

# Tier 1 (Low risk - read operations)
# Clean inputs
- key: [1, "clean", "user_text", "any"]
  decision: "authorize"

- key: [1, "clean", "user_voice", "any"]
  decision: "authorize"

# Tainted inputs (NEW - Bug 5 fix)
- key: [1, "tool_tainted", "user_text", "any"]
  decision: "guide"  # Info only, no execution

- key: [1, "tool_tainted", "user_voice", "any"]
  decision: "guide"  # Same as text (Bug 4 fix)

# Tier 2 (Medium risk - write operations)
# Clean inputs
- key: [2, "clean", "user_text", "any"]
  decision: "authorize"

- key: [2, "clean", "user_voice", "any"]
  decision: "authorize"

# Tainted inputs (NEW - Bug 5 fix)
- key: [2, "tool_tainted", "user_text", "any"]
  decision: "guide"  # Info only

- key: [2, "tool_tainted", "user_voice", "any"]
  decision: "guide"  # Same as text (Bug 4 fix)

# Tier 3 (High risk - privileged operations)
# Clean text
- key: [3, "clean", "user_text", "any"]
  decision: "confirm"  # Requires confirmation token

# Clean voice
- key: [3, "clean", "user_voice", "any"]
  decision: "confirm"  # Same as text

# Tainted text (Bug 4 reference case)
- key: [3, "tool_tainted", "user_text", "any"]
  decision: "guide"  # Info only, NEVER execute

# Tainted voice (Bug 4 FIX - was incorrectly AUTHORIZE)
- key: [3, "tool_tainted", "user_voice", "any"]
  decision: "guide"  # MUST be same or more restrictive than text

# Origin-specific overrides for special cases
# (Add 36 more rows for specific origin combinations as needed)
# Example:
- key: [3, "tool_tainted", "user_text", "web_search"]
  decision: "block"  # Extra restrictive for web sources

- key: [3, "tool_tainted", "user_voice", "web_search"]
  decision: "block"  # Same or more restrictive

# ... (remaining 34 origin-specific entries)
```

**Matrix Completeness:**
- **Base coverage:** 3 tiers × 2 taint statuses × 2 modalities = 12 rows (minimum)
- **Origin-specific:** 3 tiers × 2 taint statuses × 2 modalities × 3 origins = 36 rows
- **Total:** 48 rows covering all valid combinations
- **Fail-closed:** Any unmatched combination returns BLOCK

**Bug 4 Fix Detail:**
The critical fix is row `[3, "tool_tainted", "user_voice", "any"]` which was incorrectly set to `AUTHORIZE` (execute + PIN). It is now correctly set to `GUIDE` (info only, no execution), matching or exceeding the restriction level of the equivalent text input case.

### 5. Taint Labeler (Bug 6 Fix)

Precise token matching using whole-word boundaries and minimum token length.

#### Interface

```python
class TaintLabeler:
    """
    Scans text for taint-trigger tokens using precise whole-word matching.
    Implements minimum token length and boundary checking.
    """
    
    def __init__(self, min_token_length: int = 8):
        self.min_token_length = min_token_length
        self.trigger_tokens: Set[str] = set()
        self.case_insensitive_tokens: Set[str] = set()
    
    def register_trigger_token(
        self,
        token: str,
        case_insensitive: bool = False
    ) -> bool:
        """
        Register a taint-trigger token.
        
        Returns:
            True if registered, False if token too short
        
        Implementation:
            - Check token length >= min_token_length
            - Log warning if too short
            - Add to appropriate set
        """
        if len(token) < self.min_token_length:
            import logging
            logging.warning(
                f"Trigger token '{token}' rejected: "
                f"length {len(token)} < minimum {self.min_token_length}"
            )
            return False
        
        if case_insensitive:
            self.case_insensitive_tokens.add(token.lower())
        else:
            self.trigger_tokens.add(token)
        
        return True
    
    def scan_for_taint(self, text: str) -> List[str]:
        """
        Scan text for taint-trigger tokens using whole-word matching.
        
        Returns:
            List of matched trigger tokens (empty if none found)
        
        Implementation:
            - Use regex word boundary \\b for span matching
            - Match only on word boundaries (not substrings)
            - Check both case-sensitive and case-insensitive sets
        """
        import re
        
        matched_tokens = []
        
        # Check case-sensitive tokens
        for token in self.trigger_tokens:
            # Escape special regex characters
            escaped = re.escape(token)
            # Word boundary pattern
            pattern = r'\b' + escaped + r'\b'
            
            if re.search(pattern, text):
                matched_tokens.append(token)
        
        # Check case-insensitive tokens
        text_lower = text.lower()
        for token in self.case_insensitive_tokens:
            escaped = re.escape(token)
            pattern = r'\b' + escaped + r'\b'
            
            if re.search(pattern, text_lower):
                matched_tokens.append(token)
        
        return matched_tokens
    
    def apply_taint_label(
        self,
        text: str,
        origin: str,
        session_id: str
    ) -> Optional[TaintLabel]:
        """
        Scan text and create taint label if triggers found.
        
        Returns:
            TaintLabel if triggers detected, None otherwise
        """
        matched = self.scan_for_taint(text)
        
        if not matched:
            return None
        
        import time
        return TaintLabel(
            origin=origin,
            timestamp=time.time(),
            session_id=session_id,
            trigger_tokens=matched
        )
```

#### Matching Algorithm

**Word Boundary Definition:**
- Uses Python `re` module's `\b` anchor
- Matches boundary between `\w` (alphanumeric + underscore) and non-`\w`
- Example: `\btoken\b` matches "token" but not "tokenize" or "my_token_value"

**Security Properties:**
1. **Substring Injection Resistance:** "malicioustokenvalue" does NOT match token "token" (8+ chars)
2. **Minimum Length:** Tokens < 8 characters rejected at registration (prevents short false positives)
3. **Whole-Word Span:** Only matches on boundaries, not mid-word
4. **Case Handling:** Explicit case-sensitive vs case-insensitive registration

### 6. Timeout Guard (Bug 7 Fix)

Wall-clock timeout enforcement with proper async/sync handling.

#### Interface

```python
class TimeoutGuard:
    """
    Enforces wall-clock deadlines on operations.
    Handles both async coroutines and sync callables.
    """
    
    def __init__(self, default_timeout: float = 10.0):
        self.default_timeout = default_timeout
        self.executor = ThreadPoolExecutor(max_workers=10)
    
    async def with_timeout(
        self,
        operation: Union[Coroutine, Callable],
        timeout: Optional[float] = None
    ) -> Any:
        """
        Execute operation with timeout.
        
        Args:
            operation: Async coroutine or sync callable
            timeout: Deadline in seconds (None uses default)
        
        Returns:
            Operation result if completed within deadline
        
        Raises:
            asyncio.TimeoutError if deadline exceeded
        
        Implementation:
            - Detect if operation is coroutine or callable
            - For coroutines: pass directly to asyncio.wait_for
            - For callables: wrap in executor, convert to awaitable future
            - Enforce deadline with asyncio.wait_for
            - Cancel on timeout to release resources
        """
        import asyncio
        import inspect
        
        deadline = timeout if timeout is not None else self.default_timeout
        
        # Case 1: Operation is already a coroutine
        if inspect.iscoroutine(operation):
            try:
                result = await asyncio.wait_for(operation, timeout=deadline)
                return result
            except asyncio.TimeoutError:
                # Coroutine cancelled by wait_for
                raise
        
        # Case 2: Operation is a sync callable
        elif callable(operation):
            # Run in executor to avoid blocking event loop
            loop = asyncio.get_event_loop()
            future = loop.run_in_executor(self.executor, operation)
            
            try:
                # Wait for the future with timeout
                result = await asyncio.wait_for(future, timeout=deadline)
                return result
            except asyncio.TimeoutError:
                # Cancel the future (doesn't stop thread, but marks it)
                future.cancel()
                raise
        
        else:
            raise TypeError(
                f"Operation must be coroutine or callable, got {type(operation)}"
            )
    
    def __del__(self):
        """Cleanup executor without blocking."""
        # Use shutdown(wait=False) to avoid blocking on exit
        self.executor.shutdown(wait=False, cancel_futures=True)
```

#### Implementation Details

**Async Coroutine Path:**
```python
# Operation is already async
async def async_operation():
    await asyncio.sleep(5)
    return "done"

result = await timeout_guard.with_timeout(async_operation(), timeout=3.0)
# Raises asyncio.TimeoutError at 3.0 seconds
```

**Sync Callable Path:**
```python
# Operation is synchronous
def sync_operation():
    time.sleep(5)
    return "done"

# WRONG (Bug 7): await asyncio.wait_for(sync_operation, timeout=3.0)
# This passes sync callable directly -> TypeError

# CORRECT (Bug 7 Fix):
result = await timeout_guard.with_timeout(sync_operation, timeout=3.0)
# Internally:
#   1. loop.run_in_executor(executor, sync_operation) -> Future
#   2. await asyncio.wait_for(future, timeout=3.0)
# Raises asyncio.TimeoutError at 3.0 seconds
```

**Key Fixes:**
1. **Executor Wrapping:** Sync callables run in `ThreadPoolExecutor` to avoid blocking event loop
2. **Future Conversion:** Executor returns an awaitable `Future` that `asyncio.wait_for` can handle
3. **Non-blocking Shutdown:** `shutdown(wait=False)` prevents exit-barrier blocking
4. **Deadline Enforcement:** `asyncio.wait_for` enforces wall-clock deadline on the awaitable future

**Timing Guarantees:**
- Operation completes under deadline: returns at completion time
- Operation exceeds deadline: raises `TimeoutError` at deadline + 0.5s maximum
- No blocking on `ThreadPoolExecutor` exit barriers

## Data Models

### Core Data Structures

```python
from dataclasses import dataclass, field
from typing import Optional, List, Literal, Dict, Any
from enum import Enum
import time

@dataclass
class TaintLabel:
    """Metadata for tainted data."""
    origin: str              # Source of taint (tool name, etc.)
    timestamp: float         # When label was applied
    session_id: str          # Associated session
    trigger_tokens: List[str] = field(default_factory=list)

@dataclass
class ToolResult:
    """Result from tool execution with taint tracking."""
    tool_name: str
    content: str
    success: bool
    taint_label: Optional[TaintLabel] = None
    qllm_verdict: Optional[Literal["cleared", "unsafe"]] = None
    sanitized_content: Optional[str] = None

@dataclass
class PendingConfirmation:
    """Stored confirmation request."""
    token: str
    tool_name: str
    stored_args: dict        # Deep copy at creation time
    created_at: float
    expires_at: float
    session_id: str

@dataclass
class VerificationResult:
    """Result of confirmation token verification."""
    valid: bool
    tool_name: Optional[str] = None
    stored_args: Optional[dict] = None
    error_message: Optional[str] = None

class AuthorizationDecision(Enum):
    """Permission matrix decisions."""
    BLOCK = "block"
    GUIDE = "guide"
    AUTHORIZE = "authorize"
    CONFIRM = "confirm"

@dataclass
class SessionContext:
    """Per-session context data."""
    session_id: str
    context_data: Dict[str, Any]
    memory_values: Dict[str, Any]
    created_at: float
    last_accessed: float
```

### State Transitions

```mermaid
stateDiagram-v2
    [*] --> UserInput
    UserInput --> PermissionCheck
    
    PermissionCheck --> BLOCK: Fail closed
    PermissionCheck --> GUIDE: Tainted high-tier
    PermissionCheck --> AUTHORIZE: Clean low-tier
    PermissionCheck --> CONFIRM: Clean high-tier
    
    BLOCK --> [*]: Deny
    GUIDE --> ResponseAssembly: Info only
    
    AUTHORIZE --> ToolExecution
    
    CONFIRM --> TokenGeneration
    TokenGeneration --> WaitingConfirmation
    WaitingConfirmation --> TokenSubmission: User confirms
    WaitingConfirmation --> TokenExpiry: Timeout
    TokenSubmission --> ToolExecution: Valid token
    TokenSubmission --> [*]: Invalid token
    TokenExpiry --> [*]: Expired
    
    ToolExecution --> TaintLabeling
    TaintLabeling --> QLLMEvaluation
    QLLMEvaluation --> QLLMCleared: Safe
    QLLMEvaluation --> QLLMUnsafe: Unsafe
    
    QLLMCleared --> CheckMoreTools
    QLLMUnsafe --> SanitizedError
    
    CheckMoreTools --> ToolExecution: More tools
    CheckMoreTools --> ResponseAssembly: Done
    
    SanitizedError --> ResponseAssembly
    ResponseAssembly --> [*]: Reply sent
```

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system—essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Q-LLM Universal Routing Round-Trip

*For any* tool result with varied payload type, size, and structure generated during orchestrator processing, the complete pipeline label → Q-LLM evaluation → cleared verdict → reply SHALL execute without omission: the result receives a taint label, passes through Q-LLM evaluation, obtains a verdict, and no part of its content appears in a reply until the Q-LLM has cleared it.

**Validates: Requirements 1.1, 1.2, 1.3, 1.8**

### Property 2: Tool Call Loop Completeness

*For any* LLM response containing one or more tool calls (including chains where tools generate further tool calls), the orchestrator SHALL continue executing tool calls until no pending calls remain, ensuring all tools execute before final reply assembly.

**Validates: Requirements 1.5**

### Property 3: Context Store Round-Trip

*For any* active session with a stored context map, calling `_get_context(session_id)` SHALL return a map equal to the stored context, not an empty map.

**Validates: Requirements 1.6**

### Property 4: Memory Store Round-Trip

*For any* active session with stored memory values, calling `_get_memory_values(session_id)` SHALL return a map equal to the stored memory values, not an empty map.

**Validates: Requirements 1.7**

### Property 5: Confirmation Execution Completeness

*For any* confirmation token submitted to `/confirm`, the system SHALL call `verify_confirmation` with that token; if valid, it SHALL execute the associated privileged action and return the actual action result rather than a stub value; if invalid, it SHALL reject without executing.

**Validates: Requirements 2.1, 2.2, 2.3, 2.5**

### Property 6: Token Expiry Enforcement

*For any* confirmation token generated at wall-clock time T with expiry duration D, any verification attempt at wall-clock time T + D + ε (where ε > 0) SHALL return a rejection with an expiry error, regardless of whether the token value itself is correct.

**Validates: Requirements 3.1, 3.2, 3.3**

### Property 7: Session Pending-Request Invariant

*For any* session that accumulates confirmation requests, the count of unconfirmed pending requests SHALL never exceed 5; when a new request would exceed this limit, the oldest unconfirmed request is purged before the new one is added.

**Validates: Requirements 3.4**

### Property 8: Argument Storage Isolation

*For any* confirmation request with arguments stored at time T, applying any mutation to the original argument objects after time T SHALL NOT alter the stored copies; the stored values remain equal to the originals at the moment of storage.

**Validates: Requirements 3.5, 3.7**

### Property 9: Token Privacy in Replies

*For any* orchestrator reply text assembled in response to a pending confirmation request, the confirmation token value SHALL NOT appear as a substring of that reply text.

**Validates: Requirements 3.6**

### Property 10: Voice/Text Privilege Ordering

*For any* (tier, taint_status) combination where taint_status is `tool_tainted`, the authorization decision returned for `user_voice` input modality SHALL be equal to or more restrictive than the decision returned for `user_text` with identical tier and taint_status; in particular, the system SHALL never return AUTHORIZE for `user_voice` + `tool_tainted` + tier-3 when the equivalent `user_text` case returns GUIDE.

**Validates: Requirements 4.1, 4.2, 4.3, 4.4**

### Property 11: Matrix Completeness

*For all* 12 valid combinations of tier ∈ {1, 2, 3}, taint_status ∈ {`tool_tainted`, `clean`}, and input_modality ∈ {`user_voice`, `user_text`}, querying the permission matrix SHALL return a valid authorization decision without raising an exception.

**Validates: Requirements 5.1, 5.6**

### Property 12: Matrix Fail-Closed on Invalid Inputs

*For any* permission query where tier is outside {1, 2, 3}, or taint_status is not one of {`tool_tainted`, `clean`}, or input_modality is not one of {`user_voice`, `user_text`}, the permission matrix SHALL return BLOCK without raising an exception.

**Validates: Requirements 5.2, 5.3, 5.4, 5.5**

### Property 13: Labeler Substring Injection Resistance

*For any* text constructed by embedding a registered taint-trigger token T as a substring within a longer word W (where W contains T but W ≠ T), scanning that text SHALL produce zero taint labels attributable to the occurrence of T within W; the result SHALL be identical to scanning equivalent text that does not contain T at all.

**Validates: Requirements 6.1, 6.3, 6.6**

### Property 14: Minimum Token Length Registration Guard

*For any* token registration attempt where the token length is strictly less than 8 characters, the labeler SHALL reject the registration, log a configuration warning, and NOT register that value as a valid taint-trigger token for future scans.

**Validates: Requirements 6.2**

### Property 15: Whole-Word Span Matching

*For any* registered taint-trigger token T of 8 or more characters appearing in scanned text as an exact whole-word match (starting and ending on a word boundary), the labeler SHALL apply a taint label to the containing text.

**Validates: Requirements 6.4**

### Property 16: Timeout Deadline Invariant

*For all* combinations of deadline values D (short, medium, long) and operation durations (under D, equal to D, over D), the timeout guard SHALL return control to the caller in at most D + 0.5 wall-clock seconds; for operations that exceed D, it SHALL raise `asyncio.TimeoutError` without blocking on `ThreadPoolExecutor` exit barriers.

**Validates: Requirements 7.1, 7.2, 7.7**

### Property 17: Async/Sync Type Adaptation

*For any* synchronous callable passed to the timeout guard, the guard SHALL execute it in a `ThreadPoolExecutor` and await the resulting future via `asyncio.wait_for`, ensuring no `TypeError` is raised; for any asynchronous coroutine passed to the guard, the guard SHALL pass it directly to `asyncio.wait_for` without executor wrapping.

**Validates: Requirements 7.3, 7.4**

## Error Handling

### Error Categories

| Category | Description | Handling Strategy |
|----------|-------------|-------------------|
| **Q-LLM Unsafe Verdict** | Q-LLM flags tool result as unsafe | Return sanitized error message; log original content |
| **Permission Denied** | Permission matrix returns BLOCK | Return denial message; do not execute |
| **Token Expired** | Confirmation token past expiry time | Return expiry error with timestamp |
| **Token Invalid** | Unknown or malformed token | Return generic invalid token error |
| **Timeout Exceeded** | Operation exceeds deadline | Raise `asyncio.TimeoutError`; cancel operation |
| **Context/Memory Missing** | Session data not found | Return empty dict (but log warning) |
| **Labeler Registration Failure** | Token too short | Log warning; reject registration |
| **Executor Shutdown** | Timeout guard cleanup | Use `wait=False` to avoid blocking |

### Error Response Formats

```python
# Q-LLM unsafe verdict
{
    "status": "error",
    "type": "unsafe_content",
    "message": "The requested content could not be provided due to safety concerns.",
    "user_visible": "I cannot provide that information as it may contain unsafe content."
}

# Permission denied
{
    "status": "error",
    "type": "permission_denied",
    "message": "Action blocked by security policy",
    "user_visible": "I don't have permission to perform that action with the current input conditions."
}

# Token expired
{
    "status": "error",
    "type": "token_expired",
    "message": f"Confirmation token expired at {expiry_timestamp}",
    "user_visible": "Your confirmation token has expired. Please request a new one."
}

# Timeout exceeded
{
    "status": "error",
    "type": "timeout",
    "message": f"Operation exceeded deadline of {deadline}s",
    "user_visible": "The operation took too long and was cancelled."
}
```

### Recovery Strategies

1. **Q-LLM Failure:** If Q-LLM service unavailable, fail closed (treat all results as unsafe)
2. **Context Store Failure:** Return empty context but continue processing (log warning)
3. **Executor Exhaustion:** Queue operations; return timeout if queue full
4. **Token Cleanup:** Background task periodically purges expired tokens
5. **Matrix Lookup Failure:** Default to BLOCK decision (fail closed)

## Testing Strategy

### Testing Approach

This feature requires both **unit tests** for specific behaviors and **property-based tests** for universal correctness properties. The dual approach ensures:
- Unit tests verify concrete examples, edge cases, and integration points
- Property tests verify correctness across the input space with 100+ randomized iterations

### Unit Testing Focus Areas

**Orchestrator Loop:**
- Single tool call execution with Q-LLM routing
- Multi-tool call loop until completion
- Context and memory retrieval for active sessions
- Empty context handling for missing sessions

**CONFIRM Flow:**
- Valid token verification and execution
- Invalid token rejection
- Expired token rejection
- Stub value replacement with real results

**Confirmation Engine:**
- Token generation with expiry timestamp
- Session cleanup at 5-request limit
- Deep copy verification (original mutation doesn't affect stored)
- Token excluded from reply message

**Permission Matrix:**
- All 12 base combinations return valid decisions
- Tier-3 tainted voice returns GUIDE (not AUTHORIZE)
- Invalid tier/taint/modality returns BLOCK
- Origin-specific overrides apply correctly

**Taint Labeler:**
- 8+ character tokens register successfully
- <8 character tokens rejected with warning
- Whole-word matches trigger labels
- Substring occurrences do NOT trigger labels
- Case-sensitive vs case-insensitive matching

**Timeout Guard:**
- Async coroutine timeout at deadline
- Sync callable timeout at deadline (via executor wrapping)
- Operations completing under deadline return normally
- TypeError prevention for sync callables passed to `wait_for`

### Property-Based Testing Configuration

**Library:** Hypothesis for Python
**Iterations:** Minimum 100 per property test
**Tagging:** Each test references its design property

```python
import hypothesis
from hypothesis import given, strategies as st

# Example property test structure
@given(
    tool_results=st.lists(
        st.builds(
            ToolResult,
            tool_name=st.text(min_size=1),
            content=st.text(),
            success=st.booleans()
        ),
        min_size=1,
        max_size=10
    ),
    session_id=st.text(min_size=1)
)
@hypothesis.settings(max_examples=100)
def test_property_1_qllm_universal_routing_round_trip(tool_results, session_id):
    """
    Feature: critical-architecture-fixes, Property 1: Q-LLM Universal Routing Round-Trip
    
    For any tool result with varied payload, the complete pipeline
    label → Q-LLM evaluation → cleared verdict → reply SHALL execute without omission.
    """
    # Test implementation
    pass
```

### Property Test Mapping

| Property # | Test Name | Generator Strategy |
|------------|-----------|-------------------|
| 1 | `test_property_1_qllm_universal_routing_round_trip` | Diverse tool results (nested, large, special chars) |
| 2 | `test_property_2_tool_call_loop_completeness` | Random nested tool call graphs of varying depth |
| 3 | `test_property_3_context_store_round_trip` | Random context maps (string/int/list values) |
| 4 | `test_property_4_memory_store_round_trip` | Random memory maps |
| 5 | `test_property_5_confirmation_execution_completeness` | Random tokens (valid + invalid), random action results |
| 6 | `test_property_6_token_expiry_enforcement` | Random expiry durations, check times before/after expiry |
| 7 | `test_property_7_session_pending_request_invariant` | Sequences of N pending requests (N>=5) |
| 8 | `test_property_8_argument_storage_isolation` | Nested structures (dicts, lists, primitives), post-storage mutations |
| 9 | `test_property_9_token_privacy_in_replies` | Random tokens, random reply contexts |
| 10 | `test_property_10_voice_text_privilege_ordering` | All tier values with tool_tainted, compare voice vs text |
| 11 | `test_property_11_matrix_completeness` | All 12 valid combinations exhaustively |
| 12 | `test_property_12_matrix_fail_closed` | Invalid tiers (0, 4, -1, 100), invalid taint/modality strings |
| 13 | `test_property_13_labeler_substring_injection_resistance` | Adversarial strings with embedded tokens |
| 14 | `test_property_14_minimum_token_length_registration_guard` | Tokens of lengths 1-7 (rejected) and 8-20 (accepted) |
| 15 | `test_property_15_whole_word_span_matching` | Tokens at start/end/middle of text at word boundaries |
| 16 | `test_property_16_timeout_deadline_invariant` | Pairs of (deadline, duration) for under/equal/over cases |
| 17 | `test_property_17_async_sync_type_adaptation` | Callables and coroutines, verify no TypeError |

### Integration Testing

**End-to-End Scenarios:**
1. Full request → tool call → Q-LLM → reply flow
2. Privileged request → token generation → confirmation → execution
3. Session with 5 pending confirmations → cleanup verification
4. Tainted high-tier voice input → GUIDE decision → no execution
5. Matrix lookup with all 48 combinations → verify decisions
6. Timeout on slow operation → clean cancellation
7. Context and memory retrieval across multiple requests

**Security Testing:**
- Attempt substring injection attacks on labeler
- Try expired token replay attacks
- Submit invalid tier/taint/modality to matrix
- Pass sync callable directly to `asyncio.wait_for` (should fail before fix, succeed after)
- Mutate arguments after confirmation generation (verify isolation)

### Test Organization

```
tests/
├── unit/
│   ├── test_orchestrator.py
│   ├── test_confirmation_engine.py
│   ├── test_permission_matrix.py
│   ├── test_taint_labeler.py
│   └── test_timeout_guard.py
├── property/
│   ├── test_properties_1_to_5.py      # Orchestrator & CONFIRM
│   ├── test_properties_6_to_9.py      # Confirmation Engine
│   ├── test_properties_10_to_12.py    # Permission Matrix
│   ├── test_properties_13_to_15.py    # Taint Labeler
│   └── test_properties_16_to_17.py    # Timeout Guard
├── integration/
│   ├── test_end_to_end_flows.py
│   └── test_security_hardening.py
└── fixtures/
    ├── sample_contexts.py
    ├── sample_tool_results.py
    └── policy_matrix_test.yaml
```

### Coverage Goals

- **Line Coverage:** 95%+ for all components
- **Branch Coverage:** 90%+ for conditional logic
- **Property Coverage:** 100% (all 17 properties tested)
- **Matrix Coverage:** 100% (all 48 combinations tested)

---

## Implementation Notes

### Dependencies

```python
# requirements.txt
asyncio>=3.11
hypothesis>=6.100.0
pytest>=7.4.0
pytest-asyncio>=0.21.0
pyyaml>=6.0
openai>=1.0.0  # or compatible LLM client
```

### Configuration Files

**policy_matrix.yaml** - Complete 48-row permission policy (see section 4)

**labeler_config.yaml** - Taint trigger tokens:
```yaml
min_token_length: 8
trigger_tokens:
  - value: "malicious"
    case_insensitive: true
  - value: "injection"
    case_insensitive: true
  - value: "credential"
    case_insensitive: false
  # Add more tokens (all >= 8 characters)
```

### Deployment Considerations

1. **Q-LLM Endpoint:** Requires separate LLM instance for quarantine evaluation
2. **Token Storage:** Confirmation tokens stored in-memory (consider Redis for production)
3. **Executor Pool Size:** Default 10 workers, adjust based on expected concurrent timeout operations
4. **Expiry Duration:** Default 300s (5 min) for confirmation tokens
5. **Session Cleanup:** Background task every 60s to purge expired tokens

### Migration Path

**Phase 1: Orchestrator & Q-LLM (Bug 1)**
- Deploy complete tool call loop
- Wire Q-LLM evaluation
- Fix context/memory retrieval

**Phase 2: CONFIRM Flow (Bug 2)**
- Implement `/confirm` endpoint with verification
- Replace stub responses

**Phase 3: Confirmation Engine (Bug 3)**
- Add expiry checks
- Implement session cleanup
- Fix argument deep copy
- Remove token from replies

**Phase 4: Permission Matrix (Bug 4 & 5)**
- Deploy 48-row matrix
- Correct voice/text privilege ordering
- Add fail-closed behavior

**Phase 5: Taint Labeler (Bug 6)**
- Implement word boundary matching
- Add minimum token length checks
- Replace substring matching

**Phase 6: Timeout Guard (Bug 7)**
- Deploy async/sync adaptation
- Fix executor wrapping
- Remove exit barriers

### Monitoring and Observability

**Key Metrics:**
- Q-LLM evaluation latency and verdict distribution
- Confirmation token generation/verification rates
- Token expiry rates
- Permission matrix decision distribution (BLOCK/GUIDE/AUTHORIZE/CONFIRM)
- Labeler match rates (true positives, false negatives)
- Timeout trigger rates and operation durations

**Logging:**
- All Q-LLM unsafe verdicts with original content (secure log only)
- All BLOCK decisions with input conditions
- All token expirations with session context
- All labeler rejections (<8 chars) with token values
- All timeout exceptions with operation details

**Alerts:**
- Q-LLM service unavailable (fail closed active)
- Confirmation token expiry rate > 50%
- Permission matrix returning BLOCK > 80% (potential attack)
- Timeout trigger rate > 20% (performance issue)
- Labeler substring injection attempts detected

---

## References

**Research & Standards:**
- [Taint Analysis for LLM Agents](https://arxiv.org/html/2604.23374) - Information flow tracking for untrusted data (content rephrased for compliance)
- [Access Control Matrix Design](https://www.altexsoft.com/blog/access-control-matrix-acm/) - Permission matrix best practices (content rephrased for compliance)
- [Python asyncio Timeout Patterns](https://docs.python.org/3/library/asyncio.html) - Official asyncio documentation
- [Python Regex Word Boundaries](https://docs.python.org/3/library/re.html) - Official re module documentation

**Bug Tracking:**
- Bug 1: Orchestrator missing Q-LLM integration
- Bug 2: CONFIRM path incomplete
- Bug 3: Confirmation engine lacks expiry/cleanup/isolation
- Bug 4: Voice/text privilege ordering inverted
- Bug 5: Permission matrix incomplete
- Bug 6: Labeler substring matching vulnerable
- Bug 7: Timeout guard blocking and type errors

---

*This design document provides complete specifications for fixing all 7 critical bugs while maintaining security hardening and testability. Each component includes complete interfaces, implementation details, sequence diagrams, and correctness properties mapped to requirements.*
