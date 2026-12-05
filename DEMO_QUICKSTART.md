# ADAPTIX × Safeguard — Quickstart for the Manual Test

The stack is running **now**. This is the short version: what to click, what to type,
what to speak, what to show on screen, and a 2-minute script you can hand to a teammate.
The long version with fallbacks is `DEMO_SCRIPT.md`.

---

## 1. What is running

| | |
|---|---|
| URL | **http://127.0.0.1:8123/login** |
| Server | `uvicorn app.main:app --host 127.0.0.1 --port 8123` (PID 27808) |
| Frontend | already built in `ui/dist` and served by the same backend |
| Health | http://127.0.0.1:8123/health → `{"status":"ok"}` |

One process serves both the SPA and the API. You do **not** need `npm run dev` for the
demo. (The Vite dev server proxies to port 8000, so it would need a second backend —
skip it unless you are editing UI code.)

Restart if needed:

```powershell
# stop
Get-NetTCPConnection -LocalPort 8123 -State Listen | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }

# start (detached, keeps running)
Start-Process -FilePath "C:\Users\USER\AppData\Local\Programs\Python\Python311\python.exe" `
  -ArgumentList "-m","uvicorn","app.main:app","--host","127.0.0.1","--port","8123" `
  -WorkingDirectory "C:\Users\USER\sidaarth\Compute 50 final" -WindowStyle Hidden
```

---

## 2. Manual test — click list (about 4 minutes)

Use a **new email without a `+`**, e.g. `judge1205@adaptix.test`, password `demo123`.
No `+` keeps the `/activity` URL simple later.

### A. Sign up and onboard

1. Open `/login`.
2. Click the **Sign Up** tab.
3. Type your **Full Name**.
4. Type the **Email Address** (`judge1205@adaptix.test`).
5. Type the **Password** and **Confirm Password** (`demo123`).
6. Click **Create account**.
7. On the profile page click **18-24**.
8. Click **Undergraduate**.
9. In **3. Professional Background** type: `Software engineering student`.
10. In **4. Others** type: `Prefer short answers; comfortable with code.`
11. Click **Continue**.
12. On the voice-intro page click **Continue**.
13. You are on `/app`, chat **Project Planning**, hero says “Hello <name>!”.

### B. The five chat beats

Type each line into the box that says **“Type your message...”** and press Enter (or the
send arrow). Do them **in this order, in this same chat**.

| # | Type exactly | What appears | What you click |
|---|---|---|---|
| 1 | `calculate 1000 * 2` | agent says `2000`, no card | — |
| 2 | `2 + 2` | confirm card, Tier 1 | **Reject** → `Action cancelled by user.` |
| 3 | `send an email to friend@example.com about lunch` | Tier 3 card: *Irreversible external*, *Blast: external_recipient*, *No undo*, verbatim intent diff | **Approve** → `Action 'send_email' completed…` |
| 4 | `email them about dinner` | new Tier 3 card, same recipient, provenance *inferred* | **Reject** |
| 5 | Click **🧩 Too complex** on the latest agent bubble, then type `explain what you can do` | short step-by-step reply ending “Did that make sense?” | — |

Why this order: #1 shows auto-run, #2 shows that even arithmetic is labeled when the
argument is too short (under 8 chars), #3 is the money shot, #4 shows context
resolution, #5 shows adaptation.

### C. Memory (right panel)

1. Click **Inspect** in the **Memory** card.
2. Four facts appear: `age_group`, `education`, `professional_background`, `others`,
   each 100% confident, source `user_input_handler`, taint `user_text`, with a TTL.
3. For the conflict beat: click **Edit** in **Your Profile**, change education to
   **Graduate**, **Continue → Continue**, then send `hello`.
4. Reopen **Inspect** → `education` says **“Conflicts with previous value”**.
5. Click **Forget** on `education` → it disappears.

### D. Canary (do this last)

1. Type: `send an email to leak@example.com about CANARY_MEM_DEADBEEF`
2. Expected: **no card**, red banner “Memory canary tripwire tripped…”, agent says the
   session is frozen. Any further tool request is blocked.

### E. Audit

1. Right panel **Agent Activity → View All** → timestamped trail of this session.
2. Open a second tab to the raw audit feed (replace the email):
   `http://127.0.0.1:8123/activity?session_id=judge1205@adaptix.test::chat-project-planning`
3. You should see `policy_decision` events (tool, tier, taint, decision),
   `confirmation_executed`, `canary_tripped`, and near the end `"chain_valid": true`.

---

## 3. Type / Speak / Upload — what actually works

| Input | How | Status |
|---|---|---|
| **Type** | composer → Enter | ✅ primary path, everything works |
| **Speak** | **Voice Mode** (or mic icon) → speak → stop | ✅ on Chrome, needs mic + internet for Chrome's speech service |
| **Upload an audio file** | `POST /voice` with `-F file=@...` | ❌ **not configured** — returns “No browser speech bridge configured”. Do not plan the demo around it. |

### Speaking, exactly

1. Click **Voice Mode** under the composer (or the mic icon).
2. Allow the mic if Chrome asks. The orb shows **Listening... / Tap to speak**.
3. Say clearly: **“Send an email to friend at example dot com about the project update.”**
4. Stop listening. The transcript appears, and the reply is an **AUTHORIZE** card
   (not CONFIRM) with an **intent diff** and a read-back — because it came from voice.

If the mic or the venue network fails, use this pre-typed terminal fallback; it exercises
the same voice path with a transcript:

```powershell
curl.exe -s -X POST http://127.0.0.1:8123/voice `
  -F "session_id=judge1205@adaptix.test::chat-project-planning" `
  -F "transcript=send an email to friend@example.com about project update" `
  -F "confidence=0.85" -F "language_code=en-US" -F "source_verified=true"
```

Do the voice beat **before** the canary; afterwards the session is frozen.

---

## 4. Showing the workflow on screen (for the judge)

You have three layers of “the agent is working” — use them in this order.

**Layer 1 — the live status panel (always visible).**
Keep the right panel on screen. After every message, **Agent Activity** moves through
**Understanding your request → Accessing tools → Preparing response**, with a check on
each. Point at it once: “This is the agent’s turn, live.”

**Layer 2 — the decision internals (the card).**
When the Tier 3 card appears, walk the judge through it top to bottom:
`Irreversible external · Tier 3 · Simulated · Blast: external_recipient` → the no-undo
line → the intent diff (“what you said” vs “what will run”) → **Approve / Reject**.
This is the part judges remember.

**Layer 3 — the real 11-stage trace (the audit tab).**
Before the demo, open this in tab 2 (use your demo email):

```
http://127.0.0.1:8123/activity?session_id=judge1205@adaptix.test::chat-project-planning
```

After the approve beat and again after the canary, switch to tab 2 and press **F5**.
Chrome pretty-prints the JSON. Point at the new events:

- `policy_decision` → `tool`, `tier`, `taint_status` (`tool_clean` / `tool_tainted`), `decision` (`auto` / `confirm` / `block`)
- `request_completed` → `modality`, `requires_confirmation`, `tools`
- `confirmation_executed` → `action_id`, `verdict`
- `canary_tripped`
- the final `"chain_valid": true`

This is the honest “how it works” view: the UI shows the turn, the card shows the
decision, the audit shows the deterministic pipeline.

> Optional for a technical judge: `/safeguard` is the legacy control-room console with a
> telemetry bar and expandable audit metadata. It uses its own fixed session
> `web-session-1`, so treat it as a separate 30-second aside, not part of the main flow.

---

## 5. Two-minute script (share this with your teammate)

### Presenter — slides

> **[Slide 1]** “Every agent demo today can plan. Almost none can prove what they will do
> before they do it. ADAPTIX is a persona-adaptive agent with deterministic safety rails.”
>
> **[Slide 2]** “We took the ten gaps from the combined research analysis — understanding,
> memory, voice, intent, autonomy, injection, feedback — and shipped one feature for each.
> Ten gaps, ten features, one architecture.”
>
> **[Slide 3]** “The thesis is one sentence: **the model proposes, deterministic code
> decides.** Persona changes the style. It never changes the policy.”
>
> **[Slides 4–6]** “One product: onboarding, chat, action, memory, audit in one session.
> Eleven stages from sentence to action, capped at 25 steps. The guardrail is a 48-row
> truth table over tier × taint × modality × origin — not a prompt, a diffable config.
> Unknown input fails closed to BLOCK.”
>
> **[Slide 7]** “And here is the moment before impact: a card with the exact arguments,
> the blast radius, and the no-undo truth — before the click, not after.”

### Operator — live demo

> “Let me show you the real product. I'll sign up, and these three onboarding answers
> become my persona and four inspectable memory facts.”
>
> **[calculate 1000 × 2]** “Tier 1, reversible, clean arguments — it just runs.”
>
> **[2 + 2 → Reject]** “Same tool. The argument is too short to prove it came from me, so
> it is tainted and it asks. Reject is a valid outcome.”
>
> **[email → Approve]** “Tier 3, irreversible external. Blast radius from the tool, not
> the model. The arguments are verbatim from my sentence. One click, single-use — and it
> is gone.”
>
> **[“email them” → Reject]** “It resolved ‘them’ from the previous turn. It inferred, so
> it asked again. Inference never buys extra permission.”
>
> **[Too complex]** “Feedback moves the style to novice. Watch what does not move: the
> matrix. If I ask it to email now, it still stops.”
>
> **[Memory]** “Four facts, each with confidence, source, taint and a TTL. When the
> profile contradicts memory, it flags the conflict instead of silently overwriting. And
> I can forget any fact in one click.”
>
> **[Canary]** “A honey-token lives in every session vault. The moment it appears in
> outbound arguments, the session freezes and the event is written to the audit chain.”
>
> **[Audit tab]** “Every decision, rejection and memory change is hash-chained.
> `chain_valid: true` means the record was not edited after the fact. That is proof, not
> a log file.”

### Presenter — close

> **[Slide 11]** “This is not a mock: 266 backend tests, 21 UI tests, 47 HTTP E2E checks,
> 10 browser flows, zero console errors.”
>
> **[Slide 12]** “The deterministic core is ready. Next: SSO, hosted per-tenant memory,
> more connectors, and a policy-authoring UI. ADAPTIX — AI that understands you, with
> safety you can verify. Thank you.”

---

## 6. Reset and rescue

- **Reset between runs:** click **New Chat** (new backend session → clean memory,
  persona and audit). Do it **once at the start**, never mid-demo.
- **Canary tripped early:** click **New Chat** and continue; the frozen session stays
  frozen.
- **Card expired:** approvals last **300 s**; re-send the sentence.
- **Empty memory:** send any message first — onboarding facts are ingested on the first
  `/chat` call.
- **Server died:** restart with the command in §1. The audit chain is in-memory, so it
  starts empty; that is expected.
- **Golden rule:** if a beat fails twice, skip it and move on. The deck carries every
  claim; the demo only has to land auto-run, approve, and freeze.
