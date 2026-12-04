import React from "react";

export interface IntentDiffData {
  said: string;
  english: string;
  language_code: string;
  asr_confidence?: number | null;
  confidence_label: "high" | "medium" | "low" | "unknown" | string;
  will_execute: {
    tool_name: string;
    arguments: Record<string, unknown>;
  };
  numbers_in_speech: string[];
  numbers_in_arguments: string[];
  mismatch_warning: boolean;
  warning?: string | null;
}

export interface IntentDiffCardProps {
  diff: IntentDiffData;
}

export const IntentDiffCard: React.FC<IntentDiffCardProps> = ({ diff }) => {
  return (
    <div
      className={`intent-diff-card ${
        diff.mismatch_warning ? "has-mismatch" : ""
      }`}
      aria-label="Voice intent diff"
    >
      <div className="intent-diff-header">
        <span className="intent-diff-title">What you said → What will run</span>
        <span className={`asr-confidence ${diff.confidence_label}`}>
          ASR {diff.confidence_label}
          {typeof diff.asr_confidence === "number"
            ? ` · ${Math.round(diff.asr_confidence * 100)}%`
            : ""}
        </span>
      </div>

      <div className="intent-diff-grid">
        <div className="intent-diff-column">
          <span className="intent-diff-label">You said ({diff.language_code})</span>
          <blockquote>{diff.said}</blockquote>
          {diff.english && diff.english !== diff.said && (
            <>
              <span className="intent-diff-label">English meaning</span>
              <blockquote>{diff.english}</blockquote>
            </>
          )}
        </div>
        <div className="intent-diff-arrow" aria-hidden="true">
          →
        </div>
        <div className="intent-diff-column">
          <span className="intent-diff-label">Action to execute</span>
          <code className="intent-diff-tool">{diff.will_execute.tool_name}</code>
          <pre className="intent-diff-args">
            {JSON.stringify(diff.will_execute.arguments, null, 2)}
          </pre>
        </div>
      </div>

      {diff.mismatch_warning && diff.warning && (
        <p className="intent-diff-warning" role="alert">
          ⚠ {diff.warning}
        </p>
      )}
    </div>
  );
};
