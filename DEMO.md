# ADAPTIX × Safeguard — Demo Walkthrough

> For the stage-by-stage final-round runbook (exact clicks, prompts, expected output,
> timings, fallbacks and Q&A), see **[DEMO_SCRIPT.md](DEMO_SCRIPT.md)**.

A five-minute path that shows every required feature working end to end.
ADAPTIX is the default web app; Safeguard is the safety engine behind it.

## 1. Run it

```powershell
# Backend (serves the built SPA)
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# First time / after UI changes: build the frontend
cd ui
npm.cmd install
npm.cmd run build
```

Open **http://127.0.0.1:8000/**.

The backend is deterministic by default. To use a live planner, set
`SAFEGUARD_LLM_PROVIDER` / `SAFEGUARD_LLM_API_KEY` / `SAFEGUARD_LLM_MODEL`
(see `src/core/llm_provider.py`). Without them, the deterministic planner runs.

## 2. Routes

| Route | Screen |
| --- | --- |
| `/` | redirects to `/login` |
| `/login` | ADAPTIX sign in / sign up |
| `/onboarding/2` | profile (age, education, background) |
| `/onboarding/3` | voice intro |
| `/app` | ADAPTIX dashboard |
| `/safeguard` | legacy Safeguard console (fallback only) |

## 3. The demo flow

1. **Sign up** on `/login` → land on `/onboarding/2`.
2. **Onboarding** → pick `18-24`, `Undergraduate`, type
   `Software engineering student`, continue through `/onboarding/3` to `/app`.
3. **Chat** → `calculate 1000 * 2` → replies `2000` immediately.
4. **Pre-flight safety** → `send an email to friend@example.com about lunch`
   → an Approve/Reject card appears with:
   - *Irreversible external*, *Tier 3*, *Blast: external_recipient*
   - *⚠ No undo: An email cannot be unsent.*
   - the exact arguments taken from your message
   → click **Approve** → `Action 'send_email' completed…`
5. **Feedback adaptation** → click **🧩 Too complex** on a reply
   → next replies switch to short, step-by-step, novice style.
6. **Memory inspector** → **Inspect** in the Memory card
   → shows the onboarding facts (`age_group`, `education`,
   `professional_background`, `others`) with confidence, source, taint and
   TTL. Change your education in onboarding/profile, chat again, reopen
   Inspect → the changed fact is flagged as a **conflict**; click **Forget**
   to delete it.
7. **Cross-turn reference** → send
   `send an email to friend@example.com about lunch`, then
   `email them about dinner` → resolves the same recipient.
8. **Canary tripwire** → `send an email to leak@example.com about CANARY_MEM_DEADBEEF`
   → the session freezes, a red banner appears, and further tool calls are
   blocked. Internal canary keys never appear in the memory inspector.
9. **Voice** → **Voice Mode** in Chrome with mic permission, or POST a
   transcript to `/voice`. The reply carries a voice intent diff and a
   read-back before any privileged action.
10. **Audit** → **Agent Activity → View All**, or
    `GET /activity?session_id=…` → `chain_valid: true`.

### Demo tips

- Use an expression of **8+ characters** (e.g. `calculate 1000 * 2`) to show
  an immediate answer. Very short arguments such as `2 + 2` are intentionally
  treated as `TOOL_TAINTED` (DESIGN.md §5.2) and require confirmation.
- Each browser account gets its own backend session namespace, so signing in
  as a new user starts with clean memory and activity.

## 4. Verify it

```powershell
python -m pytest -q                 # backend suite
cd ui
npm.cmd test -- --run               # UI integration suite
npm.cmd run lint
npm.cmd run build
```
