import { useState } from "react";
import { api } from "../api.js";

// Used at first sign-in (required) and from "Change password" (optional).
export default function ChangePassword({ required = false, onDone, onCancel, onAuthError }) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const mismatch = confirm && next !== confirm;

  async function submit(e) {
    e.preventDefault();
    if (next.length < 8) return setError("The new password must have at least 8 characters.");
    if (next !== confirm) return setError("The two new passwords don't match.");
    setBusy(true);
    setError("");
    try {
      const user = await api.changePassword(current, next);
      onDone(user);
    } catch (err) {
      onAuthError?.(err);
      setError(err.message);
      setBusy(false);
    }
  }

  return (
    <form className="panel pw-panel" onSubmit={submit}>
      <div>
        <h3 className="panel-title">{required ? "Choose your own password" : "Change password"}</h3>
        <p className="panel-text">
          {required
            ? "You signed in with a temporary password. Choose a new one to start using the staff tools."
            : "Use at least 8 characters. You stay signed in on this device."}
        </p>
      </div>
      <div className="pw-grid">
        <label className="field">
          <span>Current password</span>
          <input type="password" value={current} onChange={(e) => setCurrent(e.target.value)}
                 autoComplete="current-password" required />
        </label>
        <label className="field">
          <span>New password</span>
          <input type="password" value={next} onChange={(e) => setNext(e.target.value)}
                 autoComplete="new-password" minLength={8} required />
        </label>
        <label className="field">
          <span>New password again</span>
          <input type="password" value={confirm} onChange={(e) => setConfirm(e.target.value)}
                 autoComplete="new-password" required aria-invalid={mismatch || undefined} />
        </label>
      </div>
      <div className="edit-actions">
        <button className="button button-primary" disabled={busy || !current || !next || !confirm}>
          {busy ? "Saving…" : "Save new password"}
        </button>
        {onCancel && (
          <button type="button" className="link-button" onClick={onCancel} disabled={busy}>
            {required ? "Sign out" : "Cancel"}
          </button>
        )}
      </div>
      {mismatch && !error && <p className="form-note">The two new passwords don't match yet.</p>}
      {error && <p className="form-error" role="alert">{error}</p>}
    </form>
  );
}
