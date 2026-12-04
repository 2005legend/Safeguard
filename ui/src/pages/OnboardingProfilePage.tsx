import React, { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Users } from "lucide-react";
import { Chip } from "../components/Chip";
import { GlassCard } from "../components/GlassCard";
import { OnboardingLayout } from "../components/OnboardingLayout";
import { useAdaptixStore } from "../store/useAdaptixStore";
import {
  sanitizeLiveInput,
  sanitizeMultiline,
  sanitizeSingleLine,
} from "../utils/sanitize";

const AGE_GROUPS = ["Under 18", "18-24", "25-34", "35-44", "45+"] as const;

const EDUCATION_OPTIONS = [
  "Secondary (10th)",
  "Higher Secondary (12th)",
  "Diploma / ITI",
  "Undergraduate",
  "Postgraduate",
  "Doctorate / PhD",
  "Self-taught",
  "No formal education",
  "Other",
] as const;

const MAX_PROF_LEN = 100;
const MAX_OTHERS_LEN = 500;

export const OnboardingProfilePage: React.FC = () => {
  const navigate = useNavigate();
  const stored = useAdaptixStore((s) => s.onboarding);
  const saveOnboarding = useAdaptixStore((s) => s.saveOnboarding);
  const skipOnboarding = useAdaptixStore((s) => s.skipOnboarding);

  const [ageGroup, setAgeGroup] = useState(stored.ageGroup);
  const [education, setEducation] = useState(() =>
    (EDUCATION_OPTIONS as readonly string[]).includes(stored.education)
      ? stored.education
      : ""
  );
  const [professionalBackground, setProfessionalBackground] = useState(
    stored.professionalBackground
  );
  const [others, setOthers] = useState(stored.others);
  const [error, setError] = useState<string | null>(null);

  const handleContinue = () => {
    if (!ageGroup || !education) {
      setError(
        "Please select both your Age Group and Educational Background to continue."
      );
      return;
    }
    setError(null);
    saveOnboarding(
      {
        ageGroup,
        education,
        professionalBackground: sanitizeSingleLine(
          professionalBackground,
          MAX_PROF_LEN
        ),
        others: sanitizeMultiline(others, MAX_OTHERS_LEN),
      },
      false
    );
    navigate("/onboarding/3");
  };

  const handleSkip = () => {
    skipOnboarding();
    navigate("/app");
  };

  return (
    <OnboardingLayout
      step={2}
      title="Tell us about you"
      subtitle="This helps ADAPTIX personalize your experience."
      onBack={() => navigate("/login")}
      onContinue={handleContinue}
      onSkip={handleSkip}
    >
      <div className="adx-profile-grid">
        <GlassCard className="adx-profile-side" as="aside" ariaLabel="Profile guide">
          <span className="adx-profile-side-icon" aria-hidden="true">
            <Users size={22} />
          </span>
          <h2>Your Profile</h2>
          <p>Let&apos;s start with some basic information about you.</p>
        </GlassCard>

        <GlassCard className="adx-profile-form-card" as="section" ariaLabel="Profile details">
          <div>
            <span className="adx-form-label" id="age-group-label">
              1. Age Group
            </span>
            <div
              className="adx-chip-group"
              role="group"
              aria-labelledby="age-group-label"
            >
              {AGE_GROUPS.map((option) => (
                <Chip
                  key={option}
                  label={option}
                  selected={ageGroup === option}
                  onSelect={() => {
                    setAgeGroup(option);
                    if (error && education) setError(null);
                  }}
                />
              ))}
            </div>
          </div>

          <div>
            <span className="adx-form-label" id="education-label">
              2. Educational Background
            </span>
            <div
              className="adx-chip-group"
              role="group"
              aria-labelledby="education-label"
            >
              {EDUCATION_OPTIONS.map((option) => (
                <Chip
                  key={option}
                  label={option}
                  selected={education === option}
                  onSelect={() => {
                    setEducation(option);
                    if (error && ageGroup) setError(null);
                  }}
                />
              ))}
            </div>
          </div>

          <div>
            <label htmlFor="prof-bg-input" className="adx-form-label">
              3. Professional Background
            </label>
            <input
              id="prof-bg-input"
              type="text"
              className="adx-input"
              maxLength={MAX_PROF_LEN}
              placeholder="Type your profession, field or current role..."
              value={professionalBackground}
              onChange={(e) =>
                setProfessionalBackground(
                  sanitizeLiveInput(e.target.value, MAX_PROF_LEN)
                )
              }
            />
            <div className="adx-char-hint">
              {professionalBackground.length}/{MAX_PROF_LEN}
            </div>
          </div>

          <div>
            <label htmlFor="others-textarea" className="adx-form-label">
              4. Others{" "}
              <span className="adx-form-label-note">
                (needs, knowledge level, language preferences, familiarity with
                technology)
              </span>
            </label>
            <textarea
              id="others-textarea"
              rows={3}
              className="adx-textarea"
              maxLength={MAX_OTHERS_LEN}
              placeholder="Tell us anything that helps us adapt to you: your needs, how much you already know, your preferred language(s), and how comfortable you are with technology..."
              value={others}
              onChange={(e) =>
                setOthers(sanitizeLiveInput(e.target.value, MAX_OTHERS_LEN, true))
              }
            />
            <div className="adx-char-hint">
              {others.length}/{MAX_OTHERS_LEN}
            </div>
          </div>

          {error && (
            <p className="adx-alert-banner" role="alert" aria-live="polite">
              {error}
            </p>
          )}
        </GlassCard>
      </div>
    </OnboardingLayout>
  );
};
