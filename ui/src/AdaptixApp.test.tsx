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
    activeChatId: "chat-project-planning",
    voiceState: "idle",
    voiceError: null,
    voiceTranscript: "",
    isSending: false,
  });
}

describe("ADAPTIX 4-Screen Frontend", () => {
  beforeEach(() => {
    resetStore();
    vi.restoreAllMocks();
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
    expect(screen.getByText("Hello Kaavya!")).toBeInTheDocument();
    unmount();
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
      <MemoryRouter initialEntries={["/app"]}>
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
});
