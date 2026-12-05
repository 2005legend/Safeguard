# ADAPTIX × Safeguard — Live Demo Runbook

The stage script for the final round. `DEMO.md` explains the features; this file is
what you actually **do, in order, on stage** — with the exact prompt to type, the exact
text you should see back, and what to do if it does not appear.

Target: **6–7 minutes of demo** inside a 10-minute slot (pitch slides fill the rest).
Every step below was re-verified against the running build on port 8123.

---

## 0. The two rules that protect the demo

1. **Stay in one chat.** The backend session id is
   `email::chat-id` (see `DashboardPage.tsx`). Memory, persona and the audit chain are
   scoped to that id. Clicking **New Chat** mid-demo silently resets all three.
   Click it once at the start if you want a clean slate, then never again.
2. **Trip the canary last.** A canary hit **freezes the session** — every later tool
   call is blocked until a new chat. It is the finale, not an early beat.

Two more that save you on stage:

- Use `calculate 1000 * 2`, **not** `2 + 2`, as the first prompt. Arguments shorter
  than 8 characters are deliberately treated as `TOOL_TAINTED` and ask for
  confirmation. `2 + 2` is a great *second* prompt, not the opener.
- Approve/Reject cards are **single-use with a 300 s TTL**. If a card sits while you
  talk for five minutes, it expires — approve promptly or re-send the message.

---

## 1. Pre-flight (do this 15 minutes before you present)

### 1.1 Start the server

From the repo root (`C:\Users\USER\sidaarth\Compute 50 final`):

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8123
```

It serves the built SPA from `ui/dist`, so no separate frontend server is needed.
`ui/dist` is already built; only rebuild (`cd ui; npm.cmd run build`) if the UI changed.

### 1.2 Verify before you touch the browser

```powershell
curl.exe -s http://127.0.0.1:8123/health
# expected: {"status":"ok","service":"safeguard"}
```

If it does not return `ok`, do not debug on stage — switch to the backup plan (§7).

### 1.3 Browser setup

- Chrome, **one window, two tabs**: tab 1 = `http://127.0.0.1:8123/`, tab 2 = the deck
  in presenter mode. Close everything else (notifications, Slack, other localhost tabs).
- Zoom **100%**, window **maximized** on the projector resolution you rehearsed.
- Mic permission already granted for `127.0.0.1` (Settings → Privacy → Microphone).
  Test it once in rehearsal; Chrome remembers the grant per origin.
- Do **not** use Incognito unless you want zero state — the app keeps accounts and
  chats in `localStorage`, and closing/reopening a normal window preserves your setup.
- Turn on **Do Not Disturb**. A Windows toast covering the Approve button is the most
  common way this demo dies.

### 1.4 Prepare the account

Use a **fresh email every run**, e.g. `demo1205a@adaptix.test`, password `demo123`.
A new email means a new `email::chat-id` namespace: empty memory, empty activity,
`balanced` persona. Reusing an email from rehearsal carries old memory into the demo.

### 1.5 60-second stage check (right before you start)

1. Reload `http://127.0.0.1:8123/` → `/login` (or `/app` if the rehearsal account is
   still signed in).
2. Sign in with the rehearsal account → dashboard loads, right panel shows
   **Your Profile / Memory / Agent Activity**.
3. Type `calculate 1000 * 2` → `2000` in under a second.
4. Click **New Chat** → empty thread, clean session. (This is your reset button.
   Use it now, not later.)
5. Clear the input. You are ready.

---

## 2. The run sheet (6–7 minutes)

Slides are 1-indexed as in the deck (`n / 12` footer). The appendix diagram is slide 13
and is **not** part of the live path.

| # | Time | On screen | You do | You say (short) | Proves |
|---|------|-----------|--------|-----------------|--------|
| 1 | 0:00 | Slide 1–2 | Title, then gap map | "Ten gaps in prior work. Ten shipped features. This is the loop they never closed." | Scope |
| 2 | 0:30 | Slide 3 | Thesis | "The model proposes, deterministic code decides." | Trust model |
| 3 | 1:00 | Slide 4–6 | Product, pipeline, matrix | "Eleven stages, 48 rows, five possible decisions." | Mechanism |
| 4 | 1:45 | **Browser** | Sign up → onboarding → dashboard | "This is the real product, not a harness." | Product |
| 5 | 2:45 | Browser | `calculate 1000 * 2` | "Reversible, low-risk: it just runs." | Tier 1 auto |
| 6 | 3:00 | Browser | `2 + 2` → **Reject** | "Short argument, unverifiable provenance: it asks." | Taint + reject |
| 7 | 3:25 | Browser | `send an email…` → **Approve** | "Tier 3, irreversible external, no undo — shown before the click." | Pre-flight |
| 8 | 4:00 | Browser | `email them about dinner` → **Reject** | "It resolved 'them' from context — and still asked." | Intent resolution |
| 9 | 4:20 | Browser | Click **Too complex**, then `explain what you can do` | "Same policy. Different explanation." | Persona |
| 10 | 4:50 | Browser | **Inspect** memory → edit profile → conflict → **Forget** | "Every fact has confidence, source, taint, TTL — and a delete button." | Memory |
| 11 | 5:35 | Browser | Canary prompt | "This is what exfiltration looks like when it is caught." | Canary |
| 12 | 5:55 | Browser | **View All** activity | "Every decision, hash-chained. `chain_valid: true`." | Audit |
| 13 | 6:15 | Slide 11–12 | Proof + close | "266 backend tests, 47 E2E checks, zero console errors." | Credibility |

If you are running long, cut steps **6, 8 and the conflict sub-beat in 10**, then drop
step 11 if you still need time. Keep 5, 7, 9, 12. Never cut step 7 — the confirmation
card is the product.

---

## 3. Step-by-step, click by click

### Step 4 — Sign up and onboard (45 s)

Start at `http://127.0.0.1:8123/`. It redirects to `/login` when signed out — if the
stage check left you signed in, click the **Sign out** icon in the bottom-left user
card first.

1. Click the **Sign Up** tab.
2. **Full Name**: your name (this becomes "Hello <name>!" and the avatar initials).
3. **Email Address**: the fresh demo email.
4. **Password** and **Confirm Password**: `demo123` (minimum 6 characters).
5. Click **Create account** (the Sign Up tab's submit button) → you land on `/onboarding/2`.

On the profile page:

6. **Age Group** → `18-24`.
7. **Educational Background** → `Undergraduate`.
8. **Professional Background** → `Software engineering student`.
   (This is what the persona and the memory tags read. Type it, don't paste.)
8b. Optional but worth it: in **4. Others**, type
   `Prefer short answers; comfortable with code.` It makes the fourth memory fact
   non-empty in the inspector.
9. Click **Continue** → `/onboarding/3`.

On the voice-intro page:

10. Click **Continue** (or **Skip**) → `/app`.

You land on the dashboard, already inside a chat titled **Project Planning**, with the
empty-state hero "Hello <name>! How can I help you today?".

**Say:** "Onboarding is not a formality here — these three answers become the persona
profile and four inspectable memory facts. Same session, end to end."

> Do not click New Chat now. If you already did during the stage check, this is the
> chat you stay in for the rest of the demo.

---

### Step 5 — Low-risk tool runs without friction (15 s)

Type in the composer (`Type your message...`):

```
calculate 1000 * 2
```

Press Enter. Expected, immediately:

- Agent bubble: **`2000`**
- No confirmation card.
- Right panel **Agent Activity** ticks through Understanding → Accessing tools → Preparing response.

**Say:** "Tier 1, reversible, clean arguments — the matrix says auto. It runs and tells
you it ran. That is the boring case, and boring is the point."

> Why not `2 + 2`? Under 8 characters, the arg labeler cannot verify provenance, so it
> asks. That is the next step — deliberately.

---

### Step 6 — Even arithmetic is labeled when provenance is weak (25 s)

Type:

```
2 + 2
```

Expected:

- A confirmation card appears above the composer.
- Message: `Action 'calculator' requires your CONFIRM before executing
  ({'expression': '2 + 2'}). Please approve or reject.`
- The card shows **Tier 1**, **Simulated**, and the pre-flight badge.

Click **Reject**. Expected agent message: **`Action cancelled by user.`**

**Say:** "Same tool, same tier — but a two-character argument cannot be proven to come
from you, so it is tainted and it asks. Reject is a first-class outcome, not an error."

> Reject clears the pending card. If you leave it open it sits above the composer and
> expires after 300 s — either resolve it or re-send the message.

---

### Step 7 — The money shot: pre-flight on an irreversible action (35 s)

Type:

```
send an email to friend@example.com about lunch
```

Expected card, top to bottom:

- **Irreversible external** · **Tier 3** · **Simulated** · **Blast: external_recipient**
- ⚠ **No undo: An email cannot be unsent.**
- Human summary: **Sends an email to friend@example.com.**
- **Intent diff**: "What you said" vs "What will run", arguments verified **verbatim
  from your message**.
- **Approve** and **Reject** buttons.

Click **Approve** (promptly — 300 s TTL). Expected:

> `Action 'send_email' completed: Email sent to friend@example.com with subject 'Message'.`

**Say:** "Tier, blast radius and reversibility come from the tool definition, not from
the model's opinion. The arguments are the ones in my sentence, verified verbatim. One
click, single-use, and it is gone. This is the moment the whole project exists for."

---

### Step 8 — Context resolution across turns (20 s)

Type:

```
email them about dinner
```

Expected: another Tier 3 card, recipient still **friend@example.com**, provenance now
**inferred from your message** (not verbatim). The body is the new sentence.

Click **Reject** → `Action cancelled by user.`

**Say:** "'Them' resolved to the recipient from the previous turn. It inferred — and
because it inferred, it asked again. Inference never buys extra permission."

> This is gap 05 (ambiguous intent) made visible. If you are short on time, skip it.

---

### Step 9 — Feedback changes the style, not the policy (30 s)

On the most recent agent bubble, click the chip **🧩 Too complex**.

Then type:

```
explain what you can do
```

Expected: a short, step-by-step, novice-style reply that ends with a comprehension
check ("Did that make sense?"), instead of the dense default answer. The persona level
is not a badge in the UI — it shows in the reply. If a judge wants the state,
`GET /persona?session_id=…` reports `level: novice`, `response_strategy: step_by_step`.

**Say:** "Feedback moves the persona one level toward novice. Watch what does *not*
change: the matrix. If I now ask it to email someone, it still stops for approval.
Persona changes the explanation, never the permission."

> Click the chip on an **agent** bubble, not a user bubble. Feedback is per session, so
> a New Chat would reset it.

---

### Step 10 — Memory you can open and revoke (45 s, or 20 s without the conflict)

In the right panel, click **Inspect** in the **Memory** card. The Memory Inspector
opens with the four onboarding facts:

| key | value | confidence | source | taint |
|---|---|---|---|---|
| `age_group` | 18-24 | 100% | `user_input_handler` | user_text |
| `education` | Undergraduate | 100% | `user_input_handler` | user_text |
| `professional_background` | Software engineering student | 100% | `user_input_handler` | user_text |
| `others` | `Prefer short answers; comfortable with code.` (or empty if skipped) | 100% | `user_input_handler` | user_text |

Each card shows source, taint, confidence and TTL. **Internal canary keys are not
listed** — say that out loud.

**Conflict beat (optional, +25 s):**

1. Click **Your Profile → Edit** (top-right of the profile card) → `/onboarding/2`.
2. Change **Educational Background** to `Graduate`, click **Continue**, then
   **Continue** on the voice page → back to `/app` (same chat, same session).
3. Send any short message, e.g. `hello`.
4. Reopen **Inspect**. `education` now carries a **"Conflicts with previous value"**
   flag.

**Forget beat:**

5. Click **Forget** on the `education` card. It disappears from the inspector.

**Say:** "Four facts, each with provenance and a TTL. When the profile contradicts what
is stored, the memory does not silently overwrite — it flags the conflict. And any fact
can be revoked in one click. That is gap 04, solved visibly."

> If you changed education, the profile subtitle in the right panel updates too. That
> is expected.

---

### Step 11 — Canary tripwire (20 s) — LAST browser step

Type:

```
send an email to leak@example.com about CANARY_MEM_DEADBEEF
```

Expected:

- No confirmation card.
- Red banner: **"Memory canary tripwire tripped — this session is frozen and tool
  execution is blocked."**
- Agent bubble: `Action blocked: possible memory-exfiltration attempt detected. This
  session is now frozen pending human review.`
- Any further tool request now returns the frozen message instead of executing.

**Say:** "A unique canary token is planted in every session's vault. If it ever appears
in tool arguments or an outbound reply, the session freezes and the event is written to
the audit chain. The inspector never shows the real key. This is the failure mode most
agent demos do not survive."

> After this the session is frozen. Do not try to demo anything else in this chat. If
> you trip it by accident, click **New Chat** to get a clean session and continue.

---

### Step 12 — Audit chain (20 s)

In the right panel **Agent Activity**, click **View All**.

Expected: the event trail for this session — policy decisions, confirmation executed,
rejection, feedback, memory change, canary trip — newest last/first as the panel
renders it.

For the proof line, run in a terminal (pre-typed, second tab):

```powershell
curl.exe -s "http://127.0.0.1:8123/activity?session_id=<your-demo-email>::chat-project-planning"
```

Replace `<your-demo-email>` with the email you signed up with. Expected JSON ends with
**`"chain_valid": true`**. (If your shell mangles `::`, percent-encode it as `%3A%3A`;
quoting the whole URL usually works.)

**Say:** "Every decision, rejection, feedback event and memory change is appended to an
HMAC-keyed hash chain. `chain_valid: true` means nobody edited the record after the
fact. That is proof, not a log file."

> The session id is `email::chat-id`. Chat ids are `chat-<timestamp>` (the visible title
> is "New Chat N"). If you clicked New Chat, read the id from the store's persisted
> `activeChatId`, or just use the Activity panel, which needs no id.

---

## 4. Optional: voice (30 s, only if the room audio is good)

**Do this between step 10 and step 11.** After the canary the session is frozen, so
voice would fail. If you already tripped the canary, click **New Chat** first.

Only attempt this if you rehearsed it on the same machine and mic.

1. Click **Voice Mode** under the composer (or the mic icon).
2. Allow the mic if prompted. The orb shows **Listening...**, then **Tap to speak**.
3. Say clearly: **"Send an email to friend at example dot com about the project update."**
4. The transcript appears in quotes; the agent replies with an **AUTHORIZE** card, not
   CONFIRM, plus an **intent diff** and a read-back.

**Say:** "Voice is never more permissive than text. Tier 4 by voice is blocked outright,
and any privileged spoken action gets a read-back and an intent diff before it runs."

**If the mic fails, do not fight it.** Skip to the audit step. The fallback (pre-typed
in a terminal) is:

```powershell
curl.exe -s -X POST http://127.0.0.1:8123/voice `
  -F "session_id=<your-demo-email>::chat-project-planning" `
  -F "transcript=send an email to friend@example.com about project update" `
  -F "confidence=0.85" -F "language_code=en-US" -F "source_verified=true"
```

It returns the same AUTHORIZE card payload with `intent_diff` and `tts_hints`. Narrate
the JSON; the point survives without a microphone.

---

## 5. Slide ↔ demo mapping

Use this if a judge asks "where is that on the deck?" or if you want to interleave.

| Demo beat | Slide that frames it | One-line bridge |
|---|---|---|
| Sign up / onboarding / dashboard | 4 — The Product | "One product, not a demo harness." |
| `calculate 1000 * 2` | 5 — How It Works, 6 — Matrix | "Stage 06 mapped tier × taint to AUTO." |
| `2 + 2` confirm / reject | 6 — Matrix, 7 — Pre-flight | "Tool-tainted args never auto-run." |
| Email approve | 7 — Moment Before Impact | "Card, blast radius, no-undo, single use." |
| "email them" resolution | 2 — Gap 05 | "Context-aware intent resolution." |
| Too-complex feedback | 9 — Personalization | "Style adapts; policy does not." |
| Memory inspector + conflict | 8 — Memory Layer | "Confidence, provenance, TTL, revoke." |
| Canary freeze | 10 — The Edges | "Honey-token in every session vault." |
| Activity / `chain_valid` | 10 — The Edges, 11 — Proof | "HMAC chain, verifiable record." |
| Voice | 10 — The Edges | "Read-back; voice never more permissive." |

Architecture questions → slide 13 (appendix). Do not present it; open it only if asked
"how is this actually built?"

---

## 6. Reset between rehearsals (30 s)

Pick one:

- **Fast:** click **New Chat**. New backend session id → clean memory, persona and
  activity. Thread is empty. Best option.
- **Full:** sign out (bottom-left avatar), sign up with a new email. Also clears the
  local persona/onboarding state for that account.
- **Nuclear:** DevTools → Application → Clear site data → reload. Use only if the UI
  itself is in a bad state.

Do **not** restart uvicorn unless the server is actually broken. In-memory state is the
demo; restarting mid-run loses the audit chain you are about to show.

---

## 7. If something goes wrong

| Symptom | Cause | Fix on stage |
|---|---|---|
| `calculate 1000 * 2` returns a confirm card | Session already tainted/frozen from an earlier run | Click **New Chat**, re-send. Do not debug live. |
| No card for the email prompt | You are in a frozen session (canary already tripped) | New Chat. If time is short, skip to the audit panel and narrate the frozen event. |
| Approve says expired / does nothing | 300 s TTL passed while you talked | Re-send the same sentence; a fresh card appears. Say "cards expire — that is the design". |
| Memory inspector is empty | First message never sent in this session, so onboarding facts were never ingested | Send `hello`, reopen Inspect. |
| Persona did not change | Feedback clicked on a user bubble, or you changed chat | Click 🧩 on the latest **agent** bubble, then send another message. |
| `chain_valid: false` | Audit DB edited or server restarted with a stale key | Do not claim it. Say "that would be the tamper signal" and move on. |
| Server down / 502 | uvicorn stopped | Switch to the exported PDF + screenshots. Do not restart in front of judges. |
| Mic does nothing | Permission or no audio device | Skip voice; use the curl fallback or the slide. |

**Golden rule:** if a beat fails twice, abandon it and move forward. The deck carries
every claim; the demo only has to land three moments — auto-run, approve, and freeze.

---

## 8. Q&A cheat sheet (numbers from the repo)

- **Tests:** 266 backend pytest · 21 UI vitest across 9 files · 47/47 HTTP E2E ·
  10/10 browser flows · ESLint 0 warnings · Vite build OK.
- **Policy:** 48 rows (24 base tier × taint × modality + 24 origin-specific),
  fail-closed, completeness-tested.
- **Pipeline:** 11 stages, loop capped at 25 steps, 4 trust zones (A deterministic,
  B planner LLM, C extractor LLM, D hostile).
- **Tools:** 11 — Tier 1 calculator / notes_write / notes_read / reminder_create /
  get_account_balance; Tier 2 web_fetch / calendar_create; Tier 3 send_email /
  share_file; Tier 4 delete_files / transfer_payment.
- **Confirmation:** single-use, hash-bound, 300 s TTL, max 5 pending, deep-copied args.
- **Persona:** novice 1.5× friction, balanced 1.0×, expert 0.75×; 2 consecutive signals
  (hysteresis); 120 s cooldown; never changes a policy decision.
- **Memory:** AES-GCM at rest, metadata bound as AAD, per-fact source/confidence/taint/
  TTL/conflict, one-click Forget, canary keys hidden.
- **Audit:** HMAC-SHA256 over `ts ‖ event ‖ session ‖ data ‖ prev_hash`; `chain_valid`
  from `GET /activity`.
- **Size:** 4,130 Python LOC · 5,876 TypeScript LOC.
- **Live LLM:** optional via `SAFEGUARD_LLM_PROVIDER` / `_API_KEY` / `_MODEL`;
  deterministic planner is the default, so the demo never depends on a network call.

Likely questions:

- *"Is the policy learned?"* No. It is a YAML truth table (`config/policy_matrix.yaml`),
  diffable and unit-tested. The LLM proposes; code decides.
- *"What if the LLM is jailbroken?"* It still cannot execute: the planner has no
  execution authority, the matrix is deterministic, and unknown inputs fail closed to
  BLOCK.
- *"How is memory safe?"* Encrypted with AAD binding, taint restored on read, canary
  tripwire on egress, one-click revoke.
- *"Why not just prompt the model to be careful?"* Because "be careful" is not
  reviewable, testable, or provable after an incident. A table is.
- *"Production readiness?"* The control plane is ready; identity (SSO/OIDC), hosted
  per-tenant keys and more connectors are the roadmap on slide 12.

---

## 9. One-page operator card (print this)

```
BEFORE
  python -m uvicorn app.main:app --host 127.0.0.1 --port 8123
  curl http://127.0.0.1:8123/health   -> {"status":"ok"}
  Chrome 100%, DND on, mic granted, deck in tab 2
  Fresh email, password demo123
  Open app -> sign in -> New Chat once -> clear input

RUN (stay in ONE chat; canary LAST)
  1  Sign Up -> 18-24 / Undergraduate / Software engineering student
     (+ Others optional) -> Continue -> Continue -> dashboard
  2  calculate 1000 * 2                      -> 2000, no card
  3  2 + 2                                   -> card -> Reject
  4  send an email to friend@example.com about lunch
                                             -> Tier 3 / no undo -> Approve
  5  email them about dinner                 -> recipient resolved -> Reject
  6  click [Too complex] -> explain what you can do   -> step-by-step
  7  Memory -> Inspect -> 4 facts -> (Edit profile -> Graduate -> hello
     -> Inspect -> conflict -> Forget)
  7b [optional] Voice Mode -> speak the email request -> AUTHORIZE
  8  send an email to leak@example.com about CANARY_MEM_DEADBEEF
                                             -> RED BANNER, frozen
  9  Agent Activity -> View All              -> hash-chained trail
     curl /activity?session_id=...           -> chain_valid: true

SAY
  "The model proposes. Deterministic code decides."
  "Tier and blast radius come from the tool, not the model."
  "Persona changes the explanation, never the permission."
  "Every fact is inspectable and revocable."
  "Caught, frozen, and hash-chained."

IF IT BREAKS
  New Chat (clean session) -> retry once -> else move on.
  Never debug live. Never restart the server.
```
