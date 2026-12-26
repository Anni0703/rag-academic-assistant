import { useCallback, useEffect, useState } from "react";
import { api, categoryMeta } from "../api.js";
import ChangePassword from "./ChangePassword.jsx";
import Icon from "./icons.jsx";
import DocumentTable from "./DocumentTable.jsx";
import UploadForm from "./UploadForm.jsx";

function StaffSignIn({ onSignedIn }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      onSignedIn(await api.login(username, password));
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  return (
    <form className="panel signin" onSubmit={submit}>
      <div>
        <h3 className="panel-title">Staff sign-in</h3>
        <p className="panel-text">Faculty and academic staff sign in with their own account to manage documents.</p>
      </div>
      <div className="signin-row">
        <label htmlFor="staff-user" className="visually-hidden">Username</label>
        <input
          id="staff-user"
          value={username}
          onChange={(e) => setUsername(e.target.value)}
          placeholder="Username"
          autoComplete="username"
          autoCapitalize="none"
          spellCheck={false}
        />
        <label htmlFor="staff-pass" className="visually-hidden">Password</label>
        <input
          id="staff-pass"
          type="password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          placeholder="Password"
          autoComplete="current-password"
        />
        <button className="button button-primary" disabled={busy || !username || !password}>
          {busy ? "Signing in…" : "Sign in"}
        </button>
      </div>
      {error && <p className="form-error signin-error" role="alert">{error}</p>}
    </form>
  );
}

export default function DocumentsView({ meta, health, staff, onChanged, onSignIn, onSignOut, onUserUpdated, onAuthError }) {
  const [docs, setDocs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [reindexState, setReindexState] = useState({ busy: false, message: "", confirm: false });
  const [folderState, setFolderState] = useState({ busy: false, report: null, error: "" });
  const [changingPassword, setChangingPassword] = useState(false);
  const [passwordSaved, setPasswordSaved] = useState(false);

  const isStaff = Boolean(staff && !staff.must_change_password);

  const load = useCallback(async () => {
    try {
      setDocs(await api.documents());
      setLoadError("");
    } catch (err) {
      setLoadError(err.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const changed = useCallback(() => {
    load();
    onChanged();
  }, [load, onChanged]);

  async function reindex() {
    setReindexState({ busy: true, message: "", confirm: false });
    try {
      const r = await api.reindex();
      const failed = r.failed.length ? ` ${r.failed.length} document(s) failed.` : "";
      setReindexState({ busy: false, message: `Re-indexed ${r.documents} documents into ${r.chunks} passages.${failed}`, confirm: false });
      changed();
    } catch (err) {
      onAuthError(err);
      setReindexState({ busy: false, message: err.message, confirm: false });
    }
  }

  async function importFolder() {
    setFolderState({ busy: true, report: null, error: "" });
    try {
      const report = await api.importFolder();
      setFolderState({ busy: false, report, error: "" });
      if (report.added.length) changed();
    } catch (err) {
      onAuthError(err);
      setFolderState({ busy: false, report: null, error: err.message });
    }
  }

  const kb = health?.knowledge_base;

  return (
    <div className="docs-page">
      <section className="docs-intro">
        <div>
          <h2 className="page-title">Knowledge base</h2>
          <p className="page-text">
            {kb
              ? `${kb.documents} document${kb.documents === 1 ? "" : "s"}, split into ${kb.chunks} searchable passages.`
              : "Loading…"}{" "}
            The assistant only answers from these documents.
          </p>
        </div>
        {kb?.by_category?.length > 0 && (
          <ul className="drawer" aria-label="Documents by category">
            {kb.by_category.map((c) => {
              const m = categoryMeta(c.category);
              return (
                <li key={c.category} style={{ "--c": m.color, "--t": m.tint }}>
                  <span className="drawer-icon"><Icon name={m.icon} size={16} /></span>
                  <span className="drawer-count">{c.count}</span>
                  <span className="drawer-name">{c.category}</span>
                </li>
              );
            })}
          </ul>
        )}
      </section>

      {staff && staff.must_change_password && (
        <ChangePassword required onDone={onUserUpdated} onCancel={onSignOut} onAuthError={onAuthError} />
      )}

      {isStaff && changingPassword && (
        <ChangePassword
          onDone={(user) => {
            onUserUpdated(user);
            setChangingPassword(false);
            setPasswordSaved(true);
          }}
          onCancel={() => setChangingPassword(false)}
          onAuthError={onAuthError}
        />
      )}

      {isStaff ? (
        <section className="panel staff-panel">
          <div className="user-bar">
            <span className="user-chip">
              <Icon name="user" size={15} />
              Signed in as <strong>{staff.display_name}</strong>
              <span className={`role-tag role-${staff.role}`}>{staff.role}</span>
            </span>
            <span className="staff-actions">
              {passwordSaved && <span className="form-saved" role="status">Password changed</span>}
              <button
                className="link-button"
                onClick={() => {
                  setPasswordSaved(false);
                  setChangingPassword((v) => !v);
                }}
              >
                Change password
              </button>
              <button className="link-button" onClick={onSignOut}>Sign out</button>
            </span>
          </div>
          <div className="staff-head">
            <h3 className="panel-title">Add a document</h3>
            <div className="staff-actions">
              <button
                className="button button-quiet"
                disabled={folderState.busy}
                onClick={importFolder}
                title="Add every file in the project's knowledge_base folder and the links in its manifest.json"
              >
                <Icon name="folder" size={15} /> {folderState.busy ? "Importing…" : "Import folder"}
              </button>
              {reindexState.confirm ? (
                <span className="confirm">
                  Rebuild the whole index?
                  <button className="button button-quiet" onClick={reindex}>Yes, re-index</button>
                  <button className="link-button" onClick={() => setReindexState((s) => ({ ...s, confirm: false }))}>
                    Cancel
                  </button>
                </span>
              ) : (
                <button
                  className="button button-quiet"
                  disabled={reindexState.busy}
                  onClick={() => setReindexState((s) => ({ ...s, confirm: true, message: "" }))}
                  title="Re-extract, re-chunk and re-embed every document (use after changing chunk settings)"
                >
                  <Icon name="refresh" size={15} /> {reindexState.busy ? "Re-indexing…" : "Re-index knowledge base"}
                </button>
              )}
            </div>
          </div>
          {reindexState.message && <p className="form-note" role="status">{reindexState.message}</p>}
          {folderState.error && <p className="form-error" role="alert">{folderState.error}</p>}
          {folderState.report && (
            <div className="folder-report" role="status">
              <p className="form-note">
                Import folder: {folderState.report.added.length} added, {folderState.report.skipped.length} already
                in the knowledge base, {folderState.report.failed.length} failed.
              </p>
              {folderState.report.failed.length > 0 && (
                <ul className="folder-failed">
                  {folderState.report.failed.map((f) => (
                    <li key={f.source}>
                      <strong>{f.title || f.source}</strong>: {f.reason}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
          <UploadForm meta={meta} onUploaded={changed} onAuthError={onAuthError} />
        </section>
      ) : (
        !staff && <StaffSignIn onSignedIn={onSignIn} />
      )}

      <section className="panel">
        <h3 className="panel-title">Documents</h3>
        {loadError && <p className="form-error">{loadError}</p>}
        {loading ? (
          <p className="panel-text">Loading documents…</p>
        ) : docs.length === 0 ? (
          <p className="panel-text">
            No documents yet. {isStaff ? "Add the first one above." : "Staff can sign in above to add documents."}
          </p>
        ) : (
          <DocumentTable docs={docs} meta={meta} isStaff={isStaff} onChanged={changed} onAuthError={onAuthError} />
        )}
      </section>

    </div>
  );
}
