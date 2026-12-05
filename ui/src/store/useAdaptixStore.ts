import { create } from "zustand";
import { persist } from "zustand/middleware";
import {
  sanitizeMultiline,
  sanitizeSingleLine,
} from "../utils/sanitize";

export interface AuthUser {
  id: string;
  name: string;
  email: string;
  provider: "email" | "google";
}

export interface OnboardingData {
  ageGroup: string;
  education: string;
  professionalBackground: string;
  others: string;
  completed: boolean;
  skipped: boolean;
}

export interface ChatMessage {
  id: string;
  role: "user" | "agent";
  content: string;
  modality: "text" | "voice";
  attachmentName?: string;
  createdAt: string;
  /** Deterministic pipeline outcome for this turn, shown in the trace card. */
  trace?: {
    decision: string;
    decisionType: string | null;
    toolsUsed: string[];
    preflight?: unknown;
  };
}

export interface ChatConversation {
  id: string;
  title: string;
  messages: ChatMessage[];
  updatedAt: string;
}

export type VoiceStatus = "idle" | "listening" | "error";

export interface AgentActivityStep {
  id: "understand" | "tools" | "prepare";
  label: string;
  status: "done" | "active" | "pending";
}

export interface ActivityLogItem {
  id: string;
  label: string;
  detail: string;
  timestamp: string;
}

interface StoredProfileRecord {
  user: AuthUser;
  onboarding: OnboardingData;
}

interface AdaptixState {
  user: AuthUser | null;
  rememberMe: boolean;
  onboarding: OnboardingData;
  profilesByEmail: Record<string, StoredProfileRecord>;
  chats: ChatConversation[];
  activeChatId: string;
  agentActivitySteps: AgentActivityStep[];
  activityLog: ActivityLogItem[];
  voiceState: VoiceStatus;
  voiceError: string | null;
  voiceTranscript: string;
  isSending: boolean;

  loginWithEmail: (
    email: string,
    rememberMe: boolean
  ) => { redirectTo: "/app" | "/onboarding/2" };
  signUpWithEmail: (
    name: string,
    email: string
  ) => { redirectTo: "/onboarding/2" };
  loginWithGoogle: () => { redirectTo: "/app" | "/onboarding/2" };
  logout: () => void;

  saveOnboarding: (
    patch: Partial<OnboardingData>,
    markCompleted?: boolean
  ) => void;
  skipOnboarding: () => void;

  createNewChat: () => string;
  selectChat: (chatId: string) => void;
  appendMessage: (
    chatId: string,
    msg: Omit<ChatMessage, "id" | "createdAt">
  ) => void;
  clearActiveChat: () => void;

  setIsSending: (sending: boolean) => void;
  setAgentActivitySteps: (steps: AgentActivityStep[]) => void;
  pushActivityLog: (label: string, detail: string) => void;
  setVoiceStatus: (
    status: VoiceStatus,
    error?: string | null,
    transcript?: string
  ) => void;
}

const DEFAULT_ONBOARDING: OnboardingData = {
  ageGroup: "",
  education: "",
  professionalBackground: "",
  others: "",
  completed: false,
  skipped: false,
};

const INITIAL_CHATS: ChatConversation[] = [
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
];

const DEFAULT_STEPS: AgentActivityStep[] = [
  { id: "understand", label: "Understanding your request", status: "done" },
  { id: "tools", label: "Accessing tools", status: "active" },
  { id: "prepare", label: "Preparing response", status: "pending" },
];

function deriveNameFromEmail(email: string): string {
  const local = email.split("@")[0] ?? "User";
  const cleaned = local.replace(/[._-]+/g, " ").trim();
  if (!cleaned) return "User";
  return cleaned
    .split(" ")
    .filter(Boolean)
    .map((part) => part[0].toUpperCase() + part.slice(1))
    .join(" ");
}

export const useAdaptixStore = create<AdaptixState>()(
  persist(
    (set, get) => ({
      user: null,
      rememberMe: true,
      onboarding: { ...DEFAULT_ONBOARDING },
      profilesByEmail: {},
      chats: INITIAL_CHATS,
      activeChatId: INITIAL_CHATS[0].id,
      agentActivitySteps: DEFAULT_STEPS,
      activityLog: [
        {
          id: "log-init",
          label: "Session initialized",
          detail: "ADAPTIX context engine ready for voice and text.",
          timestamp: new Date().toISOString(),
        },
      ],
      voiceState: "idle",
      voiceError: null,
      voiceTranscript: "",
      isSending: false,

      loginWithEmail: (rawEmail, rememberMe) => {
        const email = sanitizeSingleLine(rawEmail, 120).toLowerCase();
        const existing = get().profilesByEmail[email];
        if (existing) {
          set({
            user: existing.user,
            rememberMe,
            onboarding: existing.onboarding,
          });
          return {
            redirectTo: existing.onboarding.completed ? "/app" : "/onboarding/2",
          };
        }

        const user: AuthUser = {
          id: `usr-${Date.now()}`,
          name: deriveNameFromEmail(email),
          email,
          provider: "email",
        };
        const freshOnboarding: OnboardingData = { ...DEFAULT_ONBOARDING };
        set((state) => ({
          user,
          rememberMe,
          onboarding: freshOnboarding,
          profilesByEmail: {
            ...state.profilesByEmail,
            [email]: { user, onboarding: freshOnboarding },
          },
        }));
        return { redirectTo: "/onboarding/2" };
      },

      signUpWithEmail: (rawName, rawEmail) => {
        const name = sanitizeSingleLine(rawName, 80) || "User";
        const email = sanitizeSingleLine(rawEmail, 120).toLowerCase();
        const user: AuthUser = {
          id: `usr-${Date.now()}`,
          name,
          email,
          provider: "email",
        };
        const freshOnboarding: OnboardingData = { ...DEFAULT_ONBOARDING };
        set((state) => ({
          user,
          rememberMe: true,
          onboarding: freshOnboarding,
          profilesByEmail: {
            ...state.profilesByEmail,
            [email]: { user, onboarding: freshOnboarding },
          },
        }));
        return { redirectTo: "/onboarding/2" };
      },

      loginWithGoogle: () => {
        const googleEmail = "user@adaptix.app";
        const existing = get().profilesByEmail[googleEmail];
        if (existing) {
          set({
            user: existing.user,
            rememberMe: true,
            onboarding: existing.onboarding,
          });
          return {
            redirectTo: existing.onboarding.completed ? "/app" : "/onboarding/2",
          };
        }
        const user: AuthUser = {
          id: `usr-google-${Date.now()}`,
          name: "Alex Rivera",
          email: googleEmail,
          provider: "google",
        };
        const freshOnboarding: OnboardingData = { ...DEFAULT_ONBOARDING };
        set((state) => ({
          user,
          rememberMe: true,
          onboarding: freshOnboarding,
          profilesByEmail: {
            ...state.profilesByEmail,
            [googleEmail]: { user, onboarding: freshOnboarding },
          },
        }));
        return { redirectTo: "/onboarding/2" };
      },

      logout: () => {
        // Drop the previous account's local chats and activity too, so the
        // next person on this browser cannot see them (local demo auth).
        set({
          user: null,
          voiceState: "idle",
          voiceError: null,
          voiceTranscript: "",
          chats: INITIAL_CHATS.map((chat) => ({ ...chat, messages: [] })),
          activeChatId: INITIAL_CHATS[0].id,
          agentActivitySteps: DEFAULT_STEPS,
          activityLog: [
            {
              id: "log-init",
              label: "Session initialized",
              detail: "ADAPTIX context engine ready for voice and text.",
              timestamp: new Date().toISOString(),
            },
          ],
        });
      },

      saveOnboarding: (patch, markCompleted = false) => {
        set((state) => {
          const nextOnboarding: OnboardingData = {
            ...state.onboarding,
            ...patch,
            ageGroup:
              patch.ageGroup !== undefined
                ? sanitizeSingleLine(patch.ageGroup, 30)
                : state.onboarding.ageGroup,
            education:
              patch.education !== undefined
                ? sanitizeSingleLine(patch.education, 60)
                : state.onboarding.education,
            professionalBackground:
              patch.professionalBackground !== undefined
                ? sanitizeSingleLine(patch.professionalBackground, 100)
                : state.onboarding.professionalBackground,
            others:
              patch.others !== undefined
                ? sanitizeMultiline(patch.others, 500)
                : state.onboarding.others,
            completed: markCompleted ? true : state.onboarding.completed,
            skipped: markCompleted ? false : state.onboarding.skipped,
          };

          const profilesByEmail = { ...state.profilesByEmail };
          if (state.user) {
            profilesByEmail[state.user.email] = {
              user: state.user,
              onboarding: nextOnboarding,
            };
          }

          return {
            onboarding: nextOnboarding,
            profilesByEmail,
          };
        });
      },

      skipOnboarding: () => {
        set((state) => {
          const nextOnboarding: OnboardingData = {
            ...state.onboarding,
            skipped: true,
          };
          const profilesByEmail = { ...state.profilesByEmail };
          if (state.user) {
            profilesByEmail[state.user.email] = {
              user: state.user,
              onboarding: nextOnboarding,
            };
          }
          return {
            onboarding: nextOnboarding,
            profilesByEmail,
          };
        });
      },

      createNewChat: () => {
        const id = `chat-${Date.now()}`;
        const newChat: ChatConversation = {
          id,
          title: `New Chat ${get().chats.length + 1}`,
          messages: [],
          updatedAt: new Date().toISOString(),
        };
        set((state) => ({
          chats: [newChat, ...state.chats],
          activeChatId: id,
        }));
        return id;
      },

      selectChat: (chatId) => {
        set({ activeChatId: chatId });
      },

      appendMessage: (chatId, msg) => {
        const cleanContent = sanitizeMultiline(msg.content, 4000);
        const message: ChatMessage = {
          id: `msg-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
          role: msg.role,
          content: cleanContent,
          modality: msg.modality,
          attachmentName: msg.attachmentName
            ? sanitizeSingleLine(msg.attachmentName, 120)
            : undefined,
          createdAt: new Date().toISOString(),
          trace: msg.trace,
        };

        set((state) => ({
          chats: state.chats.map((chat) => {
            if (chat.id !== chatId) return chat;
            const shouldRename =
              chat.messages.length === 0 &&
              chat.title.startsWith("New Chat") &&
              msg.role === "user";
            return {
              ...chat,
              title: shouldRename
                ? cleanContent.slice(0, 28) || chat.title
                : chat.title,
              messages: [...chat.messages, message],
              updatedAt: message.createdAt,
            };
          }),
        }));
      },

      clearActiveChat: () => {
        const activeId = get().activeChatId;
        set((state) => ({
          chats: state.chats.map((chat) =>
            chat.id === activeId
              ? { ...chat, messages: [], updatedAt: new Date().toISOString() }
              : chat
          ),
        }));
      },

      setIsSending: (sending) => set({ isSending: sending }),

      setAgentActivitySteps: (steps) => set({ agentActivitySteps: steps }),

      pushActivityLog: (label, detail) =>
        set((state) => ({
          activityLog: [
            {
              id: `log-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
              label: sanitizeSingleLine(label, 80),
              detail: sanitizeMultiline(detail, 240),
              timestamp: new Date().toISOString(),
            },
            ...state.activityLog,
          ].slice(0, 40),
        })),

      setVoiceStatus: (voiceState, error = null, transcript) =>
        set((state) => ({
          voiceState,
          voiceError: error,
          voiceTranscript:
            transcript !== undefined ? transcript : state.voiceTranscript,
        })),
    }),
    {
      name: "adaptix-storage-v1",
      partialize: (state) => ({
        user: state.user,
        rememberMe: state.rememberMe,
        onboarding: state.onboarding,
        profilesByEmail: state.profilesByEmail,
        chats: state.chats,
        activeChatId: state.activeChatId,
        agentActivitySteps: state.agentActivitySteps,
        activityLog: state.activityLog,
      }),
    }
  )
);
