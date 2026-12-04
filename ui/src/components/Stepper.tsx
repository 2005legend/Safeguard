import React from "react";

export interface StepperProps {
  currentStep: 1 | 2 | 3 | 4;
  totalSteps?: number;
}

export const Stepper: React.FC<StepperProps> = ({
  currentStep,
  totalSteps = 4,
}) => {
  const steps = Array.from({ length: totalSteps }, (_, idx) => idx + 1);

  return (
    <nav className="adx-stepper" aria-label="Onboarding progress">
      {steps.map((step, idx) => {
        const isDone = step < currentStep;
        const isActive = step === currentStep;
        const circleClass = isDone
          ? "adx-step-circle adx-step-circle--done"
          : isActive
            ? "adx-step-circle adx-step-circle--active"
            : "adx-step-circle";

        return (
          <div key={step} className="adx-step-item">
            <span
              className={circleClass}
              aria-current={isActive ? "step" : undefined}
              aria-label={`Step ${step} of ${totalSteps}${isDone ? ", completed" : isActive ? ", current" : ""}`}
            >
              {step}
            </span>
            {idx < steps.length - 1 && (
              <span
                className={`adx-step-line ${isDone ? "adx-step-line--done" : ""}`}
                aria-hidden="true"
              />
            )}
          </div>
        );
      })}
    </nav>
  );
};
