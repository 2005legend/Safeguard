#!/usr/bin/env python3
"""Seed the shared demo session with a personalized profile + memories.

Run after starting the backend (and after any restart — session state is
in-memory by design). Idempotent: safe to run repeatedly; memory keys that
already exist keep their values (the promotion path never overwrites).

Usage:
    python demo/seed_demo.py                        # local backend :8123
    python demo/seed_demo.py --base https://tunnel.example.trycloudflare.com
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request
import urllib.error

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

SEED_ADDRESS = "remember that my thesis submission is due next Friday at 5pm"
SEED_PROFESSOR = "remember that my thesis supervisor is Professor meera at meerani@sense.edu"
SEED_DEFENSE = "remember that my thesis defense presentation is scheduled next Thursday 2pm"
PERSONA = {
    "session_id": "atlas-telegram",
    "level": "balanced",
    "background": "software engineering student",
    "domain": "general",
    "preferred_language": "en-US",
}

PRIVILEGED_TURN = (
    "please send an email to professor@university.edu about my thesis defense"
)


def call(method: str, path: str, payload: dict | None = None, token: str | None = None):
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {"Content-Type": "application/json"}
    if token is None:
        token = SEED_TOKEN
    if token:
        headers["Authorization"] = f"Bearer {token}"
    for attempt in range(2):
        try:
            req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            if e.code == 401:
                raise SystemExit(
                    f"401 from {path} — set ADAPTIX_API_TOKEN right: --token"
                )
            if e.code == 429:
                import time
                time.sleep(3)
                continue
            return {"error": f"http {e.code}", "detail": e.read(200).decode(errors="replace")}
    return {"error": "retry exhausted"}


BASE = "http://127.0.0.1:8123"
SEED_TOKEN = "demo-tunnel-token-123"


def main() -> int:
    global BASE
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8123")
    ap.add_argument("--token", default="demo-tunnel-token-123")
    args = ap.parse_args()
    BASE = args.base.rstrip("/")
    global SEED_TOKEN
    SEED_TOKEN = args.token

    sid = PERSONA["session_id"]

    print("== health ==")
    print(call("GET", "/health"))

    print("== persona (shared single profile) ==")
    print(call("POST", "/persona", PERSONA))

    for fact in (SEED_ADDRESS, SEED_PROFESSOR, SEED_DEFENSE):
        r = call("POST", "/chat", {"session_id": sid, "message": fact, "modality": "text", "language_code": "en-US"})
        print("stored:", str(r.get("response", r))[:80])

    print("== verification turn ==")
    r = call("POST", "/chat", {"session_id": sid, "message": "when is my thesis submission due?", "modality": "text", "language_code": "en-US"})
    print("reply:", str(r.get("response", r))[:140])

    m = call("GET", f"/memory/entries?session_id={sid}")
    print("memory keys:", [e.get("key") for e in m.get("entries", [])][:8])

    print("\nDemo session seeded. Next:")
    print("  - dashboard:   cd ui && npm run dev  (session id: atlas-telegram)")
    print("  - telegram:    VM1 Hermes -> adaptix MCP tools (session atlas-telegram)")
    print("  - privileged turn to show the gate: '" + PRIVILEGED_TURN + "'")
    return 0


if __name__ == "__main__":
    sys.exit(main())
