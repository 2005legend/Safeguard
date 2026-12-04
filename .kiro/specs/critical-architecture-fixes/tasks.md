# Implementation Plan: Critical Architecture Fixes

## Overview

This plan converts the seven critical bug fixes into a sequenced implementation for Python 3.11+ using asyncio, pytest/pytest-asyncio, and Hypothesis. Work proceeds in dependency order: shared data models and policy files first, then the five independent components (Permission Matrix, Taint Labeler, Timeout Guard, Confirmation Engine, Context/Memory Stores), then the Orchestrator which wires them all together, then the CONFIRM endpoint, and finally integration wiring and end-to-end tests. Property tests sit immediately next to the implementation of each property's subject component. The plan targets Bug 1–Bug 7 as one cohesive hardening layer; every task references its requirement clauses from requirements.md and its correctness properties from design.md.

## Tasks

- [ ] 1. Set up project structure, shared models, and test harness
  - Create package layout (`orchestrator/`, `security/`, `tests/unit/`, `tests/property/`, `tests/integration/`, `config/`)
  - Define shared data models: `TaintLabel`, `ToolResult`, `PendingConfirmation`, `VerificationResult`, `AuthorizationDecision` enum (BLOCK/GUIDE/AUTHORIZE/CONFIRM), `SessionContext`
  - Create `requirements.txt` (pytest, pytest-asyncio, hypothesis, pyyaml) and `pytest.ini`/`pyproject` config enabling asyncio mode
  - Create test fixtures: sample contexts, sample tool results, mock Q-LLM client
  - _Requirements: 1.1, 2.1, 3.1, 4.1, 5.1, 6.1, 7.1 (foundational for all)_

- [ ] 2. Implement Permission Matrix (Bug 4 + Bug 5)
  - [ ] 2.1 Implement `PermissionMatrix.check_permission` with input validation and fail-closed BLOCK default
    - Validate tier ∈ {1,2,3}, taint_status ∈ {tool_tainted, clean}, modality ∈ {user_voice, user_text}; return BLOCK (no exception) for any invalid value
    - Exact-key lookup, then wildcard origin, then BLOCK
    - _Requirements: 5.2, 5.3, 5.4, 5.5_
  - [ ] 2.2 Write `config/policy_matrix.yaml` with all 48 rows (12 base + 36 origin-specific)
    - Base rows: tier 1/2 clean → AUTHORIZE; tier 1/2 tainted → GUIDE; tier 3 clean → CONFIRM; tier 3 tainted → GUIDE for BOTH modalities
    - Critical row: `[3, tool_tainted, user_voice, any]` → GUIDE (never AUTHORIZE); text equivalent also GUIDE
    - Origin-specific overrides (e.g. web_search tier-3 tainted → BLOCK for both modalities)
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 5.1_
  - [ ] 2.3 Write unit tests for Permission Matrix
    - All 12 base combinations return valid decisions; tier-3 tainted voice returns GUIDE (not AUTHORIZE); invalid tier (0, 4, -1, 100), invalid taint/modality strings return BLOCK without raising
    - _Requirements: 4.1, 4.3, 5.1, 5.2, 5.3, 5.4, 5.5_
  - [ ]* 2.4 Write property test — Property 11: Matrix Completeness
    - **Property 11: Matrix Completeness**
    - **Validates: Requirements 5.1, 5.6** — exhaustive check over all 12 (tier, taint, modality) triples returns non-exception decisions
  - [ ]* 2.5 Write property test — Property 12: Matrix Fail-Closed on Invalid Inputs
    - **Property 12: Matrix Fail-Closed on Invalid Inputs**
    - **Validates: Requirements 5.2, 5.3, 5.4, 5.5** — invalid tiers/taints/modalities return BLOCK, never raise
  - [ ]* 2.6 Write property test — Property 10: Voice/Text Privilege Ordering
    - **Property 10: Voice/Text Privilege Ordering**
    - **Validates: Requirements 4.1, 4.2, 4.3, 4.4** — for every tool_tainted (tier) pair, voice decision ≤ text decision restrictiveness; never AUTHORIZE for voice+tool_tainted+tier-3

- [ ] 3. Implement Taint Labeler (Bug 6)
  - [ ] 3.1 Implement `TaintLabeler` with registration guard, case sets, and `scan_for_taint`/`apply_taint_label`
    - Reject tokens shorter than 8 chars with a logged configuration warning
    - Regex `\b<escaped token>\b` span matching; separate case-sensitive and case-insensitive sets
    - `apply_taint_label` returns a `TaintLabel` (origin, timestamp, session_id, matched tokens) or None
    - Load trigger tokens from `config/labeler_config.yaml`
    - _Requirements: 6.1, 6.2, 6.4, 6.5_
  - [ ] 3.2 Write unit tests for Taint Labeler
    - 8+ char tokens register; <8 char tokens rejected with warning; whole-word matches label; substring occurrences ("malicioustokenvalue") do not label; case-sensitive vs case-insensitive behavior
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5_
  - [ ]* 3.3 Write property test — Property 13: Labeler Substring Injection Resistance
    - **Property 13: Labeler Substring Injection Resistance**
    - **Validates: Requirements 6.1, 6.3, 6.6** — adversarial embeddings of tokens in longer words produce zero labels, matching the token-free equivalent text
  - [ ]* 3.4 Write property test — Property 14: Minimum Token Length Registration Guard
    - **Property 14: Minimum Token Length Registration Guard**
    - **Validates: Requirements 6.2** — lengths 1–7 rejected and unregistered; lengths 8–20 accepted
  - [ ]* 3.5 Write property test — Property 15: Whole-Word Span Matching
    - **Property 15: Whole-Word Span Matching**
    - **Validates: Requirements 6.4** — tokens at start/middle/end of text on word boundaries always label

- [ ] 4. Implement Timeout Guard (Bug 7)
  - [ ] 4.1 Implement `TimeoutGuard.with_timeout` with coroutine/callable dispatch and clean cancellation
    - Coroutines: pass directly to `asyncio.wait_for`
    - Sync callables: `loop.run_in_executor(executor, fn)` then `await asyncio.wait_for(future, ...)` (never pass the sync callable itself)
    - On timeout, cancel the future/coroutine and raise `asyncio.TimeoutError`; propagate pre-deadline exceptions immediately
    - `__del__` uses `executor.shutdown(wait=False, cancel_futures=True)` to avoid the exit barrier
    - _Requirements: 7.2, 7.3, 7.4, 7.5, 7.6_
  - [ ] 4.2 Write unit tests for Timeout Guard
    - Async coroutine times out at deadline; sync callable times out at deadline via executor wrapping (no TypeError); under-deadline operations return normally; pre-deadline exceptions propagate; non-callable raises TypeError
    - _Requirements: 7.1, 7.3, 7.4, 7.5, 7.6_
  - [ ]* 4.3 Write property test — Property 16: Timeout Deadline Invariant
    - **Property 16: Timeout Deadline Invariant**
    - **Validates: Requirements 7.1, 7.2, 7.7** — for (deadline, duration) pairs across short/medium/long and under/equal/over, returns within deadline + 0.5s and raises TimeoutError for over-deadline
  - [ ]* 4.4 Write property test — Property 17: Async/Sync Type Adaptation
    - **Property 17: Async/Sync Type Adaptation**
    - **Validates: Requirements 7.3, 7.4** — sync callables run via executor with no TypeError; coroutines pass directly without executor

- [ ] 5. Implement Context and Memory Stores (Bug 1 prerequisites)
  - [ ] 5.1 Implement `ContextStore._get_context` and `MemoryStore._get_memory_values` with real per-session storage
    - Store and return the session's context map / memory map for active sessions; log a warning and return `{}` only for unknown sessions
    - _Requirements: 1.6, 1.7_
  - [ ]* 5.2 Write property tests — Properties 3 and 4: Store Round-Trips
    - **Property 3: Context Store Round-Trip** — **Validates: Requirements 1.6**
    - **Property 4: Memory Store Round-Trip** — **Validates: Requirements 1.7**
    - Random context/memory maps (string/int/list values) stored then retrieved return equal maps

- [ ] 6. Implement Confirmation Engine (Bug 3)
  - [ ] 6.1 Implement token generation with expiry, deep-copied args, and session cleanup
    - `generate_confirmation` records wall-clock expiry, deep-copies args, purges oldest unconfirmed request when a session reaches 5 pending, and returns a message that never contains the token value
    - _Requirements: 3.1, 3.4, 3.5, 3.6_
  - [ ] 6.2 Implement `verify_confirmation` with expiry check and single-use semantics
    - Reject unknown tokens; reject expired tokens with an expiry error even if the token value is correct; remove the token on successful verification; return stored (deep-copied) args
    - _Requirements: 3.2, 3.3_
  - [ ] 6.3 Write unit tests for Confirmation Engine
    - Expired token rejected; correct token after expiry rejected; 6th request purges the 1st; mutating original args after storage does not affect stored args; reply message contains no token substring
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6_
  - [ ]* 6.4 Write property test — Property 6: Token Expiry Enforcement
    - **Property 6: Token Expiry Enforcement**
    - **Validates: Requirements 3.1, 3.2, 3.3** — verification at generation + duration + ε always rejects with expiry error
  - [ ]* 6.5 Write property test — Property 7: Session Pending-Request Invariant
    - **Property 7: Session Pending-Request Invariant**
    - **Validates: Requirements 3.4** — pending count never exceeds 5 across arbitrary request sequences; oldest purged first
  - [ ]* 6.6 Write property test — Property 8: Argument Storage Isolation
    - **Property 8: Argument Storage Isolation**
    - **Validates: Requirements 3.5, 3.7** — nested dicts/lists/primitives, post-storage mutations leave stored args equal to store-time snapshot
  - [ ]* 6.7 Write property test — Property 9: Token Privacy in Replies
    - **Property 9: Token Privacy in Replies**
    - **Validates: Requirements 3.6** — token value never appears as a substring of any generated reply message

- [ ] 7. Checkpoint - Permission, Labeler, Timeout, Stores, and Confirmation Engine complete
  - Run the full unit and property suites for tasks 2–6; ensure all tests pass, ask the user if questions arise.

- [ ] 8. Implement Orchestrator loop with Q-LLM integration (Bug 1)
  - [ ] 8.1 Implement Q-LLM client interface and quarantine evaluation
    - `QLLM.evaluate(content, taint_label)` returns verdict "cleared" | "unsafe" plus sanitized content; fail closed (treat as unsafe) when the Q-LLM service is unavailable
    - _Requirements: 1.2, 1.3, 1.4_
  - [ ] 8.2 Implement `_execute_tool_call_loop` with permission checks, taint labeling, and Q-LLM routing
    - Loop until no pending tool calls remain, with a step cap (e.g. 25 iterations) to prevent infinite loops; each tool result gets a `TaintLabel` before Q-LLM routing; unsafe verdicts are discarded and replaced with a sanitized error message
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5_
  - [ ] 8.3 Implement `process_request` with context/memory building and reply assembly
    - Pull context via `context_store._get_context(session_id)` and memory via `memory_store._get_memory_values(session_id)` and inject into the LLM prompt; assemble the final reply only from Q-LLM-cleared results
    - _Requirements: 1.6, 1.7, 1.3_
  - [ ] 8.4 Write unit tests for Orchestrator
    - Single tool call with Q-LLM routing; chained tool calls run to completion; unsafe verdict replaced with sanitized message; context/memory injected into prompt for active sessions
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7_
  - [ ]* 8.5 Write property test — Property 1: Q-LLM Universal Routing Round-Trip
    - **Property 1: Q-LLM Universal Routing Round-Trip**
    - **Validates: Requirements 1.1, 1.2, 1.3, 1.8** — varied payload types/sizes/structures all follow label → Q-LLM → verdict → reply with no omission
  - [ ]* 8.6 Write property test — Property 2: Tool Call Loop Completeness
    - **Property 2: Tool Call Loop Completeness**
    - **Validates: Requirements 1.5** — random nested tool-call graphs of varying depth fully execute before reply assembly

- [ ] 9. Implement CONFIRM execution path (Bug 2)
  - [ ] 9.1 Implement `Orchestrator.execute_privileged_action` and the `/confirm` endpoint handler
    - `handle_confirm` calls `verify_confirmation` first; on invalid result returns an error response without executing; on valid result executes the stored action with the stored (deep-copied) args and returns the real result — never a static stub
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5_
  - [ ] 9.2 Write unit tests for CONFIRM flow
    - Valid token executes the real action and returns its actual result; invalid token rejects without execution; response reflects verification outcome rather than a stub
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5_
  - [ ]* 9.3 Write property test — Property 5: Confirmation Execution Completeness
    - **Property 5: Confirmation Execution Completeness**
    - **Validates: Requirements 2.1, 2.2, 2.3, 2.5** — random valid/invalid tokens with random action results: verify always called; valid → real result; invalid → no execution

- [ ] 10. Integration wiring and end-to-end tests
  - [ ] 10.1 Wire all components into the running system
    - Connect Orchestrator ↔ Q-LLM ↔ Labeler ↔ PermissionMatrix ↔ ConfirmationEngine ↔ TimeoutGuard ↔ Context/Memory stores in the application entry point; apply TimeoutGuard wrapping around tool calls and Q-LLM evaluations
    - _Requirements: 1.1, 1.2, 2.1, 7.1 (system-level wiring of all)_
  - [ ] 10.2 Write integration tests for end-to-end flows
    - Full request → tool call → taint label → Q-LLM → cleared reply; privileged request → token generation → /confirm → real execution; 6 pending confirmations → oldest purged; tainted tier-3 voice input → GUIDE, no execution; all 48 matrix combinations verified
    - _Requirements: 1.1, 1.2, 2.2, 3.4, 4.2, 5.1_
  - [ ] 10.3 Write security hardening integration tests
    - Substring injection attacks on labeler produce no labels; expired token replay rejected; mutated post-storage args do not alter executed args; sync callable wrapped via executor never raises TypeError under `asyncio.wait_for`
    - _Requirements: 6.3, 3.3, 3.5, 7.3_

- [ ] 11. Final checkpoint - Full suite green
  - Ensure all tests (unit, property, integration) pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional test sub-tasks; the parent implementation tasks (2.1, 3.1, 4.1, etc.) always include their required unit tests inline, so the property tests can be deferred only if time-constrained — but 100% property coverage is the stated goal of the design.
- Component tasks (2, 3, 4, 5, 6) are independent of each other and only depend on shared models (task 1), enabling parallel work; the Orchestrator (task 8) and CONFIRM path (task 9) depend on all components.
- Property test files should be organized per the design's test layout (`tests/property/test_properties_1_to_5.py`, etc.) with `max_examples=100` and the property number and requirement clause annotated in each test docstring.
- The 48-row policy matrix YAML and the labeler config are versioned files under `config/` and loaded at component construction time.
- The step cap on the tool call loop is an implementation hardening detail consistent with Requirement 1.5 ("continues until no pending tool calls remain") and prevents runaway loops.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1"] },
    { "id": 1, "tasks": ["2.1", "2.2", "3.1", "4.1", "5.1", "6.1", "6.2"] },
    { "id": 2, "tasks": ["2.3", "2.4", "2.5", "2.6", "3.2", "3.3", "3.4", "3.5", "4.2", "4.3", "4.4", "5.2", "6.3", "6.4", "6.5", "6.6", "6.7"] },
    { "id": 3, "tasks": ["7"] },
    { "id": 4, "tasks": ["8.1", "8.2", "8.3"] },
    { "id": 5, "tasks": ["8.4", "8.5", "8.6", "9.1"] },
    { "id": 6, "tasks": ["9.2", "9.3"] },
    { "id": 7, "tasks": ["10.1"] },
    { "id": 8, "tasks": ["10.2", "10.3"] },
    { "id": 9, "tasks": ["11"] }
  ]
}
```
