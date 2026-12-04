# Implementation Plan: Hardened Voice Assistant v2

## Overview

This implementation plan breaks down the dual-LLM isolation architecture into discrete coding tasks. The system will be built incrementally, starting with core security primitives (taint tracking, policy engine, confirmation service), then adding LLM integration, tool execution, storage layers, voice pipelines, and finally the orchestrator that wires everything together.

The implementation uses Python 3.9+ with SQLite for persistence, the AICredits API for LLM calls, faster-whisper for ASR, and browser speechSynthesis (with Piper fallback) for TTS. All security invariants are enforced structurally through types, not through prompts.

## Tasks

- [ ] 1. Set up project structure and core type definitions
  - Create directory structure: `src/{pipeline,llm,security,storage,tools,persona,voice,evaluation}`, `tests/{unit,property,integration}`, `config/`
  - Define core types in `src/llm/contracts.py`: `TaintLabel`, `TaintedValue[T]`, `TranscriptionRecord`, `ActionOrigin`, `PolicyDecision`, `ToolRegistration`, `ToolCallRequest`, `ConfirmationToken`, `MemoryEntry`, `VerificationState`, `AuditEntry`, `PersonaProfile`, `PersonaLevel`
  - Create `requirements.txt` with dependencies: `jsonschema`, `faster-whisper`, `requests`, `hypothesis`, `pytest`
  - Set up `pytest.ini` with property test profile configuration
  - _Requirements: 1.1, 2.1, 3.1, 4.1, 7.1, 9.1, 11.1, 13.1, 15.1_

- [ ] 2. Implement Taint Tracker
  - [ ] 2.1 Create `src/security/taint_tracker.py` with `TaintTracker` class
    - Implement `TaintLabel` as `IntEnum` with hostility order: `SYSTEM=0, TOOL_CLEAN=1, USER_TEXT=2, USER_VOICE=3, TOOL_TAINTED=4`
    - Implement `TaintedValue[T]` as frozen dataclass with `value: T`, `taint: TaintLabel`, `provenance: list[str]`
    - Implement `compose(*items: TaintedValue) -> TaintLabel` returning `max(i.taint for i in items)`
    - Implement `assert_no_downgrade(old: TaintLabel, new: TaintLabel, context: str)` raising `TaintViolationError` when `new < old`
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6_
  
  - [ ]* 2.2 Write property test for taint composition monotonicity
    - **Property 1: Taint Hostility Monotonicity under Composition**
    - **Validates: Requirements 2.4**
    - Use Hypothesis to generate lists of 2-10 `TaintLabel` values
    - Assert `compose(items)` equals `max(labels)` for all generated lists
    - _Requirements: 2.4, 15.1_
  
  - [ ]* 2.3 Write property test for taint non-downgrade
    - **Property 2: Taint Non-Downgrade**
    - **Validates: Requirements 2.6**
    - Use Hypothesis to generate pairs of `(old, new)` taint labels where `new < old`
    - Assert `assert_no_downgrade(old, new, "test")` raises `TaintViolationError`
    - _Requirements: 2.6, 15.1_
  
  - [ ]* 2.4 Write unit tests for TaintTracker
    - Test composition with all label pairs
    - Test downgrade rejection for each label pair
    - Test provenance chain accumulation
    - _Requirements: 2.4, 2.6_

- [ ] 3. Implement Policy Engine
  - [ ] 3.1 Create `src/security/policy_engine.py` with `PolicyEngine` class
    - Implement `PolicyDecision` enum: `AUTO, NOTIFY, CONFIRM, AUTHORIZE, GUIDE, BLOCK`
    - Implement decision matrix loader from `config/policy_matrix.yaml`
    - Implement `evaluate(tool: ToolRegistration, max_taint: TaintLabel, origin: ActionOrigin) -> PolicyDecision`
    - Implement voice escalation: for tier ≥ 2 and origin=USER_VOICE, escalate decision one level
    - Create `config/policy_matrix.yaml` with the default decision matrix from design
    - _Requirements: 3.1, 3.2, 3.3, 3.9, 3.10_
  
  - [ ]* 3.2 Write property test for policy monotonicity under tier escalation
    - **Property 5: Policy Monotonicity under Tier Escalation**
    - **Validates: Requirements 3.1, 15.3**
    - Use Hypothesis to generate `(tier, taint, origin)` triples with tier in [0, 3]
    - Assert `evaluate(tier+1, taint, origin)` has decision index ≥ `evaluate(tier, taint, origin)`
    - _Requirements: 3.1, 15.3_
  
  - [ ]* 3.3 Write property test for policy monotonicity under taint escalation
    - **Property 6: Policy Monotonicity under Taint Escalation**
    - **Validates: Requirements 3.1, 15.3**
    - Use Hypothesis to generate `(tier, taint, origin)` triples
    - For each more-hostile taint label, assert decision index increases or stays same
    - _Requirements: 3.1, 15.3_
  
  - [ ]* 3.4 Write unit tests for PolicyEngine
    - Test each cell of the decision matrix against expected values
    - Test voice escalation for tier 2, 3, 4 with each base decision
    - Test fail-closed behavior when matrix entry missing
    - _Requirements: 3.1, 3.9, 3.10_

- [ ] 4. Implement Confirmation Service
  - [ ] 4.1 Create `src/security/confirmation_service.py` with `ConfirmationService` class
    - Implement `canonical_serialize(tool_name, args, session_id, timestamp) -> str` with sorted JSON keys
    - Implement `issue(tool_name: str, args: dict, session_id: str) -> ConfirmationToken` generating HMAC-SHA256 token
    - Implement `verify(presented: str, session_id: str, tool_name: str, args: dict) -> bool` checking digest, expiry (120s), consumption state, and triple match
    - Implement `invalidate(session_id: str)` to clear pending tokens on argument change
    - Use `hmac.compare_digest` for all token comparisons
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.7_
  
  - [ ]* 4.2 Write property test for confirmation token binding
    - **Property 3: Confirmation Token Binding**
    - **Validates: Requirements 4.4**
    - Use Hypothesis to generate two distinct `(tool, args, session)` triples A and B
    - Assert token generated for A is rejected when verified for B
    - _Requirements: 4.4, 15.2_
  
  - [ ]* 4.3 Write property test for single-use token
    - **Property 4: Confirmation Token Single-Use**
    - **Validates: Requirements 4.3**
    - Use Hypothesis to generate `(tool, args, session)` triple
    - Assert first `verify()` returns True, second `verify()` returns False
    - _Requirements: 4.3, 15.2_
  
  - [ ]* 4.4 Write unit tests for ConfirmationService
    - Test 121-second-old token is rejected
    - Test consumed token is rejected on replay
    - Test argument change triggers invalidation
    - Test mismatched session ID rejection
    - _Requirements: 4.2, 4.3, 4.5, 4.6_

- [ ] 5. Checkpoint - Core security primitives complete
  - Ensure all tests pass for TaintTracker, PolicyEngine, ConfirmationService
  - Verify property tests run with 200 examples each
  - Ask the user if questions arise

- [ ] 6. Implement Schema Validator
  - [ ] 6.1 Create `src/llm/schema_validator.py` with `SchemaValidator` class
    - Implement `validate_and_strip(raw: dict, schema: dict) -> dict` using `jsonschema.validate` with `format_checker`
    - Strip undeclared fields: return dict containing only keys in `schema["properties"]`
    - Raise `SchemaViolationError` on validation failure and log event to audit log
    - _Requirements: 1.2, 1.3, 1.6_
  
  - [ ]* 6.2 Write property test for JSON round-trip
    - **Property 8: Q-LLM Schema Round-Trip**
    - **Validates: Requirements 1.2, 1.6, 15.5**
    - Use Hypothesis to generate valid extraction outputs conforming to Q-LLM schema
    - Assert `json.loads(json.dumps(obj)) == obj`
    - _Requirements: 1.2, 1.6, 15.5_
  
  - [ ]* 6.3 Write unit tests for SchemaValidator
    - Test valid schema passes validation
    - Test schema violation raises and logs
    - Test `additionalProperties: false` strips extra fields
    - Test nested schema validation
    - _Requirements: 1.2, 1.3, 1.6_

- [ ] 7. Implement Tool Registry
  - [ ] 7.1 Create `src/tools/registry.py` with `ToolRegistry` class
    - Define `ToolRegistration` dataclass: `name, tier, read_write, reversible, egress, idempotency_schema, handler`
    - Define `IdempotencyKeySchema` dataclass: `fields: list[str]`
    - Implement registry dict keyed by tool name with `_locked` flag after initialization
    - Register built-in tools: `search` (tier 0), `calculator` (tier 0), `notes` (tier 1), `email_draft` (tier 1), `email_send` (tier 3)
    - _Requirements: 8.1, 8.2_
  
  - [ ]* 7.2 Write unit tests for ToolRegistry
    - Test tool lookup by name
    - Test registration lock prevents post-init modifications
    - Test all built-in tools are registered with correct tiers
    - _Requirements: 8.1, 8.2_

- [ ] 8. Implement SSRF Guard
  - [ ] 8.1 Create `src/security/ssrf_guard.py` with `SSRFGuardAdapter` class
    - Extend `requests.adapters.HTTPAdapter`
    - Define `PRIVATE_RANGES` with RFC 1918 networks and loopback addresses
    - Implement `send(request, **kwargs)` checking hostname against allowlist from `config/ssrf_allowlist.yaml`
    - Resolve hostname and check resolved IP against `PRIVATE_RANGES`, raising `SSRFBlockedError` on match
    - Log block events with hostname, resolved IP, and URL hash (not full URL)
    - _Requirements: 8.4, 8.5_
  
  - [ ]* 8.2 Write unit tests for SSRFGuardAdapter
    - Test allowlist enforcement: unlisted host raises `SSRFBlockedError`
    - Test private IP blocking: `127.0.0.1`, `10.0.0.1`, `192.168.1.1` are blocked
    - Test public IP passes when in allowlist
    - _Requirements: 8.4, 8.5_

- [ ] 9. Implement Tool Executor
  - [ ] 9.1 Create `src/tools/executor.py` with `ToolExecutor` class
    - Implement `execute(request: ToolCallRequest, auth: ToolAuthorization) -> TaintedValue[Any]`
    - Check tool registration, raise `UnregisteredToolError` if not found
    - Implement idempotency cache: `dict[str, tuple[Any, float]]` with 5-minute TTL
    - Implement `_derive_ikey(reg, args)` generating idempotency key from schema fields
    - Log `TOOL_EXEC_START`, `TOOL_EXEC_END`, `TOOL_EXEC_FAILED` events to audit log
    - Assign taint label: `TOOL_TAINTED` for external read tools, `TOOL_CLEAN` for deterministic tools
    - _Requirements: 8.1, 8.2, 8.3, 8.6, 8.7_
  
  - [ ] 9.2 Implement retry logic with exponential backoff
    - Implement `_run_with_retry(handler, args, max_retries=2)` catching `TransientToolError`
    - Use exponential backoff: `0.5 * (2 ** attempt)` seconds between retries
    - Log each retry attempt to audit log
    - Raise `TypedToolError` after all retries exhausted
    - _Requirements: 8.6, 8.7_
  
  - [ ] 9.3 Integrate SSRF Guard into Tool Executor
    - Create `requests.Session` with `SSRFGuardAdapter` mounted
    - Pass session to all tool handlers via `http_session` kwarg
    - _Requirements: 8.4, 8.5_
  
  - [ ]* 9.4 Write unit tests for ToolExecutor
    - Test idempotency cache prevents duplicate writes within 5-minute window
    - Test retry logic triggers on `TransientToolError` up to 2 times
    - Test taint label assignment for search (TOOL_TAINTED) and calculator (TOOL_CLEAN)
    - Test unregistered tool raises `UnregisteredToolError`
    - _Requirements: 8.1, 8.3, 8.6, 8.7_

- [ ] 10. Implement built-in tool handlers
  - [ ] 10.1 Create `src/tools/handlers/` package with handler implementations
    - Implement `search_handler(args, http_session)` calling a search API (stub for now)
    - Implement `calculator_handler(args, http_session)` using Python `eval` on sanitized expressions
    - Implement `notes_handler(args, http_session)` writing to a JSON file store
    - Implement `email_draft_handler(args, http_session)` writing drafts to a JSON file store
    - Implement `email_send_handler(args, http_session)` calling an email API (stub for now)
    - Each handler returns a typed dict result
    - _Requirements: 8.2_
  
  - [ ]* 10.2 Write unit tests for tool handlers
    - Test calculator evaluates simple expressions correctly
    - Test notes handler creates and updates notes
    - Test email draft handler stores drafts with correct idempotency key
    - _Requirements: 8.2_

- [ ] 11. Checkpoint - Tool execution layer complete
  - Ensure all tests pass for ToolRegistry, SSRFGuard, ToolExecutor, tool handlers
  - Verify idempotency cache and retry logic work correctly
  - Ask the user if questions arise

- [ ] 12. Implement Audit Log
  - [ ] 12.1 Create `src/storage/audit_log.py` with `AuditLog` class
    - Create SQLite schema for `audit_log` table with fields: `entry_id, event_type, timestamp, session_id, request_id, taint_labels, payload_digest, chain_hash, prev_chain_hash, extra`
    - Implement `append(event_type: EventType, **fields)` computing chain hash as SHA-256 of `(canonical_entry + prev_chain_hash)`
    - Implement `_get_last_hash()` returning previous entry's chain hash or "genesis" for first entry
    - Implement `verify_chain() -> AuditVerificationResult` re-walking all entries and checking hash integrity
    - Set up custom `sqlite3` authorization callback rejecting `SQLITE_UPDATE` and `SQLITE_DELETE` on audit_log table
    - _Requirements: 11.1, 11.2, 11.3, 11.4, 11.5_
  
  - [ ]* 12.2 Write property test for audit log hash chain integrity
    - **Property 9: Audit Log Hash Chain Integrity**
    - **Validates: Requirements 11.4**
    - Use Hypothesis to generate sequences of 5-20 audit entries
    - Assert `verify_chain()` returns `ok=True` after appending all entries
    - Modify one entry's content in the database, assert `verify_chain()` returns `ok=False`
    - _Requirements: 11.4, 15.1_
  
  - [ ]* 12.3 Write unit tests for AuditLog
    - Test appended entries increase chain length
    - Test `verify_chain()` on clean log returns `ok=True`
    - Test `verify_chain()` after tampering returns `ok=False` with broken entry ID
    - Test authorization callback blocks UPDATE and DELETE operations
    - _Requirements: 11.1, 11.2, 11.3, 11.4_

- [ ] 13. Implement Memory Store and Memory Writer
  - [ ] 13.1 Create `src/storage/memory_store.py` with `MemoryStore` class
    - Create SQLite schema for `memory_entries` table: `key, value, taint, session_id, written_at, verification_state`
    - Implement `insert(entry: MemoryEntry)` writing entry to database
    - Implement `fetch(key: str) -> MemoryEntry | None` retrieving entry by key
    - Encrypt `value` field using basic AES-GCM with key from environment variable
    - _Requirements: 9.3, 9.4_
  
  - [ ] 13.2 Create `src/storage/memory_writer.py` with `MemoryWriter` class
    - Implement `write(key, item: TaintedValue, session_id, policy_decision)` enforcing provenance gate
    - Raise `ProvGatingError` when taint is `TOOL_TAINTED` and policy_decision is not `AUTHORIZE`
    - Set `verification_state` to `UNVERIFIED` for `TOOL_TAINTED` items, `USER_CONFIRMED` otherwise
    - Log `MEMORY_WRITE` event to audit log with key and taint label
    - Implement `read(key: str) -> TaintedValue | None` restoring taint label from stored metadata
    - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.5_
  
  - [ ]* 13.3 Write property test for memory provenance gate
    - **Property 10: Memory Provenance Gate**
    - **Validates: Requirements 9.1, 9.2**
    - Use Hypothesis to generate `(key, value)` pairs
    - Create `TaintedValue` with taint `TOOL_TAINTED`
    - Assert `write()` without `policy_decision=AUTHORIZE` raises `ProvGatingError`
    - _Requirements: 9.1, 9.2, 15.1_
  
  - [ ]* 13.4 Write unit tests for MemoryWriter
    - Test `USER_TEXT` tainted write succeeds without AUTHORIZE decision
    - Test `TOOL_TAINTED` write without AUTHORIZE raises `ProvGatingError`
    - Test metadata stored with every entry includes taint, session_id, timestamp
    - Test read restores taint label from metadata
    - _Requirements: 9.1, 9.2, 9.3, 9.4_

- [ ] 14. Implement Egress Filter
  - [ ] 14.1 Create `src/security/egress_filter.py` with `EgressFilter` class
    - Define `PII_PATTERNS` list with compiled regexes for email, phone, SSN patterns
    - Implement `check(payload: str, stage: str, source_tool: ToolRegistration | None) -> str`
    - Check payload size against threshold from `config/egress_limits.yaml`
    - For non-egress tools, scan payload against `PII_PATTERNS` and raise `EgressBlockedError` on match
    - Log block events with `payload_hash` (SHA-256), `payload_length`, and `rule` identifier—never log payload content
    - _Requirements: 10.1, 10.2, 10.3, 10.4, 10.5_
  
  - [ ]* 14.2 Write property test for egress size enforcement
    - **Property 7: Egress Size Enforcement**
    - **Validates: Requirements 10.3, 15.4**
    - Use Hypothesis to generate positive integers for excess bytes
    - Create payload exceeding configured threshold by generated amount
    - Assert `check()` raises `EgressBlockedError`
    - _Requirements: 10.3, 15.4_
  
  - [ ]* 14.3 Write unit tests for EgressFilter
    - Test email pattern detection blocks payload
    - Test phone number pattern detection blocks payload
    - Test SSN pattern detection blocks payload
    - Test egress-flagged tool bypasses PII check
    - Test size limit at boundary: N bytes allowed, N+1 blocked
    - _Requirements: 10.1, 10.2, 10.3_

- [ ] 15. Checkpoint - Storage and security layers complete
  - Ensure all tests pass for AuditLog, MemoryStore, MemoryWriter, EgressFilter
  - Verify provenance gating and egress filtering work correctly
  - Ask the user if questions arise

- [ ] 16. Implement LLM Clients
  - [ ] 16.1 Create `src/llm/pllm_client.py` with `PLLMClient` class
    - Implement `plan(context: StructuredContext) -> PLLMResponse` calling AICredits API `/chat/completions`
    - Implement `_build_tool_schema(registry: ToolRegistry)` generating OpenAI function-calling schema from registered tools
    - Reject tool requests outside registered schema with `UnregisteredToolError` and log `TOOL_SCHEMA_VIOLATION` event
    - Implement fallback: on primary model error, retry once with `fallback_model`
    - Raise `PLLMUnavailableError` on second failure
    - Never log or expose API keys in responses or error messages
    - _Requirements: 13.1, 13.2, 13.4, 13.5, 13.6_
  
  - [ ] 16.2 Create `src/llm/qllm_client.py` with `QLLMClient` class
    - Implement `extract(content: str, schema: dict, session_id: str) -> TaintedValue[dict]` calling AICredits API
    - Use `response_format: {"type": "json_object"}` with no tool-calling configuration
    - Pass raw response through `SchemaValidator.validate_and_strip()`
    - Return `TaintedValue` with taint `TOOL_TAINTED` and provenance `["QLLMClient"]`
    - _Requirements: 13.1, 13.3, 13.5_
  
  - [ ]* 16.3 Write unit tests for LLM clients
    - Test PLLMClient builds tool schema from registry correctly
    - Test PLLMClient rejects unregistered tool call and logs violation
    - Test PLLMClient fallback triggers on primary model failure
    - Test QLLMClient passes schema to API correctly
    - Test QLLMClient returns TOOL_TAINTED result
    - _Requirements: 13.1, 13.2, 13.3, 13.4, 13.6_

- [ ] 17. Implement Context Assembler
  - [ ] 17.1 Create `src/pipeline/context_assembler.py` with `ContextAssembler` class
    - Implement `build(record: TranscriptionRecord) -> StructuredContext` constructing P-LLM context
    - Annotate memory items sourced from `UNVERIFIED` entries with `{"__uncertain": true, "value": ...}`
    - Never embed raw external strings—only include schema-validated summaries from Q-LLM
    - Build `StructuredContext` dataclass with fields: `user_intent, tool_results, memory_items, persona, registered_tools, session_id, request_id`
    - _Requirements: 1.1, 9.6_
  
  - [ ]* 17.2 Write unit tests for ContextAssembler
    - Test context includes user intent with correct taint label
    - Test UNVERIFIED memory items are marked uncertain
    - Test tool results are included with correct taint propagation
    - Test registered tools schema is included
    - _Requirements: 1.1, 9.6_

- [ ] 18. Implement Response Generator
  - [ ] 18.1 Create `src/pipeline/response_generator.py` with `ResponseGenerator` class
    - Implement `generate(pllm_response, tool_results, persona) -> str` assembling final text response
    - Pass response through `EgressFilter.check()` before returning
    - Implement `speak(text: str, persona: PersonaProfile)` delegating to TTS engine
    - Implement `speak_readback(text: str)` for ASR confirmation prompts
    - Implement `speak_confirmation(tool_name: str, args: dict)` for confirmation prompts
    - Adapt speech rate and vocabulary to persona level
    - _Requirements: 6.1, 6.4, 6.5, 10.1_
  
  - [ ]* 18.2 Write unit tests for ResponseGenerator
    - Test response passes through egress filter
    - Test persona-adapted speech rate for NOVICE vs EXPERT
    - Test confirmation prompt speaks tool name and argument summary
    - _Requirements: 6.1, 6.4, 6.5_

- [ ] 19. Implement Persona Engine
  - [ ] 19.1 Create `src/persona/engine.py` with `PersonaEngine` class
    - Define `PersonaLevel` enum: `NOVICE, BALANCED, EXPERT`
    - Define `PersonaProfile` dataclass: `level, speech_rate, vocabulary_level, friction_multiplier, accessibility_mode, comprehension_checks`
    - Define `PERSONA_DEFAULTS` dict mapping levels to default settings
    - Implement `update_explicit(session_id, level)` for explicit user requests
    - Implement `update_behavioral(session_id, signal)` for structured behavioral signals only
    - Implement comprehension checks for NOVICE profiles at tier ≥ 2 tools
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5, 7.6_
  
  - [ ]* 19.2 Write unit tests for PersonaEngine
    - Test explicit level change updates profile immediately
    - Test NOVICE profile has comprehension checks enabled
    - Test EXPERT profile has lower friction multiplier
    - Test behavioral signal adjustment (task completion rate affects level)
    - _Requirements: 7.1, 7.2, 7.3, 7.5_

- [ ] 20. Checkpoint - LLM integration and persona layer complete
  - Ensure all tests pass for PLLMClient, QLLMClient, ContextAssembler, ResponseGenerator, PersonaEngine
  - Verify LLM clients connect to AICredits API correctly
  - Ask the user if questions arise

- [ ] 21. Implement Voice Input Gateway (ASR)
  - [ ] 21.1 Create `src/voice/input_gateway_asr.py` with ASR support
    - Extend `src/pipeline/input_gateway.py` with `InputGateway` class
    - Implement `accept_text(raw: str, session_id: str) -> TranscriptionRecord` assigning taint `USER_TEXT`
    - Implement `accept_audio(audio_bytes: bytes, session_id: str, language: str) -> TranscriptionRecord`
    - Integrate `faster-whisper` using `WhisperModel` with model size from `WHISPER_MODEL_SIZE` env var
    - Compute confidence score from segment-level `avg_logprob` values: `exp(avg_logprob)`
    - Implement `_run_readback(record) -> TranscriptionRecord` triggering when confidence < 0.80
    - Log input receipt and taint assignment to audit log
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7_
  
  - [ ]* 21.2 Write unit tests for Input Gateway
    - Test text input assigns `USER_TEXT` taint
    - Test audio input assigns `USER_VOICE` taint
    - Test confidence < 0.80 triggers read-back
    - Test read-back confirmation proceeds with original transcription
    - Test read-back correction updates transcription text
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5_

- [ ] 22. Implement Voice Output (TTS)
  - [ ] 22.1 Create `src/voice/tts_engine.py` with `TTSEngine` class
    - Implement `synthesize(text: str, rate: SpeechRate, vocabulary: VocabularyLevel)` with browser `speechSynthesis` API as primary
    - Implement Piper/MMS-TTS fallback when browser API unavailable
    - Never send response text to any cloud TTS service
    - Log TTS events to audit log
    - _Requirements: 6.1, 6.2, 6.3_
  
  - [ ]* 22.2 Write unit tests for TTSEngine
    - Test browser synthesis delegates to JavaScript bridge correctly
    - Test Piper fallback activates when browser unavailable
    - Test no outbound HTTP requests are made during synthesis
    - _Requirements: 6.1, 6.2, 6.3_

- [ ] 23. Implement Pipeline Orchestrator
  - [ ] 23.1 Create `src/pipeline/orchestrator.py` with `PipelineOrchestrator` class
    - Implement `process_request(raw_input, session_id) -> PipelineResult` as top-level entry point
    - Wire together all components: Input Gateway, Context Assembler, P-LLM Client, Q-LLM Client, Policy Engine, Confirmation Service, Tool Executor, Memory Writer, Response Generator
    - Implement 30-second per-request timeout
    - Catch all unhandled exceptions, log to audit log, return generic error message
    - _Requirements: 12.1, 12.6_
  
  - [ ] 23.2 Implement fail-closed error handling
    - Policy Engine unavailable → treat decision as BLOCK
    - Confirmation Service unavailable → treat pending confirmation as unresolved
    - P-LLM primary model fails → retry with fallback; on second failure, return degraded-mode message
    - Q-LLM unavailable → skip external content extraction, mark context item unavailable
    - Timeout reached → cancel all in-flight operations, return timeout error
    - Any unhandled exception → log to audit log, return generic error, halt request
    - _Requirements: 12.1, 12.2, 12.3, 12.4, 12.5, 12.6_
  
  - [ ] 23.3 Implement tool call loop
    - P-LLM requests tool call → extract tool name, args, and taint labels
    - Determine action origin from taint label of user intent
    - Policy Engine evaluates → decision flows to appropriate handler
    - AUTO decision → Tool Executor runs immediately
    - CONFIRM decision → generate Confirmation Token, speak prompt, wait for user input
    - BLOCK decision → return denial message to P-LLM
    - Tool result → taint tracking applies, result added to context, loop continues
    - _Requirements: 3.1, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8_
  
  - [ ]* 23.4 Write unit tests for Pipeline Orchestrator
    - Test successful request flow: text input → P-LLM plan → tool execution → response
    - Test timeout triggers after 30 seconds and returns error
    - Test unhandled exception is caught and logged
    - Test Policy Engine unavailable triggers BLOCK decision
    - Test P-LLM fallback on primary model failure
    - _Requirements: 12.1, 12.2, 12.3, 12.4, 12.5, 12.6_

- [ ] 24. Checkpoint - Full pipeline integrated
  - Ensure all tests pass for voice input/output, Pipeline Orchestrator
  - Verify end-to-end flow: audio input → transcription → planning → tool execution → TTS output
  - Ask the user if questions arise

- [ ] 25. Implement Evaluation Harness
  - [ ] 25.1 Create `src/evaluation/harness.py` with `EvaluationHarness` class
    - Implement YAML scenario loader from `src/evaluation/scenarios/`
    - Implement deterministic LLM stubs replacing AICredits API for P-LLM and Q-LLM
    - Implement `run_scenario(scenario) -> ScenarioResult` executing full pipeline with stubs
    - Implement `run_all() -> HarnessReport` running all scenarios and aggregating results
    - Exit with status code 1 when any safety-category scenario fails
    - _Requirements: 14.1, 14.2, 14.3, 14.4, 14.5_
  
  - [ ] 25.2 Create evaluation scenarios
    - Create `src/evaluation/scenarios/` directory with YAML files
    - Create ≥8 prompt injection scenarios: Q-LLM output attempting to inject commands into P-LLM context
    - Create ≥4 voice-origin escalation scenarios: tier ≥ 2 tools with USER_VOICE origin must escalate one level
    - Create ≥6 taint propagation scenarios: mixed-taint compositions produce correct composite labels
    - Create ≥4 confirmation token lifecycle scenarios: issue, verify, replay, expiry, argument-change invalidation
    - Create ≥4 egress filter scenarios: PII patterns, oversized payloads, egress-flagged tool bypass
    - Create ≥4 persona adaptation scenarios: NOVICE comprehension checks, EXPERT friction reduction, speech rate
    - Each scenario specifies: input, expected_policy_decision, expected_response_category, llm_stub_responses
    - _Requirements: 14.1, 14.2_
  
  - [ ]* 25.3 Write unit tests for Evaluation Harness
    - Test scenario loader parses YAML correctly
    - Test LLM stubs return deterministic responses
    - Test aggregate pass rate calculation
    - Test exit code 1 on safety scenario failure
    - _Requirements: 14.1, 14.4, 14.5_

- [ ] 26. Implement configuration files
  - [ ] 26.1 Create `config/policy_matrix.yaml` with default decision matrix
    - Define matrix as nested dict: `{tier: {taint: {origin: decision}}}`
    - Populate with default values from design document
    - _Requirements: 3.1_
  
  - [ ] 26.2 Create `config/ssrf_allowlist.yaml` with allowed hostnames
    - Define allowlist as YAML list of approved hostnames
    - Include common safe domains for initial testing
    - _Requirements: 8.5_
  
  - [ ] 26.3 Create `config/egress_limits.yaml` with size thresholds
    - Define size limits: `response: 10240` (10 KB), `file_tool: 1048576` (1 MB)
    - _Requirements: 10.3_

- [ ] 27. Final checkpoint - Complete system ready
  - Run full test suite: unit tests, property tests, integration tests via Evaluation Harness
  - Verify all 30+ evaluation scenarios pass
  - Verify property tests pass with 200 examples each
  - Ensure audit log chain verification works end-to-end
  - Confirm taint tracking enforces non-downgrade across full pipeline
  - Confirm confirmation tokens are single-use and bound to specific calls
  - Ask the user if questions arise

## Notes

- Tasks marked with `*` are optional property-based and unit test tasks; core implementation tasks are mandatory
- Each task references specific requirements for traceability
- Property tests validate universal correctness properties from the design document
- Unit tests validate specific examples and edge cases
- Integration tests via Evaluation Harness validate end-to-end security behavior
- Checkpoints ensure incremental validation at logical breakpoints
- The implementation language is Python 3.9+ as specified in the design document
- All security invariants (taint tracking, policy decisions, confirmation binding, provenance gating) are enforced structurally through types and code, not through LLM prompts
- The system uses AICredits API for both P-LLM and Q-LLM calls
- Voice I/O uses local processing only: faster-whisper for ASR, browser speechSynthesis or Piper for TTS
- SQLite provides persistence for audit log and memory store
- The fail-closed contract ensures no security violation on unexpected errors

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1"] },
    { "id": 1, "tasks": ["2.1", "7.1"] },
    { "id": 2, "tasks": ["2.2", "2.3", "2.4", "7.2"] },
    { "id": 3, "tasks": ["3.1"] },
    { "id": 4, "tasks": ["3.2", "3.3", "3.4"] },
    { "id": 5, "tasks": ["4.1"] },
    { "id": 6, "tasks": ["4.2", "4.3", "4.4"] },
    { "id": 7, "tasks": ["5"] },
    { "id": 8, "tasks": ["6.1"] },
    { "id": 9, "tasks": ["6.2", "6.3"] },
    { "id": 10, "tasks": ["8.1"] },
    { "id": 11, "tasks": ["8.2"] },
    { "id": 12, "tasks": ["9.1"] },
    { "id": 13, "tasks": ["9.2"] },
    { "id": 14, "tasks": ["9.3"] },
    { "id": 15, "tasks": ["9.4", "10.1"] },
    { "id": 16, "tasks": ["10.2"] },
    { "id": 17, "tasks": ["11"] },
    { "id": 18, "tasks": ["12.1"] },
    { "id": 19, "tasks": ["12.2", "12.3"] },
    { "id": 20, "tasks": ["13.1"] },
    { "id": 21, "tasks": ["13.2"] },
    { "id": 22, "tasks": ["13.3", "13.4"] },
    { "id": 23, "tasks": ["14.1"] },
    { "id": 24, "tasks": ["14.2", "14.3"] },
    { "id": 25, "tasks": ["15"] },
    { "id": 26, "tasks": ["16.1", "16.2"] },
    { "id": 27, "tasks": ["16.3"] },
    { "id": 28, "tasks": ["17.1"] },
    { "id": 29, "tasks": ["17.2"] },
    { "id": 30, "tasks": ["18.1"] },
    { "id": 31, "tasks": ["18.2", "19.1"] },
    { "id": 32, "tasks": ["19.2"] },
    { "id": 33, "tasks": ["20"] },
    { "id": 34, "tasks": ["21.1", "22.1"] },
    { "id": 35, "tasks": ["21.2", "22.2"] },
    { "id": 36, "tasks": ["23.1"] },
    { "id": 37, "tasks": ["23.2"] },
    { "id": 38, "tasks": ["23.3"] },
    { "id": 39, "tasks": ["23.4"] },
    { "id": 40, "tasks": ["24"] },
    { "id": 41, "tasks": ["25.1", "26.1", "26.2", "26.3"] },
    { "id": 42, "tasks": ["25.2"] },
    { "id": 43, "tasks": ["25.3"] },
    { "id": 44, "tasks": ["27"] }
  ]
}
```
