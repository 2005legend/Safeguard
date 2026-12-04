import React, { useEffect } from "react";
import { useNavigate } from "react-router-dom";
import { OnboardingLayout } from "../components/OnboardingLayout";
import { VoiceOrb } from "../components/VoiceOrb";
import { Waveform } from "../components/Waveform";
import { useVoice } from "../hooks/useVoice";
import { useAdaptixStore } from "../store/useAdaptixStore";

// TODO: Onboarding Step 4 (autonomy and permissions) will be added here later.

const EXAMPLE_PROMPTS = [
  "“Plan my next project”",
  "“Explain this to me simply”",
  "“Help me find resources”",
];

export const OnboardingVoicePage: React.FC = () => {
  const navigate = useNavigate();
  const saveOnboarding = useAdaptixStore((s) => s.saveOnboarding);
  const skipOnboarding = useAdaptixStore((s) => s.skipOnboarding);
  const setVoiceStatus = useAdaptixStore((s) => s.setVoiceStatus);

  const voice = useVoice({
    languageCode: "en-US",
  });

  useEffect(() => {
    setVoiceStatus(voice.voiceState, voice.error, voice.transcript);
  }, [voice.voiceState, voice.error, voice.transcript, setVoiceStatus]);

  const finishStep = () => {
    saveOnboarding({}, true);
    navigate("/app");
  };

  const handleSkip = () => {
    skipOnboarding();
    navigate("/app");
  };

  return (
    <OnboardingLayout
      step={3}
      title="Talk to ADAPTIX"
      subtitle="Just speak naturally. In your language, at your pace."
      onBack={() => navigate("/onboarding/2")}
      onContinue={finishStep}
      onSkip={handleSkip}
      centerAction={
        <button
          type="button"
          className="adx-btn-ghost"
          onClick={finishStep}
        >
          Prefer typing? Use text instead
        </button>
      }
    >
      <div className="adx-voice-stage">
        <VoiceOrb
          isListening={voice.isListening}
          onClick={() => void voice.toggleListening()}
          ariaLabel={
            voice.isListening
              ? "Stop voice recording"
              : "Tap to speak to ADAPTIX"
          }
        />

        <Waveform isListening={voice.isListening} />

        <div aria-live="polite">
          {voice.voiceState === "error" ? (
            <p className="adx-error-text" role="alert">
              {voice.error ||
                "Microphone access denied. You can continue using text instead."}
            </p>
          ) : (
            <p className="adx-voice-status-title">
              {voice.isListening ? "Listening..." : "Tap to speak"}
            </p>
          )}
          <p className="adx-voice-status-sub">
            Say hello and tell ADAPTIX how you&apos;d like to be helped.
          </p>
        </div>

        {voice.transcript && (
          <div className="adx-voice-transcript-box" aria-live="polite">
            Heard: &ldquo;{voice.transcript}&rdquo;
          </div>
        )}

        <div className="adx-example-pills" aria-label="Example voice prompts">
          {EXAMPLE_PROMPTS.map((prompt) => (
            <span key={prompt} className="adx-example-pill">
              {prompt}
            </span>
          ))}
        </div>
      </div>
    </OnboardingLayout>
  );
};
