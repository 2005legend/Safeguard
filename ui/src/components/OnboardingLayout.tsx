import React from "react";
import { ArrowLeft, ArrowRight, ChevronRight } from "lucide-react";
import { BackgroundScene } from "./BackgroundScene";
import { Logo } from "./Logo";
import { Stepper } from "./Stepper";

export interface OnboardingLayoutProps {
  step: 2 | 3;
  title: string;
  subtitle: string;
  onBack: () => void;
  onContinue: () => void;
  onSkip: () => void;
  centerAction?: React.ReactNode;
  children: React.ReactNode;
}

export const OnboardingLayout: React.FC<OnboardingLayoutProps> = ({
  step,
  title,
  subtitle,
  onBack,
  onContinue,
  onSkip,
  centerAction,
  children,
}) => {
  return (
    <BackgroundScene>
      <div className="adx-onb-shell">
        <header className="adx-onb-topbar">
          <Logo size={28} />
          <button
            type="button"
            className="adx-btn-ghost"
            onClick={onSkip}
          >
            <span>Skip for now</span>
            <ArrowRight size={16} aria-hidden="true" />
          </button>
        </header>

        <Stepper currentStep={step} />

        <div className="adx-onb-header">
          <h1 className="adx-onb-title">{title}</h1>
          <p className="adx-onb-subtitle">{subtitle}</p>
        </div>

        <main className="adx-onb-body">{children}</main>

        <footer className="adx-onb-footer">
          <div className="adx-onb-footer-left">
            <button
              type="button"
              className="adx-btn-secondary"
              onClick={onBack}
            >
              <ArrowLeft size={16} aria-hidden="true" />
              <span>Back</span>
            </button>
          </div>
          <div className="adx-onb-footer-center">{centerAction}</div>
          <div className="adx-onb-footer-right">
            <button
              type="button"
              className="adx-btn-primary"
              onClick={onContinue}
            >
              <span>Continue</span>
              <ChevronRight size={16} aria-hidden="true" />
            </button>
          </div>
        </footer>
      </div>
    </BackgroundScene>
  );
};
