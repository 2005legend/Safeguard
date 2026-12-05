import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AdaptixRoutes } from "./AdaptixApp";
import { ASRAdapter, useVoice } from "./hooks/useVoice";
import { OnboardingVoicePage } from "./pages/OnboardingVoicePage";
import { useAdaptixStore } from "./store/useAdaptixStore";

function resetStore() {
  localStorage.clear();
  useAdaptixStore.setState({
    user: null,
    rememberMe: true,
    onboarding: {
      ageGroup: "",
      education: "",
      professionalBackground: "",
      others: "",
      completed: false,
      skipped: false,
    },
    profilesByEmail: {},
    chats: [
      {
        id: "chat-project-planning",
        title: "Project Planning",
        messages: [],
        updatedAt: new Date().toISOString(),
      },
      {
        id: "chat-research-assistance",
        title: "Research Assistance",
        messages: [],
        updatedAt: new Date().toISOString(),
      },
      {
        id: "chat-learning-path",
        title: "Learning Path",
        messages: [],
        updatedAt: new Date().toISOString(),
      },
      {
        id: "chat-productivity-tips",
        title: "Productivity Tips",
        messages: [],
        updatedAt: new Date().toISOString(),
      },
    ],
    activityLog: [],
    agentActivitySteps: [
      { id: "understand", label: "Understanding your request", status: "done" },
      { id: "tools", label: "Accessing tools", status: "active" },
      { id: "prepare", label: "Preparing response", status: "pending" },
    ],
    activeChatId: "chat-project-planning",
    voiceState: "idle",
    voiceError: null,
    voiceTranscript: "",
    isSending: false,
  });
}

const PERSONA = {
  session_id: "chat-project-planning",
  level: "balanced",
  friction_multiplier: 1,
  speech_rate: "normal",
  max_sentences: 8,
  jargon: "define",
  comprehension_checks: false,
  accessibility_mode: false,
  steps: "sequential",
  version: 1,
  background: "unknown",
  domain: "general",
  preferred_language: "en-US",
  response_strategy: "direct",
  feedback_counts: {},
};

const DEFAULT_CHAT = {
  response:
    "Here is a clear, step-by-step project plan: define the outcome, split it into milestones, then test the riskiest part first.",
  session_id: "chat-project-planning",
  tool_calls: [],
  requires_confirmation: false,
  confirmation_id: null,
  decision: "completed",
  decision_type: null,
  persona_level: "balanced",
  preflight: null,
  intent_diff: null,
  frozen: false,
  canary_tripped: false,
};

const EMAIL_CHAT = {
  response: "Confirm sending this email?",
  session_id: "chat-project-planning",
  tool_calls: [
    {
      tool_name: "send_email",
      arguments: { recipient: "friend@example.com", body: "lunch" },
    },
  ],
  requires_confirmation: true,
  confirmation_id: "conf-1",
  decision: "confirm",
  decision_type: "confirm",
  persona_level: "balanced",
  preflight: {
    tool_name: "send_email",
    tier: 3,
    arguments: { recipient: "friend@example.com", body: "lunch" },
    reversibility: "irreversible_external",
    blast_radius: "external_recipient",
    execution_mode: "simulated",
    risk_label: "Irreversible external",
    risk_tone: "warning",
    risk_explanation: "Leaves your account. It cannot be unsent.",
    undo_hint: "An email cannot be unsent.",
    can_undo: false,
    human_summary: "Sends an email to friend@example.com.",
    provenance: {
      code: "verbatim_from_user",
      label: "Arguments taken from your request",
      tone: "safe",
      warning: null,
    },
  },
  intent_diff: null,
  frozen: false,
  canary_tripped: false,
};

type FetchOverride = (
  url: string,
  init?: RequestInit
) => unknown | undefined;

function json(body: unknown, ok = true, status = 200) {
  return { ok, status, json: async () => body };
}

function installFetch(override: FetchOverride = () => undefined) {
  const calls: Array<[string, RequestInit | undefined]> = [];
  const mock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : String(input);
    calls.push([url, init]);
    const custom = override(url, init);
    if (custom !== undefined) return json(custom);

    const method = (init?.method || "GET").toUpperCase();
    if (url.startsWith("/persona") && method === "GET") return json(PERSONA);
    if (url === "/persona" && method === "POST") {
      return json({
        ...PERSONA,
        ...JSON.parse(String(init?.body || "{}")),
      });
    }
    if (url === "/chat") return json(DEFAULT_CHAT);
    if (url === "/voice") {
      return json({
        ...DEFAULT_CHAT,
        transcription: {
          text: "hello",
          confidence: 0.9,
          language: "en-US",
          backend: "mock",
        },
        tts_hints: null,
      });
    }
    if (url === "/confirm") {
      return json({
        status: "success",
        executed: true,
        result: null,
        message: "Action executed.",
      });
    }
    if (url === "/feedback") {
      return json({
        status: "recorded",
        feedback: "helpful",
        response_strategy: "direct",
        level: "balanced",
      });
    }
    if (url.startsWith("/memory/entries")) {
      return json({
        session_id: "chat-project-planning",
        total_keys: 1,
        conflicts: [],
        expiring_soon: [],
        entries: [
          {
            key: "city",
            value: "Chennai",
            source: "user_input_handler",
            confidence: 0.9,
            taint: "user_text",
            sensitive: false,
            conflict: false,
            expired: false,
            updated_at_iso: "2026-01-01T00:00:00+00:00",
          },
        ],
      });
    }
    return json({ detail: `unmocked ${method} ${url}` }, false, 500);
  });
  vi.stubGlobal("fetch", mock);
  return calls;
}

describe("ADAPTIX 4-Screen Frontend", () => {
  beforeEach(() => {
    resetStore();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    installFetch();
  });

  it("redirects / and unauthenticated /app to /login", () => {
    const { unmount } = render(
      <MemoryRouter initialEntries={["/"]}>
        <AdaptixRoutes />
      </MemoryRouter>
    );
    expect(screen.getByRole("button", { name: "Sign In" })).toBeInTheDocument();
    unmount();

    render(
      <MemoryRouter initialEntries={["/app"]}>
        <AdaptixRoutes />
      </MemoryRouter>
    );
    expect(screen.getByRole("button", { name: "Sign In" })).toBeInTheDocument();
  });

  it("validates login/signup and routes new vs returning users appropriately", () => {
    render(
      <MemoryRouter initialEntries={["/login"]}>
        <AdaptixRoutes />
      </MemoryRouter>
    );

    // Invalid email inline error
    fireEvent.change(screen.getByPlaceholderText("Email Address"), {
      target: { value: "invalid-email" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Sign In" }));
    expect(screen.getByRole("alert")).toHaveTextContent(/valid email/i);

    // Switch to Sign Up tab and register new user -> /onboarding/2
    fireEvent.click(screen.getByRole("tab", { name: "Sign Up" }));
    fireEvent.change(screen.getByPlaceholderText("Full Name"), {
      target: { value: "Kaavya S" },
    });
    fireEvent.change(screen.getByPlaceholderText("Email Address"), {
      target: { value: "kaavya@example.com" },
    });
    fireEvent.change(screen.getByPlaceholderText("Password"), {
      target: { value: "secret12" },
    });
    fireEvent.change(screen.getByPlaceholderText("Confirm Password"), {
      target: { value: "secret12" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));

    expect(screen.getByText("Tell us about you")).toBeInTheDocument();

    // Mark returning user with completed profile and sign in again -> /app
    act(() => {
      useAdaptixStore.getState().saveOnboarding(
        { ageGroup: "18-24", education: "Undergraduate" },
        true
      );
      useAdaptixStore.getState().logout();
    });

    const { unmount } = render(
      <MemoryRouter initialEntries={["/login"]}>
        <AdaptixRoutes />
      </MemoryRouter>
    );
    fireEvent.change(screen.getByPlaceholderText("Email Address"), {
      target: { value: "kaavya@example.com" },
    });
    fireEvent.change(screen.getByPlaceholderText("Password"), {
      target: { value: "secret12" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Sign In" }));
    // Returning users now land on the observability dashboard at /app
    expect(screen.getByText("Unified Agent Activity")).toBeInTheDocument();
    unmount();
  });

  it("shows the ADAPTIX observability dashboard shell for returning users at /app", async () => {
    useAdaptixStore.getState().signUpWithEmail("Kaavya S", "kaavya@example.com");
    useAdaptixStore.getState().saveOnboarding({ ageGroup: "18-24", education: "Undergraduate" }, true);

    render(
      <MemoryRouter initialEntries={["/app"]}>
        <AdaptixRoutes />
      </MemoryRouter>
    );

    // Shell nav + default session picker from the approved mock
    expect(screen.getByLabelText("Backend session id")).toHaveValue("atlas-telegram");
    expect(screen.getByRole("link", { name: /Dashboard/ })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Memory/ })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Security/ })).toBeInTheDocument();
    expect(screen.getByText("Unified Agent Activity")).toBeInTheDocument();

    // /activity/feed and /activity/status are unmocked (backend Phase 1):
    // the dashboard must degrade to empty states, not crash.
    await waitFor(() => {
      expect(screen.getAllByText(/not answering yet/i).length).toBeGreaterThan(0);
    });
  });

  it("enforces required fields, sanitizes input, and persists onboarding Step 2", () => {
    useAdaptixStore.getState().signUpWithEmail("Kaavya S", "kaavya@example.com");

    render(
      <MemoryRouter initialEntries={["/onboarding/2"]}>
        <AdaptixRoutes />
      </MemoryRouter>
    );

    // Missing required Age & Education shows alert
    expect(screen.queryByRole("button", { name: "Primary School" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Middle School" })).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Professional Certification" })
    ).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Continue/i }));
    expect(screen.getByRole("alert")).toHaveTextContent(
      /Age Group and Educational Background/i
    );

    fireEvent.click(screen.getByRole("button", { name: "18-24" }));
    fireEvent.click(screen.getByRole("button", { name: "Undergraduate" }));

    fireEvent.change(
      screen.getByPlaceholderText(
        "Type your profession, field or current role..."
      ),
      { target: { value: "  <b>Tech & AI</b> Engineer  " } }
    );
    fireEvent.change(
      screen.getByPlaceholderText(/Tell us anything that helps us adapt/i),
      {
        target: {
          value: "  Prefer English and Tamil <script>alert(1)</script>  ",
        },
      }
    );

    fireEvent.click(screen.getByRole("button", { name: /Continue/i }));

    expect(screen.getByText("Talk to ADAPTIX")).toBeInTheDocument();
    const saved = useAdaptixStore.getState().onboarding;
    expect(saved.ageGroup).toBe("18-24");
    expect(saved.education).toBe("Undergraduate");
    expect(saved.professionalBackground).toBe("Tech & AI Engineer");
    expect(saved.others).toBe("Prefer English and Tamil");
  });

  it("renders Step 3 voice screen and handles listening and mic denied states", async () => {
    useAdaptixStore.getState().signUpWithEmail("Kaavya S", "kaavya@example.com");

    render(
      <MemoryRouter initialEntries={["/onboarding/3"]}>
        <OnboardingVoicePage />
      </MemoryRouter>
    );

    const orb = screen.getByRole("button", { name: /Tap to speak/i });
    expect(orb).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByText("“Plan my next project”")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Prefer typing? Use text instead" })
    ).toBeInTheDocument();

    // Simulate missing browser SpeechRecognition -> short error state
    fireEvent.click(orb);
    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/not available|text/i);
    });
  });

  it("supports custom ASRAdapter in useVoice hook", async () => {
    const adapterRef: {
      listener: ((ev: { transcript: string; isFinal: boolean }) => void) | null;
    } = { listener: null };
    const mockAdapter: ASRAdapter = {
      id: "mock-asr",
      label: "Mock ASR",
      isSupported: () => true,
      startListening: vi.fn(),
      stopListening: vi.fn(),
      onTranscript: (cb) => {
        adapterRef.listener = cb;
        return () => {
          adapterRef.listener = null;
        };
      },
    };

    const VoiceHarness = () => {
      const voice = useVoice({ adapter: mockAdapter });
      return (
        <div>
          <span data-testid="state">{voice.voiceState}</span>
          <span data-testid="text">{voice.transcript}</span>
          <button type="button" onClick={() => void voice.toggleListening()}>
            Toggle
          </button>
        </div>
      );
    };

    render(<VoiceHarness />);
    fireEvent.click(screen.getByRole("button", { name: "Toggle" }));
    expect(screen.getByTestId("state")).toHaveTextContent("listening");

    act(() => {
      adapterRef.listener?.({ transcript: "Plan my next project", isFinal: true });
    });
    await waitFor(() => {
      expect(screen.getByTestId("state")).toHaveTextContent("idle");
      expect(screen.getByTestId("text")).toHaveTextContent(
        "Plan my next project"
      );
    });
  });

  // The chat console interaction tests target /console (legacy DashboardPage),
  // because /app is now the observability dashboard rendered by DashboardShell.
  it("renders personalized Screen 4 dashboard, fills suggestion chip, and exchanges chat messages", async () => {
    useAdaptixStore.getState().signUpWithEmail("Kaavya S", "kaavya@example.com");
    useAdaptixStore.getState().saveOnboarding(
      {
        ageGroup: "18-24",
        education: "Undergraduate",
        professionalBackground: "Tech & AI",
        others: "English",
      },
      true
    );

    render(
      <MemoryRouter initialEntries={["/console"]}>
        <AdaptixRoutes />
      </MemoryRouter>
    );

    expect(screen.getByText("Hello Kaavya!")).toBeInTheDocument();
    expect(screen.getByText("Agent Online")).toBeInTheDocument();
    expect(screen.getByText("Undergraduate • 18-24")).toBeInTheDocument();
    expect(screen.getByText("Understanding your request")).toBeInTheDocument();
    expect(screen.getByText("Accessing tools")).toBeInTheDocument();
    expect(screen.getByText("Preparing response")).toBeInTheDocument();

    // Suggestion chip fills input
    fireEvent.click(
      screen.getByRole("button", { name: "Plan my next project" })
    );
    const input = screen.getByPlaceholderText(
      "Type your message..."
    ) as HTMLInputElement;
    expect(input.value).toBe("Plan my next project");

    // Submit message and receive mocked personalized response
    fireEvent.click(screen.getByRole("button", { name: "Send message" }));
    expect(screen.getByText("Plan my next project")).toBeInTheDocument();

    await waitFor(
      () => {
        expect(
          screen.getByText(/step-by-step project plan/i)
        ).toBeInTheDocument();
      },
      { timeout: 2000 }
    );

    // Clear chat returns to hero state
    fireEvent.click(screen.getByRole("button", { name: "Clear Chat" }));
    expect(screen.getByText("Hello Kaavya!")).toBeInTheDocument();
  });

  it("runs a privileged action through the pre-flight confirmation card", async () => {
    const calls = installFetch((url) =>
      url === "/chat" ? EMAIL_CHAT : undefined
    );
    useAdaptixStore.getState().signUpWithEmail("Kaavya S", "kaavya@example.com");
    useAdaptixStore.getState().saveOnboarding(
      {
        ageGroup: "18-24",
        education: "Undergraduate",
        professionalBackground: "Tech & AI",
        others: "English",
      },
      true
    );

    render(
      <MemoryRouter initialEntries={["/console"]}>
        <AdaptixRoutes />
      </MemoryRouter>
    );

    fireEvent.change(screen.getByPlaceholderText("Type your message..."), {
      target: { value: "send an email to friend@example.com about lunch" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send message" }));

    expect(
      await screen.findByRole("region", { name: /action confirmation/i })
    ).toBeInTheDocument();
    expect(screen.getByText("Irreversible external")).toBeInTheDocument();
    expect(screen.getAllByText(/Blast: external_recipient/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/No undo/).length).toBeGreaterThan(0);

    fireEvent.click(screen.getByRole("button", { name: "Approve" }));

    await waitFor(() =>
      expect(
        screen.queryByRole("region", { name: /action confirmation/i })
      ).not.toBeInTheDocument()
    );
    expect(screen.getAllByText(/Action executed/i).length).toBeGreaterThan(0);

    const confirmCall = calls.find(([url]) => url === "/confirm");
    expect(JSON.parse(String(confirmCall?.[1]?.body))).toMatchObject({
      session_id: "kaavya@example.com::chat-project-planning",
      confirmation_id: "conf-1",
      decision: "approve",
    });
  });

  it("records feedback chips and inspects session memory", async () => {
    const calls = installFetch();
    useAdaptixStore.getState().signUpWithEmail("Kaavya S", "kaavya@example.com");
    useAdaptixStore.getState().saveOnboarding(
      {
        ageGroup: "18-24",
        education: "Undergraduate",
        professionalBackground: "Tech & AI",
        others: "English",
      },
      true
    );

    render(
      <MemoryRouter initialEntries={["/console"]}>
        <AdaptixRoutes />
      </MemoryRouter>
    );

    fireEvent.change(screen.getByPlaceholderText("Type your message..."), {
      target: { value: "plan my week" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send message" }));

    await waitFor(() => {
      expect(screen.getByText(/step-by-step project plan/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /helpful/i }));
    await waitFor(() =>
      expect(calls.some(([url]) => url === "/feedback")).toBe(true)
    );

    fireEvent.click(screen.getByRole("button", { name: "Inspect" }));
    expect(await screen.findByText("city")).toBeInTheDocument();
    expect(screen.getByText("Chennai")).toBeInTheDocument();
  });
});
