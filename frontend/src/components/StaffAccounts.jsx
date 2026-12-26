import { useCallback, useEffect, useState } from "react";
import { api, formatDateTime } from "../api.js";
import Icon from "./icons.jsx";

const EMPTY = { display_name: "", username: "", password: "", role: "staff" };

function ResetPassword({ user, onDone, onAuthError }) {
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api.staffUpdate(user.id, { password });
      onDone(`Temporary password set for ${user.display_name}. They choose their own at next sign-in.`);
    } catch (err) {
      onAuthError(err);
      setError(err.message);
      setBusy(false);
    }
  }

  return (
    <form className="inline-form" onSubmit={submit}>
      <label className="visually-hidden" htmlFor={`reset-${user.id}`}>Temporary password for {user.display_name}</label>
      <input id={`reset-${user.id}`} type="password" value={password} onChange={(e) => setPassword(e.target.value)}
             placeholder="Temporary password" autoComplete="new-password" minLength={8} required />
      <button className="button button-quiet" disabled={busy || password.length < 8}>Set</button>
      <button type="button" className="link-button" onClick={() => onDone("")}>Cancel</button>
      {error && <span className="form-error">{error}</span>}
    </form>
  );
}

export default function StaffAccounts({ me, onAuthError }) {
  const [users, setUsers] = useState([]);
  const [form, setForm] = useState(EMPTY);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [resetting, setResetting] = useState(null);
  const [confirmDelete, setConfirmDelete] = useState(null);

  const load = useCallback(async () => {
    try {
      setUsers(await api.staffList());
    } catch (err) {
      onAuthError(err);
      setError(err.message);
    }
  }, [onAuthError]);

  useEffect(() => {
    load();
  }, [load]);

  async function act(fn, message = "") {
    setError("");
    setNote("");
    try {
      await fn();
      setNote(message);
      await load();
    } catch (err) {
      onAuthError(err);
      setError(err.message);
    }
  }

  async function create(e) {
    e.preventDefault();
    setBusy(true);
    await act(
      () => api.staffCreate(form),
      `Account created for ${form.display_name || form.username}. Share the temporary password with them; they choose their own at first sign-in.`
    );
    setForm(EMPTY);
    setBusy(false);
  }

  const set = (key) => (e) => setForm((f) => ({ ...f, [key]: e.target.value }));

  return (
    <section className="panel">
      <div className="staff-head">
        <h3 className="panel-title"><Icon name="users" size={20} /> Staff accounts</h3>
        <span className="panel-text">Admins manage accounts; staff manage documents and see this dashboard.</span>
      </div>

      <div className="table-wrap">
        <table className="doc-table staff-table">
          <thead>
            <tr>
              <th scope="col">Name</th>
              <th scope="col">Role</th>
              <th scope="col">Status</th>
              <th scope="col">Last sign-in</th>
              <th scope="col"><span className="visually-hidden">Actions</span></th>
            </tr>
          </thead>
          <tbody>
            {users.map((u) => {
              const self = u.id === me.id;
              return (
                <tr key={u.id}>
                  <td>
                    <span className="doc-title">{u.display_name}{self ? " (you)" : ""}</span>
                    <span className="doc-desc">{u.username}</span>
                  </td>
                  <td>
                    <label className="visually-hidden" htmlFor={`role-${u.id}`}>Role of {u.display_name}</label>
                    <select id={`role-${u.id}`} value={u.role} disabled={self}
                            onChange={(e) => act(() => api.staffUpdate(u.id, { role: e.target.value }))}>
                      <option value="staff">Staff</option>
                      <option value="admin">Admin</option>
                    </select>
                  </td>
                  <td>
                    {!u.active ? (
                      <span className="state state-off">Deactivated</span>
                    ) : u.must_change_password ? (
                      <span className="state state-wait">Temporary password</span>
                    ) : (
                      <span className="state state-on">Active</span>
                    )}
                  </td>
                  <td className="doc-date">{u.last_login_at ? formatDateTime(u.last_login_at) : "Never"}</td>
                  <td className="doc-actions">
                    {resetting === u.id ? (
                      <ResetPassword user={u} onAuthError={onAuthError}
                                     onDone={(msg) => { setResetting(null); setNote(msg); load(); }} />
                    ) : confirmDelete === u.id ? (
                      <span className="confirm">
                        Delete {u.display_name}?
                        <button className="button button-danger" onClick={() => { setConfirmDelete(null); act(() => api.staffDelete(u.id)); }}>
                          Delete
                        </button>
                        <button className="link-button" onClick={() => setConfirmDelete(null)}>Cancel</button>
                      </span>
                    ) : (
                      !self && (
                        <>
                          <button className="link-button" onClick={() => { setNote(""); setResetting(u.id); }}>Reset password</button>
                          <button className="link-button" onClick={() => act(() => api.staffUpdate(u.id, { active: !u.active }))}>
                            {u.active ? "Deactivate" : "Activate"}
                          </button>
                          <button className="link-button link-danger" onClick={() => setConfirmDelete(u.id)}>Delete</button>
                        </>
                      )
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {note && <p className="form-note" role="status">{note}</p>}
      {error && <p className="form-error" role="alert">{error}</p>}

      <form className="add-staff" onSubmit={create}>
        <h4 className="sub-title">Add a staff member</h4>
        <label className="field">
          <span>Name</span>
          <input value={form.display_name} onChange={set("display_name")} placeholder="e.g. Dr. Neha Rawat" maxLength={80} />
        </label>
        <label className="field">
          <span>Username</span>
          <input value={form.username} onChange={set("username")} placeholder="e.g. neha.rawat"
                 autoCapitalize="none" spellCheck={false} required minLength={3} maxLength={32} />
        </label>
        <label className="field">
          <span>Temporary password</span>
          <input type="password" value={form.password} onChange={set("password")} autoComplete="new-password"
                 required minLength={8} />
        </label>
        <label className="field">
          <span>Role</span>
          <select value={form.role} onChange={set("role")}>
            <option value="staff">Staff</option>
            <option value="admin">Admin</option>
          </select>
        </label>
        <div className="edit-actions">
          <button className="button button-primary" disabled={busy || !form.username || form.password.length < 8}>
            <Icon name="plus" size={16} /> {busy ? "Adding…" : "Add account"}
          </button>
        </div>
      </form>
    </section>
  );
}
