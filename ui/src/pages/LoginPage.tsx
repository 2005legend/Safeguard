import React, { useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Compass,
  Eye,
  EyeOff,
  Lock,
  Mail,
  ShieldCheck,
  User,
  Users,
} from "lucide-react";
import { BackgroundScene } from "../components/BackgroundScene";
import { GlassCard } from "../components/GlassCard";
import { Logo } from "../components/Logo";
import { PlanetOrb } from "../components/PlanetOrb";
import { useAdaptixStore } from "../store/useAdaptixStore";
import { isValidEmail, sanitizeLiveInput } from "../utils/sanitize";

type AuthTab = "login" | "signup";

const GoogleLogo: React.FC = () => (
  <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true">
    <path
      fill="#4285F4"
      d="M23.49 12.27c0-.79-.07-1.54-.2-2.27H12v4.51h6.47a5.54 5.54 0 0 1-2.4 3.63v3.02h3.88c2.27-2.09 3.54-5.17 3.54-8.89Z"
    />
    <path
      fill="#34A853"
      d="M12 24c3.24 0 5.95-1.07 7.94-2.91l-3.88-3.02c-1.07.72-2.45 1.15-4.06 1.15-3.12 0-5.77-2.11-6.72-4.96H1.28v3.11A12 12 0 0 0 12 24Z"
    />
    <path
      fill="#FBBC05"
      d="M5.28 14.26A7.2 7.2 0 0 1 4.9 12c0-.79.14-1.55.38-2.26V6.63H1.28A12 12 0 0 0 0 12c0 1.94.46 3.77 1.28 5.37l4-3.11Z"
    />
    <path
      fill="#EA4335"
      d="M12 4.77c1.76 0 3.34.61 4.58 1.8l3.44-3.44C17.95 1.19 15.24 0 12 0A12 12 0 0 0 1.28 6.63l4 3.11C6.23 6.88 8.88 4.77 12 4.77Z"
    />
  </svg>
);

export const LoginPage: React.FC = () => {
  const navigate = useNavigate();
  const loginWithEmail = useAdaptixStore((s) => s.loginWithEmail);
  const signUpWithEmail = useAdaptixStore((s) => s.signUpWithEmail);
  const loginWithGoogle = useAdaptixStore((s) => s.loginWithGoogle);

  const [tab, setTab] = useState<AuthTab>("login");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [rememberMe, setRememberMe] = useState(true);
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [forgotInfo, setForgotInfo] = useState<string | null>(null);

  const switchTab = (next: AuthTab) => {
    setTab(next);
    setError(null);
    setForgotInfo(null);
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setForgotInfo(null);

    if (tab === "signup" && !name.trim()) {
      setError("Please enter your name.");
      return;
    }

    if (!isValidEmail(email)) {
      setError("Please enter a valid email address.");
      return;
    }

    if (password.length < 6) {
      setError("Password must be at least 6 characters long.");
      return;
    }

    if (tab === "signup") {
      if (password !== confirmPassword) {
        setError("Passwords do not match.");
        return;
      }
      const { redirectTo } = signUpWithEmail(name, email);
      navigate(redirectTo);
      return;
    }

    const { redirectTo } = loginWithEmail(email, rememberMe);
    navigate(redirectTo);
  };

  const handleGoogle = () => {
    setError(null);
    const { redirectTo } = loginWithGoogle();
    navigate(redirectTo);
  };

  return (
    <BackgroundScene>
      <div className="adx-login-shell">
        <header className="adx-login-topbar">
          <Logo size={28} />
          <span className="adx-login-tagline">AI that understands you.</span>
        </header>

        <main className="adx-login-grid">
          <section className="adx-login-hero" aria-label="About ADAPTIX">
            <div>
              <h1 className="adx-login-title">
                AI that
                <br />
                understands{" "}
                <span className="adx-login-title-accent">you.</span>
              </h1>
              <p className="adx-login-subtitle">
                Your personalized autonomous assistant that adapts to your needs,
                understands your context, and helps turn instructions into
                action.
              </p>
            </div>

            <PlanetOrb />

            <div className="adx-features-row">
              <div className="adx-feature-item">
                <span className="adx-feature-icon" aria-hidden="true">
                  <Users size={18} />
                </span>
                <span>
                  Personalized
                  <br />
                  Experience
                </span>
              </div>
              <div className="adx-feature-item">
                <span className="adx-feature-icon" aria-hidden="true">
                  <Compass size={18} />
                </span>
                <span>
                  Context-Aware
                  <br />
                  Assistance
                </span>
              </div>
              <div className="adx-feature-item">
                <span className="adx-feature-icon" aria-hidden="true">
                  <ShieldCheck size={18} />
                </span>
                <span>
                  Secure &amp;
                  <br />
                  Reliable
                </span>
              </div>
            </div>
          </section>

          <GlassCard className="adx-auth-card" as="section" ariaLabel="Authentication">
            <div className="adx-tabs" role="tablist" aria-label="Account mode">
              <button
                type="button"
                role="tab"
                aria-selected={tab === "login"}
                className={`adx-tab-btn ${tab === "login" ? "adx-tab-btn--active" : ""}`}
                onClick={() => switchTab("login")}
              >
                Login
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={tab === "signup"}
                className={`adx-tab-btn ${tab === "signup" ? "adx-tab-btn--active" : ""}`}
                onClick={() => switchTab("signup")}
              >
                Sign Up
              </button>
            </div>

            <form className="adx-form" onSubmit={handleSubmit} noValidate>
              {tab === "signup" && (
                <div className="adx-field-group">
                  <label htmlFor="auth-name" className="adx-sr-only">
                    Full Name
                  </label>
                  <div className="adx-input-wrap">
                    <span className="adx-input-icon" aria-hidden="true">
                      <User size={17} />
                    </span>
                    <input
                      id="auth-name"
                      type="text"
                      autoComplete="name"
                      placeholder="Full Name"
                      className="adx-input adx-input--with-icon"
                      value={name}
                      onChange={(e) =>
                        setName(sanitizeLiveInput(e.target.value, 80))
                      }
                    />
                  </div>
                </div>
              )}

              <div className="adx-field-group">
                <label htmlFor="auth-email" className="adx-sr-only">
                  Email Address
                </label>
                <div className="adx-input-wrap">
                  <span className="adx-input-icon" aria-hidden="true">
                    <Mail size={17} />
                  </span>
                  <input
                    id="auth-email"
                    type="email"
                    autoComplete="email"
                    placeholder="Email Address"
                    className="adx-input adx-input--with-icon"
                    value={email}
                    onChange={(e) =>
                      setEmail(sanitizeLiveInput(e.target.value, 120))
                    }
                  />
                </div>
              </div>

              <div className="adx-field-group">
                <label htmlFor="auth-password" className="adx-sr-only">
                  Password
                </label>
                <div className="adx-input-wrap">
                  <span className="adx-input-icon" aria-hidden="true">
                    <Lock size={17} />
                  </span>
                  <input
                    id="auth-password"
                    type={showPassword ? "text" : "password"}
                    autoComplete={
                      tab === "login" ? "current-password" : "new-password"
                    }
                    placeholder="Password"
                    className="adx-input adx-input--with-icon adx-input--with-toggle"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                  />
                  <button
                    type="button"
                    className="adx-eye-btn"
                    aria-label={showPassword ? "Hide password" : "Show password"}
                    onClick={() => setShowPassword((v) => !v)}
                  >
                    {showPassword ? <EyeOff size={18} /> : <Eye size={18} />}
                  </button>
                </div>
              </div>

              {tab === "signup" && (
                <div className="adx-field-group">
                  <label htmlFor="auth-confirm-password" className="adx-sr-only">
                    Confirm Password
                  </label>
                  <div className="adx-input-wrap">
                    <span className="adx-input-icon" aria-hidden="true">
                      <Lock size={17} />
                    </span>
                    <input
                      id="auth-confirm-password"
                      type={showConfirmPassword ? "text" : "password"}
                      autoComplete="new-password"
                      placeholder="Confirm Password"
                      className="adx-input adx-input--with-icon adx-input--with-toggle"
                      value={confirmPassword}
                      onChange={(e) => setConfirmPassword(e.target.value)}
                    />
                    <button
                      type="button"
                      className="adx-eye-btn"
                      aria-label={
                        showConfirmPassword
                          ? "Hide confirm password"
                          : "Show confirm password"
                      }
                      onClick={() => setShowConfirmPassword((v) => !v)}
                    >
                      {showConfirmPassword ? (
                        <EyeOff size={18} />
                      ) : (
                        <Eye size={18} />
                      )}
                    </button>
                  </div>
                </div>
              )}

              {tab === "login" && (
                <div className="adx-form-row">
                  <label className="adx-checkbox-label">
                    <input
                      type="checkbox"
                      className="adx-checkbox"
                      checked={rememberMe}
                      onChange={(e) => setRememberMe(e.target.checked)}
                    />
                    <span>Remember me</span>
                  </label>

                  <button
                    type="button"
                    className="adx-inline-link"
                    onClick={() =>
                      setForgotInfo(
                        "Password reset is handled by your workspace auth provider in production. For demo access, sign in with any valid email and 6+ character password."
                      )
                    }
                  >
                    Forgot password?
                  </button>
                </div>
              )}

              {error && (
                <p className="adx-alert-banner" role="alert" aria-live="polite">
                  {error}
                </p>
              )}

              {forgotInfo && (
                <p className="adx-info-banner" aria-live="polite">
                  {forgotInfo}
                </p>
              )}

              <button type="submit" className="adx-btn-primary">
                {tab === "login" ? "Sign In" : "Create account"}
              </button>

              <div className="adx-divider">
                <span>or continue with</span>
              </div>

              <button
                type="button"
                className="adx-btn-google"
                onClick={handleGoogle}
              >
                <GoogleLogo />
                <span>Continue with Google</span>
              </button>

              <p className="adx-auth-switch">
                {tab === "login" ? (
                  <>
                    Don&apos;t have an account?{" "}
                    <button
                      type="button"
                      className="adx-inline-link adx-inline-link--strong"
                      onClick={() => switchTab("signup")}
                    >
                      Sign Up
                    </button>
                  </>
                ) : (
                  <>
                    Already have an account?{" "}
                    <button
                      type="button"
                      className="adx-inline-link adx-inline-link--strong"
                      onClick={() => switchTab("login")}
                    >
                      Login
                    </button>
                  </>
                )}
              </p>
            </form>
          </GlassCard>
        </main>
      </div>
    </BackgroundScene>
  );
};
