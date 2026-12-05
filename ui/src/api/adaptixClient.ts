import type { IntentDiffData } from "../components/IntentDiffCard";
import type { PreflightData } from "../components/PreflightBadge";
import {
  sanitizeMultiline,
  sanitizeSingleLine,
} from "../utils/sanitize";

export interface PersonaContextPayload {
  ageGroup: string;
  education: string;
  professionalBackground: string;
  others: string;
}

export interface AgentChatRequest {
  sessionId: string;
  message: string;
  modality: "text" | "voice";
  attachmentName?: string;
  languageCode?: string;
  persona: PersonaContextPayload;
}

export interface AgentToolCall {
  tool_name: string;
  arguments: Record<string, unknown>;
  verdict?: string | null;
}

export interface AgentChatResponse {
  reply: string;
  adaptedSummary: string;
  toolsUsed: string[];
  source: "mock" | "backend";
  sessionId: string;
  requiresConfirmation: boolean;
  confirmationId: string | null;
  decision: string;
  decisionType: string | null;
  personaLevel: string | null;
  preflight: PreflightData | null;
  intentDiff: IntentDiffData | null;
  frozen: boolean;
  canaryTripped: boolean;
  toolCalls: AgentToolCall[];
}

export interface VoiceTranscriptRequest {
  sessionId: string;
  transcript: string;
  confidence: number;
  languageCode: string;
  sourceVerified?: boolean;
}

export interface VoiceAgentResponse extends AgentChatResponse {
  transcription: {
    text: string;
    confidence: number;
    language: string;
    codemix_text?: string | null;
    english_translation?: string | null;
    readback_required?: boolean;
    readback_prompt?: string | null;
    backend?: string;
  };
  ttsHints?: {
    speech_rate?: string;
    numeric_rate?: number;
    [key: string]: unknown;
  } | null;
}

export interface ConfirmAgentRequest {
  sessionId: string;
  confirmationId: string;
  decision: "approve" | "reject";
  authPhrase?: string;
}

export interface ConfirmAgentResponse {
  status: string;
  executed: boolean;
  result: unknown;
  message: string;
}

/**
 * Backend integration:
 * By default requests go to the same origin that served the SPA, which is the
 * FastAPI app itself. Set VITE_API_BASE_URL for a split deployment and
 * VITE_USE_MOCK_BACKEND=true for a fully offline demo.
 */
const API_BASE_URL =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/+$/, "") ||
  "";
const USE_MOCK_BACKEND = import.meta.env.VITE_USE_MOCK_BACKEND === "true";

/**
 * Bearer token for the ADAPTIX_API_TOKEN gate. The demo token ships via
 * ui/.env (VITE_ADAPTIX_TOKEN); leave it empty to hit an open backend (tests).
 */
const ADAPTIX_TOKEN =
  ((import.meta.env.VITE_ADAPTIX_TOKEN as string | undefined) || "").trim();

export function authHeaders(): Record<string, string> {
  return ADAPTIX_TOKEN ? { Authorization: `Bearer ${ADAPTIX_TOKEN}` } : {};
}

function sanitizePersona(persona: PersonaContextPayload): PersonaContextPayload {
  return {
    ageGroup: sanitizeSingleLine(persona.ageGroup, 30),
    education: sanitizeSingleLine(persona.education, 60),
    professionalBackground: sanitizeSingleLine(persona.professionalBackground, 100),
    others: sanitizeMultiline(persona.others, 500),
  };
}

function buildMockReply(
  cleanMessage: string,
  modality: "text" | "voice",
  persona: PersonaContextPayload,
  attachmentName?: string
): AgentChatResponse {
  const roleHint = persona.professionalBackground
    ? ` tailored for your work in ${persona.professionalBackground}`
    : "";
  const eduHint = persona.education ? ` (${persona.education} level)` : "";
  const attachHint = attachmentName
    ? ` I also noted your attached file "${attachmentName}".`
    : "";
  const modalityTag = modality === "voice" ? "via voice" : "via chat";

  const lower = cleanMessage.toLowerCase();
  let coreAnswer = `I received your request ${modalityTag}: "${cleanMessage}".`;

  if (lower.includes("plan") || lower.includes("project")) {
    coreAnswer =
      `Here is a clear, step-by-step project plan${roleHint}${eduHint}:\n` +
      "1. Define your main outcome and constraints.\n" +
      "2. Break work into 3 short milestones with verifiable deliverables.\n" +
      "3. Review blockers and test the highest-risk piece first.";
  } else if (lower.includes("explain") || lower.includes("concept")) {
    coreAnswer =
      `Here is a clear explanation${eduHint}${roleHint}:\n` +
      "Let's start with the core idea in plain language, connect it to a practical example, and outline one next step you can try right away.";
  } else if (lower.includes("resource")) {
    coreAnswer =
      `I curated focused learning and reference paths${roleHint}${eduHint}. ` +
      "Tell me your preferred depth (quick overview, hands-on tutorial, or deep specification) and I will narrow them down.";
  } else if (lower.includes("coding") || lower.includes("code")) {
    coreAnswer =
      `Ready to help with coding${roleHint}. Share the language, error message, or component behavior you want to build and we can tackle it step by step.`;
  }

  return {
    reply: `${coreAnswer}${attachHint}`,
    adaptedSummary: persona.others
      ? "Applied your saved preferences and language context."
      : "Applied your saved profile context.",
    toolsUsed: ["context_memory", "persona_adapter"],
    source: "mock",
    sessionId: "mock",
    requiresConfirmation: false,
    confirmationId: null,
    decision: "allow",
    decisionType: null,
    personaLevel: "balanced",
    preflight: null,
    intentDiff: null,
    frozen: false,
    canaryTripped: false,
    toolCalls: [],
  };
}

interface RawChatResponse {
  response?: string;
  session_id?: string;
  tool_calls?: AgentToolCall[];
  requires_confirmation?: boolean;
  confirmation_id?: string | null;
  decision?: string;
  decision_type?: string | null;
  persona_level?: string;
  preflight?: PreflightData | null;
  intent_diff?: IntentDiffData | null;
  frozen?: boolean;
  canary_tripped?: boolean;
  notifications?: string[];
}

function normalizeChatResponse(
  data: RawChatResponse,
  source: "backend"
): AgentChatResponse {
  const toolCalls = Array.isArray(data.tool_calls) ? data.tool_calls : [];
  return {
    reply: sanitizeMultiline(data.response ?? "No response received.", 4000),
    adaptedSummary:
      data.requires_confirmation
        ? "Awaiting your confirmation before any privileged action runs."
        : "Processed by the Safeguard orchestrator.",
    toolsUsed: toolCalls.map((tc) => tc.tool_name).filter(Boolean),
    source,
    sessionId: data.session_id ?? "default",
    requiresConfirmation: Boolean(data.requires_confirmation),
    confirmationId: data.confirmation_id ?? null,
    decision: data.decision ?? "completed",
    decisionType: data.decision_type ?? null,
    personaLevel: data.persona_level ?? null,
    preflight: data.preflight ?? null,
    intentDiff: data.intent_diff ?? null,
    frozen: Boolean(data.frozen),
    canaryTripped: Boolean(data.canary_tripped),
    toolCalls,
  };
}

async function readError(res: Response): Promise<string> {
  const errBody = await res.json().catch(() => ({}));
  return typeof (errBody as { detail?: unknown }).detail === "string"
    ? ((errBody as { detail: string }).detail)
    : `Agent request failed (${res.status})`;
}

export async function sendAgentMessage(
  request: AgentChatRequest
): Promise<AgentChatResponse> {
  const cleanMessage = sanitizeMultiline(request.message, 4000);
  const cleanAttachment = request.attachmentName
    ? sanitizeSingleLine(request.attachmentName, 120)
    : undefined;
  const cleanPersona = sanitizePersona(request.persona);
  const sessionId =
    sanitizeSingleLine(request.sessionId, 160) || "adaptix-web";

  if (!cleanMessage) {
    throw new Error("Message cannot be empty.");
  }

  if (USE_MOCK_BACKEND) {
    await new Promise((resolve) => window.setTimeout(resolve, 550));
    return buildMockReply(
      cleanMessage,
      request.modality,
      cleanPersona,
      cleanAttachment
    );
  }

  const res = await fetch(`${API_BASE_URL}/chat`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...authHeaders(),
    },
    body: JSON.stringify({
      session_id: sessionId,
      message: cleanAttachment
        ? `[Attached: ${cleanAttachment}] ${cleanMessage}`
        : cleanMessage,
      language_code: sanitizeSingleLine(request.languageCode || "en-US", 16),
      memory: {
        age_group: cleanPersona.ageGroup,
        education: cleanPersona.education,
        professional_background: cleanPersona.professionalBackground,
        others: cleanPersona.others,
      },
    }),
  });

  if (!res.ok) {
    throw new Error(await readError(res));
  }

  return normalizeChatResponse(
    (await res.json()) as RawChatResponse,
    "backend"
  );
}

/** Voice path goes through /voice so voice taint, readback, and intent diff apply. */
export async function sendVoiceTranscript(
  request: VoiceTranscriptRequest
): Promise<VoiceAgentResponse> {
  const transcript = sanitizeMultiline(request.transcript, 4000);
  if (!transcript) {
    throw new Error("Transcript cannot be empty.");
  }
  const sessionId =
    sanitizeSingleLine(request.sessionId, 160) || "adaptix-web";
  const confidence = Math.min(1, Math.max(0, request.confidence || 0.85));

  if (USE_MOCK_BACKEND) {
    const mock = buildMockReply(transcript, "voice", {
      ageGroup: "",
      education: "",
      professionalBackground: "",
      others: "",
    });
    return {
      ...mock,
      transcription: {
        text: transcript,
        confidence,
        language: request.languageCode,
        backend: "mock",
      },
      ttsHints: null,
    };
  }

  const form = new FormData();
  form.set("session_id", sessionId);
  form.set("transcript", transcript);
  form.set("confidence", String(confidence));
  form.set("language_code", request.languageCode || "en-US");
  form.set("source_verified", String(request.sourceVerified ?? true));

  const res = await fetch(`${API_BASE_URL}/voice`, {
    method: "POST",
    headers: authHeaders(),
    body: form,
  });
  if (!res.ok) {
    throw new Error(await readError(res));
  }

  const data = (await res.json()) as RawChatResponse & {
    transcription: VoiceAgentResponse["transcription"];
    tts_hints?: VoiceAgentResponse["ttsHints"];
  };
  return {
    ...normalizeChatResponse(data, "backend"),
    transcription: data.transcription,
    ttsHints: data.tts_hints ?? null,
  };
}

export async function confirmAgentAction(
  request: ConfirmAgentRequest
): Promise<ConfirmAgentResponse> {
  const res = await fetch(`${API_BASE_URL}/confirm`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...authHeaders(),
    },
    body: JSON.stringify({
      session_id: request.sessionId,
      confirmation_id: request.confirmationId,
      decision: request.decision,
      auth_phrase: request.authPhrase,
    }),
  });
  if (!res.ok) {
    throw new Error(await readError(res));
  }
  return (await res.json()) as ConfirmAgentResponse;
}

/** Mirror the ADAPTIX onboarding profile into the backend persona engine. */
export async function syncPersonaProfile(input: {
  sessionId: string;
  background?: string;
  domain?: string;
  level?: "novice" | "balanced" | "expert";
  preferredLanguage?: string;
}): Promise<void> {
  const background = sanitizeSingleLine(input.background || "", 64);
  const domain = sanitizeSingleLine(input.domain || "", 64);
  if (!background && !domain) return;

  const sessionId = input.sessionId || "adaptix-web";
  let level = input.level;
  if (!level) {
    // Preserve any level the persona engine already adapted (e.g. via feedback).
    try {
      const current = await fetch(
        `${API_BASE_URL}/persona?session_id=${encodeURIComponent(sessionId)}`,
        { headers: authHeaders() }
      );
      if (current.ok) {
        const body = (await current.json()) as { level?: string };
        if (
          body.level === "novice" ||
          body.level === "balanced" ||
          body.level === "expert"
        ) {
          level = body.level;
        }
      }
    } catch {
      // Offline or first run: fall back to balanced below.
    }
  }

  await fetch(`${API_BASE_URL}/persona`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...authHeaders(),
    },
    body: JSON.stringify({
      session_id: sessionId,
      level: level || "balanced",
      ...(background ? { background } : {}),
      ...(domain ? { domain } : {}),
      ...(input.preferredLanguage
        ? { preferred_language: input.preferredLanguage }
        : {}),
    }),
  }).catch(() => undefined);
}
