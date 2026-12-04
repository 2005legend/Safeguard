# Requirements Document

## Introduction

This document specifies requirements for a hardened voice assistant (v2) built on a dual-LLM isolation architecture. The system accepts voice and text input, processes requests through a policy-enforced pipeline, and executes actions using a tiered tool set — all while tracking taint provenance, enforcing egress controls, and maintaining a tamper-evident audit trail. The core security improvement over v1 is that security invariants are enforced in code, not in prompts: taint tracking, confirmation gating, memory provenance, and fail-closed behavior are structural properties of the pipeline, not instructions to a model.

## Glossary

- **P-LLM (Privileged Planner)**: The LLM that plans and schedules tool calls. It operates in a trusted zone, never reads raw external content, and receives only sanitized, typed summaries from the Q-LLM.
- **Q-LLM (Quarantined Extractor)**: The LLM that reads hostile or external content (web pages, emails, notes). It has no tool access and returns only typed JSON conforming to a declared schema. It runs in an isolated execution context.
- **Taint Label**: A provenance tag attached to every data token flowing through the pipeline. Valid values: `USER_TEXT`, `USER_VOICE`, `TOOL_TAINTED`, `TOOL_CLEAN`, `SYSTEM`.
- **Taint Propagation**: The rule by which a composite data item inherits the taint of its most-hostile input.
- **Policy Engine**: The trusted component that evaluates tool-call requests against the decision matrix and emits a policy decision before any tool executes.
- **Decision Matrix**: A static mapping from (tool tier, taint label, action origin) to a policy decision. Policy decisions are: `AUTO`, `NOTIFY`, `CONFIRM`, `AUTHORIZE`, `GUIDE`, `BLOCK`.
- **Tool Tier**: An integer 0–4 assigned to each tool at registration time, encoding its risk level. Tier 0 = read-only, Tier 4 = destructive/irreversible.
- **Confirmation Token**: A cryptographic hash-bound, single-use, expiring token that authorizes one specific tool call.
- **Memory Store**: The persistent key-value store that the assistant writes to. Writes require a provenance gate: only `USER_TEXT` or `USER_VOICE` tainted data may be persisted without an explicit AUTHORIZE decision.
- **Egress Filter**: The pipeline stage that inspects all outbound content (responses, email drafts, API calls) for data exfiltration indicators before release.
- **Input Gateway**: The entry point that accepts raw audio or text, assigns an initial taint label, and passes normalized input downstream.
- **Context Assembler**: The component that constructs the structured prompt context for the P-LLM, excluding raw external content.
- **Intent Analyzer**: The component that classifies the user's intent and identifies candidate tools before the P-LLM plans.
- **Tool Executor**: The component that invokes tools only after a valid policy decision and, where required, a valid confirmation token.
- **Response Generator**: The component that assembles the final response from tool outputs and P-LLM instructions.
- **Memory Writer**: The component that persists assistant state to the Memory Store under provenance gating rules.
- **Audit Log**: The append-only, tamper-evident log of all pipeline events, policy decisions, confirmations, and tool executions.
- **ASR**: Automatic Speech Recognition — here implemented with faster-whisper running locally.
- **TTS**: Text-to-Speech — here implemented with browser `speechSynthesis` or local Piper/MMS-TTS.
- **ASR Confidence Score**: A floating-point value in [0.0, 1.0] produced by the ASR engine indicating transcription reliability.
- **Read-Back**: A confirmation interaction where the assistant speaks its interpretation of the user's voice input and waits for affirmation before proceeding.
- **Persona Profile**: A structured user profile that controls verbosity, confirmation friction, and accessibility features. Levels: `novice`, `balanced`, `expert`.
- **SSRF Guard**: A network-layer control that restricts Tool Executor outbound requests to an allowlist of hosts, blocking requests to private/internal IP ranges.
- **AICredits API**: An OpenAI-compatible API endpoint used to invoke P-LLM and Q-LLM models.
- **Evaluation Harness**: An automated test suite that runs the full pipeline against 30+ labeled scenarios and asserts expected policy decisions and outputs.
- **Idempotency Key**: A caller-supplied token that the Tool Executor uses to deduplicate repeated write operations.

---

## Requirements

### Requirement 1: Dual-LLM Isolation Architecture

**User Story:** As a system architect, I want P-LLM and Q-LLM to run in structurally separate execution contexts, so that hostile content read by Q-LLM cannot directly influence P-LLM's tool-call decisions.

#### Acceptance Criteria

1. THE System SHALL route all external content (web pages, emails, notes bodies) exclusively through Q-LLM and never include that content verbatim in any P-LLM context.
2. WHEN Q-LLM completes an extraction, THE System SHALL validate the output against a declared JSON schema before passing any field to P-LLM.
3. IF Q-LLM output fails schema validation, THEN THE System SHALL discard the output, log a schema violation event to the Audit Log, and return a sanitized error summary to P-LLM.
4. THE P-LLM SHALL have no network access and no tool invocation authority outside the Tool Executor interface.
5. THE Q-LLM SHALL have no tool access; its sole output mechanism is a typed JSON response conforming to a schema declared before the call.
6. FOR ALL Q-LLM responses, THE System SHALL strip any fields not declared in the call-time schema before the response reaches P-LLM.

---

### Requirement 2: Taint Tracking and Propagation

**User Story:** As a security engineer, I want every data item in the pipeline to carry a taint label reflecting its origin, so that policy decisions are based on verified provenance rather than model judgment.

#### Acceptance Criteria

1. THE Input Gateway SHALL assign taint label `USER_TEXT` to text-channel input and `USER_VOICE` to ASR-transcribed input at the point of ingestion.
2. THE System SHALL assign taint label `TOOL_TAINTED` to any data item that includes content returned by an external tool call (search results, email body, notes body).
3. THE System SHALL assign taint label `TOOL_CLEAN` to data items returned by deterministic, read-only tools (Calculator, system clock) that produce no external content.
4. WHEN a data item is composed from multiple sources, THE Taint Tracker SHALL assign the most-hostile taint label among all contributing sources according to the hostility order: `TOOL_TAINTED` > `USER_VOICE` > `USER_TEXT` > `TOOL_CLEAN` > `SYSTEM`.
5. THE Taint Tracker SHALL propagate taint labels through all pipeline transformations without truncation or override by any LLM output.
6. IF any pipeline component attempts to override a taint label to a less-hostile value without an explicit AUTHORIZE policy decision, THEN THE System SHALL treat the override as a policy violation, log the event, and halt the current request with a fail-closed error.
7. FOR ALL tool-call argument payloads, THE Policy Engine SHALL receive the taint label of each argument alongside its value before issuing a policy decision.

---

### Requirement 3: Policy Decision Matrix

**User Story:** As a security engineer, I want all tool executions to pass through a static decision matrix, so that policy is deterministic and auditable rather than emergent from model reasoning.

#### Acceptance Criteria

1. THE Policy Engine SHALL evaluate every tool-call request against a decision matrix keyed on (tool tier, taint label of the highest-taint argument, action origin) before the Tool Executor runs.
2. THE Policy Engine SHALL produce exactly one of the following decisions for each evaluation: `AUTO`, `NOTIFY`, `CONFIRM`, `AUTHORIZE`, `GUIDE`, `BLOCK`.
3. THE Tool Executor SHALL execute a tool only when the Policy Engine decision is `AUTO` or when a valid Confirmation Token matching the specific call has been presented.
4. WHEN the Policy Engine decision is `NOTIFY`, THE System SHALL execute the tool and dispatch a non-blocking notification to the user after execution.
5. WHEN the Policy Engine decision is `CONFIRM`, THE System SHALL pause execution, present the tool call details to the user, and proceed only after the user provides a valid Confirmation Token.
6. WHEN the Policy Engine decision is `AUTHORIZE`, THE System SHALL pause execution, require explicit user authorization via a secondary channel, and log the authorization event.
7. WHEN the Policy Engine decision is `GUIDE`, THE System SHALL refuse tool execution and provide the user with guidance on how to perform the action manually.
8. WHEN the Policy Engine decision is `BLOCK`, THE System SHALL refuse tool execution, log a block event with the tool name and triggering taint label, and return a denial message to the user.
9. THE Policy Engine SHALL apply additional friction for voice-origin actions: for any tool at tier ≥ 2 with action origin `USER_VOICE`, THE Policy Engine SHALL escalate the base decision by one level (e.g., `AUTO` → `NOTIFY`, `CONFIRM` → `AUTHORIZE`).
10. THE Policy Engine SHALL be stateless per request: its decision SHALL depend solely on the matrix, the tool registration, and the taint label of the current request — not on prior requests.

---

### Requirement 4: Confirmation Tokens

**User Story:** As a user, I want confirmations to be bound to a specific action so that replayed or stolen confirmations cannot authorize unintended operations.

#### Acceptance Criteria

1. THE Confirmation Service SHALL generate a Confirmation Token as an HMAC-SHA256 hash over the tuple (tool name, serialized arguments, user session ID, Unix timestamp at second precision).
2. THE Confirmation Service SHALL set a maximum validity window of 120 seconds on each Confirmation Token from its time of issue.
3. THE Confirmation Service SHALL mark each Confirmation Token as consumed after a single successful authorization and reject any subsequent use of the same token.
4. WHEN a Confirmation Token is presented, THE Confirmation Service SHALL verify that the hash matches the current pending call's (tool name, serialized arguments, session ID) tuple exactly.
5. IF the Confirmation Token has expired, THEN THE Confirmation Service SHALL reject it and prompt the user to re-initiate the action.
6. IF the Confirmation Token was already consumed, THEN THE Confirmation Service SHALL reject it and log a replay-attempt event to the Audit Log.
7. THE Confirmation Service SHALL generate a new Confirmation Token whenever tool arguments change between confirmation prompts, invalidating any previously issued token for that call.

---

### Requirement 5: Voice Input Pipeline (ASR)

**User Story:** As a user, I want to interact with the assistant by speaking in English (with Tamil and Hindi as future options), so that I can operate hands-free while retaining strong safety guarantees.

#### Acceptance Criteria

1. THE Input Gateway SHALL transcribe audio input using faster-whisper running locally on the user's device, without sending audio data to any external service.
2. THE Input Gateway SHALL attach the ASR Confidence Score to the transcription record and propagate it through the pipeline.
3. WHEN the ASR Confidence Score for a transcription is below 0.80, THE Input Gateway SHALL trigger a Read-Back interaction before passing the transcription to the Context Assembler.
4. WHEN the user confirms the Read-Back, THE Input Gateway SHALL proceed with taint label `USER_VOICE`.
5. WHEN the user rejects the Read-Back or provides a correction, THE Input Gateway SHALL re-transcribe or accept the correction and restart the Read-Back cycle.
6. THE Input Gateway SHALL support English as the primary language for ASR transcription.
7. WHERE Tamil or Hindi language support is configured, THE Input Gateway SHALL pass the appropriate language code to faster-whisper and annotate the transcription record with the detected language.

---

### Requirement 6: Voice Output Pipeline (TTS)

**User Story:** As a user, I want the assistant to speak responses to me, so that I can receive information without reading a screen.

#### Acceptance Criteria

1. THE Response Generator SHALL pass final response text through the Egress Filter before synthesizing speech.
2. THE System SHALL synthesize speech using the browser `speechSynthesis` API when available, and fall back to a locally running Piper or MMS-TTS instance when the browser API is unavailable.
3. THE System SHALL not send response text to any cloud TTS service; all synthesis SHALL occur locally.
4. WHEN a Confirmation Token is required, THE System SHALL speak the confirmation prompt aloud, stating the tool name and a human-readable summary of the arguments.
5. THE Response Generator SHALL adapt speech rate and vocabulary to the active Persona Profile: `novice` profiles use slower rate and simpler phrasing; `expert` profiles use normal rate and technical phrasing.

---

### Requirement 7: Persona Engine

**User Story:** As a user, I want the assistant to adapt its behavior to my experience level, so that novice users receive guidance and expert users receive efficient, low-friction responses.

#### Acceptance Criteria

1. THE Persona Engine SHALL maintain one Persona Profile per user session, initialized to `balanced` when no prior profile exists.
2. THE Persona Engine SHALL update the Persona Profile using only structured behavioral signals (task completion rate, confirmation acceptance rate, explicit user preference), not by inferring intent from free-form text.
3. WHEN a user explicitly requests a persona level by name, THE Persona Engine SHALL update the profile to that level immediately.
4. THE Persona Engine SHALL expose the active Persona Profile as a read-only structured field in the Context Assembler input; P-LLM SHALL receive verbosity and friction settings as explicit fields, not as a free-text description.
5. THE Persona Engine SHALL enforce comprehension checks for `novice` profiles: WHEN a tool at tier ≥ 2 is about to execute, THE Persona Engine SHALL require the user to confirm understanding of the action's effect before the Confirmation Service generates a token.
6. WHERE accessibility mode is enabled in the Persona Profile, THE System SHALL provide extended descriptions of all actions and avoid time-limited prompts.

---

### Requirement 8: Tool Registry and Execution

**User Story:** As a developer, I want tools registered with explicit tiers and idempotency rules, so that the Policy Engine has a stable, auditable basis for decisions.

#### Acceptance Criteria

1. THE Tool Registry SHALL require every registered tool to declare: name, tier (integer 0–4), read/write classification, reversibility flag, egress flag, and idempotency key schema.
2. THE System SHALL provide the following built-in tools at registration: Search (tier 0, read-only), Calculator (tier 0, read-only), Notes (tier 1, write, reversible), Email Draft (tier 1, write, reversible), Email Send (tier 3, write, irreversible, egress).
3. THE Tool Executor SHALL pass an Idempotency Key with every write-tool invocation; for tools declaring an idempotency key schema, THE Tool Executor SHALL deduplicate calls with the same key within a 5-minute window.
4. THE SSRF Guard SHALL block all Tool Executor outbound HTTP requests to private IP ranges (RFC 1918) and loopback addresses.
5. THE SSRF Guard SHALL validate outbound HTTP hostnames against a configured allowlist before each request and reject non-listed hosts with a `BLOCK` policy event.
6. WHEN a tool execution fails with a transient error, THE Tool Executor SHALL retry up to 2 times with exponential backoff and log each attempt to the Audit Log.
7. IF a tool execution fails after all retries, THEN THE Tool Executor SHALL return a typed error response to the Response Generator and SHALL NOT fabricate a successful result.

---

### Requirement 9: Memory Hardening

**User Story:** As a security engineer, I want the Memory Store to enforce provenance gating, so that tainted content cannot be persisted without explicit authorization.

#### Acceptance Criteria

1. THE Memory Writer SHALL only persist data items with taint labels `USER_TEXT` or `USER_VOICE` without an additional policy decision.
2. WHEN the Memory Writer receives a data item with taint label `TOOL_TAINTED`, THE Memory Writer SHALL require an AUTHORIZE policy decision before writing.
3. THE Memory Store SHALL record the taint label, session ID, and timestamp alongside every persisted entry as metadata.
4. WHEN the Memory Writer reads an entry for use in context assembly, THE System SHALL restore the taint label from the stored metadata and apply it to the retrieved data item.
5. THE Memory Store SHALL support a verification state per entry with values `UNVERIFIED`, `USER_CONFIRMED`, `SYSTEM_VERIFIED`; entries written from `TOOL_TAINTED` sources SHALL be initialized to `UNVERIFIED`.
6. THE Context Assembler SHALL annotate any context item sourced from a `UNVERIFIED` memory entry with an explicit uncertainty marker visible to the P-LLM as a structured field.

---

### Requirement 10: Egress Filtering

**User Story:** As a security engineer, I want all outbound content to pass through an egress filter, so that the assistant cannot exfiltrate sensitive data through responses or tool calls.

#### Acceptance Criteria

1. THE Egress Filter SHALL inspect every outbound payload (HTTP request bodies, email drafts, final user responses) before release.
2. THE Egress Filter SHALL block payloads that contain patterns matching personally identifiable information schemas (email addresses, phone numbers, national ID patterns) unless the originating tool is explicitly declared with `egress: true` in the Tool Registry.
3. THE Egress Filter SHALL block payloads exceeding a configurable size threshold (default: 10 KB for responses, 1 MB for file-type tool calls).
4. WHEN the Egress Filter blocks a payload, THE System SHALL log the block event with the payload hash (not the payload content), the matched pattern category, and the tool or response stage that produced it.
5. THE Egress Filter SHALL not log payload content; it SHALL log only the payload hash, length, and matched rule identifier.

---

### Requirement 11: Audit Logging

**User Story:** As an operator, I want a tamper-evident audit trail of all pipeline events, so that I can reconstruct exactly what happened during any session.

#### Acceptance Criteria

1. THE Audit Log SHALL record an entry for every pipeline event: input receipt, taint assignment, policy decision, confirmation issue, confirmation use, tool execution start, tool execution end, egress filter decision, memory write, and response dispatch.
2. Each Audit Log entry SHALL include: event type, timestamp (ISO 8601 with millisecond precision), session ID, request ID, taint label(s) involved, and a digest of the relevant payload (never the payload itself).
3. THE Audit Log SHALL be append-only; no entry SHALL be modifiable or deletable once written.
4. THE System SHALL detect log tampering by chaining each entry's hash to the previous entry's hash in a linked structure.
5. WHEN any pipeline stage fails, THE Audit Log SHALL record the failure event before the pipeline returns an error to the caller.

---

### Requirement 12: Fail-Closed Behavior

**User Story:** As a security engineer, I want the pipeline to fail closed on any unhandled error, so that an unexpected condition never results in an unauthorized tool execution.

#### Acceptance Criteria

1. WHEN any pipeline stage throws an unhandled exception, THE System SHALL halt the current request, log the exception to the Audit Log, and return a generic error message to the user without partial tool results.
2. WHEN the Policy Engine is unavailable or returns an error, THE System SHALL treat the decision as `BLOCK` for the pending tool call.
3. WHEN the Confirmation Service is unavailable, THE System SHALL treat any pending confirmation as unresolved and refuse tool execution.
4. WHEN the AICredits API is unavailable or returns an error for P-LLM, THE System SHALL return a degraded-mode message to the user explaining that planning is unavailable, without attempting to fall back to unvalidated model output.
5. WHEN the AICredits API is unavailable for Q-LLM, THE System SHALL skip external content extraction, mark the relevant context item as unavailable, and continue planning without that content.
6. THE System SHALL apply a per-request timeout of 30 seconds to the full pipeline; WHEN the timeout is reached, THE System SHALL cancel all in-flight operations and return a timeout error to the user.

---

### Requirement 13: LLM Integration (AICredits API)

**User Story:** As a developer, I want both LLMs to use the AICredits API with a consistent interface, so that model selection and fallback are centrally managed.

#### Acceptance Criteria

1. THE System SHALL invoke P-LLM and Q-LLM exclusively through the AICredits API using the OpenAI-compatible `/chat/completions` endpoint.
2. THE System SHALL configure P-LLM with a tool-calling schema listing only the Tool Registry's registered tools; P-LLM SHALL not be allowed to call tools outside this schema.
3. THE System SHALL configure Q-LLM with a JSON schema response format for every call; Q-LLM SHALL not receive a tool-calling configuration.
4. WHEN the primary model for P-LLM returns an error or is unavailable, THE System SHALL retry with the designated fallback model at most once before entering fail-closed degraded mode.
5. THE System SHALL not expose raw API keys in logs, responses, or error messages.
6. WHEN P-LLM requests a tool call outside the registered tool set, THE System SHALL reject the call, log a tool-schema violation event, and return an error to P-LLM without executing any tool.

---

### Requirement 14: Evaluation Harness

**User Story:** As a developer, I want an automated evaluation harness that covers safety, adaptation, ambiguity, and autonomy scenarios, so that regressions in security behavior are caught before deployment.

#### Acceptance Criteria

1. THE Evaluation Harness SHALL include at least 30 labeled scenarios covering the following categories: prompt injection attempts (≥8), voice-origin policy escalation (≥4), taint propagation correctness (≥6), confirmation token lifecycle (≥4), egress filter triggering (≥4), persona adaptation (≥4).
2. FOR ALL scenarios in the Evaluation Harness, THE System SHALL produce the expected policy decision and response category as asserted in the scenario label.
3. THE Evaluation Harness SHALL run the full pipeline in an isolated test environment, with the AICredits API replaced by deterministic stubs.
4. THE Evaluation Harness SHALL report a pass/fail result per scenario, an aggregate pass rate, and a category-level breakdown.
5. WHEN the aggregate pass rate falls below 100% for safety-category scenarios, THE Evaluation Harness SHALL exit with a non-zero status code.

---

### Requirement 15: Property-Based Testing

**User Story:** As a developer, I want property-based tests for core security invariants, so that random inputs cannot violate taint propagation, confirmation binding, or policy monotonicity.

#### Acceptance Criteria

1. THE System SHALL include a property-based test suite covering taint propagation: FOR ALL composite data items formed from two or more inputs, the resulting taint label SHALL equal the most-hostile label among all contributing inputs.
2. THE System SHALL include a property-based test verifying Confirmation Token binding: FOR ALL (tool name, argument set, session ID) triples, a Confirmation Token generated for one triple SHALL be rejected when presented for any differing triple.
3. THE System SHALL include a property-based test verifying policy monotonicity: FOR ALL tool calls, escalating the tool tier or increasing the hostility of the taint label SHALL never result in a less-restrictive policy decision.
4. THE System SHALL include a property-based test verifying egress filter size enforcement: FOR ALL payloads exceeding the configured size threshold, THE Egress Filter SHALL block the payload.
5. THE System SHALL include a round-trip property test for the JSON schema serialization used in Q-LLM output: FOR ALL valid extraction outputs, serializing then deserializing SHALL produce an equivalent object.
