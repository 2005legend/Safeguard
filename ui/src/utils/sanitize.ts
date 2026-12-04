/**
 * Input sanitization and formatting helpers.
 * All user-supplied text is treated as untrusted before storage, display, or API transport.
 */

const HTML_TAG_RE = /<[^>]*>/g;
const SCRIPT_BLOCK_RE = /<script\b[^<]*(?:(?!<\/script>)<[^<]*)*<\/script>/gi;
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;

function stripControlChars(value: string, allowNewlines: boolean): string {
  let out = "";
  for (let i = 0; i < value.length; i += 1) {
    const code = value.charCodeAt(i);
    if (allowNewlines && (code === 10 || code === 13 || code === 9)) {
      out += value[i];
    } else if ((code >= 0 && code <= 31) || code === 127) {
      out += allowNewlines ? "" : " ";
    } else {
      out += value[i];
    }
  }
  return out;
}

export function sanitizeSingleLine(value: string, maxLength?: number): string {
  const cleaned = stripControlChars(
    value.replace(SCRIPT_BLOCK_RE, "").replace(HTML_TAG_RE, ""),
    false
  )
    .replace(/\s+/g, " ")
    .trim();
  return typeof maxLength === "number" ? cleaned.slice(0, maxLength) : cleaned;
}

export function sanitizeMultiline(value: string, maxLength?: number): string {
  const cleaned = stripControlChars(
    value.replace(SCRIPT_BLOCK_RE, "").replace(HTML_TAG_RE, ""),
    true
  ).trim();
  return typeof maxLength === "number" ? cleaned.slice(0, maxLength) : cleaned;
}

/**
 * Lighter sanitizer for live controlled typing that strips unsafe tags/control chars
 * without stripping trailing spaces while the user is still typing.
 */
export function sanitizeLiveInput(
  value: string,
  maxLength?: number,
  allowNewlines = false
): string {
  const cleaned = stripControlChars(
    value.replace(SCRIPT_BLOCK_RE, "").replace(HTML_TAG_RE, ""),
    allowNewlines
  );
  return typeof maxLength === "number" ? cleaned.slice(0, maxLength) : cleaned;
}

export function isValidEmail(email: string): boolean {
  return EMAIL_RE.test(email.trim());
}

export function getFirstName(fullName?: string | null): string {
  const clean = sanitizeSingleLine(fullName ?? "");
  if (!clean) return "there";
  const [first] = clean.split(" ");
  return first || "there";
}

export function getInitials(fullName?: string | null): string {
  const clean = sanitizeSingleLine(fullName ?? "");
  if (!clean) return "AD";
  const parts = clean.split(" ").filter(Boolean);
  if (parts.length === 1) {
    return parts[0].slice(0, 2).toUpperCase();
  }
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
}

const KNOWN_LANGUAGES = [
  "English",
  "Tamil",
  "Hindi",
  "Telugu",
  "Kannada",
  "Malayalam",
  "Spanish",
  "French",
  "German",
  "Japanese",
  "Mandarin",
  "Arabic",
];

export function extractProfileTags(
  professionalBackground: string,
  others: string
): string[] {
  const tags: string[] = [];
  const cleanProf = sanitizeSingleLine(professionalBackground, 100);
  if (cleanProf) {
    const firstChunk = cleanProf
      .split(/[,;|/]/)[0]
      ?.trim()
      .slice(0, 24);
    if (firstChunk) {
      tags.push(firstChunk);
    }
  }

  const cleanOthers = sanitizeMultiline(others, 500);
  if (cleanOthers) {
    for (const lang of KNOWN_LANGUAGES) {
      const re = new RegExp(`\\b${lang}\\b`, "i");
      if (re.test(cleanOthers) && !tags.includes(lang)) {
        tags.push(lang);
        if (tags.length >= 3) break;
      }
    }
  }

  if (tags.length === 0) {
    tags.push("Adaptive");
  }
  if (!tags.some((t) => KNOWN_LANGUAGES.some((l) => l.toLowerCase() === t.toLowerCase()))) {
    tags.push("English");
  }

  return tags.slice(0, 3);
}
