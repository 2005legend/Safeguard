"""Hermes MCP tools for routing Telegram (and CLI) requests through the ADAPTIX
Safeguard pipeline running on a local machine or tunnel.

Env (set in the Hermes MCP config on VM 1, same style as the DSH server):
  ADAPTIX_URL            e.g. https://<your-tunnel>.trycloudflare.com  (no trailing slash)
  ADAPTIX_API_TOKEN      optional bearer token; set the same var on the ADAPTIX backend
  ADAPTIX_DEFAULT_SESSION  default session id (default: atlas-telegram)

Every privileged action still goes through ADAPTIX's Tier matrix, AUTHORIZE
gate, canary tripwire and HMAC audit chain — Hermes never executes tools
directly; it only relays the decision text ADAPTIX returns.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from mcp.server.fastmcp import FastMCP

ADAPTIX_URL = os.environ.get("ADAPTIX_URL", "http://127.0.0.1:8123").rstrip("/")
TOKEN = os.environ.get("ADAPTIX_API_TOKEN", "")
DEFAULT_SESSION = os.environ.get("ADAPTIX_DEFAULT_SESSION", "atlas-telegram")

mcp = FastMCP("adaptix")


def _call(method: str, path: str, payload: dict | None = None) -> dict:
    url = f"{ADAPTIX_URL}{path}"
    data = None
    headers = {"Accept": "application/json", "x-origin": "telegram"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            return json.loads(res.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")[:300]
        return {"error": f"HTTP {exc.code}", "detail": body}
    except Exception as exc:  # noqa: BLE001
        return {"error": "connection_failed", "detail": str(exc)[:300]}


def _fmt(result: dict) -> str:
    if result.get("error"):
        return f"ADAPTIX error: {result['error']} — {result.get('detail', '')}"
    lines = [str(result.get("response") or result.get("status") or result)]
    if result.get("requires_confirmation"):
        lines.append(
            f"[AUTHORIZE GATE] {result.get('decision_type', 'confirm')} — "
            f"action_id={result.get('confirmation_id')}. The user must approve via "
            "adaptix_confirm before this runs."
        )
    if result.get("frozen") or result.get("canary_tripped"):
        lines.append("[BLOCKED] Memory canary tripped; session is frozen.")
    return "\n".join(lines)


@mcp.tool()
def adaptix_chat(message: str, session_id: str = "") -> str:
    """Send a chat message through the ADAPTIX Safeguard pipeline and return its
    reply plus the authorization decision (auto / confirm / block)."""
    sid = session_id or DEFAULT_SESSION
    return _fmt(
        _call("POST", "/chat", {"session_id": sid, "message": message,
                                "modality": "text", "language_code": "en-US"})
    )


@mcp.tool()
def adaptix_voice(transcript: str, session_id: str = "") -> str:
    """Send a spoken request (browser/voice transcript) through ADAPTIX with the
    stricter voice path: readback + intent diff + AUTHORIZE gate."""
    sid = session_id or DEFAULT_SESSION
    url = f"{ADAPTIX_URL}/voice"
    fields = {
        "session_id": sid,
        "transcript": transcript,
        "confidence": "0.85",
        "language_code": "en-US",
        "source_verified": "true",
    }
    boundary = "adaptixmcp"
    body = "".join(f"--{boundary}\r\nContent-Disposition: form-data; "
                   f"name=\"{k}\"\r\n\r\n{v}\r\n" for k, v in fields.items())
    body += f"--{boundary}--\r\n"
    headers = {
        "Content-Type": f"multipart/form-data; boundary={boundary}",
        **({"Authorization": f"Bearer {TOKEN}"} if TOKEN else {}),
    }
    req = urllib.request.Request(url, data=body.encode("utf-8"),
                                 headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            return _fmt(json.loads(res.read().decode("utf-8")))
    except Exception as exc:  # noqa: BLE001
        return f"ADAPTIX error: {str(exc)[:300]}"


@mcp.tool()
def adaptix_confirm(
    action_id: str,
    decision: str,
    session_id: str = "",
    auth_phrase: str = "",
) -> str:
    """Approve or reject a pending ADAPTIX action. decision is 'approve' or
    'reject'; voice-originated AUTHORIZE actions also need auth_phrase 'confirm'."""
    sid = session_id or DEFAULT_SESSION
    return _fmt(
        _call("POST", "/confirm", {
            "session_id": sid,
            "confirmation_id": action_id,
            "effective_action_id": action_id,
            "decision": decision,
            "auth_phrase": auth_phrase or None,
        })
    )


@mcp.tool()
def adaptix_memory(session_id: str = "") -> str:
    """List the ADAPTIX memory facts (with confidence, source, taint, TTL) for a session."""
    sid = session_id or DEFAULT_SESSION
    data = _call("GET", f"/memory/entries?session_id={sid}")
    if data.get("error"):
        return _fmt(data)
    return json.dumps(data, indent=2)[:4000]


@mcp.tool()
def adaptix_status(session_id: str = "") -> str:
    """Health + audit-chain integrity check for the ADAPTIX backend."""
    sid = session_id or DEFAULT_SESSION
    health = _call("GET", "/health")
    audit = _call("GET", f"/activity?session_id={sid}")
    return json.dumps({
        "health": health,
        "chain_valid": audit.get("chain_valid"),
        "audit_events": len(audit.get("events", [])),
    }, indent=2)


if __name__ == "__main__":
    mcp.run()
