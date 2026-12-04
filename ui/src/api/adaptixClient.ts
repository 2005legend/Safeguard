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
  persona: PersonaContextPayload;
}

export interface AgentChatResponse {
  reply: string;
  adaptedSummary: string;
  toolsUsed: string[];
  source: "mock" | "backend";
}

/**
 * Backend integration point:
 * Set VITE_API_BASE_URL (e.g. "http://127.0.0.1:8000") and
 * VITE_USE_REAL_BACKEND=true in your environment to route requests
 * to the real FastAPI /chat endpoint instead of the default mock.
 */
const API_BASE_URL =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/+$/, "") ||
  "";
const USE_REAL_BACKEND = import.meta.env.VITE_USE_REAL_BACKEND === "true";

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
  const eduHint = persona.education
    ? ` (${persona.education} level)`
    : "";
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
  };
}

export async function sendAgentMessage(
  request: AgentChatRequest
): Promise<AgentChatResponse> {
  const cleanMessage = sanitizeMultiline(request.message, 4000);
  const cleanAttachment = request.attachmentName
    ? sanitizeSingleLine(request.attachmentName, 120)
    : undefined;
  const cleanPersona = sanitizePersona(request.persona);

  if (!cleanMessage) {
    throw new Error("Message cannot be empty.");
  }

  if (USE_REAL_BACKEND) {
    const endpoint = `${API_BASE_URL}/chat`;
    const res = await fetch(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id: sanitizeSingleLine(request.sessionId, 64) || "adaptix-web",
        message: cleanAttachment
          ? `[Attached: ${cleanAttachment}] ${cleanMessage}`
          : cleanMessage,
        memory: {
          age_group: cleanPersona.ageGroup,
          education: cleanPersona.education,
          professional_background: cleanPersona.professionalBackground,
          others: cleanPersona.others,
        },
      }),
    });

    if (!res.ok) {
      const errBody = await res.json().catch(() => ({}));
      throw new Error(
        typeof errBody.detail === "string"
          ? errBody.detail
          : `Agent request failed (${res.status})`
      );
    }

    const data = (await res.json()) as {
      response?: string;
      tool_calls?: Array<{ tool_name?: string }>;
    };
    return {
      reply: sanitizeMultiline(data.response ?? "No response received."),
      adaptedSummary: "Processed by Safeguard / ADAPTIX backend orchestrator.",
      toolsUsed: (data.tool_calls ?? [])
        .map((tc) => tc.tool_name || "")
        .filter(Boolean),
      source: "backend",
    };
  }

  // Default mocked response delay so UI shows typing indicator & 3-step activity
  await new Promise((resolve) => window.setTimeout(resolve, 550));
  return buildMockReply(
    cleanMessage,
    request.modality,
    cleanPersona,
    cleanAttachment
  );
}
