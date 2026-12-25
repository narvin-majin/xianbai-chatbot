import { type FormEvent, useState } from "react";
import { Lock, ShieldCheck } from "lucide-react";
import { loginOwner, setupOwnerAccount } from "../api/client";
import type { AuthStatus } from "../types/chat";

interface AuthScreenProps {
  setupRequired: boolean;
  onAuthenticated: (status: AuthStatus) => void;
}

export function AuthScreen({ setupRequired, onAuthenticated }: AuthScreenProps) {
  const [username, setUsername] = useState(setupRequired ? "owner" : "");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);

    const cleanUser = username.trim();
    if (!cleanUser || !password) {
      setError("Enter both username and password.");
      return;
    }

    if (setupRequired) {
      if (password.length < 8) {
        setError("Password must be at least 8 characters.");
        return;
      }
      if (password !== confirmPassword) {
        setError("Passwords do not match.");
        return;
      }
    }

    setSubmitting(true);
    try {
      const result = setupRequired
        ? await setupOwnerAccount(cleanUser, password)
        : await loginOwner(cleanUser, password);
      onAuthenticated(result);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="auth-shell">
      <div className="auth-card">
        <div className="auth-icon-wrap" aria-hidden="true">
          {setupRequired ? <ShieldCheck size={22} /> : <Lock size={20} />}
        </div>

        <h1 className="auth-title">
          {setupRequired ? "Create owner account" : "Sign in to AI Chat"}
        </h1>
        <p className="auth-subtitle">
          {setupRequired
            ? "Single-owner setup. Public registration is permanently locked after this step."
            : "Private self-hosted assistant. Enter your owner credentials."}
        </p>

        <form className="auth-form" onSubmit={handleSubmit}>
          <label className="auth-field">
            <span>Username</span>
            <input
              type="text"
              autoComplete="username"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="owner"
              disabled={submitting}
              required
            />
          </label>

          <label className="auth-field">
            <span>Password</span>
            <input
              type="password"
              autoComplete={setupRequired ? "new-password" : "current-password"}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder={setupRequired ? "At least 8 characters" : "Enter password"}
              disabled={submitting}
              required
            />
          </label>

          {setupRequired && (
            <label className="auth-field">
              <span>Confirm password</span>
              <input
                type="password"
                autoComplete="new-password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                placeholder="Re-enter password"
                disabled={submitting}
                required
              />
            </label>
          )}

          {error && (
            <div className="auth-error" role="alert">
              {error}
            </div>
          )}

          <button type="submit" className="auth-submit-btn" disabled={submitting}>
            {submitting
              ? setupRequired
                ? "Creating account..."
                : "Signing in..."
              : setupRequired
                ? "Create owner account"
                : "Sign in"}
          </button>
        </form>

        <p className="auth-footnote">
          Passwords are hashed with Argon2id. Sessions use HttpOnly cookies backed by SQLite.
        </p>
      </div>
    </div>
  );
}
