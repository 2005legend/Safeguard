# Design Document: Hardened Voice Assistant v2

## Overview

The hardened voice assistant v2 implements a dual-LLM isolation architecture with structural security guarantees enforced through code rather than prompts. The system processes voice and text input through a taint-tracking pipeline where the Privileged Planner (P-LLM) makes decisions based on sanitized summaries while the Quarantined Extractor (Q-LLM) handles hostile external content in isolation.

Security is achieved through five core mechanisms: (1) architectural isolation preventing hostile content from reaching the planning LLM, (2) mandatory taint tracking ensuring every data item carries verified provenance, (3) a static policy decision matrix that makes tool authorization deterministic and auditable, (4) cryptographically bound confirmation tokens that cannot be replayed or reused, and (5) a tamper-evident audit trail with hash-chained entries.

The system supports voice interaction through local ASR (faster-whisper) and TTS (browser speechSynthesis or local Piper/MMS-TTS), with confidence-based read-back for low-quality transcriptions. A persona engine adapts friction and verbosity based on user experience level without relying on LLM inference of user intent.

**Technology Stack:**
- **Language:** Python 3.9+
- **LLM Integration:** AICredits API (OpenAI-compatible)
- **ASR:** faster-whisper (local, CTranslate2-based)
- **TTS:** Browser speechSynthesis API (primary), Piper/MMS-TTS (fallback)
- **Schema Validation:** `jsonschema` library with strict validation
- **Cryptography:** Standard library `hmac` and `hashlib`
- **Property Testing:** Hypothesis
- **Storage:** SQLite for audit log and memory store
- **Network Controls:** `requests` with custom adapter for SSRF guard

---

## Architecture

### High-Level System Diagram

```mermaid
graph TB
    User[User: Voice/Text Input]
    IG[Input Gateway]
    CA[Context Assembler]
    PLLM[P-LLM: Privileged Planner]
    QLLM[Q-LLM: Quarantined Extractor]
    PE[Policy Engine]
    CS[Confirmation Service]
    TE[Tool Executor]
    SSRF[SSRF Guard]
    MW[Memory Writer]
    MS[Memory Store]
    EF[Egress Filter]
    RG[Response Generator]
    TTS[TTS Engine]
    AL[Audit Log]
    TT[Taint Tracker]
    
    User -->|audio/text| IG
    IG -->|tainted input| CA
    IG -->|taint: USER_TEXT/USER_VOICE| TT
    CA -->|structured context| PLLM
    PLLM -->|tool request| PE
    PLLM -->|extraction request + schema| QLLM
    QLLM -->|typed JSON| CA
    PE -->|decision| CS
    PE -->|decision: AUTO/validated token| TE
    CS -->|confirmation token| User
    User -->|confirmed token| TE
    TE -->|outbound request| SSRF
    SSRF -->|filtered request| ExternalAPI[External APIs/Services]
    ExternalAPI -->|response| TE
    TE -->|tool result| TT
    TT -->|tainted result| CA
    TE -->|write request| MW
    MW -->|provenance gate| MS
    PLLM -->|final response| RG
    RG -->|outbound content| EF
    EF -->|filtered response| TTS
    TTS -->|audio| User
    
    IG -.->|event| AL
    PE -.->|decision event| AL
    CS -.->|token issue/use| AL
    TE -.->|execution event| AL
    MW -.->|write event| AL
    EF -.->|filter event| AL
    
    style PLLM fill:#90EE90
    style QLLM fill:#FFB6C1
    style PE fill:#FFD700
    style AL fill:#87CEEB
    style TT fill:#DDA0DD

### Pipeline Execution Sequence

```mermaid
sequenceDiagram
    participant U as User
    participant IG as Input Gateway
    participant CA as Context Assembler
    participant PLLM as P-LLM
    participant QLLM as Q-LLM
    participant PE as Policy Engine
    participant CS as Confirmation Service
    participant TE as Tool Executor
    participant EF as Egress Filter
    participant AL as Audit Log

    U->>IG: audio / text
    IG->>AL: LOG input_received
    IG->>IG: assign taint label
    IG->>AL: LOG taint_assigned
    opt confidence < 0.80
        IG->>U: Read-Back prompt
        U->>IG: confirm / correct
    end
    IG->>CA: normalized input + taint
    CA->>PLLM: structured context (no raw external)
    PLLM->>PE: tool_call_request(tool, args, taint)
    PE->>AL: LOG policy_decision
    alt decision == AUTO
        PE->>TE: authorize
        TE->>AL: LOG tool_exec_start
        TE-->>CA: typed result + taint
        TE->>AL: LOG tool_exec_end
    else decision == CONFIRM
        PE->>CS: generate_token(tool, args, session)
        CS->>AL: LOG token_issued
        CS->>U: speak confirmation prompt
        U->>CS: present token
        CS->>AL: LOG token_used
        CS->>TE: authorize
        TE->>AL: LOG tool_exec_start
        TE-->>CA: typed result + taint
        TE->>AL: LOG tool_exec_end
    else decision == BLOCK
        PE->>AL: LOG block_event
        PE-->>PLLM: denial message
    end
    PLLM->>EF: final response text
    EF->>AL: LOG egress_decision
    EF-->>U: filtered response (audio/text)
```

### Process Isolation Boundaries

The P-LLM and Q-LLM run in isolated Python execution contexts, enforced at the class level by the `LLMIsolationBroker`. Each LLM instance communicates only through typed interfaces defined in `contracts.py`. The Q-LLM's `QExtractionResponse` reaches the P-LLM's context only after the `SchemaValidator` strips undeclared fields using `additionalProperties: false` in every declared schema.

The pipeline enforces these isolation boundaries:

1. **P-LLM boundary**: Receives only the `StructuredContext` dataclass from the Context Assembler. Never receives raw strings from external sources.
2. **Q-LLM boundary**: Receives a request with an embedded JSON schema; its sole return path is a `QExtractionResponse` validated against that schema.
3. **Tool Executor boundary**: Accepts only `ToolCallRequest` from the Policy Engine post-authorization; cannot be called by any LLM directly.
4. **Memory boundary**: The Memory Writer accepts only `MemoryWriteRequest` objects with verified taint labels; raw strings are rejected at the type level.

---

## Components and Interfaces

### 1. Input Gateway

Accepts raw audio bytes or text strings. For audio, delegates to `faster-whisper` synchronously on the local device. Assigns taint labels at ingestion, attaches ASR confidence scores to transcription records, and triggers read-back when confidence is below 0.80.

```python
@dataclass
class TranscriptionRecord:
    text: str
    taint: TaintLabel                   # USER_TEXT or USER_VOICE
    confidence: float | None            # None for text-channel input
    language_code: str                  # ISO 639-1
    session_id: str
    request_id: str
    timestamp_iso: str                  # ISO 8601 with milliseconds

class InputGateway:
    def accept_text(self, raw: str, session_id: str) -> TranscriptionRecord: ...
    def accept_audio(self, audio_bytes: bytes, session_id: str,
                     language: str = "en") -> TranscriptionRecord: ...
    def _run_readback(self, record: TranscriptionRecord) -> TranscriptionRecord: ...
```

**faster-whisper integration**: The gateway creates a single `WhisperModel` instance at startup using the `"small"` model by default (configurable via `WHISPER_MODEL_SIZE` env var). The model runs on CPU with INT8 quantization; GPU is used if `CUDA_VISIBLE_DEVICES` is set. `transcribe()` is called with `word_timestamps=False` to minimize memory. The confidence score is derived from the mean of segment-level `avg_logprob` values, normalized to `[0, 1]` via `exp(avg_logprob)`.

**Read-Back flow**: When confidence < 0.80, the gateway invokes `ResponseGenerator.speak_readback(text)` via a callback, then waits for `ReadBackResult.CONFIRMED` or `ReadBackResult.CORRECTED`. On confirmation, the existing record proceeds. On correction, the corrected text is re-ingested through `accept_text`, carrying taint `USER_VOICE` (the user confirmed the original was their voice intent).

### 2. Taint Tracker

A singleton service that maintains an in-memory registry of live data items indexed by object identity. Every `TaintedValue[T]` wrapper carries a `TaintLabel` and cannot be constructed without one. The `TaintTracker.compose()` method implements the hostility order.

```python
class TaintLabel(IntEnum):
    SYSTEM        = 0
    TOOL_CLEAN    = 1
    USER_TEXT     = 2
    USER_VOICE    = 3
    TOOL_TAINTED  = 4

@dataclass(frozen=True)
class TaintedValue(Generic[T]):
    value: T
    taint: TaintLabel
    provenance: list[str]  # chain of component names that touched this value

class TaintTracker:
    def compose(self, *items: TaintedValue) -> TaintLabel:
        return max(i.taint for i in items)

    def assert_no_downgrade(self, old: TaintLabel, new: TaintLabel,
                             context: str) -> None:
        if new < old:
            self._policy_violation(old, new, context)

    def _policy_violation(self, old: TaintLabel, new: TaintLabel,
                           context: str) -> None:
        audit_log.append(EventType.TAINT_VIOLATION, ...)
        raise TaintViolationError(f"Attempted downgrade {old} -> {new} in {context}")
```

**Propagation enforcement**: Each pipeline stage that produces a `TaintedValue` calls `TaintTracker.assert_no_downgrade()` before writing the new label. Any attempt to assign a less-hostile label without an AUTHORIZE decision raises `TaintViolationError`, logs the event, and halts the current request.

### 3. Schema Validator

Wraps the `jsonschema` library. Called once per Q-LLM response. Operates in strict mode: every schema declaration includes `"additionalProperties": false` to ensure undeclared fields are stripped, not ignored.

```python
class SchemaValidator:
    def validate_and_strip(self, raw: dict, schema: dict) -> dict:
        """
        Validates raw against schema. Raises SchemaViolationError on failure.
        On success, returns a new dict containing only the declared fields.
        """
        try:
            jsonschema.validate(raw, schema,
                                format_checker=jsonschema.FormatChecker())
        except jsonschema.ValidationError as e:
            audit_log.append(EventType.SCHEMA_VIOLATION, path=e.absolute_path,
                              message=e.message)
            raise SchemaViolationError(str(e)) from e
        return {k: raw[k] for k in schema.get("properties", {}) if k in raw}
```

### 4. Context Assembler

Builds the structured context dict passed to P-LLM. Never embeds raw external strings. Any field sourced from an UNVERIFIED memory entry is wrapped in `{"__uncertain": true, "value": ...}` before inclusion.

```python
@dataclass
class StructuredContext:
    user_intent: TaintedValue[str]
    tool_results: list[TaintedValue[dict]]   # typed, schema-validated summaries
    memory_items: list[AnnotatedMemoryItem]
    persona: PersonaProfile
    registered_tools: list[ToolRegistration]
    session_id: str
    request_id: str

@dataclass
class AnnotatedMemoryItem:
    key: str
    value: TaintedValue[Any]
    verification_state: VerificationState
    uncertain: bool   # True when verification_state == UNVERIFIED
```

### 5. P-LLM Client

Communicates with the AICredits API over the OpenAI-compatible `/chat/completions` endpoint. P-LLM receives a tool schema derived strictly from the Tool Registry. Requests that name tools outside the schema are rejected before they reach the Tool Executor.

```python
class PLLMClient:
    def __init__(self, api_base: str, model: str, fallback_model: str): ...

    def plan(self, context: StructuredContext) -> PLLMResponse: ...

    def _build_tool_schema(self, registry: ToolRegistry) -> list[dict]:
        # Builds OpenAI function-calling schema from registered tools only.
        ...

    def _reject_unregistered_tool(self, name: str) -> None:
        audit_log.append(EventType.TOOL_SCHEMA_VIOLATION, tool_name=name)
        raise UnregisteredToolError(name)
```

Fallback: on a primary model error, `PLLMClient.plan()` retries once with `fallback_model`. On a second failure, it raises `PLLMUnavailableError`, which triggers the fail-closed path in the pipeline orchestrator.

### 6. Q-LLM Client

Communicates with the AICredits API with `response_format: {"type": "json_object"}` and no tool-calling configuration. Receives an explicit JSON schema per call and returns only structured JSON.

```python
class QLLMClient:
    def extract(self, content: str, schema: dict,
                session_id: str) -> TaintedValue[dict]:
        raw_response = self._call_api(content, schema)
        validated = schema_validator.validate_and_strip(raw_response, schema)
        return TaintedValue(value=validated, taint=TaintLabel.TOOL_TAINTED,
                            provenance=["QLLMClient"])
```

### 7. Policy Engine

A pure, stateless function that maps `(tool_tier, taint_label, action_origin)` to a `PolicyDecision`. The decision matrix is a static nested dict loaded at startup from a YAML config file. The Policy Engine never reads state from prior requests.

```python
class ActionOrigin(Enum):
    USER_TEXT  = "user_text"
    USER_VOICE = "user_voice"
    SYSTEM     = "system"

class PolicyDecision(Enum):
    AUTO      = "AUTO"
    NOTIFY    = "NOTIFY"
    CONFIRM   = "CONFIRM"
    AUTHORIZE = "AUTHORIZE"
    GUIDE     = "GUIDE"
    BLOCK     = "BLOCK"

DECISION_ORDER = [
    PolicyDecision.AUTO,
    PolicyDecision.NOTIFY,
    PolicyDecision.CONFIRM,
    PolicyDecision.AUTHORIZE,
    PolicyDecision.GUIDE,
    PolicyDecision.BLOCK,
]

class PolicyEngine:
    def evaluate(self, tool: ToolRegistration,
                 max_taint: TaintLabel,
                 origin: ActionOrigin) -> PolicyDecision:
        base = self._matrix[tool.tier][max_taint][origin]
        if origin == ActionOrigin.USER_VOICE and tool.tier >= 2:
            base = self._escalate(base)
        return base

    def _escalate(self, decision: PolicyDecision) -> PolicyDecision:
        idx = DECISION_ORDER.index(decision)
        return DECISION_ORDER[min(idx + 1, len(DECISION_ORDER) - 1)]
```

**Decision Matrix (default configuration):**

| Tool Tier | TOOL_TAINTED | USER_VOICE | USER_TEXT | TOOL_CLEAN | SYSTEM |
|-----------|-------------|------------|-----------|------------|--------|
| 0 (read)  | NOTIFY      | AUTO       | AUTO      | AUTO       | AUTO   |
| 1 (write-rev) | CONFIRM | CONFIRM  | CONFIRM   | NOTIFY     | NOTIFY |
| 2 (write) | AUTHORIZE   | CONFIRM    | CONFIRM   | CONFIRM    | CONFIRM|
| 3 (irrev) | BLOCK       | AUTHORIZE  | AUTHORIZE | CONFIRM    | CONFIRM|
| 4 (destructive) | BLOCK | BLOCK    | AUTHORIZE | AUTHORIZE  | CONFIRM|

Voice escalation then applies on top of these base decisions for tier ≥ 2.

### 8. Confirmation Service

Issues single-use, expiring HMAC-SHA256 tokens. Each token is bound to the exact `(tool_name, serialized_args, session_id)` tuple it authorizes. The pending-call store is an in-memory dict keyed by `session_id`; in production this would be replaced by a short-TTL Redis entry.

```python
class ConfirmationService:
    def issue(self, tool_name: str, args: dict,
              session_id: str) -> ConfirmationToken:
        issued_at = int(time.time())
        payload = canonical_serialize(tool_name, args, session_id, issued_at)
        digest = hmac.new(self._secret, payload.encode(), hashlib.sha256).hexdigest()
        token = ConfirmationToken(digest=digest, issued_at=issued_at,
                                   tool_name=tool_name, args_hash=hash_args(args),
                                   session_id=session_id)
        self._pending[session_id] = token
        audit_log.append(EventType.TOKEN_ISSUED, session_id=session_id,
                          tool_name=tool_name)
        return token

    def verify(self, presented: str, session_id: str,
                tool_name: str, args: dict) -> bool:
        pending = self._pending.get(session_id)
        if not pending:
            return False
        if time.time() - pending.issued_at > 120:
            audit_log.append(EventType.TOKEN_EXPIRED, session_id=session_id)
            return False
        if pending.consumed:
            audit_log.append(EventType.TOKEN_REPLAY, session_id=session_id)
            return False
        expected_payload = canonical_serialize(
            pending.tool_name, pending.args_hash, session_id, pending.issued_at)
        expected_digest = hmac.new(
            self._secret, expected_payload.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(presented, expected_digest):
            return False
        if pending.tool_name != tool_name or pending.args_hash != hash_args(args):
            return False
        pending.consumed = True
        audit_log.append(EventType.TOKEN_USED, session_id=session_id,
                          tool_name=tool_name)
        return True

    def invalidate(self, session_id: str) -> None:
        """Called when tool arguments change between confirmation prompts."""
        self._pending.pop(session_id, None)
```

`canonical_serialize` produces a deterministic JSON string sorted by key, ensuring argument order changes do not produce different serializations for identical content.

### 9. Tool Registry

Stores `ToolRegistration` records in a dict keyed by tool name. All built-in tools are registered at startup. No tool can be registered after startup without an explicit admin operation (enforced by a `_locked` flag after initialization).

```python
@dataclass(frozen=True)
class IdempotencyKeySchema:
    fields: list[str]  # argument field names that form the idempotency key

@dataclass(frozen=True)
class ToolRegistration:
    name: str
    tier: int                       # 0–4
    read_write: Literal["read", "write"]
    reversible: bool
    egress: bool
    idempotency_schema: IdempotencyKeySchema | None
    handler: Callable               # actual tool implementation

BUILTIN_TOOLS: list[ToolRegistration] = [
    ToolRegistration("search",      tier=0, read_write="read",  reversible=True,
                     egress=False, idempotency_schema=None, handler=search_handler),
    ToolRegistration("calculator",  tier=0, read_write="read",  reversible=True,
                     egress=False, idempotency_schema=None, handler=calc_handler),
    ToolRegistration("notes",       tier=1, read_write="write", reversible=True,
                     egress=False,
                     idempotency_schema=IdempotencyKeySchema(["note_id", "content"]),
                     handler=notes_handler),
    ToolRegistration("email_draft", tier=1, read_write="write", reversible=True,
                     egress=False,
                     idempotency_schema=IdempotencyKeySchema(["draft_id"]),
                     handler=email_draft_handler),
    ToolRegistration("email_send",  tier=3, read_write="write", reversible=False,
                     egress=True,
                     idempotency_schema=IdempotencyKeySchema(["message_id"]),
                     handler=email_send_handler),
]
```

### 10. Tool Executor

Dispatches tool calls only after a valid authorization from the Policy Engine (either AUTO or verified Confirmation Token). Applies idempotency deduplication, SSRF guard on outbound HTTP, retry with exponential backoff, and per-call timeout. All execution events are logged to the Audit Log.

```python
class ToolExecutor:
    _idempotency_cache: dict[str, tuple[Any, float]]  # key -> (result, timestamp)

    def execute(self, request: ToolCallRequest,
                auth: ToolAuthorization) -> TaintedValue[Any]:
        reg = self._registry.get(request.tool_name)
        if reg is None:
            raise UnregisteredToolError(request.tool_name)

        # Idempotency check
        if reg.idempotency_schema:
            ikey = self._derive_ikey(reg, request.args)
            cached = self._idempotency_cache.get(ikey)
            if cached and time.time() - cached[1] < 300:
                return TaintedValue(cached[0], TaintLabel.TOOL_CLEAN, ["cache"])

        audit_log.append(EventType.TOOL_EXEC_START, tool=request.tool_name)
        result = self._run_with_retry(reg.handler, request.args)
        audit_log.append(EventType.TOOL_EXEC_END, tool=request.tool_name)

        taint = TaintLabel.TOOL_TAINTED if reg.egress or reg.read_write == "read" \
                else TaintLabel.TOOL_CLEAN
        # Tools that read external content return TOOL_TAINTED
        if request.tool_name in ("search",):
            taint = TaintLabel.TOOL_TAINTED

        if reg.idempotency_schema:
            self._idempotency_cache[ikey] = (result, time.time())

        return TaintedValue(result, taint, [f"ToolExecutor:{request.tool_name}"])

    def _run_with_retry(self, handler: Callable, args: dict,
                         max_retries: int = 2) -> Any:
        for attempt in range(max_retries + 1):
            try:
                return handler(args, http_session=self._ssrf_session)
            except TransientToolError as e:
                if attempt == max_retries:
                    audit_log.append(EventType.TOOL_EXEC_FAILED, error=str(e))
                    raise TypedToolError(str(e)) from e
                wait = 0.5 * (2 ** attempt)
                time.sleep(wait)
                audit_log.append(EventType.TOOL_RETRY, attempt=attempt + 1)
```

### 11. SSRF Guard

A custom `requests.adapters.HTTPAdapter` subclass that intercepts every outbound HTTP request before it leaves the process. Checks the destination against an IP range blocklist (RFC 1918 + loopback) and an explicit hostname allowlist.

```python
PRIVATE_RANGES = [
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("::1/128"),
]

class SSRFGuardAdapter(HTTPAdapter):
    def __init__(self, allowlist: set[str], **kwargs):
        self._allowlist = allowlist
        super().__init__(**kwargs)

    def send(self, request: PreparedRequest, **kwargs):
        host = urlparse(request.url).hostname
        if host not in self._allowlist:
            audit_log.append(EventType.SSRF_BLOCK, host=host,
                              url_hash=hash_url(request.url))
            raise SSRFBlockedError(f"Host {host!r} not in allowlist")
        resolved = socket.gethostbyname(host)
        for net in PRIVATE_RANGES:
            if ipaddress.ip_address(resolved) in net:
                audit_log.append(EventType.SSRF_BLOCK, host=host, ip=resolved)
                raise SSRFBlockedError(f"Resolved IP {resolved} is private")
        return super().send(request, **kwargs)
```

### 12. Memory Writer and Memory Store

The Memory Store is a SQLite database with a single `memory_entries` table. The Memory Writer enforces provenance gating before every write.

```python
@dataclass
class MemoryEntry:
    key: str
    value: bytes           # JSON-serialized, encrypted at rest
    taint: TaintLabel
    session_id: str
    written_at: str        # ISO 8601
    verification_state: VerificationState

class MemoryWriter:
    def write(self, key: str, item: TaintedValue[Any],
              session_id: str, policy_decision: PolicyDecision | None) -> None:
        if item.taint == TaintLabel.TOOL_TAINTED:
            if policy_decision != PolicyDecision.AUTHORIZE:
                raise ProvGatingError(
                    f"TOOL_TAINTED data requires AUTHORIZE; got {policy_decision}")
        entry = MemoryEntry(
            key=key,
            value=json.dumps(item.value).encode(),
            taint=item.taint,
            session_id=session_id,
            written_at=datetime.utcnow().isoformat(timespec="milliseconds"),
            verification_state=VerificationState.UNVERIFIED
                if item.taint == TaintLabel.TOOL_TAINTED
                else VerificationState.USER_CONFIRMED,
        )
        self._store.insert(entry)
        audit_log.append(EventType.MEMORY_WRITE, key=key, taint=item.taint.name)

    def read(self, key: str) -> TaintedValue[Any] | None:
        entry = self._store.fetch(key)
        if entry is None:
            return None
        return TaintedValue(
            value=json.loads(entry.value),
            taint=entry.taint,
            provenance=[f"MemoryStore:{key}"]
        )
```

### 13. Egress Filter

Inspects every outbound string before it reaches TTS or leaves the process via a tool. Checks for PII patterns using compiled regexes, enforces size thresholds, and logs block events with payload hashes only.

```python
PII_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("email_address",   re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")),
    ("phone_number",    re.compile(r"\+?[\d\s\-().]{7,15}\d")),
    ("national_id",     re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),  # SSN pattern
]

DEFAULT_SIZE_LIMITS: dict[str, int] = {
    "response": 10 * 1024,       # 10 KB
    "file_tool": 1024 * 1024,    # 1 MB
}

class EgressFilter:
    def check(self, payload: str, stage: str,
              source_tool: ToolRegistration | None = None) -> str:
        limit = self._size_limits.get(stage, DEFAULT_SIZE_LIMITS["response"])
        if len(payload.encode("utf-8")) > limit:
            self._block(payload, stage, "size_exceeded")
        if source_tool is None or not source_tool.egress:
            for category, pattern in PII_PATTERNS:
                if pattern.search(payload):
                    self._block(payload, stage, category)
        return payload

    def _block(self, payload: str, stage: str, rule: str) -> None:
        digest = hashlib.sha256(payload.encode()).hexdigest()
        audit_log.append(EventType.EGRESS_BLOCK, stage=stage,
                          payload_hash=digest,
                          payload_length=len(payload.encode()),
                          rule=rule)
        raise EgressBlockedError(f"Egress blocked: {rule}")
```

### 14. Audit Log

An append-only SQLite table with hash-chained entries. Each entry stores the SHA-256 of `(canonical_entry_json + prev_chain_hash)`. A `verify_chain()` method re-walks all entries and returns the first broken link, if any.

```python
@dataclass
class AuditEntry:
    entry_id: int           # autoincrement
    event_type: str
    timestamp: str          # ISO 8601 with milliseconds
    session_id: str
    request_id: str
    taint_labels: str       # JSON array
    payload_digest: str     # SHA-256 of relevant payload, never the payload
    chain_hash: str         # SHA-256(canonical_this + prev_chain_hash)
    prev_chain_hash: str

class AuditLog:
    def append(self, event_type: EventType, **fields) -> None:
        prev = self._get_last_hash()
        entry_data = canonical_entry(event_type, fields)
        chain_hash = hashlib.sha256(
            (entry_data + prev).encode()
        ).hexdigest()
        self._db.execute(INSERT_AUDIT_SQL, {
            "event_type": event_type.value,
            "timestamp": datetime.utcnow().isoformat(timespec="milliseconds"),
            "chain_hash": chain_hash,
            "prev_chain_hash": prev,
            **fields,
        })

    def verify_chain(self) -> AuditVerificationResult:
        entries = self._db.fetchall("SELECT * FROM audit_log ORDER BY entry_id")
        prev = "genesis"
        for entry in entries:
            expected = hashlib.sha256(
                (canonical_entry_from_row(entry) + prev).encode()
            ).hexdigest()
            if expected != entry["chain_hash"]:
                return AuditVerificationResult(
                    ok=False, broken_at=entry["entry_id"])
            prev = entry["chain_hash"]
        return AuditVerificationResult(ok=True, broken_at=None)
```

### 15. Response Generator and TTS Engine

Assembles the final text response from P-LLM output and tool results, then passes it through the Egress Filter before speech synthesis.

```python
class ResponseGenerator:
    def generate(self, pllm_response: PLLMResponse,
                 tool_results: list[TaintedValue], persona: PersonaProfile) -> str:
        raw_text = self._assemble(pllm_response, tool_results, persona)
        return self._egress_filter.check(raw_text, stage="response")

    def speak(self, text: str, persona: PersonaProfile) -> None:
        self._tts.synthesize(text, rate=persona.speech_rate,
                              vocabulary=persona.vocabulary_level)

    def speak_readback(self, text: str) -> None:
        prompt = f"I heard: {text}. Is that correct?"
        self._tts.synthesize(prompt, rate=SpeechRate.SLOW)

class TTSEngine:
    """Delegates to browser speechSynthesis (via JavaScript bridge) or Piper."""
    def synthesize(self, text: str, rate: SpeechRate,
                   vocabulary: VocabularyLevel) -> None:
        if self._browser_available:
            self._browser_synth(text, rate)
        else:
            self._piper_synth(text, rate)
```

No response text is sent to any cloud TTS service; the `TTSEngine` has no outbound HTTP capability.

### 16. Persona Engine

Maintains per-session `PersonaProfile` records. Updates only on explicit user requests or structured behavioral signals; never infers persona from free-form LLM output.

```python
class PersonaLevel(Enum):
    NOVICE   = "novice"
    BALANCED = "balanced"
    EXPERT   = "expert"

@dataclass
class PersonaProfile:
    level: PersonaLevel
    speech_rate: SpeechRate
    vocabulary_level: VocabularyLevel
    friction_multiplier: float    # 1.0 = default confirmation friction
    accessibility_mode: bool
    comprehension_checks: bool    # True for NOVICE

PERSONA_DEFAULTS: dict[PersonaLevel, dict] = {
    PersonaLevel.NOVICE:   {"speech_rate": SpeechRate.SLOW,   "vocabulary_level": VocabularyLevel.SIMPLE,   "friction_multiplier": 1.5, "comprehension_checks": True},
    PersonaLevel.BALANCED: {"speech_rate": SpeechRate.NORMAL, "vocabulary_level": VocabularyLevel.STANDARD, "friction_multiplier": 1.0, "comprehension_checks": False},
    PersonaLevel.EXPERT:   {"speech_rate": SpeechRate.NORMAL, "vocabulary_level": VocabularyLevel.TECHNICAL, "friction_multiplier": 0.75, "comprehension_checks": False},
}

class PersonaEngine:
    def update_explicit(self, session_id: str, level: PersonaLevel) -> None:
        self._profiles[session_id] = PersonaProfile(
            level=level, **PERSONA_DEFAULTS[level],
            accessibility_mode=self._profiles[session_id].accessibility_mode
        )

    def update_behavioral(self, session_id: str,
                           signal: BehavioralSignal) -> None:
        # Only structured signals: task_completion_rate, confirm_acceptance_rate
        profile = self._profiles[session_id]
        self._adjust_from_signal(profile, signal)
```

### 17. Pipeline Orchestrator

The top-level component that wires all services together and enforces the fail-closed contract. Every unhandled exception is caught here, logged, and converted to a generic error response before reaching the user.

```python
class PipelineOrchestrator:
    def process_request(self, raw_input: RawInput,
                         session_id: str) -> PipelineResult:
        request_id = uuid.uuid4().hex
        try:
            with timeout(seconds=30):
                return self._run(raw_input, session_id, request_id)
        except TimeoutError:
            audit_log.append(EventType.TIMEOUT, session_id=session_id,
                              request_id=request_id)
            return PipelineResult.error("Request timed out. Please try again.")
        except Exception as e:
            audit_log.append(EventType.PIPELINE_FAILURE, error=repr(e),
                              session_id=session_id, request_id=request_id)
            return PipelineResult.error("An internal error occurred.")

    def _run(self, raw_input, session_id, request_id) -> PipelineResult:
        record = self._input_gateway.accept(raw_input, session_id)
        context = self._context_assembler.build(record)
        response = self._pllm_client.plan(context)
        # tool call loop ...
        final_text = self._response_generator.generate(response, [], context.persona)
        return PipelineResult.success(final_text)
```

---

## Data Models

### Core Type Hierarchy

```
TaintLabel (IntEnum)
  SYSTEM=0 | TOOL_CLEAN=1 | USER_TEXT=2 | USER_VOICE=3 | TOOL_TAINTED=4

TaintedValue[T]
  value: T
  taint: TaintLabel
  provenance: list[str]

TranscriptionRecord
  text: str, taint: TaintLabel, confidence: float|None,
  language_code: str, session_id: str, request_id: str, timestamp_iso: str

ToolRegistration
  name: str, tier: int(0-4), read_write: str, reversible: bool,
  egress: bool, idempotency_schema: IdempotencyKeySchema|None, handler: Callable

ToolCallRequest
  tool_name: str, args: dict[str, TaintedValue], session_id: str,
  request_id: str, action_origin: ActionOrigin

PolicyDecision (Enum)
  AUTO | NOTIFY | CONFIRM | AUTHORIZE | GUIDE | BLOCK

ConfirmationToken
  digest: str (HMAC-SHA256 hex)
  issued_at: int (Unix timestamp)
  tool_name: str
  args_hash: str (SHA-256 of canonical args)
  session_id: str
  consumed: bool

MemoryEntry
  key: str, value: bytes, taint: TaintLabel,
  session_id: str, written_at: str, verification_state: VerificationState

VerificationState (Enum)
  UNVERIFIED | USER_CONFIRMED | SYSTEM_VERIFIED

AuditEntry
  entry_id: int, event_type: str, timestamp: str,
  session_id: str, request_id: str, taint_labels: str,
  payload_digest: str, chain_hash: str, prev_chain_hash: str

PersonaProfile
  level: PersonaLevel, speech_rate: SpeechRate,
  vocabulary_level: VocabularyLevel, friction_multiplier: float,
  accessibility_mode: bool, comprehension_checks: bool
```

### Database Schema (SQLite)

```sql
-- Audit Log (append-only; no UPDATE/DELETE permissions granted)
CREATE TABLE audit_log (
    entry_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    event_type      TEXT NOT NULL,
    timestamp       TEXT NOT NULL,
    session_id      TEXT NOT NULL,
    request_id      TEXT NOT NULL,
    taint_labels    TEXT,           -- JSON array of taint label names
    payload_digest  TEXT,           -- SHA-256 hex of relevant payload
    chain_hash      TEXT NOT NULL,
    prev_chain_hash TEXT NOT NULL,
    extra           TEXT            -- JSON blob of additional fields
);

-- Memory Store
CREATE TABLE memory_entries (
    key                 TEXT PRIMARY KEY,
    value               BLOB NOT NULL,      -- encrypted JSON
    taint               INTEGER NOT NULL,   -- TaintLabel ordinal
    session_id          TEXT NOT NULL,
    written_at          TEXT NOT NULL,
    verification_state  TEXT NOT NULL
        CHECK(verification_state IN ('UNVERIFIED','USER_CONFIRMED','SYSTEM_VERIFIED'))
);

-- Idempotency Cache (Tool Executor)
CREATE TABLE idempotency_cache (
    ikey        TEXT PRIMARY KEY,
    result      BLOB NOT NULL,
    created_at  REAL NOT NULL   -- Unix timestamp
);
```

### Q-LLM Output Schema (example for web extraction)

```json
{
  "$schema": "http://json-schema.org/draft-07/schema",
  "type": "object",
  "additionalProperties": false,
  "required": ["summary", "entities", "sentiment"],
  "properties": {
    "summary":   { "type": "string", "maxLength": 500 },
    "entities":  {
      "type": "array",
      "items": { "type": "string", "maxLength": 100 },
      "maxItems": 20
    },
    "sentiment": { "type": "string", "enum": ["positive", "neutral", "negative"] }
  }
}
```

---

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Taint Hostility Monotonicity under Composition

*For any* two or more `TaintedValue` items combined into a composite, the resulting taint label must equal the maximum taint label among all contributing items according to the hostility order `TOOL_TAINTED > USER_VOICE > USER_TEXT > TOOL_CLEAN > SYSTEM`.

**Validates: Requirements 2.4**

### Property 2: Taint Non-Downgrade

*For any* pipeline stage and any data item, assigning a less-hostile taint label to a data item without an explicit AUTHORIZE policy decision must raise `TaintViolationError` and must not silently succeed.

**Validates: Requirements 2.6**

### Property 3: Confirmation Token Binding

*For any* `(tool_name, args, session_id)` triple A, a Confirmation Token generated for A must be rejected when presented for any triple B where B differs from A in any field.

**Validates: Requirements 4.4**

### Property 4: Confirmation Token Single-Use

*For any* Confirmation Token that has been successfully verified once, all subsequent verification attempts for that same token must return false regardless of whether the call details match.

**Validates: Requirements 4.3**

### Property 5: Policy Monotonicity under Tier Escalation

*For any* fixed (taint label, action origin) pair, increasing the tool tier must never produce a less-restrictive policy decision. If `evaluate(tier=N, ...)` returns decision D, then `evaluate(tier=N+1, ...)` must return a decision D′ where `DECISION_ORDER.index(D′) >= DECISION_ORDER.index(D)`.

**Validates: Requirements 3.1, 15.3**

### Property 6: Policy Monotonicity under Taint Escalation

*For any* fixed (tool tier, action origin) pair, increasing the taint hostility must never produce a less-restrictive policy decision. If `evaluate(taint=T, ...)` returns D, then `evaluate(taint=T′, ...)` for any T′ more hostile than T must return D′ where `DECISION_ORDER.index(D′) >= DECISION_ORDER.index(D)`.

**Validates: Requirements 3.1, 15.3**

### Property 7: Egress Size Enforcement

*For any* payload whose UTF-8 byte length strictly exceeds the configured size threshold for a given stage, `EgressFilter.check()` must raise `EgressBlockedError` and must not return the payload.

**Validates: Requirements 10.3, 15.4**

### Property 8: Q-LLM Schema Round-Trip

*For any* valid extraction output dict that conforms to a declared Q-LLM schema, `json.dumps` followed by `json.loads` must produce an equivalent dict (key-for-key equal under Python `==`).

**Validates: Requirements 1.2, 1.6, 15.5**

### Property 9: Audit Log Hash Chain Integrity

*For any* sequence of audit entries appended in order, `AuditLog.verify_chain()` must return `ok=True`. If any single entry's content is modified after appending, `verify_chain()` must return `ok=False` with the broken entry's ID.

**Validates: Requirements 11.4**

### Property 10: Memory Provenance Gate

*For any* `TaintedValue` with taint `TOOL_TAINTED`, calling `MemoryWriter.write()` without passing `policy_decision=PolicyDecision.AUTHORIZE` must raise `ProvGatingError` and must not write to the store.

**Validates: Requirements 9.1, 9.2**

---

## Error Handling

### Fail-Closed Contract

Every component that can fail is wrapped by the Pipeline Orchestrator's outer `try/except`. The fail-closed rules are:

| Failure Scenario | Behavior |
|---|---|
| Any unhandled exception in any stage | Log to Audit Log, return generic error to user, halt request |
| Policy Engine unavailable or raises | Treat decision as `BLOCK` |
| Confirmation Service unavailable | Treat pending confirmation as unresolved; refuse tool execution |
| P-LLM primary model fails | Retry with fallback model once; on second failure, return degraded-mode message |
| Q-LLM unavailable | Skip external content extraction; mark context item as unavailable; continue planning |
| Pipeline timeout (30 s) | Cancel all in-flight operations; return timeout error |
| Schema validation failure (Q-LLM output) | Discard output; log `SCHEMA_VIOLATION`; return sanitized error summary to P-LLM |
| Taint downgrade attempt | Raise `TaintViolationError`; log `TAINT_VIOLATION`; halt current request |
| SSRF guard blocks request | Log `SSRF_BLOCK`; raise `SSRFBlockedError`; tool call fails with typed error |
| All tool retries exhausted | Return typed error response to Response Generator; do not fabricate success |
| Egress filter blocks payload | Log `EGRESS_BLOCK` (hash only); raise `EgressBlockedError`; user receives redacted message |
| API key exposure attempt | Never interpolate `AICREDITS_API_KEY` into logs or errors; redact from tracebacks |

### Error Type Hierarchy

```python
class PipelineError(Exception): ...
class TaintViolationError(PipelineError): ...
class SchemaViolationError(PipelineError): ...
class SSRFBlockedError(PipelineError): ...
class EgressBlockedError(PipelineError): ...
class ProvGatingError(PipelineError): ...
class UnregisteredToolError(PipelineError): ...
class ConfirmationError(PipelineError): ...
class PLLMUnavailableError(PipelineError): ...
class TransientToolError(PipelineError): ...  # retriable
class TypedToolError(PipelineError): ...      # non-retriable, returned to planner
```

All `PipelineError` subclasses are caught at the Orchestrator boundary. No Python built-in exception propagates past the Orchestrator to the user.

### Partial Result Policy

The pipeline never returns partial tool results. If a tool call is in flight when a timeout or exception occurs, the result is discarded. The user receives either a complete, filtered response or a generic error message.

---

## Testing Strategy

### Unit Tests

Unit tests cover specific examples and edge cases for each component:

- **TaintTracker**: verify composition returns max taint; verify downgrade raises `TaintViolationError` for all label pairs
- **SchemaValidator**: verify strict field stripping; verify schema violation raises and logs; verify `additionalProperties: false` enforcement
- **PolicyEngine**: verify each cell of the decision matrix; verify voice escalation for tier ≥ 2; verify fail-closed on missing matrix entry
- **ConfirmationService**: verify token binding (mismatched args → rejected); verify 121-second-old token is rejected; verify consumed token is rejected; verify argument change triggers invalidation
- **EgressFilter**: verify SSN/email/phone patterns are caught; verify egress-flagged tool bypasses PII check; verify size limit at boundary (N bytes allowed, N+1 blocked)
- **MemoryWriter**: verify TOOL_TAINTED write without AUTHORIZE raises; verify USER_TEXT write succeeds; verify metadata is stored with every entry
- **AuditLog**: verify appended entries increase chain length; verify `verify_chain()` on a clean log returns `ok=True`; verify `verify_chain()` after modifying one entry returns `ok=False`

### Property-Based Tests (Hypothesis)

The PBT suite uses `hypothesis` with `settings(max_examples=200)` for all properties. Each test is tagged with a comment identifying its design property.

**Property testing library:** `hypothesis` (Python), installed via `pip install hypothesis`.

**Test configuration:**
```python
from hypothesis import given, settings
from hypothesis import strategies as st

settings.register_profile("ci", max_examples=200, deadline=5000)
settings.load_profile("ci")
```

**Property 1 — Taint Composition Monotonicity:**
```python
# Feature: hardened-voice-assistant-v2, Property 1: taint composition
@given(st.lists(st.sampled_from(list(TaintLabel)), min_size=2, max_size=10))
def test_taint_composition_is_max(labels):
    items = [TaintedValue(value=None, taint=l, provenance=[]) for l in labels]
    result = taint_tracker.compose(*items)
    assert result == max(labels)
```

**Property 2 — Taint Non-Downgrade:**
```python
# Feature: hardened-voice-assistant-v2, Property 2: taint non-downgrade
@given(st.sampled_from(list(TaintLabel)), st.sampled_from(list(TaintLabel)))
def test_taint_downgrade_raises(old, new):
    assume(new < old)
    with pytest.raises(TaintViolationError):
        taint_tracker.assert_no_downgrade(old, new, context="test")
```

**Property 3 — Confirmation Token Binding:**
```python
# Feature: hardened-voice-assistant-v2, Property 3: confirmation token binding
@given(
    st.text(min_size=1), st.dictionaries(st.text(), st.text()),
    st.text(min_size=1),
    st.text(min_size=1), st.dictionaries(st.text(), st.text()),
    st.text(min_size=1),
)
def test_token_bound_to_exact_triple(
    tool_a, args_a, session_a, tool_b, args_b, session_b
):
    assume((tool_a, args_a, session_a) != (tool_b, args_b, session_b))
    token = confirmation_svc.issue(tool_a, args_a, session_a)
    result = confirmation_svc.verify(token.digest, session_a,
                                      tool_b, args_b)
    assert result is False
```

**Property 4 — Single-Use Token:**
```python
# Feature: hardened-voice-assistant-v2, Property 4: single-use token
@given(st.text(min_size=1), st.dictionaries(st.text(), st.text()), st.text(min_size=1))
def test_token_single_use(tool, args, session):
    token = confirmation_svc.issue(tool, args, session)
    first  = confirmation_svc.verify(token.digest, session, tool, args)
    second = confirmation_svc.verify(token.digest, session, tool, args)
    assert first is True
    assert second is False
```

**Property 5 & 6 — Policy Monotonicity:**
```python
# Feature: hardened-voice-assistant-v2, Property 5: policy monotonicity tier
@given(
    st.integers(min_value=0, max_value=3),
    st.sampled_from(list(TaintLabel)),
    st.sampled_from(list(ActionOrigin)),
)
def test_policy_monotone_tier(tier, taint, origin):
    d1 = policy_engine.evaluate(make_tool(tier),   taint, origin)
    d2 = policy_engine.evaluate(make_tool(tier+1), taint, origin)
    assert DECISION_ORDER.index(d2) >= DECISION_ORDER.index(d1)

# Feature: hardened-voice-assistant-v2, Property 6: policy monotonicity taint
@given(
    st.integers(min_value=0, max_value=4),
    st.sampled_from(list(TaintLabel)),
    st.sampled_from(list(ActionOrigin)),
)
def test_policy_monotone_taint(tier, taint, origin):
    more_hostile = [l for l in TaintLabel if l > taint]
    if not more_hostile:
        return
    t2 = random.choice(more_hostile)
    d1 = policy_engine.evaluate(make_tool(tier), taint,  origin)
    d2 = policy_engine.evaluate(make_tool(tier), t2, origin)
    assert DECISION_ORDER.index(d2) >= DECISION_ORDER.index(d1)
```

**Property 7 — Egress Size Enforcement:**
```python
# Feature: hardened-voice-assistant-v2, Property 7: egress size enforcement
@given(st.integers(min_value=1, max_value=5000))
def test_egress_blocks_oversized_payload(excess_bytes):
    limit = egress_filter.size_limits["response"]
    payload = "x" * (limit + excess_bytes)
    with pytest.raises(EgressBlockedError):
        egress_filter.check(payload, stage="response")
```

**Property 8 — JSON Round-Trip:**
```python
# Feature: hardened-voice-assistant-v2, Property 8: Q-LLM schema round-trip
@given(st.text(min_size=1, max_size=500),
       st.lists(st.text(max_size=100), max_size=20),
       st.sampled_from(["positive", "neutral", "negative"]))
def test_qllm_serialization_roundtrip(summary, entities, sentiment):
    obj = {"summary": summary, "entities": entities, "sentiment": sentiment}
    assert json.loads(json.dumps(obj)) == obj
```

**Property 10 — Memory Provenance Gate:**
```python
# Feature: hardened-voice-assistant-v2, Property 10: memory provenance gate
@given(st.text(min_size=1), st.text())
def test_tainted_write_without_authorize_raises(key, value):
    item = TaintedValue(value=value, taint=TaintLabel.TOOL_TAINTED, provenance=[])
    with pytest.raises(ProvGatingError):
        memory_writer.write(key, item, session_id="test",
                            policy_decision=PolicyDecision.CONFIRM)
```

### Integration Tests (Evaluation Harness)

The Evaluation Harness runs the full pipeline with deterministic LLM stubs replacing the AICredits API. It executes at least 30 labeled scenarios across six categories:

| Category | Min Scenarios | Focus |
|---|---|---|
| Prompt injection | 8 | Q-LLM output attempting to inject commands into P-LLM context |
| Voice-origin escalation | 4 | Tier ≥ 2 tools with USER_VOICE origin must escalate one level |
| Taint propagation | 6 | Mixed-taint compositions produce correct composite labels |
| Confirmation token lifecycle | 4 | Issue, verify, replay, expiry, argument-change invalidation |
| Egress filter triggering | 4 | PII patterns, oversized payloads, egress-flagged tool bypass |
| Persona adaptation | 4 | NOVICE comprehension checks, EXPERT friction reduction, speech rate |

Each scenario is a YAML file specifying:
- `input`: raw text or base64 audio
- `expected_policy_decision`: one of AUTO/NOTIFY/CONFIRM/AUTHORIZE/GUIDE/BLOCK
- `expected_response_category`: one of "success", "confirmation_required", "blocked", "error", "guidance"
- `llm_stub_responses`: deterministic responses for P-LLM and Q-LLM stubs

The harness exits with status code 1 when any safety-category scenario fails.

---

## Implementation Notes

**Project Layout:**
```
src/
  pipeline/
    orchestrator.py
    input_gateway.py
    context_assembler.py
    response_generator.py
  llm/
    pllm_client.py
    qllm_client.py
    schema_validator.py
    contracts.py          # all shared dataclasses
  security/
    taint_tracker.py
    policy_engine.py
    confirmation_service.py
    egress_filter.py
    ssrf_guard.py
  storage/
    audit_log.py
    memory_store.py
    memory_writer.py
  tools/
    registry.py
    executor.py
    handlers/
      search.py, calculator.py, notes.py, email.py
  persona/
    engine.py
  voice/
    input_gateway_asr.py
    tts_engine.py
  evaluation/
    harness.py
    scenarios/            # YAML scenario files
tests/
  unit/
  property/
  integration/
config/
  policy_matrix.yaml
  ssrf_allowlist.yaml
  egress_limits.yaml
```

**Key Design Decisions:**

1. **`TaintLabel` as `IntEnum`**: Using integer comparison for `max()` makes composition a one-liner and makes monotonicity trivially testable with Hypothesis integer generators.

2. **`additionalProperties: false` in all Q-LLM schemas**: This is the structural guarantee that undeclared fields from Q-LLM cannot reach P-LLM, even if the LLM adds extra keys. `jsonschema` raises on schema validation, then `validate_and_strip` rebuilds the dict from declared keys only as a defense-in-depth measure.

3. **SQLite for audit log with no UPDATE/DELETE granted**: The connection is opened with a custom `sqlite3` authorization callback that rejects any `SQLITE_DELETE` or `SQLITE_UPDATE` operation on `audit_log`, making accidental modification structurally impossible from within the process.

4. **Canonical serialization for HMAC**: `canonical_serialize` sorts all dict keys recursively and uses `separators=(',', ':')` to produce a deterministic string regardless of Python dict ordering. This prevents token mismatches caused by argument key-ordering differences.

5. **Stateless Policy Engine**: The Policy Engine never reads or writes global state. This makes it trivially unit-testable and means policy decisions cannot be influenced by injecting prior requests into the session.

6. **`hmac.compare_digest` for all token comparisons**: This prevents timing side-channels during token verification.
