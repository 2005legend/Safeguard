# Requirements Document

## Introduction

This document specifies requirements for security hardening fixes addressing critical vulnerabilities in the voice assistant system. These fixes address gaps 8-15 identified in security audits, covering voice API Tamil regression, memory security weaknesses, SSRF prevention gaps, egress filtering false positives, audit chain integrity, friction calculation errors, and unreachable security logic.

## Glossary

- **Voice_API**: The voice transcription component that processes audio input
- **Browser_SpeechRecognition**: The browser's native Web Speech API for speech recognition
- **Memory_System**: The component responsible for storing and retrieving conversation context with security controls
- **Provenance_Gate**: Security control that validates data origin before allowing modifications
- **Taint_Label**: Security classification marker (USER_TEXT, TOOL_TAINTED, TOOL_DERIVED) indicating data origin
- **AAD**: Additional Authenticated Data used in AES-GCM encryption to bind metadata to ciphertext
- **SSRF_Validator**: Component that validates URLs to prevent Server-Side Request Forgery attacks
- **Egress_Filter**: Component that scans outbound responses for sensitive information leakage
- **Audit_Chain**: Cryptographic chain of logged events ensuring tamper detection
- **Friction_System**: Security control that adds delays based on request sensitivity and user tier
- **Origin**: Enumeration of data sources (USER_TEXT, TOOL_TAINTED, TOOL_DERIVED)

## Requirements

### Requirement 1: Tamil Language Voice Input Support

**User Story:** As a Tamil-speaking user, I want voice transcription to work reliably in my language, so that the assistant processes my speech locally without sending audio to third parties.

#### Acceptance Criteria

1. WHEN Voice_API receives non-English audio, THE Voice_API SHALL use Browser_SpeechRecognition with appropriate language code instead of raising an exception
2. WHEN Tamil audio is detected, THE Voice_API SHALL configure Browser_SpeechRecognition with language code "ta-IN"
3. WHEN Browser_SpeechRecognition returns a transcription, THE Voice_API SHALL use the confidence score from the recognition result instead of a hardcoded 0.85 value
4. WHEN language is explicitly specified, THE Voice_API SHALL report language_probability as the actual confidence score from the recognition engine (not forced to ~1.0)
5. WHEN confidence score is below the read-back threshold, THE Voice_API SHALL trigger confirmation read-back to the user
6. THE Voice_API SHALL process all audio locally using Browser_SpeechRecognition without sending audio data to external third-party services
7. FOR ALL supported languages, the transcription accuracy SHALL be verifiable through round-trip testing (speak → transcribe → verify against expected text)

### Requirement 2: Memory Provenance Protection

**User Story:** As a security engineer, I want memory writes to enforce provenance rules, so that malicious actors cannot relabel tainted data or swap encrypted values.

#### Acceptance Criteria

1. THE Memory_System SHALL restore the Provenance_Gate validation before allowing any write operation
2. WHEN a write operation attempts to modify data with a Taint_Label, THE Provenance_Gate SHALL verify the caller has authority to write that label
3. THE Memory_System SHALL use INSERT OR FAIL instead of INSERT OR REPLACE to prevent silent overwrites of existing entries
4. WHEN encrypting memory entries with AES-GCM, THE Memory_System SHALL include session_id, encryption_key_id, and Taint_Label as AAD
5. THE Memory_System SHALL store Taint_Label only in the AAD field, not in plaintext database columns
6. WHEN decrypting memory entries, THE Memory_System SHALL verify the AAD matches the expected session_id, encryption_key_id, and Taint_Label
7. IF AAD verification fails during decryption, THEN THE Memory_System SHALL reject the entry and log a security violation
8. THE Memory_System SHALL prevent any operation that attempts to change TOOL_TAINTED to USER_TEXT or swap ciphertexts between entries
9. FOR ALL write operations, enforcing provenance rules SHALL prevent unauthorized taint label changes (property: no relabeling attack succeeds)

### Requirement 3: Comprehensive SSRF Prevention

**User Story:** As a security engineer, I want all private and internal IP address spaces blocked, so that attackers cannot use the system to access internal services or cloud metadata endpoints.

#### Acceptance Criteria

1. THE SSRF_Validator SHALL block IPv6-mapped IPv4 loopback addresses including ::ffff:127.0.0.1
2. THE SSRF_Validator SHALL block IPv6-mapped IPv4 link-local addresses including ::ffff:169.254.169.254
3. THE SSRF_Validator SHALL block the unspecified address 0.0.0.0 and its IPv6 equivalent ::
4. THE SSRF_Validator SHALL block the carrier-grade NAT range 100.64.0.0/10
5. WHEN validating a hostname, THE SSRF_Validator SHALL resolve the DNS immediately before connection and re-verify the resolved IP addresses to prevent DNS rebinding attacks
6. THE SSRF_Validator SHALL block connections to ports outside an allowlist of safe ports (80, 443)
7. THE SSRF_Validator SHALL enforce a URL allowlist for external requests, rejecting any URL not explicitly permitted
8. THE SSRF_Validator SHALL perform validation at both DNS resolution time and connection establishment time
9. FOR ALL blocked IP ranges and attack patterns, the validator SHALL prevent SSRF attempts (property: no internal service access via URL manipulation)

### Requirement 4: Egress Filter Precision

**User Story:** As a user sharing contact information intentionally, I want legitimate data to pass through, so that only truly sensitive leaks are blocked without breaking normal conversations.

#### Acceptance Criteria

1. WHEN a phone number is followed by sentence-ending punctuation, THE Egress_Filter SHALL allow the punctuation and not block the entire message (e.g., "555-123-4567." is valid)
2. THE Egress_Filter SHALL allow digit sequences of 7 or more characters that represent consumer account numbers, order IDs, or other non-sensitive numerical identifiers
3. WHEN email addresses appear in tool result outputs that the user requested, THE Egress_Filter SHALL allow those email addresses to be included in the response
4. WHEN sensitive data is detected in a response, THE Egress_Filter SHALL redact only the sensitive portion instead of blocking the entire reply
5. THE Egress_Filter SHALL scan entire URLs for tainted data, including the path, encoded characters, and all components (not only query parameters)
6. WHEN tainted data appears in any part of a URL, THE Egress_Filter SHALL redact or block that URL
7. THE Egress_Filter SHALL provide clear redaction markers (e.g., "[REDACTED]") to indicate where content was removed
8. FOR ALL legitimate use cases (phone numbers with punctuation, account numbers, requested emails), the filter SHALL allow the content while blocking actual leaks (property: false positive rate < 5%)

### Requirement 5: Audit Chain Integrity

**User Story:** As a compliance officer, I want tamper-proof audit logs, so that I can detect any unauthorized modifications or deletions in the event history.

#### Acceptance Criteria

1. WHEN computing the audit chain hash, THE Audit_Chain SHALL include timestamp, event_type, session_id, and data_blob in the hash calculation
2. WHEN verifying the audit chain, THE Audit_Chain SHALL recompute hashes for all fields (not only data_blob) and compare against stored hashes
3. THE Audit_Chain SHALL detect deletion of events from the end of the chain by verifying the chain continues to the most recent expected event
4. WHEN logging tool invocations, THE Audit_Chain SHALL redact sensitive arguments (such as email bodies) before writing to the log
5. THE Audit_Chain SHALL use connection pooling or ensure connections are properly closed on all code paths, including early returns
6. WHEN an audit log verification fails, THE Audit_Chain SHALL raise a security alert with details of the detected tampering
7. THE Audit_Chain SHALL prevent connection leaks by using context managers or try-finally blocks for all database operations
8. FOR ALL audit log modifications or deletions, the integrity check SHALL detect tampering (property: no undetected log manipulation)

### Requirement 6: Friction Calculation Accuracy

**User Story:** As a user at different tiers, I want friction delays calculated correctly, so that security controls apply fairly and error messages match actual validation logic.

#### Acceptance Criteria

1. THE Friction_System SHALL compute friction multiplier using floating-point arithmetic (tier × 1.5) before applying to base delay
2. WHEN a user at tier 1 performs a sensitive action, THE Friction_System SHALL apply a friction multiplier of 1.5 (not 1.0)
3. WHEN a user at tier 2 performs a sensitive action, THE Friction_System SHALL apply a friction multiplier of 3.0 (not integer truncation to 3)
4. WHEN a user at tier 3 performs a sensitive action, THE Friction_System SHALL apply a friction multiplier of 4.5 (not integer truncation to 4)
5. THE Friction_System SHALL accept friction multipliers ≥ 0 (including 0.75 for expert users)
6. WHEN validating friction input, THE Friction_System SHALL reject values < 0 and display error message "Friction multiplier must be ≥ 0"
7. THE Friction_System SHALL ensure error messages match the actual validation logic (not claiming "< 0 invalid" while also rejecting valid ranges)
8. FOR ALL tier levels, the calculated delay SHALL equal base_delay × (tier × 1.5) with no integer truncation (property: friction_delay(tier) = base_delay × tier × 1.5)

### Requirement 7: Tool-Derived Origin Enforcement

**User Story:** As a security engineer, I want autonomous tool actions blocked, so that the system cannot perform actions without explicit user requests.

#### Acceptance Criteria

1. WHEN a tool invocation has Origin.TOOL_DERIVED, THE Memory_System SHALL pass the TOOL_DERIVED origin value to the authorization check
2. WHEN an action is attempted with Origin.TOOL_DERIVED and no corresponding user request exists, THE Memory_System SHALL block the action
3. THE Memory_System SHALL log all blocked TOOL_DERIVED actions for security review
4. WHEN a tool generates data that leads to another tool call, THE Memory_System SHALL tag the second call with Origin.TOOL_DERIVED
5. THE Memory_System SHALL ensure Origin.TOOL_DERIVED code paths are reachable by using them in autonomous tool chain scenarios
6. THE Memory_System SHALL provide unit tests that verify TOOL_DERIVED blocking logic is executed
7. FOR ALL tool invocations without user requests, the system SHALL block autonomous actions (property: no tool chains execute without user approval)

### Requirement 8: Voice API Tamil Parser and Pretty Printer

**User Story:** As a developer, I want to parse and format Tamil language configuration, so that language settings can be reliably loaded and saved.

#### Acceptance Criteria

1. WHEN a valid Tamil language configuration is provided, THE Voice_Config_Parser SHALL parse it into a Language_Config object
2. WHEN an invalid Tamil language configuration is provided, THE Voice_Config_Parser SHALL return a descriptive error message
3. THE Language_Config_Pretty_Printer SHALL format Language_Config objects back into valid configuration format
4. FOR ALL valid Language_Config objects, parsing then pretty-printing then parsing SHALL produce an equivalent object (round-trip property)

### Requirement 9: Memory Encryption Parser and Serializer

**User Story:** As a developer, I want to serialize and deserialize encrypted memory entries, so that AAD and ciphertext are correctly formatted for AES-GCM.

#### Acceptance Criteria

1. WHEN a Memory_Entry with AAD is provided, THE Memory_Serializer SHALL serialize it into a format containing ciphertext, AAD, nonce, and tag
2. WHEN a serialized encrypted memory entry is provided, THE Memory_Parser SHALL parse it into a Memory_Entry object with AAD fields
3. THE Memory_Serializer SHALL format Memory_Entry objects into valid encrypted storage format
4. FOR ALL valid Memory_Entry objects, serializing then parsing then serializing SHALL produce equivalent output (round-trip property)

### Requirement 10: SSRF Validator URL Parser

**User Story:** As a developer, I want to parse URLs completely, so that the SSRF validator checks all components including path and encoded segments.

#### Acceptance Criteria

1. WHEN a URL with tainted path segments is provided, THE URL_Parser SHALL extract and identify the tainted path component
2. WHEN a URL with encoded characters is provided, THE URL_Parser SHALL decode and extract all components for validation
3. THE URL_Parser SHALL parse scheme, authority, path, query, and fragment components separately
4. FOR ALL valid URLs, the parser SHALL extract all components for security validation (property: no component escapes scanning)

### Requirement 11: Audit Chain Event Parser

**User Story:** As a developer, I want to parse audit events completely, so that timestamp, event_type, and session_id are included in integrity checks.

#### Acceptance Criteria

1. WHEN an audit log entry is provided, THE Audit_Event_Parser SHALL parse timestamp, event_type, session_id, and data_blob
2. WHEN audit events are serialized, THE Audit_Event_Serializer SHALL include all fields required for chain verification
3. THE Audit_Event_Serializer SHALL format audit events into the storage format
4. FOR ALL valid audit events, parsing then serializing then parsing SHALL produce equivalent objects (round-trip property)
