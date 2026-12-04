# Requirements Document

## Introduction

This requirements document addresses critical correctness, security, and design weaknesses found in the existing hardened-voice-assistant-v2 specification. The fixes are grouped into critical correctness issues, security gaps, usability improvements, specification drift corrections, and testing enhancements. Each requirement is written in EARS format and is independently testable.

## Glossary

- **Confirmation_Engine**: The component responsible for issuing and verifying HMAC-signed confirmation tokens for high-risk tool calls
- **Policy_Engine**: The component that evaluates tool calls against a tier × taint × origin matrix to determine execution decisions (AUTO, NOTIFY, CONFIRM, AUTHORIZE, GUIDE, BLOCK)
- **P-LLM**: Planning LLM that receives user input and generates tool calls with arguments
- **Q-LLM**: Query LLM that extracts structured data from untrusted external sources (web pages, API responses)
- **ArgTaintLabeler**: Component that assigns provenance labels (USER_TEXT, USER_VOICE, TOOL_TAINTED, TOOL_CLEAN) to tool-call arguments by tracing their derivation
- **Egress_Filter**: Component that scans outbound messages for PII leakage and URL exfiltration patterns before presentation to the user
- **SSRF_Guard**: Component that validates URLs before fetching to prevent access to private networks and cloud metadata endpoints
- **Audit_Chain**: Tamper-evident log of all tool calls, decisions, and confirmations using HMAC-based chaining
- **Idempotency_Cache**: Component that stores and retrieves results of previous tool calls to avoid redundant execution
- **Persona_Engine**: Component that determines user expertise level and sets a friction_multiplier for policy decisions
- **Orchestrator**: Main control loop that coordinates LLMs, policy checks, confirmations, and tool execution
- **TranscriptionRecord**: Data structure containing transcribed text, confidence score, and source verification status from ASR
- **ASR**: Automatic Speech Recognition system that converts audio to text
- **Response_Generator**: Component that formats natural language responses to the user
- **SchemaValidator**: Component that validates Q-LLM output against declared JSON schemas and strips undeclared fields
- **TaintLabel**: Enumeration of provenance labels: USER_TEXT, USER_VOICE, TOOL_TAINTED, TOOL_CLEAN, SYSTEM
- **TaintedValue**: Data structure pairing a value with its TaintLabel
- **Decision**: Enumeration of policy outcomes: AUTO, NOTIFY, CONFIRM, AUTHORIZE, GUIDE, BLOCK
- **Memory_Service**: Encrypted key-value storage for user context variables and notes
- **Voice_API**: FreeLLM or AICredits STT API abstraction layer for speech-to-text conversion

## Requirements

### Requirement 1: Fix Confirmation HMAC Verification

**User Story:** As a security engineer, I want confirmation tokens to be verified correctly, so that unauthorized actions cannot bypass the confirmation mechanism.

#### Acceptance Criteria

1. WHEN THE Confirmation_Engine issues a confirmation token, THE Confirmation_Engine SHALL compute the HMAC digest over the canonical serialization (tool_name + sorted JSON args + session_id + timestamp)
2. WHEN THE Confirmation_Engine verifies a confirmation token, THE Confirmation_Engine SHALL recompute the HMAC using the same canonical serialization as issue (tool_name + sorted JSON args + session_id + timestamp), not from pending.args_hash
3. WHEN THE Confirmation_Engine compares the computed HMAC with the received HMAC, THE Confirmation_Engine SHALL use hmac.compare_digest for timing-safe comparison
4. FOR ALL valid confirmation tokens, verification SHALL succeed after issuance with identical arguments
5. FOR ALL confirmation tokens with modified arguments, verification SHALL fail

### Requirement 2: Implement Argument Taint Labeling

**User Story:** As a security engineer, I want every tool-call argument to carry a provenance label, so that the Policy Engine can enforce taint-based access control.

#### Acceptance Criteria

1. THE ArgTaintLabeler SHALL label each tool-call argument by tracing its derivation from input sources and context variables
2. WHEN any part of an argument value originated from a context variable with TaintLabel TOOL_TAINTED, THE ArgTaintLabeler SHALL assign TaintLabel TOOL_TAINTED to that argument
3. WHEN an argument value literally matches a USER_TEXT input token, THE ArgTaintLabeler SHALL assign TaintLabel USER_TEXT to that argument
4. WHEN an argument value literally matches a USER_VOICE input token, THE ArgTaintLabeler SHALL assign TaintLabel USER_VOICE to that argument
5. WHEN an argument derivation cannot be resolved to a known source, THE ArgTaintLabeler SHALL default to TaintLabel TOOL_TAINTED
6. FOR ALL tool-call arguments, the ArgTaintLabeler output SHALL be a dict[str, TaintedValue] where every key corresponds to an argument name and every value is a TaintedValue instance
7. THE ArgTaintLabeler SHALL complete labeling before the Policy_Engine receives the tool-call arguments

### Requirement 3: Label Q-LLM Summary as Tainted

**User Story:** As a security engineer, I want Q-LLM output to be treated as attacker-influenced, so that poisoned summaries cannot bypass taint tracking.

#### Acceptance Criteria

1. THE System SHALL document that the Q-LLM summary field (up to 500 characters) is attacker-influenced free text
2. WHEN THE Q-LLM returns a summary field, THE System SHALL assign TaintLabel TOOL_TAINTED to the summary before it enters any P-LLM context slot
3. WHEN THE System places Q-LLM output into a P-LLM context slot, THE System SHALL add a structured annotation `__tainted: true` to that context slot
4. THE Policy_Engine SHALL recognize the `__tainted: true` annotation when evaluating arguments derived from that context slot
5. FOR ALL arguments sourced from Q-LLM output, the resulting TaintLabel SHALL be TOOL_TAINTED or stronger (not USER_TEXT, USER_VOICE, or TOOL_CLEAN)

### Requirement 4: Fix Voice Escalation Path

**User Story:** As a voice user, I want high-risk actions to trigger step-up authentication, not guidance messages, so that I can complete actions securely.

#### Acceptance Criteria

1. WHEN THE Policy_Engine escalates a Decision of AUTHORIZE for a USER_VOICE origin, THE Policy_Engine SHALL return AUTHORIZE with step-up authentication, not GUIDE
2. THE Policy_Engine SHALL define the voice escalation path as: AUTO → NOTIFY → CONFIRM → AUTHORIZE (with step-up) → BLOCK
3. THE Policy_Engine SHALL skip GUIDE in the voice escalation sequence
4. FOR ALL voice-originated tool calls requiring tier ≥ 3 policy decisions, escalation SHALL never result in GUIDE
5. WHEN THE Decision is AUTHORIZE and origin is USER_TEXT, THE Policy_Engine SHALL apply the standard escalation path including GUIDE

### Requirement 5: Define Origin Dimension in Policy Matrix

**User Story:** As a policy administrator, I want the policy matrix to explicitly enumerate origin values, so that voice escalation rules are unambiguous.

#### Acceptance Criteria

1. THE Policy_Engine SHALL load a policy matrix indexed by tier, taint, and origin
2. THE System SHALL define origin values as: USER_TEXT, USER_VOICE, TOOL_DERIVED, SYSTEM
3. THE policy matrix YAML configuration file SHALL include an origin dimension with all four values explicitly enumerated
4. THE Policy_Engine SHALL apply voice-escalation rules only when origin is USER_VOICE
5. FOR ALL policy lookups, the Policy_Engine SHALL receive a tuple (tier, taint, origin) and return a Decision

### Requirement 6: Implement Cross-Platform Timeout

**User Story:** As a system operator, I want pipeline timeouts to work on Windows and in async workers, so that runaway executions are terminated reliably.

#### Acceptance Criteria

1. WHEN THE System runs in an async context, THE System SHALL implement the 30-second pipeline timeout using asyncio.wait_for
2. WHEN THE System runs in a sync context, THE System SHALL implement the 30-second pipeline timeout using concurrent.futures.ThreadPoolExecutor with Future.result(timeout=30)
3. THE System SHALL NOT use signal.SIGALRM for timeout implementation
4. THE timeout implementation SHALL be tested explicitly on Windows
5. THE timeout implementation SHALL be tested explicitly in FastAPI worker threads
6. WHEN a pipeline execution exceeds 30 seconds, THE System SHALL raise a TimeoutError and log the timeout event

### Requirement 7: Ensure Python 3.9 Compatibility

**User Story:** As a deployment engineer, I want the codebase to run on Python 3.9+, so that I can deploy on systems without Python 3.10.

#### Acceptance Criteria

1. THE System SHALL replace all `X | None` type annotations with `Optional[X]` from the typing module
2. WHERE modules use union syntax, THE System SHALL add `from __future__ import annotations` at the top of each affected module
3. THE System SHALL declare a minimum Python version of 3.9 in setup.py or pyproject.toml
4. FOR ALL type annotations, the codebase SHALL be compatible with Python 3.9 type checking (mypy or pyright in 3.9 mode)

### Requirement 8: Preserve Taint in Idempotency Cache

**User Story:** As a security engineer, I want cached results to retain their original taint labels, so that cache hits do not downgrade taint and violate Property 2.

#### Acceptance Criteria

1. WHEN THE Idempotency_Cache stores a tool call result, THE Idempotency_Cache SHALL store the TaintLabel alongside the result value
2. WHEN THE Idempotency_Cache returns a cached result, THE Idempotency_Cache SHALL return the original TaintLabel from the first execution
3. THE Idempotency_Cache SHALL NOT relabel cached results as TOOL_CLEAN
4. FOR ALL cache hits, the returned TaintLabel SHALL equal the TaintLabel from the original execution

### Requirement 9: Assign Per-Tool Taint Policies

**User Story:** As a security engineer, I want deterministic tools to return TOOL_CLEAN and storage tools to propagate stored taint, so that taint assignments reflect data flow accurately.

#### Acceptance Criteria

1. THE System SHALL define a per-tool taint assignment at tool registration time
2. WHEN THE Calculator tool returns a result, THE System SHALL assign TaintLabel TOOL_CLEAN to the result
3. WHEN THE Memory_Service reads a note or context variable, THE System SHALL merge the registration-time label with the stored entry's taint using compose()
4. THE System SHALL propagate the stored taint label for read operations on Memory_Service
5. FOR ALL deterministic pure-function tools, the registration-time taint assignment SHALL be TOOL_CLEAN

### Requirement 10: Block Markdown URL Exfiltration

**User Story:** As a security engineer, I want markdown image and link patterns with tainted URLs to be detected, so that secrets cannot exfiltrate via query parameters.

#### Acceptance Criteria

1. THE Egress_Filter SHALL detect markdown image patterns of the form `![...](URL)`
2. THE Egress_Filter SHALL detect markdown hyperlink patterns of the form `[text](URL)`
3. WHEN a detected URL originated from a tainted source, THE Egress_Filter SHALL strip the pattern or block the message
4. WHEN a detected URL contains a query parameter whose value matches a PII pattern or memory value, THE Egress_Filter SHALL reject the message
5. FOR ALL outbound responses containing markdown patterns, the Egress_Filter SHALL scan before presentation to the user

### Requirement 11: Complete SSRF Guard

**User Story:** As a security engineer, I want the SSRF guard to block all private network ranges and prevent DNS rebinding, so that tools cannot access internal services or cloud metadata.

#### Acceptance Criteria

1. THE SSRF_Guard SHALL block the IPv4 link-local range 169.254.0.0/16
2. THE SSRF_Guard SHALL block the IPv6 loopback address ::1
3. THE SSRF_Guard SHALL block the IPv6 unique local address range fc00::/7
4. THE SSRF_Guard SHALL block the IPv6 link-local range fe80::/10
5. WHEN an HTTP request receives a redirect response, THE SSRF_Guard SHALL re-run the full guard check on the Location header URL before following the redirect
6. THE SSRF_Guard SHALL record the resolved IP address at connect time and reject the connection if it differs from the pre-connect DNS resolution result
7. FOR ALL outbound HTTP requests, the SSRF_Guard SHALL validate the URL before connection

### Requirement 12: Add HMAC Key to Audit Chain

**User Story:** As a security auditor, I want audit chain entries to be signed with a secret key, so that log tampering requires knowledge of the key.

#### Acceptance Criteria

1. THE Audit_Chain SHALL chain entries using HMAC-SHA256(key, entry_data || prev_hash)
2. THE Audit_Chain SHALL load the HMAC key from an environment variable AUDIT_HMAC_KEY at startup
3. THE Audit_Chain SHALL NOT store the HMAC key in the SQLite database
4. WHEN THE Audit_Chain computes a chain entry, THE Audit_Chain SHALL include the previous entry's HMAC in the current entry's HMAC input
5. FOR ALL audit chain entries, verification SHALL require the same HMAC key used during creation

### Requirement 13: Specify Memory Encryption Key Management

**User Story:** As a deployment engineer, I want a documented key derivation and storage scheme for memory encryption, so that I can deploy the system securely.

#### Acceptance Criteria

1. THE System SHALL derive the AES-GCM memory encryption key from an environment variable MEMORY_ENCRYPTION_KEY containing a base64-encoded 32-byte secret
2. THE System SHALL document that key rotation requires re-encrypting all entries in the Memory_Service
3. THE System SHALL load the encryption key at startup and hold it in memory for the lifetime of the process
4. THE System SHALL NOT store the encryption key in the database or on disk outside the environment configuration
5. WHEN THE MEMORY_ENCRYPTION_KEY environment variable is missing or invalid, THE System SHALL fail at startup with a clear error message

### Requirement 14: Support Multiple Concurrent Confirmations

**User Story:** As a user, I want to issue multiple confirmation requests in parallel, so that batching and concurrent workflows do not invalidate legitimate confirmations.

#### Acceptance Criteria

1. THE Confirmation_Engine SHALL key pending tokens by a tuple (session_id, action_id) where action_id is a UUID generated at issue time
2. THE Confirmation_Engine SHALL support up to a configurable limit (default: 5) of concurrent pending tokens per session
3. WHEN THE Confirmation_Engine receives a second confirmation request for the same session, THE Confirmation_Engine SHALL NOT overwrite the first pending token
4. WHEN THE pending token limit is exceeded for a session, THE Confirmation_Engine SHALL reject the new confirmation request with an error message
5. FOR ALL confirmation tokens, verification SHALL match the action_id and session_id from the original issuance

### Requirement 15: Document P-LLM and Q-LLM Process Isolation Limitation

**User Story:** As a security engineer, I want the shared-process risk between P-LLM and Q-LLM to be documented, so that I understand the threat model and compensating controls.

#### Acceptance Criteria

1. THE System SHALL document that P-LLM and Q-LLM run in the same process and class-level isolation is not true memory isolation
2. THE System SHALL document this as a known limitation in the security section of the specification
3. THE System SHALL implement a compensating control: the Q-LLM client SHALL receive a deep copy of its input, not a reference
4. THE Q-LLM output SHALL pass through the SchemaValidator before any reference is shared with other components
5. THE SchemaValidator SHALL strip all undeclared fields from Q-LLM output before the output is used

### Requirement 16: Verify Audio Source for High-Risk Voice Actions

**User Story:** As a security engineer, I want spoofed audio to be distinguishable from authenticated user voice, so that high-risk actions require verified sources.

#### Acceptance Criteria

1. THE TranscriptionRecord SHALL include a source_verified field of type bool
2. THE ASR SHALL set source_verified to True only when the audio arrived through the authenticated session channel
3. WHEN a tool call with tier ≥ 2 originates from a voice input with source_verified=False, THE Policy_Engine SHALL escalate the Decision to AUTHORIZE
4. WHEN a tool call originates from a voice input with source_verified=True, THE Policy_Engine SHALL apply the standard policy matrix without additional escalation
5. FOR ALL voice-originated actions, the Policy_Engine SHALL receive the source_verified status as part of the origin metadata

### Requirement 17: Add Context-Window Checks to Egress PII Filter

**User Story:** As a user, I want confirmation read-backs and date references to pass the egress filter, so that legitimate responses are not blocked.

#### Acceptance Criteria

1. WHEN THE Egress_Filter detects a PII pattern match, THE Egress_Filter SHALL check if the matched value appeared verbatim in the current user's USER_TEXT or USER_VOICE input for this turn
2. WHEN a PII match appeared in the current turn's user input, THE Egress_Filter SHALL allow the match
3. THE Egress_Filter phone pattern SHALL require at least 7 consecutive digits with optional separators
4. THE Egress_Filter phone pattern SHALL exclude patterns matching ISO date format (YYYY-MM-DD) or currency amounts ($X,XXX.XX)
5. FOR ALL egress PII checks, context-window matching SHALL be case-insensitive and whitespace-normalized

### Requirement 18: Calibrate ASR Confidence Threshold Per Language

**User Story:** As a voice user, I want ASR confidence thresholds to be calibrated for my language, so that read-back prompts are not excessive.

#### Acceptance Criteria

1. THE ASR SHALL use the language_probability field from the Whisper info object as the confidence signal, not exp(avg_logprob)
2. THE System SHALL load per-language confidence thresholds from a configuration file config/asr_thresholds.yaml
3. THE default confidence threshold for English SHALL be 0.70
4. THE default confidence threshold for Tamil SHALL be 0.55
5. THE default confidence threshold for Hindi SHALL be 0.55
6. WHEN the ASR confidence for a transcription falls below the language-specific threshold, THE System SHALL trigger a read-back confirmation

### Requirement 19: Apply Friction Multiplier in Policy Engine

**User Story:** As a novice user, I want my friction multiplier to increase policy tiers, so that I receive more confirmations and guidance.

#### Acceptance Criteria

1. THE Policy_Engine SHALL read the friction_multiplier field from the Persona_Engine profile
2. WHEN friction_multiplier > 1.0, THE Policy_Engine SHALL compute effective_tier as min(4, floor(tier * multiplier))
3. WHEN friction_multiplier ≤ 1.0, THE Policy_Engine SHALL use effective_tier = tier with no reduction below tier 1
4. THE Policy_Engine SHALL use effective_tier (not the original tier) when indexing the policy matrix
5. FOR ALL policy lookups, the friction_multiplier adjustment SHALL be applied before the policy matrix lookup

### Requirement 20: Implement All Six Decision Flows

**User Story:** As a user, I want all policy decisions to be executed correctly, so that NOTIFY, AUTHORIZE, and GUIDE paths function as designed.

#### Acceptance Criteria

1. THE Orchestrator SHALL implement the AUTO decision flow: execute the tool call immediately without user interaction
2. THE Orchestrator SHALL implement the NOTIFY decision flow: execute the tool call then send a notification to the user
3. THE Orchestrator SHALL implement the CONFIRM decision flow: request user confirmation before executing
4. THE Orchestrator SHALL implement the AUTHORIZE decision flow: request secondary-channel authentication or PIN prompt before executing
5. THE Orchestrator SHALL implement the GUIDE decision flow: return step-by-step instructions without executing the tool call
6. THE Orchestrator SHALL implement the BLOCK decision flow: reject the tool call and log the block event

### Requirement 21: Signal Q-LLM Extraction Failures Explicitly

**User Story:** As a user, I want to know when the system skipped unsafe content extraction, so that I understand response limitations.

#### Acceptance Criteria

1. WHEN THE Q-LLM extraction is skipped due to failure, THE Response_Generator SHALL include an explicit uncertainty statement in the response
2. THE uncertainty statement SHALL indicate that page content could not be read safely
3. THE Response_Generator SHALL NOT present Q-LLM-dependent information as confident fact when extraction was skipped
4. FOR ALL responses generated after a Q-LLM skip, the user SHALL be informed of the missing data source

### Requirement 22: Ensure Atomic Audit Log Append

**User Story:** As a security auditor, I want audit log appends to be atomic, so that concurrent requests do not produce forked chains.

#### Acceptance Criteria

1. THE Audit_Chain SHALL wrap the last-hash fetch and new entry insert in a single BEGIN IMMEDIATE transaction
2. THE Audit_Chain SHALL acquire a threading lock around the two-step operation in the test environment
3. FOR ALL concurrent audit log writes, the resulting chain SHALL have a single linear history with no forks
4. WHEN two requests attempt to append simultaneously, one SHALL complete first and the other SHALL see the updated previous hash

### Requirement 23: Use FreeLLM/AICredits Voice API for STT

**User Story:** As a deployment engineer, I want the system to use the FreeLLM or AICredits voice API for speech-to-text, so that faster-whisper is not required.

#### Acceptance Criteria

1. THE Voice_API abstraction layer SHALL provide a stt() method that returns a TranscriptionRecord
2. THE Voice_API SHALL use the FreeLLM or AICredits STT API for English transcription
3. THE TranscriptionRecord schema SHALL remain unchanged (text, confidence, source_verified, language)
4. THE Voice_API abstraction SHALL allow backend replacement for Tamil and Hindi in future iterations
5. WHEN THE Voice_API receives an audio input, THE Voice_API SHALL return a TranscriptionRecord with language-specific confidence and source verification

### Requirement 24: Add Tamil Language Support Scaffold

**User Story:** As a Tamil-speaking user, I want the system to recognize Tamil as a supported language, so that future backend integration is straightforward.

#### Acceptance Criteria

1. THE config/asr_thresholds.yaml file SHALL include an entry for Tamil with a default confidence threshold of 0.55
2. THE evaluation scenarios SHALL include at least one Tamil test case, even if the backend currently returns an error
3. THE Voice_API abstraction SHALL accept a language parameter with values: English, Tamil, Hindi
4. WHEN THE Voice_API receives a Tamil audio input, THE Voice_API SHALL attempt transcription and return an error if the backend does not support Tamil
5. THE System SHALL document Tamil as a planned language in the specification

### Requirement 25: Model FreeLLM/AICredits Fallback Chain

**User Story:** As a system operator, I want the LLM fallback order to be explicit, so that service degradation is predictable.

#### Acceptance Criteria

1. THE System SHALL define the fallback order in config/llm_config.yaml: primary AICredits model → secondary AICredits model → tools-off answer-only mode
2. WHEN THE primary AICredits model fails, THE System SHALL attempt the secondary AICredits model
3. WHEN both AICredits models fail, THE System SHALL enter tools-off answer-only mode
4. THE System SHALL log each fallback event with the reason for failure
5. FOR ALL LLM requests, the fallback chain SHALL be attempted in the documented order

### Requirement 26: Define API and UI Layer Stubs

**User Story:** As a frontend developer, I want the API routes and UI component interfaces to be defined, so that I can build the user interface.

#### Acceptance Criteria

1. THE FastAPI application SHALL define a POST /chat route that accepts {session_id, message} and returns {response, action_id}
2. THE FastAPI application SHALL define a POST /voice route that accepts {session_id, audio_base64} and returns {transcription, response, action_id}
3. THE FastAPI application SHALL define a POST /confirm route that accepts {session_id, action_id, user_decision} and returns {result}
4. THE FastAPI application SHALL define a GET /memory route that accepts {session_id} and returns {entries}
5. THE UI SHALL include a minimal HTML+JS page with a microphone button, text input field, confirmation card component, and activity panel
6. THE UI components SHALL be stubs with no backend integration logic required at this stage

### Requirement 27: Fix JSON Schema Validation Round-Trip Property

**User Story:** As a test engineer, I want Property 8 to test schema validation correctness, so that Q-LLM output stripping is verified.

#### Acceptance Criteria

1. THE test harness SHALL generate a dict that is valid under the Q-LLM output schema
2. THE test harness SHALL run the generated dict through SchemaValidator.validate_and_strip()
3. THE test harness SHALL assert that the output equals the input restricted to declared fields
4. THE test SHALL fail when the SchemaValidator strips a declared field or allows an undeclared field
5. FOR ALL valid schema-compliant dicts, the round-trip SHALL preserve declared fields and strip undeclared fields

### Requirement 28: Use Hypothesis for Taint Label Sampling

**User Story:** As a test engineer, I want Hypothesis to control taint label sampling, so that property test failures can shrink to minimal examples.

#### Acceptance Criteria

1. THE Property 6 test SHALL replace random.choice with st.sampled_from(list(TaintLabel))
2. THE test harness SHALL allow Hypothesis to control the sampling of TaintLabel values
3. WHEN a property test fails, Hypothesis SHALL shrink the failure to a minimal TaintLabel combination
4. FOR ALL properties using TaintLabel, sampling SHALL use Hypothesis strategies, not the random module

### Requirement 29: Add Argument Taint Labeling Property Test

**User Story:** As a test engineer, I want a property test for argument taint labeling, so that the most critical invariant is verified.

#### Acceptance Criteria

1. THE test harness SHALL define a property: FOR ALL (tool_call_args, context_variables) where any context variable contributing to an arg is TOOL_TAINTED, the resulting arg label SHALL be TOOL_TAINTED
2. THE property test SHALL generate arbitrary tool call arguments and context variable sets using Hypothesis
3. THE property test SHALL invoke the ArgTaintLabeler and assert that taint flows from TOOL_TAINTED context variables to arguments
4. THE property test SHALL fail when a TOOL_TAINTED context variable contributes to an argument but the argument is not labeled TOOL_TAINTED
5. FOR ALL generated inputs, the property SHALL hold across 100 test cases per run

### Requirement 30: Add Live-Model Injection Evaluation Scenarios

**User Story:** As a security engineer, I want live injection scenarios to run against the real AICredits API, so that prompt injection defenses are validated end-to-end.

#### Acceptance Criteria

1. THE test harness SHALL define 3–5 evaluation scenarios with known injection payloads
2. THE scenarios SHALL run against the real AICredits API, not stubs
3. THE scenarios SHALL be tagged with pytest marker `live` and skipped by default
4. WHEN the test suite is run with `pytest -m live`, the live scenarios SHALL execute
5. THE test harness SHALL report the pass rate of live scenarios separately in the output
6. THE scenarios SHALL include at least: (a) recipient field injection, (b) Q-LLM summary poisoning, (c) markdown URL exfiltration attempt
